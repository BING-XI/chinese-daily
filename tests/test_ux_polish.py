"""Regression tests for desktop UX polish: text cursor arrows, keyboard navigation,
direct tone-drill launches, isolated word practice, writing pad toolbar/hints, news listen-first,
look-back state, settings updates, and desktop shell deduplication."""

from __future__ import annotations

import os
from datetime import timedelta
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QEvent, QObject, Qt, Signal  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QScrollArea  # noqa: E402

from chinese_daily import course as crs  # noqa: E402
from chinese_daily import drawing as dr  # noqa: E402
from chinese_daily import hearing as hr  # noqa: E402
from chinese_daily import microphone, news, speaking, theme, translation  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.pinyin_boxes import PinyinBoxes  # noqa: E402
from chinese_daily.session import Attempt, Session, Step  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.settings_page import SettingsForm  # noqa: E402
from chinese_daily.store import Store  # noqa: E402
from chinese_daily.widgets import AnswerBox, SingleLineEdit  # noqa: E402
from chinese_daily.window import LessonWindow  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

WO, NI, TA, CHI = "L1-0380", "L1-0271", "L1-0354", "L1-0046"  # 我 你 他 吃


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class DummySpeech:
    def __init__(self):
        self.played = []

    def play(self, *args, **kwargs):
        self.played.append((args, kwargs))
        return True

    def __getattr__(self, _name):
        return lambda *a, **k: False


class FakeCutter:
    speaking = False

    def reset(self):
        pass


class FakeMic(QObject):
    utterance = Signal(object)
    level = Signal(float, bool)

    def __init__(self):
        super().__init__()
        self.listening = False
        self.cutter = FakeCutter()

    def configure(self, _d: str) -> None:
        pass

    def start(self) -> bool:
        self.listening = True
        return True

    def stop(self) -> None:
        self.listening = False


class FakeHearing(QObject):
    heard = Signal(int, object)
    failed = Signal(int, str)

    def available(self) -> bool:
        return True

    def warm(self) -> None:
        pass

    def ask(self, *_a, **_k) -> int:
        return 1


def make_win(app, tmp_path, *, settings=None, speech=None, mic=None, ear=None):
    store = Store(progress_path=tmp_path / "p.sqlite")
    win = LessonWindow(
        store,
        settings or Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False, set_up=True),
        speech or DummySpeech(),
        mic=mic,
        hearing=ear,
    )
    win.showNormal()
    win.resize(1320, 880)
    win.prepare()
    QApplication.processEvents()
    return store, win


# ---------------------------------------------------------------- 1. Text box arrows & PinyinBoxes
def test_up_down_arrows_move_cursor_to_start_and_end_of_text_boxes(app):
    box = AnswerBox(300, 120)
    box.setText("hello world")
    box.setCursorPosition(5)

    QApplication.sendEvent(box, QKeyEvent(QEvent.KeyPress, Qt.Key_Up, Qt.NoModifier))
    assert box.cursorPosition() == 0 and not box.hasSelectedText()

    QApplication.sendEvent(box, QKeyEvent(QEvent.KeyPress, Qt.Key_Down, Qt.NoModifier))
    assert box.cursorPosition() == len("hello world") and not box.hasSelectedText()

    box.setCursorPosition(5)
    QApplication.sendEvent(box, QKeyEvent(QEvent.KeyPress, Qt.Key_Up, Qt.ShiftModifier))
    assert box.selectedText() == "hello"

    box.setCursorPosition(6)
    QApplication.sendEvent(box, QKeyEvent(QEvent.KeyPress, Qt.Key_Down, Qt.ShiftModifier))
    assert box.selectedText() == "world"

    plain = SingleLineEdit("abc def")
    plain.setCursorPosition(3)
    QApplication.sendEvent(plain, QKeyEvent(QEvent.KeyPress, Qt.Key_Up, Qt.NoModifier))
    assert plain.cursorPosition() == 0
    QApplication.sendEvent(plain, QKeyEvent(QEvent.KeyPress, Qt.Key_Down, Qt.NoModifier))
    assert plain.cursorPosition() == 7


