"""The writing pad driven with simulated pen strokes (mouse events, off-screen)."""

import html
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily.drawing import DrawingPad, svg_path  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.store import Store  # noqa: E402
from chinese_daily.strokes import _resample  # noqa: E402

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
    assert len(stroke_log.read_text().splitlines()) == 4


def test_tracing_the_hint_where_the_pad_shows_it_is_accepted(pad, store):
    char = store.strokes("我")
    pad.start([char])
    draw(pad, 0, [(x + 200, y) for x, y in char.medians[2]])  # the vertical hook, well right of centre
    scribble = [(60, 980), (120, 990), (180, 985)]
    draw(pad, 0, scribble)
    draw(pad, 0, scribble)
    box = pad.boxes[0]
    assert box.hinted == {0}
    draw(pad, 0, char.medians[0])  # the pad draws the hint at its printed place, not following the writing
    assert 0 in box.drawn and pad.message == ""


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
    """After three right days the test of 看 asks for two of its uses, each in a box of its own."""
    store, win = lesson(app, tmp_path, monkeypatch, [KAN], write=False, days=3)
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
    store, win = lesson(app, tmp_path, monkeypatch, [KAN], write=False, days=6)
    pinyin, meanings = win.inputs[0]
    assert [box.placeholderText() for box in meanings] == ["meaning", "another meaning", "a third meaning"]
    pinyin.setText("kan4")
    for box, typed in zip(meanings, ("visit", "look", "read")):  # in any order
        box.setText(typed)
    win._check()
    r, = win.results
    assert [box.mark for box in r.boxes] == [1, 1, 1] and r.score == 1 and r.meaning == "visit; look; read"


def test_the_same_meaning_in_two_boxes_counts_once(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, [KAN], write=False, days=3)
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


def test_accepting_a_meaning_leaves_an_empty_box_wrong(app, tmp_path, monkeypatch):
    store, win = lesson(app, tmp_path, monkeypatch, [KAN], write=False, days=3)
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
    store, win = lesson(app, tmp_path, monkeypatch, [KAN], write=False, days=3)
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
    store, win = lesson(app, tmp_path, monkeypatch, ids, write=False, days=3)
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
        assert rect[pinyin].width() == rect[meaning].width() == rect[another].width()


def test_a_wrong_pinyin_shows_only_the_right_word(app, tmp_path, monkeypatch):
    """The result used to list the other words a wrong pinyin spells (wo3 for 你: 我)."""
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0271"], write=False)  # 你
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("wo3")
    meaning.setText("you")
    win._check()
    text = " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))
    assert "我" not in text and "YOUR ANSWER" not in text.upper()
    assert "Score" in text and "<b>15%</b>" in text  # the meaning right, the pinyin all wrong: 1 - 0.85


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


def test_a_syllable_typed_without_a_tone_number_is_outlined_before_the_test_is_checked(app, tmp_path, monkeypatch):
    from PySide6.QtTest import QTest

    from chinese_daily.window import CHECK_ANYWAY

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0381"], write=False)  # 我们 wǒmen
    win.shown_at -= 1.0
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("wo3men")
    meaning.setText("we")
    win.activateWindow()
    app.processEvents()
    meaning.setFocus()
    win._enter()
    assert win.results is None and pinyin.property("unfinished") and check_button(win).text() == CHECK_ANYWAY
    assert win.focusWidget() is pinyin and pinyin.cursorPosition() == len("wo3men")
    QTest.keyClicks(pinyin, "5")  # an edit takes the mark off
    assert not pinyin.property("unfinished")
    win._enter()
    assert win.results[0].score == 1
    win._next()

    store, win = lesson(app, tmp_path / "again", monkeypatch, ["L1-0381"], write=False)
    win.shown_at -= 1.0
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("wo3men")
    meaning.setText("we")
    win._check_by_hand()
    win._check_by_hand()  # checked as typed: men in the neutral tone
    assert win.results[0].score == 1


