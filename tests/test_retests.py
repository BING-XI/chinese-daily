"""A re-test fills in what the try before it got right, so that only what it got wrong is typed or
written again (LessonWindow._fill_in_right, PinyinBoxes.give, DrawingPad.start's `filled`; their
request of 2026-12-11, after typing 小's meanings first on each re-test and its tone wrong five times
in a row, and for writing re-tests the same day)."""

import os
from datetime import timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily.drawing import DrawingPad  # noqa: E402
from chinese_daily.memory import right  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.pinyin_boxes import PinyinBoxes  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import Store  # noqa: E402
from chinese_daily.strokes import _resample  # noqa: E402

XIAO, XIAOSHI = "L1-0401", "L1-0405"  # 小 xiǎo, asked for two meanings (small; young), and 小时 xiǎoshí
XIHUAN = "L1-0388"  # 喜欢 xǐhuan: 喜 has 12 strokes and 欢 6


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def stroke_log(tmp_path, monkeypatch):
    from chinese_daily import drawing

    monkeypatch.setattr(drawing, "STROKE_LOG", tmp_path / "strokes.jsonl")


def test_a_syllable_given_without_its_tone_leaves_its_tone_box_alone_to_type(app):
    boxes = PinyinBoxes(1)
    boxes.give(0, "xiao")
    assert boxes.boxes() == [boxes.tones[0]] and boxes.entries() == [boxes.tones[0]]
    assert boxes.syllables[0].isReadOnly() and not boxes.tones[0].isReadOnly() and boxes.blank()
    assert boxes.mark_missing("xiǎo")  # its tone is still to type
    boxes.setFocus()
    QTest.keyClicks(boxes.tones[0], "3")
    assert boxes.text() == "xiao3" and not boxes.blank()
    QTest.keyClicks(boxes.tones[0], "q")  # letters have no box to go into
    assert boxes.text() == "xiao3"
    boxes.setText("xiao4")  # an answer spread over the boxes changes the tone alone
    assert boxes.text() == "xiao4" and boxes.syllables[0].text() == "xiao"


def test_a_syllable_given_with_its_tone_is_passed_over(app):
    boxes = PinyinBoxes(2)
    boxes.give(0, "xi", "3")
    assert boxes.boxes() == [boxes.syllables[1], boxes.tones[1]] and boxes.entries() == [boxes.syllables[1]]
    assert all(b.isReadOnly() for b in (boxes.syllables[0], boxes.tones[0]))
    QTest.keyClicks(boxes.syllables[1], "huan5")
    assert boxes.text() == "xi3 huan5"
    boxes.setText("ma1 huan5")  # what is given stays
    assert boxes.text() == "xi3 huan5"
    both = PinyinBoxes(2)
    both.give(0, "xi", "3")
    both.give(1, "huan")  # given without its tone
    assert both.boxes() == [both.tones[1]] and both.blank()
    both.give(1, "huan", "5")
    assert both.boxes() == [] and both.entries() == [] and not both.blank()


# ---------------------------------------------------------------- the window
pytestmark_window = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")


@pytest.fixture
def store(tmp_path):
    return Store(progress_path=tmp_path / "p.sqlite")


def lesson(store, *learned, drawing=False):
    from chinese_daily import window as window_module

    class Speech:
        def __getattr__(self, name):
            return lambda *a, **k: False

    for wid in learned:  # learned and not due
        store.learn(wid, store.study_day() - timedelta(days=1), half_life=60, days=10)
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=drawing,
                                                     speech=False), Speech())
    win.resize(900, 900)
    win.open()
    win.start()
    return win


def page(win, *refs, direction="read", prompt="both"):
    """Render a page of tests of these words, as a round would put them on one page."""
    from chinese_daily.session import Step

    steps = [Step("test", wid, direction=direction, prompt=prompt) for wid in refs]
    win.session.queue = steps
    win.session._group = list(steps)
    win.render()
    QApplication.processEvents()
    assert [w.id for w in win.tested] == list(refs) and win.direction == direction


def answer(win, typed: dict[str, tuple[str, list[str]]]) -> list[float]:
    """Type each word's pinyin and meanings into the boxes still open, check, and go on."""
    for w, (pinyin, meanings) in zip(win.tested, win.inputs):
        said, glosses = typed[w.id]
        if pinyin.entries():
            pinyin.setText(said)
        for box, gloss in zip(meanings, glosses):
            if not box.isReadOnly():
                box.setText(gloss)
    win.shown_at -= 10
    win._check()
    scores = [r.score for r in win.results]
    win._next()
    return scores


