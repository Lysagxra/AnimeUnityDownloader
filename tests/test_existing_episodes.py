"""Tests for existing-episode skipping, --overwrite, and atomic .part downloads."""

from __future__ import annotations

import argparse
import html
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

from bs4 import BeautifulSoup

import anime_downloader
from src.config import setup_parser
from src.download_utils import save_file_with_progress
from src.file_utils import (
    filter_missing_episodes,
    get_existing_episodes,
    normalize_episode_number,
)


def make_inertia_soup(props: dict[str, Any]) -> BeautifulSoup:
    """Build a minimal Inertia-style HTML page for testing."""
    escaped = html.escape(json.dumps({"props": props}), quote=True)
    return BeautifulSoup(
        f'<div id="app" data-page="{escaped}"></div>',
        "html.parser",
    )


class TestExistingEpisodes(unittest.TestCase):
    """Tests for existing-episode detection and filtering."""

    def test_normalize_episode_number(self) -> None:
        """Verify normalization of various episode number formats."""
        self.assertEqual(normalize_episode_number("01"), "1")
        self.assertEqual(normalize_episode_number("001"), "1")
        self.assertEqual(normalize_episode_number("1"), "1")
        self.assertEqual(normalize_episode_number("012.50"), "12.5")
        self.assertEqual(normalize_episode_number("12.5"), "12.5")
        self.assertEqual(normalize_episode_number("OVA"), "ova")
        self.assertEqual(normalize_episode_number(" 003 "), "3")

    def test_get_existing_episodes_filters_by_language(self) -> None:
        """Verify language filtering and exclusion of empty/partial files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            (base / "Boruto_Ep_01_ITA.mp4").write_bytes(b"data")
            (base / "Boruto_Ep_02_SUB_ITA.mp4").write_bytes(b"data")
            (base / "Boruto_Ep_03.mp4").write_bytes(b"data")
            (base / "Boruto_Ep_04_ITA.mp4").write_bytes(b"")
            (base / "Boruto_Ep_05_ITA.mp4.part").write_bytes(b"data")

            ita = get_existing_episodes(tmpdir, language="ita")
            self.assertEqual(ita, {"1", "3"})

            jpn = get_existing_episodes(tmpdir, language="jpn")
            self.assertEqual(jpn, {"2", "3"})

            missing = get_existing_episodes(Path(tmpdir) / "missing", language="ita")
            self.assertEqual(missing, set())

    def test_filter_missing_episodes(self) -> None:
        """Verify that existing episodes are filtered out correctly."""
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            (base / "BORUTO_Ep_01_ITA.mp4").write_bytes(b"data")
            (base / "BORUTO_Ep_30_ITA.mp4").write_bytes(b"data")
            (base / "BORUTO_Ep_180_ITA.mp4").write_bytes(b"data")
            (base / "BORUTO_Ep_02_SUB_ITA.mp4").write_bytes(b"data")

            episodes = [
                ("1", "u1"),
                ("2", "u2"),
                ("30", "u30"),
                ("179", "u179"),
                ("180", "u180"),
            ]
            missing, skipped_count = filter_missing_episodes(
                episodes,
                tmpdir,
                language="ita",
            )

            self.assertEqual([ep[0] for ep in missing], ["2", "179"])
            self.assertEqual(skipped_count, 3)

    def test_setup_parser_overwrite_flag(self) -> None:
        """Verify --overwrite flag defaults to False and can be set to True."""
        with patch.object(sys, "argv", ["prog"]):
            args = setup_parser().parse_args()
            self.assertFalse(args.overwrite)

        with patch.object(sys, "argv", ["prog", "--overwrite"]):
            args = setup_parser().parse_args()
            self.assertTrue(args.overwrite)

        with patch.object(sys, "argv", ["prog", "https://example.com/anime/1-test"]):
            args = setup_parser(include_url=True, include_filters=True).parse_args()
            self.assertFalse(args.overwrite)

        with patch.object(
            sys,
            "argv",
            ["prog", "https://example.com/anime/1-test", "--overwrite"],
        ):
            args = setup_parser(include_url=True, include_filters=True).parse_args()
            self.assertTrue(args.overwrite)


class TestAtomicDownloadAndSkipFlow(unittest.IsolatedAsyncioTestCase):
    """Tests for atomic .part downloads and skip/overwrite flow."""

    def test_save_file_with_progress_atomic_success(self) -> None:
        """Verify successful download writes final file and removes .part."""
        response = Mock()
        response.headers = {"Content-Length": "5"}
        response.iter_content.return_value = [b"hello"]
        task_info = (Mock(), Mock(), Mock())

        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "test.mp4"
            save_file_with_progress(response, target, task_info)

            self.assertTrue(target.exists())
            self.assertEqual(target.read_bytes(), b"hello")
            part_name = f"{target.name}.part"
            self.assertFalse(target.with_name(part_name).exists())

    def test_save_file_with_progress_cleans_part_on_error(self) -> None:
        """Verify .part file is cleaned up when download fails."""
        response = Mock()
        response.headers = {"Content-Length": "7"}

        def iter_content(**_kwargs: object):
            yield b"partial"
            raise RuntimeError("boom")

        response.iter_content.side_effect = iter_content
        task_info = (Mock(), Mock(), Mock())

        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "test.mp4"
            with self.assertRaises(RuntimeError):
                save_file_with_progress(response, target, task_info)

            self.assertFalse(target.exists())
            part_name = f"{target.name}.part"
            self.assertFalse(target.with_name(part_name).exists())

    async def test_process_anime_download_skips_and_overwrites(self) -> None:
        """Verify skip behavior and overwrite flow in process_anime_download."""
        props = {
            "anime": {"id": 22, "title": "Boruto"},
            "video": {"id": 108583, "language": "ita"},
            "loadedEpisodes": {
                "episodes": [
                    {
                        "id": 1001,
                        "number": "1",
                        "videos": [
                            {"id": 108583, "language": "ita", "is_hidden": False},
                        ],
                    },
                    {
                        "id": 1002,
                        "number": "2",
                        "videos": [
                            {"id": 108584, "language": "ita", "is_hidden": True},
                        ],
                    },
                ],
                "start": 1,
                "tab_size": 120,
                "total": 2,
            },
        }
        soup = make_inertia_soup(props)

        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir) / "Downloads" / "Boruto"
            base.mkdir(parents=True)
            (base / "BORUTO_Ep_01_ITA.mp4").write_bytes(b"data")
            (base / "BORUTO_Ep_02_ITA.mp4").write_bytes(b"data")

            args = argparse.Namespace(
                custom_path=tmpdir,
                language="ita",
            )

            with patch.object(
                anime_downloader,
                "fetch_page_httpx",
                return_value=soup,
            ):
                with patch.object(anime_downloader, "download_anime") as mock_dl:
                    with patch("rich.console.Console.print"):
                        await anime_downloader.process_anime_download(
                            "https://animeunity.cv/anime/22-boruto",
                            args,
                        )
                        mock_dl.assert_not_called()

            with patch.object(
                anime_downloader,
                "fetch_page_httpx",
                return_value=soup,
            ):
                with patch.object(anime_downloader, "download_anime") as mock_dl:
                    with patch("rich.console.Console.print"):
                        await anime_downloader.process_anime_download(
                            "https://animeunity.cv/anime/22-boruto",
                            args,
                            overwrite=True,
                        )
                        mock_dl.assert_called_once()
                        episodes_arg = mock_dl.call_args.args[1]
                        self.assertEqual(len(episodes_arg), 2)


if __name__ == "__main__":
    unittest.main()
