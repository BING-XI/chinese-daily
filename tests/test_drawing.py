"""The writing pad driven with simulated pen strokes (mouse events, off-screen)."""

import html
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QFont, QFontInfo  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily.drawing import DrawingPad, svg_path  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.store import Store  # noqa: E402
from chinese_daily.strokes import _resample, legs, segments  # noqa: E402
from chinese_daily.theme import rich  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")


@pytest.fixture(autouse=True)
def stroke_log(tmp_path, monkeypatch):
    from chinese_daily import drawing

    monkeypatch.setattr(drawing, "STROKE_LOG", tmp_path / "strokes.jsonl")
    return tmp_path / "strokes.jsonl"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return Store(progress_path=tmp_path_factory.mktemp("p") / "p.sqlite")


@pytest.fixture
def pad(app):
    pad = DrawingPad()
    pad.resize(1422, 800)
    return pad


def draw(pad, box, median):
    rect = pad._box_rects()[box]
    pts = [QPoint(round(rect.x() + x / 1024 * rect.width()), round(rect.y() + y / 1024 * rect.height()))
           for x, y in _resample(median, 25)]
    QTest.mousePress(pad, Qt.LeftButton, Qt.NoModifier, pts[0])
    for p in pts[1:]:
        QTest.mouseMove(pad, p)
    QTest.mouseRelease(pad, Qt.LeftButton, Qt.NoModifier, pts[-1])


def test_bold_is_drawn_at_the_weight_of_the_headings(app):
    """Until 5 December 2026 bold words were drawn at 700, which Qt draws heavier than 800."""
    from chinese_daily import theme as t

    lab = t.label("<b>Keep going</b> (K)")
    assert "<b>" not in lab.text() and t.STRONG + "Keep going</span>" in lab.text()
    lab.setText("a <b>b</b>")
    assert lab.text() == f"a {t.STRONG}b</span>"
    assert t.rich("<b>x</b> and <b>y</b>") == f"{t.STRONG}x</span> and {t.STRONG}y</span>"


def test_writing_a_word_stroke_by_stroke(pad, store):
    chars = [store.strokes(c) for c in "你好"]
    done = []
    pad.finished.connect(lambda: done.append(True))
    pad.start(chars)
    for box, char in enumerate(chars):
        for median in char.medians:
            draw(pad, box, median)
    r = pad.result()
    assert done and r.complete and r.mistakes == 0 and r.score == pytest.approx(1, abs=1e-3)  # traced, so nearly 1
    assert r.strokes == len(chars[0].medians) + len(chars[1].medians)


def test_writing_from_memory_takes_strokes_in_any_order(pad, store):
    char = store.strokes("我")
    pad.start([char])
    for median in reversed(char.medians):
        draw(pad, 0, median)
    r = pad.result()
    assert r.complete and r.mistakes == 0


def test_two_misses_show_the_next_stroke_which_then_counts_nothing(pad, store, stroke_log):
    char = store.strokes("人")
    pad.start([char])
    scribble = [(60, 980), (120, 990), (180, 985)]  # a little line in the bottom corner
    draw(pad, 0, scribble)
    assert pad.message == "Wrong place" and not pad.boxes[0].hinted
    draw(pad, 0, scribble)
    assert pad.boxes[0].hinted == {0}
    for median in char.medians:
        draw(pad, 0, median)
    r = pad.result()
    assert r.complete and r.mistakes == 2 and r.hinted == 1
    assert r.score == pytest.approx((1 - 2 * 0.25) / 2, abs=1e-3)  # one of two strokes from memory, less two mistakes
    assert len(stroke_log.read_text(encoding="utf-8").splitlines()) == 4


def test_tracing_the_hint_where_the_pad_shows_it_is_accepted(pad, store):
    char = store.strokes("我")
    pad.start([char])
    draw(pad, 0, [(x + 200, y) for x, y in char.medians[2]])  # the vertical hook, well right of centre
    scribble = [(60, 980), (120, 990), (180, 985)]
    draw(pad, 0, scribble)
    draw(pad, 0, scribble)
    box = pad.boxes[0]
    assert len(box.hinted) == 1
    (hinted_k,) = box.hinted
    draw(pad, 0, char.medians[hinted_k])  # the pad draws the hint at its printed place, not following the writing
    assert hinted_k in box.drawn and pad.message == ""


def test_small_off_centre_writing_is_accepted(pad, store):
    char = store.strokes("我")
    pad.start([char])
    for median in char.medians:  # at two thirds of the size, up and to the left
        draw(pad, 0, [(512 + (x - 512) * 0.66 - 90, 512 + (y - 512) * 0.66 - 70) for x, y in median])
    assert pad.result().complete and pad.result().mistakes == 0


def test_the_printed_character_is_drawn_the_same_size_however_you_write(pad, store):
    """It used to be drawn at the size and place of your writing, so it grew and shrank with
    your first strokes."""
    import numpy as np
    from PySide6.QtGui import QColor
    from chinese_daily import theme

    def ink_box(scale, shift):
        pad.start([store.strokes("我")])
        for median in store.strokes("我").medians:
            draw(pad, 0, [(512 + (x - 512) * scale + shift, 512 + (y - 512) * scale + shift) for x, y in median])
        assert pad.result().complete
        image = pad.grab().toImage()
        ink = QColor(theme.INK)
        rows, cols = [], []
        for y in range(0, image.height(), 2):
            for x in range(0, image.width(), 2):
                c = image.pixelColor(x, y)
                if abs(c.red() - ink.red()) + abs(c.green() - ink.green()) + abs(c.blue() - ink.blue()) < 30:
                    rows.append(y)
                    cols.append(x)
        return np.array([min(cols), min(rows), max(cols), max(rows)])

    assert np.abs(ink_box(1.0, 0) - ink_box(0.7, -80)).max() <= 4


def test_an_unfinished_word_scores_the_strokes_written(pad, store):
    char = store.strokes("我")
    pad.start([char])
    draw(pad, 0, char.medians[0])
    r = pad.result()
    assert not r.complete and r.drawn == 1 and r.score == pytest.approx(1 / 7, abs=1e-3)


def test_each_wrong_stroke_takes_a_quarter_of_a_stroke_off_the_score(pad, store):
    """A word written in full used to score 1 however many strokes were wrong on the way."""
    char = store.strokes("我")
    pad.start([char])
    draw(pad, 0, [(100, 100), (100, 500), (300, 500), (300, 100)])  # a U, like none of its strokes
    for median in char.medians:
        draw(pad, 0, median)
    r = pad.result()
    assert r.complete and r.mistakes == 1 and r.score == pytest.approx((7 - 0.25) / 7, abs=1e-3)


def test_two_strokes_written_in_one_round_their_corner_are_both_right(pad, store):
    """女's rising stroke and 撇 in 好 written in one, along and then down: a wrong stroke four
    times on 6 December 2026, when they asked for the two to count as the one stroke they look like."""
    char = store.strokes("好")
    pad.start([char])
    draw(pad, 0, char.medians[0])
    draw(pad, 0, list(char.medians[2]) + list(char.medians[1]))
    box = pad.boxes[0]
    assert box.drawn == {0, 1, 2} and box.wrong == 0 and not pad.message
    for median in char.medians[3:]:
        draw(pad, 0, median)
    r = pad.result()
    assert r.complete and r.mistakes == 0 and r.score > 0.9


def test_part_of_a_turning_stroke_written_alone_is_right_and_shows_as_that_part(pad, store, stroke_log):
    """又's ㇇ in 对 with the pen lifted at its corner (their request, 6 December 2026): the
    horizontal is right, and shows as that share of the printed stroke; the rest finishes it."""
    from chinese_daily.drawing import part_outline

    char = store.strokes("对")
    pad.start([char])
    for n in (3, 2, 4, 1):
        draw(pad, 0, char.medians[n])
    across, rest = segments(pad.boxes[0].char.medians[0])
    draw(pad, 0, across)
    box = pad.boxes[0]
    assert not pad.message and 0 not in box.drawn and box.wrong == 0 and box.misses == 0 and not pad.failed
    assert '"part": true' in stroke_log.read_text(encoding="utf-8")
    [(k, line, others)] = box.writing.part_lines()
    shown = part_outline(box.outlines[k], line, others).boundingRect()
    whole = box.outlines[k].boundingRect()
    assert k == 0 and 0 < shown.height() < whole.height() * 0.6 and shown.width() > whole.width() * 0.5
    pad.grab()  # and it paints
    draw(pad, 0, rest)
    r = pad.result()
    assert r.complete and r.mistakes == 0


def test_part_of_a_turning_stroke_drawn_whole_is_no_wrong_stroke(pad, store):
    """Drawn whole: 对 without the falling part of its ㇇. The horizontal is right as far as it
    goes, and the stroke is not written."""
    char = store.strokes("对")
    pad.start([char], whole=[True])
    for n in (3, 2, 4, 1):
        draw(pad, 0, char.medians[n])
    draw(pad, 0, legs(char.medians[0])[0])
    pad.judge()
    box, r = pad.boxes[0], pad.result()
    assert box.judged and r.mistakes == 0 and not box.wrong_ink and r.drawn == 4 and not r.complete


def test_two_strokes_written_in_one_count_in_a_character_drawn_whole(pad, store):
    """Drawn whole: 好 with 女's two strokes in one."""
    char = store.strokes("好")
    pad.start([char], whole=[True])
    draw(pad, 0, char.medians[0])
    draw(pad, 0, list(char.medians[2]) + list(char.medians[1]))
    for median in char.medians[3:]:
        draw(pad, 0, median)
    pad.judge()
    r = pad.result()
    assert r.complete and r.mistakes == 0 and not pad.boxes[0].wrong_ink


def test_outlines_fit_the_character_square(app, store):
    for d in store.strokes("我").outlines:
        r = svg_path(d).boundingRect()
        assert -5 <= r.left() and r.right() <= 1030 and -5 <= r.top() and r.bottom() <= 1030


def shown(pad):
    return pad is not None and pad.isVisible()


class SilentSpeech:
    voice = "zf_001"

    def __getattr__(self, name):
        return lambda *a, **k: False


def lesson(app, tmp_path, monkeypatch, word_ids, write=True, days=1.0, **settings):
    """A lesson testing the words, which were learned three days ago: due for reading, and for
    writing too unless `write` is False (then their writing was passed today). They have been
    read right on `days` days."""
    from datetime import timedelta

    from chinese_daily import window as window_module
    from chinese_daily.settings import Settings

    monkeypatch.setattr(window_module, "pen_display", lambda: app.primaryScreen())
    store = Store(progress_path=tmp_path / "p.sqlite")
    for wid in word_ids:
        store.learn(wid, store.study_day() - timedelta(days=3), days=days)  # due today
        if not write:
            store.learn(wid, store.study_day(), direction="write")
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, **settings), SilentSpeech())
    win.resize(820, 860)
    win.open()
    win.start()
    return store, win


