"""A word learned today is read again the same day after gaps that widen by the clock, in however
many sittings the day has, and a test that would come straight back has other words put before it."""

import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.pinyin import to_numbered  # noqa: E402
from chinese_daily.session import RIGHT_GAP, WRONG_GAP, Session  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import Store  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

DE, LE, WO, SHI, NI = "L1-0067", "L1-0210", "L1-0380", "L1-0337", "L1-0271"  # 的 了 我 是 你


class Clock:
    def __init__(self):
        self.t = datetime(2026, 11, 23, 10, 0).astimezone().astimezone(timezone.utc)  # 10:00 local time

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def env(tmp_path):
    clock = Clock()
    return Store(progress_path=tmp_path / "p.sqlite", clock=clock), clock


def settings(new_per_day=1):
    return Settings(new_per_day=new_per_day, sentences_per_day=0)


def learn_one(store, clock, **kw) -> tuple[Session, str]:
    """The first lesson: one new word, its tests answered right until it is passed by reading,
    ten seconds a step."""
    s = Session(store, settings(), **kw)
    wid = s.current().ref
    s.finish_intro()
    while not store.memory(wid).learned:
        clock.advance(seconds=10)
        s.answer(1)
    return s, wid


def test_a_word_learned_today_is_read_again_after_five_minutes_half_an_hour_and_three_hours(env):
    store, clock = env
    s, wid = learn_one(store, clock)
    day = s.day
    assert s.current().kind == "done" and store.is_done(day)
    last = clock.t
    assert store.follow_ups(day) == [(wid, last + timedelta(minutes=5))]
    assert store.status(1).done and store.status(1).follow == 0  # not due yet: nothing waits
    for gap, following in ((5, 30), (30, 180), (180, None)):
        clock.advance(minutes=gap - 1)
        assert s.current().kind == "done" and store.follow_ups_due(day) == []
        clock.advance(minutes=1)
        status = store.status(1)
        assert status.follow == 1 and status.left == 1 and not status.done  # the tray shows it
        step = s.current()
        assert (step.kind, step.ref, step.direction, step.practice, step.follow) == ("test", wid, "read", True, True)
        outcome = s.preview(step, 1)
        assert outcome.passed and outcome.again == (clock.t + timedelta(minutes=following) if following else None)
        s.answer(1)
        assert s.current().kind == "done"
        assert store.is_done(day)  # reading a word again never reopens the day
        assert store.follow_ups(day) == ([(wid, clock.t + timedelta(minutes=following))] if following else [])
    assert store.attempts(wid, day, practice=True) == [1, 1, 1]
    assert store.status(1).done


def test_a_later_sitting_reads_the_word_however_late_it_comes(env):
    """One sitting two hours later counts for the five-minute gap only; the next is half an hour on."""
    store, clock = env
    s, wid = learn_one(store, clock)
    clock.advance(hours=2)
    later = Session(store, settings())  # the app was restarted in between
    assert [(st.ref, st.follow) for st in later.queue] == [(wid, True)]
    later.answer(1)
    assert store.follow_ups(later.day) == [(wid, clock.t + timedelta(minutes=30))]


def test_a_word_missed_when_read_again_starts_its_gaps_again(env):
    store, clock = env
    s, wid = learn_one(store, clock)
    clock.advance(minutes=5)
    s.current()
    s.answer(1)
    clock.advance(minutes=30)
    assert s.current().follow
    s.answer(0)
    assert s.current().ref == wid and s.current().follow  # it comes back
    clock.advance(seconds=10)
    assert s.answer(1).passed  # one right try is enough, though a lesson test would need two in a row
    assert s.current().kind == "done"
    assert store.follow_ups(s.day) == [(wid, clock.t + timedelta(minutes=5))]
    assert store.memory(wid).days < 1  # the miss counts in the mean of the day the word was learned


def test_words_still_to_be_read_again_are_dropped_when_the_day_ends(env):
    store, clock = env
    s, wid = learn_one(store, clock)
    clock.advance(days=1)
    today = store.study_day()
    assert store.follow_ups(today) == [] and store.status(1).follow == 0
    assert store.due_ids(today) == [wid]  # the daily test takes over
    s = Session(store, settings(0))
    assert [(st.ref, st.follow) for st in s.queue] == [(wid, False)]
    s.answer(1)
    assert store.follow_ups(today) == []  # only the day a word is learned reads it again


