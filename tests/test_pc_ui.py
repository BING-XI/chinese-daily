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
    assert not win.settings_btn.isVisible()  # hidden while sidebar is open to avoid duplicate controls

    # Compact width auto-hides the sidebar and restores the top-bar Settings button
    win.resize(820, 860)
    QApplication.processEvents()
    assert not win.sidebar.isVisible()
    assert win.settings_btn.isVisible()

    # Manual toggle overrides responsive hiding
    win.sidebar_btn.click()
    QApplication.processEvents()
    assert win.sidebar.isVisible()
    assert not win.settings_btn.isVisible()

    win.sidebar_btn.click()
    QApplication.processEvents()
    assert not win.sidebar.isVisible()
    assert win.settings_btn.isVisible()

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

    # Home dashboard has dense non-duplicated PC panels (overview & hardware live in sidebar)
    home_text = plain_texts(win.scroll.widget())
    assert "QUEUE BREAKDOWN" in home_text
    assert "UP NEXT IN THIS ROUND" in home_text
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
    from chinese_daily import sounds as snd

    assert "How to say" in res_text
    assert "ch (heard as q)" in res_text
    assert snd.notes().differ("ch", "q") in res_text
    assert snd.notes().sound("initial", "ch").made not in res_text


def test_word_list_filters_nfd_search_and_added_meaning_removal(app, tmp_path):
    from chinese_daily import meaning as mn

    store, win = make_win(app, tmp_path)
    day = store.study_day()
    # Learn 我 (due), 吃 (not due, strong), 女 (has ü -> test nv/nü search), and 地 (polyphone)
    nv = store.db.execute("SELECT id FROM c.words WHERE hanzi = '女'").fetchone()[0]
    di = store.db.execute("SELECT id FROM c.words WHERE hanzi = '地'").fetchone()[0]
    store.learn(WO, day - timedelta(days=5), half_life=2, days=1)  # due
    store.learn(CHI, day, half_life=30, days=5)                    # not due
    store.learn(nv, day, half_life=30, days=5)                     # has ü
    store.learn(di, day, half_life=30, days=5)                     # polyphone
    # Log 3 misses on 我 so it qualifies as a leech
    for _ in range(3):
        store.record_attempt(WO, day, 0.0, direction="read", practice=False)

    assert WO in store.leech_ids(day)
    assert store.count_readable_sentences(limit=5) >= 0

    # Added meaning add + remove round-trip
    store.add_meaning(WO, "myself")
    assert "myself" in store.word(WO).added
    store.remove_meaning(WO, "myself")
    assert "myself" not in store.word(WO).added

    win.show_word_list()
    toggles = {b.text(): b for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "toggle"}
    assert {"All", "Due", "Weak / Leeches", "HSK 1", "Polyphones"} <= set(toggles)

    toggles["Due"].click()
    assert WO in win.list_found and CHI not in win.list_found

    toggles["Weak / Leeches"].click()
    assert WO in win.list_found

    toggles["Polyphones"].click()
    assert di in win.list_found and WO not in win.list_found

    toggles["All"].click()
    # NFD search matches 女 via "nv", "nü", and "nu"
    for q in ("nv", "nü", "nu"):
        win.list_search = q
        win._fill_word_list()
        assert nv in win.list_found, q

    # Word detail page shows "Practice word" in the footer and starts a targeted reading test
    win.render_word(WO, back=win.render_word_list)
    pbtn = next(b for b in win.footer.findChildren(QPushButton) if "Practice word" in b.text())
    pbtn.click()
    assert win.page == "lesson" and any(w.id == WO for w in win.tested)


def test_settings_day_start_feed_validation_and_mid_round_notice(app, tmp_path, monkeypatch):
    from chinese_daily.settings_page import parse_feed_urls

    monkeypatch.setattr(translation, "server_models", lambda _s: [])
    valid, invalid = parse_feed_urls("https://www.qbitai.com/feed, bad-url, http://example.com/rss")
    assert valid == ["https://www.qbitai.com/feed", "http://example.com/rss"]
    assert invalid == ["bad-url"]

    store, win = make_win(app, tmp_path)
    store.learn(WO, store.study_day() - timedelta(days=3))
    win.session = None
    win.prepare()
    win.start()

    win.open_settings()
    form = win.scroll.widget().findChild(SettingsForm)
    assert form.day_start.value() == win.settings.day_starts_hour
    save_btn = next(b for b in win.footer.findChildren(QPushButton) if b.isVisibleTo(win) and b.text().startswith("Save"))
    assert save_btn.text() == "Save  ⏎"

    # Changing a round setting mid-lesson updates the Save label live without opening a modal popup
    form.words.set_value(win.settings.words_per_day + 5)
    assert "rebuild" in save_btn.text().lower()
    form.words.set_value(win.settings.words_per_day)
    assert save_btn.text() == "Save  ⏎"

    # Invalid RSS feed blocks saving
    form.news_feeds.setText("not-a-url")
    assert not form.valid()
    form.news_feeds.setText("https://www.qbitai.com/feed")
    assert form.valid()


def test_pad_nearest_hint_toolbar_and_stroke_log_rotation(app, tmp_path, monkeypatch):
    from chinese_daily import drawing as dr

    store = Store(progress_path=tmp_path / "p.sqlite")
    char = store.strokes("好")
    assert char is not None
    w = store.word("L1-0138")
    pad = dr.DrawingPad()
    pad.resize(1200, 700)
    pad.start([char], words=[1], labels=["hǎo"])

    # Nearest-open-stroke picks the unwritten stroke closest to the last drawn stroke
    far_k = len(char.medians) - 1
    assert pad._nearest_open_stroke(pad.boxes[0], list(char.medians[far_k])) == far_k

    # Pad bottom toolbar exposes Hint/Skip (autocorrect), Clear/Skip (freehand), and Next (answer) without altering _buttons()
    bar_names = [name for name, *_ in pad._pad_bar_buttons()]
    assert "Hint" in bar_names and "Skip" in bar_names
    assert all(name not in ("Hint", "Clear", "Next  ⏎") for name, *_ in pad._buttons())
    from types import SimpleNamespace

    pad.start([char], words=[1], labels=["hǎo"], whole=[True])
    pad.keys_to = SimpleNamespace(_enter=lambda: None)
    pad.boxes[0].inked.append(list(char.medians[0]))
    assert "Clear" in [name for name, *_ in pad._pad_bar_buttons()]
    pad.show_answer()
    assert any("Next" in name for name, *_ in pad._pad_bar_buttons())

    # Stroke log rotation moves oversized files to .jsonl.1
    log = tmp_path / "strokes.jsonl"
    log.write_text("x" * 200, encoding="utf-8")
    monkeypatch.setattr(dr, "STROKE_LOG", log)
    monkeypatch.setattr(dr, "STROKE_LOG_MAX", 100)
    pad._rotate_stroke_log()
    assert not log.exists()
    assert (tmp_path / "strokes.jsonl.1").read_text(encoding="utf-8") == "x" * 200
    pad.close()
