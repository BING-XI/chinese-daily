"""Tray icon, reminders, Task Manager badge and the single-instance entry point."""

from __future__ import annotations

import argparse
import getpass
import hashlib
import logging
import logging.handlers
import os
import sys
import threading
from datetime import datetime

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import badge, icons, theme
from .audio import Speech
from .microphone import Hearing, Microphone
from .translation import Marker
from .paths import APP_ID, APP_NAME, DATA, LOG_FILE, PROJECT, WINDOWS
from .settings import Settings
from .store import Store
from .window import LessonWindow

log = logging.getLogger("chinese-daily")
# A copy run with another data folder (CHINESE_DAILY_DATA, for testing) is a separate instance
# and leaves the Task Manager badge alone.
IS_MAIN_DATA = DATA == PROJECT / "data"
# one instance for each user: Windows has no user id, and its pipe names are shared by all users
USER = str(os.getuid()) if hasattr(os, "getuid") else hashlib.sha1(getpass.getuser().encode()).hexdigest()[:8]
SOCKET_NAME = f"{APP_ID}-{USER}" + ("" if IS_MAIN_DATA else "-" + hashlib.sha1(str(DATA).encode()).hexdigest()[:8])
# On Windows, the taskbar shows a window's own icon only for a process with an id of its own, and
# Python's icon otherwise.
WINDOWS_APP_ID = "ChineseDaily.ChineseDaily"


