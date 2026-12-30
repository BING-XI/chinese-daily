"""Hermetic offscreen unit tests for badge.py, app.py (TrayApp), autostart.py, and tools/install_desktop.py."""

from __future__ import annotations

import importlib
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QObject, QSize, Signal  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QSystemTrayIcon  # noqa: E402

from chinese_daily import app as app_module  # noqa: E402
from chinese_daily import autostart, badge, icons  # noqa: E402
from chinese_daily.paths import APP_ID, APP_NAME, CONTENT_DB  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import Store  # noqa: E402

WO, NI = "L1-0380", "L1-0271"  # 我, 你


@pytest.fixture
def qt_app():
    return QApplication.instance() or QApplication([])


# ---------------------------------------------------------------- badge.py
def test_badge_set_count_linux_dbus_and_windows_and_unavailable_bus(monkeypatch):
    from PySide6.QtDBus import QDBusConnection

    sent: list = []

    class FakeBus:
        def __init__(self, ok: bool = True):
            self.ok = ok

        def send(self, msg) -> bool:
            sent.append(msg)
            return self.ok

    # Windows branch returns False immediately without touching D-Bus
    monkeypatch.setattr(badge, "WINDOWS", True)
    assert badge.set_count(0) is False
    assert badge.set_count(5) is False
    assert sent == []

    # Linux D-Bus branch sends expected Unity LauncherEntry signal payload
    monkeypatch.setattr(badge, "WINDOWS", False)
    monkeypatch.setattr(QDBusConnection, "sessionBus", staticmethod(lambda: FakeBus(ok=True)))
    assert badge.set_count(0) is True
    assert badge.set_count(5) is True
    assert len(sent) == 2
    assert sent[0].path() == badge.PATH
    assert sent[0].interface() == "com.canonical.Unity.LauncherEntry"
    assert sent[0].member() == "Update"
    assert sent[0].arguments() == [f"application://{APP_ID}.desktop", {"count": 0, "count-visible": False}]
    assert sent[1].arguments() == [f"application://{APP_ID}.desktop", {"count": 5, "count-visible": True}]

    # Unavailable D-Bus returns False cleanly without crashing
    monkeypatch.setattr(QDBusConnection, "sessionBus", staticmethod(lambda: FakeBus(ok=False)))
    assert badge.set_count(3) is False


# ---------------------------------------------------------------- app.py (TrayApp)
class _FakeSpeech:
    def __init__(self, _voice: str = ""):
        self.shutdown_called = 0
        self.stops = 0

    def configure(self, _volume: int, _output: str) -> None:
        pass

    def stop(self) -> None:
        self.stops += 1

    def shutdown(self) -> None:
        self.shutdown_called += 1

    def __getattr__(self, _name: str):
        return lambda *a, **k: False


class _FakeMic(QObject):
    utterance = Signal(object)
    level = Signal(float, bool)

    def __init__(self, _device: str = ""):
        super().__init__()
        self.listening = False
        self.stop_called = 0

    def configure(self, _device: str) -> None:
        pass

    def stop(self) -> None:
        self.stop_called += 1
        self.listening = False


class _FakeHearing(QObject):
    heard = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self):
        super().__init__()
        self.shutdown_called = 0

    def available(self) -> bool:
        return False

    def warm(self) -> None:
        pass

    def shutdown(self) -> None:
        self.shutdown_called += 1


class _FakeMarker(QObject):
    graded = Signal(int, object)

    def __init__(self, _settings=None):
        super().__init__()
        self.shutdown_called = 0

    def available(self) -> bool:
        return False

    def shutdown(self) -> None:
        self.shutdown_called += 1


class _FakeTray(QObject):
    Trigger = QSystemTrayIcon.Trigger
    DoubleClick = QSystemTrayIcon.DoubleClick
    activated = Signal(object)
    messageClicked = Signal()

    def __init__(self, icon):
        super().__init__()
        self.icon = icon
        self.tooltip = ""
        self.menu = None
        self.shown = False
        self.hidden = False
        self.messages: list[tuple[str, str]] = []

    def setIcon(self, icon) -> None:
        self.icon = icon

    def setToolTip(self, tip: str) -> None:
        self.tooltip = tip

    def setContextMenu(self, menu) -> None:
        self.menu = menu

    def show(self) -> None:
        self.shown = True

    def hide(self) -> None:
        self.hidden = True

    def showMessage(self, title: str, body: str, _icon=None, _ms: int = 0) -> None:
        self.messages.append((title, body))


