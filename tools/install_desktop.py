"""Install the launcher (so the app can be pinned), the icon and the login autostart entry. On Windows,
shortcuts in the Start menu and its Startup folder, with an .ico of the icon.

    venv/bin/python -I tools/install_desktop.py [--no-autostart]
    venv\\Scripts\\python -I tools\\install_desktop.py [--no-autostart]      (Windows)
"""

from __future__ import annotations

import argparse
import subprocess
import sys

from PySide6.QtGui import QGuiApplication

from chinese_daily import autostart, icons, theme
from chinese_daily.paths import WINDOWS


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-autostart", action="store_true")
    args = ap.parse_args()
    app = QGuiApplication(["install"])  # noqa: F841 (needed to draw the icon)
    theme.substitute_fonts()  # the 学 tile in a font Windows has
    autostart.ICON_FILE.parent.mkdir(parents=True, exist_ok=True)
    icons.pin()
    if WINDOWS:  # the Hare shown at the start, or the 学 tile without Hare pictures
        icons.draw(256, dot=False).save(str(autostart.WINDOWS_ICON), "ICO")
        print("icon:", autostart.WINDOWS_ICON)
    else:
        print("icon:", autostart.ICON_FILE)
    print("launcher:", autostart.install_launcher())
    autostart.set_enabled(not args.no_autostart)
    print("autostart:", "on" if autostart.enabled() else "off", autostart.AUTOSTART / autostart.ENTRY)
    if not WINDOWS:
        subprocess.run(["update-desktop-database", str(autostart.APPLICATIONS)], check=False)
        subprocess.run(["kbuildsycoca6"], check=False, capture_output=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
