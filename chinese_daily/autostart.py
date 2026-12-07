"""The launcher entry (for pinning to the Task Manager) and the login autostart entry: .desktop files
on Linux, and on Windows (since 2026-12-07, for friends there) shortcuts in the Start menu and in its
Startup folder, which start the app with pythonw, Python without a console window."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .paths import APP_ID, APP_NAME, LAUNCHER_ICON, PROJECT, WINDOWS

if WINDOWS:
    APPLICATIONS = (Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
                    / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    AUTOSTART = APPLICATIONS / "Startup"
    EXECUTABLE = PROJECT / "venv" / "Scripts" / "pythonw.exe"
    ENTRY = f"{APP_NAME}.lnk"
else:
    APPLICATIONS = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "applications"
    AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart"
    EXECUTABLE = PROJECT / "venv" / "bin" / APP_ID
    ENTRY = f"{APP_ID}.desktop"
ICON_FILE = LAUNCHER_ICON
WINDOWS_ICON = LAUNCHER_ICON.with_suffix(".ico")  # a shortcut's icon must be an .ico file

# PowerShell that saves a shortcut, given its parts in the environment, so that no path can break
# its quoting
SHORTCUT = (
    "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:CD_LINK); "
    "$s.TargetPath = $env:CD_TARGET; $s.Arguments = $env:CD_ARGS; $s.WorkingDirectory = $env:CD_DIR; "
    "$s.Description = $env:CD_DESC; if ($env:CD_ICON) { $s.IconLocation = $env:CD_ICON }; $s.Save()"
)
DESCRIPTION = "A daily Chinese lesson: reading, writing and speaking tests"


def _entry(extra_args: str = "") -> str:
    exec_line = f'"{EXECUTABLE}"' + (f" {extra_args}" if extra_args else "")
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        "GenericName=Chinese reading lessons\n"
        f"Comment={DESCRIPTION}\n"
        f"Exec={exec_line}\n"
        f"Icon={ICON_FILE}\n"
        "Terminal=false\n"
        "Categories=Education;Languages;\n"
        "Keywords=Chinese;Mandarin;hanzi;HSK;flashcards;\n"
        f"StartupWMClass={APP_ID}\n"
        "SingleMainWindow=true\n"
    )


def shortcut_parts(path: Path, extra_args: str = "") -> dict[str, str]:
    """What a Windows shortcut holds (the environment SHORTCUT reads): pythonw running the app."""
    return {
        "CD_LINK": str(path),
        "CD_TARGET": str(EXECUTABLE),
        "CD_ARGS": " ".join(["-m", "chinese_daily.app", *extra_args.split()]),
        "CD_DIR": str(PROJECT),
        "CD_DESC": DESCRIPTION,
        "CD_ICON": str(WINDOWS_ICON) if WINDOWS_ICON.exists() else "",
    }


def _shortcut(path: Path, extra_args: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", SHORTCUT],
                   env={**os.environ, **shortcut_parts(path, extra_args)}, check=True, capture_output=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def install_launcher() -> Path:
    path = APPLICATIONS / ENTRY
    if WINDOWS:
        _shortcut(path)
    else:
        APPLICATIONS.mkdir(parents=True, exist_ok=True)
        path.write_text(_entry(), encoding="utf-8")
    return path


def enabled() -> bool:
    return (AUTOSTART / ENTRY).exists()


def set_enabled(on: bool) -> None:
    path = AUTOSTART / ENTRY
    if not on:
        path.unlink(missing_ok=True)
    elif WINDOWS:
        _shortcut(path, "--tray")
    else:
        AUTOSTART.mkdir(parents=True, exist_ok=True)
        path.write_text(_entry("--tray") + "X-KDE-autostart-phase=2\n", encoding="utf-8")
