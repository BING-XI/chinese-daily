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


_MODEL_CACHE: dict[tuple[str, str], tuple[tuple[int, tuple[tuple[str, int], ...]], bool]] = {}


def model_cached(repo_id: str) -> bool:
    """Whether a Hugging Face model is in the cache (hf_hub_cache) with non-empty snapshot files.
    Positive hits are cached by the snapshots directory and immediate snapshot subdirs' mtime_ns
    to avoid repeated recursive filesystem walks; negative results are not cached so files written
    within the same coarse filesystem timestamp tick (e.g. Windows NTFS) are seen immediately."""
    snaps = hf_hub_cache() / ("models--" + repo_id.replace("/", "--")) / "snapshots"
    try:
        top_mtime = snaps.stat().st_mtime_ns
        sub_mtimes = tuple(sorted(
            (p.name, p.stat().st_mtime_ns) for p in snaps.iterdir() if p.is_dir()
        ))
    except OSError:
        return False
    sig = (top_mtime, sub_mtimes)
    key = (repo_id, str(snaps))
    cached = _MODEL_CACHE.get(key)
    if cached is not None and cached[0] == sig:
        return cached[1]
    found = False
    for name, _ in sub_mtimes:
        snap = snaps / name
        try:
            if any(p.is_file() and p.stat().st_size > 0 for p in snap.rglob("*")):
                found = True
                break
        except OSError:
            continue
    if found:
        _MODEL_CACHE[key] = (sig, True)
    else:
        _MODEL_CACHE.pop(key, None)
    return found
