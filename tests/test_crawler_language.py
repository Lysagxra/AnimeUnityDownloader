"""Unit tests for crawler language handling and pagination logic."""

from __future__ import annotations

import argparse
import html
import json
import sys
import unittest
from unittest.mock import AsyncMock, Mock, patch

from bs4 import BeautifulSoup

from anime_downloader import process_anime_download
from src.config import setup_parser
from src.crawler.crawler import Crawler
from src.crawler.crawler_utils import normalize_language


def make_inertia_soup(props: dict) -> BeautifulSoup:
    """Build a minimal HTML page with an Inertia data-page attribute."""
    payload = json.dumps({"props": props})
    escaped = html.escape(payload, quote=True)
    markup = f'<div id="app" data-page="{escaped}"></div>'
    return BeautifulSoup(markup, "html.parser")


class TestLanguageNormalization(unittest.TestCase):
    """Tests for language normalization and related parsing helpers."""

    def test_normalize_language_aliases(self) -> None:
        """Verify normalize_language maps common aliases to canonical codes."""
        self.assertEqual(normalize_language("it"), "ita")
        self.assertEqual(normalize_language("ITA"), "ita")
        self.assertEqual(normalize_language("dub"), "ita")
        self.assertEqual(normalize_language("italian"), "ita")
        self.assertEqual(normalize_language("jp"), "jpn")
        self.assertEqual(normalize_language("ja"), "jpn")
        self.assertEqual(normalize_language("sub"), "jpn")
        self.assertEqual(normalize_language("  en "), "eng")
        self.assertEqual(normalize_language("fre"), "fre")

    def test_setup_parser_lang_flag(self) -> None:
        """Verify --lang defaults to None and parses correctly in both modes."""
        with patch.object(sys, "argv", ["prog"]):
            args = setup_parser().parse_args()
            self.assertIsNone(args.lang)

        with patch.object(sys, "argv", ["prog", "--lang", "ita"]):
            args = setup_parser().parse_args()
            self.assertEqual(args.lang, "ita")

        with patch.object(sys, "argv", ["prog", "https://example.com/anime/1-x"]):
            args = setup_parser(
                include_url=True, include_filters=True,
            ).parse_args()
            self.assertIsNone(args.lang)

        with patch.object(
            sys,
            "argv",
            [
                "prog",
                "https://example.com/anime/1-x",
                "--lang",
                "jpn",
            ],
        ):
            args = setup_parser(
                include_url=True, include_filters=True,
            ).parse_args()
            self.assertEqual(args.lang, "jpn")

    def test_extract_anime_name_from_episode_url(self) -> None:
        """Verify anime name extraction falls back to the URL slug."""
        soup = BeautifulSoup("", "html.parser")
        url = "https://animeunity.cv/anime/7784-ranma-2024-3/110416"
        self.assertEqual(
            Crawler.extract_anime_name(soup, url),
            "Ranma 2024 3",
        )