@pytestmark_window
def test_a_retest_after_a_wrong_tone_asks_for_the_tone_alone(app, store):
    win = lesson(store, XIAO)
    page(win, XIAO)
    assert answer(win, {XIAO: ("xiao4", ["small", "young"])}) == [0.575]
    page(win, XIAO)
    pinyin, meanings = win.inputs[0]
    assert [b.text() for b in meanings] == ["small", "young"] and all(b.isReadOnly() for b in meanings)
    assert pinyin.syllables[0].text() == "xiao" and pinyin.syllables[0].isReadOnly()
    assert pinyin.tones[0].text() == "" and win.focusWidget() is pinyin.tones[0]
    QTest.keyClicks(win.focusWidget(), "3")
    win.shown_at -= 10
    win._check()
    assert win.results[0].pinyin == "xiao3" and win.results[0].score == 1.0
    win._next()
    page(win, XIAO)  # the try before was right: nothing is filled in
    pinyin, meanings = win.inputs[0]
    assert pinyin.syllables[0].text() == "" and not any(b.isReadOnly() or b.text() for b in meanings)


@pytestmark_window
def test_a_retest_fills_in_the_pinyin_and_the_meaning_that_were_right(app, store):
    win = lesson(store, XIAO)
    page(win, XIAO)
    answer(win, {XIAO: ("xiao3", ["small", "big"])})  # one meaning wrong
    page(win, XIAO)
    pinyin, meanings = win.inputs[0]
    assert pinyin.text() == "xiao3" and pinyin.entries() == []
    assert [(b.text(), b.isReadOnly()) for b in meanings] == [("small", True), ("", False)]
    assert win.focusWidget() is meanings[1]
    assert answer(win, {XIAO: ("", ["", "young"])}) == [1.0]


@pytestmark_window
def test_a_meaning_box_left_empty_is_asked_again_and_the_other_is_filled_in(app, store):
    win = lesson(store, XIAO)
    page(win, XIAO)
    answer(win, {XIAO: ("xiao4", ["young", ""])})
    page(win, XIAO)
    pinyin, meanings = win.inputs[0]
    assert [(b.text(), b.isReadOnly()) for b in meanings] == [("young", True), ("", False)]
    assert answer(win, {XIAO: ("xiao3", ["", "small"])}) == [1.0]


@pytestmark_window
def test_a_retest_beside_a_word_with_one_of_its_characters_is_asked_in_full(app, store):
    win = lesson(store, XIAO, XIAOSHI)
    page(win, XIAO)
    answer(win, {XIAO: ("xiao4", ["small", "young"])})
    page(win, XIAO, XIAOSHI)  # what is filled in for 小 would give away part of 小时
    for pinyin, meanings in win.inputs:
        assert pinyin.given == {} and not any(b.isReadOnly() for b in meanings)


# ---------------------------------------------------------------- writing
def draw(pad, box, median):
    """A stroke along the printed stroke's centre line (as tests/test_drawing.py draws)."""
    rect = pad._box_rects()[box]
    pts = [QPoint(round(rect.x() + x / 1024 * rect.width()), round(rect.y() + y / 1024 * rect.height()))
           for x, y in _resample(median, 25)]
    QTest.mousePress(pad, Qt.LeftButton, Qt.NoModifier, pts[0])
    for p in pts[1:]:
        QTest.mouseMove(pad, p)
    QTest.mouseRelease(pad, Qt.LeftButton, Qt.NoModifier, pts[-1])


def write_box(pad, i):
    """Write the character in box i right: each of its strokes not given."""
    box = pad.boxes[i]
    for k, median in enumerate(box.char.medians):
        if k not in box.given:
            draw(pad, i, median)


def writing_lesson(app, store, monkeypatch, *learned):
    from chinese_daily import window as window_module

    monkeypatch.setattr(window_module, "pen_display", lambda: app.primaryScreen())
    win = lesson(store, *learned, drawing=True)
    win._to_copy = lambda results: []  # no copying after a character not written right
    return win


@pytestmark_window
def test_a_character_filled_in_takes_no_strokes_and_is_left_out_of_those_written(app, store):
    pad = DrawingPad()
    pad.resize(1422, 800)
    pad.start([store.strokes(c) for c in "喜欢"], [2], filled=[True, False])
    xi, huan = pad.boxes
    assert xi.filled and xi.complete and xi.given == set(range(xi.total)) and not pad._open(0)
    assert not huan.filled and pad.current == 1
    write_box(pad, 1)
    assert pad.done
    r, = pad.results()
    assert r.filled == ("喜",) and [ch for ch, _ in r.chars] == ["欢"] and r.given == 0
    assert r.strokes == huan.total and r.score == pytest.approx(1, abs=1e-3)
    assert pad.unaided() == ["欢"]  # not 喜, which was not written


