"""Module to download anime episodes from a given AnimeUnity URL.

It extracts the anime ID, formats the anime name, retrieves episode URLs, and
downloads episodes concurrently.

Usage:
    - Run the script with the URL of the anime page as a command-line argument.
    - It will create a directory structure in the 'Downloads' folder based on
      the anime name where each episode will be downloaded.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from pathlib import Path

import requests
from rich.console import Console
from rich.live import Live

from src.config import (
    DOWNLOAD_QUALITIES,
    HTTP_STATUS_OK,
    parse_arguments,
)
from src.crawler.crawler import Crawler
from src.crawler.crawler_utils import validate_url
from src.download_utils import (
    build_download_headers,
    candidate_download_url,
    get_episode_filename,
    remove_special_characters,
    run_in_parallel,
    save_file_with_progress,
)
from src.file_utils import (
    create_download_directory,
    filter_missing_episodes,
    get_download_directory,
)
from src.general_utils import (
    clear_terminal,
    fetch_page_httpx,
    prepare_cloudscraper_session,
)
from src.progress_utils import create_progress_bar, create_progress_table

logger = logging.getLogger(__name__)


def download_episode(
    download_link: str,
    download_path: str,
    episode_number: str,
    task_info: tuple,
    retries: int = 4,
) -> None:
    """Download an episode from /episode-videos/{id}/download with quality fallback."""
    for attempt in range(retries):
        try:
            scraper = prepare_cloudscraper_session()
            response = None

            for quality in DOWNLOAD_QUALITIES:
                download_response = scraper.get(
                    candidate_download_url(download_link, quality),
                    stream=True,
                    headers=build_download_headers(download_link),
                    timeout=20,
                    allow_redirects=True,
                )
                content_type = download_response.headers.get("Content-Type", "").lower()
                if (
                    download_response.status_code == HTTP_STATUS_OK
                    and "text/html" not in content_type
                ):
                    response = download_response
                    break

                download_response.close()

            if response is None:
                continue

        except requests.RequestException:
            logging.warning(
                "Attempt %d/%d failed for episode %s",
                attempt + 1,
                retries,
                episode_number,
            )
            if attempt < retries - 1:
                time.sleep(10 * (attempt + 1) + random.uniform(1, 2))  # noqa: S311

        else:
            with response:
                filename = get_episode_filename(
                    download_link,
                    response,
                ) or get_hls_episode_filename(download_path, episode_number)
                save_file_with_progress(
                    response,
                    Path(download_path) / filename,
                    task_info,
                )
            break


def get_hls_episode_filename(download_path: str, episode_number: str) -> str:
    """Build the file name of an episode downloaded from its HLS stream."""
    anime_name = remove_special_characters(Path(download_path).name.replace(" ", "_"))
    return f"{anime_name}_Ep_{episode_number.zfill(2)}.mp4"


def process_video_url(
    episode: tuple[str, str | None],
    download_path: str,
    task_info: tuple,
) -> None:
    """Download an episode from its direct download endpoint."""
    episode_number, video_url = episode
    if video_url is None:
        logging.error("Missing download URL for episode %s", episode_number)
        return

    download_episode(video_url, download_path, episode_number, task_info)


def download_anime(
    anime_name: str,
    episodes: list[tuple[str, str | None]],
    download_path: str,
) -> None:
    """Download episodes of a specified anime from provided video URLs."""
    job_progress = create_progress_bar()
    progress_table = create_progress_table(anime_name, job_progress)

    with Live(progress_table, refresh_per_second=10):
        run_in_parallel(process_video_url, episodes, job_progress, download_path)


# pylint: disable=too-many-arguments
async def process_anime_download(
    url: str,
    episodes_range: tuple = (None, None),
    episodes: list[int] | None = None,
    custom_path: str | None = None,
    language: str | None = None,
    *,
    overwrite: bool = False,
) -> None:
    """Process the download of an anime from the specified URL."""
    normalized_url = validate_url(url)
    soup = fetch_page_httpx(normalized_url)
    crawler = Crawler(
        url=normalized_url,
        episodes_range=episodes_range,
        episodes=episodes,
        soup=soup,
        language=language,
    )
    anime_name = crawler.extract_anime_name(soup, normalized_url)
    collected_episodes = await crawler.collect_episodes()
    if not collected_episodes:
        logger.warning(
            "No episodes available to download for '%s' in language '%s'.",
            anime_name,
            crawler.language,
        )
        return

    target_path = get_download_directory(anime_name, custom_path=custom_path)
    if not overwrite:
        collected_episodes, skipped_count = filter_missing_episodes(
            collected_episodes,
            target_path,
            language=crawler.language,
        )
        if skipped_count:
            Console().print(
                f"Skipping {skipped_count} already downloaded episode(s) "
                f"in {target_path}.",
            )
        if not collected_episodes:
            Console().print(
                f"All requested episodes for '{anime_name}' "
                f"({crawler.language}) are already downloaded.",
            )
            return

    download_path = create_download_directory(anime_name, custom_path=custom_path)
    download_anime(anime_name, collected_episodes, download_path)


def parse_episodes_list(episodes_raw: list[str] | None) -> list[int] | None:
    """Parse episode tokens into a sorted list of ints.

    Accepts tokens like ['1,3,7,12'] or ['1,', '3,', '7', '12'] or ['1', '3', '7'].
    """
    if episodes_raw is None:
        return None

    merged = ",".join(episodes_raw)
    return sorted(
        int(episode.strip()) for episode in merged.split(",") if episode.strip()
    )


async def main() -> None:
    """Execute the script to download anime episodes from a given AnimeUnity URL."""
    clear_terminal()
    args = parse_arguments()
    episodes = parse_episodes_list(args.episodes)
    await process_anime_download(
        args.url,
        episodes_range=(args.start, args.end),
        episodes=episodes,
        custom_path=args.custom_path,
        language=args.lang,
        overwrite=args.overwrite,
    )


if __name__ == "__main__":
    asyncio.run(main())
