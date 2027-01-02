"""Regression tests for Phase 2 UI, lifecycle, shortcut, state, async, Decision A2, and copy fixes."""

from __future__ import annotations

import inspect
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QEvent, QObject, Qt, Signal  # noqa: E402
from PySide6.QtGui import QKeyEvent, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QGridLayout, QLabel, QPushButton  # noqa: E402

from chinese_daily import course as crs  # noqa: E402
from chinese_daily import guide, pinyin_help, speaking, theme, translation  # noqa: E402
from chinese_daily.app import TrayApp  # noqa: E402
from chinese_daily.drawing import DrawingResult  # noqa: E402
from chinese_daily.markup import Answer, BoxMark, CourseRun  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.pinyin_boxes import PinyinBoxes  # noqa: E402
from chinese_daily.session import Step  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.settings_page import SettingsForm, parse_reminder_times  # noqa: E402
from chinese_daily.store import Store  # noqa: E402
from chinese_daily.widgets import FittedButton, InfoDialog  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

WO, NI, TA, HAO = "L1-0380", "L1-0271", "L1-0354", "L1-0138"  # 我, 你, 他, 好
HAISHI, XIEXIE, DIYI = "L1-0133", "L1-0410", "L2-0071"  # 还是, 谢谢, 第一


class FakeSpeech:
    def __init__(self):
        self.played: list[tuple] = []
        self.played_files: list[list[str]] = []
        self.stops = 0

    def play(self, *args):
        self.played.append(args)
        return True

    def play_all(self, refs):
        self.played.append(("all", list(refs)))
        return True

    def play_files(self, files):
        self.played_files.append(list(files))
        return True

    def stop(self):
        self.stops += 1

    def __getattr__(self, _name):
        return lambda *a, **k: False


class FakeCutter:
    def __init__(self):
        self.speaking = False

    def reset(self):
        self.speaking = False


class FakeMic(QObject):
    utterance = Signal(object)
    level = Signal(float, bool)

    def __init__(self, start_ok: bool = True):
        super().__init__()
        self.listening = False
        self.start_ok = start_ok
        self.starts = 0
        self.stops = 0
        self.cutter = FakeCutter()

    def configure(self, _name: str) -> None:
        pass

    def start(self) -> bool:
        self.starts += 1
        if not self.start_ok:
            self.listening = False
            return False
        self.listening = True
        return True

    def stop(self) -> None:
        if self.listening:
            self.stops += 1
        self.listening = False

    def flush(self) -> None:
        pass


class FakeHearing(QObject):
    heard = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self):
        super().__init__()
        self.n = 0
        self.asked: list[tuple[int, str, str]] = []
        self.files: dict[int, str] = {}

    def available(self) -> bool:
        return True

    def warm(self) -> None:
        pass

    def ask(self, _samples, pinyin: str, word_id: str = "", **_kw) -> int:
        self.n += 1
        self.asked.append((self.n, pinyin, word_id))
        self.files[self.n] = f"/tmp/rec-{self.n}.wav"
        return self.n

    def log_answer(self, *_a, **_k) -> None:
        pass


class FakeMarker(QObject):
    graded = Signal(int, object)

    def __init__(self):
        super().__init__()
        self.n = 0

    def available(self) -> bool:
        return True

    def warm(self) -> None:
        pass

    def prepare(self, _zh: str, _en: str) -> None:
        pass

    def ask(self, _zh: str, _en: str, _typed: str) -> int:
        self.n += 1
        return self.n


class Clock:
    def __init__(self, dt: datetime | None = None):
        self.t = (dt or datetime(2026, 11, 23, 10, 0)).astimezone().astimezone(timezone.utc)

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **kw) -> None:
        self.t += timedelta(**kw)


def make_window(app, store, settings=None, speech=None, mic=None, ear=None, marker=None, open_now=True):
    from chinese_daily import window as window_module

    s = settings or Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False, set_up=True)
    win = window_module.LessonWindow(store, s, speech or FakeSpeech(), mic=mic, hearing=ear, marker=marker)
    win.resize(1200, 900)
    if open_now:
        win.open()
    return win


def page_text(win) -> str:
    w = win.scroll.widget()
    if w is None:
        return ""
    return re.sub(r"<[^>]+>", "", " ".join(lab.text() for lab in w.findChildren(QLabel)))


def footer_buttons(win) -> list[QPushButton]:
    QApplication.processEvents()
    return [b for b in win.footer.findChildren(QPushButton) if b.isVisibleTo(win)]


def footer_texts(win) -> list[str]:
    return [b.text() for b in footer_buttons(win)]


def click_footer(win, prefix: str) -> QPushButton:
    btn = next(b for b in footer_buttons(win) if b.text().startswith(prefix))
    btn.click()
    return btn


def fake_heard(word_pinyin: str, ok: bool = True) -> speaking.Heard:
    from chinese_daily import phones as ph
    from chinese_daily import pinyin as py

    own = ph.word_sounds(word_pinyin) or []
    sylls = []
    for s in own:
        tone = s.tone if ok else (1 if s.tone != 1 else 4)
        tones = tuple(0.95 if (k + 1) == tone else 0.01 for k in range(5))
        sylls.append(speaking.Said(
            initial=s.initial, final=s.finals[0] if s.finals else "", tone=tone,
            initial_ok=ok, final_ok=ok, tone_ok=ok,
            tones=tones, start=0.0, end=0.4, pitch=(),
            initial_p=0.95 if ok else 0.2, final_p=0.95 if ok else 0.2, tone_p=0.95 if ok else 0.2,
        ))
    return speaking.Heard(found=True, pinyin=py.to_numbered(word_pinyin), syllables=tuple(sylls))


def wrong_meaning_answer(word, meaning="wrong") -> Answer:
    return Answer(
        word=word, pinyin="wo3", check=None, pinyin_ok=True, pinyin_half=False,
        meaning_asked=True, meaning=meaning, meaning_ok=0.0, ms=0,
        read_pinyin=False, boxes=[BoxMark(meaning, 0.0)],
    )


# ---------------------------------------------------------------- 1. Lifecycle & state bugs
def test_open_preserves_mid_test_page_and_typed_text(app, tmp_path):
    store = Store(progress_path=tmp_path / "p.sqlite")
    store.learn(WO, store.study_day() - timedelta(days=3))
    win = make_window(app, store)
    win.start()
    assert win.page == "lesson" and len(win.inputs) == 1
    pbox, mboxes = win.inputs[0]
    pbox.fill("wo3")
    mboxes[0].setText("me")
    win.hide()
    win.open()
    assert win.page == "lesson"
    assert win.inputs[0][0].text() == "wo3"
    assert win.inputs[0][1][0].text() == "me"


