"""Tone explainers after a tone got wrong, and questions on the tones heard (session.py)."""

import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.session import Attempt, Session, Step  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import Store  # noqa: E402

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

HAISHI, BUYAO, WOMEN, WO, NI, DE, LE, SHI = (
    "L1-0133", "L2-0035", "L1-0381", "L1-0380", "L1-0271", "L1-0067", "L1-0210", "L1-0337")  # 还是 不要 我们 我 你 的 了 是
SHENME, BINGXIANG = "L1-0328", "L4-0048"  # 什么 冰箱
PAGES = 14  # pages of word tests answered in a row, more than twice the six after which a tone question once came


class Clock:
    def __init__(self):
        self.t = datetime(2026, 11, 23, 10, 0).astimezone().astimezone(timezone.utc)

    def __call__(self):
        return self.t


@pytest.fixture
def store(tmp_path):
    return Store(progress_path=tmp_path / "p.sqlite", clock=Clock())


def session(store, due=(), well=(), **settings):
    """A session with the words `due` to be read today and the words `well` read well."""
    day = store.study_day()
    for wid in due:
        store.learn(wid, day - timedelta(days=3))
    for wid in well:
        store.learn(wid, day - timedelta(days=1), half_life=30, days=5)
    return Session(store, Settings(new_per_day=0, sentences_per_day=0, **settings))


def test_a_tone_got_wrong_on_a_changed_syllable_brings_an_explainer_and_no_question_on_the_word(store):
    s = session(store, due=[HAISHI, WO, NI, DE, LE])
    s.queue.sort(key=lambda st: st.ref != HAISHI)
    s.answer(0.79, pinyin="hai2shi4", pinyin_ok=False, meaning="still", meaning_ok=True)
    assert (s.queue[0].kind, s.queue[0].ref, s.queue[0].at) == ("explain", HAISHI, (1,))  # 是 said shi
    s.finish_explain()
    assert not any(st.kind == "tone" for st in s.queue)  # a learned word's tones are remembered, not heard
    s.queue.sort(key=lambda st: st.ref != HAISHI or st.kind != "test")
    s.answer(0.79, pinyin="hai2shi4", pinyin_ok=False, meaning="still", meaning_ok=True)
    assert not any(st.kind == "explain" for st in s.queue)  # once a day for each word


def test_no_explainer_for_a_tone_got_right_or_one_the_word_says_as_its_character_does(store):
    s = session(store, due=[HAISHI, WO])
    s.queue.sort(key=lambda st: st.ref != HAISHI)
    s.answer(0.79, pinyin="hai3shi5", pinyin_ok=False, meaning="still", meaning_ok=True)  # 还 is hái anyway
    assert all(st.kind == "test" for st in s.queue)
    assert s.tones_missed(BUYAO, "bu2yao4") == () and s.tones_missed(BUYAO, "bu4yao4") == ()  # either is right
    assert s.tones_missed(BUYAO, "bu3yao4") == (0,)


def test_a_round_asks_no_tone_question_of_itself(store):
    """Until 2026-12-04 one came after every sixth page of word tests; the course ends the day's
    round instead (tests/test_course.py)."""
    from test_hearing import write_clips

    write_clips({BINGXIANG: ("冰箱", "bīngxiāng")})
    s = session(store, due=[WO, NI, DE, LE, SHI], well=[WOMEN, HAISHI, BUYAO])  # 我们, 还是 and 不要 change a tone
    for _ in range(PAGES):
        s.queue.insert(0, Step("test", WO, practice=True))
        s._group = [s.queue[0]]
        s.answer_group([Attempt(1.0, pinyin="wo3", pinyin_ok=True, meaning="I", meaning_ok=1.0)])
        assert not any(st.kind == "tone" for st in s.queue)
    step = s._tone_question()  # the Tones page still asks them
    assert (step.kind, step.direction, step.ref) == ("tone", "hear", BINGXIANG)  # never a learned word


def test_no_tone_question_is_on_a_learned_word(store):
    s = session(store, due=[WO], well=[WOMEN, HAISHI, BUYAO])
    assert s._tone_question() is None  # no clips: no question, though three learned words change a tone
    for _ in range(PAGES):
        s.queue.insert(0, Step("test", WO, practice=True))
        s._group = [s.queue[0]]
        s.answer_group([Attempt(1.0, pinyin="wo3", pinyin_ok=True, meaning="I", meaning_ok=1.0)])
        assert not any(st.kind == "tone" for st in s.queue)