def test_a_word_first_passed_a_day_after_it_was_begun_is_read_again_too(env):
    store, clock = env
    s = Session(store, settings())
    wid = s.current().ref
    s.finish_intro()  # shown, then the window was closed
    clock.advance(days=1)
    s = Session(store, settings(0))
    while s.current().kind == "test":
        clock.advance(seconds=10)
        s.answer(1)
    assert store.follow_ups(s.day) == [(wid, clock.t + timedelta(minutes=5))]


def test_a_word_learned_without_tries_logged_is_not_read_again(env):
    store, clock = env
    store.learn(DE, store.study_day())
    assert store.follow_ups(store.study_day()) == []


def test_a_word_with_a_test_waiting_is_read_again_only_after_it(env):
    """A reading test shows the characters, so it waits for the word's writing test."""
    store, clock = env
    s, wid = learn_one(store, clock, writing=True)
    assert [(st.ref, st.direction) for st in s.queue] == [(wid, "write")]
    clock.advance(minutes=6)
    assert store.follow_ups_due(s.day) == [wid]
    assert s.queue_follow_ups() == 0
    while s.current().direction == "write":
        s.answer(1)
    step = s.current()  # the queue ran out: now the word is read again
    assert (step.ref, step.direction, step.follow) == (wid, "read", True)


def test_a_new_word_with_the_queue_to_itself_has_other_words_put_before_its_second_test(env):
    store, clock = env
    day = store.study_day()
    for wid in (DE, LE, WO, SHI):
        store.learn(wid, day - timedelta(days=1), half_life=30, days=5)
    store.complete_day(day)
    s = Session(store, settings(0))
    assert s.current().kind == "done"
    s.learn_more(1)
    new = s.current().ref
    s.finish_intro()
    assert [(st.ref, st.first_test) for st in s.queue] == [(new, True)]
    s.answer(1)
    assert len(s.queue) == RIGHT_GAP + 1 and s.queue[-1].ref == new and not s.queue[-1].follow
    fill = s.queue[:-1]
    assert all(st.follow and st.practice and st.direction == "read" for st in fill)
    assert {st.ref for st in fill} < {DE, LE, WO, SHI}
    assert all(st.follow for st in s.group()) and len(s.group()) <= RIGHT_GAP  # never on the new word's page
    for _ in fill:
        s.answer(1)
    assert s.current().ref == new
    s.answer(1)
    assert store.memory(new).learned and s.current().kind == "done"


def test_a_missed_test_at_the_end_of_the_queue_has_other_words_put_before_it(env):
    store, clock = env
    day = store.study_day()
    for wid in (DE, LE, WO):
        store.learn(wid, day, half_life=30, days=5)  # passed today, so not due
    store.learn(SHI, day - timedelta(days=3))  # due
    s = Session(store, settings(0))
    assert [st.ref for st in s.queue] == [SHI]
    s.answer(0)
    assert [st.follow for st in s.queue] == [True] * WRONG_GAP + [False] and s.queue[-1].ref == SHI
    s.answer(0)  # a test that fills a gap, missed: it comes back with no more words put before it
    assert sum(st.follow for st in s.queue) == WRONG_GAP and len(s.queue) == WRONG_GAP + 1


def test_the_words_put_before_a_test_are_those_due_to_be_read_again_first(env):
    store, clock = env
    s, first = learn_one(store, clock)
    for wid in (DE, LE, WO, NI):  # not 是, which would begin a group of similar words with a new word
        if wid != first:
            store.learn(wid, s.day - timedelta(days=1), half_life=30, days=5)
    s.learn_more(1)
    second = s.current().ref
    s.finish_intro()
    s.answer(1)
    for _ in range(RIGHT_GAP + 1):  # the words put before its test, then the test, which passes it
        s.answer(1)
    assert store.memory(second).learned
    s.learn_more(1)
    third = s.current().ref
    s.finish_intro()
    clock.advance(minutes=6)  # the first word is due to be read again now
    s.answer(1)
    assert s.queue[0].ref == first and s.queue[0].follow and s.queue[-1].ref == third