def test_tray_settings_cancel_and_cosmetic_save_preserve_mid_test(app, tmp_path, monkeypatch):
    from chinese_daily import settings as settings_module

    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", path)
    monkeypatch.setattr(Settings.save, "__defaults__", (path,))
    monkeypatch.setattr(translation, "server_models", lambda _s: [])
    store = Store(progress_path=tmp_path / "p.sqlite")
    store.learn(WO, store.study_day() - timedelta(days=3))
    win = make_window(app, store)
    win.start()
    pbox, mboxes = win.inputs[0]
    pbox.fill("wo3")
    mboxes[0].setText("self")
    old_session = win.session

    # Tray -> Settings... -> Cancel
    win.open()
    win.render_settings()
    assert win.page == "settings"
    click_footer(win, "Cancel")
    assert win.page == "lesson" and win.session is old_session
    assert win.inputs[0][0].text() == "wo3" and win.inputs[0][1][0].text() == "self"

    # Tray -> Settings... -> cosmetic change (volume) -> Save
    win.render_settings()
    form = win.scroll.widget().findChild(SettingsForm)
    form.volume.setValue(42)
    click_footer(win, "Save")
    assert win.settings.volume == 42
    assert win.page == "lesson" and win.session is old_session
    assert win.inputs[0][0].text() == "wo3" and win.inputs[0][1][0].text() == "self"

    # Tray -> Settings... -> round-affecting change -> Save resets cleanly to Home
    win.render_settings()
    form = win.scroll.widget().findChild(SettingsForm)
    form.words.set_value(25)
    click_footer(win, "Save")
    assert win.settings.words_per_day == 25
    assert win.page == "home" and win.session is not old_session and win.results is None


def test_settings_shortcut_works_mid_round_and_from_mid_round_word_list(app, tmp_path, monkeypatch):
    monkeypatch.setattr(translation, "server_models", lambda _s: [])
    store = Store(progress_path=tmp_path / "p.sqlite")
    store.learn(WO, store.study_day() - timedelta(days=3))
    win = make_window(app, store)
    win.start()

    # Mid-test: S opens Settings and Cancel restores the unanswered test intact
    win.inputs[0][0].fill("wo3")
    win.open_settings()
    assert win.page == "settings"
    click_footer(win, "Cancel")
    assert win.page == "lesson" and win.results is None and win.inputs[0][0].text() == "wo3"

    win.inputs[0][1][0].setText("I")
    win.shown_at -= 2
    win._check()
    assert win.results is not None

    # Mid-round Word list: S opens Settings and Cancel returns to Word list (still linked to round)
    win.show_word_list()
    assert win.page == "words" and win.list_back == "round"
    win.open_settings()
    assert win.page == "settings"
    click_footer(win, "Cancel")
    assert win.page == "words" and win.list_back == "round"

    # From Home -> Word list, S is allowed and Cancel returns to Word list
    win.render_home()
    win.show_word_list()
    assert win.page == "words" and win.list_back == "home"
    win.open_settings()
    assert win.page == "settings"
    click_footer(win, "Cancel")
    assert win.page == "words"


def test_async_sentence_grade_does_not_hijack_other_pages_and_blocks_word_list_while_grading(app, tmp_path, monkeypatch):
    monkeypatch.setattr(translation, "server_models", lambda _s: [])
    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    for (wid,) in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 80").fetchall():
        store.learn(wid, day - timedelta(days=3))
    sent = store.choose_sentences(10, [])[0]
    marker = FakeMarker()
    win = make_window(
        app, store,
        Settings(new_per_day=0, sentences_per_day=1, drawing=False, speech=False, set_up=True),
        marker=marker,
    )
    win.session.queue = [Step("sentence", sent.id)]
    win.start()
    win.sentence_box.setText("I like tea")
    win.shown_at -= 2
    win._check_sentence()
    assert win._grading()
    req = win.sentence_try.asked

    # Opening Word list while grading is blocked
    win.show_word_list()
    assert win.page == "lesson"

    # Opening Settings via Tray while grading, then grade arrives -> does NOT hijack Settings
    win.render_settings()
    assert win.page == "settings"
    marker.graded.emit(req, translation.Grade(score=0.95, mark=1.0, grader="llm"))
    QApplication.processEvents()
    assert win.page == "settings"
    assert win.sentence_try.asked is None and win.sentence_try.mark == 1.0

    # Cancelling Settings returns to the sentence page with the completed grade rendered
    click_footer(win, "Cancel")
    assert win.page == "lesson"
    assert "95%" in page_text(win)


def test_opening_word_list_from_explainer_stops_mic_and_clears_audio(app, tmp_path, monkeypatch):
    from chinese_daily import microphone

    monkeypatch.setattr(microphone, "connected", lambda: True)
    store = Store(progress_path=tmp_path / "p.sqlite")
    store.learn(HAISHI, store.study_day() - timedelta(days=3))
    speech = FakeSpeech()
    mic = FakeMic()
    ear = FakeHearing()
    win = make_window(
        app, store,
        Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=True, set_up=True),
        speech=speech, mic=mic, ear=ear,
    )
    win.session.queue = [Step("explain", HAISHI, at=(1,))]
    win.start()
    assert win.audio_refs
    win._drill_start()
    assert mic.listening and win.drill_on

    stops_before = speech.stops
    win.show_word_list()
    assert win.page == "words"
    assert not mic.listening and not win.drill_on
    assert speech.stops > stops_before and win.audio_refs == []


def test_hidden_results_cannot_be_mutated_or_played_from_word_list_or_settings(app, tmp_path, monkeypatch):
    monkeypatch.setattr(translation, "server_models", lambda _s: [])
    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))
    store.learn(NI, day - timedelta(days=3))
    speech = FakeSpeech()
    win = make_window(app, store, speech=speech)
    steps = [Step("test", WO, direction="read"), Step("test", NI, direction="read")]
    win.session.queue = list(steps)
    win.session._group = list(steps)
    win.start()
    for w, (pbox, mboxes) in zip(win.tested, win.inputs):
        pbox.fill("wo3" if w.id == WO else "ni3")
        mboxes[0].setText("wrongword")
    win.shown_at -= 2
    win._check()
    assert win.results is not None and len(win.results) == 2
    win.results[0].recording = "/tmp/fake.wav"

    win.show_word_list()
    assert win.page == "words"
    win.accept_meaning()
    win.add_meaning()
    win._pick_key(1)
    win.play_mine()
    assert not any(r.accepted for r in win.results)
    assert speech.played_files == []

    # Open a word from Word list -> still guarded
    win.render_word(WO)
    assert win.page == "word"
    win.accept_meaning()
    win._pick_key(1)
    win.play_mine()
    assert not any(r.accepted for r in win.results)
    assert speech.played_files == []


