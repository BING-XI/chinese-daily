"""Where everything lives. All program data stays in the visible data/ folder of the project."""

from __future__ import annotations

import os
from pathlib import Path

WINDOWS = os.name == "nt"
PROJECT = Path(__file__).resolve().parent.parent
CONTENT_DIR = PROJECT / "content"
DATA = Path(os.environ.get("CHINESE_DAILY_DATA") or (PROJECT / "data"))
IS_MAIN_DATA = DATA.resolve() == (PROJECT / "data").resolve()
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
    """Return the Hugging Face Hub cache directory (HF_HUB_CACHE, HF_HOME/hub, or XDG/default)."""
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"])
    home = os.environ.get("HF_HOME") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "huggingface")
    return Path(home) / "hub"


def model_cached(repo_id: str) -> bool:
    """Whether a Hugging Face model is in the cache (hf_hub_cache) with non-empty snapshot files."""
    snaps = hf_hub_cache() / ("models--" + repo_id.replace("/", "--")) / "snapshots"
    if not snaps.is_dir():
        return False
    for snap in snaps.iterdir():
        if not snap.is_dir():
            continue
        try:
            if any(p.is_file() and p.stat().st_size > 0 for p in snap.rglob("*")):
                return True
        except OSError:
            continue
    return False
