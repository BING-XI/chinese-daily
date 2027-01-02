"""The guide, a first run's setup, the pronunciation tabs, the word list (search, order, and from a
round), and marks in ink (LessonWindow, guide.py)."""

import os
import re
from datetime import timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

from chinese_daily import guide  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.session import Attempt, Step  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import Store  # noqa: E402
from chinese_daily.theme import TONE_COLOURS, rich  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

WO, NI, TA, HAO = "L1-0380", "L1-0271", "L1-0354", "L1-0138"  # 我, 你, 他, 好


class Speech:
    def __getattr__(self, name):
        return lambda *a, **k: False


def window(app, store, settings=None):
    from chinese_daily import window as window_module

    win = window_module.LessonWindow(
        store, settings or Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False), Speech())
    win.resize(1200, 900)
    win.open()
    return win


def texts(win) -> str:
    return re.sub(r"<[^>]+>", "", " ".join(w.text() for w in win.scroll.widget().findChildren(QLabel)))


def links(win) -> list[str]:
    return [b.text() for b in win.scroll.widget().findChildren(QPushButton)]


def footer(win) -> list[str]:
    QApplication.processEvents()
    return [b.text() for b in win.footer.findChildren(QPushButton) if b.isVisibleTo(win)]


# ---------------------------------------------------------------- the guide
def test_the_guide_gives_the_figures_the_app_goes_by(app):
    s = Settings(words_per_day=15, sentences_per_day=3, day_starts_hour=4)
    day = re.sub(r"<[^>]+>", "", guide.day_text(s))
    assert "from 04:00 to 04:00" in day and "up to 15 words" in day and "3 sentences" in day
    assert "New words come only when you ask for them." in day and "Learn 1 more word brings the next word of the course" in day
    assert "brings 2 new words" in guide.day_text(Settings(new_per_day=2))
    assert "90% is right" in guide.TESTS and "75% of the strokes" in guide.TESTS and "5 times more in the round" in guide.TESTS
    assert "under 65%" in guide.SCORES and "75% after one such day" in guide.SCORES
    assert "81%" in guide.SCORES and "90%" in guide.SCORES
    dialog = guide.Guide(s)  # builds
    assert dialog.windowTitle() == "Guide"
    assert {key for key, _what in guide.KEYS} >= {"W", "G", "K", "S", "F1, ?", "A", "Ctrl+F"}


def test_the_home_page_links_to_the_guide_and_to_pronunciation(app, store):
    store.learn(WO, store.study_day() - timedelta(days=3))
    win = window(app, store)
    assert win.page == "home"
    found = links(win)
    assert "Guide  ·  G" in found and "Pronunciation  ·  C" in found and "Word list  ·  W" in found
    assert not any(name.startswith(("Sounds", "Tone mistakes", "Course")) for name in found)
    assert "Today's round" in texts(win) and "Today's lesson" not in texts(win)


# ---------------------------------------------------------------- a first run
def test_a_first_run_opens_on_the_setup_page_and_keeps_its_answers(app, store, tmp_path, monkeypatch):
    from chinese_daily import settings as settings_module
    from chinese_daily import window as window_module

    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", path)
    monkeypatch.setattr(Settings.save, "__defaults__", (path,))
    settings = Settings.load(path)
    assert not settings.set_up  # no settings file yet
    opened = []
    monkeypatch.setattr(window_module.LessonWindow, "show_guide", lambda self: opened.append(self.page))
    win = window(app, store, settings)
    assert win.page == "setup" and win.title.text() == "Setup" and footer(win) == ["Start  ⏎"]
    toggles = {b.text(): b for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "toggle"}
    assert set(toggles) == {"A pen display", "A microphone"}
    assert not toggles["A pen display"].isChecked()  # none is found off-screen
    toggles["A microphone"].setChecked(True)
    win._enter()
    assert opened == ["setup"]  # the guide, once
    assert win.page == "home" and settings.set_up and not settings.drawing and settings.speech
    assert Settings.load(path).set_up and not Settings.load(path).drawing
    assert "No pen display found" not in texts(win)  # none was said to be there