def test_go_back_stops_mic_and_ignores_speech_callbacks_and_enables_1_to_9_and_P(app, tmp_path, monkeypatch):
    from chinese_daily import microphone

    monkeypatch.setattr(microphone, "connected", lambda: True)
    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    for wid in (WO, NI, TA):
        store.learn(wid, day - timedelta(days=3))
    speech = FakeSpeech()
    mic = FakeMic()
    ear = FakeHearing()
    win = make_window(
        app, store,
        Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=True, set_up=True),
        speech=speech, mic=mic, ear=ear,
    )
    # Group reading result with 2 wrong meanings -> advance to speaking step so result is kept
    read_steps = [Step("test", WO, direction="read"), Step("test", NI, direction="read")]
    speak_step = Step("test", TA, direction="speak")
    win.session.queue = [*read_steps, speak_step]
    win.session._group = list(read_steps)
    win.start()
    for w, (pbox, mboxes) in zip(win.tested, win.inputs):
        pbox.fill("wo3" if w.id == WO else "ni3")
        mboxes[0].setText("custommeaning")
    win.shown_at -= 2
    win._check()
    assert win.results is not None and len(win.results) == 2
    win.results[0].recording = "/tmp/kept_rec.wav"
    win._next()  # now on speaking test for TA; reading result is in win.kept
    assert win.page == "lesson" and win.direction == "speak" and mic.listening

    # Queue an utterance so ear.ask runs, then immediately press Back
    mic.utterance.emit([0.1, 0.2])
    req = ear.n
    assert req >= 1
    win._go_back()
    assert win.ahead and not mic.listening

    # Speech callback arriving while looking back is ignored!
    ear.heard.emit(req, fake_heard(store.word(TA).pinyin, ok=True))
    QApplication.processEvents()
    assert win.ahead and win.spoken[0] is None

    # Pressing P plays kept recording, pressing 1 accepts card 1 on looked-back group result!
    win.play_mine()
    assert speech.played_files == [["/tmp/kept_rec.wav"]]
    win._pick_key(1)
    assert win.looked_at.results[0].accepted is True

    # Going forward restores the live speaking page and mic
    win._go_forward()
    assert not win.ahead and win.direction == "speak" and mic.listening


def test_switching_drill_word_cancels_previous_word_listening(app, tmp_path, monkeypatch):
    from chinese_daily import microphone

    monkeypatch.setattr(microphone, "connected", lambda: True)
    store = Store(progress_path=tmp_path / "p.sqlite")
    store.learn(WO, store.study_day() - timedelta(days=3))
    store.learn(NI, store.study_day() - timedelta(days=3))
    mic = FakeMic()
    ear = FakeHearing()
    win = make_window(
        app, store,
        Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=True, set_up=True),
        mic=mic, ear=ear,
    )
    win.render_sound("tone", "3")
    w_a, w_b = store.word(WO), store.word(NI)
    win._drill_word(w_a)
    mic.utterance.emit([0.1])
    req_a = ear.n
    assert win.drill is w_a and win.asking == req_a

    # Click Say it on word B while listening for word A
    win._drill_word(w_b)
    assert win.drill is w_b and win.asking is None

    # Late callback for word A MUST be ignored (not graded under word B!)
    ear.heard.emit(req_a, fake_heard(w_a.pinyin, ok=True))
    QApplication.processEvents()
    assert win.drill_answer is None and win.drill_on is True

    # Speaking word B works normally
    mic.utterance.emit([0.2])
    req_b = ear.n
    ear.heard.emit(req_b, fake_heard(w_b.pinyin, ok=True))
    QApplication.processEvents()
    assert win.drill_answer is not None and win.drill_answer.word.id == w_b.id


def test_learn_more_sets_started_true(app, tmp_path):
    store = Store(progress_path=tmp_path / "p.sqlite")
    win = make_window(app, store)
    win.render_done()
    assert win.page == "done" and not win.started
    win._learn_more(1)
    assert win.started is True and win.page == "lesson"
    win.hide()
    win.open()
    assert win.page == "lesson"


def test_study_day_rollover_clears_kept_history(app, tmp_path):
    clock = Clock()
    store = Store(progress_path=tmp_path / "p.sqlite", clock=clock)
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))
    store.learn(NI, day - timedelta(days=3))
    win = make_window(app, store)
    win.session.queue = [Step("test", WO), Step("test", NI)]
    win.session._group = [win.session.queue[0]]
    win.start()
    win.inputs[0][0].fill("wo3")
    win.inputs[0][1][0].setText("I")
    win.shown_at -= 2
    win._check()
    win._next()
    assert len(win.kept) >= 1

    # Roll over to the next study day
    clock.advance(days=1)
    win.prepare()
    assert win.kept == [] and win.ahead == [] and win.looked_at is None


def test_accept_kept_writing_result_from_copy_undoes_whole_miss_and_drops_copy(app, tmp_path, monkeypatch):
    from chinese_daily import window as window_module

    class FakePad:
        def __init__(self):
            self.visible = False
            self.started_with = None
            self.boxes = []

        def isVisible(self):
            return self.visible

        def show_on(self, _screen):
            self.visible = True

        def hide(self):
            self.visible = False

        def start(self, boxes, *_a, **_k):
            self.started_with = [b.ch for b in boxes]

        def mark_unfinished(self):
            return False

        def judge(self, **_k):
            return False

        def set_notes(self, _notes):
            pass

    fake_pad = FakePad()
    monkeypatch.setattr(window_module, "pen_display", lambda: object())
    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))
    win = make_window(
        app, store,
        Settings(new_per_day=0, sentences_per_day=0, drawing=True, speech=False, set_up=True),
    )
    win.pad = fake_pad
    w = store.word(WO)
    step = Step("test", WO, direction="write")
    win.session.queue = [step]
    win.session._group = [step]
    win.started = True
    win.page = "lesson"
    win.direction = "write"
    win.tested = [w]

    # Whole-drawn misread writing result -> _next records whole_miss and opens Copy
    d = DrawingResult(
        strokes=7, drawn=7, mistakes=0, hinted=0, given=0, skipped=False,
        chars=((w.hanzi, 1.0),), whole=(w.hanzi,), misread=((w.hanzi, "找"),),
    )
    win.results = [Answer(
        word=w, pinyin="", check=None, pinyin_ok=False, pinyin_half=False,
        meaning_asked=False, meaning="", meaning_ok=1.0, ms=0,
        direction="write", drawing=d,
    )]
    win._render_result()
    win._next()
    assert win.copying is True and win.copy_items == [(w, [w.hanzi])]
    assert store.db.execute("SELECT ch FROM whole_misses WHERE ch=?", (w.hanzi,)).fetchone() is not None

    # Press Back from Copy -> accept writing on kept result -> press Next
    win._go_back()
    assert win.ahead and win.looked_at is not None
    win.accept_meaning()
    assert store.db.execute("SELECT ch FROM whole_misses WHERE ch=?", (w.hanzi,)).fetchone() is None
    assert win.copy_items == []
    win._go_forward()
    assert not win.copying and win.direction != "copy"


def test_render_word_from_tone_mistakes_resets_round_header_and_poem_preserves_revealed(app, tmp_path):
    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))
    win = make_window(app, store)
    win.list_back = "round"
    win.render_tone_mistakes(back="home")
    win.render_word(WO, back=win.render_tone_mistakes, title="Pronunciation  ·  Tone mistakes", count="", from_round=False)
    assert win.title.text() == "Pronunciation  ·  Tone mistakes" and win.progress.value() == 0

    # Poem revealed state survives Word list round-trip
    poem_id = store.db.execute("SELECT id FROM c.poems LIMIT 1").fetchone()[0]
    win.session.queue = [Step("poem", poem_id)]
    win.start()
    assert not win.revealed
    win._show_poem(play=False)
    assert win.revealed
    win.show_word_list()
    assert win.page == "words"
    win._back_to_round()
    assert win.page == "lesson" and win.revealed is True
    assert "Next  ⏎" in footer_texts(win)


