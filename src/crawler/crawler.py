"""Module for automating the process of scraping anime videos based on episode ranges.

Utilities functions to crawl anime websites, retrieve episode information, and collect
video URLs for each episode.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import TYPE_CHECKING

from rich.console import Console

from src.config import (
    ANIME_NAME_PATTERN,
    BATCH_SIZE,
    CRAWLER_WORKERS,
    DEFAULT_LANGUAGE,
    prepare_headers,
)
from src.general_utils import fetch_page_httpx

from .crawler_utils import (
    episode_in_range,
    extract_host_domain,
    extract_inertia_props,
    fetch_with_retries,
    normalize_language,
    validate_episode_range,
    validate_url,
)

if TYPE_CHECKING:
    from bs4 import BeautifulSoup

HEADERS = prepare_headers()
logger = logging.getLogger(__name__)


def _safe_float(value: str) -> float | None:
    """Convert a string to float, returning None if conversion fails."""
    try:
        return float(value)

    except (ValueError, TypeError):
        return None


def _append_unseen_episodes(
    target: list[dict],
    seen_ids: set[int],
    chunk: list[dict],
) -> None:
    """Append episodes from a chunk to the target list if not already seen."""
    for episode in chunk:
        episode_id = episode.get("id")

        if episode_id not in seen_ids:
            if episode_id is not None:
                seen_ids.add(episode_id)

            target.append(episode)


class Crawler:
    """class responsible for crawling an anime.

    Extract episode IDs, generate embed URLs, and retrieve video URLs for a specified
    range of episodes.
    """

    def __init__(
        self,
        url: str,
        episodes_range: tuple,
        episodes: list[int] | None = None,
        soup: BeautifulSoup | None = None,
        language: str | None = None,
    ) -> None:
        """Initialize the crawler."""
        page_soup = soup if soup is not None else fetch_page_httpx(validate_url(url))
        self.host_domain = extract_host_domain(url)
        self.props = extract_inertia_props(page_soup)

        if "id" not in self.props.get("anime", {}):
            raise KeyError("id")

        self.start_episode = episodes_range[0]
        self.end_episode = episodes_range[1]
        self.episodes = episodes
        self.language = self._resolve_language(language)
        self.semaphore = asyncio.Semaphore(CRAWLER_WORKERS)

    async def collect_video_urls(self) -> list[str]:
        """Collect a list of video URLs by concurrently fetching each embed URL."""
        episodes = await self.collect_episodes()
        return [video_url for _, video_url in episodes]

    async def collect_episodes(self) -> list[tuple[str, str | None]]:
        """Collect (episode number, video URL) pairs for the selected episodes."""
        episodes = await self._collect_episode_ids()
        return [
            (
                str(number),
                f"https://{self.host_domain}/episode-videos/{video_id}/download",
            )
            for video_id, number in episodes
        ]

    # Static methods
    @staticmethod
    def extract_anime_name(soup: BeautifulSoup, url: str | None = None) -> str | None:
        """Extract the anime name from the provided BeautifulSoup object."""
        try:
            app_node = soup.find(id="app")
            if app_node is not None and app_node.has_attr("data-page"):
                props = extract_inertia_props(soup)
                anime = props.get("anime", {})
                title = anime.get("title") or anime.get("title_ja")
                if title:
                    return title.strip()

            # First try the original method
            title_container = soup.find("h1", {"class": "title"})
            if title_container is not None:
                return title_container.get_text().strip()

            # Fallback: try meta og:title
            og_title = soup.find("meta", property="og:title")
            if og_title:
                return og_title.get("content", "")

            # Last resort: Extract from URL
            if url:
                # URL pattern: /anime/ID-anime-name
                match = re.search(ANIME_NAME_PATTERN, url)
                if match:
                    return match.group(1).replace("-", " ").title()

        except AttributeError as attr_err:
            message = f"Error extracting anime name: {attr_err}"
            logging.exception(message)
            return ""

        logging.error("Could not extract anime name from any source")
        return None

    @staticmethod
    def extract_available_languages(episode_infos: list[dict]) -> list[str]:
        """Collect unique normalized languages available across episodes."""
        languages: set[str] = set()
        for episode in episode_infos:
            videos = episode.get("videos") or []
            visible = [v for v in videos if not v.get("is_hidden")] or videos

            for video in visible:
                raw_language = video.get("language")
                if raw_language:
                    languages.add(normalize_language(str(raw_language)))

        return sorted(languages)

    # Private methods
    def _resolve_language(self, language: str | None) -> str:
        """Resolve preferred audio language from CLI argument or page props."""
        if language:
            return normalize_language(language)

        page_video = self.props.get("video") or {}
        page_language = page_video.get("language")
        if page_language:
            return normalize_language(str(page_language))

        return DEFAULT_LANGUAGE

    def _display_language_info(self, available_languages: list[str]) -> None:
        """Print selected and available audio languages to the console."""
        if not available_languages:
            return

        available_text = ", ".join(available_languages)
        other_languages = [
            language for language in available_languages if language != self.language
        ]
        hint = (
            f" (use --lang {other_languages[0]} to switch)" if other_languages else ""
        )
        Console().print(
            f"Language: {self.language} | Available: {available_text}{hint}",
        )

    def _get_num_episodes(self) -> int:
        """Retrieve total number of episodes for the selected media."""
        loaded = self.props.get("loadedEpisodes") or {}
        anime_info = self.props.get("anime") or {}
        return int(loaded.get("total") or anime_info.get("total_episodes") or 0)

    def _select_video_id(self, episode_info: dict) -> int | None:
        """Select the episode-video ID matching the preferred language."""
        videos = episode_info.get("videos") or []
        if not videos:
            return None

        visible = [video for video in videos if not video.get("is_hidden")] or videos
        chosen = next(
            (
                video
                for video in visible
                if normalize_language(str(video.get("language", ""))) == self.language
            ),
            None,
        )
        if chosen is not None:
            return chosen.get("id")

        available = sorted(
            {
                normalize_language(str(video.get("language", "")))
                for video in visible
                if video.get("language")
            },
        )
        logger.warning(
            "Episode %s is not available in '%s' (available: %s); skipping.",
            episode_info.get("number", "?"),
            self.language,
            ", ".join(available) or "none",
        )
        return None

    async def _fetch_all_episode_infos(self) -> list[dict]:
        """Fetch episode records across all tabs in order, reusing loaded data."""
        loaded = self.props.get("loadedEpisodes") or {}
        loaded_episodes = list(loaded.get("episodes") or [])
        loaded_start = int(loaded.get("start") or 1)
        tab_size = int(loaded.get("tab_size") or BATCH_SIZE)

        all_episode_infos: list[dict] = []
        seen_ids: set[int] = set()

        if self._get_num_episodes() <= 0:
            _append_unseen_episodes(all_episode_infos, seen_ids, loaded_episodes)
            return all_episode_infos

        episode_api_url = (
            f"https://{self.host_domain}/api/anime/{self.props['anime']['id']}/episodes"
        )
        loaded_used = False

        for tab_start in range(1, self._get_num_episodes() + 1, tab_size):
            if tab_start == loaded_start and loaded_episodes:
                _append_unseen_episodes(all_episode_infos, seen_ids, loaded_episodes)
                loaded_used = True
                continue

            response = await fetch_with_retries(
                episode_api_url,
                self.semaphore,
                headers=HEADERS,
                params={"start": tab_start},
            )
            if not response:
                continue

            payload = response.json()
            chunk = (
                payload if isinstance(payload, list) else payload.get("episodes", [])
            )
            _append_unseen_episodes(all_episode_infos, seen_ids, chunk)

        if not loaded_used and loaded_episodes:
            _append_unseen_episodes(all_episode_infos, seen_ids, loaded_episodes)

        return all_episode_infos

    async def _get_episode_ids(self) -> list[tuple[int, str]]:
        """Fetch pairs (episode_video_id, episode_number) across paginated chunks."""
        all_episode_infos = await self._fetch_all_episode_infos()
        self._display_language_info(self.extract_available_languages(all_episode_infos))

        return [
            (video_id, str(info["number"]))
            for info in all_episode_infos
            if (video_id := self._select_video_id(info)) is not None
        ]

    async def _collect_episode_ids(self) -> list[tuple[int, str]]:
        """Retrieve (episode ID, episode number) pairs from a given URL."""
        episodes = await self._get_episode_ids()
        if self.episodes:
            episodes_set = {float(episode) for episode in self.episodes}
            return [
                episode
                for episode in episodes
                if _safe_float(episode[1]) in episodes_set
            ]

        validate_episode_range(
            self.start_episode,
            self.end_episode,
            self._get_num_episodes(),
        )

        return [
            episode
            for episode in episodes
            if episode_in_range(episode[1], self.start_episode, self.end_episode)
        ]