def test_no_setup_page_once_words_are_begun_or_settings_are_kept(app, store, tmp_path):
    assert Settings().set_up  # a settings file from before the setup page has no word for it
    store.learn(WO, store.study_day() - timedelta(days=3))
    settings = Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False, set_up=False)
    win = window(app, store, settings)
    assert win.page == "home"  # words begun: no first run


def test_the_pen_display_warning_stands_only_where_one_is_wanted(app, store):
    store.learn(WO, store.study_day() - timedelta(days=3))
    win = window(app, store, Settings(new_per_day=0, sentences_per_day=0, drawing=True, speech=False))
    assert "No pen display found" in texts(win)
    win = window(app, store, Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False))
    assert "No pen display found" not in texts(win)


# ---------------------------------------------------------------- pronunciation
def test_the_four_pronunciation_pages_share_a_row_of_tabs(app, store):
    store.learn(WO, store.study_day() - timedelta(days=3))
    win = window(app, store)
    win.show_course()
    assert win.page == "course" and win.title.text() == "Pronunciation  ·  Course"
    tabs = {b.text(): b for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "toggle"}
    assert list(tabs) == ["Pronunciation  ·  C", "Tone drills  ·  T", "Sounds guide  ·  V", "Tone mistakes  ·  M"]
    assert [b.isChecked() for b in tabs.values()] == [True, False, False, False]
    tabs["Tone drills  ·  T"].click()
    assert win.page == "hearing" and win.hearing_back == "home"
    win.show_tone_mistakes()  # the M key, from one of the four
    assert win.page == "tones" and win.tones_back == "home"
    win.show_sounds()
    assert win.page == "sounds"
    win._enter()  # Back
    assert win.page == "home"


# ---------------------------------------------------------------- the word list
def test_the_word_list_is_searched_and_put_in_order_of_score(app, store):
    day = store.study_day()
    store.learn(WO, day - timedelta(days=9), half_life=2)  # long ago: the lowest score
    store.learn(NI, day - timedelta(days=1), half_life=30, days=5)
    store.learn(HAO, day - timedelta(days=2), half_life=30, days=5)
    win = window(app, store)
    win.show_word_list()
    assert win.page == "words" and win.count.text() == "3 words"
    assert win.list_found == [NI, HAO, WO]  # the most recently begun first
    orders = {b.text(): b for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "toggle"}
    assert {"Newest", "Lowest score", "All", "Due"} <= set(orders)
    assert orders["Newest"].isChecked() and orders["All"].isChecked()
    orders["Lowest score"].click()
    assert win.list_found[0] == WO and win.list_order == "score" and not orders["Newest"].isChecked()
    for typed, found in (("你", [NI]), ("hao", [HAO]), ("hao3", [HAO]), ("wǒ", [WO]), ("good", [HAO]), ("zzz", [])):
        win.list_search = typed
        win._fill_word_list()
        assert win.list_found == found, typed
    assert win.count.text() == "0 of 3 words"
    QApplication.processEvents()  # the page is laid out, so that its box can take the cursor
    win.list_search_box.setText("ni")
    win.list_search_box.setFocus()
    win._enter()  # Enter in the search box opens the first word found
    assert win.page != "words" and "你" in texts(win)


def test_a_play_button_in_a_row_of_the_word_list_says_the_word_and_the_list_stays(app, store):
    """Their request of 2026-12-15: a small play button with no words on it, after each word's pinyin."""
    from chinese_daily.theme import PLAY
    from chinese_daily.window import ClickRow

    day = store.study_day()
    for word_id in (WO, NI):
        store.learn(word_id, day - timedelta(days=2))
    win = window(app, store)
    played = []
    win.speech.play = lambda kind, ref: played.append((kind, ref))
    win.show_word_list()
    QApplication.processEvents()
    buttons = [b for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "play"]
    assert len(buttons) == 2
    for b in buttons:
        assert b.text() == "▶" and (b.width(), b.height()) == (PLAY, PLAY)
        row = b.parentWidget()
        while not isinstance(row, ClickRow):
            row = row.parentWidget()
        assert row.childAt(b.mapTo(row, b.rect().center())) is b  # the button takes its own clicks
        b.click()
        kind, ref = played[-1]
        assert kind == "word" and store.word(ref).hanzi in re.sub(r"<[^>]+>", "", row.findChildren(QLabel)[0].text())
    assert sorted(ref for _kind, ref in played) == sorted([WO, NI]) and win.page == "words"