def test_on_failed_on_course_say_returns_to_unit_and_start_clears_deaf(app, tmp_path, monkeypatch):
    from chinese_daily import microphone

    monkeypatch.setattr(microphone, "connected", lambda: True)
    store = Store(progress_path=tmp_path / "p.sqlite")
    store.learn(WO, store.study_day() - timedelta(days=3))
    mic = FakeMic()
    ear = FakeHearing()
    win = make_window(
        app, store,
        Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=True, set_up=True),
        mic=mic, ear=ear,
    )
    unit = crs.tone_units()[0]
    win.course_run = CourseRun(unit, "say", crs.SAY_RUN, asked=[WO])
    win._enter_page("course-say")
    win.drill = store.word(WO)
    win.audio_refs = [("word", WO)]
    win._show_course_word()
    win._drill_start()
    mic.utterance.emit([0.1])
    req = ear.n
    ear.failed.emit(req, "worker crashed")
    QApplication.processEvents()
    assert win.page == "unit" and not win.deaf
    assert "try again" in win.count.text().lower()

    # Starting a new round clears deaf so speaking can be retried
    win.deaf = True
    win.render_home()
    win.start()
    assert win.deaf is False


def test_reduplicated_word_mixed_up_matches_by_index_and_mic_start_failure_handled(app, tmp_path, monkeypatch):
    from chinese_daily import microphone

    monkeypatch.setattr(microphone, "connected", lambda: True)
    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    store.learn(XIEXIE, day - timedelta(days=3))
    store.learn(WO, day - timedelta(days=3))
    mic = FakeMic(start_ok=False)
    ear = FakeHearing()
    win = make_window(
        app, store,
        Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=True, set_up=True),
        mic=mic, ear=ear,
    )
    # Reduplicated word: first 谢 scored 0.2 (misread as 我), second 谢 scored 1.0 (ok).
    # Previously dict(drawing.chars) overwrote 谢 with 1.0 and missed the mix-up!
    xie_char = store.strokes("谢")
    b1 = SimpleNamespace(
        char=xie_char, filled=False, inked=[0] * len(store.strokes("我").medians),
        reading=SimpleNamespace(misread=True, likeliest=[("我", 0.9)]),
    )
    b2 = SimpleNamespace(
        char=xie_char, filled=False, inked=[0] * len(xie_char.medians),
        reading=SimpleNamespace(misread=False, likeliest=[("谢", 0.99)]),
    )
    d = DrawingResult(
        strokes=24, drawn=15, mistakes=0, hinted=0, given=0, skipped=False,
        chars=(("谢", 0.2), ("谢", 1.0)), whole=("谢",), misread=(("谢", "我"),),
    )
    assert win._mixed_up(d, [b1, b2]) == (("谢", "我"),)

    # Speaking test when mic.start() returns False shows notice instead of frozen meter
    win.session.queue = [Step("test", WO, direction="speak")]
    win.session._group = list(win.session.queue)
    win.start()
    assert "Microphone unavailable" in page_text(win)
    assert all(not meter.isVisibleTo(win) for _h, _m, meter in win.say_views)

    # Drill when mic.start() returns False shows notice
    win.render_sound("tone", "3")
    win._drill_start()
    assert not win.drill_on and "Microphone unavailable" in page_text(win)


def test_reading_grade_uses_hanzi_for_sandhi(app, tmp_path):
    store = Store(progress_path=tmp_path / "p.sqlite")
    store.learn(DIYI, store.study_day() - timedelta(days=3))  # 第一 (dìyī): ordinal 一 does NOT sandhi to yí
    win = make_window(app, store)
    win.session.queue = [Step("test", DIYI)]
    win.session._group = list(win.session.queue)
    win.start()
    win.inputs[0][0].fill("di4yi2")
    win.inputs[0][1][0].setText("first")
    win.shown_at -= 2
    win._check()
    assert win.results[0].pinyin_ok is False


# ---------------------------------------------------------------- 2. Shortcuts, pad_key, Settings, PinyinBoxes
def test_pad_key_handles_space_digits_modifiers_and_lookback(app, tmp_path):
    store = Store(progress_path=tmp_path / "p.sqlite")
    store.learn(WO, store.study_day() - timedelta(days=3))
    store.learn(NI, store.study_day() - timedelta(days=3))
    win = make_window(app, store)
    steps = [Step("test", WO), Step("test", NI)]
    win.session.queue = list(steps)
    win.session._group = list(steps)
    win.start()
    for w, (pbox, mboxes) in zip(win.tested, win.inputs):
        pbox.fill("wo3" if w.id == WO else "ni3")
        mboxes[0].setText("wrong")
    win.shown_at -= 2
    win._check()
    assert len(win.results) == 2

    # Ctrl+W must NOT trigger bare-letter W (Word list)
    win.pad_key(QKeyEvent(QEvent.KeyPress, Qt.Key_W, Qt.ControlModifier))
    assert win.page == "lesson"

    # Digit 1 accepts card 1 via pad_key, Digit 2 accepts card 2
    win.pad_key(QKeyEvent(QEvent.KeyPress, Qt.Key_1, Qt.NoModifier))
    assert win.results[0].accepted is True
    win.pad_key(QKeyEvent(QEvent.KeyPress, Qt.Key_2, Qt.NoModifier))
    assert win.results[1].accepted is True

    # Space advances via _space / _enter
    win.pad_key(QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.NoModifier))
    assert win.page == "done"

    # When looking back (`win.ahead`), bare W via pad_key is ignored
    win._go_back()
    assert win.ahead
    win.pad_key(QKeyEvent(QEvent.KeyPress, Qt.Key_W, Qt.NoModifier))
    assert win.ahead and win.page != "words"