def test_an_answer_to_a_tone_question_is_kept_and_moves_no_memory(store):
    from test_hearing import write_clips

    write_clips({BINGXIANG: ("冰箱", "bīngxiāng")})
    s = session(store, well=[BUYAO])
    before = store.memory(BUYAO)
    s.queue = [s._tone_question()]
    s.answer_tone("14", False)
    day = store.study_day().isoformat()
    assert store.db.execute("SELECT word_id, day, kind, syllable, typed, right FROM tone_tries").fetchall() == [
        (BINGXIANG, day, "hear", None, "14", 0)]
    assert store.tone_counts(store.study_day()) == {BINGXIANG: 1}
    assert [m.word_id for m in store.all_memory()] == [BUYAO] and store.memory(BUYAO) == before
    assert store.attempts(BINGXIANG, store.study_day()) == []


def test_the_explainer_and_a_tone_question_answered_with_the_keys(store):
    from test_hearing import write_clips

    from PySide6.QtWidgets import QApplication

    from chinese_daily import window as window_module

    class SilentSpeech:
        voice = "zf_001"

        def __getattr__(self, name):
            return lambda *a, **k: False

    from test_hearing import pass_first_stage

    write_clips({WOMEN: ("我们", "wǒmen")})
    app = QApplication.instance() or QApplication([])
    session(store, well=[HAISHI, BUYAO, SHENME, NI])
    pass_first_stage(store)  # all five tones offered
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False),
                                     SilentSpeech())
    win.resize(1100, 860)
    win.open()
    win.session.queue = [Step("explain", HAISHI, at=(1,)), win.session._tone_question()]
    win.started = True
    win.render()

    def text():
        app.processEvents()
        return " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))

    page = text()
    assert "THE NEUTRAL TONE" in page and "In 还是, 是 is unstressed" in page and "IN YOUR WORDS" in page
    win._enter()
    assert "Which tones do you hear?" in text() and "我们" not in text()  # played, not shown
    win._enter()  # nothing given yet: nothing happens
    assert not win.tone.checked
    from PySide6.QtWidgets import QPushButton

    def undo():
        app.processEvents()  # shows the footer's new buttons
        return next(b for b in win.footer.findChildren(QPushButton) if b.text().startswith("Undo") and not b.isHidden())

    assert not undo().isEnabled()  # nothing given yet
    for n in (3, 4):
        win._pick_key(n)
    undo().click()  # takes the 4 back, as Backspace does
    assert win.tone.given == [3]
    win._redo()  # Ctrl+Shift+Z puts it back
    assert win.tone.given == [3, 4]
    win._undo()  # and Ctrl+Z takes it back again
    assert win.tone.given == [3]
    win._pick_key(5)
    win._pick_key(1)  # one tone a syllable: no more
    win._enter()
    assert "们 has no tone of its own" in text()
    win._enter()
    rows = store.db.execute("SELECT word_id, kind, typed, right FROM tone_tries WHERE choices IS NULL ORDER BY id")
    assert rows.fetchall() == [(WOMEN, "hear", "35", 1)]


def test_with_tones_not_tested_no_explainer_or_tone_question_comes(store):
    from test_hearing import write_clips

    write_clips({BINGXIANG: ("冰箱", "bīngxiāng")})
    s = session(store, due=[HAISHI, WO], well=[WOMEN, BUYAO], test_tones=False)
    s.queue.sort(key=lambda st: st.ref != HAISHI)
    s.answer(1.0, pinyin="hai2shi4", pinyin_ok=True, meaning="still", meaning_ok=True)
    assert all(st.kind == "test" for st in s.queue)
    for _ in range(PAGES):
        s.queue.insert(0, Step("test", WO, practice=True))
        s._group = [s.queue[0]]
        s.answer_group([Attempt(1.0, pinyin="wo3", pinyin_ok=True, meaning="I", meaning_ok=1.0)])
        assert all(st.kind == "test" for st in s.queue)


def test_the_tone_mistakes_are_each_syllable_typed_with_the_wrong_tone_in_the_last_week(store):
    day = store.study_day()

    def typed(wid, pinyin, on=day):
        store.record_attempt(wid, on, 0.5, pinyin)

    typed(HAISHI, "hai2shi4")  # 是 said shi, typed shì
    typed(HAISHI, "hai2shi3")
    typed(HAISHI, "hai2shi4")
    typed(HAISHI, "hai2shi5")
    typed(WO, "wo2")
    typed(WO, "wo")  # no tone numbers: counts for nothing
    typed(WO, "wo3")
    typed(WO, "wo3")
    typed(NI, "ni2", on=day - timedelta(days=7))  # more than a week ago
    typed(DE, "di5")  # a wrong sound, not a wrong tone
    found = [(m.word_id, m.index, m.typed, m.wrong, m.tries, m.right_since) for m in store.tone_mistakes(day)]
    assert found == [(HAISHI, 1, {4: 2, 3: 1}, 3, 4, 1), (WO, 0, {2: 1}, 1, 3, 2)]