def test_the_done_page_says_when_the_day_s_round_comes_back_and_then_it_does(app, store):
    """Their request of 2026-12-15: the day's round comes back store.ROUND_GAP after it is finished,
    while words due that day are left; until then a finished round finished the day."""
    from datetime import datetime

    now = [datetime(2026, 11, 23, 10, 0).astimezone()]
    store.clock = lambda: now[0]
    day = store.study_day()
    for back, word_id in enumerate((WO, NI, TA)):
        store.learn(word_id, day - timedelta(days=3 + back))
    win = window(app, store, Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False,
                                      words_per_day=2))
    s = win.session
    for _ in range(100):
        step = s.current()
        if step.kind == "done":
            break
        now[0] += timedelta(seconds=20)
        {"test": lambda: s.answer(True), "similar": s.finish_similar, "intro": s.finish_intro}[step.kind]()
    still = store.due_ids(day)
    assert len(still) == 1 and store.is_done(day)
    win.render_done()
    at = store.round_back(day).astimezone().strftime("%H:%M")
    assert "Done for now" in texts(win) and f"word still due todaynext round at {at}" in texts(win)
    now[0] = store.round_back(day)
    win._ensure_session()
    assert win.session is s and [st.ref for st in s.queue if st.kind == "test"] == still and not win.started


def test_the_word_list_opens_from_a_round_between_tests_and_comes_back(app, store):
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))
    win = window(app, store)
    win.start()
    assert win.direction == "read" and win.results is None
    assert win._round_redraw() is None and not win.list_link.isVisibleTo(win)  # a test not yet answered
    QApplication.processEvents()
    top = win.scroll.geometry().top()
    win.show_word_list()
    assert win.page == "lesson"
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("wo3")
    meaning.setText("I")
    win._check()
    assert win.results is not None and win.list_link.isVisibleTo(win)
    QApplication.processEvents()
    assert win.scroll.geometry().top() == top  # the page doesn't move with the link (it moved 8 px until 5 December 2026)
    title = win.title.text()
    win.show_word_list()
    assert win.page == "words" and win.list_back == "round"
    win._enter()  # Back
    assert win.page == "lesson" and win.results is not None and win.title.text() == title
    assert "Your pinyin" in texts(win)  # the result as it was
    win._enter()  # Next: the try is on record once
    assert store.attempts(WO, day) == [1.0]


# ---------------------------------------------------------------- Back
def answer(win, store, meaning=None):
    """Type the word's own pinyin and first meaning (or `meaning`) into the test shown, and check it."""
    from chinese_daily import pinyin as py

    w = store.word(win.session.current().ref)
    pinyin, (box,) = win.inputs[0]
    pinyin.setText(py.to_numbered(w.pinyin))
    box.setText(meaning if meaning is not None else w.meanings[0])
    win.shown_at -= 2.0
    win._check()
    return w


def page_labels(win) -> str:
    from PySide6.QtWidgets import QLabel

    return " ".join(lab.text() for lab in win.scroll.widget().findChildren(QLabel))