def test_settings_form_async_models_order_enter_validation_and_steppers(app, tmp_path, monkeypatch):
    main_tid = threading.get_ident()
    fetch_tids: list[int] = []
    calls: list[str] = []

    def fake_models(server: str) -> list[str]:
        fetch_tids.append(threading.get_ident())
        calls.append(server)
        return ["qwen-test"]

    monkeypatch.setattr(translation, "server_models", fake_models)
    store = Store(progress_path=tmp_path / "p.sqlite")
    win = make_window(app, store)
    win.render_settings()
    form = win.scroll.widget().findChild(SettingsForm)

    # Wait briefly for daemon thread signal delivery
    deadline = time.monotonic() + 2.0
    while form.model.findData("qwen-test") < 0 and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    assert fetch_tids and all(tid != main_tid for tid in fetch_tids)
    assert form.model.findData("qwen-test") >= 0

    # llama.cpp server is above Model in the Grading grid
    found_order = False
    for g in form.findChildren(QGridLayout):
        s_idx, m_idx = g.indexOf(form.server), g.indexOf(form.model)
        if s_idx >= 0 and m_idx >= 0:
            s_row = g.getItemPosition(s_idx)[0]
            m_row = g.getItemPosition(m_idx)[0]
            assert s_row < m_row
            found_order = True
    assert found_order

    # Select combo boxes have Qt.NoFocus
    assert form.model.focusPolicy() == Qt.NoFocus
    assert form.voice.focusPolicy() == Qt.NoFocus

    # Stepper maxes match Settings.load()
    assert form.new.high == 50
    assert form.sentences.high == 50

    # Pressing Return inside form.server refreshes models instead of closing Settings
    before_calls = len(calls)
    form.server.setText("http://127.0.0.1:9999")
    form.server.setFocus()
    QApplication.sendEvent(form.server, QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
    deadline = time.monotonic() + 2.0
    while len(calls) <= before_calls and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    assert win.page == "settings" and len(calls) > before_calls

    # Strict reminder time validation
    assert parse_reminder_times("7:30 and 21:00") == (["07:30", "21:00"], [])
    assert parse_reminder_times("99:99, 25:00, 12:60")[1] == ["99:99", "25:00", "12:60"]
    form.times.setText("99:99")
    assert not form.valid()
    assert not form.times_warning.isHidden()
    assert "99:99" in form.times_warning.text()
    # Clicking Save with invalid times keeps Settings open
    click_footer(win, "Save")
    assert win.page == "settings"
    form.times.setText("08:00, 20:30")
    assert form.valid() and form.times_warning.isHidden()


def test_group_results_ten_cards_omit_key_10(app, tmp_path):
    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    wids = [r[0] for r in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 10").fetchall()]
    for wid in wids:
        store.learn(wid, day - timedelta(days=3))
    win = make_window(app, store)
    win.session.queue = [Step("test", wid) for wid in wids]
    win.session._group = list(win.session.queue)
    win.started = True
    win.results = [wrong_meaning_answer(store.word(wid)) for wid in wids]
    win._render_result()
    btns = [b.text() for b in win.scroll.widget().findChildren(QPushButton) if b.text().startswith("Accept")]
    assert len(btns) == 10
    assert any("·  9" in t for t in btns)
    assert not any("·  10" in t for t in btns)


def test_pinyin_boxes_clears_extra_backspace_at_zero_and_rejects_6_to_9(app):
    box = PinyinBoxes(2, tones=True)
    box.setText("ni3hao3 extra")
    assert box.extra == "extra"
    # Manual edit clears extra
    box.syllables[0].setText("wo")
    box.syllables[0].textEdited.emit("wo")
    assert box.extra == ""

    # Backspace at cursor position 0 in a filled tone box deletes the tone digit
    tone_box = box.tones[0]
    assert tone_box.text() == "3"
    tone_box.setCursorPosition(0)
    QApplication.sendEvent(tone_box, QKeyEvent(QEvent.KeyPress, Qt.Key_Backspace, Qt.NoModifier))
    assert tone_box.text() == ""

    # Digits 6-9 are ignored in both tones=True and tones=False
    for digit, key in (("6", Qt.Key_6), ("9", Qt.Key_9)):
        QApplication.sendEvent(box.syllables[0], QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, digit))
        QApplication.sendEvent(tone_box, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, digit))
    assert tone_box.text() == "" and "6" not in box.syllables[0].text() and "9" not in box.syllables[0].text()

    no_tones = PinyinBoxes(2, tones=False)
    QApplication.sendEvent(no_tones.syllables[0], QKeyEvent(QEvent.KeyPress, Qt.Key_7, Qt.NoModifier, "7"))
    assert "7" not in no_tones.syllables[0].text()


def test_enter_on_writing_and_word_list_space_and_info_dialog_space(app, tmp_path, monkeypatch):
    from chinese_daily import window as window_module

    class FakePad:
        def __init__(self):
            self.marked = 0

        def isVisible(self):
            return True

        def show_on(self, _s):
            pass

        def hide(self):
            pass

        def start(self, *_a, **_k):
            pass

        def mark_unfinished(self):
            self.marked += 1
            return True

    monkeypatch.setattr(window_module, "pen_display", lambda: object())
    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))
    store.learn(NI, day - timedelta(days=3))
    win = make_window(
        app, store,
        Settings(new_per_day=0, sentences_per_day=0, drawing=True, speech=False, set_up=True),
    )
    win.pad = FakePad()
    win.session.queue = [
        Step("test", WO, direction="write", prompt="pinyin"),
        Step("test", NI, direction="write", prompt="pinyin"),
    ]
    win.session._group = list(win.session.queue)
    win.start()
    fields = win._fields()
    assert len(fields) >= 2
    fields[0].setText("I")
    fields[0].setFocus()
    QApplication.processEvents()
    win.shown_at -= 2
    # First Enter jumps to next empty text box after focused box
    win._enter_on_writing()
    assert win.focusWidget() is fields[1]
    fields[1].setText("you")
    # Next Enter sees all text boxes filled, pad unfinished -> warns ("Check anyway  ⏎")
    win._enter_on_writing()
    assert win.warned is True and win.check_button.text() == "Check anyway  ⏎"

    # Word list Space scrolls instead of exiting
    win.render_home()
    win.show_word_list()
    assert win.page == "words"
    win._space()
    assert win.page == "words"

    # Guide & PinyinHelp subclass InfoDialog: Space scrolls instead of closing, Enter/Esc close
    for dlg in (guide.Guide(win.settings, win), pinyin_help.PinyinHelp(FakeSpeech(), win)):
        assert isinstance(dlg, InfoDialog)
        dlg.show()
        dlg.activateWindow()
        QApplication.processEvents()
        QApplication.sendEvent(dlg, QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.NoModifier))
        assert dlg.isVisible()
        dlg.accept()
        assert not dlg.isVisible()


# ---------------------------------------------------------------- 3. UX Polish & Decision A2
def test_unescaped_less_than_one_min_and_sentence_copy_check_pause(app, tmp_path):
    clock = Clock()
    store = Store(progress_path=tmp_path / "p.sqlite", clock=clock)
    day = store.study_day()
    store.introduce(WO, day)
    win = make_window(app, store)
    box = win._marks_box([("Score", 1.0, "")], ("Next reading test: in <1 min", theme.INK))
    labels = [lab.text() for lab in box.findChildren(QLabel)]
    assert any("&lt;1 min" in html_text for html_text in labels)

    # Sentence Check button starts disabled during TEST_PAUSE
    for (wid,) in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 80").fetchall():
        store.learn(wid, day - timedelta(days=3))
    sent = store.choose_sentences(10, [])[0]
    win.session.queue = [Step("sentence", sent.id)]
    win.start()
    check_btn = next(b for b in footer_buttons(win) if b.text().startswith("Check"))
    assert not check_btn.isEnabled()