class TrayApp:
    def __init__(self, app: QApplication, show_window: bool):
        self.app = app
        self.settings = Settings.load()
        self.store = Store(day_start_hour=self.settings.day_starts_hour)
        self.speech = Speech(self.settings.voice)
        if hasattr(self.speech, "set_accent"):
            self.speech.set_accent(self.settings.word_accent)
        self.speech.configure(self.settings.volume, self.settings.audio_output)
        self.hour = ""
        self.another_hare()  # before the window is made, so that it shows this icon
        self.mic = Microphone(self.settings.microphone)
        self.hearing = Hearing()
        self.marker = Marker(self.settings)
        self.window = LessonWindow(self.store, self.settings, self.speech, self.mic, self.hearing, self.marker)
        self.window.status_changed.connect(self.refresh)

        self.tray = QSystemTrayIcon(self.icon_dot)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu()
        self.open_action = QAction("Open today's round", menu, triggered=self.open_window)
        menu.addAction(self.open_action)
        menu.addAction(QAction("Settings…", menu, triggered=self.open_settings))
        menu.addSeparator()
        menu.addAction(QAction("Quit", menu, triggered=self.quit))
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_activated)
        self.tray.messageClicked.connect(self.open_window)
        self.tray.show()

        self.server = QLocalServer()
        QLocalServer.removeServer(SOCKET_NAME)
        self.server.newConnection.connect(self._on_connection)
        self.server.listen(SOCKET_NAME)

        self.timer = QTimer(interval=60_000, timeout=self.tick)
        self.timer.start()
        self._shutting_down = False
        self.app.aboutToQuit.connect(self._shutdown_workers)
        QTimer.singleShot(20_000, self._remind)  # logging in after a reminder time nags soon after
        self.refresh()
        if show_window:
            self.open_window()
        else:
            # Make today's audio while the machine is idle after login.
            QTimer.singleShot(90_000, self._prefetch_today)

    # ------------------------------------------------------------ actions
    def open_window(self) -> None:
        self.window.open()

    def open_settings(self) -> None:
        """The settings page in the lesson window (which changes self.settings in place)."""
        self.window.open()
        self.window.render_settings()

    def _shutdown_workers(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        if IS_MAIN_DATA:
            badge.set_count(0)
        try:
            self.mic.stop()
        except Exception:
            pass
        # Shut down worker subprocesses in parallel so quit never hangs serially.
        threads = [
            threading.Thread(target=fn, daemon=True)
            for fn in (self.speech.shutdown, self.hearing.shutdown, self.marker.shutdown)
        ]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=3.5)

    def quit(self) -> None:
        self._shutdown_workers()
        self.tray.hide()
        self.app.quit()

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            # On Wayland, clicking the tray steals focus before this fires, so check visibility/minimised instead.
            if self.window.isVisible() and not self.window.isMinimized():
                self.window.hide()
            else:
                self.open_window()

    def _on_connection(self) -> None:
        sock = self.server.nextPendingConnection()
        if sock is None:
            return
        sock.waitForReadyRead(500)
        msg = bytes(sock.readAll()).decode(errors="replace").strip()
        if msg.startswith("grab "):
            ok = self.window.save_picture(msg[5:])
            sock.write(b"ok" if ok else b"failed")
            sock.waitForBytesWritten(1000)
        sock.disconnectFromServer()
        if msg != "tray" and not msg.startswith("grab "):
            self.open_window()

    def _prefetch_today(self) -> None:
        if not self.window.isVisible():
            try:
                from .tts import prefetch_list

                self.speech.prefetch(prefetch_list(self.settings, upcoming=20, store=self.store))
            except Exception:
                log.exception("prefetch failed")

    # ------------------------------------------------------------ state
    def another_hare(self) -> None:
        """Another Hare for the icons: a new one at each start, and at each hour after."""
        self.hour = datetime.now().strftime("%m%d%H")
        icons.choose(persist=IS_MAIN_DATA)
        self.icon_dot = icons.icon(dot=True)
        self.icon_plain = icons.icon(dot=False)
        self.app.setWindowIcon(self.icon_plain)
        if hasattr(self, "window"):
            self.window.refresh_seal()

    def refresh(self) -> None:
        st = self.store.status(self.settings.new_per_day, self.window.writing_possible(),
                               self.window.speaking_possible(), self.settings.words_per_day)
        waiting = not st.done
        self.tray.setIcon(self.icon_dot if waiting else self.icon_plain)
        streak = f"streak {st.streak} day{'s' * (st.streak != 1)}"
        if waiting:
            todo = self._todo(st) or "today's reading"
            self.tray.setToolTip(f"{APP_NAME}: {todo} waiting ({streak})")
        else:
            again = self.store.follow_ups(st.day)  # words learned today, to be read again later
            back = self.store.round_back(st.day)  # when the day's round comes back, with the words still due
            if again:
                at = again[0][1].astimezone().strftime("%H:%M")
                words = f"{len(again)} word{'s' * (len(again) != 1)}"
                self.tray.setToolTip(f"{APP_NAME}: done for now, {words} to read again from {at} ({streak})")
            elif (back is not None and back < self.store.day_end(st.day)
                  and self.store.due_ids(st.day, self.window.writing_possible(), self.window.speaking_possible())):
                at = max(back, self.store.now()).astimezone().strftime("%H:%M")
                self.tray.setToolTip(f"{APP_NAME}: done for now, next round at {at} ({streak})")
            else:
                self.tray.setToolTip(f"{APP_NAME}: done for today ({streak})")
        # The badge counts what's left; while the lesson waits it shows at least 1.
        if IS_MAIN_DATA:
            badge.set_count(max(st.left, 1) if waiting else 0)

    @staticmethod
    def _todo(st) -> str:
        """The words and comparisons of similar words left today ("3 words and 1 comparison")."""
        words = st.due + st.new_left + st.follow
        parts = [f"{words} word{'s' * (words != 1)}"] if words else []
        if st.similar:
            parts.append(f"{st.similar} comparison{'s' * (st.similar != 1)}")
        return " and ".join(parts)

    def tick(self) -> None:
        if datetime.now().strftime("%m%d%H") != self.hour:
            self.another_hare()
        if self.window.session and self.window.session.day != self.store.study_day():
            if not self.window.isVisible():
                self.window._reset_session()  # a new study day has started
            elif self.window.page in ("home", "done") and not self.window.ahead:
                self.window._reset_session()
                self.window.prepare()
        self.refresh()
        self._remind()

    @staticmethod
    def _study_minute(hour: int, minute: int, start_hour: int) -> int:
        """Minutes elapsed since the start of the study day (`start_hour`:00)."""
        return ((hour - start_hour) % 24) * 60 + minute

    def _remind(self) -> None:
        day = self.store.study_day()
        follow_due = self.store.follow_ups_due(day)
        if self.store.is_done(day) and not follow_due:
            return
        now = datetime.now()
        start_hour = self.settings.day_starts_hour
        now_rel = self._study_minute(now.hour, now.minute, start_hour)
        passed: list[tuple[int, str]] = []
        for slot in self.settings.reminder_times:
            try:
                parts = slot.split(":")
                if len(parts) != 2:
                    continue
                h, m = int(parts[0]), int(parts[1])
            except ValueError:
                continue
            if not (0 <= h <= 23 and 0 <= m <= 59):
                continue
            slot_rel = self._study_minute(h, m, start_hour)
            if now_rel >= slot_rel:
                passed.append((slot_rel, slot))
        if not passed:
            return
        passed.sort(key=lambda item: item[0])
        slots = [slot for _, slot in passed]
        for slot in slots[:-1]:
            self.store.claim_reminder(day, slot)  # missed earlier slots stay quiet
        unseen = not self.window.isVisible() or self.window.isMinimized()
        if self.store.claim_reminder(day, slots[-1]) and unseen:
            st = self.store.status(self.settings.new_per_day, self.window.writing_possible(),
                                   self.window.speaking_possible(), self.settings.words_per_day)
            if not (st.waiting or st.follow):  # nothing waiting to test
                return
            todo = self._todo(st)
            body = todo[:1].upper() + todo[1:] if todo else "Today's reading"
            body += " waiting."
            if st.streak:
                body += f" Streak: {st.streak} day{'s' * (st.streak != 1)}."
            self.tray.showMessage("学习时间: time for Chinese", body, self.icon_dot, 15_000)


