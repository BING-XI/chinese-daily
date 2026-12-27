"""Tests for the desktop PC layout: persistent sidebar, home dashboard, mid-test Settings,
live speaking microphone bar, inline speaking sound tips, and single-word memory telemetry."""

from __future__ import annotations

import os
import re
from datetime import timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QPushButton  # noqa: E402

from chinese_daily import audio, microphone, speaking, translation  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.session import Step  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.settings_page import SettingsForm  # noqa: E402
from chinese_daily.store import Store  # noqa: E402
from chinese_daily.window import LessonWindow  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

WO, CHI = "L1-0380", "L1-0046"  # 我, 吃


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class DummySpeech:
    def __getattr__(self, _name):
        return lambda *a, **k: False


class FakeMic(QObject):
    utterance = Signal(object, str)
    level = Signal(float, bool)

    def __init__(self):
        super().__init__()
        self.listening = False
        self.configured: list[str] = []

    def configure(self, device: str) -> None:
        self.configured.append(device)

    def start(self) -> bool:
        self.listening = True
        return True

    def stop(self) -> None:
        self.listening = False


class FakeHearing(QObject):
    heard = Signal(int, object, str)
    failed = Signal(int, str)

    def available(self) -> bool:
        return True

    def warm(self) -> None:
        pass

    def judge(self, *_a, **_k) -> int:
        return 1


def plain_texts(widget) -> str:
    return re.sub(r"<[^>]+>", "", " ".join(w.text() for w in widget.findChildren(QLabel)))


def click_footer(win: LessonWindow, prefix: str) -> None:
    btn = next(
        b for b in win.footer.findChildren(QPushButton)
        if b.isVisibleTo(win) and b.text().startswith(prefix)
    )
    btn.click()


def make_win(app, tmp_path, *, settings: Settings | None = None, mic=None, ear=None) -> tuple[Store, LessonWindow]:
    store = Store(progress_path=tmp_path / "p.sqlite")
    win = LessonWindow(
        store,
        settings or Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False, set_up=True),
        DummySpeech(),
        mic=mic,
        hearing=ear,
    )
    win.showNormal()
    win.resize(1320, 880)
    win.prepare()
    QApplication.processEvents()
    return store, win


def test_sidebar_responsive_and_manual_toggle(app, tmp_path):
    store, win = make_win(app, tmp_path)
    store.learn(WO, store.study_day() - timedelta(days=3))
    win.session = None
    win.prepare()
    QApplication.processEvents()

    assert win.sidebar.isVisible()
    assert win.settings_btn.isVisible()

    # Compact width auto-hides the sidebar
    win.resize(820, 860)
    QApplication.processEvents()
    assert not win.sidebar.isVisible()

    # Manual toggle overrides responsive hiding
    win.sidebar_btn.click()
    QApplication.processEvents()
    assert win.sidebar.isVisible()

    win.sidebar_btn.click()
    QApplication.processEvents()
    assert not win.sidebar.isVisible()

    # Setup page hides sidebar and settings button
    win.render_setup()
    QApplication.processEvents()
    assert not win.sidebar.isVisible()
    assert not win.settings_btn.isVisible()


def test_sidebar_hardware_readout_and_mid_test_locking(app, tmp_path, monkeypatch):
    monkeypatch.setattr(microphone, "active_description", lambda cfg="": (cfg or "Default: USB Mic", True))
    monkeypatch.setattr(audio, "active_output_description", lambda cfg="": cfg or "Default: Built-in Audio")
    monkeypatch.setattr(translation, "server_models", lambda _s: [])

    store, win = make_win(
        app, tmp_path,
        settings=Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False,
                          grading_model="qwen3:8b", set_up=True),
    )
    store.learn(WO, store.study_day() - timedelta(days=3))
    win.session = None
    win.prepare()
    QApplication.processEvents()

    side_text = plain_texts(win.sidebar)
    assert "Default: USB Mic" in side_text
    assert "Default: Built-in Audio" in side_text
    assert "qwen3:8b" in side_text

    # Home dashboard has dense PC panels
    home_text = plain_texts(win.scroll.widget())
    assert "QUEUE BREAKDOWN" in home_text
    assert "STUDY OVERVIEW" in home_text
    assert "HARDWARE & ENGINE" in home_text
    assert "PRONUNCIATION COURSE" in home_text

    # Start unanswered reading test: navigation away is locked, Settings & Guide remain open
    win.start()
    QApplication.processEvents()
    assert not win.sidebar.nav_buttons["words"].isEnabled()
    assert not win.sidebar.nav_buttons["news"].isEnabled()
    assert not win.sidebar.nav_buttons["sounds"].isEnabled()
    assert win.sidebar.nav_buttons["settings"].isEnabled()
    assert win.sidebar.nav_buttons["guide"].isEnabled()
    assert win.sidebar.nav_buttons["pinyin"].isEnabled()

    # Open Settings directly from sidebar mid-test -> Cancel restores unanswered input intact
    win.inputs[0][0].fill("wo3")
    win.sidebar.nav_buttons["settings"].click()
    assert win.page == "settings"
    assert "ACTIVE HARDWARE & ENGINE" in plain_texts(win.scroll.widget())
    click_footer(win, "Cancel")
    assert win.page == "lesson" and win.results is None and win.inputs[0][0].text() == "wo3"

    # Answer and check -> single-word result shows Memory & schedule and unlocks sidebar navigation
    win.inputs[0][1][0].setText("I")
    win.shown_at -= 2
    win._check()
    QApplication.processEvents()
    res_text = plain_texts(win.scroll.widget())
    assert "MEMORY & SCHEDULE" in res_text
    assert "half-life" in res_text
    assert win.sidebar.nav_buttons["sounds"].isEnabled()
    assert win.sidebar.nav_buttons["news"].isEnabled()

    # Jump to Sounds from checked result, then return via Back to the exact checked result
    win.sidebar.nav_buttons["sounds"].click()
    assert win.page == "sounds"
    click_footer(win, "Back")
    assert win.page == "lesson" and win.results is not None