def test_five_tone_course_hearing_stop_tones_detail_and_course_said_no_double_count(app, tmp_path, monkeypatch):
    from chinese_daily import microphone
    from test_hearing import write_clips

    monkeypatch.setattr(microphone, "connected", lambda: True)
    assert not hasattr(crs, "OTHER")
    write_clips({
        "L1-0124": ("工作", "gōngzuò"),
        "L1-0133": ("还是", "háishi"),
        "L1-0410": ("谢谢", "xièxie"),
    })
    store = Store(progress_path=tmp_path / "p.sqlite")
    speech = FakeSpeech()
    mic = FakeMic()
    ear = FakeHearing()
    win = make_window(
        app, store,
        Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=True, set_up=True),
        speech=speech, mic=mic, ear=ear,
    )

    # Tones tab -> all 6 contrasts open, Sound detail keeps Tones title & distinguishes labels
    win.render_tones_page(back="home")
    assert win.page == "hearing"
    store.record_tone("L1-0124", store.study_day(), "hear", None, "14", True, voice="v1")
    win.render_sound("tone", "1")
    assert win.title.text() == "Pronunciation  ·  Tones"
    assert "Heard right" in page_text(win)

    # Start a Tones hearing run -> Check disabled until wanted tones given, Stop works on question & result
    win.render_tones_page(back="home")
    win.practise_hearing()
    assert win.page == "hearing-run" and win.tone is not None
    check_btn = next(b for b in footer_buttons(win) if b.text().startswith("Check"))
    assert not check_btn.isEnabled()
    assert "Stop" in footer_texts(win)
    win._tone_key(1)
    assert not next(b for b in footer_buttons(win) if b.text().startswith("Check")).isEnabled()
    win._tone_key(4)
    assert next(b for b in footer_buttons(win) if b.text().startswith("Check")).isEnabled()
    win._check_tone()
    assert "Stop" in footer_texts(win)
    click_footer(win, "Stop")
    assert win.page == "hearing" and "of 1 right just now" in win.count.text()

    # _course_said retry on the same question never double-increments run.right past total
    unit = crs.tone_units()[0]
    win.course_run = CourseRun(unit, "say", 5, asked=[WO])
    win._enter_page("course-say")
    win.drill = store.word(WO)
    win.audio_refs = [("word", WO)]
    right_ans = Answer(
        word=store.word(WO), pinyin="", check=None, pinyin_ok=False, pinyin_half=False,
        meaning_asked=False, meaning="", meaning_ok=1.0, ms=0,
        direction="speak", said=fake_heard(store.word(WO).pinyin, ok=True),
    )
    wrong_ans = Answer(
        word=store.word(WO), pinyin="", check=None, pinyin_ok=False, pinyin_half=False,
        meaning_asked=False, meaning="", meaning_ok=1.0, ms=0,
        direction="speak", said=fake_heard(store.word(WO).pinyin, ok=False),
    )
    monkeypatch.setattr(crs, "say_right", lambda _u, h: h.syllables[0].tone_ok)
    win.drill_answer = right_ans
    win._course_said()
    assert win.course_run.right == 1
    win.drill_answer = right_ans
    win._course_said()
    assert win.course_run.right == 1  # no double increment!
    win.drill_answer = wrong_ans
    win._course_said()
    assert win.course_run.right == 0  # replaced cleanly!


def test_comparison_empty_gaps_warns_and_theme_widgets_and_app_remind(app, tmp_path):
    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    group = next(g for g in store.similar_groups() if g.kind != "shape" and g.examples)
    for wid in group.words:
        store.learn(wid, day - timedelta(days=3))
    win = make_window(app, store)
    win.session.queue = [Step("test", group.id, direction="similar")]
    win.session._group = list(win.session.queue)
    win.start()
    assert len(win.gaps) >= 1
    win.shown_at -= 2
    # Clicking Check with empty gaps warns instead of grading 0%
    btn = next(b for b in footer_buttons(win) if b.text().startswith("Check"))
    btn.setEnabled(True)
    btn.click()
    assert win.warned is True and not win.gaps_checked and btn.text() == "Check anyway  ⏎"

    # Theme fixes: pair_shapes(4, 5) clamped inside [1.0, 5.0], Columns has no `down` param
    pts_a, pts_b = theme.pair_shapes(4, 5)
    assert all(1.0 <= y <= 5.0 for _x, y in pts_a + pts_b)
    assert "down" not in inspect.signature(theme.Columns.__init__).parameters

    # FittedButton disabled paintEvent does not error
    fb = FittedButton("Accept my meaning")
    fb.resize(140, 32)
    fb.setEnabled(False)
    pm = QPixmap(140, 32)
    fb.render(pm)

    # TrayApp._study_minute handles late-night slots after day_starts_hour = 4
    assert TrayApp._study_minute(21, 0, 4) < TrayApp._study_minute(1, 0, 4)
    assert TrayApp._study_minute(4, 0, 4) == 0


# ---------------------------------------------------------------- 4. In-app help copy
def test_guide_and_pinyin_help_copy_accuracy(app):
    assert "81%" in guide.SCORES and "90%" in guide.SCORES
    assert "A new word is read before it is written or said" in guide.TESTS
    assert "The check is loose" not in guide.TESTS
    assert "oftener" not in guide.SCORES.lower()
    keys = {k for k, _ in guide.KEYS}
    assert {"Enter, Space", "R", "1 to 5", "Ctrl+Z, Ctrl+Shift+Z", "P", "W", "S", "G", "F1, ?", "Ctrl+F", "Esc"} <= keys

    assert "says nothing about how" not in pinyin_help.INTRO
    assert "outlives the custom" not in pinyin_help.IN_THE_APP
    assert "impunity" not in pinyin_help.IN_THE_APP
    assert "Space" in pinyin_help.IN_THE_APP and "neutral" in pinyin_help.IN_THE_APP.lower()


def test_course_another_voice_updates_audio_refs_and_keeps_pitch(app, tmp_path, monkeypatch):
    from chinese_daily import hearing as hr
    from chinese_daily import window as window_module
    from chinese_daily.markup import CourseAsk

    assert len(window_module.PAGES) == 18 and "poem" in window_module.PAGES
    store = Store(progress_path=tmp_path / "p.sqlite")
    speech = FakeSpeech()
    win = make_window(app, store, speech=speech)
    unit = crs.tone_units()[0]
    c1 = hr.Clip("L1-0124", "工作", "gōngzuò", "v1", "v1/L1-0124.wav", pitch=((4.0, 4.0, 4.0), (5.0, 0.0, -4.0)))
    c2 = hr.Clip("L1-0124", "工作", "gōngzuò", "v2", "v2/L1-0124.wav", pitch=None)
    q = crs.Question(unit=unit, clip=c1, choices=tuple(crs.Choice(str(t), f"Tone {t}") for t in range(1, 6)), answer="1")
    win.course_run = CourseRun(unit, "hear", 5, asked=["L1-0124"])
    win.course_ask = CourseAsk(q, given="1")
    win._enter_page("course-hear")
    win.audio_refs = [("file", str(c1.path))]
    monkeypatch.setattr(crs, "voices_of", lambda clip, u: [c2] if clip == c1 and u == unit else [])
    win._show_course_question()
    assert win.course_pitch is not None
    orig_pitch_html = win.course_pitch.text()
    assert orig_pitch_html

    win._course_another_voice()
    assert win.audio_refs == [("file", str(c2.path))]
    assert win.course_pitch.text() == orig_pitch_html  # never blanked when c2 has no pitch
    assert speech.played[-1] == ("file", str(c2.path))