def test_back_shows_the_page_before_as_it_was_and_next_comes_back(app, store):
    from PySide6.QtGui import QShortcut

    day = store.study_day()
    for wid in (WO, NI):
        store.learn(wid, day - timedelta(days=3))
    win = window(app, store)
    win.start()
    assert "Back" not in footer(win)  # nothing before it yet
    first = answer(win, store)
    first_page, first_title = win.scroll.widget(), win.title.text()
    assert "Back" not in footer(win)  # nothing before it in the round
    win._enter()
    # a test waiting for its answer has Back too since 2026-12-07 (their request), though the page
    # before may show the answer; what was typed stays, and listening stops until Next comes back
    assert win.results is None and footer(win)[0] == "Back"
    test_page, (pinyin, (box,)) = win.scroll.widget(), win.inputs[0]
    box.setText("ban")

    class Mic:
        listening = True

        def stop(self):
            self.listening = False

        def start(self):
            self.listening = True

        def configure(self, _device):
            pass

    win.mic = Mic()
    win._go_back()
    assert win.scroll.widget() is first_page and not win.mic.listening
    win._enter()  # Next
    assert win.scroll.widget() is test_page and box.text() == "ban" and win.results is None and win.mic.listening
    win.mic.listening = False
    second = answer(win, store, meaning="banana")  # a wrong meaning: A would accept it
    second_page, second_title, second_footer = win.scroll.widget(), win.title.text(), footer(win)
    assert second_footer[0] == "Back" and second_footer[-1] == "Next  ⏎"
    win._go_back()
    assert win.scroll.widget() is first_page and win.title.text() == first_title  # as it was
    assert footer(win) == ["Next  ⏎"] and not win.list_link.isVisibleTo(win)
    assert all(not b.isEnabled() for b in first_page.findChildren(QPushButton) if b.objectName() != "pill")
    [accept] = [s for s in win.findChildren(QShortcut) if s.key().toString() == "A"]
    accept.activated.emit()  # waits: it would accept the meaning on the page Back was pressed on
    assert not win.results[0].accepted
    win._enter()  # Next
    assert win.scroll.widget() is second_page and win.title.text() == second_title
    assert footer(win) == second_footer and win.results[0].word.id == second.id
    win._enter()  # Next: each try is on record once
    assert store.attempts(first.id, day) == [1.0] and len(store.attempts(second.id, day)) == 1
    assert win.page != "lesson" or win.results is None
    if win.page in ("home", "done"):  # the round's pages carry on (until 2026-12-07 they were forgotten)
        assert win.kept and footer(win)[0] == "Back"
        win._go_back()
        assert footer(win) == ["Back", "Next  ⏎"]


def test_back_on_the_done_and_home_pages_shows_the_rounds_last_page(app, store):
    """Until 2026-12-07 the done page had no Back, and the next round started without the pages kept."""
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))
    win = window(app, store)
    win.start()
    answer(win, store)
    result = win.scroll.widget()
    while win.page == "lesson":
        win._enter()
    assert win.page == "done" and footer(win)[0] == "Back"
    done_page, done_footer = win.scroll.widget(), footer(win)
    win._go_back()
    assert win.scroll.widget() is result and footer(win) == ["Next  ⏎"]
    win._enter()  # Next: the done page as it was
    assert win.page == "done" and win.scroll.widget() is done_page and footer(win) == done_footer
    win.render_home()
    assert footer(win)[0] == "Back"  # the home page too


def test_a_meaning_is_accepted_on_a_result_looked_back_at(app, store):
    """Accept my meaning on a result looked back at counts the try on record again: its score, the
    word's memory, and the test the miss brought back leaves the round (their request, 2026-12-08)."""
    from PySide6.QtGui import QShortcut

    day = store.study_day()
    for wid in (WO, NI):
        store.learn(wid, day - timedelta(days=3))
    win = window(app, store)
    win.start()
    missed = answer(win, store, meaning="banana")  # the pinyin right, the meaning not
    assert footer(win)[0].startswith("Accept my meaning")
    win._enter()  # Next: the try is on record as missed, and the word comes back in the round
    assert store.attempts(missed.id, day)[0] < 1 and any(st.ref == missed.id for st in win.session.queue)
    test_page = win.scroll.widget()
    win._go_back()
    assert footer(win) == ["Accept my meaning  ·  A", "Add my meaning  ·  ⇧A", "Next  ⏎"]  # the round's first page
    [accept] = [s for s in win.findChildren(QShortcut) if s.key().toString() == "A"]
    accept.activated.emit()
    assert store.attempts(missed.id, day) == [1.0] and store.memory(missed.id).last_day == day
    assert not any(st.ref == missed.id for st in win.session.queue)  # no longer brought back
    assert footer(win) == ["Next  ⏎"] and "banana" in page_labels(win)  # drawn again, accepted
    win._enter()  # Next: the test Back was pressed on, as it was
    assert win.scroll.widget() is test_page and win.results is None