def _setup_logging() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=500_000, backupCount=1)
    logging.basicConfig(level=logging.INFO, handlers=[handler],
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def wayland_display(env: dict[str, str]) -> str | None:
    """Return a live Wayland socket in XDG_RUNTIME_DIR when WAYLAND_DISPLAY names a stale one.
    Without this, Qt falls back to X11, where screens lack manufacturer names so the pen display
    is not detected. Returns None if the named socket exists or no fallback socket is found."""
    runtime = env.get("XDG_RUNTIME_DIR")
    named = env.get("WAYLAND_DISPLAY")
    if not runtime or env.get("XDG_SESSION_TYPE") != "wayland" or env.get("QT_QPA_PLATFORM", "wayland") != "wayland":
        return None
    if named and os.path.exists(os.path.join(runtime, named)):
        return None
    try:
        names = sorted(n for n in os.listdir(runtime) if n.startswith("wayland-") and not n.endswith(".lock"))
    except OSError:
        return None
    found = next((n for n in names if os.path.exists(os.path.join(runtime, n))), None)
    return found if found != named else None


def _grab(path: str) -> int:
    sock = QLocalSocket()
    sock.connectToServer(SOCKET_NAME)
    if not sock.waitForConnected(1000):
        print("Chinese Daily isn't running.", file=sys.stderr)
        return 1
    sock.write(f"grab {path}".encode())
    sock.waitForBytesWritten(1000)
    sock.waitForReadyRead(10_000)
    reply = bytes(sock.readAll()).decode(errors="replace")
    print(path if reply == "ok" else f"Couldn't save {path}", file=sys.stdout if reply == "ok" else sys.stderr)
    return 0 if reply == "ok" else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog=APP_ID)
    ap.add_argument("--tray", action="store_true", help="start in the tray without opening the window")
    ap.add_argument("--grab", metavar="PNG", help="ask the running app to save its window to this file")
    args = ap.parse_args(argv)
    _setup_logging()
    if display := wayland_display(dict(os.environ)):
        log.warning("WAYLAND_DISPLAY=%s has no socket; using %s", os.environ.get("WAYLAND_DISPLAY"), display)
        os.environ["WAYLAND_DISPLAY"] = display

    if WINDOWS:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)
    QGuiApplication.setDesktopFileName(APP_ID)
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)  # shown on notifications
    app.setApplicationDisplayName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    theme.substitute_fonts()
    if args.grab:
        return _grab(os.path.abspath(args.grab))

    # Use a per-instance lock file so concurrent launches cannot race and unlink each other's socket.
    lock = QLockFile(str(DATA / f"{SOCKET_NAME}.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        sock = QLocalSocket()
        sock.connectToServer(SOCKET_NAME)
        if sock.waitForConnected(500):
            sock.write(b"tray" if args.tray else b"show")
            sock.waitForBytesWritten(500)
            sock.disconnectFromServer()
        return 0

    tray_app = TrayApp(app, show_window=not args.tray)  # noqa: F841 (kept alive by the event loop)
    log.info("started on %s", app.platformName())
    try:
        return app.exec()
    finally:
        lock.unlock()


if __name__ == "__main__":
    sys.exit(main())
