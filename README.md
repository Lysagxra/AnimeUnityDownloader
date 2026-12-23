# AnimeUnity Downloader

> A Python-based tool for downloading anime series from AnimeUnity, featuring progress tracking for each episode. It efficiently extracts video URLs and manages downloads.

![Demo](https://github.com/Lysagxra/AnimeUnityDownloader/blob/8e274bdfb71f8fc714fa02322ec2b3eda61cce53/assets/demo.png)

## Features

- Downloads multiple episodes concurrently.
- Supports [batch downloading](https://github.com/Lysagxra/AnimeUnityDownloader?tab=readme-ov-file#batch-download) via a list of URLs.
- Supports downloading a [specified range of episodes](https://github.com/Lysagxra/AnimeUnityDownloader?tab=readme-ov-file#single-anime-download).
- Supports [custom download location](https://github.com/Lysagxra/AnimeUnityDownloader/tree/main?tab=readme-ov-file#file-download-location).
- Supports [audio language selection (SUB / DUB)](#language-selection-sub--dub) via `--lang` or automatic detection from episode URLs.
- Automatically skips episodes already downloaded for the selected language (use `--overwrite` to re-download).
- Tracks download progress with a progress bar.
- Automatically creates a directory structure for organized storage.

## Dependencies

- Python 3
- `requests` - for HTTP requests
- `BeautifulSoup` (bs4) - for HTML parsing
- `rich` - for progress display in terminal
- `fake_useragent` - for generating fake user agents for web scraping
- `httpx` - for making asynchronous HTTP requests
- `ffmpeg` - for downloading episodes available only as HLS streams (e.g. `brew install ffmpeg` on macOS)

<details>

<summary>Show directory structure</summary>

```
project-root/
├── helpers/
│ ├── crawlers/
│ │ ├── crawler.py        # Module for crawling tasks
│ │ └── crawler_utils.py  # Utilities for extracting media download links
│ ├── config.py           # Manages constants and settings used across the project
│ ├── download_utils.py   # Utilities for managing the download process
│ ├── file_utils.py       # Utilities for managing file operations
│ ├── general_utils.py    # Miscellaneous utility functions
│ └── progress_utils.py   # Tools for progress tracking and reporting
├── anime_downloader.py   # Module for downloading anime episodes
├── main.py               # Main script to run the downloader
└── URLs.txt              # Text file containing anime URLs
```

</details>

## Installation

1. Clone the repository:

```bash
git clone https://github.com/Lysagxra/AnimeUnityDownloader.git
```

2. Navigate to the project directory:

```bash
cd AnimeUnityDownloader
```

3. Install the required dependencies:

```bash
pip install -r requirements.txt
```

Or, if you use [uv](https://docs.astral.sh/uv/):

```bash
uv sync
```

Then prefix script commands with `uv run` (e.g., `uv run python3 anime_downloader.py ...`).

## Single Anime Download

To download a single anime, you can use the `anime_downloader.py` script.

### Usage

Run the script followed by the anime URL you want to download:

```bash
python3 anime_downloader.py <anime_url> [--start <start_episode>] [--end <end_episode>] [--episodes <episode_list>] [--lang <language>] [--overwrite]
```

- `<anime_url>`: The URL of the anime series.
- `--start <start_episode>`: The starting episode number (optional).
- `--end <end_episode>`: The ending episode number (optional).
- `--episodes <episode_list>`: Comma or space separated list of specific episode numbers to download.
- `--lang <language>`: Preferred audio language track (e.g., `ita`, `jpn`; aliases like `it`, `dub`, `ja`, `sub` are also supported). If omitted, the language is auto-detected from the anime or episode URL. Episodes missing the selected language are skipped with a warning.
- `--overwrite`: Re-download episodes even if matching files already exist in the download folder for the selected language. By default, already-downloaded episodes are skipped automatically (interrupted downloads are written to `.part` files and removed on failure).

### Examples

To download all episodes:
```bash
python3 anime_downloader.py https://www.animeunity.to/anime/1517-yuru-yuri
```

To download a specific range of episodes (e.g., episodes 5 to 10):
```bash
python3 anime_downloader.py https://www.animeunity.to/anime/1517-yuru-yuri --start 5 --end 10
```

To download episodes starting from a specific episode:
```bash
python3 anime_downloader.py https://www.animeunity.to/anime/1517-yuru-yuri --start 5
```
In this case, the script will download all episodes starting from the `--start` episode to the last episode.

To download episodes up to a certain episode:
```bash
python3 anime_downloader.py https://www.animeunity.to/anime/1517-yuru-yuri --end 10
```
In this case, the script will download all episodes starting from the first episode to the `--end` episode.

To download only specific episodes (e.g., episodes 3, 7, 12, and 15) add the `--episodes` flag and the list of episodes separated by comma or space or both

```bash
python3 anime_downloader.py https://www.animeunity.to/anime/1517-yuru-yuri --episodes 3,7,12,15
python3 anime_downloader.py https://www.animeunity.to/anime/1517-yuru-yuri --episodes 3 7 12 15
```

This is useful when you already have some episodes and only need to download the missing ones, avoiding re-downloading an entire range.

### Language Selection (SUB / DUB)

On the updated AnimeUnity interface, you can specify the audio language using `--lang` or by pasting a specific episode URL where the language is already selected.

To download Italian episodes using the anime series URL:
```bash
python3 anime_downloader.py https://animeunity.cv/anime/7784-ranma-2024-3 --lang ita
```

Alternatively, you can paste an episode URL directly after selecting Italian on AnimeUnity. This will automatically download the full series in that language:
```bash
python3 anime_downloader.py https://animeunity.cv/anime/7784-ranma-2024-3/110416
```

Note: The `--lang` flag overrides the language selected in the URL. For example, adding `--lang jpn` to an Italian episode URL will force the download of the Japanese track.

## Batch Download

### Usage

1. Create a `URLs.txt` file in the project root and list the anime URLs you want to download.

- Example of `URLs.txt`:

```
https://www.animeunity.to/anime/1517-yuru-yuri
https://www.animeunity.to/anime/3871-chainsaw-man
https://www.animeunity.to/anime/2598-made-in-abyss
```

- Ensure that each URL is on its own line without any extra spaces.
- You can add as many URLs as you need, following the same format.

2. Run the main script via the command line:

```bash
python3 main.py [--lang <language>] [--overwrite]
```

You can set the preferred audio language for all URLs in `URLs.txt` using the `--lang` flag:

```bash
python3 main.py --lang ita
```

When `--lang` is omitted, each URL in `URLs.txt` auto-detects its language from the linked anime/episode page (so pasting an Italian episode URL downloads the full series in Italian).

Note that adding `--overwrite` forces re-downloading existing episodes across all URLs in `URLs.txt`.

## File Download Location

If the `--custom-path <custom_path>` argument is used, the downloaded files will be saved in `<custom_path>/Downloads`. Otherwise, the files will be saved in a `Downloads` folder created within the script's directory

### Usage

```bash
python3 main.py --custom-path <custom_path>
```

### Example

```bash
python3 main.py --custom-path /path/to/external/drive
```