def test_a_meaning_is_added_on_a_result_looked_back_at(app, store):
    day = store.study_day()
    for wid in (WO, NI):
        store.learn(wid, day - timedelta(days=3))
    win = window(app, store)
    win.start()
    missed = answer(win, store, meaning="banana")
    win._enter()
    win._go_back()
    win.add_meaning()  # Shift+A
    assert "banana" in store.word(missed.id).added and store.attempts(missed.id, day) == [1.0]


def test_a_page_drawn_again_is_not_kept_as_the_page_before(app, store):
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))
    win = window(app, store)
    win.start()
    answer(win, store, meaning="banana")
    win.accept_meaning()  # the result is drawn again, accepted
    assert win.results[0].accepted and win.kept == [] and "Back" not in footer(win)


# ---------------------------------------------------------------- marks in ink
def test_right_and_wrong_are_marks_in_ink_and_colours_are_the_tones(app, store):
    from chinese_daily import window as window_module

    assert not hasattr(window_module, "GREEN") and not hasattr(window_module, "RED")
    assert window_module.score_mark(1.0) == "✓" and window_module.score_mark(0.7) == "≈"
    assert window_module.score_mark(0.2) == "✗" and window_module.score_mark(0.8, True) == "✓"
    assert window_module.LessonWindow._meaning_mark(1.0) == "<b>✓</b>"
    assert window_module.LessonWindow._mark_html("Score", 0.0, "") == "<b>✗&nbsp;0%</b>"
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))
    win = window(app, store)
    win.start()
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("wo4")  # the fourth tone for the third
    meaning.setText("I")
    win._check()
    raw = " ".join(w.text() for w in win.scroll.widget().findChildren(QLabel))
    # the syllable typed, in the colour of the tone typed, struck through and marked nearly right,
    # then the right syllable in the colour of its own tone (since 2026-12-05)
    shown = (r"<span style='color:(#[0-9a-f]+)'>" + re.escape(rich("<s><b>wò</b></s></span>&nbsp;<b>≈</b>&nbsp;"))
             + r"<span style='color:(#[0-9a-f]+)'>" + re.escape(rich("<b>wǒ</b>")))
    m = re.search(shown, raw)
    assert m and m.group(1) == TONE_COLOURS[4] and m.group(2) == TONE_COLOURS[3]


def test_a_result_shows_which_syllable_was_wrong_and_what_it_should_be(app, store):
    """Until 5 December 2026 有时候 typed you3shi2hou4 showed "yǒu shí hòu ≈", which said neither which
    syllable was wrong nor that it is hou, in the neutral tone."""
    day = store.study_day()
    store.learn("L1-0444", day - timedelta(days=3))  # 有时候 yǒushíhou
    win = window(app, store)
    win.start()
    pinyin, (meaning,) = win.inputs[0]
    pinyin.setText("you3shi2hou4")
    meaning.setText("sometimes")
    win.shown_at -= 2.0
    win._check()
    plain = re.sub(r"<[^>]+>", "", win._pinyin_feedback(win.results[0])).replace("&nbsp;", " ")
    assert plain == "yǒu shí hòu ≈ hou"  # hòu struck through: what was typed
    assert "<s><b>hòu</b></s>" in win._pinyin_feedback(win.results[0])


def test_the_tones_tab_fits_a_narrow_window(app, store):
    """Until 5 December 2026 its tone contrasts and its grid of tone pairs ran off the page below about
    1000 px wide."""
    from PySide6.QtCore import QCoreApplication, QEvent

    win = window(app, store)
    win.showNormal()
    win.resize(820, 860)
    win.render_tones_page(back="home")
    for _ in range(6):
        QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        QApplication.processEvents()
    assert win.width() == 820 and win.scroll.horizontalScrollBar().maximum() == 0


