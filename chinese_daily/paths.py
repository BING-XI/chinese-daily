"""Where everything lives. All program data stays in the visible data/ folder of the project."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
CONTENT_DIR = PROJECT / "content"
DATA = Path(os.environ.get("CHINESE_DAILY_DATA", PROJECT / "data"))
SOURCES = PROJECT / "data" / "sources"
CONTENT_DB = PROJECT / "data" / "content.sqlite"
PROGRESS_DB = DATA / "progress.sqlite"
SETTINGS_FILE = DATA / "settings.json"
AUDIO_DIR = PROJECT / "data" / "audio"
ICON_DIR = PROJECT / "data" / "hare-icons"
HARE_DIR = ICON_DIR / "implemented-hare-icons"  # the square icon pictures, one shown each hour
LOG_FILE = DATA / "chinese-daily.log"
VENV_PYTHON = PROJECT / "venv" / "bin" / "python"

APP_ID = "chinese-daily"  # desktop file name, Wayland app id, D-Bus badge URI
APP_NAME = "Chinese Daily"

LAUNCHER_ICON = ICON_DIR / f"{APP_ID}.png"  # what the pinned Task Manager shows: a Hare changed at each start
LAUNCHER_HARE = ICON_DIR / "launcher-hare.txt"  # the Hare it holds