def test_speaking_test_mic_bar_mid_test_switch_and_sound_tips(app, tmp_path, monkeypatch):
    from chinese_daily import settings_page

    devs = [("hw:mic1", "USB Podcast Mic"), ("hw:mic2", "Desk Headset")]
    monkeypatch.setattr(microphone, "connected", lambda: True)
    monkeypatch.setattr(microphone, "inputs", lambda: devs)
    monkeypatch.setattr(settings_page, "inputs", lambda: devs)
    monkeypatch.setattr(
        microphone, "active_description",
        lambda cfg="": (dict(devs).get(cfg, "Default: USB Podcast Mic"), True),
    )
    monkeypatch.setattr(translation, "server_models", lambda _s: [])
    monkeypatch.setattr(Settings, "save", lambda self, *_a, **_k: None)

    mic = FakeMic()
    ear = FakeHearing()
    store, win = make_win(
        app, tmp_path,
        settings=Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=True,
                          microphone="hw:mic1", set_up=True),
        mic=mic, ear=ear,
    )
    day = store.study_day()
    store.learn(CHI, day - timedelta(days=3))
    store.learn(CHI, day - timedelta(days=3), direction="speak")
    win.session = None
    win.prepare()
    win.session.queue = [Step("test", CHI, direction="speak")]
    win.start()
    QApplication.processEvents()

    # Speaking test shows live micbar with active device name
    micbar = win.scroll.widget().findChild(QFrame, "micbar")
    assert micbar is not None
    assert "USB Podcast Mic" in plain_texts(micbar)
    assert mic.listening

    # Live mic level drives sidebar meter
    mic.level.emit(0.65, True)
    assert win.sidebar.mic_meter.value() == 65

    # Switch mic mid-speaking-test via Switch mic button -> saves, stays in session, restarts new mic
    old_session = win.session
    switch_btn = next(b for b in micbar.findChildren(QPushButton) if "Switch mic" in b.text())
    switch_btn.click()
    assert win.page == "settings"
    assert not mic.listening

    form = win.scroll.widget().findChild(SettingsForm)
    idx = form.microphone.findData("hw:mic2")
    assert idx >= 0
    form.microphone.setCurrentIndex(idx)
    click_footer(win, "Save")
    QApplication.processEvents()

    assert win.page == "lesson" and win.session is old_session
    assert win.settings.microphone == "hw:mic2"
    assert mic.configured[-1] == "hw:mic2"
    assert mic.listening
    micbar_after = win.scroll.widget().findChild(QFrame, "micbar")
    assert "Desk Headset" in plain_texts(micbar_after)

    # Speaking result with missed initial/final/tone renders inline "How to say" tips from sounds.toml
    heard = speaking.Heard(
        pinyin=store.word(CHI).pinyin,
        syllables=[speaking.Said(
            initial="q", final="i", tone=2,
            initial_ok=False, final_ok=False, tone_ok=False,
            initial_p=0.1, final_p=0.1, tone_p=0.1,
        )],
        found=True,
    )
    win.spoken = [(heard, "")]
    win.utterances = []
    win._check()
    QApplication.processEvents()
    res_text = plain_texts(win.scroll.widget())
    assert "How to say" in res_text
    assert "ch" in res_text