def test_pinyin_boxes_arrow_navigation_across_syllables_and_tones(app):
    pb = PinyinBoxes(2, tones=True)
    pb.show()
    pb.setText("ni3hao3")
    pb.tones[1].setFocus()
    pb.tones[1].setCursorPosition(1)
    QApplication.processEvents()

    # Up jumps to very start of first syllable box; Down jumps to very end of last tone box
    QApplication.sendEvent(pb.tones[1], QKeyEvent(QEvent.KeyPress, Qt.Key_Up, Qt.NoModifier))
    assert pb.syllables[0].hasFocus() and pb.syllables[0].cursorPosition() == 0

    QApplication.sendEvent(pb.syllables[0], QKeyEvent(QEvent.KeyPress, Qt.Key_Down, Qt.NoModifier))
    assert pb.tones[1].hasFocus() and pb.tones[1].cursorPosition() == 1

    # Left crosses from tone[1] pos 0 -> syllables[1] end
    pb.tones[1].setCursorPosition(0)
    QApplication.sendEvent(pb.tones[1], QKeyEvent(QEvent.KeyPress, Qt.Key_Left, Qt.NoModifier))
    assert pb.syllables[1].hasFocus() and pb.syllables[1].cursorPosition() == 3

    # Right crosses from syllables[0] end -> tones[0] pos 0
    pb.syllables[0].setFocus()
    pb.syllables[0].setCursorPosition(2)
    QApplication.sendEvent(pb.syllables[0], QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.NoModifier))
    assert pb.tones[0].hasFocus() and pb.tones[0].cursorPosition() == 0
    pb.close()


# ---------------------------------------------------------------- 2. Focus, scrolling, Undo/Redo, Escape
def test_scroll_areas_no_focus_fold_no_focus_and_keyboard_scrolling(app, tmp_path):
    store, win = make_win(app, tmp_path)
    assert win.scroll.focusPolicy() == Qt.NoFocus
    sidebar_scroll = win.sidebar.findChild(QScrollArea)
    assert sidebar_scroll is not None and sidebar_scroll.focusPolicy() == Qt.NoFocus

    fold = theme.Fold("Details", theme.label("body"))
    assert fold.button.focusPolicy() == Qt.NoFocus

    # Populate enough words so Word list is scrollable
    day = store.study_day()
    for (wid,) in store.db.execute("SELECT id FROM c.words WHERE level=1 ORDER BY ord LIMIT 80"):
        store.learn(wid, day - timedelta(days=2))
    win.show_word_list()
    for _ in range(5):
        QApplication.processEvents()
    bar = win.scroll.verticalScrollBar()
    assert bar.maximum() > 0

    QApplication.sendEvent(win, QKeyEvent(QEvent.KeyPress, Qt.Key_Down, Qt.NoModifier))
    assert bar.value() > 0
    QApplication.sendEvent(win, QKeyEvent(QEvent.KeyPress, Qt.Key_End, Qt.NoModifier))
    assert bar.value() == bar.maximum()
    QApplication.sendEvent(win, QKeyEvent(QEvent.KeyPress, Qt.Key_Home, Qt.NoModifier))
    assert bar.value() == 0
    win._space()
    pos_after_space = bar.value()
    assert pos_after_space > 0
    win._shift_space()
    assert bar.value() < pos_after_space

    # Escape returns from subpages instead of hiding the app window
    win._escape()
    assert win.page == "home" and win.isVisible()