@pytestmark_window
def test_a_writing_retest_fills_in_the_character_written_right(app, store, monkeypatch):
    win = writing_lesson(app, store, monkeypatch, XIHUAN)
    page(win, XIHUAN, direction="write")
    assert not any(b.filled for b in win.pad.boxes)
    write_box(win.pad, 0)  # 喜 right, 欢 not written
    win._check()
    r, = win.results
    assert dict(r.drawing.chars)["欢"] == 0 and not right(r.score, True)
    win._next()
    page(win, XIHUAN, direction="write")
    xi, huan = win.pad.boxes
    assert xi.filled and xi.complete and not win.pad._open(0) and win.pad.current == 1
    assert not huan.filled and huan.drawn == huan.given  # written as before, with the strokes it is given
    write_box(win.pad, 1)  # the last stroke checks the test
    r, = win.results
    assert r.drawing.filled == ("喜",) and [ch for ch, _ in r.drawing.chars] == ["欢"]
    assert r.score == pytest.approx(1, abs=1e-3)
    assert "喜</span> filled in" in dict((row[0], row[2]) for row in win._mark_rows(r))["Writing"]
    win._next()
    assert len(store.character_scores("喜")) == 1 and len(store.character_scores("欢")) == 2
    page(win, XIHUAN, direction="write")  # the try before was right: nothing is filled in
    assert not any(b.filled for b in win.pad.boxes)


@pytestmark_window
def test_a_character_filled_in_stays_filled_in_until_the_word_is_written_right(app, store, monkeypatch):
    win = writing_lesson(app, store, monkeypatch, XIHUAN)
    page(win, XIHUAN, direction="write")
    write_box(win.pad, 0)
    win._check()
    win._next()
    page(win, XIHUAN, direction="write")
    win._check()  # 欢 not written again: the try records no score for 喜, which it did not write
    assert win.results[0].drawing.chars == (("欢", 0.0),)
    win._next()
    page(win, XIHUAN, direction="write")
    assert [b.filled for b in win.pad.boxes] == [True, False]


@pytestmark_window
def test_a_writing_retest_fills_in_the_meaning_typed_right(app, store, monkeypatch):
    win = writing_lesson(app, store, monkeypatch, XIAO)
    page(win, XIAO, direction="write", prompt="pinyin")
    (pinyin, meanings), = win.inputs
    assert pinyin is None and len(meanings) == 2
    meanings[0].setText("small")
    meanings[1].setText("big")
    write_box(win.pad, 0)
    win._check()
    r, = win.results
    assert r.drawing.score == pytest.approx(1, abs=1e-3) and r.score == pytest.approx(0.7, abs=1e-3)
    win._next()
    page(win, XIAO, direction="write", prompt="pinyin")
    (_, meanings), = win.inputs
    assert [(b.text(), b.isReadOnly()) for b in meanings] == [("small", True), ("", False)]
    assert win._first_to_type(win._fields()) is meanings[1]  # (offscreen, a writing page's focus stays on the page)
    assert win.pad.boxes[0].filled and win.pad.done  # 小 was written right
    meanings[1].setText("young")
    win.shown_at -= 10
    win._enter()
    r, = win.results
    assert r.score == 1 and r.drawing.filled == ("小",) and r.drawing.chars == ()
    assert dict((row[0], row[2]) for row in win._mark_rows(r))["Writing"].startswith("<span")  # no strokes to count


@pytestmark_window
def test_a_writing_retest_after_a_wrong_meaning_asks_for_the_meaning_alone(app, store, monkeypatch):
    win = writing_lesson(app, store, monkeypatch, XIHUAN)
    page(win, XIHUAN, direction="write", prompt="pinyin")
    (_, (meaning,)), = win.inputs
    meaning.setText("to eat")
    write_box(win.pad, 0)
    write_box(win.pad, 1)
    win._check()
    win._next()
    page(win, XIHUAN, direction="write", prompt="pinyin")
    (_, (meaning,)), = win.inputs
    assert meaning.text() == "" and not meaning.isReadOnly()
    assert [b.filled for b in win.pad.boxes] == [True, True] and win.pad.done


@pytestmark_window
def test_a_writing_retest_with_nothing_left_to_do_is_asked_in_full(app, store, monkeypatch):
    win = writing_lesson(app, store, monkeypatch, XIHUAN)
    page(win, XIHUAN, direction="write", prompt="pinyin")
    (_, meanings), = win.inputs
    meanings[0].setText("to eat")  # the characters written right and the meaning wrong
    write_box(win.pad, 0)
    write_box(win.pad, 1)
    win._check()
    win._next()
    page(win, XIHUAN, direction="write")  # asked from both, so that only the characters are written
    assert not any(b.filled for b in win.pad.boxes)


@pytestmark_window
def test_a_writing_retest_beside_a_word_with_one_of_its_characters_is_asked_in_full(app, store, monkeypatch):
    win = writing_lesson(app, store, monkeypatch, XIAO, XIAOSHI)
    page(win, XIAOSHI, direction="write")
    write_box(win.pad, 0)  # 小 right, 时 not written
    win._check()
    win._next()
    page(win, XIAOSHI, XIAO, direction="write")  # 小 filled in would give away 小
    assert not any(b.filled for b in win.pad.boxes)