class TestCrawlerLanguageAndPagination(unittest.IsolatedAsyncioTestCase):
    """Tests for Crawler language selection and episode pagination."""

    @staticmethod
    def make_episode(ep_num: int, videos: list[dict]) -> dict:
        """Build a minimal episode record with the given video list."""
        return {
            "id": 1000 + ep_num,
            "number": str(ep_num),
            "videos": videos,
        }

    def _make_crawler(
        self,
        props: dict,
        language: str | None = None,
    ) -> Crawler:
        """Create a Crawler instance from the given Inertia props."""
        soup = make_inertia_soup(props)
        return Crawler(
            url="https://animeunity.cv/anime/1-test",
            episodes_range=(None, None),
            soup=soup,
            language=language,
        )

    async def test_autodetect_jpn_on_base_url(self) -> None:
        """Verify jpn is auto-detected from page props on a base URL."""
        ep1 = self.make_episode(
            1,
            [
                {"id": 101, "language": "ita", "is_hidden": False},
                {"id": 102, "language": "jpn", "is_hidden": False},
            ],
        )
        ep2 = self.make_episode(
            2,
            [
                {"id": 201, "language": "ita", "is_hidden": False},
                {"id": 202, "language": "jpn", "is_hidden": False},
            ],
        )
        props = {
            "anime": {"id": 1, "title": "Test"},
            "video": {"id": 10, "language": "jpn"},
            "loadedEpisodes": {
                "episodes": [ep1, ep2],
                "start": 1,
                "tab_size": 120,
                "total": 2,
            },
        }
        crawler = self._make_crawler(props)
        self.assertEqual(crawler.language, "jpn")
        episodes = await crawler.collect_episodes()
        self.assertEqual(
            [url for _, url in episodes],
            [
                "https://animeunity.cv/episode-videos/102/download",
                "https://animeunity.cv/episode-videos/202/download",
            ],
        )

    async def test_autodetect_ita_on_episode_url(self) -> None:
        """Verify ita is auto-detected from page props on an episode URL."""
        ep1 = self.make_episode(
            1,
            [
                {"id": 101, "language": "ita", "is_hidden": False},
                {"id": 102, "language": "jpn", "is_hidden": False},
            ],
        )
        ep2 = self.make_episode(
            2,
            [
                {"id": 201, "language": "ita", "is_hidden": False},
                {"id": 202, "language": "jpn", "is_hidden": False},
            ],
        )
        props = {
            "anime": {"id": 1, "title": "Test"},
            "video": {"id": 20, "language": "ita"},
            "loadedEpisodes": {
                "episodes": [ep1, ep2],
                "start": 1,
                "tab_size": 120,
                "total": 2,
            },
        }
        crawler = self._make_crawler(props)
        self.assertEqual(crawler.language, "ita")
        episodes = await crawler.collect_episodes()
        self.assertEqual(
            [url for _, url in episodes],
            [
                "https://animeunity.cv/episode-videos/101/download",
                "https://animeunity.cv/episode-videos/201/download",
            ],
        )

    async def test_explicit_language_overrides_url(self) -> None:
        """Verify an explicit --lang argument overrides the page language."""
        ep1 = self.make_episode(
            1,
            [
                {"id": 101, "language": "ita", "is_hidden": False},
                {"id": 102, "language": "jpn", "is_hidden": False},
            ],
        )
        ep2 = self.make_episode(
            2,
            [
                {"id": 201, "language": "ita", "is_hidden": False},
                {"id": 202, "language": "jpn", "is_hidden": False},
            ],
        )
        base_props = {
            "anime": {"id": 1, "title": "Test"},
            "video": {"id": 10, "language": "jpn"},
            "loadedEpisodes": {
                "episodes": [ep1, ep2],
                "start": 1,
                "tab_size": 120,
                "total": 2,
            },
        }
        crawler = self._make_crawler(base_props, language="ita")
        episodes = await crawler.collect_episodes()
        self.assertEqual(
            [url for _, url in episodes],
            [
                "https://animeunity.cv/episode-videos/101/download",
                "https://animeunity.cv/episode-videos/201/download",
            ],
        )

        episode_props = {
            "anime": {"id": 1, "title": "Test"},
            "video": {"id": 20, "language": "ita"},
            "loadedEpisodes": {
                "episodes": [ep1, ep2],
                "start": 1,
                "tab_size": 120,
                "total": 2,
            },
        }
        crawler = self._make_crawler(episode_props, language="jpn")
        episodes = await crawler.collect_episodes()
        self.assertEqual(
            [url for _, url in episodes],
            [
                "https://animeunity.cv/episode-videos/102/download",
                "https://animeunity.cv/episode-videos/202/download",
            ],
        )

    async def test_missing_language_skips_episode_with_warning(self) -> None:
        """Verify episodes lacking the preferred language are skipped."""
        ep1 = self.make_episode(
            1,
            [
                {"id": 101, "language": "ita", "is_hidden": False},
                {"id": 102, "language": "jpn", "is_hidden": False},
            ],
        )
        ep2 = self.make_episode(
            2,
            [{"id": 202, "language": "jpn", "is_hidden": False}],
        )
        props = {
            "anime": {"id": 1, "title": "Test"},
            "video": {"id": 10, "language": "jpn"},
            "loadedEpisodes": {
                "episodes": [ep1, ep2],
                "start": 1,
                "tab_size": 120,
                "total": 2,
            },
        }
        crawler = self._make_crawler(props, language="ita")
        with patch("rich.console.Console.print"), self.assertLogs(
            "src.crawler.crawler", level="WARNING",
        ) as log_ctx:
            episodes = await crawler.collect_episodes()

        self.assertEqual(len(episodes), 1)
        self.assertEqual(
            [url for _, url in episodes],
            ["https://animeunity.cv/episode-videos/101/download"],
        )
        self.assertTrue(
            any(
                "Episode 2" in msg and "ita" in msg and "skipping" in msg
                for msg in log_ctx.output
            ),
            f"No expected warning found: {log_ctx.output}",
        )

    async def test_process_anime_download_skips_dir_when_empty(self) -> None:
        """Verify no download directory is created when no episodes match."""
        ep1 = self.make_episode(
            1,
            [{"id": 102, "language": "jpn", "is_hidden": False}],
        )
        props = {
            "anime": {"id": 1, "title": "Test"},
            "video": {"id": 10, "language": "jpn"},
            "loadedEpisodes": {
                "episodes": [ep1],
                "start": 1,
                "tab_size": 120,
                "total": 1,
            },
        }
        soup = make_inertia_soup(props)
        args = argparse.Namespace(language="ita")

        with (
            patch(
                "anime_downloader.fetch_page_httpx",
                return_value=soup,
            ),
            patch(
                "anime_downloader.create_download_directory",
            ) as mock_create_dir,
            patch("anime_downloader.download_anime") as mock_dl,
            patch("rich.console.Console.print"),
            self.assertLogs("anime_downloader", level="WARNING") as log_ctx,
        ):
            await process_anime_download(
                "https://animeunity.cv/anime/1-test",
                args,
            )

        mock_create_dir.assert_not_called()
        mock_dl.assert_not_called()
        self.assertTrue(
            any("No episodes available" in msg for msg in log_ctx.output),
        )

    async def test_multitab_pagination_from_tab_two(self) -> None:
        """Verify pagination fetches missing tabs and deduplicates episodes."""
        loaded_episodes = [
            self.make_episode(
                num,
                [{"id": 1000 + num, "language": "jpn", "is_hidden": False}],
            )
            for num in range(121, 162)
        ]
        api_episodes = [
            self.make_episode(
                num,
                [{"id": 1000 + num, "language": "jpn", "is_hidden": False}],
            )
            for num in range(1, 121)
        ]
        props = {
            "anime": {"id": 1, "title": "Test"},
            "video": {"id": 10, "language": "jpn"},
            "loadedEpisodes": {
                "episodes": loaded_episodes,
                "start": 121,
                "tab_size": 120,
                "total": 161,
            },
        }
        mock_response = Mock()
        mock_response.json.return_value = {
            "episodes": api_episodes,
            "start": 1,
            "tab_size": 120,
            "total": 161,
        }

        with (
            patch(
                "src.crawler.crawler.fetch_with_retries",
                new_callable=AsyncMock,
                return_value=mock_response,
            ) as mock_fetch,
            patch("rich.console.Console.print"),
        ):
            crawler = self._make_crawler(props)
            episodes = await crawler.collect_episodes()

        self.assertEqual(len(episodes), 161)
        numbers = [num for num, _ in episodes]
        self.assertEqual(numbers, [str(i) for i in range(1, 162)])
        self.assertEqual(mock_fetch.call_count, 1)
        call_kwargs = mock_fetch.call_args.kwargs
        self.assertEqual(call_kwargs.get("params"), {"start": 1})

    async def test_selects_hidden_video_matching_language(self) -> None:
        """Verify hidden videos are selected if they match the language."""
        ep = self.make_episode(
            2,
            [
                {"id": 108584, "language": "ita", "is_hidden": True},
                {"id": 482, "language": "jpn", "is_hidden": False},
            ],
        )
        self.assertEqual(
            Crawler.extract_available_languages([ep]),
            ["ita", "jpn"],
        )
        props = {
            "anime": {"id": 22, "title": "Boruto"},
            "video": {"id": 108583, "language": "ita"},
            "loadedEpisodes": {
                "episodes": [ep],
                "start": 1,
                "tab_size": 120,
                "total": 1,
            },
        }
        crawler = self._make_crawler(props, language="ita")
        with patch("rich.console.Console.print"):
            episodes = await crawler.collect_episodes()
        self.assertEqual(
            episodes,
            [("2", "https://animeunity.cv/episode-videos/108584/download")],
        )

    async def test_prefers_visible_over_hidden_for_same_language(self) -> None:
        """Verify visible videos are preferred over hidden ones."""
        ep = self.make_episode(
            1,
            [
                {"id": 101, "language": "ita", "is_hidden": True},
                {"id": 102, "language": "ita", "is_hidden": False},
            ],
        )
        props = {
            "anime": {"id": 22, "title": "Boruto"},
            "video": {"id": 102, "language": "ita"},
            "loadedEpisodes": {
                "episodes": [ep],
                "start": 1,
                "tab_size": 120,
                "total": 1,
            },
        }
        crawler = self._make_crawler(props, language="ita")
        with patch("rich.console.Console.print"):
            episodes = await crawler.collect_episodes()
        self.assertEqual(
            episodes,
            [("1", "https://animeunity.cv/episode-videos/102/download")],
        )


if __name__ == "__main__":
    unittest.main()