class _FakeServer(QObject):
    newConnection = Signal()

    @staticmethod
    def removeServer(_name: str) -> None:
        pass

    def listen(self, name: str) -> bool:
        self.name = name
        return True


class _FakeTimer:
    def __init__(self, interval: int = 0, timeout=None):
        self.interval = interval
        self.timeout = timeout
        self.started = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.started = False

    @staticmethod
    def singleShot(_ms: int, _fn) -> None:
        pass


def _make_tray_app(qt_app, tmp_path, monkeypatch, *, now_dt: datetime, is_main_data: bool = False,
                   reminder_times: list[str] | None = None, day_starts_hour: int = 4,
                   learn_words: tuple[str, ...] = (WO,)):
    current = [now_dt]

    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            dt = current[0]
            return dt.astimezone(tz) if tz is not None else dt

    def clock() -> datetime:
        return current[0].astimezone().astimezone(timezone.utc)

    store = Store(progress_path=tmp_path / "p.sqlite", day_start_hour=day_starts_hour, clock=clock)
    day = store.study_day()
    for wid in learn_words:
        store.learn(wid, day - timedelta(days=3))

    settings = Settings(
        new_per_day=0,
        sentences_per_day=0,
        drawing=False,
        speech=False,
        set_up=True,
        day_starts_hour=day_starts_hour,
        reminder_times=list(reminder_times) if reminder_times is not None else ["09:00", "21:00", "01:00"],
    )

    badge_calls: list[int] = []
    choose_calls: list[bool | None] = []
    pin_calls: list = []

    monkeypatch.setattr(app_module, "datetime", FakeDatetime)
    monkeypatch.setattr(app_module, "IS_MAIN_DATA", is_main_data)
    monkeypatch.setattr(app_module.Settings, "load", classmethod(lambda cls: settings))
    monkeypatch.setattr(app_module, "Store", lambda day_start_hour=4: store)
    monkeypatch.setattr(app_module, "Speech", _FakeSpeech)
    monkeypatch.setattr(app_module, "Microphone", _FakeMic)
    monkeypatch.setattr(app_module, "Hearing", _FakeHearing)
    monkeypatch.setattr(app_module, "Marker", _FakeMarker)
    monkeypatch.setattr(app_module, "QSystemTrayIcon", _FakeTray)
    monkeypatch.setattr(app_module, "QLocalServer", _FakeServer)
    monkeypatch.setattr(app_module, "QTimer", _FakeTimer)
    monkeypatch.setattr(app_module.badge, "set_count", lambda count: badge_calls.append(count) or True)

    monkeypatch.setattr(icons, "HARE_DIR", tmp_path / "no_hares")
    monkeypatch.setattr(icons, "LAUNCHER_ICON", tmp_path / "launcher.png")
    monkeypatch.setattr(icons, "LAUNCHER_HARE", tmp_path / "launcher-hare")
    monkeypatch.setattr(icons, "_shown", None)
    monkeypatch.setattr(icons, "_opened", False)
    orig_choose = icons.choose
    orig_pin = icons.pin
    monkeypatch.setattr(icons, "pin", lambda hare=None: pin_calls.append(hare) or orig_pin(hare))
    monkeypatch.setattr(icons, "choose", lambda persist=None: choose_calls.append(persist) or orig_choose(persist=persist))

    tray_app = app_module.TrayApp(qt_app, show_window=False)
    return tray_app, current, store, badge_calls, choose_calls, pin_calls


@pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")
def test_tray_app_remind_study_day_relative_late_night_slots(qt_app, tmp_path, monkeypatch):
    # Study day starts at 04:00; "01:00" is late night (21h into study day), NOT 01:00 before 05:00!
    tray_app, current, store, _badges, _choose, _pin = _make_tray_app(
        qt_app, tmp_path, monkeypatch,
        now_dt=datetime(2026, 11, 23, 5, 0),
        reminder_times=["09:00", "21:00", "01:00"],
        day_starts_hour=4,
    )
    assert not tray_app.window.isVisible()

    # At 05:00: none of 09:00, 21:00, 01:00 have passed yet in the study day starting at 04:00
    tray_app._remind()
    assert tray_app.tray.messages == []

    # At 09:30: 09:00 fires once
    current[0] = datetime(2026, 11, 23, 9, 30)
    tray_app._remind()
    assert len(tray_app.tray.messages) == 1
    assert "waiting" in tray_app.tray.messages[-1][1].lower()
    # Calling again at 09:35 does not repeat
    current[0] = datetime(2026, 11, 23, 9, 35)
    tray_app._remind()
    assert len(tray_app.tray.messages) == 1

    # At 22:00: 21:00 fires
    current[0] = datetime(2026, 11, 23, 22, 0)
    tray_app._remind()
    assert len(tray_app.tray.messages) == 2

    # At 01:15 next calendar morning (still same study day!): 01:00 fires
    current[0] = datetime(2026, 11, 24, 1, 15)
    tray_app._remind()
    assert len(tray_app.tray.messages) == 3

    # Once the day is completed, no further reminders fire
    store.complete_day(store.study_day())
    current[0] = datetime(2026, 11, 24, 2, 0)
    tray_app.settings.reminder_times.append("02:00")
    tray_app._remind()
    assert len(tray_app.tray.messages) == 3


@pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")
def test_tray_app_tick_rollover_hidden_idle_and_active_lesson(qt_app, tmp_path, monkeypatch):
    tray_app, current, store, _badges, _choose, _pin = _make_tray_app(
        qt_app, tmp_path, monkeypatch, now_dt=datetime(2026, 11, 23, 10, 0),
    )
    # 1. Hidden with a prepared session: study-day rollover resets session to None
    tray_app.window.prepare()
    assert tray_app.window.session is not None
    assert not tray_app.window.isVisible()
    current[0] = datetime(2026, 11, 24, 10, 0)
    tray_app.tick()
    assert tray_app.window.session is None

    # 2. Visible & idle on Home: rollover resets and prepares a new session for the new day
    tray_app.open_window()
    assert tray_app.window.isVisible() and tray_app.window.page == "home"
    old_session = tray_app.window.session
    current[0] = datetime(2026, 11, 25, 10, 0)
    tray_app.tick()
    assert tray_app.window.session is not None and tray_app.window.session is not old_session
    assert tray_app.window.session.day == store.study_day()

    # 3. Visible & mid-lesson: rollover does NOT wipe active test!
    tray_app.window.start()
    assert tray_app.window.page == "lesson"
    active_session = tray_app.window.session
    current[0] = datetime(2026, 11, 26, 10, 0)
    tray_app.tick()
    assert tray_app.window.page == "lesson" and tray_app.window.session is active_session
    tray_app.window.hide()


@pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")
def test_tray_app_open_window_another_hare_refresh_and_quit(qt_app, tmp_path, monkeypatch):
    # Non-main data instance: another_hare passes persist=False and never pins launcher icon or sets badge
    tray_app, current, store, badge_calls, choose_calls, pin_calls = _make_tray_app(
        qt_app, tmp_path, monkeypatch,
        now_dt=datetime(2026, 11, 23, 10, 0),
        is_main_data=False,
        learn_words=(WO, NI),
    )
    assert choose_calls == [False]
    assert pin_calls == []
    assert badge_calls == []

    # open_window preserves an active test page and typed text across hide/reopen
    tray_app.open_window()
    tray_app.window.start()
    assert tray_app.window.page == "lesson" and tray_app.window.inputs
    pbox, mboxes = tray_app.window.inputs[0]
    pbox.setText("wo3")
    mboxes[0].setText("me")
    tray_app.window.hide()
    tray_app.open_window()
    assert tray_app.window.page == "lesson"
    assert tray_app.window.inputs[0][0].text() == "wo3"
    assert tray_app.window.inputs[0][1][0].text() == "me"

    # another_hare updates hour and icon without persisting when not IS_MAIN_DATA
    current[0] = datetime(2026, 11, 23, 11, 0)
    tray_app.another_hare()
    assert tray_app.hour == "112311"
    assert choose_calls == [False, False]
    assert pin_calls == []

    # Switch to IS_MAIN_DATA=True to verify refresh() tooltip + badge count + quit() clean shutdown
    monkeypatch.setattr(app_module, "IS_MAIN_DATA", True)
    tray_app.refresh()
    assert "2 words waiting" in tray_app.tray.tooltip
    assert tray_app.tray.icon is tray_app.icon_dot
    assert badge_calls[-1] == 2

    # Completing the day while due words remain shows "done for now, next round at ..." and clears badge
    day = store.study_day()
    store.complete_day(day)
    tray_app.refresh()
    assert "done for now, next round at" in tray_app.tray.tooltip
    assert tray_app.tray.icon is tray_app.icon_plain
    assert badge_calls[-1] == 0

    # Once all due words are also passed for the day, tooltip switches to "done for today"
    for wid in (WO, NI):
        store.learn(wid, day, half_life=8, days=4)
    tray_app.refresh()
    assert "done for today" in tray_app.tray.tooltip
    assert tray_app.tray.icon is tray_app.icon_plain
    assert badge_calls[-1] == 0

    # quit() cleans up badge, speech, mic, hearing, marker, tray, and quits app
    quit_called = []
    monkeypatch.setattr(qt_app, "quit", lambda: quit_called.append(True))
    tray_app.quit()
    assert badge_calls[-1] == 0
    assert tray_app.speech.shutdown_called == 1
    assert tray_app.mic.stop_called == 1
    assert tray_app.hearing.shutdown_called == 1
    assert tray_app.marker.shutdown_called == 1
    assert tray_app.tray.hidden is True
    assert quit_called == [True]
    tray_app.window.hide()