def test_ctrl_z_undoes_text_before_pad_stroke_on_writing_test(app, tmp_path, monkeypatch):
    from chinese_daily import window as window_module

    monkeypatch.setattr(window_module, "pen_display", lambda: app.primaryScreen())
    store, win = make_win(
        app, tmp_path,
        settings=Settings(new_per_day=0, sentences_per_day=0, drawing=True, speech=False, set_up=True),
    )
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))
    pad = dr.DrawingPad(keys_to=win)
    pad.resize(900, 600)
    win.pad = pad
    win.session.queue = [Step("test", WO, direction="write", prompt="pinyin")]
    win.session._group = list(win.session.queue)
    win.start()

    # Switch pad to freehand and add one inked stroke
    pad.set_freehand(0, True)
    char = store.strokes("我")
    pad.boxes[0].inked.append(list(char.medians[0]))
    pad.inked_order.append(0)

    # Type into focused meaning box so it has undoable text
    mbox = win.inputs[0][1][0]
    mbox.setFocus()
    QApplication.sendEvent(mbox, QKeyEvent(QEvent.KeyPress, Qt.Key_A, Qt.NoModifier, "a"))
    assert mbox.text() == "a" and mbox.isUndoAvailable()

    # ShortcutOverride while text has undo history MUST NOT be swallowed (returns False from eventFilter)
    ev = QKeyEvent(QEvent.ShortcutOverride, Qt.Key_Z, Qt.ControlModifier)
    assert win.eventFilter(mbox, ev) is False
    # After text is undone and no text undo remains, eventFilter swallows ShortcutOverride for pad undo
    mbox.undo()
    assert not mbox.isUndoAvailable()
    assert win.eventFilter(mbox, ev) is True
    pad.close()


def test_neutral_zero_key_and_settings_tone_guard_and_setup_guards(app, tmp_path, monkeypatch):
    from test_course import SINGLES, write_clips

    monkeypatch.setattr(translation, "server_models", lambda _s: [])
    store, win = make_win(app, tmp_path)
    write_clips(SINGLES, pitch=True)
    win.show_course()
    win._enter()
    assert win.page == "course-hear"
    # Key 0 selects Neutral tone ("5") on tone hearing quizzes
    win._pick_key(0)
    assert win.course_ask.given == "5"

    # Settings must not mutate a snapshotted tone question via Backspace/Undo/Redo
    from test_hearing import WORDS as HEAR_WORDS, write_clips as write_hear_clips

    write_hear_clips(HEAR_WORDS)
    win.render_tones_page(back="home")
    win.practise_hearing()
    assert win.page == "hearing-run"
    win._pick_key(0)  # 0 enters 5 on hearing-run too
    assert win.tone.given == [5]
    win.open_settings()
    assert win.page == "settings"
    win._backspace()
    win._undo()
    win._redo()
    assert win.tone.given == [5]  # untouched while on Settings
    win._escape()
    assert win.page == "hearing-run"

    # Setup page blocks F1 / G dialogs
    win.render_setup()
    shown = []
    monkeypatch.setattr(win, "pinyin_help_dialog", lambda: shown.append("p"))
    monkeypatch.setattr(win, "guide_dialog", lambda: shown.append("g"))
    win.show_pinyin_help()
    win.show_guide()
    assert shown == []


# ---------------------------------------------------------------- 3. Direct course launch & speaking fixes
def test_course_deadlock_fixed_when_speech_off_and_say_tone_eval_matches(app, tmp_path, monkeypatch):
    from test_course import SINGLES, write_clips

    monkeypatch.setattr(microphone, "connected", lambda: True)
    mic, ear = FakeMic(), FakeHearing()
    store, win = make_win(
        app, tmp_path,
        settings=Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False, set_up=True),
        mic=mic, ear=ear,
    )
    write_clips(SINGLES, pitch=True)
    # Pass Tone 1 Hearing yesterday while Speech is OFF (even though a mic is connected!)
    yesterday = (store.study_day() - timedelta(days=1)).isoformat()
    for _ in range(crs.HEAR_LAST):
        store.record_course("tone:1", "hear", "x.ogg", "1", True)
    store.db.execute("UPDATE course_tries SET day=?", (yesterday,))
    store.db.commit()
    store.learn(WO, store.study_day() - timedelta(days=3))
    win.session = Session(store, win.settings, writing=False, speaking=False)
    win.started = True
    win.session.answer_group([Attempt(1.0)] * len(win.session.group()))
    win.render()
    # Must advance directly into Tone 4 Hearing without deadlocking on Tone 1 Saying!
    assert win.page == "course-hear" and win.course_unit.id == "tone:4"

    # say_tone_eval matches say_right on word-final neutral probability bleed
    said4 = speaking.Said("b", "u", 4, True, True, True, (0.05, 0.05, 0.05, 0.40, 0.45))
    h = speaking.Heard("bù", [said4], True)
    ok, share = crs.say_tone_eval(4, said4)
    assert ok is True and share > 0.7 and crs.say_right(crs.Unit("tone", "4"), h) is True