def test_a_page_of_reading_stays_narrow_in_a_wide_window(app, store):
    """Until 5 December 2026 a course lesson, a sound's page and a tone change took the whole width
    of a maximised window, about 200 characters to a line."""
    from PySide6.QtWidgets import QFrame

    from chinese_daily import course as crs
    from chinese_daily.window import NARROW

    win = window(app, store)
    win.resize(1975, 1235)
    for render in (lambda: win.render_unit(crs.tone_units()[0]), lambda: win.render_sound("initial", "zh"),
                   lambda: win.render_tone_rule("neutral")):
        render()
        page = win.scroll.widget()
        card = next(f for f in page.findChildren(QFrame) if f.parentWidget() is page)
        assert card.maximumWidth() == NARROW


def test_the_home_page_keeps_its_tests_under_its_tiles_in_a_tall_window(app, store):
    """Until 5 December 2026 the tests and links stood at the foot of the card, 360 px under the
    tiles in a maximised window."""
    from PySide6.QtCore import QCoreApplication, QEvent, QPoint
    from PySide6.QtWidgets import QFrame

    store.learn(WO, store.study_day() - timedelta(days=3))
    win = window(app, store)
    win.resize(1975, 1235)
    win.render_home()
    for _ in range(6):
        QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        QApplication.processEvents()
    page = win.scroll.widget()
    tile = page.findChildren(QFrame, "tile")[0]
    toggle = next(b for b in page.findChildren(QPushButton) if b.objectName() == "toggle")
    gap = toggle.mapTo(page, QPoint(0, 0)).y() - tile.mapTo(page, QPoint(0, tile.height())).y()
    assert 40 <= gap <= 80  # 40 and the spacing on either side of it


def test_a_row_of_words_stands_on_one_baseline(app, store):
    """Until 5 December 2026 a row's characters sat 8 to 15 px below its pinyin and meaning."""
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QGridLayout

    from chinese_daily import theme as t

    big, small = t.label("你们", 20, family=t.SERIF_CJK), t.label("nǐmen", 12)
    t.on_baseline([big, small])
    assert big.contentsMargins().top() == 0 and small.contentsMargins().top() > 5
    win = window(app, store)
    win.render_sound("initial", "zh")  # its words with zh: 这 zhè, 中 zhōng, ...
    for _ in range(6):
        QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        QApplication.processEvents()
    grid = next(g for g in win.scroll.widget().findChildren(QGridLayout) if g.rowCount() >= 3)
    rows = {}
    for i in range(grid.count()):
        cell = grid.itemAt(i).widget()
        if isinstance(cell, QLabel):
            rows.setdefault(grid.getItemPosition(i)[0], []).append(cell)
    assert len(rows) >= 3
    for cells in rows.values():
        lines = {round(c.y() + c.contentsMargins().top() + t.first_line(c)[0]) for c in cells}
        assert max(lines) - min(lines) <= 1


def test_a_rules_list_sets_its_bullets_apart_from_their_text():
    """Until 5 December 2026 Qt's own list set each bullet against its text."""
    from chinese_daily import tones

    out = tones.rule_html("It's used for:\n- particles\n- the second syllable")
    assert "<ul>" not in out and out.count("<td width=22 valign=top>•</td>") == 2
    assert out.index("particles") < out.index("the second syllable")


def test_the_guides_lines_are_closer_than_their_paragraphs(app):
    """Until 5 December 2026 the guides' lines were 135% apart, close to double spacing, and their
    paragraphs only 10 px further."""
    from chinese_daily import theme as t

    prose = t.Prose("<p>One.</p><p>Two.</p>", 12.5)
    fmt = prose.document().firstBlock().blockFormat()
    assert fmt.lineHeight() == 115 and fmt.bottomMargin() == 16


def test_the_headers_title_is_on_the_line_of_the_text_across_from_it(app, store):
    """Until 5 December 2026 the title stood 4 px above the count across from it."""
    from PySide6.QtCore import QCoreApplication, QEvent, Qt

    win = window(app, store)
    win.render_home()
    for _ in range(6):
        QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        QApplication.processEvents()
    for lab in (win.title, win.count):
        assert lab.alignment() & Qt.AlignVCenter
    assert abs(win.title.geometry().center().y() - win.count.geometry().center().y()) <= 1


