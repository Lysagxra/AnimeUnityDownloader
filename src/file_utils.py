"""Utility functions for file input and output operations.

This module includes methods to read the contents of a file and to write content to a
file, with optional support for clearing the file.
"""

from __future__ import annotations

import logging
import os
import re
import sys
from pathlib import Path

from .config import (
    DOWNLOAD_FOLDER,
    EXISTING_EPISODE_PATTERN,
    LANGUAGE_ALIASES,
)


def read_file(filename: str) -> list[str]:
    """Read the contents of a file and returns a list of its lines."""
    with Path(filename).open("r", encoding="utf-8") as file:
        return file.read().splitlines()


def write_file(filename: str, content: str = "") -> None:
    """Write content to a specified file.

    If content is not provided, the file is cleared.
    """
    with Path(filename).open("w", encoding="utf-8") as file:
        file.write(content)


def sanitize_directory_name(directory_name: str) -> str:
    """Sanitize a given directory name.

    Replace invalid characters with underscores. Handles the invalid characters specific
    to Windows, macOS, and Linux.
    """
    invalid_chars_dict = {
        "nt": r'[\\/:*?"<>|]',  # Windows
        "posix": r"[/:]",  # macOS and Linux
    }
    invalid_chars = invalid_chars_dict.get(os.name)
    return re.sub(invalid_chars, "_", directory_name)


def get_download_directory(
    directory_name: str,
    custom_path: str | None = None,
) -> Path:
    """Compute the sanitized destination path without creating it."""
    sanitized_directory_name = sanitize_directory_name(directory_name)
    return (
        Path(custom_path) / DOWNLOAD_FOLDER / sanitized_directory_name
        if custom_path is not None
        else Path(DOWNLOAD_FOLDER) / sanitized_directory_name
    )


def create_download_directory(
    directory_name: str,
    custom_path: str | None = None,
) -> str:
    """Create a directory for downloads if it doesn't exist."""
    download_path = get_download_directory(
        directory_name,
        custom_path=custom_path,
    )

    try:
        download_path.mkdir(parents=True, exist_ok=True)

    except OSError as os_err:
        message = f"Error creating directory: {os_err}"
        logging.exception(message)
        sys.exit(1)

    return str(download_path)


def normalize_episode_number(episode_number: str) -> str:
    """Normalize an episode number string.

    Strips whitespace, lowercases, and converts float representations to remove
    leading zeros (e.g., '01' -> '1', '012.50' -> '12.5').
    """
    cleaned = episode_number.strip().lower()

    try:
        value = float(cleaned)

    except ValueError:
        return cleaned

    return str(int(value)) if value.is_integer() else f"{value:g}"


def _extract_file_language(tag: str | None) -> str | None:
    """Extract and normalize language from a file tag.

    Returns 'jpn' for SUB_ tags, or the mapped alias if available.
    """
    if not tag:
        return None

    lowered = tag.lower()
    if lowered.startswith("sub_"):
        return "jpn"

    return LANGUAGE_ALIASES.get(lowered, lowered)


def get_existing_episodes(
    download_path: Path | str,
    language: str | None = None,
) -> set[str]:
    """Get a set of existing episode numbers in the download directory."""
    path = Path(download_path)
    if not path.is_dir():
        return set()

    existing = set()
    for entry in path.iterdir():
        if not (entry.is_file() and entry.stat().st_size > 0):
            continue

        match = re.search(
            EXISTING_EPISODE_PATTERN,
            entry.name,
            re.IGNORECASE,
        )
        if not match:
            continue

        file_lang = _extract_file_language(match.group("tag"))
        target_lang = (
            LANGUAGE_ALIASES.get(language.lower(), language) if language else None
        )

        if (
            target_lang is not None
            and file_lang is not None
            and file_lang != target_lang
        ):
            continue

        existing.add(normalize_episode_number(match.group("number")))

    return existing


def filter_missing_episodes(
    episodes: list[tuple[str, str | None]],
    download_path: Path | str,
    language: str | None = None,
) -> tuple[list[tuple[str, str | None]], int]:
    """Filter out episodes that already exist in the download directory."""
    existing = get_existing_episodes(download_path, language=language)
    missing = [
        episode
        for episode in episodes
        if normalize_episode_number(episode[0]) not in existing
    ]
    return missing, len(episodes) - len(missing)