def test_a_word_read_often_today_seldom_fills_a_gap(env):
    from collections import Counter

    from chinese_daily.session import Step

    store, clock = env
    day = store.study_day()
    for wid in (DE, LE):
        store.learn(wid, day - timedelta(days=1), half_life=30, days=5)
    for _ in range(8):
        store.record_attempt(LE, day, 1.0, practice=True)
    s = Session(store, settings(0))
    picked = Counter()
    for _ in range(300):
        s.queue = []
        s._fill([(1, Step("test", SHI))])
        picked.update(st.ref for st in s.queue)
    assert picked[DE] > 4 * picked[LE] > 0  # a ninth of the weight: one more than its eight tries


def test_a_writing_test_that_comes_back_has_nothing_put_before_it(env):
    store, clock = env
    day = store.study_day()
    store.learn(DE, day, half_life=30, days=5)
    store.learn(DE, day, direction="write")
    store.learn(WO, day - timedelta(days=3), half_life=30, days=5)  # read well, never written
    s = Session(store, settings(0), writing=True)
    assert [(st.ref, st.direction) for st in s.queue] == [(WO, "write")]
    s.answer(0)
    assert [(st.ref, st.direction) for st in s.queue] == [(WO, "write")]


def test_the_first_lesson_has_a_word_though_none_is_set_for_a_day(env):
    store, clock = env
    assert Settings().new_per_day == 0
    s = Session(store, Settings(sentences_per_day=0))
    assert s.new_left == 1 and store.status(0).new_left == 1
    wid = s.current().ref
    s.finish_intro()
    s.answer(1)
    s.answer(1)
    assert s.current().kind == "done" and store.status(0).new_left == 0
    clock.advance(days=1)
    s = Session(store, Settings(sentences_per_day=0))
    assert s.new_left == 0 and [st.ref for st in s.queue] == [wid]  # tests only; "Learn 1 more word" adds words
    assert not s.catch_up


# ---------------------------------------------------------------- the window
class SilentSpeech:
    voice = "zf_001"

    def __getattr__(self, name):
        return lambda *a, **k: False


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def page_text(win):
    return " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))


def test_the_window_opened_after_a_gap_starts_with_the_word_to_read_again(app, env):
    from chinese_daily import window as window_module

    store, clock = env
    win = window_module.LessonWindow(store, Settings(new_per_day=1, sentences_per_day=0, drawing=False),
                                     SilentSpeech())
    win.resize(820, 860)
    win.open()
    win.start()
    wid = win.session.current().ref
    win.session.finish_intro()
    for _ in range(2):
        clock.advance(seconds=10)
        win.session.answer(1)
    win.render()
    assert win.page == "done"
    again = (clock.t + timedelta(minutes=5)).astimezone().strftime("%H:%M")
    assert f"word to read again from {again}" in page_text(win)
    win.hide()
    clock.advance(minutes=4)
    win.open()
    assert win.page == "done"  # nothing is due yet
    win.hide()
    clock.advance(minutes=2)
    win.open()
    assert win.page == "home" and "word to test" in page_text(win)
    win.start()
    assert win.page == "lesson" and win.title.text() == "Test" and [w.id for w in win.tested] == [wid]
    win.inputs[0][0].setText(to_numbered(store.word(wid).pinyin))
    for k, box in enumerate(win.inputs[0][1]):  # two of its uses since 2026-12-10, where it has two
        box.setText(store.word(wid).meanings[k])
    win.shown_at -= 2  # past the second in which a test can't be checked
    win._check()
    assert win.results[0].score == 1 and "Next reading test: in 30 min" in page_text(win)
    win._next()
    assert win.page == "done" and "word to read again from" in page_text(win)
    win.close()


def test_a_word_added_with_learn_more_is_shown_next(env):
    store, clock = env
    day = store.study_day()
    s, first = learn_one(store, clock)
    for wid in (DE, LE, WO, SHI):
        if wid != first:
            store.learn(wid, day - timedelta(days=3))  # due, and not yet tested today
    completed_before = store._day_row(day)[0]
    assert completed_before is not None and store.is_done(day)
    clock.advance(minutes=6)  # follow-up for `first` is now due
    s.learn_more(1)
    assert store.is_done(day) and store._day_row(day)[0] == completed_before  # streak / return timer preserved
    assert s.current().kind == "intro" and s.new_left == 1
    assert any(st.kind == "test" and st.ref == first and st.follow for st in s.queue[1:])  # follow-up comes after intro
    assert not ({st.ref for st in s.queue[1:] if st.kind == "test" and not st.follow} & {DE, LE, WO, SHI})

