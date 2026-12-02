"""Install the launcher (so the app can be pinned), the icon and the login autostart entry.

    venv/bin/python -I tools/install_desktop.py [--no-autostart]
"""

from __future__ import annotations

import argparse
import subprocess
import sys

from PySide6.QtGui import QGuiApplication

from chinese_daily import autostart, icons


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-autostart", action="store_true")
    args = ap.parse_args()
    app = QGuiApplication(["install"])  # noqa: F841 (needed to draw the icon)
    autostart.ICON_FILE.parent.mkdir(parents=True, exist_ok=True)
    icons.pin()
    print("icon:", autostart.ICON_FILE)
    print("launcher:", autostart.install_launcher())
    autostart.set_enabled(not args.no_autostart)
    print("autostart:", "on" if autostart.enabled() else "off", autostart.AUTOSTART / "chinese-daily.desktop")
    subprocess.run(["update-desktop-database", str(autostart.APPLICATIONS)], check=False)
    subprocess.run(["kbuildsycoca6"], check=False, capture_output=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