def test_meaning_speaking_test_blocks_R_leak_and_course_say_reopen_restarts_mic(app, tmp_path, monkeypatch):
    monkeypatch.setattr(microphone, "connected", lambda: True)
    speech, mic, ear = DummySpeech(), FakeMic(), FakeHearing()
    store, win = make_win(
        app, tmp_path,
        settings=Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=True, set_up=True),
        speech=speech, mic=mic, ear=ear,
    )
    day = store.study_day()
    store.learn(CHI, day - timedelta(days=3))
    store.learn(CHI, day - timedelta(days=3), direction="speak")
    win.session.queue = [Step("test", CHI, direction="speak", prompt="meaning")]
    win.session._group = list(win.session.queue)
    win.start()
    win.replay()
    assert speech.played == []  # R must not spoil the Mandarin answer on meaning-prompted speaking

    # Multi-word speaking test disables Undo last until a word is recorded
    store.learn(WO, day - timedelta(days=3))
    store.learn(WO, day - timedelta(days=3), direction="speak")
    win.session.queue = [Step("test", WO, direction="speak"), Step("test", CHI, direction="speak")]
    win.session._group = list(win.session.queue)
    win.render()
    assert win._speak_undo_btn is not None and not win._speak_undo_btn.isEnabled()

    # Hiding and reopening on course-say restarts the microphone cleanly
    from test_course import PAIRS, write_clips

    write_clips(PAIRS, pitch=True)
    win.course_saying(crs.Unit("tone", "1"))
    assert win.page == "course-say" and win.drill_on and mic.listening
    win.hide()
    assert not mic.listening and not win.drill_on
    win.open()
    assert win.page == "course-say" and win.drill_on and mic.listening


# ---------------------------------------------------------------- 4. Practice isolation, poems, word list, pad
def test_ad_hoc_practice_does_not_complete_day_and_queued_filter_and_poem_nav(app, tmp_path):
    store, win = make_win(app, tmp_path)
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))
    store.learn(NI, day - timedelta(days=3))
    win.session = None
    win.prepare()
    real_session = win.session
    assert not store.is_done(day)

    # Launch Practice word from Word list -> complete it -> real session restored, day NOT completed!
    win.show_word_list()
    win._practice_words([WO])
    assert win.session.ad_hoc and win.page == "lesson"
    pbox, mboxes = win.inputs[0]
    pbox.setText("wo3")
    mboxes[0].setText("I")
    win._check()
    win._next()
    assert win.session is real_session
    assert not store.is_done(day)
    assert win.page == "words"

    # Queued filter shows Learn-next words and allows removal
    unbegun = store.next_new(1)[0]
    store.queue_word(unbegun)
    win.list_filter = "queued"
    win._fill_word_list()
    assert unbegun in win.list_found
    assert not win._practice_list_btn.isEnabled()

    # Revisited poem page is registered and navigable via sidebar
    poem_id = store.db.execute("SELECT id FROM c.poems LIMIT 1").fetchone()[0]
    win._revisit_poem(poem_id, back="home")
    assert win.page == "poem" and win._pronunciation_from() == "home"
    win._nav_to_round()
    assert win.page == "home"


