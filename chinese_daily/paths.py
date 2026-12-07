"""Where everything lives. All program data stays in the visible data/ folder of the project."""

from __future__ import annotations

import os
from pathlib import Path

WINDOWS = os.name == "nt"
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
# the project's own Python, which runs the speech processes: in venv\Scripts on Windows
VENV_PYTHON = PROJECT / "venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")

APP_ID = "chinese-daily"  # desktop file name, Wayland app id, D-Bus badge URI
APP_NAME = "Chinese Daily"

LAUNCHER_ICON = ICON_DIR / f"{APP_ID}.png"  # what the pinned Task Manager shows: a Hare changed at each start
LAUNCHER_HARE = ICON_DIR / "launcher-hare.txt"  # the Hare it holds


def hf_hub_cache() -> Path:
    """The Hugging Face model cache, where the speech models are looked for as huggingface_hub
    finds it: HF_HUB_CACHE, else HF_HOME's hub folder, else ~/.cache/huggingface/hub (under
    XDG_CACHE_HOME where that is set). Until 2026-12-07 only HF_HOME was looked in, which a
    friend's Windows machine doesn't set, so its speaking tests never came."""
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"])
    home = os.environ.get("HF_HOME") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "huggingface")
    return Path(home) / "hub"


def model_cached(repo_id: str) -> bool:
    """Whether a Hugging Face model is in the cache (hf_hub_cache)."""
    return (hf_hub_cache() / ("models--" + repo_id.replace("/", "--"))).is_dir()