def test_a_flows_items_are_centred_on_their_line(app):
    """Until 5 December 2026 each stood at the top of its line: a result card's chips stood 5 px above
    the middle of the Listen button beside them."""
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QWidget

    from chinese_daily import theme as t

    holder = QWidget()
    flow = t.Flow(8)
    tall, short = QWidget(), QWidget()
    tall.setFixedSize(80, 30)
    short.setFixedSize(60, 20)
    flow.addWidget(tall)
    flow.addWidget(short)
    holder.setLayout(flow)
    flow.setGeometry(QRect(0, 0, 400, 30))
    assert tall.geometry().top() == 0 and short.geometry().top() == 5
    assert flow.heightForWidth(400) == 30 and flow.heightForWidth(100) == 30 + 8 + 20


def test_pages_outside_a_round_leave_its_bar_empty(app, store, monkeypatch):
    """Until 5 December 2026 they showed the round's bar, full and red after a round."""
    from chinese_daily import course as crs

    win = window(app, store)
    monkeypatch.setattr(type(win.session), "progress", property(lambda self: 1.0))  # a round done
    for render in (lambda: win.render_word_list(back="home"), lambda: win.render_sounds_list(),
                   lambda: win.render_sound("initial", "zh"), lambda: win.render_tone_rule("neutral"),
                   lambda: win.render_unit(crs.tone_units()[0]), lambda: win.render_tone_mistakes()):
        render()
        assert win.progress.value() == 0


def test_the_fields_of_settings_end_at_one_edge(app, store):
    """Until 5 December 2026 the five fields came in four widths, their right edges ragged."""
    from PySide6.QtCore import QCoreApplication, QEvent, QPoint
    from PySide6.QtWidgets import QComboBox, QLineEdit, QWidget

    win = window(app, store)
    win.render_settings()
    for _ in range(6):
        QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        QApplication.processEvents()
    page = win.scroll.widget()
    fields = [w for w in page.findChildren(QWidget) if isinstance(w, (QComboBox, QLineEdit)) and w.objectName() == "field"]
    assert len(fields) == 10  # Writing pad 2026-12-11; Model & server 12-15; News RSS feeds 12-25; Pen display 12-29; Word accent hidden when unused
    assert len({w.mapTo(page, QPoint(w.width(), 0)).x() for w in fields}) == 1


def test_a_last_row_of_fewer_tiles_stands_centred(app, store):
    """Until 5 December 2026 the done page's seven tiles left a hole at the end of the second row."""
    win = window(app, store)
    seven = win._tile_grid([(str(n), "tile") for n in range(7)])
    places = [seven.getItemPosition(i) for i in range(seven.count())]
    assert [p[:2] for p in places] == [(0, 0), (0, 2), (0, 4), (0, 6), (1, 1), (1, 3), (1, 5)]
    assert all(p[3] == 2 for p in places)
    six = win._tile_grid([(str(n), "tile") for n in range(6)])
    assert [six.getItemPosition(i)[:2] for i in range(6)] == [(0, 0), (0, 2), (0, 4), (1, 0), (1, 2), (1, 4)]


def test_the_done_page_with_seven_tiles_fits_a_window_of_820_by_860(app, store, monkeypatch):
    """With a 40 px spacer under its tiles it scrolled by 3 px on 5 December 2026, and the scroll bar
    took 10 px from the card and its tiles."""
    from PySide6.QtCore import QCoreApplication, QEvent

    win = window(app, store, Settings(new_per_day=2, sentences_per_day=0, drawing=False, speech=False))
    win.showNormal()
    win.resize(820, 860)
    monkeypatch.setattr(store, "follow_ups", lambda day: [("a", store.now()), ("b", store.now())])
    win.render_done()  # seven tiles: two words to read again
    for _ in range(8):
        QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        QApplication.processEvents()
    assert win.width() == 820 and win.scroll.verticalScrollBar().maximum() == 0


