"""Install the desktop launcher, icon, and optional login autostart entry (Linux and Windows).

    venv/bin/python -I tools/install_desktop.py [--no-autostart]
    venv\\Scripts\\python -I tools\\install_desktop.py [--no-autostart]      (Windows)
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtGui import QGuiApplication  # noqa: E402

from chinese_daily import autostart, icons, theme  # noqa: E402
from chinese_daily.paths import WINDOWS  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-autostart", action="store_true")
    args = ap.parse_args()
    app = QGuiApplication(["install"])  # noqa: F841 (needed to draw the icon)
    theme.substitute_fonts()  # ensures the 学 tile uses an installed CJK font on Windows
    autostart.ICON_FILE.parent.mkdir(parents=True, exist_ok=True)
    pinned = icons.pin()
    if WINDOWS:  # the chosen Hare, or the 学 tile fallback when Hare pictures are absent
        icons.draw(256, dot=False).save(str(autostart.WINDOWS_ICON), "ICO")
        print("icon:", autostart.WINDOWS_ICON)
    else:
        if pinned is None:
            icons.draw(256, dot=False).save(str(autostart.ICON_FILE), "PNG")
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
