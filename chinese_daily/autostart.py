"""The launcher entry (for pinning to the Task Manager) and the login autostart entry."""

from __future__ import annotations

import os
from pathlib import Path

from .paths import APP_ID, APP_NAME, LAUNCHER_ICON, PROJECT

APPLICATIONS = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "applications"
AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart"
EXECUTABLE = PROJECT / "venv" / "bin" / APP_ID
ICON_FILE = LAUNCHER_ICON


def _entry(extra_args: str = "") -> str:
    exec_line = f'"{EXECUTABLE}"' + (f" {extra_args}" if extra_args else "")
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        "GenericName=Chinese reading lessons\n"
        "Comment=A daily Chinese lesson: reading, writing and speaking tests\n"
        f"Exec={exec_line}\n"
        f"Icon={ICON_FILE}\n"
        "Terminal=false\n"
        "Categories=Education;Languages;\n"
        "Keywords=Chinese;Mandarin;hanzi;HSK;flashcards;\n"
        f"StartupWMClass={APP_ID}\n"
        "SingleMainWindow=true\n"
    )


def install_launcher() -> Path:
    APPLICATIONS.mkdir(parents=True, exist_ok=True)
    path = APPLICATIONS / f"{APP_ID}.desktop"
    path.write_text(_entry(), encoding="utf-8")
    return path


def enabled() -> bool:
    return (AUTOSTART / f"{APP_ID}.desktop").exists()


def set_enabled(on: bool) -> None:
    path = AUTOSTART / f"{APP_ID}.desktop"
    if on:
        AUTOSTART.mkdir(parents=True, exist_ok=True)
        path.write_text(_entry("--tray") + "X-KDE-autostart-phase=2\n", encoding="utf-8")
    else:
        path.unlink(missing_ok=True)