def test_reading_tests_never_show_the_pad(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"], write=False)  # 我
    assert win.direction == "read" and not shown(win.pad)
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("wo3")
    meaning.setText("I")
    win._check()
    r, = win.results
    assert r.score == 1 and r.drawing is None and not shown(win.pad)


KAN = "L1-0192"  # 看 has three uses: to look at, to read, to visit (content/plain_meanings.toml)


def test_a_word_learned_for_some_days_asks_for_two_meanings(app, tmp_path, monkeypatch):
    """After four right days the test of 看 asks for two of its uses, each in a box of its own."""
    store, win = lesson(app, tmp_path, monkeypatch, [KAN], write=False, days=4)
    pinyin, (meaning, another) = win.inputs[0]
    assert (meaning.placeholderText(), another.placeholderText()) == ("meaning", "another meaning")
    assert win._fields() == [pinyin, meaning, another]
    pinyin.setText("kan4")
    meaning.setText("to watch")
    win._check()
    r, = win.results
    assert [(box.text, box.mark) for box in r.boxes] == [("to watch", 1), ("", 0)]
    assert (r.meaning, r.meaning_ok, r.score) == ("to watch", 0.5, 0.7)
    assert [row[0] for row in win._mark_rows(r)] == ["Your pinyin", "Meanings", "", "Score"]
    assert not win._can_accept(r)  # an empty box is nothing to accept


def test_a_word_learned_for_longer_asks_for_three_meanings(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, [KAN], write=False, days=8)
    pinyin, meanings = win.inputs[0]
    assert [box.placeholderText() for box in meanings] == ["meaning", "another meaning", "a third meaning"]
    pinyin.setText("kan4")
    for box, typed in zip(meanings, ("visit", "look", "read")):  # in any order
        box.setText(typed)
    win._check()
    r, = win.results
    assert [box.mark for box in r.boxes] == [1, 1, 1] and r.score == 1 and r.meaning == "visit; look; read"


def test_the_same_meaning_in_two_boxes_counts_once(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, [KAN], write=False, days=4)
    pinyin, (meaning, another) = win.inputs[0]
    pinyin.setText("kan4")
    meaning.setText("look")
    another.setText("see")
    win._check()
    r, = win.results
    assert [(box.mark, box.again) for box in r.boxes] == [(1, False), (0, True)] and r.meaning_ok == 0.5
    assert "(same meaning again)" in page_text(win)
    win.accept_meaning()  # A counts it as another meaning
    assert [(box.mark, box.again, box.accepted) for box in r.boxes] == [(1, False, False), (1, False, True)]
    assert r.score == 1 and page_text(win).count("(accepted)") == 1


def test_a_meaning_added_is_taken_from_then_on_and_listed_in_its_own_colour(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QPushButton

    from chinese_daily.theme import ADDED

    shi = "L1-0335"  # 事: matter; thing; item; work
    store, win = lesson(app, tmp_path, monkeypatch, [shi], write=False)
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("shi4")
    meaning.setText("errand")
    win._check()
    r, = win.results
    assert r.boxes[0].mark == 0
    QApplication.processEvents()
    shown = [b.text() for b in win.footer.findChildren(QPushButton) if b.isVisibleTo(win)]
    assert shown[:2] == ["Accept my meaning  ·  A", "Add my meaning  ·  ⇧A"]
    win.add_meaning()  # Shift+A
    r, = win.results
    assert r.score == 1 and r.boxes[0].accepted and store.word(shi).added == ["errand"]
    assert "(added)" in page_text(win)
    listed = [lab for lab in win.scroll.widget().findChildren(type(win.title)) if lab.text() == "errand"]
    assert listed and ADDED in listed[0].styleSheet()  # under the dictionary's meanings, in its own colour
    assert "errand" in store.word(shi).answers() and store.word(shi).meanings == ["matter", "thing", "item", "work"]
    win._next()

    store, win = lesson(app, tmp_path / "later", monkeypatch, [shi], write=False)
    store.add_meaning(shi, "errand")
    win.render()  # the test again, with the word as it now is
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("shi4")
    meaning.setText("errand")
    win._check()
    assert win.results[0].boxes[0].mark == 1


def test_a_right_meaning_given_twice_can_be_accepted_but_not_added(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QPushButton

    store, win = lesson(app, tmp_path, monkeypatch, [KAN], write=False, days=4)
    pinyin, (meaning, another) = win.inputs[0]
    pinyin.setText("kan4")
    meaning.setText("look")
    another.setText("see")
    win._check()
    QApplication.processEvents()
    shown = [b.text() for b in win.footer.findChildren(QPushButton) if b.isVisibleTo(win)]
    assert "Accept my meaning  ·  A" in shown and not any(t.startswith("Add my meaning") for t in shown)
    win.add_meaning()
    assert store.word(KAN).added == []


def test_accepting_a_meaning_leaves_an_empty_box_wrong(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, [KAN], write=False, days=4)
    pinyin, (meaning, another) = win.inputs[0]
    pinyin.setText("kan4")
    another.setText("zebra")
    win._check()
    r, = win.results
    assert [box.mark for box in r.boxes] == [0, 0] and win._can_accept(r)
    win.accept_meaning()
    assert [box.mark for box in r.boxes] == [0, 1] and r.meaning_ok == 0.5 and not win._can_accept(r)
    win._next()
    assert store.db.execute("SELECT meaning, meaning_ok, accepted FROM attempts").fetchall() == [("zebra", 0.5, 1)]


def test_enter_goes_through_a_words_meaning_boxes_and_checks_from_the_last(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, [KAN], write=False, days=4)
    pinyin, (meaning, another) = win.inputs[0]
    win.shown_at -= 2  # past the second in which a test can't be checked
    win.activateWindow()
    app.processEvents()
    pinyin.setFocus()
    pinyin.setText("kan4")
    win._enter()
    assert win.focusWidget() is meaning
    meaning.setText("look")
    win._enter()
    assert win.focusWidget() is another and win.results is None
    win._enter()  # no second meaning known: Enter in the empty last box checks
    assert win.results is not None and win.results[0].meaning_ok == 0.5


def test_a_groups_word_has_its_meaning_boxes_under_each_other(app, tmp_path, monkeypatch):
    from chinese_daily.session import Step

    ids = [KAN, "L1-0272"]  # 看, 你们
    store, win = lesson(app, tmp_path, monkeypatch, ids, write=False, days=4)
    for width in (800, 1400):
        win.resize(width, 1000)
        win.render_test([Step("test", w) for w in ids])
        app.processEvents()
        (pinyin, (meaning, another)), (pinyin2, (meaning2,)) = win.inputs
        rect = {b: b.geometry().translated(b.parentWidget().mapTo(win, b.pos()) - b.pos()) for b in win._fields()}
        boxes = list(rect.values())
        assert not any(a.intersects(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
        assert rect[pinyin].top() == rect[meaning].top() and rect[pinyin].height() == rect[meaning].height()
        assert rect[another].left() == rect[meaning].left() and rect[another].top() > rect[meaning].bottom()
        assert rect[pinyin2].top() > rect[another].bottom() and rect[meaning2].left() == rect[meaning].left()
        assert rect[pinyin].width() == rect[meaning].width() == rect[another].width()  # the pinyin boxes as one


def test_a_wrong_pinyin_shows_only_the_right_word(app, tmp_path, monkeypatch):
    """The result used to list the other words a wrong pinyin spells (wo3 for 你: 我)."""
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0271"], write=False)  # 你
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("wo3")
    meaning.setText("you")
    win._check()
    text = " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))
    assert "我" not in text and "YOUR ANSWER" not in text.upper()
    assert "Score" in text and rich("<b>✗&nbsp;15%</b>") in text  # the meaning right, the pinyin all wrong: 1 - 0.85


def test_the_writing_pad_draws_in_a_brush_style_when_set_so(app, tmp_path, monkeypatch):
    """Settings.pad_style "brush": Make Me a Hanzi's own outlines for every character, which the pad
    falls back on where the font split fails, as for 号 (their request of 2026-12-11)."""
    from chinese_daily import glyphs

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"], pad_style="brush")  # 我
    box, char = win.pad.boxes[0], store.strokes("我")
    assert win.direction == "write" and box.font is None and win._to_split == []  # nothing to split
    assert box.char.medians == char.medians  # checked against Make Me a Hanzi's own centre lines
    assert [p.boundingRect() for p in box.outlines] == [p.boundingRect() for p in glyphs.printed(char)]
    for k, median in enumerate(char.medians):
        if k not in box.given:
            draw(win.pad, 0, median)
    r, = win.results
    assert r.score == pytest.approx(1, abs=1e-3)


def test_a_word_not_yet_passed_gets_reading_tests_only(app, tmp_path, monkeypatch):
    from chinese_daily.settings import Settings
    from chinese_daily import window as window_module

    monkeypatch.setattr(window_module, "pen_display", lambda: app.primaryScreen())
    store = Store(progress_path=tmp_path / "p.sqlite")
    win = window_module.LessonWindow(store, Settings(new_per_day=1, sentences_per_day=0), SilentSpeech())
    win.open()
    win.start()
    assert win.session.current().kind == "intro" and (win.pad is None or not win.pad.isVisible())
    win._finish_intro()
    assert win.direction == "read" and not shown(win.pad)


def test_writing_test_shows_pinyin_and_meaning_and_checks_itself_when_written(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380", "L1-0271"])
    word = store.word(win.session.current().ref)
    assert win.direction == "write" and not win.inputs and win.pad.mode == "write" and win.pad.isVisible()
    page_text = " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))
    assert word.hanzi not in page_text  # the character itself is not shown
    given = win.pad.boxes[0].given
    assert given  # some strokes are written for you at first
    assert win.pad.boxes[0].font == "Noto Serif CJK SC"  # drawn in the hanzi font
    for k, median in enumerate(win.pad.boxes[0].char.medians):
        if k not in given:
            draw(win.pad, 0, median)
    r, = win.results  # the last stroke checked it
    assert r.direction == "write" and r.score == pytest.approx(1, abs=1e-3)
    assert win.pad.mode == "answer"
    win._next()
    assert win.direction == "write"
    win._check()  # nothing written
    assert win.results[0].score == 0 and win.pad.mode == "answer"
    win._next()
    win.hide()
    assert not win.pad.isVisible()


def check_button(win):
    from PySide6.QtWidgets import QPushButton

    QApplication.processEvents()  # shows the new footer's buttons
    return next(b for b in win.footer.findChildren(QPushButton) if b.text().startswith("Check") and not b.isHidden())


def test_a_writing_test_cannot_be_checked_straight_after_it_appears(app, tmp_path, monkeypatch):
    """Enter pressed twice on the page before used to check the next test unanswered, scoring 0."""
    from PySide6.QtCore import QTimer

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我
    button = check_button(win)
    assert win.direction == "write" and not button.isEnabled()
    win._enter()
    assert win.results is None
    timer = button.findChild(QTimer)
    assert timer.isActive() and timer.interval() == 1000
    timer.timeout.emit()  # the pause is over
    win.shown_at -= 1.0
    assert button.isEnabled()
    win._enter()  # nothing written: the box is outlined first
    win._enter()
    assert win.results is not None and win.results[0].score == 0


def test_a_reading_test_cannot_be_checked_straight_after_it_appears(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"], write=False)  # 我
    pinyin, (meaning,) = win.inputs[0]
    win.activateWindow()
    app.processEvents()
    pinyin.setFocus()
    win._enter()  # Enter still moves on to the next empty box
    assert win.focusWidget() is meaning
    win._enter()
    assert win.results is None
    win.shown_at -= 1.0
    win._enter()
    assert win.results is not None


def test_a_character_left_unwritten_is_outlined_before_the_test_is_checked(app, tmp_path, monkeypatch):
    from chinese_daily.window import CHECK, CHECK_ANYWAY

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我
    win.shown_at -= 1.0
    box = win.pad.boxes[0]
    todo = [k for k in range(box.total) if k not in box.given]
    draw(win.pad, 0, box.char.medians[todo[0]])
    win._enter()
    assert win.results is None and win.pad.unfinished == {0} and check_button(win).text() == CHECK_ANYWAY
    draw(win.pad, 0, box.char.medians[todo[1]])  # writing on looks again at the next Enter
    assert check_button(win).text() == CHECK and win.pad.unfinished == {0}
    win._enter()
    assert win.results is None
    win._enter()
    assert win.results is not None and 0 < win.results[0].score < 1


def test_a_syllable_typed_without_a_tone_number_has_its_tone_box_outlined_before_the_test_is_checked(app, tmp_path, monkeypatch):
    from PySide6.QtTest import QTest

    from chinese_daily.window import CHECK_ANYWAY

    # Missing tone on a toned syllable (中国 zhōngguó -> zhong1guo) outlines tones[1] and warns
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0477"], write=False)  # 中国 zhōngguó
    win.shown_at -= 1.0
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("zhong1guo")
    meaning.setText("China")
    win.activateWindow()
    app.processEvents()
    meaning.setFocus()
    win._enter()
    assert win.results is None and pinyin.property("unfinished") and check_button(win).text() == CHECK_ANYWAY
    assert win.focusWidget() is pinyin.tones[1] and pinyin.tones[1].property("unfinished")  # guo's tone box
    assert not pinyin.tones[0].property("unfinished")
    QTest.keyClicks(pinyin.tones[1], "2")  # an edit takes the mark off
    assert not pinyin.property("unfinished") and pinyin.text() == "zhong1 guo2"
    win._enter()
    assert win.results[0].score == 1
    win._next()

    # Omitted neutral tone on a multi-syllable word (我们 wǒmen -> wo3men) submits immediately without warning
    store, win = lesson(app, tmp_path / "again", monkeypatch, ["L1-0381"], write=False)
    win.shown_at -= 1.0
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("wo3men")
    meaning.setText("we")
    win._check_by_hand()
    assert win.results is not None and win.results[0].score == 1 and not win.warned


def test_a_misspelt_syllable_is_checked_without_asking_for_a_tone_number(app, tmp_path, monkeypatch):
    """"dien3" reads as die and n3, but die is a misspelling of dian, not a syllable left without
    its tone, so Enter checks it straight away."""
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0076"], write=False)  # 点 diǎn
    win.shown_at -= 1.0
    pinyin, (meaning, *_more) = win.inputs[0]  # 点 asks for two of its uses since 2026-12-10
    pinyin.setText("dien3")
    meaning.setText("dot")
    win._check_by_hand()
    assert win.results is not None and not win.results[0].pinyin_ok


def test_a_reading_test_without_pinyin_asks_for_the_meaning_alone(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"], write=False, test_pinyin=False)  # 我
    (pinyin, (meaning,)), = win.inputs
    assert pinyin is None
    meaning.setText("I")
    win._check()
    r, = win.results
    assert r.score == 1 and not r.pinyin_asked and "Your pinyin" not in [row[0] for row in win._mark_rows(r)]


def test_a_reading_test_without_the_meaning_asks_for_the_pinyin_alone(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"], write=False, test_meaning=False)  # 我
    (pinyin, meanings), = win.inputs
    assert not meanings
    pinyin.setText("wo3")
    win._check()
    assert win.results[0].score == 1


def test_without_tones_a_tone_left_out_is_neither_asked_for_nor_wrong(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"], write=False, test_tones=False)  # 我
    win.shown_at -= 1.0
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("wo")
    meaning.setText("I")
    win._check_by_hand()  # checked at once: no Check anyway for the tone left out
    assert win.results is not None and win.results[0].score == 1


def test_the_tone_mistakes_page_lists_a_tone_typed_wrong_and_opens_its_word(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, [], write=False)
    store.record_attempt("L1-0380", store.study_day(), 0.5, "wo2")  # 我 typed wó
    win.render_home()
    win.show_tone_mistakes()
    assert win.page == "tones" and "wó" in page_text(win) and "1 of 1" in page_text(win)
    from chinese_daily.window import ClickRow

    row = win.scroll.widget().findChild(ClickRow)
    row.clicked.emit()
    assert win.page == "word"
    win.primary()
    assert win.page == "tones"
    win.primary()
    assert win.page == "home"


def test_a_settings_file_with_neither_meaning_nor_pinyin_tested_tests_both(tmp_path):
    from chinese_daily.settings import Settings

    path = tmp_path / "settings.json"
    path.write_text('{"test_meaning": false, "test_pinyin": false, "test_tones": false}', encoding="utf-8")
    s = Settings.load(path)
    assert s.test_meaning and s.test_pinyin and not s.test_tones
    path.write_text('{"pad_style": "calligraphy"}', encoding="utf-8")
    assert Settings.load(path).pad_style == "font"  # one it does not know: the font's


def kept_settings(monkeypatch, tmp_path):
    """Where the window saves the settings in these tests; the autostart entry is left alone."""
    from chinese_daily import settings_page
    from chinese_daily.settings import Settings

    save = Settings.save
    monkeypatch.setattr(Settings, "save", lambda self, path=None: save(self, tmp_path / "settings.json"))
    monkeypatch.setattr(settings_page.autostart, "enabled", lambda: False)
    monkeypatch.setattr(settings_page.autostart, "set_enabled", lambda on: pytest.fail("autostart changed"))
    return tmp_path / "settings.json"


def toggles(win):
    from PySide6.QtWidgets import QPushButton

    return {b.text(): b for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "toggle"}


def footer(win):
    lay = win.footer_layout
    return {w.text(): w for w in (lay.itemAt(i).widget() for i in range(lay.count())) if w is not None}


def test_the_home_page_switches_each_kind_of_test_on_and_off(app, tmp_path, monkeypatch):
    import json

    path = kept_settings(monkeypatch, tmp_path)
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我, due for reading and writing
    win.started = False
    win.prepare()
    buttons = toggles(win)
    assert win.page == "home" and win.session.writing
    assert list(buttons) == ["Characters", "Pinyin", "Tones", "Meaning", "Speech"]
    assert all(b.isChecked() and b.isEnabled() for b in buttons.values())
    buttons["Characters"].click()
    assert not win.settings.drawing and not win.session.writing and win.page == "home"
    assert json.loads(path.read_text(encoding="utf-8"))["drawing"] is False
    toggles(win)["Pinyin"].click()
    buttons = toggles(win)
    assert not win.settings.test_pinyin and not buttons["Pinyin"].isChecked()
    assert buttons["Meaning"].isChecked() and not buttons["Meaning"].isEnabled()  # a reading test asks for one
    buttons["Characters"].click()
    assert win.settings.drawing and win.session.writing


def test_without_a_pen_display_characters_is_off_with_a_warning_until_one_is_found(app, tmp_path, monkeypatch):
    from chinese_daily import window as window_module

    kept_settings(monkeypatch, tmp_path)
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])
    monkeypatch.setattr(window_module, "pen_display", lambda: None)
    win.started = False
    win.prepare()
    characters = toggles(win)["Characters"]
    assert not characters.isChecked() and not characters.isEnabled() and not win.session.writing
    assert "No pen display found" in page_text(win)
    assert win.settings.drawing  # kept: writing tests come back with the pen display
    monkeypatch.setattr(window_module, "pen_display", lambda: app.primaryScreen())
    win._screens_changed()
    characters = toggles(win)["Characters"]
    assert characters.isChecked() and characters.isEnabled() and win.session.writing
    assert "No pen display found" not in page_text(win)


def test_settings_are_a_page_of_the_window_that_saves_with_enter_or_cancels(app, tmp_path, monkeypatch):
    import json

    from chinese_daily.settings_page import SettingsForm

    path = kept_settings(monkeypatch, tmp_path)
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"], write=False)
    win.started = False
    win.prepare()
    win.open_settings()
    assert win.page == "settings" and "Characters" not in toggles(win)  # the tests are switched on the home page
    form = win.scroll.widget().findChild(SettingsForm)
    form.font.setCurrentIndex(form.font.findData("Noto Sans CJK SC"))
    footer(win)["Cancel"].click()
    assert win.page == "home" and win.settings.hanzi_font == "Noto Serif CJK SC" and not path.exists()
    win.open_settings()
    form = win.scroll.widget().findChild(SettingsForm)
    form.font.setCurrentIndex(form.font.findData("Noto Sans CJK SC"))
    form.times.setText("7:30 and 21:00")
    form.new.plus.click()
    assert form.pad_style.currentData() == "font"
    form.pad_style.setCurrentIndex(form.pad_style.findData("brush"))
    win.primary()  # Enter
    assert win.page == "home" and win.settings.hanzi_font == "Noto Sans CJK SC" and win.settings.pad_style == "brush"
    assert win.settings.reminder_times == ["07:30", "21:00"] and win.settings.new_per_day == 1
    assert json.loads(path.read_text(encoding="utf-8"))["hanzi_font"] == "Noto Sans CJK SC"



def test_the_done_page_keeps_going_with_another_round(app, tmp_path, monkeypatch):
    from datetime import timedelta

    store, win = lesson(app, tmp_path, monkeypatch, [], write=False)
    for wid in ("L1-0380", "L1-0271"):  # 我 and 你, not due
        for direction in ("read", "write"):
            store.learn(wid, store.study_day() - timedelta(days=1), half_life=30, days=5, direction=direction)
    win.session = None
    win.prepare()
    win.start()
    # Back first, to the round's last page (since 2026-12-07)
    assert win.page == "done" and list(footer(win)) == ["Back", "Learn 1 more word", "Keep going  ·  K", "Close  ⏎"]
    win.keep_going()
    assert win.page == "lesson" and {w.id for w in win.tested} <= {"L1-0380", "L1-0271"}

def test_settings_opened_from_the_tray_during_a_test_go_back_to_the_test(app, tmp_path, monkeypatch):
    kept_settings(monkeypatch, tmp_path)
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"], write=False)
    assert win.page == "lesson" and win.direction == "read"
    win.render_settings()
    assert win.page == "settings"
    footer(win)["Cancel"].click()
    assert win.page == "lesson" and win.direction == "read" and win.inputs


def page_text(win):
    return " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))


def shown_by(monkeypatch, prompt):
    """Every writing test shows `prompt`, as for a word well learned."""
    from chinese_daily import session as session_module

    monkeypatch.setattr(session_module.Session, "_prompt", lambda self, wid: prompt)


def test_a_word_written_from_its_pinyin_asks_for_its_meaning_too(app, tmp_path, monkeypatch):
    shown_by(monkeypatch, "pinyin")
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我
    assert win.direction == "write" and win.prompt == "pinyin"
    assert "wǒ" in page_text(win) and "I; me; my" not in page_text(win) and win.audio_refs
    (pinyin, (meaning,)), = win.inputs
    assert pinyin is None
    for k, median in enumerate(win.pad.boxes[0].char.medians):
        if k not in win.pad.boxes[0].given:
            draw(win.pad, 0, median)
    assert win.results is None  # the meaning is still to type
    meaning.setText("myself")
    win.shown_at -= 1
    win._enter()
    r, = win.results
    assert r.drawing.score == pytest.approx(1, abs=1e-3) and r.score == pytest.approx(0.4, abs=1e-3)
    assert "Score" in page_text(win)
    win.accept_meaning()
    assert win.results[0].score == pytest.approx(1, abs=1e-3)


def test_a_word_written_from_its_pinyin_has_a_box_for_each_meaning_asked(app, tmp_path, monkeypatch):
    shown_by(monkeypatch, "pinyin")
    store, win = lesson(app, tmp_path, monkeypatch, [KAN], days=4)
    assert win.direction == "write" and win.prompt == "pinyin"
    (pinyin, (meaning, another)), = win.inputs
    assert pinyin is None and another.placeholderText() == "another meaning"
    meaning.setText("read")
    for k, median in enumerate(win.pad.boxes[0].char.medians):
        if k not in win.pad.boxes[0].given:
            draw(win.pad, 0, median)
    assert win.results is None  # the other meaning is still to type
    another.setText("watch")
    win._check()
    r, = win.results
    assert [box.mark for box in r.boxes] == [1, 1] and r.meaning_ok == 1 and r.score == r.drawing.score


def test_a_word_written_from_its_meaning_asks_for_its_pinyin_too(app, tmp_path, monkeypatch):
    shown_by(monkeypatch, "meaning")
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我
    assert win.direction == "write" and win.prompt == "meaning"
    assert "I; me; my" in page_text(win) and "wǒ" not in page_text(win) and "wo3" not in page_text(win)
    assert not win.audio_refs  # its sound would give the pinyin away
    (pinyin, meanings), = win.inputs
    assert not meanings
    pinyin.setText("wo4")
    for k, median in enumerate(win.pad.boxes[0].char.medians):
        if k not in win.pad.boxes[0].given:
            draw(win.pad, 0, median)
    r, = win.results  # the last stroke checked it, the box being filled
    assert r.score == pytest.approx(1 - 0.85 * 0.5, abs=1e-2) and r.pinyin_half


def test_pinyin_and_meaning_in_each_others_boxes_are_read_the_right_way_round(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0271"], write=False, drawing=False)  # 你
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("you")
    meaning.setText("ni4")
    win._check()
    r, = win.results
    assert r.swapped and r.pinyin == "ni4" and r.meaning == "you"
    assert r.pinyin_half and r.meaning_ok and r.score == pytest.approx(0.575)  # the tone wrong
    win._next()
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("ni3")  # the right way round stays as typed
    meaning.setText("you")
    win._check()
    assert not win.results[0].swapped and win.results[0].score == 1


def test_a_nearly_right_meaning_scores_between_a_miss_and_right(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0442"], write=False, drawing=False)  # 有的
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("you3de5")
    meaning.setText("to exist")  # 有's meaning
    win._check()
    r, = win.results
    assert r.meaning_ok == 0.5 and r.score == pytest.approx(0.7)
    assert "≈" in page_text(win) and "nearly right" in page_text(win)
    win.accept_meaning()
    assert win.results[0].score == 1




NINE = ["L1-0067", "L1-0210", "L1-0380", "L1-0337", "L1-0271", "L1-0455", "L1-0034", "L1-0441", "L1-0354"]


WRONG = ("zebra", "yak", "gnu")  # meanings no word here takes, one for each box


def right_answer(word):
    from chinese_daily import pinyin as py

    return py.to_numbered(word.pinyin), word.meanings[0].split(";")[0]


def test_backspace_in_an_empty_box_goes_back_to_the_end_of_the_box_before(app, tmp_path, monkeypatch):
    """Their request of 2026-12-09: from a meaning box to the box before it, and from a word's first
    pinyin box to the word before's last box; a box with something in it takes its own Backspace."""
    from PySide6.QtCore import Qt

    from chinese_daily import session as session_module

    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    store, win = lesson(app, tmp_path, monkeypatch, NINE, write=False)
    win.show()  # a box hidden takes no focus
    app.processEvents()
    (p0, m0), (p1, _m1), _ = win.inputs
    p0.boxes()[-1].setText("3")
    m0[0].setFocus()
    QTest.keyClick(m0[0], Qt.Key_Backspace)
    assert win.focusWidget() is p0.boxes()[-1] and p0.boxes()[-1].text() == "3"
    p1.boxes()[0].setFocus()
    QTest.keyClick(p1.boxes()[0], Qt.Key_Backspace)
    assert win.focusWidget() is m0[-1]  # the word before's last meaning box
    m0[-1].setText("I")
    QTest.keyClick(m0[-1], Qt.Key_Backspace)  # not empty: it takes its own Backspace
    assert m0[-1].text() == "" and win.focusWidget() is m0[-1]
    p0.boxes()[0].setFocus()
    QTest.keyClick(p0.boxes()[0], Qt.Key_Backspace)  # the first box: nothing before it
    assert win.focusWidget() is p0.boxes()[0]


def test_a_group_of_words_is_read_on_one_page(app, tmp_path, monkeypatch):
    from chinese_daily import session as session_module

    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    store, win = lesson(app, tmp_path, monkeypatch, NINE, write=False)
    assert win.direction == "read" and len(win.tested) == 3 and len(win.inputs) == 3
    (p0, m0), (p1, m1), (p2, m2) = win.inputs  # a word with two uses or more has two boxes (2026-12-10)
    words = win.tested
    p0.setText(right_answer(words[0])[0])
    for k, box in enumerate(m0):
        box.setText(words[0].meanings[k].split(";")[0])
    p1.setText(right_answer(words[1])[0])
    for box, wrong in zip(m1, WRONG):
        box.setText(wrong)  # right pinyin, meaning not taken
    win.activateWindow()
    app.processEvents()
    p2.setFocus()
    win._enter_on_test()  # Enter in an empty box moves to the next empty one
    assert win.focusWidget() is m2[0]
    win._check()
    assert [r.word for r in win.results] == words
    assert [r.score for r in win.results] == [1, 0.4, 0]  # right pinyin, meaning wrong; nothing
    win.accept_meaning()  # A accepts the second word's meaning
    assert win.results[1].accepted and win.results[1].score == 1
    win._next()
    left = [st.ref for st in win.session.queue]
    assert words[0].id not in left and words[1].id not in left and words[2].id in left
    assert [store.attempts(w.id, win.session.day) for w in words] == [[1.0], [1.0], [0.0]]


def test_folds_on_a_result_open_where_they_cost_no_height(app, tmp_path, monkeypatch):
    """The etymology and similar words of a group's cards open where the page grows no taller than
    it is with them shut (or than the window, if it fits), and stay shut where it would grow; a
    fold that was clicked keeps what the click made it."""
    from chinese_daily import session as session_module
    from chinese_daily import theme as t

    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    store, win = lesson(app, tmp_path, monkeypatch, ["L2-0209", "L1-0399", "L1-0131", "L1-0302"], write=False)
    if win.session.current().kind == "intro":  # 过 guo, begun before a page that reads 过 (_bring_other_readings)
        win._enter()
    for pinyin, meanings in win.inputs:  # 过去 现在 过 去, two a page
        pinyin.setText("guo4qu4")
        for box in meanings:
            box.setText("here")
    win._check()
    app.processEvents()
    win._open_folds()
    folds = [f for f in win.scroll.widget().findChildren(t.Fold) if f.auto]
    assert len(folds) >= 2
    left = [f.body.isHidden() for f in folds]
    height = win._page_height()
    for f in folds:
        f.set_folded(True)
    room = max(win._page_height(), win.scroll.viewport().height())
    for f, shut in zip(folds, left):
        f.set_folded(shut)
    assert height == win._page_height() <= room
    for f in folds:
        if f.body.isHidden():  # opening it would make the page taller
            f.set_folded(False)
            assert win._page_height() > room
            f.set_folded(True)
    shut = next((f for f in folds if f.body.isHidden()), folds[0])
    was_shut = shut.body.isHidden()
    shut.button.click()
    win._open_folds()
    assert shut.body.isHidden() != was_shut  # the click stands


def test_columns_measure_the_arrangement_a_width_gives(app):
    from PySide6.QtWidgets import QWidget

    from chinese_daily import theme as t

    boxes = []
    for h in (100, 60, 40):
        w = QWidget()
        w.setFixedHeight(h)
        boxes.append(w)
    cols = t.Columns(boxes, min_width=200, most=3, spacing=(10, 10))
    assert cols.heightForWidth(700) == 100  # three across
    assert cols.heightForWidth(420) == 100 + 10 + 40  # two across: rows of 100 and 40
    assert cols.heightForWidth(200) == 100 + 60 + 40 + 2 * 10  # one column
    stacked = t.Columns(boxes, min_width=200, most=2, spacing=(10, 10), stack=True)
    assert stacked.heightForWidth(420) == 100 + 10 + 40  # columns 100 + 40 and 60
    assert stacked.layout().totalHeightForWidth(420) == 150  # as a layout around it asks


def test_a_list_in_columns_gets_its_height_in_the_page(app, tmp_path, monkeypatch):
    from chinese_daily import theme as t

    store, win = lesson(app, tmp_path, monkeypatch, NINE, write=False)
    win.render_sounds_list(back="home")
    app.processEvents()
    lists = win.scroll.widget().findChildren(t.Columns)
    assert lists and all(c.height() > 0 for c in lists)  # their rows don't wrap


def test_each_word_of_a_group_has_its_own_button_to_accept_its_meaning(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QPushButton

    from chinese_daily import session as session_module

    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    store, win = lesson(app, tmp_path, monkeypatch, NINE, write=False)
    words = win.tested
    for (pinyin, meanings), w in zip(win.inputs, words):
        pinyin.setText(right_answer(w)[0])
        for box, wrong in zip(meanings, WRONG):
            box.setText(wrong)
    win._check()
    assert [r.score for r in win.results] == [0.4, 0.4, 0.4]

    def buttons():
        return [b.text() for b in win.scroll.widget().findChildren(QPushButton) if b.text().startswith("Accept")]

    assert buttons() == [f"Accept my meaning  ·  {n}" for n in (1, 2, 3)]
    win.accept_meaning()  # A: three meanings to choose from, so nothing
    assert not any(r.accepted for r in win.results)
    win._pick_key(2)
    assert [r.accepted for r in win.results] == [False, True, False] and win.results[1].score == 1
    assert buttons() == ["Accept my meaning  ·  1", "Accept my meaning  ·  3"]
    button = next(b for b in win.scroll.widget().findChildren(QPushButton) if b.text().endswith("3"))
    button.click()
    assert [r.accepted for r in win.results] == [False, True, True]
    win.accept_meaning()  # A: the only one left
    assert all(r.accepted for r in win.results) and buttons() == []


def test_the_boxes_of_a_group_fit_beside_each_other_on_a_narrow_page(app, tmp_path, monkeypatch):
    from chinese_daily.session import Step

    from chinese_daily.pinyin_boxes import PinyinBoxes

    ids = ["L1-0272", "L1-0338"]  # 你们, 是不是
    store, win = lesson(app, tmp_path, monkeypatch, ids, write=False)
    for width in (800, 1400):
        win.resize(width, 1000)
        win.render_test([Step("test", w) for w in ids])
        app.processEvents()
        boxes = win._fields()
        rects = [b.geometry().translated(b.parentWidget().mapTo(win, b.pos()) - b.pos()) for b in boxes]
        assert not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])
        # where there is room, a meaning box is 260 wide and each pinyin box has room for the
        # three syllables of 是不是, each with as much as a syllable of a word of two
        wide = [b.width() == (395 if isinstance(b, PinyinBoxes) else 260) for b in boxes]
        assert all(wide) == (width == 1400)
        if width == 1400:
            assert all(s.width() >= 80 for s in win.inputs[1][0].syllables)


def test_a_group_of_words_is_written_on_one_pad(app, tmp_path, monkeypatch):
    from chinese_daily import session as session_module

    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    store, win = lesson(app, tmp_path, monkeypatch, NINE)
    words = win.tested
    assert win.direction == "write" and len(words) == 3 and win.pad.words == [1, 1, 1]
    rects = win.pad._box_rects()
    assert rects[1].left() - rects[0].right() > 28  # a wider gap between words than between characters
    for k, median in enumerate(win.pad.boxes[0].char.medians):
        if k not in win.pad.boxes[0].given:
            draw(win.pad, 0, median)
    assert win.results is None  # the other words are still to write
    win._check()
    assert [r.score for r in win.results] == pytest.approx([1, 0, 0], abs=1e-3)
    assert win.pad.mode == "answer"


def test_a_groups_results_fold_away_and_put_the_mark_by_the_pinyin(app, tmp_path, monkeypatch):
    """Up to four cards side by side; each word's mark on the line of its pinyin, and its similar
    words and etymology under headings that fold them away (open where there is room:
    test_folds_on_a_result_open_where_they_cost_no_height), which a click opens or shuts."""
    from chinese_daily import session as session_module
    from chinese_daily import theme as t
    from chinese_daily.window import CARD_WIDTH, RESULTS_WIDE

    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    store, win = lesson(app, tmp_path, monkeypatch, NINE)
    win.resize(RESULTS_WIDE, 1100)
    write(win.pad, 0)
    win._check()
    app.processEvents()
    cards = next(c for c in win.findChildren(t.Columns) if c.most > 2)
    assert cards.most == min(4, len(win.results)) and cards.min_width == CARD_WIDTH
    assert cards.fit(RESULTS_WIDE - 4 * 44) == len(win.results)  # side by side
    assert 4 * CARD_WIDTH + 3 * 16 <= 1920 - 4 * 44  # four on a full HD screen, inside the page's margins
    texts = page_text(win)
    first = win.results[0]
    assert f"{first.drawing.drawn}&nbsp;of&nbsp;{first.drawing.strokes}&nbsp;strokes" in texts
    folds = win.scroll.widget().findChildren(t.Fold)
    assert folds
    was_open = folds[0].body.isVisibleTo(win)
    folds[0].button.click()
    assert folds[0].body.isVisibleTo(win) != was_open


def write(pad, box):
    for k, median in enumerate(pad.boxes[box].char.medians):
        if k not in pad.boxes[box].given:
            draw(pad, box, median)


def test_the_result_gives_each_character_of_a_word_its_own_score(app, tmp_path, monkeypatch):
    tamen = "L1-0355"  # 他们
    store, win = lesson(app, tmp_path, monkeypatch, [tamen])
    win.session.queue = [st for st in win.session.queue if st.direction == "write"]
    win.session._group = []
    win.render()
    assert win.direction == "write" and [b.char.ch for b in win.pad.boxes] == ["他", "们"]
    write(win.pad, 0)  # 他 in full, 们 not at all
    win._check()
    r, = win.results
    (first, a), (second, b) = r.drawing.chars
    assert (first, second) == ("他", "们") and a > 0.9 and b == 0
    text = " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))
    assert "Characters" in text and "他" in text and "们" in text and "✗&nbsp;0%<" in text
    win._next()
    assert store.character_scores("们") == [(win.session.day, tamen, 0.0)]
    assert store.character_scores("他")[0][2] == pytest.approx(a, abs=1e-3)


def test_a_word_of_one_character_has_no_line_for_its_characters(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我
    assert win.direction == "write"
    write(win.pad, 0)
    assert win.results is not None
    text = " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))
    assert "Characters" not in text and "Writing" in text
    win._next()
    assert len(store.character_scores("我")) == 1  # recorded all the same


def test_words_and_their_characters_can_be_written_in_any_order(pad, store):
    """Strokes used to go to the outlined box only, which moved on when its character was done."""
    done = []
    pad.finished.connect(lambda: done.append(True))
    pad.start([store.strokes(c) for c in "人你好"], [1, 2])
    for box in (2, 0):  # 好 before 你, and the second word before the first
        write(pad, box)
    assert not done and pad.results()[0].complete and not pad.results()[1].complete
    draw(pad, 0, pad.boxes[0].char.medians[0])  # 人 again: not taken, and not a mistake
    assert pad.message == "Already written" and pad.result().mistakes == 0
    write(pad, 1)
    assert done and [r.score for r in pad.results()] == pytest.approx([1, 1], abs=1e-3)


def test_each_character_of_a_word_has_its_own_score(pad, store):
    pad.start([store.strokes(c) for c in "你好"])
    write(pad, 0)
    draw(pad, 1, pad.boxes[1].char.medians[0])  # one stroke of 好's six
    [(ni, a), (hao, b)] = pad.results()[0].chars
    assert (ni, hao) == ("你", "好") and a == pytest.approx(1, abs=1e-3) and b < 0.5


def test_one_word_can_be_skipped_and_the_others_still_written(pad, store):
    done = []
    pad.finished.connect(lambda: done.append(True))
    pad.start([store.strokes(c) for c in "人大口"], [1, 1, 1])
    skips = pad._skip_rects()
    assert len(skips) == 3 and all(s.bottom() < pad._box_rects()[w].top() for w, s in enumerate(skips))  # on the label line
    QTest.mouseClick(pad, Qt.LeftButton, Qt.NoModifier, skips[1].center().toPoint())
    assert pad.skipped == {1}
    QTest.mouseClick(pad, Qt.LeftButton, Qt.NoModifier, skips[1].center().toPoint())  # taken back
    assert pad.skipped == set()
    QTest.mouseClick(pad, Qt.LeftButton, Qt.NoModifier, skips[1].center().toPoint())
    draw(pad, 1, pad.boxes[1].char.medians[0])  # in the skipped word: not taken
    assert pad.message == "Skipped" and not pad.boxes[1].drawn and pad.result().mistakes == 0
    write(pad, 2)
    write(pad, 0)
    assert done
    results = pad.results()
    assert [r.score for r in results] == pytest.approx([1, 0, 1], abs=1e-3) and [r.skipped for r in results] == [False, True, False]


def test_a_test_of_one_word_has_no_skip_button(pad, store):
    pad.start([store.strokes(c) for c in "你好"])
    assert pad._skip_rects() == []


def test_skipping_a_word_in_a_group_checks_the_test_once_the_rest_is_written(app, tmp_path, monkeypatch):
    from chinese_daily import session as session_module

    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    store, win = lesson(app, tmp_path, monkeypatch, NINE)
    assert len(win.tested) == 3
    write(win.pad, 2)
    QTest.mouseClick(win.pad, Qt.LeftButton, Qt.NoModifier, win.pad._skip_rects()[1].center().toPoint())
    assert win.results is None
    write(win.pad, 0)
    assert [r.score for r in win.results] == pytest.approx([1, 0, 1], abs=1e-3)  # the last stroke checked it
    assert win.results[1].drawing.skipped and win.pad.mode == "answer"
    shown = " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))
    assert shown.count(rich("<b>✓&nbsp;99%</b>")) == 2 and rich("<b>✗&nbsp;0%</b>") in shown
    assert "skipped</span>" in shown


def test_given_strokes_are_drawn_for_you_and_left_out_of_the_score(pad, store):
    char = store.strokes("他")
    pad.start([char], given=[{0, 1}])
    assert pad.boxes[0].drawn == {0, 1}
    for k in (2, 3, 4):
        draw(pad, 0, char.medians[k])
    r = pad.result()
    assert r.complete and r.strokes == 3 and r.drawn == 3 and r.given == 2 and r.score == pytest.approx(1, abs=1e-3)
    assert pad.unaided() == ["他"]


def test_the_help_stops_after_two_days_written_unaided(app, tmp_path, monkeypatch):
    from datetime import timedelta

    def page_text():
        return " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0354"])  # 他
    given = win.pad.boxes[0].given
    assert win.direction == "write" and len(given) == 1  # a third of 他's five strokes, rounded down
    assert not any(c in page_text() for c in "亻也他")  # no part is on the pad in full yet
    word = store.word("L1-0354")
    char = store.strokes("他")
    for k, median in enumerate(win.pad.boxes[0].char.medians):
        if k not in given:
            draw(win.pad, 0, median)
    assert store.written_days("他") == 1  # the last stroke checked it, which records the day
    win._next()
    store.record_written("他", win.session.day)  # the same day again counts once
    assert store.written_days("他") == 1
    store.record_written("他", win.session.day - timedelta(days=1))
    assert win._given_strokes(char) == set()
    win._render_writing_test([word], "Test")
    assert "亻" not in page_text() and "也" not in page_text() and win.pad.boxes[0].given == set()


def test_each_part_is_explained_once_it_is_written(app, tmp_path, monkeypatch):
    """At first only a part the given strokes complete is explained; each part you write in full
    joins it."""
    from chinese_daily import session as session_module
    from chinese_daily.strokes import part_strokes

    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    store, win = lesson(app, tmp_path, monkeypatch, NINE)
    assert win.direction == "write" and len(win.tested) == 3
    box, (explainer, _, _) = win.pad.boxes[0], win.explainers[0]
    parts = [p for p in box.char.components if len(p) == 1 and win._gloss(p)]
    given = [p for k, p in enumerate(box.char.components) if p in parts and part_strokes(box.char, k) <= box.given]
    assert [p for p in parts if p in explainer.text()] == given
    for k, median in enumerate(box.char.medians):
        if k not in box.given:
            draw(win.pad, 0, median)
    assert win.results is None  # the other words are still to write
    assert parts and all(p in explainer.text() for p in parts)
    assert not win.explainers[1][0].text() or win.pad.boxes[1].given


def test_the_result_shows_every_part_including_the_one_written_last(app, tmp_path, monkeypatch):
    """The part written last completes the character and checks the test, so the test page never
    shows it; the result does, even for words fully right (which get no details)."""
    from chinese_daily import session as session_module

    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    store, win = lesson(app, tmp_path, monkeypatch, NINE)
    for i, box in enumerate(win.pad.boxes):
        for k, median in enumerate(box.char.medians):
            if k not in box.given:
                draw(win.pad, i, median)
    assert [r.score for r in win.results] == pytest.approx([1, 1, 1], abs=1e-3)
    text = " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))
    for box in win.pad.boxes:
        for part in box.char.components:
            if len(part) == 1 and win._gloss(part):
                assert part in text, (box.char.ch, part)
        hint = store.char(box.char.ch).etym_hint  # how the character came about (不: a bird flying …)
        assert not hint or html.escape(hint) in text, box.char.ch


def test_an_unnamed_part_is_shown_by_its_strokes_with_the_note_on_it(app, tmp_path, monkeypatch):
    """有 is 月 and a part Make Me a Hanzi doesn't name (a hand); content/parts.toml names it,
    says 月 is meat here, not a moon giving the sound, and how 有 came about."""
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0441"])  # 有
    box = win.pad.boxes[0]
    assert len(box.given) == 2  # a third of 有's six strokes
    for k, median in enumerate(box.char.medians):
        if k not in box.given:
            draw(win.pad, 0, median)
    text = " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))
    assert "data:image/png;base64," in text and "a hand, written 又" in text
    assert "meat, a form of 肉" in text and "moon" not in text and "yuè" not in text
    assert "A hand holding a piece of meat" in text


def test_a_character_that_is_one_picture_has_no_parts(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我, for a window
    knife = store.strokes("刀")  # Make Me a Hanzi: 丿 and an unnamed rest
    assert win._explained_parts(knife, 20) == []
    comps, origin = win._parts_html(store.char("刀"))
    assert comps == "" and "A picture of a knife" in origin


def test_a_nearly_right_stroke_is_taken_said_and_counted_for_less(pad, store):
    char = store.strokes("十")
    pad.start([char], given=[{1}])
    draw(pad, 0, [(x, y + 170) for x, y in char.medians[0]])  # the bar, too low
    assert pad.message == "Nearly right: wrong place" and pad.message_nearly
    r = pad.result()
    assert r.complete and r.nearly == 1 and r.mistakes == 0 and 0.8 < r.score < 0.95


def test_the_word_list_shows_each_words_scores_and_no_next_test(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"], write=False)  # 我
    win.render_word_list(back="home")
    text = " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))
    assert "READING" in text and "WRITING" in text and "NEXT TEST" not in text
    from chinese_daily import theme as t
    from chinese_daily.window import range_text

    low, high = store.score_range(store.memory("L1-0380"))  # learned 3 days ago, tested on 1 day
    assert low < high and range_text(low, high) in text and "–" in range_text(low, high)
    assert win.scroll.widget().findChildren(t.RangeMeter)


def test_the_word_list_puts_the_newest_words_first_along_each_row(app, tmp_path, monkeypatch):
    from datetime import timedelta

    from chinese_daily import theme as t

    ids = ["L1-0380", "L1-0271", "L1-0354", "L1-0241", "L1-0337"]  # 我 你 他 们 是
    store, win = lesson(app, tmp_path, monkeypatch, ids[:2], write=False)  # begun three days ago
    for wid in ids[2:]:
        store.learn(wid, store.study_day() - timedelta(days=1))  # begun yesterday, in this order
    win.resize(1500, 860)
    win.render_word_list(back="home")
    columns = win.scroll.widget().findChild(t.Columns)
    columns.arrange(2)
    grid = columns.grid
    placed = sorted((grid.getItemPosition(grid.indexOf(row))[:2], row) for row in columns.widgets)
    hanzi = [row.findChildren(type(win.title))[0].text() for _, row in placed]
    assert [label_text(h) for h in hanzi] == ["是", "们", "他", "你", "我"]  # across, then down


def label_text(text):
    import re

    return html.unescape(re.sub(r"<[^>]+>", "", text.replace("<br>", "\n")))


def test_a_page_writes_at_most_three_characters_each_word_labelled(app, tmp_path, monkeypatch):
    from chinese_daily import session as session_module

    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    ids = [r[0] for r in Store(progress_path=tmp_path / "c.sqlite").db.execute(
        "SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 16")]  # each of one character
    store, win = lesson(app, tmp_path, monkeypatch, ids, words_per_day=20)  # √16 = 4 a page for reading, 3 for writing
    pad = win.pad
    assert win.direction == "write" and pad.words == [1, 1, 1] and session_module.PAD_CHARS == 3
    for w, text in zip(win.tested, pad.labels):  # each on one line
        text = label_text(text)
        assert "\n" not in text and text.startswith(w.pinyin) and text.endswith("; ".join(w.meanings[:2]))


def test_a_label_s_meanings_are_in_ink_and_the_pinyin_beside_them_is_larger(app, tmp_path, monkeypatch):
    """Their request, 6 December 2026, after the copy's label had it: the meanings, in 15 pt and grey
    beside the pinyin, were hard to read on the tablet at its angle. Pinyin alone stays in LABEL_PT,
    and the label's line on the pad is as high as its largest text."""
    import re

    from PySide6.QtGui import QFontMetricsF

    from chinese_daily import theme
    from chinese_daily.drawing import LABEL_PT, READING_PT

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0453"])  # 再
    w = store.word("L1-0453")
    assert win.prompt == "both" and win.pad.label_pt == READING_PT
    assert win.pad._bands()[0] >= QFontMetricsF(theme.font(READING_PT)).lineSpacing()
    sizes = {}
    for prompt in ("both", "pinyin", "meaning"):
        win.prompt = prompt
        label = win._pad_label(w)
        assert theme.MUTED not in label and "15pt" not in label
        sizes[prompt] = [float(s) for s in re.findall(r"font-size:([\d.]+)pt", label)]
    assert sizes == {"both": [READING_PT, LABEL_PT], "pinyin": [LABEL_PT], "meaning": [LABEL_PT]}
    win.pad.start([store.strokes("再")], labels=["zài"])  # no size of its own: a line as before
    assert win.pad.label_pt == LABEL_PT


def pen_display_pad(store, words, label="<span style='font-size:22pt'>nǐ hǎo</span>"
                    "&nbsp;&nbsp;&nbsp;to like; to be fond of; to be happy; to be pleased"):
    """A pad the size of the Wacom One 13 at 135% (1422×800), labelled, with room for notes."""
    from chinese_daily.drawing import DrawingPad

    pad = DrawingPad()
    pad.resize(1422, 800)
    pad.start([store.strokes(c) for c in "你好你好你好你好"[:sum(words)]], words, labels=[label] * len(words),
              explain=True)
    return pad


def test_four_words_have_their_labels_on_one_line_above_them(app, store):
    pad = pen_display_pad(store, [2, 2, 2, 2])
    layout = pad._layout()
    assert not layout.beside and layout.size > 240  # in one row: 137 (281 before the switches above the boxes)
    assert all(layout.labels[w].bottom() <= pad._box_rects()[2 * w].top() for w in range(4))


def test_two_words_go_one_a_row_with_their_labels_beside_them(app, store):
    pad = pen_display_pad(store, [2, 2])
    layout = pad._layout()
    boxes = pad._box_rects()
    assert layout.beside and layout.size > 320  # in one row with labels above: 315
    assert boxes[2].top() > boxes[0].bottom()  # a row each
    assert all(layout.labels[w].right() < boxes[2 * w].left() for w in range(2))
    assert all(s.right() < boxes[2 * w].left() and s.bottom() <= boxes[2 * w].bottom() + 0.5
               for w, s in enumerate(pad._skip_rects()))


def test_three_short_words_go_in_one_row_on_a_wide_pad_and_in_two_on_a_square_one(app, store):
    pad = pen_display_pad(store, [1, 1, 1])
    layout = pad._layout()
    assert layout.size > 400 and len({r.top() for r in layout.boxes}) == 1  # in two rows: 243
    pad.resize(800, 800)
    layout = pad._layout()
    tops = [r.top() for r in layout.boxes]
    assert layout.size > 240 and tops[0] == tops[1] < tops[2]  # in one row: 201


def test_five_characters_go_in_two_rows(app, store):
    pad = pen_display_pad(store, [1, 2, 2])
    layout = pad._layout()
    tops = [r.top() for r in layout.boxes]
    assert layout.size > 240 and tops[0] == tops[1] == tops[2] < tops[3] == tops[4]  # in one row: 239


def test_two_short_words_stay_side_by_side(app, store):
    pad = pen_display_pad(store, [1, 1])
    assert not pad._layout().beside and pad._box_rects()[0].top() == pad._box_rects()[1].top()


def test_parts_written_in_full_are_shown_under_the_word_on_the_pad(app, tmp_path, monkeypatch):
    from chinese_daily.strokes import part_strokes

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0349"])  # 说: 讠 words + 兑
    pad = win.pad
    box = pad.boxes[0]
    speech = next(k for k, part in enumerate(box.char.components) if part == "讠")
    for k in sorted(part_strokes(box.char, speech) - box.given):
        draw(pad, 0, box.char.medians[k])
    assert pad.explain and "words" in label_text(pad.notes[0]) and win.results is None


def test_a_word_written_from_its_pinyin_has_no_meanings_or_parts_on_the_pad(app, tmp_path, monkeypatch):
    shown_by(monkeypatch, "pinyin")
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我
    assert label_text(win.pad.labels[0]) == "wǒ" and not win.pad.explain


def test_a_word_drawn_whole_is_judged_only_when_done(pad, store):
    char = store.strokes("你")
    done = []
    pad.finished.connect(lambda: done.append(True))
    pad.start([char], whole=[True])
    assert [name for name, _rect, _word in pad._buttons()] == ["Done", "Undo"]  # with one word too
    for median in char.medians:
        draw(pad, 0, median)
    box = pad.boxes[0]
    assert len(box.inked) == len(char.medians) and not box.drawn and not pad.message and not done  # nothing judged
    draw(pad, 0, [(100, 900), (900, 100)])  # a stray stroke, taken back
    assert pad.undo() and len(box.inked) == len(char.medians)
    pad.finish_word(0)
    r = pad.result()
    assert done and box.judged and r.complete and r.mistakes == 0 and r.hinted == 0
    assert pad._buttons() == [] and not pad._open(0)


def test_a_copy_of_two_characters_keeps_each_pair_together(pad, store):
    """Until 5 December 2026 你, an empty box, 们 and an empty box stood evenly spaced."""
    from chinese_daily.drawing import GAP, WORD_GAP

    ni, men = store.strokes("你"), store.strokes("们")
    pad.start([ni, ni, men, men], [4], [set(range(len(ni.medians))), set(), set(range(len(men.medians))), set()],
              labels=["nǐmen"], copy=True)
    rects = pad._box_rects()
    gaps = [round(b.left() - a.right()) for a, b in zip(rects, rects[1:])]
    assert gaps == [GAP, WORD_GAP, GAP]
    assert rects[0].left() >= 0 and rects[-1].right() <= pad.width()


def test_a_label_too_long_shows_its_first_meaning_clear_of_the_skip_before(pad, store):
    """At 1422×800 the labels of three words were shrunk to fit, and each began 16 px after the word
    before's Skip button, so that "Skip yòng" read as one, until 5 December 2026."""
    if QFontInfo(QFont()).family() != "Noto Sans":  # Windows has another default font, Segoe UI
        pytest.skip("the labels' widths were measured in Noto Sans, the default font on Fedora")
    full = "<span style='font-size:22pt'>yòng</span>&nbsp;&nbsp;&nbsp;<span style='font-size:15pt'>" \
           "to use; to make use of; to employ; with; using</span>"
    short = "<span style='font-size:22pt'>yòng</span>&nbsp;&nbsp;&nbsp;<span style='font-size:15pt'>to use</span>"
    pad.start([store.strokes(c) for c in "出用多"], [1, 1, 1], labels=[full] * 3, short_labels=[short] * 3)
    layout = pad._layout()
    doc, place, scale = pad._fitting(pad._label_rects(1, layout), full, short)
    assert doc.toPlainText().endswith("to use") and scale == 1.0  # not shrunk
    assert place.left() - layout.skips[0].right() >= 40  # clear of the word before's Skip
    pad.start([store.strokes("用")], labels=[full], short_labels=[short])  # one word: room for the whole label
    doc, _place, scale = pad._fitting(pad._label_rects(0, pad._layout()), full, short)
    assert doc.toPlainText().endswith("using") and scale == 1.0


def test_a_writing_test_s_shorter_label_keeps_as_little_of_its_meanings_as_tells_the_word(app, tmp_path, monkeypatch):
    """Their request of 2026-12-18, the day after a gap's label was shortened (LessonWindow._gap_label):
    爱好's shorter label had its whole first meaning, "to like; to be fond of; to take pleasure in; to
    be keen on", and a word written from its meanings had none, so that 爱's was shrunk on a page of
    three words (the next test). The shorter label keeps the first meaning up to its first semicolon,
    or for a word written from its meanings, as few of their pieces as no other word begun fits:
    喜欢 fits "to like; to be fond of", and not "to love"."""
    import re

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0002", "L1-0388", "L1-0001"])  # 爱好, 喜欢, 爱
    aihao, ai = store.word("L1-0002"), store.word("L1-0001")

    def plain(label: str) -> str:
        return re.sub(r"<[^>]+>", "", label).replace("&nbsp;", " ")

    win.prompt = "both"
    assert plain(win._pad_label(aihao, short=True)) == "àihào   to like"
    win.prompt = "pinyin"
    assert win._pad_label(aihao, short=True) == ""
    win.prompt = "meaning"
    assert plain(win._pad_label(ai, short=True)) == "to love"
    short = plain(win._pad_label(aihao, short=True))
    assert not store.clear_from(aihao.id, "meaning", ["to like; to be fond of"])  # 喜欢 as well
    assert short.startswith("to like; to be fond of; ") and store.clear_from(aihao.id, "meaning", [short])
    assert len(short) < len(plain(win._pad_label(aihao)))
    full, short = win._pad_label(ai), win._pad_label(ai, short=True)  # 爱 on a page of three words
    pad = win.pad
    pad.start([store.strokes(c) for c in "再爱在"], [1, 1, 1], labels=[full] * 3, short_labels=[short] * 3)
    pad.setGeometry(0, 0, 1920, 1080)  # the pen display
    doc, _rect, scale = pad._fitting(pad._label_rects(1, pad._layout()), full, short, least=0.0)
    assert doc.toPlainText() == "to love" and scale == 1.0


def test_a_label_too_long_even_at_the_least_scale_shrinks_until_it_fits(pad, store, monkeypatch):
    """Their request, 6 December 2026: once labels were in 22 pt, 爱's label, written from its meanings
    alone on a page of three words, was cut off after "affection; t" at MIN_TEXT_SCALE. A label now
    shrinks as far as it needs to; a note still stops at MIN_TEXT_SCALE."""
    from chinese_daily.drawing import LABEL_PT, MIN_TEXT_SCALE

    full = (f"<span style='font-size:{LABEL_PT}pt'>to love; to be fond of; to like; affection; "
            "to be inclined (to do sth); to tend to (happen)</span>")
    pad.start([store.strokes(c) for c in "再爱在"], [1, 1, 1], labels=[full] * 3)  # no short label
    painted = []
    real = pad._paint_line

    def spy(p, rects, text, bottom=False, shorter="", least=MIN_TEXT_SCALE):
        painted.append(pad._fitting(rects, text, shorter, least))
        real(p, rects, text, bottom, shorter, least)

    monkeypatch.setattr(pad, "_paint_line", spy)
    pad.grab()
    assert len(painted) == 3
    for doc, rect, scale in painted:
        assert scale < MIN_TEXT_SCALE and doc.idealWidth() * scale <= rect.width() + 0.5  # whole
    assert pad._fitting(pad._label_rects(1, pad._layout()), full)[2] == MIN_TEXT_SCALE  # as a note would be


def test_undo_stands_at_the_start_of_the_label_line_well_apart_from_done(pad, store):
    """Done judges and cannot be taken back; until 5 December 2026 Undo stood 8 px left of it."""
    from chinese_daily.drawing import UNDO_GAP

    cases = [("你", [1], [True], ["nǐ"]),  # one character
             ("你好", [1, 1], [False, True], ["nǐ", "hǎo"]),  # the second of two words
             ("是是", [2], [False, True], ["shì"])]  # a copy's two boxes
    for chars, words, whole, labels in cases:
        pad.start([store.strokes(c) for c in chars], words, whole=whole, labels=labels, copy=chars == "是是")
        layout = pad._layout()
        buttons = {name: (rect, word) for name, rect, word in pad._buttons() if name in ("Done", "Undo")}
        (done, word), (undo, _) = buttons["Done"], buttons["Undo"]
        assert done.left() - undo.right() >= UNDO_GAP and undo.top() == done.top()
        assert undo.left() == layout.boxes[pad._word_boxes(word)[0]].left()  # over the word's first box
        others = [rect for name, rect, w in pad._buttons() if w != word]  # the word before's Skip
        assert all(undo.left() - rect.right() >= UNDO_GAP for rect in others if rect.right() <= undo.left())


def test_strokes_drawn_whole_that_are_wrong_or_extra_count_against_it(pad, store):
    char = store.strokes("好")
    pad.start([char], whole=[True])
    for median in char.medians[:-1]:  # the last stroke left out
        draw(pad, 0, median)
    draw(pad, 0, [(100, 900), (900, 100)])  # a stroke that is no stroke of 好
    [r] = pad.results()  # judges what is not judged yet
    box = pad.boxes[0]
    assert box.judged and r.mistakes == 1 and len(box.wrong_ink) == 1 and r.drawn == len(char.medians) - 1
    assert r.score == pytest.approx((len(char.medians) - 1 - 0.25) / len(char.medians), abs=0.01)
    pad.start([char], whole=[True])
    for median in char.medians + [char.medians[0]]:  # every stroke, then one more
        draw(pad, 0, median)
    [r] = pad.results()
    assert r.complete and r.mistakes == 1


def test_a_word_drawn_whole_starts_with_no_strokes_given(pad, store):
    chars = [store.strokes(c) for c in "你好"]
    pad.start(chars, words=[1, 1], given=[{0, 1}, {0}], whole=[True, False])
    assert pad.boxes[0].given == set() and pad.boxes[1].given == {0}
    assert [(name, word) for name, _rect, word in pad._buttons()] == [("Done", 0), ("Undo", 0), ("Skip", 0), ("Skip", 1)]


def reliably(store, chars: str, days: int = 3) -> None:
    """Record each character as written in full with no stroke shown on `days` earlier days."""
    from datetime import timedelta

    for ch in chars:
        for k in range(1, days + 1):
            store.record_written(ch, store.study_day() - timedelta(days=k))


def test_a_word_whose_characters_are_written_reliably_is_drawn_whole_in_a_lesson(app, tmp_path, monkeypatch):
    from datetime import timedelta

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我, due for writing, its writing new
    assert win.direction == "write" and win.pad.whole == set()
    store, win = lesson(app, tmp_path / "once", monkeypatch, [])
    day = store.study_day()
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5)  # read and written well, due
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5, direction="write")
    reliably(store, "我", days=1)  # written with no stroke shown on one day only
    win.session = None
    win.prepare()
    win.start()
    assert win.direction == "write" and win.pad.whole == set()
    store, win = lesson(app, tmp_path / "twice", monkeypatch, [])
    store.learn("L1-0380", day - timedelta(days=2), half_life=1, days=1)  # however lately it was learned
    store.learn("L1-0380", day - timedelta(days=2), half_life=1, days=1, direction="write")
    reliably(store, "我")
    win.session = None
    win.prepare()
    win.start()
    assert win.direction == "write" and win.pad.whole == {0} and win.pad.boxes[0].given == set()
    for median in store.strokes("我").medians:
        draw(win.pad, 0, median)
    win._backspace()  # takes the last stroke back
    assert len(win.pad.boxes[0].inked) == len(store.strokes("我").medians) - 1


def test_ctrl_z_takes_back_a_stroke_drawn_whole_and_not_what_was_typed(app, tmp_path, monkeypatch, capfd):
    """Ctrl+Z (a G-key on the user's keyboard sends it) is Undo on the pad, and Ctrl+Shift+Z (another
    G-key) puts the stroke back, from the lesson window with a box for typing in focus, and from the
    pad. Outside a writing test they undo and redo typing."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    shown_by(monkeypatch, "meaning")  # so the pinyin is typed
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我
    win.pad.start([store.strokes("我")], whole=[True])
    for median in store.strokes("我").medians:
        draw(win.pad, 0, median)
    pinyin, _meanings = win.inputs[0]
    win.activateWindow()
    app.processEvents()
    pinyin.setFocus()
    QTest.keyClicks(win.focusWidget(), "wo3")
    inked = len(win.pad.boxes[0].inked)
    QTest.keyClick(win.focusWidget(), Qt.Key_Z, Qt.ControlModifier)
    assert len(win.pad.boxes[0].inked) == inked - 1 and pinyin.text() == "wo3"
    QTest.keyClick(win.pad, Qt.Key_Z, Qt.ControlModifier)  # the pen display took the focus
    assert len(win.pad.boxes[0].inked) == inked - 2 and pinyin.text() == "wo3"
    last = store.strokes("我").medians[-1]
    QTest.keyClick(win.focusWidget(), Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    assert len(win.pad.boxes[0].inked) == inked - 1 and pinyin.text() == "wo3"
    QTest.keyClick(win.pad, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    assert len(win.pad.boxes[0].inked) == inked and win.pad.inked_order == [0] * inked
    assert not win.pad.redo()  # nothing more to put back
    win.pad.undo()
    draw(win.pad, 0, last)  # a stroke drawn: the one taken back can't be put back
    assert not win.pad.redo() and len(win.pad.boxes[0].inked) == inked

    store, win = lesson(app, tmp_path / "read", monkeypatch, ["L1-0380"], write=False)
    pinyin, (meaning,) = win.inputs[0]
    win.activateWindow()
    app.processEvents()
    meaning.setFocus()
    QTest.keyClicks(meaning, "me")
    QTest.keyClick(meaning, Qt.Key_Z, Qt.ControlModifier)
    assert meaning.text() == ""
    QTest.keyClick(meaning, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    assert meaning.text() == "me"
    pinyin.tones[0].setText("3")
    pinyin.tones[0].setFocus()
    QTest.keyClick(pinyin.tones[0], Qt.Key_Z, Qt.ControlModifier)  # nothing to undo: the box does not take it
    assert "keyPressEvent" not in capfd.readouterr().err  # it went on up, not back to the box over and over


def test_each_character_written_reliably_is_drawn_whole_whatever_the_others_in_its_word(app, tmp_path, monkeypatch):
    from datetime import timedelta

    shown_by(monkeypatch, "both")
    store, win = lesson(app, tmp_path, monkeypatch, [])
    day = store.study_day()
    store.learn("L1-0381", day - timedelta(days=12), half_life=3, days=5)  # 我们, read well and due
    store.learn("L1-0381", day - timedelta(days=12), half_life=3, days=5, direction="write")
    reliably(store, "我")  # and not 们
    win.session = None
    win.prepare()
    win.start()
    assert win.direction == "write" and win.pad.whole == {0}  # 我 drawn whole
    wo, men = win.pad.boxes
    assert wo.whole and not wo.given and not men.whole
    win.pad.reader = FakeReader()
    for median in store.strokes("我").medians[:3]:  # three of 我's seven strokes, unchecked
        draw(win.pad, 0, median)
    assert len(wo.inked) == 3 and not wo.drawn
    assert [name for name, _rect, _word in win.pad._buttons()] == ["Done", "Undo"]
    win.pad.finish_word(0)  # judges 我; 们 is still to write
    assert wo.judged and win.pad._buttons() == [] and not win.pad.done
    for k, median in enumerate(store.strokes("们").medians):  # checked stroke by stroke
        if k not in men.given:
            draw(win.pad, 1, median)
    assert men.complete and win.pad.done
    win._check_by_hand()
    [r] = win.results
    assert r.drawing.whole == ("我",) and [ch for ch, _ in r.drawing.char_scores] == ["我", "们"]
    win._next()
    assert not win._drawn_whole("我")  # 我 not written right: stroke by stroke again
    assert store.db.execute("SELECT ch FROM whole_misses").fetchall() == [("我",)]


def test_a_character_drawn_whole_and_not_written_right_is_written_stroke_by_stroke_again(app, tmp_path, monkeypatch):
    from datetime import timedelta

    shown_by(monkeypatch, "both")
    store, win = lesson(app, tmp_path, monkeypatch, [])
    day = store.study_day()
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5)  # 我, read well and due
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5, direction="write")
    reliably(store, "我")
    win.session = None
    win.prepare()
    win.start()
    assert win.direction == "write" and win.pad.whole == {0}
    win.pad.reader = FakeReader()
    for median in store.strokes("我").medians[:3]:  # three of its seven strokes
        draw(win.pad, 0, median)
    win.pad.finish_word(0)
    win._check_by_hand()
    [r] = win.results
    assert r.drawing.whole and r.score < 0.75
    assert store.written_reliably("我", 2)  # nothing is on record until the result is left
    win._next()
    assert not store.written_reliably("我", 2) and not win._drawn_whole("我")
    store.record_written("我", day)  # written with no stroke shown later the same day: not yet
    assert not win._drawn_whole("我")
    store.record_written("我", day + timedelta(days=1))  # and on a later day
    assert win._drawn_whole("我")
    store.record_whole_miss("我", day + timedelta(days=1))  # a later miss holds it back again
    assert not win._drawn_whole("我")


class FakeReader:
    """Reads every character drawn as `read_as`, or as itself if None, finding it `own` likely: not
    so likely as to be read right (recognise.SURE), so that strokes judged wrong still fail it
    (recognise.Reader)."""

    def __init__(self, read_as=None, own=0.5):
        self.read_as, self.own, self.warmed, self.asked = read_as, own, 0, []

    def warm(self):
        self.warmed += 1

    def read(self, strokes, asked, most=5):
        from chinese_daily.recognise import Reading

        self.asked.append(asked)
        if self.read_as is None:
            return Reading(asked, self.own, ((asked, self.own),))
        return Reading(asked, 0.001, ((self.read_as, 0.95), (asked, 0.001)))


def test_a_character_drawn_whole_that_reads_as_another_scores_under_the_mark(pad, store, stroke_log):
    import json
    from dataclasses import replace

    from chinese_daily.drawing import MISREAD_SCORE
    from chinese_daily.memory import WRITE_RIGHT

    char = store.strokes("未")
    pad.reader = FakeReader("末")
    pad.start([char], whole=[True])
    assert pad.reader.warmed == 1  # loaded as the word appears
    for median in char.medians:
        draw(pad, 0, median)
    [r] = pad.results()
    assert r.complete and r.mistakes == 0 and r.misread == (("未", "末"),)
    assert r.score == MISREAD_SCORE < WRITE_RIGHT and r.char_scores == (("未", MISREAD_SCORE),)
    assert r.chars[0][1] > 0.9  # its strokes alone
    accepted = replace(r, accepted=True)
    assert accepted.score == r.chars[0][1] and accepted.char_scores == r.chars
    logged = json.loads(stroke_log.read_text(encoding="utf-8").splitlines()[-1])
    assert logged["read"][0] == ["末", 0.95] and logged["own"] == 0.001 and logged["whole"]
    pad.grab()  # paints 末 in the box's corner

    pad.reader = FakeReader()  # read as itself
    pad.start([char], whole=[True])
    for median in char.medians:
        draw(pad, 0, median)
    [r] = pad.results()
    assert r.misread == () and r.score > 0.9
    pad.reader = FakeReader("末")
    pad.start([char])  # stroke by stroke: not read
    for median in char.medians:
        draw(pad, 0, median)
    assert pad.results()[0].misread == () and pad.reader.asked == []


def test_a_character_drawn_whole_under_the_mark_with_nothing_wrong_that_reads_right_is_untidy(pad, store):
    """Their request of 2026-12-10: right, at the mark for right. Since 2026-12-11 only with no stroke
    outright wrong (wrong, and not only messy): one fails it however sure the reader is."""
    from chinese_daily.memory import WRITE_RIGHT

    char = store.strokes("未")
    misplaced = [(x + 300, y) for x, y in char.medians[0]]  # its first stroke far to the right
    for own, wrong, untidy in ((0.95, 0, True), (0.5, 0, False), (0.95, 1, False)):
        pad.reader = FakeReader(own=own)
        pad.start([char], whole=[True])
        for median in char.medians[:3] + [misplaced] * wrong:  # three of its five strokes, and one wrong
            draw(pad, 0, median)
        [r] = pad.results()
        box = pad.boxes[0]
        assert r.mistakes == wrong and r.messy == 0 and not r.complete and box.own_score < WRITE_RIGHT
        assert box.untidy is untidy and r.untidy == (("未",) if untidy else ())
        assert (r.score == WRITE_RIGHT) is untidy and r.char_scores == (("未", r.score),)
        assert box.outcome == ("untidy" if untidy else "wrong")
        pad.grab()  # paints the wrong stroke red
    pad.reader = FakeReader(own=0.95)
    pad.start([char])  # stroke by stroke: not read, and so never untidy
    draw(pad, 0, misplaced)
    assert not pad.boxes[0].untidy and pad.results()[0].untidy == ()


# Three characters drawn whole on 2026-12-11 (data/strokes.jsonl), each stroke cut to 16 points: 现 in
# 出现, whose 见 has its 丨 and 𠃍 drawn too tall; 在 in 现在, whose 一 lies at the top of its 丿 instead
# of across it; and 在 in 在家, whose 丨 crosses its 丿. Then, from 2026-12-19, 地 drawn whole twice with a
# 丿 atop 土, as in 他's 亻, and 𠃌 messy (14:50) or right (17:25); 那 copied (14:42), with ㇆ written in
# two; and 欢 written with autocorrect on 2026-12-12 (its two wrong strokes left out), with a
# horizontal above 欠. And 道 drawn whole on 2026-12-13, whose 自 has its ㇆ drawn too tall; and 些 drawn whole on
# 2026-12-14, whose 止 has its short 一 drawn rising at 40°.
DRAWN = {
    "现": [
        [(254, 159), (265, 196), (272, 234), (276, 273), (277, 312), (279, 351), (280, 390), (282, 429),
         (283, 468), (283, 508), (282, 547), (276, 585), (271, 624), (265, 662), (259, 700), (263, 729)],
        [(468, 579), (448, 598), (428, 618), (407, 637), (385, 656), (362, 673), (339, 690), (316, 707),
         (293, 725), (270, 742), (248, 760), (226, 779), (204, 797), (182, 815), (159, 832), (134, 845)],
        [(107, 384), (123, 387), (140, 389), (156, 391), (173, 391), (190, 391), (206, 390), (223, 390),
         (240, 389), (256, 388), (273, 386), (290, 386), (306, 385), (323, 384), (339, 383), (356, 382)],
        [(597, 181), (600, 224), (601, 268), (600, 313), (596, 358), (590, 402), (586, 447), (582, 491),
         (579, 536), (577, 581), (573, 625), (569, 670), (564, 714), (559, 759), (552, 803), (545, 847)],
        [(585, 180), (650, 199), (724, 197), (797, 186), (870, 173), (944, 168), (971, 220), (961, 293),
         (950, 367), (938, 440), (924, 513), (911, 586), (901, 659), (900, 734), (908, 807), (927, 879)],
        [(731, 307), (722, 357), (719, 408), (716, 460), (710, 510), (701, 561), (689, 611), (672, 659),
         (652, 706), (630, 753), (607, 799), (583, 844), (557, 889), (531, 933), (501, 974), (459, 1000)],
        [(807, 460), (794, 488), (784, 532), (774, 576), (764, 621), (753, 665), (743, 709), (732, 753),
         (720, 797), (709, 841), (703, 886), (725, 923), (766, 942), (810, 952), (856, 957), (901, 959)],
    ],
    "在 in 现在": [
        [(514, 252), (516, 292), (519, 332), (521, 372), (522, 411), (519, 451), (515, 491), (510, 530),
         (505, 570), (501, 610), (498, 650), (497, 689), (495, 729), (496, 769), (501, 809), (524, 827)],
        [(256, 818), (297, 811), (338, 813), (379, 820), (421, 826), (462, 830), (504, 832), (546, 832),
         (587, 832), (629, 829), (670, 825), (712, 819), (752, 810), (793, 800), (832, 787), (872, 774)],
        [(390, 502), (394, 501), (417, 508), (441, 514), (464, 519), (488, 523), (512, 524), (537, 525),
         (561, 525), (585, 523), (609, 521), (633, 518), (657, 514), (681, 510), (704, 506), (728, 500)],
        [(184, 237), (175, 266), (178, 317), (181, 368), (182, 419), (180, 470), (175, 521), (169, 571),
         (159, 621), (152, 672), (147, 723), (143, 774), (143, 825), (147, 876), (154, 926), (176, 968)],
        [(395, 90), (385, 124), (369, 161), (347, 194), (320, 223), (293, 252), (265, 281), (238, 309),
         (211, 338), (185, 368), (159, 398), (133, 428), (107, 458), (82, 489), (55, 518), (25, 544)],
        [(213, 149), (256, 167), (303, 170), (350, 168), (397, 162), (444, 155), (491, 147), (538, 140),
         (584, 131), (631, 124), (678, 117), (725, 112), (772, 107), (819, 105), (867, 104), (914, 105)],
    ],
    "在 in 在家": [
        [(164, 265), (166, 301), (168, 340), (168, 378), (167, 416), (165, 455), (162, 493), (158, 531),
         (153, 570), (148, 608), (141, 645), (134, 683), (125, 721), (116, 758), (105, 795), (104, 829)],
        [(415, 104), (401, 136), (386, 173), (371, 209), (354, 245), (336, 280), (315, 313), (292, 345),
         (268, 376), (242, 406), (215, 435), (186, 461), (154, 484), (119, 503), (82, 515), (43, 521)],
        [(254, 178), (289, 179), (329, 179), (369, 177), (409, 175), (448, 172), (488, 169), (528, 167),
         (568, 165), (608, 164), (648, 165), (688, 165), (728, 167), (768, 170), (808, 175), (847, 182)],
        [(616, 266), (616, 307), (613, 348), (608, 389), (602, 429), (596, 470), (589, 510), (584, 551),
         (578, 591), (574, 632), (570, 673), (568, 714), (566, 755), (567, 795), (571, 836), (580, 876)],
        [(276, 941), (293, 940), (328, 924), (364, 910), (402, 900), (440, 892), (479, 886), (517, 883),
         (556, 879), (595, 876), (634, 874), (673, 873), (712, 873), (751, 873), (790, 872), (814, 856)],
        [(339, 606), (362, 586), (390, 572), (418, 561), (448, 553), (478, 546), (509, 541), (539, 537),
         (570, 534), (601, 532), (632, 532), (663, 533), (694, 534), (724, 536), (755, 539), (785, 545)],
    ],
    "地 in 地点": [
        [(181, 103), (168, 137), (169, 188), (175, 238), (178, 289), (177, 340), (172, 390), (166, 440),
         (161, 491), (159, 541), (161, 592), (166, 642), (166, 693), (160, 743), (153, 794), (149, 842)],
        [(341, 645), (310, 659), (280, 678), (253, 700), (228, 725), (204, 750), (181, 776), (158, 803),
         (136, 830), (115, 858), (93, 886), (71, 912), (48, 939), (23, 963), (-3, 986), (-33, 1003)],
        [(17, 491), (33, 483), (50, 478), (68, 473), (85, 469), (103, 466), (121, 463), (139, 460), (157, 459),
         (175, 457), (193, 456), (211, 455), (230, 455), (248, 455), (266, 455), (284, 455)],
        [(477, 135), (471, 217), (458, 298), (448, 379), (444, 461), (438, 543), (426, 624), (407, 703),
         (387, 783), (380, 864), (439, 915), (521, 919), (603, 915), (685, 914), (767, 915), (848, 910)],
        [(623, 241), (619, 278), (614, 316), (610, 355), (604, 393), (599, 431), (591, 469), (582, 506),
         (573, 544), (564, 581), (556, 619), (550, 657), (546, 695), (544, 734), (545, 772), (553, 810)],
        [(355, 476), (427, 453), (497, 423), (568, 396), (640, 372), (713, 350), (786, 330), (860, 311),
         (904, 359), (904, 435), (894, 510), (887, 586), (875, 661), (856, 734), (800, 756), (724, 757)],
    ],
    "地 with a 丿, 𠃌 messy": [
        [(344, 93), (329, 101), (314, 112), (298, 122), (283, 132), (267, 142), (252, 152), (236, 162),
         (221, 173), (205, 183), (190, 194), (175, 204), (160, 215), (144, 225), (129, 236), (114, 247)],
        [(226, 173), (226, 214), (227, 254), (227, 295), (228, 336), (228, 376), (226, 417), (223, 457),
         (222, 498), (223, 539), (221, 579), (218, 620), (216, 660), (207, 700), (201, 739), (195, 775)],
        [(291, 678), (279, 694), (265, 710), (249, 723), (233, 736), (216, 748), (199, 760), (182, 771),
         (165, 783), (147, 794), (129, 804), (111, 815), (93, 825), (75, 836), (58, 847), (41, 859)],
        [(96, 490), (100, 480), (114, 476), (128, 475), (142, 473), (156, 472), (170, 470), (184, 469),
         (198, 467), (212, 465), (226, 463), (240, 460), (254, 458), (268, 455), (282, 453), (296, 451)],
        [(500, 141), (486, 223), (480, 308), (475, 393), (468, 478), (455, 562), (439, 646), (422, 730),
         (408, 813), (481, 855), (566, 858), (651, 850), (735, 835), (818, 817), (903, 810), (982, 817)],
        [(642, 225), (642, 260), (643, 295), (642, 330), (641, 365), (638, 400), (635, 435), (630, 469),
         (626, 504), (622, 539), (617, 574), (613, 608), (610, 643), (609, 678), (610, 713), (620, 746)],
        [(380, 407), (434, 370), (505, 344), (576, 315), (645, 282), (712, 247), (778, 209), (844, 171),
         (887, 227), (902, 302), (908, 378), (899, 453), (877, 526), (854, 599), (809, 657), (734, 663)],
    ],
    "地 with a 丿, 𠃌 right": [
        [(308, 90), (296, 104), (281, 118), (267, 131), (252, 143), (236, 156), (221, 168), (205, 180),
         (189, 192), (174, 204), (159, 216), (143, 228), (127, 239), (111, 250), (95, 262), (79, 272)],
        [(196, 205), (191, 215), (186, 259), (177, 302), (169, 345), (162, 389), (154, 432), (147, 476),
         (141, 519), (137, 563), (136, 607), (136, 651), (139, 695), (141, 739), (137, 783), (131, 823)],
        [(318, 728), (302, 724), (281, 735), (260, 749), (240, 761), (219, 774), (199, 786), (178, 798),
         (157, 810), (137, 823), (116, 836), (97, 850), (78, 865), (60, 881), (43, 898), (31, 912)],
        [(44, 476), (62, 476), (82, 477), (102, 476), (122, 476), (142, 474), (161, 473), (181, 472),
         (201, 471), (221, 470), (241, 469), (261, 469), (281, 469), (301, 469), (321, 469), (341, 468)],
        [(462, 141), (459, 221), (448, 301), (441, 381), (426, 460), (427, 541), (423, 621), (408, 700),
         (404, 779), (467, 820), (545, 837), (626, 836), (706, 837), (786, 831), (866, 827), (941, 808)],
        [(636, 209), (633, 243), (629, 280), (624, 317), (619, 354), (615, 391), (612, 429), (609, 466),
         (606, 503), (603, 540), (599, 578), (595, 615), (588, 652), (582, 688), (576, 725), (575, 759)],
        [(344, 563), (418, 533), (491, 501), (566, 469), (639, 436), (709, 397), (777, 353), (842, 306),
         (908, 284), (902, 363), (886, 442), (872, 521), (863, 601), (836, 677), (791, 721), (711, 726)],
    ],
    "那 copied": [
        [(95, 142), (118, 133), (145, 126), (172, 125), (199, 123), (227, 120), (254, 118), (281, 117),
         (309, 117), (336, 118), (363, 119), (391, 119), (418, 118), (445, 117), (473, 116), (499, 116)],
        [(508, 115), (524, 169), (527, 228), (525, 288), (524, 348), (529, 408), (527, 468), (522, 527),
         (518, 587), (510, 647), (503, 707), (496, 766), (469, 817), (422, 855), (384, 901), (333, 930)],
        [(296, 143), (312, 198), (317, 258), (319, 319), (317, 380), (311, 441), (300, 501), (286, 560),
         (272, 620), (256, 679), (236, 736), (209, 791), (175, 842), (133, 886), (89, 928), (42, 959)],
        [(99, 350), (130, 345), (162, 343), (194, 340), (226, 337), (258, 334), (290, 333), (322, 333),
         (354, 334), (386, 336), (418, 337), (450, 337), (482, 336), (514, 336), (546, 336), (578, 339)],
        [(96, 623), (123, 618), (152, 616), (181, 615), (211, 615), (240, 613), (269, 611), (298, 609),
         (326, 605), (355, 602), (384, 598), (413, 594), (442, 592), (471, 589), (500, 587), (529, 587)],
        [(691, 166), (687, 208), (680, 250), (673, 291), (665, 333), (657, 374), (650, 416), (644, 458),
         (639, 499), (635, 542), (633, 584), (633, 626), (634, 668), (641, 710), (653, 750), (667, 790)],
        [(689, 153), (761, 140), (837, 149), (908, 179), (958, 231), (923, 298), (871, 354), (815, 407),
         (751, 450), (748, 499), (814, 539), (876, 584), (899, 657), (887, 731), (836, 787), (762, 792)],
    ],
    "欢 by autocorrect": [
        [(535, 179), (554, 175), (580, 174), (606, 171), (632, 169), (658, 168), (684, 168), (710, 168),
         (736, 167), (762, 167), (788, 165), (814, 165), (840, 164), (866, 164), (892, 163), (917, 163)],
        [(905, 284), (902, 334), (888, 382), (868, 428), (843, 471), (815, 513), (785, 553), (753, 591),
         (720, 629), (685, 665), (648, 699), (608, 730), (567, 758), (526, 787), (483, 813), (437, 831)],
        [(611, 184), (596, 185), (583, 193), (570, 202), (558, 212), (546, 222), (534, 233), (523, 244),
         (511, 255), (501, 266), (490, 278), (480, 290), (469, 302), (461, 315), (453, 328), (447, 343)],
        [(85, 224), (118, 198), (199, 204), (280, 202), (361, 202), (406, 256), (389, 335), (363, 412),
         (336, 488), (303, 562), (264, 633), (221, 701), (176, 769), (130, 836), (82, 901), (26, 959)],
        [(692, 395), (695, 437), (700, 478), (707, 519), (715, 561), (723, 602), (730, 643), (737, 685),
         (743, 726), (750, 767), (758, 808), (769, 849), (786, 887), (814, 918), (851, 937), (892, 937)],
        [(571, 288), (605, 272), (644, 277), (683, 283), (723, 284), (763, 282), (802, 279), (842, 279),
         (882, 281), (921, 284), (961, 287), (944, 311), (920, 342), (896, 374), (873, 407), (849, 438)],
        [(72, 223), (69, 264), (65, 305), (69, 347), (81, 387), (98, 424), (117, 461), (138, 498),
         (161, 532), (187, 565), (215, 595), (248, 621), (283, 642), (321, 660), (359, 678), (396, 696)],
    ],
    "道 with 自's ㇆ messy": [
        [(96, 924), (121, 871), (151, 819), (182, 768), (222, 725), (274, 748), (313, 792), (358, 832),
         (409, 862), (462, 891), (516, 915), (572, 934), (631, 946), (690, 950), (750, 947), (808, 935)],
        [(101, 338), (136, 333), (174, 338), (211, 338), (249, 333), (286, 327), (304, 349), (302, 387),
         (296, 424), (290, 461), (282, 498), (274, 535), (271, 573), (275, 610), (283, 647), (291, 684)],
        [(145, 116), (158, 119), (171, 122), (184, 125), (197, 128), (210, 132), (222, 138), (234, 144),
         (246, 150), (257, 158), (267, 166), (278, 175), (288, 184), (298, 193), (307, 203), (316, 212)],
        [(548, 212), (547, 240), (549, 267), (550, 295), (551, 323), (551, 351), (551, 378), (550, 406),
         (550, 434), (548, 462), (547, 490), (544, 517), (543, 545), (540, 573), (540, 600), (543, 628)],
        [(547, 211), (582, 210), (630, 209), (677, 202), (724, 192), (771, 185), (818, 193), (825, 238),
         (823, 285), (821, 333), (822, 381), (826, 429), (830, 476), (828, 524), (821, 571), (810, 617)],
        [(551, 365), (540, 360), (558, 358), (576, 357), (594, 356), (612, 355), (630, 353), (648, 351),
         (666, 348), (684, 347), (702, 345), (721, 343), (739, 343), (757, 342), (775, 343), (793, 345)],
        [(553, 498), (562, 497), (578, 495), (595, 493), (612, 492), (629, 492), (646, 490), (663, 489),
         (679, 488), (696, 487), (713, 485), (730, 483), (747, 481), (763, 480), (780, 478), (797, 477)],
        [(543, 586), (555, 585), (567, 587), (578, 588), (590, 589), (602, 591), (614, 592), (626, 593),
         (638, 593), (650, 593), (662, 591), (674, 590), (685, 588), (697, 585), (709, 582), (720, 578)],
        [(672, 45), (676, 32), (680, 38), (681, 52), (684, 67), (685, 81), (685, 96), (685, 111),
         (684, 125), (682, 140), (679, 154), (676, 169), (672, 183), (668, 197), (666, 211), (664, 226)],
        [(476, 146), (505, 141), (536, 139), (566, 138), (597, 138), (628, 139), (658, 140), (689, 140),
         (720, 140), (750, 139), (781, 137), (812, 135), (842, 133), (873, 131), (903, 129), (934, 129)],
        [(812, 31), (810, 37), (807, 43), (804, 50), (802, 56), (798, 62), (795, 68), (792, 74),
         (788, 80), (784, 85), (780, 91), (776, 96), (772, 102), (767, 107), (763, 113), (759, 118)],
        [(523, 83), (527, 83), (532, 85), (536, 87), (540, 87), (545, 88), (549, 89), (553, 91),
         (558, 92), (562, 93), (566, 93), (571, 94), (575, 95), (579, 96), (584, 98), (588, 99)],
    ],
    "些 with 止's 一 steep": [
        [(113, 640), (138, 630), (181, 614), (223, 594), (266, 577), (309, 560), (352, 543), (395, 528),
         (439, 513), (483, 497), (527, 485), (570, 469), (613, 452), (657, 437), (701, 424), (744, 409)],
        [(302, 95), (303, 123), (306, 154), (307, 185), (308, 216), (309, 246), (310, 277), (304, 307),
         (299, 338), (299, 369), (302, 400), (301, 431), (296, 461), (293, 492), (292, 522), (294, 551)],
        [(513, 93), (520, 112), (527, 139), (532, 167), (534, 195), (534, 224), (534, 253), (534, 281),
         (535, 309), (537, 338), (537, 366), (538, 395), (537, 423), (539, 451), (538, 468), (538, 440)],
        [(560, 299), (572, 289), (584, 278), (596, 267), (608, 257), (620, 246), (632, 235), (644, 225),
         (656, 215), (669, 205), (681, 194), (693, 183), (704, 173), (716, 162), (729, 152), (738, 148)],
        [(825, 99), (826, 113), (817, 142), (806, 171), (797, 200), (792, 230), (793, 261), (795, 291),
         (797, 322), (802, 351), (831, 346), (860, 336), (889, 327), (919, 319), (949, 313), (979, 310)],
        [(836, 228), (832, 217), (843, 210), (853, 201), (863, 193), (874, 186), (885, 178), (895, 171),
         (906, 163), (918, 157), (930, 151), (941, 144), (952, 138), (964, 131), (976, 125), (987, 119)],
        [(108, 700), (163, 679), (219, 658), (277, 642), (336, 632), (395, 626), (454, 621), (514, 618),
         (574, 617), (633, 618), (693, 621), (753, 624), (812, 628), (872, 630), (931, 632), (991, 635)],
        [(140, 765), (194, 769), (249, 767), (304, 764), (359, 759), (413, 756), (468, 754), (523, 752),
         (578, 751), (632, 751), (687, 750), (742, 749), (797, 748), (851, 747), (906, 745), (961, 744)],
    ],
}


def test_a_stroke_with_poor_proportions_is_messy_and_one_crossing_a_line_wrongly_is_wrong(pad, store):
    """Their request of 2026-12-11: messy can excuse poor proportions, but not a stroke crossing another
    where it should not. 见's 丨 and 𠃍 in 现 are messy: in UNTIDY, counted, and 现 right but untidy.
    在's 丨 through its 丿 is wrong: in red, and it costs as a wrong stroke does (在 still reaches the
    mark). Since their request of 2026-12-13 (strokes._stops), 地's 乚, with 也's 𠃌 begun 96 units left
    of it (180 in print), is messy, and so is 在's 一, crossing its 丿 85 units below the 丿's top (217 in
    print): until then each counted as stopping at the other stroke, and was wrong."""
    from PySide6.QtGui import QColor, QFontDatabase

    from chinese_daily import theme as t
    from chinese_daily.memory import WRITE_RIGHT

    if "Noto Serif CJK SC" not in QFontDatabase.families():  # as on GitHub's Windows machine
        pytest.skip("the strokes were drawn over Noto Serif CJK SC's characters, which other fonts draw "
                    "otherwise: on Windows one of 现's strokes counted as wrong (2026-12-11 to 2026-12-15)")
    for name, messy, mistakes, outcome in (("现", {0: [4], 1: [5]}, 0, "untidy"), ("在 in 现在", {0: [0]}, 0, "untidy"),
                                           ("在 in 在家", {}, 1, "right"), ("地 in 地点", {0: [5]}, 0, "untidy")):
        pad.reader = FakeReader(own=0.5)
        pad.start([store.strokes(name[0])], whole=[True], font="Noto Serif CJK SC")
        for stroke in DRAWN[name]:
            draw(pad, 0, stroke)
        [r] = pad.results()
        box = pad.boxes[0]
        assert box.messy == messy and r.messy == len(messy) and r.mistakes == mistakes, name
        assert box.outcome == outcome and r.score >= WRITE_RIGHT and r.untidy == ((name[0],) if messy else ()), name
        image = pad.grab(pad._box_rects()[0].toRect()).toImage()
        colours = {image.pixelColor(x, y).name() for x in range(image.width()) for y in range(image.height())}
        assert (QColor(t.UNTIDY).name() in colours) == bool(messy), name
        assert (QColor(t.ACCENT).name() in colours) == bool(mistakes), name


def test_a_dot_drawn_in_another_direction_is_messy(store):
    """A dot may be drawn in any direction (strokes.DOT): 点's last dot drawn up to the right, across
    its printed one, is wrong to the checker but only messy."""
    from chinese_daily.glyphs import in_font
    from chinese_daily.strokes import Writing

    char, _ = in_font(store.strokes("点"), "Noto Serif CJK SC")
    w = Writing(char)
    for median in char.medians[:8]:
        assert w.add(median).ok
    (x0, y0), (x1, y1) = char.medians[8][0], char.medians[8][-1]
    across = [(x0, y1), ((x0 + x1) / 2, (y0 + y1) / 2), (x1, y0)]
    assert not w.add(across).ok and w.messy([across]) == {0: [8]}
    assert w.messy([[(x + 400, y) for x, y in across]]) == {}  # but not far from where it belongs


def test_a_stroke_drawn_whole_over_a_part_already_written_may_be_messy(pad, store):
    """Their request of 2026-12-19, after 地's 𠃌, drawn whole in 地上 and in 地点, went red when it was
    only messy: its bar showed as written, since another stroke had been taken as that part of 𠃌, and
    𠃌 was then no printed stroke left for a messy stroke to be taken as. Here a bar 60 units below 𠃌's
    is taken as that part, and 𠃌 is drawn whole after the rest, 120 units too low, over the bar. A
    turning stroke written in part now counts as not yet written, and the messy stroke taken as it
    drops the part, uncounted, as a right one does: 𠃌 shows in UNTIDY and counts once, for
    MESSY_WORTH, and 地 is untidy. Until then 𠃌 was wrong, in red, with its bar drawn as written. (The
    bar where print has it would lie 120 units from 𠃌 drawn whole, further than GONE_OVER: another
    stroke, and wrong.)"""
    from PySide6.QtGui import QColor

    from chinese_daily import theme as t
    from chinese_daily.drawing import MESSY_WORTH, stroke_worth

    char = store.strokes("地")
    pad.reader = FakeReader(own=0.5)
    pad.start([char], whole=[True])
    m = char.medians
    bar = [(x, y + 60) for x, y in segments(m[3])[0]]
    for stroke in (m[0], m[1], m[2], bar, m[4], m[5], [(x, y + 120) for x, y in m[3]]):
        draw(pad, 0, stroke)
    [r] = pad.results()
    box = pad.boxes[0]
    assert box.messy == {0: [3]} and r.messy == 1 and r.mistakes == 0
    assert box.writing.labels == [0, 1, 2, 4, 5] and box.writing.part_lines() == []  # the bar dropped
    assert r.recalled == pytest.approx(sum(stroke_worth(x) for x in box.writing.closeness()) + MESSY_WORTH)
    assert box.outcome == "untidy" and r.untidy == ("地",)
    image = pad.grab(pad._box_rects()[0].toRect()).toImage()
    colours = {image.pixelColor(x, y).name() for x in range(image.width()) for y in range(image.height())}
    assert QColor(t.UNTIDY).name() in colours and QColor(t.ACCENT).name() not in colours


def test_a_part_that_lies_off_its_stroke_written_whole_later_is_another_stroke_and_wrong(pad, store):
    """Their request of 2026-12-19. 地 drawn whole that day began with a 丿 atop 土, as in 他's 亻, which,
    as the first stroke, was taken as the bar of 𠃌. Once 𠃌 was written whole, messy or right, the 丿
    was dropped, uncounted, and shown nowhere. It lies over 250 units from 𠃌 (GONE_OVER) and is no
    stroke when judged again (strokes.Writing._went_over), so it is wrong now, in red."""
    from PySide6.QtGui import QColor, QFontDatabase

    from chinese_daily import theme as t

    if "Noto Serif CJK SC" not in QFontDatabase.families():
        pytest.skip("the strokes were drawn over Noto Serif CJK SC's characters")
    for name, messy, outcome in (("地 with a 丿, 𠃌 messy", {0: [3]}, "untidy"), ("地 with a 丿, 𠃌 right", {}, "right")):
        pad.reader = FakeReader(own=0.5)
        pad.start([store.strokes("地")], whole=[True], font="Noto Serif CJK SC")
        for stroke in DRAWN[name]:
            draw(pad, 0, stroke)
        [r] = pad.results()
        box = pad.boxes[0]
        assert box.messy == messy and r.mistakes == 1 and box.outcome == outcome, name
        assert box.wrong_ink[-1] == box.inked[0] and box.writing.done == ({0, 1, 2, 4, 5} if messy else set(range(6))), name
        image = pad.grab(pad._box_rects()[0].toRect()).toImage()
        colours = {image.pixelColor(x, y).name() for x in range(image.width()) for y in range(image.height())}
        assert QColor(t.ACCENT).name() in colours and (QColor(t.UNTIDY).name() in colours) == bool(messy), name


def test_a_part_dropped_for_its_stroke_written_whole_is_judged_again_as_if_drawn_last(store):
    """那 copied on 2026-12-19: ㇆ was written in two, its upright taken as 阝's 丨, so that 阝's own 丨
    was taken as part of ㇌, 128 units from ㇌ as drawn whole next. Judged again, as if drawn last, it
    is 阝's 丨, and ㇆'s upright the rest of ㇆: no stroke is wrong."""
    from PySide6.QtGui import QFontDatabase

    from chinese_daily.glyphs import in_font
    from chinese_daily.strokes import Writing

    if "Noto Serif CJK SC" not in QFontDatabase.families():
        pytest.skip("the strokes were drawn over Noto Serif CJK SC's characters")
    char, _ = in_font(store.strokes("那"), "Noto Serif CJK SC")
    w = Writing(char)
    assert all(w.add(stroke).ok for stroke in DRAWN["那 copied"])
    assert w.stray == [] and w.complete and w.owners()[-1] == 5


def test_a_part_dropped_for_a_messy_stroke_is_judged_again_and_may_move_the_others(store):
    """道 drawn whole on 2026-12-13: 自's first inner 一 was taken as the bar of its ㇆, and the other
    two 一 each one place down. Once the ㇆, drawn too tall, is messy, that 一 is dropped, 136 units
    from it; judged again, it is the first inner 一, and the other two go back to their places, the
    printed strokes the messy ones are taken as left alone (strokes.Writing._relabel's `avoid`)."""
    from PySide6.QtGui import QFontDatabase

    from chinese_daily.glyphs import in_font
    from chinese_daily.strokes import Writing

    if "Noto Serif CJK SC" not in QFontDatabase.families():
        pytest.skip("the strokes were drawn over Noto Serif CJK SC's characters")
    char, _ = in_font(store.strokes("道"), "Noto Serif CJK SC")
    # Once _take checks all open candidates at NEARLY, the original recording already recognises 自's
    # three inner 一 directly as [6, 7, 8]; shifting the first inner 一 30 units higher onto ㇆'s bar
    # still exercises the part-drop + relabel path.
    w_raw = Writing(char)
    wrong_raw = [stroke for stroke in DRAWN["道 with 自's ㇆ messy"] if not w_raw.add(stroke).ok]
    assert w_raw.labels[3:6] == [6, 7, 8] and w_raw.messy(wrong_raw) == {0: [4], 1: [5], 2: [0]}
    shifted = list(DRAWN["道 with 自's ㇆ messy"])
    shifted[5] = [(x, y - 30) for x, y in shifted[5]]
    w = Writing(char)
    wrong = [stroke for stroke in shifted if not w.add(stroke).ok]
    assert w.labels[3:6] == [12, 6, 7]  # the 一 inside 自, as the bar of ㇆ and the first two 一
    assert w.messy(wrong) == {0: [4], 1: [5], 3: [0]}
    assert w.stray == [] and w.owners()[-1] == 6 and {6, 7, 8} <= w.done


def test_a_stroke_shown_to_be_no_stroke_by_a_messy_one_may_be_messy_itself(pad, store):
    """些 drawn whole on 2026-12-14: 止's tall 丨 was taken as part of 匕's 乚, and 乚, drawn small, is
    messy, which drops that part. Judged again, the 丨 is in the wrong place for 止's (whose short 一,
    drawn rising at 40°, was taken as 匕's 丿), so it was wrong until their request of 2026-12-19;
    found again with the messy strokes, it is messy, as 止's tall 丨. 匕's own 丿 stays wrong: 止's 一
    is no horizontal even as messy, so one stroke is wrong either way."""
    from PySide6.QtGui import QFontDatabase

    if "Noto Serif CJK SC" not in QFontDatabase.families():
        pytest.skip("the strokes were drawn over Noto Serif CJK SC's characters")
    pad.reader = FakeReader(own=0.5)
    pad.start([store.strokes("些")], whole=[True], font="Noto Serif CJK SC")
    for stroke in DRAWN["些 with 止's 一 steep"]:
        draw(pad, 0, stroke)
    [r] = pad.results()
    box = pad.boxes[0]
    assert box.messy == {0: [5], 2: [0]} and r.messy == 2 and r.mistakes == 1
    assert box.wrong_ink[2] == box.inked[2]  # 止's tall 丨, the third stroke drawn


def test_with_autocorrect_a_part_found_to_be_another_stroke_fades_in_red_and_counts_as_wrong(pad, store):
    """欢 of 2026-12-12, written with autocorrect: its first stroke, a horizontal above 欠, was taken as
    the bar of 欠's ㇇ and shown right; ㇇ written whole later, 118 units below it, dropped it,
    uncounted. Since their request of 2026-12-19 it is judged again then, is no stroke, fades in red
    and counts as wrong."""
    from PySide6.QtGui import QFontDatabase

    if "Noto Serif CJK SC" not in QFontDatabase.families():
        pytest.skip("the strokes were drawn over Noto Serif CJK SC's characters")
    pad.start([store.strokes("欢")], whole=[False], font="Noto Serif CJK SC")
    strokes = DRAWN["欢 by autocorrect"]
    for stroke in strokes[:5]:
        draw(pad, 0, stroke)
    assert pad.boxes[0].wrong == 0 and not pad.failed
    draw(pad, 0, strokes[5])  # ㇇ whole
    assert pad.boxes[0].wrong == 1 and len(pad.failed) == 1
    draw(pad, 0, strokes[6])
    [r] = pad.results()
    assert pad.boxes[0].complete and r.mistakes == 1


def test_an_untidy_character_counts_as_written_right_in_a_lesson(app, tmp_path, monkeypatch):
    from datetime import timedelta

    from chinese_daily.memory import WRITE_RIGHT

    shown_by(monkeypatch, "both")
    store, win = lesson(app, tmp_path, monkeypatch, [])
    day = store.study_day()
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5)  # 我, read well and due
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5, direction="write")
    reliably(store, "我")
    win.session = None
    win.prepare()
    win.start()
    win.pad.reader = FakeReader(own=0.95)
    for median in store.strokes("我").medians[:3]:  # three of its seven strokes
        draw(win.pad, 0, median)
    win.pad.finish_word(0)
    win._check_by_hand()
    [r] = win.results
    assert r.drawing.untidy == ("我",) and r.drawing.score == WRITE_RIGHT
    assert ("Untidy", None) in [row[:2] for row in win._mark_rows(r)]
    win._next()
    assert store.written_reliably("我", 2) and win.pad.copy is False  # no miss on record, and nothing to copy


def test_a_word_drawn_whole_that_reads_as_another_can_be_accepted_in_a_lesson(app, tmp_path, monkeypatch):
    from datetime import timedelta

    from PySide6.QtWidgets import QPushButton

    from chinese_daily.drawing import MISREAD_SCORE

    shown_by(monkeypatch, "both")
    store, win = lesson(app, tmp_path, monkeypatch, [])
    day = store.study_day()
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5)  # 我, read well and due
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5, direction="write")
    reliably(store, "我")
    win.session = None
    win.prepare()
    win.start()
    assert win.direction == "write" and win.pad.whole == {0}
    win.pad.reader = FakeReader("找")
    for median in store.strokes("我").medians:
        draw(win.pad, 0, median)
    win.pad.finish_word(0)
    win._check_by_hand()
    [r] = win.results
    text = page_text(win)
    assert r.score == MISREAD_SCORE and "Read as" in text and "找" in text
    QApplication.processEvents()
    buttons = [b.text() for b in win.footer.findChildren(QPushButton) if b.isVisibleTo(win)]
    assert "Accept my writing  ·  A" in buttons
    win.accept_meaning()  # A
    [r] = win.results
    assert r.accepted and r.drawing.accepted and r.score > 0.9 and "(accepted)" in page_text(win)
    win._next()
    assert store.character_scores("我")[0][2] > 0.9  # its own score, no longer held under the mark
    assert win._drawn_whole("我")  # and it is still drawn whole


def test_a_character_drawn_whole_that_reads_as_another_is_written_stroke_by_stroke_again(app, tmp_path, monkeypatch):
    from datetime import timedelta

    shown_by(monkeypatch, "both")
    store, win = lesson(app, tmp_path, monkeypatch, [])
    day = store.study_day()
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5)  # 我, read well and due
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5, direction="write")
    reliably(store, "我")
    win.session = None
    win.prepare()
    win.start()
    win.pad.reader = FakeReader("找")
    for median in store.strokes("我").medians:
        draw(win.pad, 0, median)
    win.pad.finish_word(0)
    win._check_by_hand()
    win._next()  # not accepted
    assert not win._drawn_whole("我")


def test_the_pinyin_is_typed_into_a_box_for_each_syllable_and_its_tone(app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0381"], write=False)  # 我们 wǒmen
    pinyin, (meaning,) = win.inputs[0]
    assert len(pinyin.syllables) == 2 and len(pinyin.tones) == 2
    win.activateWindow()
    app.processEvents()
    pinyin.setFocus()
    for key in "wo3men5":  # typed as into one box: each tone number moves on to the next syllable
        QTest.keyClicks(win.focusWidget(), key)
    assert [s.text() for s in pinyin.syllables] == ["wo", "men"] and [k.text() for k in pinyin.tones] == ["3", "5"]
    assert pinyin.text() == "wo3 men5" and win.focusWidget() is pinyin.tones[1]
    QTest.keyClick(win.focusWidget(), Qt.Key_Backspace)  # takes the 5
    QTest.keyClick(win.focusWidget(), Qt.Key_Backspace)  # and then the n of men
    assert pinyin.text() == "wo3 me"
    pinyin.setText("")
    pinyin.setFocus()
    for key in "women5":  # both syllables in the first box: spread when the tone is typed
        QTest.keyClicks(win.focusWidget(), key)
    assert [s.text() for s in pinyin.syllables] == ["wo", "men"] and [k.text() for k in pinyin.tones] == ["", "5"]
    pinyin.setText("gon3men5")  # a misspelt syllable in its own box still counts as a syllable
    meaning.setText("we")
    win.shown_at -= 1.0
    win._check_by_hand()
    r, = win.results
    assert r.check.readable and r.check.syllables[1].sound_ok and not r.check.syllables[0].sound_ok


def test_letters_typed_after_the_last_tone_number_go_on_into_the_meaning_box(app, tmp_path, monkeypatch):
    """Their request of 2026-12-18: they went back into the last syllable's box."""
    from PySide6.QtTest import QTest

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0381"], write=False)  # 我们 wǒmen
    pinyin, (meaning,) = win.inputs[0]
    assert pinyin.after is meaning
    win.activateWindow()
    app.processEvents()
    pinyin.setFocus()
    for key in "wo3men5we":
        QTest.keyClicks(win.focusWidget(), key)
    assert pinyin.text() == "wo3 men5" and meaning.text() == "we" and win.focusWidget() is meaning


def test_an_r_typed_after_the_tone_number_of_a_word_ending_in_erhua_joins_its_syllable(app, tmp_path, monkeypatch):
    from PySide6.QtTest import QTest

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0252"], write=False)  # 哪儿 nǎr
    pinyin, (meaning,) = win.inputs[0]
    win.activateWindow()
    app.processEvents()
    pinyin.setFocus()
    for key in "na3rwhere":
        QTest.keyClicks(win.focusWidget(), key)
    assert pinyin.text() == "nar3" and meaning.text() == "where"


def test_letters_typed_into_a_tone_box_go_on_into_the_next_box_that_takes_letters(app):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit

    from chinese_daily.pinyin_boxes import PinyinBoxes

    boxes = PinyinBoxes(2)
    QTest.keyClicks(boxes.tones[0], "m")  # the next syllable's box
    QTest.keyClicks(boxes.tones[1], "e")  # with no meaning box, back into the last syllable's
    assert boxes.syllables[1].text() == "me"
    erhua = PinyinBoxes(1, erhua=True)
    erhua.after = QLineEdit()
    QTest.keyClicks(erhua.syllables[0], "na3")
    QTest.keyClicks(erhua.tones[0], "rr")  # the second r is the meaning's
    assert erhua.text() == "nar3" and erhua.after.text() == "r"



def test_each_switch_puts_its_own_character_into_freehand_or_autocorrect(pad, store):
    chars = [store.strokes(c) for c in "你好"]
    pad.start(chars, words=[2], given=[{0, 1}, set()], whole=[False, True])
    ni, hao = pad.boxes
    pad.set_freehand(0, True)
    assert pad.whole == {0, 1}
    assert ni.given == set() and not ni.drawn  # not begun: no strokes drawn for it
    pad.set_freehand(0, False)
    assert pad.whole == {1}  # 好 stays freehand
    assert ni.given == {0, 1} and ni.drawn == {0, 1}  # switched back before a stroke: the strokes drawn for it return
    for median in chars[1].medians[:2]:
        draw(pad, 1, median)  # kept as drawn
    assert len(hao.inked) == 2 and not hao.drawn
    pad.set_freehand(1, False)  # checked as the pen would have had them lift
    assert pad.whole == set()
    assert len(hao.drawn) == 2 and not hao.inked and hao.wrong == 0 and pad._buttons() == []
    for median in chars[1].medians[2:]:
        draw(pad, 1, median)
    assert hao.complete
    pad.set_freehand(1, True)  # finished: no switching
    assert pad.whole == set()
    draw(pad, 0, chars[0].medians[2])  # one stroke of 你 checked, besides the two drawn for it
    pad.set_freehand(0, True)
    assert ni.whole and len(ni.drawn) == 3 and ni.checked  # the strokes checked stay
    for median in chars[0].medians[3:]:
        draw(pad, 0, median)
    pad.reader = FakeReader("找")
    done = []
    pad.finished.connect(lambda: done.append(True))
    pad.finish_word(0)
    assert done and ni.complete and ni.reading is None and pad.reader.asked == []  # not drawn whole: not read
    [r] = pad.results()
    assert r.whole == ("你",) and r.complete and r.mistakes == 0 and not r.misread and pad._mode_rects() == []


def test_a_wrong_stroke_drawn_freehand_counts_when_switched_to_autocorrect(pad, store):
    char = store.strokes("你")
    pad.start([char], whole=[True])
    draw(pad, 0, char.medians[0])
    draw(pad, 0, [(100, 900), (900, 100)])  # no stroke of 你
    pad.set_freehand(0, False)
    box = pad.boxes[0]
    assert len(box.drawn) == 1 and box.wrong == 1 and not box.wrong_ink and not pad.whole


def test_a_box_s_switch_is_tapped_above_it_and_switches_that_box_alone(pad, store):
    from PySide6.QtTest import QTest

    chars = [store.strokes(c) for c in "上次"]
    pad.start(chars, whole=[False, False], labels=["shàngcì"])
    boxes = pad._box_rects()
    halves = pad._mode_rects()
    assert [(i, name) for i, name, _r in halves] == [(0, "Autocorrect"), (0, "Freehand"), (1, "Autocorrect"), (1, "Freehand")]
    for i, _name, rect in halves:  # in the band above its box, clear of the box and the label line
        assert rect.bottom() < boxes[i].top() and boxes[i].left() <= rect.left() and rect.right() <= boxes[i].right()
        assert not rect.intersects(pad._layout().labels[0])
    pad.grab()  # paints them
    [rect] = [rect for i, name, rect in halves if (i, name) == (1, "Freehand")]
    QTest.mouseClick(pad, Qt.LeftButton, Qt.NoModifier, rect.center().toPoint())
    assert pad.whole == {1} and [name for name, _r, _w in pad._buttons()] == ["Done", "Undo"]
    assert pad._box_rects() == boxes  # nothing moves
    for median in chars[0].medians:
        draw(pad, 0, median)  # 上 written stroke by stroke: its switch goes
    assert [i for i, _name, _r in pad._mode_rects()] == [1, 1]


def press_and_draw(pad, points):
    QTest.mousePress(pad, Qt.LeftButton, Qt.NoModifier, points[0])
    for p in points[1:]:
        QTest.mouseMove(pad, p)
    QTest.mouseRelease(pad, Qt.LeftButton, Qt.NoModifier, points[-1])


def test_a_stroke_begun_on_a_switch_or_button_is_a_stroke_and_only_a_tap_acts(pad, store):
    """Until 5 December 2026 a switch acted as the pen touched it, so that a stroke begun a few
    pixels above its box turned the character to freehand and was lost, and with it the strokes
    drawn for it."""
    pad.start([store.strokes("文")], given=[{0}], labels=["wén"])
    box = pad.boxes[0]
    [(_, _, auto), (_, _, free)] = pad._mode_rects()
    start = free.center().toPoint()
    press_and_draw(pad, [start + QPoint(0, k * 20) for k in range(30)])  # from Freehand down into the box
    assert pad.whole == set() and box.given == {0}  # still autocorrect, with its stroke drawn for it
    assert box.wrong + len(box.drawn - box.given) == 1  # and the stroke went to the box
    press_and_draw(pad, [start, start + QPoint(5, 3)])  # a tap: the pen moved a little on the switch
    assert pad.whole == {0}
    QTest.mouseClick(pad, Qt.LeftButton, Qt.NoModifier, auto.center().toPoint())  # back, before a stroke
    assert pad.whole == set() and box.given == {0} and 0 in box.drawn  # the stroke drawn for it is there

    pad.start([store.strokes(c) for c in "人大"], [1, 1])
    skip, rect = pad._skip_rects()[0], pad._box_rects()[0]
    below = [QPoint(round(rect.center().x()), round(rect.top() + 40 + k * 20)) for k in range(15)]
    press_and_draw(pad, [skip.center().toPoint(), *below])  # begun on Skip, drawn into a box
    assert pad.skipped == set() and pad.boxes[0].wrong + len(pad.boxes[0].drawn) == 1
    QTest.mouseClick(pad, Qt.LeftButton, Qt.NoModifier, skip.center().toPoint())
    assert pad.skipped == {0}


# ---------------------------------------------------------------- copying a character not written right
def test_a_character_not_written_right_is_copied_after_the_result(app, tmp_path, monkeypatch, stroke_log):
    import json

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我
    char = store.strokes("我")
    assert win.direction == "write"
    win.shown_at -= 2.0
    win._check()  # nothing written
    [r] = win.results
    assert r.score < 0.5
    win._next()
    assert win.direction == "copy" and win.title.text() == "Copy" and win.results is None
    pad = win.pad
    assert pad.copy and [b.char.ch for b in pad.boxes] == ["我", "我"] and pad.words == [2]
    model, box = pad.boxes
    assert model.complete and not box.drawn and not pad.done  # the printed character, and an empty box beside it
    assert pad._mode_rects() == []  # no Autocorrect | Freehand switch
    # drawn whole although the test was written stroke by stroke: since the evening of 2026-12-05
    # every copy is, with the printed character beside it
    assert pad.whole == {1} and win.copy_button.text() == "Done  ⏎"
    pad.reader = FakeReader()
    tries = store.tries("L1-0380", store.study_day(), "write")
    win._enter()  # within the pause after the page appears: a second press meant for the result
    assert win.direction == "copy"
    for median in char.medians:
        draw(pad, 1, median)
    assert len(box.inked) == len(char.medians) and not box.drawn  # kept as drawn, not checked as the pen lifts
    win.shown_at -= 2.0
    win._enter()  # judges the copy
    assert win.direction == "copy" and box.judged and box.complete and win.copy_button.text() == "Next  ⏎"
    assert all(json.loads(line).get("copy") for line in stroke_log.read_text(encoding="utf-8").splitlines())
    assert store.tries("L1-0380", store.study_day(), "write") == tries  # copying is no try
    assert store.written_days("我") == 0  # and no day on which it was written with no stroke shown
    win._enter()
    assert win.direction != "copy" and not pad.copy


def test_a_character_drawn_freehand_and_not_written_right_is_copied_freehand(app, tmp_path, monkeypatch, stroke_log):
    import json
    from datetime import timedelta

    store, win = lesson(app, tmp_path, monkeypatch, [])
    day = store.study_day()
    store.learn("L1-0380", day - timedelta(days=2), half_life=1, days=1)  # 我, read and written
    store.learn("L1-0380", day - timedelta(days=2), half_life=1, days=1, direction="write")
    reliably(store, "我")
    win.session = None
    win.prepare()
    win.start()
    assert win.direction == "write" and win.pad.whole == {0}
    win.pad.reader = FakeReader()
    char = store.strokes("我")
    draw(win.pad, 0, char.medians[0])  # one stroke of seven
    win.pad.finish_word(0)
    win.shown_at -= 2.0
    win._check()
    [r] = win.results
    assert r.drawing.whole == ("我",) and r.score < 0.5
    win._next()
    pad = win.pad
    assert win.direction == "copy" and pad.copy and pad.whole == {1} and pad._mode_rects() == []
    assert [name for name, _r, _w in pad._buttons()] == ["Done", "Undo"]
    model, box = pad.boxes
    assert model.complete and not box.given
    for median in char.medians:
        draw(pad, 1, median)
    assert len(box.inked) == len(char.medians) and not box.drawn  # kept as drawn, not checked as the pen lifts
    win._backspace()  # takes the last stroke back, as in a test
    win._redo()  # and Ctrl+Shift+Z puts it back
    assert len(box.inked) == len(char.medians)
    assert win.copy_button.text() == "Done  ⏎"  # what Enter does first (until 5 December 2026 it said Next)
    win.shown_at -= 2.0
    win._enter()  # judges the copy instead of leaving
    assert win.direction == "copy" and box.judged and box.complete and box.wrong == 0
    assert win.copy_button.text() == "Next  ⏎"
    assert json.loads(stroke_log.read_text(encoding="utf-8").splitlines()[-1]) | {"at": None} == {
        "at": None, "char": "我", "whole": True, "own": 0.5, "read": [["我", 0.5]], "outcome": "right", "copy": True}
    win._enter()
    assert win.direction != "copy" and not pad.copy


def test_back_on_the_copy_page_shows_the_result_and_next_comes_back_to_the_copy(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QPushButton

    def footer():
        QApplication.processEvents()
        return [b.text() for b in win.footer.findChildren(QPushButton) if b.isVisibleTo(win)]

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我
    assert "Back" not in footer()  # nothing before it yet
    win.shown_at -= 2.0
    win._check()  # nothing written
    result = win.scroll.widget()
    win._next()
    assert win.direction == "copy" and footer() == ["Back", "Done  ⏎"]
    pad, copy_page = win.pad, win.scroll.widget()
    draw(pad, 1, store.strokes("我").medians[0])
    win._go_back()
    assert win.scroll.widget() is result and footer() == ["Next  ⏎"]
    win._enter()  # Next: the copy page as it was, its stroke still on the pad
    assert win.scroll.widget() is copy_page and win.copying and len(pad.boxes[1].inked) == 1
    assert footer() == ["Back", "Done  ⏎"] and win.copy_button.text() == "Done  ⏎"


def test_a_copy_drawn_freehand_with_nothing_drawn_is_left_at_once(app, tmp_path, monkeypatch):
    from datetime import timedelta

    store, win = lesson(app, tmp_path, monkeypatch, [])
    day = store.study_day()
    store.learn("L1-0380", day - timedelta(days=2), half_life=1, days=1)
    store.learn("L1-0380", day - timedelta(days=2), half_life=1, days=1, direction="write")
    reliably(store, "我")
    win.session = None
    win.prepare()
    win.start()
    win.pad.reader = FakeReader()
    win.pad.finish_word(0)  # nothing drawn
    win.shown_at -= 2.0
    win._check()
    win._next()
    assert win.direction == "copy" and win.pad.whole == {1}
    win.shown_at -= 2.0
    win._enter()
    assert win.direction != "copy"


def test_done_on_the_pad_turns_the_copy_page_s_button_to_next(app, tmp_path, monkeypatch):
    from datetime import timedelta

    store, win = lesson(app, tmp_path, monkeypatch, [])
    day = store.study_day()
    store.learn("L1-0380", day - timedelta(days=2), half_life=1, days=1)
    store.learn("L1-0380", day - timedelta(days=2), half_life=1, days=1, direction="write")
    reliably(store, "我")
    win.session = None
    win.prepare()
    win.start()
    win.pad.reader = FakeReader()
    win.pad.finish_word(0)  # nothing drawn
    win.shown_at -= 2.0
    win._check()
    win._next()
    pad = win.pad
    assert win.direction == "copy" and win.copy_button.text() == "Done  ⏎"
    for median in store.strokes("我").medians[:3]:
        draw(pad, 1, median)
    [done] = [rect for name, rect, _w in pad._buttons() if name == "Done"]
    QTest.mouseClick(pad, Qt.LeftButton, Qt.NoModifier, done.center().toPoint())
    assert pad.boxes[1].judged and win.direction == "copy" and win.copy_button.text() == "Next  ⏎"
    win.shown_at -= 2.0
    win._enter()
    assert win.direction != "copy"


def none_given(monkeypatch):
    """No strokes drawn for you: which ones are is drawn at random, and the rest, written along
    their printed lines, were now and then taken for one another (two runs in twelve)."""
    from chinese_daily import window as window_module

    monkeypatch.setattr(window_module, "strokes_to_give", lambda char: set())


def test_only_the_characters_not_written_right_are_copied(app, tmp_path, monkeypatch):
    none_given(monkeypatch)
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0381"])  # 我们
    assert win.direction == "write" and [b.char.ch for b in win.pad.boxes] == ["我", "们"]
    for k, median in enumerate(store.strokes("我").medians):
        if k not in win.pad.boxes[0].given:
            draw(win.pad, 0, median)
    win.shown_at -= 2.0
    win._check()  # 们 not written
    win._next()
    assert win.direction == "copy" and [b.char.ch for b in win.pad.boxes] == ["们", "们"]


def test_the_copy_page_names_the_character_copied_alone(app, tmp_path, monkeypatch):
    """Until 6 December 2026 a copy was labelled with its word's pinyin and meanings, so that dìdiǎn
    over the printed 地 and an empty box read as 地点 with 点 still to write, and 点 was drawn; for a
    few hours that day the syllable copied was bold and underlined instead, which left zài, and
    现在's meanings, on the copy of 现."""
    import re

    from PySide6.QtWidgets import QLabel

    none_given(monkeypatch)
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0399"])  # 现在
    for k, median in enumerate(store.strokes("在").medians):
        if k not in win.pad.boxes[1].given:
            draw(win.pad, 1, median)
    win.shown_at -= 2.0
    win._check()  # 现 not written
    win._next()
    assert win.direction == "copy" and [b.char.ch for b in win.pad.boxes] == ["现", "现"]
    reading, meanings = store.reading_in("现", "现在", "xiànzài")
    assert (reading, meanings) == ("xiàn", store.char_readings("现")["xiàn"])
    assert win.pad.labels == [win._copy_label(reading, meanings)]
    assert win.pad.short_labels == [win._copy_label(reading, meanings, short=True)]
    on_pad = re.sub(r"<[^>]+>", "", win.pad.labels[0])
    shown = " ".join(w.text() for w in win.scroll.widget().findChildren(QLabel))
    for text in (on_pad, shown):
        assert "xiàn" in text and "zài" not in text and "currently" not in text  # 现在 is now; currently
    assert "在" not in shown


def test_a_copy_label_s_reading_is_larger_than_its_meanings_which_are_in_ink(pad, store):
    """Their request, 6 December 2026: 在 was drawn for 再, whose label's meanings, in 15 pt grey,
    went unread on the tablet. The meanings are what tells two characters read alike apart; the
    reading is still the larger, and the label's line on the pad has room for it."""
    from PySide6.QtGui import QFontMetricsF

    from chinese_daily import theme
    from chinese_daily.drawing import READING_PT, LABEL_PT
    from chinese_daily.window import LessonWindow

    assert READING_PT > LABEL_PT
    for short in (False, True):
        label = LessonWindow._copy_label("zài", ["again", "then (after that)"], short=short)
        assert label.count(f"font-size:{READING_PT}pt") == 1 and label.count(f"font-size:{LABEL_PT}pt") == 1
        assert theme.MUTED not in label and "15pt" not in label and ("then (after that)" in label) is not short
    zai = store.strokes("再")
    pad.start([zai, zai], [2], [set(range(len(zai.medians))), set()], labels=[label], whole=[False, True], copy=True)
    assert pad._bands()[0] >= QFontMetricsF(theme.font(READING_PT)).lineSpacing()


def test_the_copy_page_shows_the_parts_and_origin_of_the_character_copied(app, tmp_path, monkeypatch):
    """Their request, 6 December 2026: the copy of 候 showed its reading and meanings alone."""
    import re

    from PySide6.QtWidgets import QLabel

    none_given(monkeypatch)
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0399"])  # 现在
    for k, median in enumerate(store.strokes("在").medians):
        if k not in win.pad.boxes[1].given:
            draw(win.pad, 1, median)
    win.shown_at -= 2.0
    win._check()  # 现 not written
    win._next()
    assert win.direction == "copy"
    parts, origin = win._parts_html(store.char("现"), size=20)
    assert parts and origin
    shown = [w.text() for w in win.scroll.widget().findChildren(QLabel)]
    plain = lambda s: re.sub(r"<[^>]+>|&nbsp;|[+\s]", "", s)  # noqa: E731
    assert plain(parts) in map(plain, shown) and plain(origin) in map(plain, shown)
    assert any("<br>" in s and plain(s) == plain(parts) for s in shown)  # a part a line


def test_each_character_copied_has_its_boxes_and_label_of_its_own(app, tmp_path, monkeypatch):
    import re

    none_given(monkeypatch)
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0381"])  # 我们
    win.shown_at -= 2.0
    win._check()  # nothing written
    win._next()
    assert [b.char.ch for b in win.pad.boxes] == ["我", "我", "们", "们"] and win.pad.words == [2, 2]
    assert [re.sub(r"<[^>]+>", "", lab).split("&nbsp;")[0] for lab in win.pad.labels] == ["wǒ", "men"]


def test_a_character_s_reading_in_a_word_comes_with_that_reading_s_meanings(tmp_path):
    store = Store(progress_path=tmp_path / "p.sqlite")  # no word learned, for the character's own reading
    assert store.reading_in("地", "地点", "dìdiǎn") == ("dì", store.char_readings("地")["dì"])  # not de
    assert store.reading_in("候", "时候", "shíhou")[0] == "hòu"  # the reading said in the neutral tone there
    assert store.reading_in("点", "一点儿", "yīdiǎnr")[0] == "diǎn"  # its syllable there is diǎnr
    assert store.reading_in("地", "地点", "dì")[0] == "de"  # syllables not lined up: the character's own


# ---------------------------------------------------------------- a character written as another
def mixed_up_lesson(app, tmp_path, monkeypatch):
    """A lesson writing 地 whole (with 地点 also learned so 点 is known but not on the current pad),
    with a reader that reads whatever is drawn in 地's box as 点."""
    from datetime import timedelta

    from chinese_daily.recognise import Reading

    class Reader(FakeReader):
        def read(self, strokes, asked, most=5):
            self.asked.append(asked)
            if asked == "地":
                return Reading("地", 0.001, (("点", 0.95), ("地", 0.001)))
            return Reading(asked, 0.9, ((asked, 0.9),))

    store, win = lesson(app, tmp_path, monkeypatch, [])
    day = store.study_day()
    store.learn("L1-0066", day, half_life=30, days=5)  # 地 de, learned & not due (avoids homograph intro)
    store.learn("L1-0066", day, half_life=30, days=5, direction="write")
    store.learn("L1-0070", day, half_life=30, days=5)  # 地点, learned & not due (supplies 点 and examples)
    store.learn("L1-0070", day, half_life=30, days=5, direction="write")
    store.learn("L1-0069", day - timedelta(days=2), half_life=1, days=1)  # 地 dì, due for writing
    store.learn("L1-0069", day - timedelta(days=2), half_life=1, days=1, direction="write")
    reliably(store, "地点")
    win.session = None
    win.prepare()
    win.start()
    assert win.direction == "write" and win.pad.whole == {0}
    win.pad.reader = Reader()
    return store, win


def test_a_character_written_as_another_you_know_brings_the_two_characters_page(app, tmp_path, monkeypatch):
    """Asked for on 2026-12-06: 点 drawn for 地 is not 地 written wrong. The try isn't counted,
    地 isn't copied, no writing test of 地 comes again for it, and the page of 地 and 点 follows the
    result; a one-off mix-up shows the comparison page without creating a recurring SRS test until
    the pair recurs."""
    from datetime import timedelta
    from PySide6.QtWidgets import QLabel

    from chinese_daily.store import MIXUP_PREFIX

    store, win = mixed_up_lesson(app, tmp_path, monkeypatch)
    pad, dian = win.pad, store.strokes("点")
    for median in dian.medians:
        draw(pad, 0, median)  # 点 in 地's box
    pad.finish_word(0)
    day = store.study_day()
    win.shown_at -= 2.0
    win._check()
    [r] = win.results
    assert r.mixed == (("地", "点"),)
    shown = " ".join(w.text() for w in win.scroll.widget().findChildren(QLabel))
    assert "Written as" in shown and "Read as" not in shown and "Not counted" in shown
    win._next()
    assert store.tries("L1-0069", day, "write") == []  # no try on record
    assert win.direction != "copy"  # 地 is not copied
    group = MIXUP_PREFIX + "地点"
    assert win.session.queue[0].kind == "similar" and win.session.queue[0].ref == group
    assert win.title.text() == "Mixed-up characters"
    assert not any(st.ref == "L1-0069" and st.direction == "write" for st in win.session.queue)
    win._finish_similar()
    # 地 (6 strokes) and 点 (9 strokes) are within 3 strokes, so their test follows right away
    assert any(st.kind == "test" and st.ref == group and st.direction == "similar" for st in win.session.queue)
    # By contrast, a one-off mix-up of unrelated stroke counts (e.g. 人 2 vs 家 10) waits until it recurs
    one_off = store.mixup_group("人", "家", day)
    assert not store.mixup_recurring(one_off)
    store.mixup_group("人", "家", day + timedelta(days=1))
    assert store.mixup_recurring(one_off)


def test_a_character_written_badly_that_reads_as_another_is_still_copied(app, tmp_path, monkeypatch):
    """Three strokes of 地 that read as 点 are 地 written badly, not 点 written for it: fewer strokes
    than 点 has, and nearer 地's six than 点's nine."""
    store, win = mixed_up_lesson(app, tmp_path, monkeypatch)
    pad, di = win.pad, store.strokes("地")
    for median in di.medians[:3]:
        draw(pad, 0, median)
    pad.finish_word(0)
    win.shown_at -= 2.0
    win._check()
    [r] = win.results
    assert r.drawing.misread == (("地", "点"),) and r.mixed == ()
    win._next()
    assert win.direction == "copy" and [b.char.ch for b in win.pad.boxes] == ["地", "地"]


def mixed_up_comparison(app, tmp_path, monkeypatch):
    """The lesson of mixed_up_lesson once 点 has been drawn for 地 a second time (recurring),
    at the test of the two characters that follows their page."""
    from datetime import timedelta

    store, win = mixed_up_lesson(app, tmp_path, monkeypatch)
    store.mixup_group("地", "点", store.study_day() - timedelta(days=1))
    for median in store.strokes("点").medians:
        draw(win.pad, 0, median)  # 点 in 地's box
    win.pad.finish_word(0)
    win.shown_at -= 2.0
    win._check()
    win._next()
    win._finish_similar()
    while (step := win.session.current()).kind != "test" or step.direction != "similar":
        win.session.queue.pop(0)
    return store, win


def test_the_test_of_two_characters_mixed_up_is_written_on_the_pad(app, tmp_path, monkeypatch):
    """Asked for on 2026-12-11, after 家 was drawn for 爱: the two were mixed up only in how they
    look, and the test after their page asked which of them each word has, by its meaning. Each
    gap's character is written on the pad instead, drawn whole at first, with the switch of a
    writing test (since 2026-12-12: the next test), and judged as in a writing test: here 点 is
    written in both gaps, and the reader reads it as 点 in 地's."""
    import re

    from PySide6.QtWidgets import QLabel, QPushButton

    from chinese_daily.store import MIXUP_PREFIX

    store, win = mixed_up_comparison(app, tmp_path, monkeypatch)
    win.render()
    pad = win.pad
    assert win.gaps_written and shown(pad)
    assert sorted(store.word(g.fits[0]).hanzi for g in win.gaps) == ["地", "点"]  # [地]点 and 地[点]
    assert pad.words == [1, 1] and pad.whole == {0, 1} and {i for i, _way, _place in pad._mode_rects()} == {0, 1}
    assert [re.sub(r"<[^>]+>", "", lab).split("&nbsp;")[0] for lab in pad.labels] == [
        "＿＿".join(g.example.parts()[::2]) for g in win.gaps]
    assert not [b for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "choice"]
    win._pick_key(1)  # the number keys fill no gap
    assert all(g.picked is None for g in win.gaps)
    win.shown_at -= 2.0
    win._enter()  # nothing written yet: Enter marks the boxes, as in a writing test
    assert not win.gaps_checked and pad.unfinished == {0, 1}
    for i in range(2):
        for median in store.strokes("点").medians:
            draw(pad, i, median)
        pad.finish_word(i)  # Done: the last one checks the test
    assert win.gaps_checked and pad.mode == "answer"
    text = " ".join(w.text() for w in win.scroll.widget().findChildren(QLabel))
    assert "50%" in text and "Read as" in text
    win._enter()
    assert store.attempts(MIXUP_PREFIX + "地点", store.study_day(), direction="similar") == [0.5]


def test_a_box_of_the_test_of_two_characters_mixed_up_can_be_switched_to_autocorrect(app, tmp_path, monkeypatch):
    """Their request of 2026-12-12 (LessonWindow._show_gap_pad): the boxes came without the
    Autocorrect | Freehand switch on 2026-12-11, since Autocorrect turns down strokes of the other
    character and so tells which goes in the gap; they chose to have it all the same."""
    store, win = mixed_up_comparison(app, tmp_path, monkeypatch)
    win.render()
    pad = win.pad
    assert win.gaps_written and pad.whole == {0, 1}  # drawn whole at first
    halves = pad._mode_rects()
    assert sorted((i, way) for i, way, _place in halves) == [
        (0, "Autocorrect"), (0, "Freehand"), (1, "Autocorrect"), (1, "Freehand")]
    # the gaps come in either order: 地's is switched, since the reader reads what is drawn whole there as 点
    di = next(i for i, g in enumerate(win.gaps) if store.word(g.fits[0]).hanzi == "地")
    other = 1 - di
    autocorrect = next(place for i, way, place in halves if i == di and way == "Autocorrect")
    QTest.mouseClick(pad, Qt.LeftButton, Qt.NoModifier, autocorrect.center().toPoint())
    assert pad.whole == {other} and not pad.boxes[di].given  # no strokes drawn for you in a comparison
    win.shown_at -= 2.0
    for median in pad.boxes[di].char.medians:  # checked stroke by stroke against the gap's character
        draw(pad, di, median)
    assert pad.boxes[di].complete and not win.gaps_checked  # the other gap is still to write
    for median in pad.boxes[other].char.medians:
        draw(pad, other, median)
    pad.finish_word(other)  # its Done: the last one checks the test
    assert win.gaps_checked and all(g.right for g in win.gaps)


def test_a_gap_s_label_too_long_for_its_box_keeps_its_meaning_to_the_first_semicolon(app, tmp_path, monkeypatch):
    """Their request of 2026-12-17: on the pen display (1920 × 1080), with three gaps, 爱好's label
    over its box, its word with the gap and its meaning, "to like; to be fond of; to take pleasure
    in; to be keen on", was shrunk until it could not be read. The pad shows its meaning to the first
    semicolon instead, as large as the other labels."""
    import re
    from dataclasses import replace

    from chinese_daily.window import Gap

    store, win = mixed_up_comparison(app, tmp_path, monkeypatch)
    win.render()
    meaning = "to like; to be fond of; to take pleasure in; to be keen on"
    win.gaps.append(Gap(replace(win.gaps[0].example, en=meaning), win.gaps[0].fits))
    assert win._show_gap_pad()
    pad = win.pad
    pad.setGeometry(0, 0, 1920, 1080)

    def plain(label: str) -> str:
        return re.sub(r"<[^>]+>", "", label).replace("&nbsp;", " ")

    assert plain(pad.labels[2]).endswith(meaning) and plain(pad.short_labels[2]).endswith("   to like")
    assert [plain(s) for s in pad.short_labels[:2]] == [plain(lab).split(";")[0] for lab in pad.labels[:2]]
    rects = pad._label_rects(2, pad._layout())
    assert pad._fitting(rects, pad.labels[2], least=0.0)[2] < 0.75  # the whole label, shrunk
    doc, _rect, scale = pad._fitting(rects, pad.labels[2], pad.short_labels[2], least=0.0)
    assert scale == 1.0 and "fond" not in doc.toPlainText()


def test_without_a_pen_display_the_test_of_two_characters_mixed_up_is_clicked(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QPushButton

    from chinese_daily import window as window_module

    store, win = mixed_up_comparison(app, tmp_path, monkeypatch)
    monkeypatch.setattr(window_module, "pen_display", lambda: None)
    win.render()
    assert not win.gaps_written and not shown(win.pad)
    assert [b for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "choice"]


def test_a_word_written_right_has_no_copy_page(app, tmp_path, monkeypatch):
    none_given(monkeypatch)
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我
    for k, median in enumerate(store.strokes("我").medians):
        if k not in win.pad.boxes[0].given:
            draw(win.pad, 0, median)
    assert win.results is not None and win.results[0].score >= 0.75
    win._next()
    assert win.direction != "copy"


def test_a_result_shows_the_words_score_as_the_try_leaves_it(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QLabel

    from chinese_daily.window import range_text

    def chip(win):
        return next(lab.text() for lab in win.scroll.widget().findChildren(QLabel) if lab.text().startswith("reading "))

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"], write=False)  # 我, due for reading
    before = f"reading {range_text(*store.score_range(store.memory('L1-0380')))}"
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("wo3")
    meaning.setText("I")
    win._check()
    shown = chip(win)
    assert shown != before  # not the score from before the try
    win._next()
    assert shown == f"reading {range_text(*store.score_range(store.memory('L1-0380')))}"


def test_narrow_boxes_have_switches_no_wider_than_themselves(pad, store):
    chars = [store.strokes(c) for c in "你好我们上次"]
    pad.start(chars, words=[2, 2, 2], whole=[True, False] * 3)
    pad.resize(700, 800)
    boxes = pad._box_rects()
    for i, _name, rect in pad._mode_rects():
        assert boxes[i].left() <= rect.left() and rect.right() <= boxes[i].right()
    pad.grab()  # the words shrunk to fit
    pad.start(chars[:1], copy=True)
    assert pad._layout().switches == [QRectF()]


def test_the_copy_page_reads_its_character_out_as_it_opens(app, tmp_path, monkeypatch):
    """Their request, 6 December 2026: the result of 家人 read 家人 out, the copy of 家 after it read
    nothing, and 人 was drawn in the copy's box. 现 is no word of the course and has no clip."""
    none_given(monkeypatch)
    for wid, written, clips in (("L1-0171", "人", [("word", "L1-0169")]), ("L1-0399", "在", [])):  # 家人, 现在
        store, win = lesson(app, tmp_path / wid, monkeypatch, [wid])
        for k, median in enumerate(store.strokes(written).medians):
            if k not in win.pad.boxes[1].given:
                draw(win.pad, 1, median)
        win.shown_at -= 2.0
        win._check()  # the first character not written
        said = []
        win.speech = type("Said", (SilentSpeech,), {"play_all": lambda self, items: said.append(list(items))})()
        win._next()
        assert win.direction == "copy" and said == [clips]


def test_wrong_written_character_shows_full_character_card_on_results_page(app, tmp_path, monkeypatch):
    """When a writing test is written or read as another character (such as 做 written as 怎),
    the results page includes the wrong character's pinyin, meaning, stroke diagram, etymology, and
    learned words containing it — and removes the wrong-character card if the writing is accepted."""
    from datetime import timedelta

    from chinese_daily.widgets import StrokeAnimation

    shown_by(monkeypatch, "both")
    store, win = lesson(app, tmp_path, monkeypatch, [])
    day = store.study_day()
    zuo = store.db.execute("SELECT id FROM c.words WHERE hanzi = '做'").fetchone()[0]
    zenme = store.db.execute("SELECT id FROM c.words WHERE hanzi = '怎么'").fetchone()[0]
    store.learn(zuo, day - timedelta(days=12), half_life=3, days=5)
    store.learn(zuo, day - timedelta(days=12), half_life=3, days=5, direction="write")
    store.learn(zenme, day, half_life=30, days=5)
    store.learn(zenme, day, half_life=30, days=5, direction="write")
    reliably(store, "做")
    win.session = None
    win.prepare()
    win.start()
    assert win.direction == "write" and win.tested[0].hanzi == "做" and win.pad.whole == {0}

    # Draw 怎 (9 strokes, closer to 怎 than 做's 11) with FakeReader("怎") -> Written as 怎 (mixed)
    win.pad.reader = FakeReader("怎")
    for median in store.strokes("怎").medians:
        draw(win.pad, 0, median)
    win.pad.finish_word(0)
    win.shown_at -= 2.0
    win._check()
    [r] = win.results
    assert r.mixed == (("做", "怎"),)
    import re

    plain = re.sub(r"<[^>]+>", "", page_text(win))
    assert "Written as" in plain and "怎" in plain and "zěn" in plain and "how" in plain
    assert "怎么" in plain and "In your words:" in plain
    # Two StrokeAnimation widgets: one for 做 and one for 怎
    anims = win.scroll.widget().findChildren(StrokeAnimation)
    assert len(anims) == 2

    # Accepting the writing clears the wrong-character breakdown card
    win.accept_meaning()
    anims_after = win.scroll.widget().findChildren(StrokeAnimation)
    assert len(anims_after) == 1 and "(accepted)" in page_text(win)