def test_a_misspelt_syllable_is_checked_without_asking_for_a_tone_number(app, tmp_path, monkeypatch):
    """"dien3" reads as die and n3, but die is a misspelling of dian, not a syllable left without
    its tone, so Enter checks it straight away."""
    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0076"], write=False)  # 点 diǎn
    win.shown_at -= 1.0
    pinyin, (meaning,) = win.inputs[0]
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
    path.write_text('{"test_meaning": false, "test_pinyin": false, "test_tones": false}')
    s = Settings.load(path)
    assert s.test_meaning and s.test_pinyin and not s.test_tones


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
    assert json.loads(path.read_text())["drawing"] is False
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
    win.primary()  # Enter
    assert win.page == "home" and win.settings.hanzi_font == "Noto Sans CJK SC"
    assert win.settings.reminder_times == ["07:30", "21:00"] and win.settings.new_per_day == 1
    assert json.loads(path.read_text())["hanzi_font"] == "Noto Sans CJK SC"



def test_the_done_page_keeps_going_with_another_round(app, tmp_path, monkeypatch):
    from datetime import timedelta

    store, win = lesson(app, tmp_path, monkeypatch, [], write=False)
    for wid in ("L1-0380", "L1-0271"):  # 我 and 你, not due
        for direction in ("read", "write"):
            store.learn(wid, store.study_day() - timedelta(days=1), half_life=30, days=5, direction=direction)
    win.session = None
    win.prepare()
    win.start()
    assert win.page == "done" and list(footer(win)) == ["Learn 1 more word", "Keep going  ·  K", "Close  ⏎"]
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
    store, win = lesson(app, tmp_path, monkeypatch, [KAN], days=3)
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


def right_answer(word):
    from chinese_daily import pinyin as py

    return py.to_numbered(word.pinyin), word.meanings[0].split(";")[0]


def test_a_group_of_words_is_read_on_one_page(app, tmp_path, monkeypatch):
    from chinese_daily import session as session_module

    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    store, win = lesson(app, tmp_path, monkeypatch, NINE, write=False)
    assert win.direction == "read" and len(win.tested) == 3 and len(win.inputs) == 3
    (p0, (m0,)), (p1, (m1,)), (p2, (m2,)) = win.inputs
    words = win.tested
    p0.setText(right_answer(words[0])[0])
    m0.setText(right_answer(words[0])[1])
    p1.setText(right_answer(words[1])[0])
    m1.setText("zebra")  # right pinyin, meaning not taken
    win.activateWindow()
    app.processEvents()
    p2.setFocus()
    win._enter_on_test()  # Enter in an empty box moves to the next empty one
    assert win.focusWidget() is m2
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
    for pinyin, (meaning,) in win.inputs:  # 过去 现在 过 去, two a page
        pinyin.setText("guo4qu4")
        meaning.setText("here")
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
    for (pinyin, (meaning,)), w in zip(win.inputs, words):
        pinyin.setText(right_answer(w)[0])
        meaning.setText("zebra")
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

    ids = ["L1-0272", "L1-0338"]  # 你们, 是不是
    store, win = lesson(app, tmp_path, monkeypatch, ids, write=False)
    for width in (800, 1400):
        win.resize(width, 1000)
        win.render_test([Step("test", w) for w in ids])
        app.processEvents()
        boxes = win._fields()
        rects = [b.geometry().translated(b.parentWidget().mapTo(win, b.pos()) - b.pos()) for b in boxes]
        assert not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])
        assert all(b.width() == 260 for b in boxes) == (width == 1400)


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
    assert "Characters" in text and "他" in text and "们" in text and ">0%<" in text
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
    assert shown.count("<b>99%</b>") == 2 and "<b>0%</b>" in shown and "skipped</span>" in shown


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
    store, win = lesson(app, tmp_path, monkeypatch, ids)  # √16 = 4 a page for reading, 3 for writing
    pad = win.pad
    assert win.direction == "write" and pad.words == [1, 1, 1] and session_module.PAD_CHARS == 3
    for w, text in zip(win.tested, pad.labels):  # each on one line
        text = label_text(text)
        assert "\n" not in text and text.startswith(w.pinyin) and text.endswith("; ".join(w.meanings[:2]))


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
    assert not layout.beside and layout.size > 270  # labels stacked on three lines left 239
    assert all(layout.labels[w].bottom() <= pad._box_rects()[2 * w].top() for w in range(4))