# ---------------------------------------------------------------- 5. Wave 1B polish
def test_pitch_image_uses_sandhi_and_coarticulated_target_shapes(app):
    import base64

    from PySide6.QtGui import QColor, QImage

    from chinese_daily import markup
    from chinese_daily.store import Word

    # 2-syllable sandhi & pair_shapes cases
    assert markup.spoken_pitch_shapes("你好", "nǐ hǎo") == [theme.TONE_SHAPES[2], theme.TONE_SHAPES[3]]
    assert markup.spoken_pitch_shapes("不对", "bù duì") == [theme.TONE_SHAPES[2], theme.TONE_SHAPES[4]]
    assert markup.spoken_pitch_shapes("一定", "yī dìng") == [theme.TONE_SHAPES[2], theme.TONE_SHAPES[4]]
    assert markup.spoken_pitch_shapes("一起", "yī qǐ") == [theme.TONE_SHAPES[4], theme.TONE_SHAPES[3]]
    assert markup.spoken_pitch_shapes("一月", "yī yuè") == [theme.TONE_SHAPES[1], theme.TONE_SHAPES[4]]
    assert markup.spoken_pitch_shapes("老师", "lǎoshī") == [[(0, 2), (1, 1)], theme.TONE_SHAPES[1]]
    assert markup.spoken_pitch_shapes("现在", "xiànzài") == [[(0, 5), (1, 3)], theme.TONE_SHAPES[4]]
    assert markup.spoken_pitch_shapes("我们", "wǒmen") == [[(0, 2), (1, 1)], [(0, 4), (0.45, 3.6)]]
    # 3+ syllable sandhi and non-final half-low 3rd tone
    assert markup.spoken_pitch_shapes("不可以", "bù kěyǐ") == [
        theme.TONE_SHAPES[4], theme.TONE_SHAPES[2], theme.TONE_SHAPES[3],
    ]
    assert markup.spoken_pitch_shapes("不好意思", "bù hǎoyìsi") == [
        theme.TONE_SHAPES[4], [(0, 2), (1, 1)], theme.TONE_SHAPES[4], [(0, 1), (0.45, 1.0)],
    ]

    # Rendered PNG for 你好 draws rising grey guide (#cfc6b6) in cell 0 instead of dipping to level 1
    w = Word(id="L1-test", hanzi="你好", pinyin="nǐ hǎo", meanings=["hello"], pos="Intj", level=1, same_hanzi=False)
    s1 = speaking.Said("n", "i", 2, True, True, True, (0.0, 0.9, 0.1, 0.0, 0.0), 0.0, 0.3, (2.0, 2.5, 3.0), 0.9, 0.9, 0.9)
    s2 = speaking.Said("h", "ao", 3, True, True, True, (0.0, 0.0, 0.9, 0.1, 0.0), 0.3, 0.6, (2.0, 1.0, 3.0), 0.9, 0.9, 0.9)
    heard = speaking.Heard("ni3 hao3", (s1, s2), True)
    ans = Answer(
        word=w, pinyin="ni2 hao3", check=None, pinyin_ok=True, pinyin_half=False,
        meaning_asked=False, meaning="", meaning_ok=1.0, ms=0, direction="speak", said=heard,
    )
    img_tag = markup.pitch_image(ans)
    m = re.search(r"base64,([A-Za-z0-9+/=]+)", img_tag)
    assert m is not None
    img = QImage.fromData(base64.b64decode(m.group(1)), "PNG")
    assert not img.isNull()
    guide_rgb = QColor("#cfc6b6")

    def has_guide_near(x_logical: float, y_logical: float) -> bool:
        cx, cy = int(round(x_logical * 2)), int(round(y_logical * 2))
        for dx in range(-3, 4):
            for dy in range(-3, 4):
                c = img.pixelColor(cx + dx, cy + dy)
                if (
                    c.alpha() > 200
                    and abs(c.red() - guide_rgb.red()) < 10
                    and abs(c.green() - guide_rgb.green()) < 10
                    and abs(c.blue() - guide_rgb.blue()) < 10
                ):
                    return True
        return False

    # cell=74, height=52, top=5, bottom=47: level 5 -> y=5, level 4 -> y=15.5, level 3 -> y=26, level 1 -> y=47.
    # Rising 2nd-tone sandhi guide goes from (6, 26) through (37, 15.5) to (68, 5);
    # an isolated 3rd-tone guide would dip to (34, 47) instead.
    assert has_guide_near(37, 15.5)
    assert has_guide_near(68, 5)
    assert not has_guide_near(34, 47)
    # Cell 1 (好, x0=88) keeps the dipping 3rd-tone guide touching bottom (88 + 6 + 0.45*62 = 121.9, y=47).
    assert has_guide_near(122, 47)


def test_smart_test_pause_unlocks_on_input_and_single_neutral_skips_warning(app, tmp_path):
    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    de_id = "L1-0067"  # 的 (de, single-syllable neutral)
    store.learn(de_id, day - timedelta(days=3))
    store.learn(WO, day - timedelta(days=3))
    win = make_window(app, store)
    win.session.queue = [Step("test", de_id), Step("test", WO)]
    win.session._group = [win.session.queue[0]]
    win.start()

    # Untouched reading test: Check disabled and Enter blocked during TEST_PAUSE
    check_btn = next(b for b in footer_buttons(win) if b.text().startswith("Check"))
    assert not check_btn.isEnabled()
    pbox, mboxes = win.inputs[0]
    mboxes[0].setFocus()
    QApplication.processEvents()
    win._enter()
    assert win.results is None

    # Typing "de" (unmarked single-syllable neutral) + meanings unlocks Check immediately
    # and submits without triggering a pointless "Check anyway" warning
    pbox.setText("de")
    for box, meaning in zip(mboxes, store.word(de_id).meanings):
        box.setText(meaning)
    assert check_btn.isEnabled()
    mboxes[-1].setFocus()
    QApplication.processEvents()
    win._enter()
    assert win.results is not None and win.results[0].pinyin_ok and win.results[0].score == 1.0 and not win.warned

    # Next word 我 (toned 3rd tone): typing "wo" without tone number unlocks Check,
    # and STILL triggers the "Check anyway" tone-number reminder
    win._next()
    check_btn = next(b for b in footer_buttons(win) if b.text().startswith("Check"))
    assert not check_btn.isEnabled()
    pbox, mboxes = win.inputs[0]
    pbox.setText("wo")
    mboxes[0].setText("I")
    assert check_btn.isEnabled()
    mboxes[0].setFocus()
    QApplication.processEvents()
    win._enter()
    assert win.results is None and win.warned and check_btn.text() == "Check anyway  ⏎"

    # Comparison test: picking a gap unlocks Check immediately during TEST_PAUSE
    group = next(g for g in store.similar_groups() if g.kind != "shape" and g.examples)
    for wid in group.words:
        store.learn(wid, day - timedelta(days=3))
    win.session.queue = [Step("test", group.id, direction="similar")]
    win.session._group = list(win.session.queue)
    win.render()
    check_btn = next(b for b in footer_buttons(win) if b.text().startswith("Check"))
    assert not check_btn.isEnabled()
    win._pick(0, win.choices[0].id)
    assert check_btn.isEnabled()

    # Writing test: drawing a stroke immediately unlocks Check during TEST_PAUSE
    from chinese_daily import window as window_module

    class StubPad:
        def __init__(self):
            self.boxes = [SimpleNamespace(char=store.strokes("我"), drawn=set(), given=set(), inked=[], wrong=0)]
            self.skipped = set()

        def isVisible(self):
            return True

        def show_on(self, _s):
            pass

        def hide(self):
            pass

        def start(self, *_a, **_k):
            pass

        def set_notes(self, _notes):
            pass

    win.pad = StubPad()
    win.settings.drawing = True
    orig_pen = window_module.pen_display
    window_module.pen_display = lambda: object()
    try:
        win.session.queue = [Step("test", WO, direction="write", prompt="both")]
        win.session._group = list(win.session.queue)
        win.render()
        check_btn = next(b for b in footer_buttons(win) if b.text().startswith("Check"))
        assert not check_btn.isEnabled()
        assert win._check_paused() is True
        win.pad.boxes[0].drawn.add(0)
        win._after_stroke()
        assert check_btn.isEnabled()
        assert win._check_paused() is False
    finally:
        window_module.pen_display = orig_pen