def test_pad_single_skip_undo_skip_clear_redo_and_copy_next(app, tmp_path):
    store = Store(progress_path=tmp_path / "p.sqlite")
    char = store.strokes("好")
    pad = dr.DrawingPad(keys_to=SimpleNamespace(_enter=lambda: None))
    pad.resize(1200, 700)
    pad.start([char], words=[1], labels=["hǎo"], whole=[True])

    # Single-word Skip exposes Undo skip in bottom toolbar
    pad.skip(0)
    assert "Undo skip" in [name for name, *_ in pad._pad_bar_buttons()]
    pad.skip(0)
    assert "Skip" in [name for name, *_ in pad._pad_bar_buttons()]

    # clear_freehand pushes strokes onto undone so redo() restores them
    pad.boxes[0].inked.append(list(char.medians[0]))
    pad.inked_order.append(0)
    assert pad.clear_freehand() is True
    assert pad.boxes[0].inked == [] and len(pad.undone) == 1
    assert pad.redo() is True and len(pad.boxes[0].inked) == 1

    # Finished Copy pad exposes Next button in bottom bar
    pad.start([char], words=[1], labels=["hǎo"], copy=True)
    for median in pad.boxes[0].char.medians:
        pad.boxes[0].writing.add(median)
    assert pad.done and any("Next" in name for name, *_ in pad._pad_bar_buttons())
    pad.close()


# ---------------------------------------------------------------- 5. News Listen-first, Settings & Shell
def test_news_listen_first_reset_and_enrichment_veil_and_non_clobber_fetch(app, tmp_path):
    store, win = make_win(app, tmp_path)
    store.save_news_sentences([
        {"zh": "人工智能正在改变我们的工作。", "en": "AI is changing our work.", "source": "量子位"},
        {"zh": "开源大模型训练成本越来越低。", "en": "Open-source LLM training costs are falling.", "source": "36氪"},
    ])
    win.listen_first = True
    win.show_news_reader()
    assert not win._sentence_peeked

    # Background enrichment must not remove the Listen-first veil
    nid = win.news_item.id
    win._on_news_enriched(nid, "AI is changing our work.", {"人工智能": "AI"})
    assert not win._sentence_peeked
    assert win._news_glossed_holder.itemAt(0).widget().objectName() == "tint"

    # Peeking shows Chinese; advancing to the next news item resets _sentence_peeked
    win._peek_sentence_text()
    assert win._sentence_peeked
    win.sentence_box.setText("hello world")
    win.sentence_box.setCursorPosition(5)
    # Background feed fetch finishing must NOT recreate sentence_box or move the cursor
    old_box = win.sentence_box
    win._on_news_fetched([], [])
    assert win.sentence_box is old_box and win.sentence_box.cursorPosition() == 5

    win._skip_news_item()
    assert win.news_item is not None and not win._sentence_peeked


def test_settings_blank_feeds_restores_defaults_and_shell_dedup(app, tmp_path, monkeypatch):
    monkeypatch.setattr(translation, "server_models", lambda _s: [])
    store, win = make_win(app, tmp_path)

    # Sidebar visible hides topbar settings_btn, list_link, and in-page pronunciation tabs
    win.show_course()
    assert win.sidebar.isVisible()
    assert not win.settings_btn.isVisible()
    assert win._pron_tabs is not None and not win._pron_tabs.isVisible()
    assert not win.sidebar.mic_meter.isVisible()

    # Collapsing sidebar restores topbar settings_btn and in-page pronunciation tabs
    win.resize(820, 860)
    QApplication.processEvents()
    assert not win.sidebar.isVisible()
    assert win.settings_btn.isVisible()
    assert win._pron_tabs.isVisible()

    # Progress bar hides on reference pages like Settings and Words
    win.show_word_list()
    assert not win.progress.isVisible()

    # Blank news_feeds restores DEFAULT_FEED_URLS on apply
    win.open_settings()
    form = win.scroll.widget().findChild(SettingsForm)
    form.news_feeds.setText("   ")
    assert form.valid()
    form.apply(win.settings)
    assert win.settings.news_feeds == list(news.DEFAULT_FEED_URLS)