def test_two_words_go_one_a_row_with_their_labels_beside_them(app, store):
    pad = pen_display_pad(store, [2, 2])
    layout = pad._layout()
    boxes = pad._box_rects()
    assert layout.beside and layout.size > 350  # in one row with labels above: 289
    assert boxes[2].top() > boxes[0].bottom()  # a row each
    assert all(layout.labels[w].right() < boxes[2 * w].left() for w in range(2))
    assert all(s.right() < boxes[2 * w].left() and s.bottom() <= boxes[2 * w].bottom() + 0.5
               for w, s in enumerate(pad._skip_rects()))


def test_three_short_words_go_in_one_row_on_a_wide_pad_and_in_two_on_a_square_one(app, store):
    pad = pen_display_pad(store, [1, 1, 1])
    layout = pad._layout()
    assert layout.size > 400 and len({r.top() for r in layout.boxes}) == 1  # in two rows: 280
    pad.resize(800, 800)
    layout = pad._layout()
    tops = [r.top() for r in layout.boxes]
    assert layout.size > 270 and tops[0] == tops[1] < tops[2]  # in one row: 216


def test_five_characters_go_in_two_rows(app, store):
    pad = pen_display_pad(store, [1, 2, 2])
    layout = pad._layout()
    tops = [r.top() for r in layout.boxes]
    assert layout.size > 270 and tops[0] == tops[1] == tops[2] < tops[3] == tops[4]  # in one row: 244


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
    assert [(name, word) for name, _rect, word in pad._buttons()] == [("Done", 0), ("Undo", 0), ("Skip", 1)]


def test_a_word_written_well_is_drawn_whole_in_a_lesson(app, tmp_path, monkeypatch):
    from datetime import timedelta

    store, win = lesson(app, tmp_path, monkeypatch, ["L1-0380"])  # 我, due for writing, its writing new
    assert win.direction == "write" and win.pad.whole == set()
    store, win = lesson(app, tmp_path / "well", monkeypatch, [])
    day = store.study_day()
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5)  # read well, due
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5, direction="write")
    win.session = None
    win.prepare()
    win.start()
    assert win.direction == "write" and win.pad.whole == {0} and win.pad.boxes[0].given == set()
    for median in store.strokes("我").medians:
        draw(win.pad, 0, median)
    win._backspace()  # takes the last stroke back
    assert len(win.pad.boxes[0].inked) == len(store.strokes("我").medians) - 1


class FakeReader:
    """Reads every character drawn as `read_as`, or as itself if None (recognise.Reader)."""

    def __init__(self, read_as=None):
        self.read_as, self.warmed, self.asked = read_as, 0, []

    def warm(self):
        self.warmed += 1

    def read(self, strokes, asked, most=5):
        from chinese_daily.recognise import Reading

        self.asked.append(asked)
        if self.read_as is None:
            return Reading(asked, 0.9, ((asked, 0.9),))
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


def test_a_word_drawn_whole_that_reads_as_another_can_be_accepted_in_a_lesson(app, tmp_path, monkeypatch):
    from datetime import timedelta

    from PySide6.QtWidgets import QPushButton

    from chinese_daily.drawing import MISREAD_SCORE

    shown_by(monkeypatch, "both")
    store, win = lesson(app, tmp_path, monkeypatch, [])
    day = store.study_day()
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5)  # 我, read well and due
    store.learn("L1-0380", day - timedelta(days=12), half_life=3, days=5, direction="write")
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