def test_lookback_alt_shortcuts_current_button_and_guide_entry(app, tmp_path):
    from PySide6.QtGui import QShortcut

    from chinese_daily import pinyin as py

    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    for wid in (WO, NI, TA):
        store.learn(wid, day - timedelta(days=3))
    win = make_window(app, store)
    win.session.queue = [Step("test", WO), Step("test", NI), Step("test", TA)]
    win.session._group = [win.session.queue[0]]
    win.start()

    # Complete first two words so `win.kept` holds 2 result pages before the 3rd test
    for wid in (WO, NI):
        w = store.word(wid)
        pbox, mboxes = win.inputs[0]
        pbox.setText(py.to_numbered(w.pinyin))
        mboxes[0].setText(w.meanings[0])
        win._check()
        win._next()
    assert win.page == "lesson" and win.results is None and len(win.kept) == 2
    live_widget = win.scroll.widget()
    kept_order = list(win.kept)

    # Alt+Left and Alt+Right shortcuts exist and work while looking back
    [alt_left] = [s for s in win.findChildren(QShortcut) if s.key().toString() == "Alt+Left"]
    [alt_right] = [s for s in win.findChildren(QShortcut) if s.key().toString() == "Alt+Right"]

    alt_left.activated.emit()
    assert len(win.ahead) == 1 and "Current" not in footer_texts(win)

    alt_left.activated.emit()
    assert len(win.ahead) == 2 and "Current" in footer_texts(win)

    alt_right.activated.emit()
    assert len(win.ahead) == 1 and "Current" not in footer_texts(win)

    alt_left.activated.emit()
    assert len(win.ahead) == 2 and "Current" in footer_texts(win)

    # Clicking "Current" jumps directly back to the live page in one step and preserves kept order
    click_footer(win, "Current")
    assert win.ahead == [] and win.looked_at is None
    assert win.scroll.widget() is live_widget
    assert win.kept == kept_order

    # Guide KEYS table documents Alt+Left, Alt+Right
    assert any("Alt+Left" in k and "Alt+Right" in k for k, _ in guide.KEYS)


def test_hidpi_seal_renders_at_live_dpr(app, tmp_path, monkeypatch):
    store = Store(progress_path=tmp_path / "p.sqlite")
    win = make_window(app, store)
    win.render_home()
    assert win.seal is not None
    dpr = 1.0
    monkeypatch.setattr(win.seal, "devicePixelRatioF", lambda: dpr)
    assert win.seal.pixmap().width() == 92
    assert win.seal.pixmap().devicePixelRatio() == 1.0

    # Moving onto or mapping on a 1.5x or 2.0x HiDPI screen paints at full physical resolution
    dpr = 1.5
    assert win.seal.pixmap().width() == round(92 * 1.5)
    assert win.seal.pixmap().devicePixelRatio() == 1.5

    dpr = 2.0
    assert win.seal.pixmap().width() == 184
    assert win.seal.pixmap().devicePixelRatio() == 2.0
    win.refresh_seal()
    assert not win.seal.grab().isNull()


def test_accept_and_add_meaning_available_when_pinyin_is_wrong_and_prefill_keeps_accepted(app, tmp_path):
    from chinese_daily import meaning as mn

    kuai = "L1-0204"  # 快 kuài
    store = Store(progress_path=tmp_path / "p.sqlite")
    day = store.study_day()
    store.learn(kuai, day - timedelta(days=3))
    store.learn(WO, day - timedelta(days=3))

    # 快 accepts both "swift" and "fast" automatically via content/plain_meanings.toml
    w_kuai = store.word(kuai)
    assert mn.grade_box(w_kuai.answers(), "swift", w_kuai.uses) == 1.0
    assert mn.grade_box(w_kuai.answers(), "fast", w_kuai.uses) == 1.0
    assert w_kuai.meanings == ["rapid", "quick", "speed", "rate"]

    # Wrong pinyin sounds ("kei2") + rejected meaning ("brisk") still offer Accept and Add
    win = make_window(app, store)
    win.session.queue = [Step("test", kuai), Step("test", WO)]
    win.session._group = [win.session.queue[0]]
    win.start()
    pbox, mboxes = win.inputs[0]
    pbox.setText("kei2")
    mboxes[0].setText("brisk")
    win.shown_at -= 2
    win._check()
    r, = win.results
    assert not r.pinyin_ok and not r.pinyin_half and r.score == 0.0
    assert footer_texts(win)[:2] == ["Accept my meaning  ·  A", "Add my meaning  ·  ⇧A"]

    # Accepting the meaning raises the score from 0% to 32% while keeping the word repeating in the round
    win.accept_meaning()
    assert r.boxes[0].mark == 1.0 and r.boxes[0].accepted and r.meaning_ok == 1.0
    assert r.score == pytest.approx(0.32)
    assert "Again in this round" in page_text(win)
    assert footer_texts(win) == ["Next  ⏎"]
    win._next()
    assert any(st.ref == kuai for st in win.session.queue)

    # On the re-test, the accepted meaning is pre-filled read-only and still grades 1.0 when pinyin is fixed
    win.session.queue = [Step("test", kuai)]
    win.session._group = [win.session.queue[0]]
    win.render()
    pbox, mboxes = win.inputs[0]
    assert mboxes[0].text() == "brisk" and mboxes[0].isReadOnly()
    pbox.setText("kuai4")
    win.shown_at -= 2
    win._check()
    r, = win.results
    assert r.score == 1.0 and r.meaning_ok == 1.0 and r.boxes[0].mark == 1.0 and r.boxes[0].accepted
    win._next()

    # Add my meaning also works when pinyin is wrong, including via Back look-back regrade
    store2 = Store(progress_path=tmp_path / "p2.sqlite")
    store2.learn(kuai, day - timedelta(days=3))
    store2.learn(WO, day - timedelta(days=3))
    win2 = make_window(app, store2)
    win2.session.queue = [Step("test", kuai), Step("test", WO)]
    win2.session._group = [win2.session.queue[0]]
    win2.start()
    pbox, mboxes = win2.inputs[0]
    pbox.setText("kei2")
    mboxes[0].setText("brisk")
    win2.shown_at -= 2
    win2._check()
    win2._next()
    win2._go_back()
    assert footer_texts(win2)[:2] == ["Accept my meaning  ·  A", "Add my meaning  ·  ⇧A"]
    win2.add_meaning()
    assert store2.word(kuai).added == ["brisk"]
    assert store2.attempts(kuai, day) == [pytest.approx(0.32)]
    assert any(st.ref == kuai for st in win2.session.queue)