# ---------------------------------------------------------------- autostart.py
def test_autostart_linux_entry_xdg_fallback_and_toggle(tmp_path, monkeypatch):
    # Empty XDG_DATA_HOME / XDG_CONFIG_HOME must fall back to ~/.local/share and ~/.config
    from chinese_daily import paths

    fake_home = tmp_path / "home"
    monkeypatch.setattr(paths, "WINDOWS", False)
    monkeypatch.setenv("XDG_DATA_HOME", "")
    monkeypatch.setenv("XDG_CONFIG_HOME", "")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    importlib.reload(autostart)
    try:
        assert autostart.APPLICATIONS == fake_home / ".local/share" / "applications"
        assert autostart.AUTOSTART == fake_home / ".config" / "autostart"
    finally:
        monkeypatch.undo()
        importlib.reload(autostart)

    apps_dir = tmp_path / "apps"
    auto_dir = tmp_path / "autostart"
    icon_file = tmp_path / "icon.png"
    exe_file = tmp_path / "venv" / "bin" / APP_ID
    monkeypatch.setattr(autostart, "WINDOWS", False)
    monkeypatch.setattr(autostart, "APPLICATIONS", apps_dir)
    monkeypatch.setattr(autostart, "AUTOSTART", auto_dir)
    monkeypatch.setattr(autostart, "ICON_FILE", icon_file)
    monkeypatch.setattr(autostart, "EXECUTABLE", exe_file)
    monkeypatch.setattr(autostart, "ENTRY", f"{APP_ID}.desktop")

    entry = autostart._entry()
    assert f"Name={APP_NAME}" in entry
    assert "GenericName=Chinese language practice" in entry
    assert f"Comment={autostart.DESCRIPTION}" in entry
    assert f'Exec="{exe_file}"\n' in entry
    assert f"Icon={icon_file}\n" in entry
    assert "--tray" not in entry

    tray_entry = autostart._entry("--tray")
    assert f'Exec="{exe_file}" --tray\n' in tray_entry

    launcher = autostart.install_launcher()
    assert launcher == apps_dir / f"{APP_ID}.desktop"
    assert launcher.read_text(encoding="utf-8") == entry

    assert autostart.enabled() is False
    autostart.set_enabled(True)
    assert autostart.enabled() is True
    auto_text = (auto_dir / f"{APP_ID}.desktop").read_text(encoding="utf-8")
    assert f'Exec="{exe_file}" --tray\n' in auto_text
    assert "X-KDE-autostart-phase=2" in auto_text

    autostart.set_enabled(False)
    assert autostart.enabled() is False
    autostart.set_enabled(False)  # idempotent when already absent


@pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")
def test_tray_wayland_toggle_minimized_reminders_and_caches(qt_app, tmp_path, monkeypatch):
    from chinese_daily import paths, sounds

    tray_app, current, store, _badges, _choose, _pin = _make_tray_app(
        qt_app, tmp_path, monkeypatch,
        now_dt=datetime(2026, 11, 23, 10, 0),
        reminder_times=["09:00", "11:00"],
        day_starts_hour=4,
    )
    # Visible & unminimized -> tray click hides; hidden -> tray click opens
    tray_app.open_window()
    assert tray_app.window.isVisible() and not tray_app.window.isMinimized()
    tray_app._on_activated(app_module.QSystemTrayIcon.Trigger)
    assert not tray_app.window.isVisible()
    tray_app._on_activated(app_module.QSystemTrayIcon.Trigger)
    assert tray_app.window.isVisible()

    # Minimized window still receives scheduled reminders
    tray_app.window.showMinimized()
    assert tray_app.window.isMinimized()
    tray_app._remind()
    assert len(tray_app.tray.messages) == 1

    # Completed day with a due follow-up still receives a follow-up reminder
    store.complete_day(store.study_day())
    monkeypatch.setattr(store, "follow_ups_due", lambda _day: [WO])
    current[0] = datetime(2026, 11, 23, 11, 15)
    tray_app._remind()
    assert len(tray_app.tray.messages) == 2
    assert "again" in tray_app.tray.messages[-1][1].lower() or "waiting" in tray_app.tray.messages[-1][1].lower()
    tray_app.window.hide()

    # paths.model_cached() caches and invalidates when snapshots mtime changes
    fake_cache = tmp_path / "hf_cache"
    monkeypatch.setattr(paths, "hf_hub_cache", lambda: fake_cache)
    paths._MODEL_CACHE.clear()
    assert paths.model_cached("org/demo") is False
    snap = fake_cache / "models--org--demo" / "snapshots" / "abc"
    snap.mkdir(parents=True)
    (snap / "weights.bin").write_bytes(b"ok")
    assert paths.model_cached("org/demo") is True

    # sounds.tally() returns consistent results across cached repeated calls
    log = tmp_path / "speech.jsonl"
    log.write_text("", encoding="utf-8")
    sounds._TALLY_CACHE.clear()
    a = sounds.tally(log, store.study_day())
    b = sounds.tally(log, store.study_day())
    assert a == b and len(sounds._TALLY_CACHE) == 1


# ---------------------------------------------------------------- tools/install_desktop.py
def test_install_desktop_writes_fallback_icon_launcher_and_respects_no_autostart(qt_app, tmp_path, monkeypatch):
    tools_dir = str(Path(__file__).resolve().parent.parent / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import install_desktop

    icon_file = tmp_path / "data" / "icon.png"
    apps_dir = tmp_path / "applications"
    auto_dir = tmp_path / "autostart"
    empty_hares = tmp_path / "hares_empty"
    empty_hares.mkdir()

    monkeypatch.setattr(install_desktop, "WINDOWS", False)
    monkeypatch.setattr(install_desktop, "QGuiApplication", lambda _argv: qt_app)
    monkeypatch.setattr(autostart, "WINDOWS", False)
    monkeypatch.setattr(autostart, "ICON_FILE", icon_file)
    monkeypatch.setattr(autostart, "APPLICATIONS", apps_dir)
    monkeypatch.setattr(autostart, "AUTOSTART", auto_dir)
    monkeypatch.setattr(autostart, "ENTRY", f"{APP_ID}.desktop")
    monkeypatch.setattr(icons, "HARE_DIR", empty_hares)
    monkeypatch.setattr(icons, "LAUNCHER_ICON", icon_file)
    monkeypatch.setattr(icons, "LAUNCHER_HARE", tmp_path / "data" / "launcher-hare")
    monkeypatch.setattr(icons, "_shown", None)
    monkeypatch.setattr(icons, "_opened", False)

    ran_cmds: list[list[str]] = []
    monkeypatch.setattr(install_desktop.subprocess, "run", lambda cmd, **_kw: ran_cmds.append(list(cmd)))

    # Default run: writes fallback 学 PNG, launcher, and autostart entry
    monkeypatch.setattr(sys, "argv", ["install_desktop.py"])
    assert install_desktop.main() == 0
    assert icon_file.exists()
    img = QImage(str(icon_file))
    assert not img.isNull() and img.size() == QSize(256, 256)
    assert (apps_dir / f"{APP_ID}.desktop").exists()
    assert autostart.enabled() is True
    assert "--tray" in (auto_dir / f"{APP_ID}.desktop").read_text(encoding="utf-8")
    assert any(cmd[0] == "update-desktop-database" for cmd in ran_cmds)

    # Re-run with --no-autostart: removes autostart entry while keeping launcher & icon
    monkeypatch.setattr(sys, "argv", ["install_desktop.py", "--no-autostart"])
    assert install_desktop.main() == 0
    assert icon_file.exists()
    assert (apps_dir / f"{APP_ID}.desktop").exists()
    assert autostart.enabled() is False