def test_the_names_of_sounds_taken_for_another_take_the_room_they_need(app, store):
    """Until 5 December 2026 their column was 190 px wide: about 200 px between j and how it differs."""
    from chinese_daily import sounds as snd

    names = {o.name for o, _ in snd.notes().taken_for("initial", "zh")}
    win = window(app, store)
    win.render_sound("initial", "zh")
    cells = [lab for lab in win.scroll.widget().findChildren(QLabel) if re.sub(r"<[^>]+>", "", lab.text()) in names]
    assert cells and all(lab.maximumWidth() < 60 for lab in cells)


def test_the_explanations_of_the_content_have_curly_quotes():
    """Until 5 December 2026 they had straight ones ("mother", 'there is'), beside the app's ‘…’."""
    import tomllib

    from chinese_daily.paths import CONTENT_DIR

    def strings(x, path=()):
        if isinstance(x, dict):
            for k, v in x.items():
                yield from strings(v, path + (k,))
        elif isinstance(x, list):
            for i, v in enumerate(x):
                yield from strings(v, path + (i,))
        elif isinstance(x, str):
            yield path, x

    explained = {"course.toml": lambda p: True,
                 "similar.toml": lambda p: p[-1] == "shared" or (len(p) >= 3 and p[-3] == "words" and p[-1] == 2),
                 "sounds.toml": lambda p: p[-1] in ("made", "differ"),
                 "parts.toml": lambda p: p[-1] == "origin"}
    for name, prose in explained.items():
        data = tomllib.loads((CONTENT_DIR / name).read_text(encoding="utf-8"))
        straight = [s for p, s in strings(data) if prose(p) and ("'" in s or '"' in s)]
        assert not straight, f"{name}: {straight[:3]}"


def test_the_small_things_of_the_review_of_5_december(app, store):
    """Pinyin lines with Latin punctuation ("shénme ？" until then), the guides' Close buttons the
    size of other main buttons, and Settings with Font under a heading of its own and Reminder times
    under Start-up (both were under Rounds)."""
    from chinese_daily.window import pinyin_html

    assert re.sub(r"<[^>]+>", "", pinyin_html("nǐmen zuò shénme？")) == "nǐmen zuò shénme?"
    assert re.sub(r"<[^>]+>", "", pinyin_html("bù， wǒ bù shì！")) == "bù, wǒ bù shì!"
    win = window(app, store)
    for dialog in (win.guide_dialog(), win.pinyin_help_dialog()):
        [close] = [b for b in dialog.findChildren(QPushButton) if b.text() == "Close  ⏎"]
        assert close.minimumWidth() >= 150 and close.minimumHeight() >= 42 and close.font().bold()
    win.render_settings()
    shown = texts(win)
    assert shown.index("Sentences to read per day") < shown.index("Font") < shown.index("Sentence voice (TTS)")
    assert shown.index("Reminder times") > shown.index("Microphone")


def test_joined_buttons_of_a_result_card_shrink_their_words_to_fit(app, store):
    """The two buttons of a group's result card were cut off at both ends in a narrow card (their
    report, 2026-12-06): their words get smaller, both the same, until they fit."""
    from PySide6.QtGui import QFontMetrics

    win = window(app, store)
    pair = win._joined(win._fitted("Accept my meaning  ·  4", lambda: None), win._fitted("Add my meaning", lambda: None))
    pair.setParent(win)
    for width, full in ((276, False), (480, True)):
        pair.setFixedWidth(width)
        pair.show()
        app.processEvents()
        buttons = pair.findChildren(QPushButton)
        sizes = {b.shown_size() for b in buttons}
        assert len(sizes) == 1 and (sizes == {11.0}) == full
        for b in buttons:
            assert b.font().pointSizeF() == 11.0  # the font the layout sees never changes
            assert QFontMetrics(b._sized(b.shown_size())).horizontalAdvance(b.text()) <= b.width() - 2 * b.PADDING
            b.grab()  # and it paints
