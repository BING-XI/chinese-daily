"""The course in hearing and saying tones and sounds (course.py) and its pages."""

import json
import os
import random
from collections import Counter

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from chinese_daily import course as crs  # noqa: E402
from chinese_daily import hearing  # noqa: E402
from chinese_daily import phones as ph  # noqa: E402
from chinese_daily import sounds as snd  # noqa: E402
from chinese_daily import speaking  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.store import Store  # noqa: E402
from test_speaking_lessons import Ear, app, at_the_end, buttons, page_text, said_line, settle  # noqa: E402,F401

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")

SINGLES = {  # course words of one syllable: id -> (hanzi, pinyin)
    "L1-0341": ("书", "shū"), "L3-0697": ("汤", "tāng"), "L2-0375": ("猫", "māo"), "L1-0115": ("高", "gāo"),
    "L1-0046": ("吃", "chī"), "L1-0384": ("西", "xī"),
    "L2-0500": ("熟", "shú"), "L1-0418": ("学", "xué"), "L1-0036": ("茶", "chá"), "L1-0230": ("忙", "máng"),
    "L5-0709": ("鼠", "shǔ"), "L3-0472": ("马", "mǎ"),
    "L1-0344": ("树", "shù"), "L5-0490": ("骂", "mà"), "L1-0040": ("唱", "chàng"),
}
SHU1, CHANG4, XI1 = "L1-0341", "L1-0040", "L1-0384"
# words of two syllables: 冰箱 1+1, 高峰 1+1, 关机 1+1, 东西 1+5, 明天 2+1
BINGXIANG, GAOFENG, GUANJI, DONGXI, MINGTIAN = "L4-0048", "L6-0309", "L2-0201", "L1-0086", "L1-0248"
PAIRS = {BINGXIANG: ("冰箱", "bīngxiāng"), GAOFENG: ("高峰", "gāofēng"), GUANJI: ("关机", "guānjī"),
         DONGXI: ("东西", "dōngxi"), MINGTIAN: ("明天", "míngtiān")}


@pytest.fixture
def store(tmp_path):
    return Store(progress_path=tmp_path / "p.sqlite")


def write_clips(words: dict, voices=("cloned-A", "cloned-B"), tones: dict | None = None, pitch: bool = False):
    """An index of clips of these words in these voices (the files need not exist); `tones` gives
    a word's judged tones, as the tool lists them, and `pitch` lists a level pitch for each syllable."""
    hearing.FOLDER.mkdir(parents=True, exist_ok=True)
    clips = [{"word_id": wid, "hanzi": hz, "pinyin": pin, "voice": v, "file": f"{v}/{wid}.ogg",
              **({"tones": tones[wid]} if tones and wid in tones else {}),
              **({"pitch": [[1.0] * 5] * len(hz)} if pitch else {})}
             for wid, (hz, pin) in words.items() for v in voices]
    hearing.INDEX.write_text(json.dumps({"voices": {}, "clips": clips}, ensure_ascii=False), encoding="utf-8")


def footer(win) -> list[str]:
    """The buttons shown in the window's footer."""
    from PySide6.QtWidgets import QApplication, QPushButton

    QApplication.processEvents()
    return [b.text() for b in win.footer.findChildren(QPushButton) if b.isVisibleTo(win)]


def test_tone_units_open_one_after_another(store):
    first, fourth, second = (crs.Unit("tone", t) for t in "142")
    assert [u.label for u in crs.tone_units()] == ["1", "4", "2", "3", "5"]
    assert crs.is_open(store, first) and not crs.is_open(store, fourth)
    for k in range(crs.HEAR_LAST):
        store.record_course(first.id, "hear", "x.ogg", "1", k >= 5)  # 15 of the last 20: not yet
    assert not crs.progress(store, first).hearing_passed
    store.record_course(first.id, "hear", "x.ogg", "1", True)
    assert crs.progress(store, first).hearing_passed and not crs.progress(store, first).passed
    for right in (True, False, True, True, True, True):
        store.record_course(first.id, "say", "w", "w1", right)
    assert crs.progress(store, first).passed
    assert crs.is_open(store, fourth) and not crs.is_open(store, second)


def test_a_tone_question_offers_the_tones_learned_and_another_and_plays_its_own_half_the_time(store):
    write_clips(SINGLES)
    keys = {t: [c.key for c in crs.tone_choices(crs.Unit("tone", t))] for t in "14235"}
    assert keys == {"1": ["1", "0"], "4": ["1", "4", "0"], "2": ["1", "2", "4", "0"], "3": ["1", "2", "3", "4"],
                    "5": ["5", "0"]}
    assert [c.name for c in crs.tone_choices(crs.Unit("tone", "4"))] == ["First tone", "Fourth tone", "Another tone"]
    store.learn(SHU1, store.study_day())  # begun: never played
    rng = random.Random(1)
    fourth = crs.Unit("tone", "4")
    answers = Counter()
    for _ in range(600):
        q = crs.question(store, fourth, {}, rng=rng)
        answers[q.answer] += 1
        assert q.clip.word_id != SHU1 and q.clip.tone is not None
        assert q.clip.tone == int(q.answer) if q.answer != crs.OTHER else q.clip.tone in (2, 3)
    assert 0.44 < answers["4"] / 600 < 0.56 and 0.19 < answers["1"] / 600 < 0.31


def test_the_neutral_unit_asks_about_the_second_syllable_on_clips_the_judge_was_sure_of(store):
    neutral, full, unsure = [0.1, 0, 0, 0, 0.8], [0.9, 0, 0, 0, 0.02], [0.5, 0, 0, 0, 0.3]
    write_clips(PAIRS, tones={DONGXI: [neutral, neutral], BINGXIANG: [full, full], GAOFENG: [full, unsure],
                              GUANJI: [full, full]})
    seen = Counter()
    for k in range(200):
        q = crs.question(store, crs.Unit("tone", "5"), {}, rng=random.Random(k))
        seen[(q.clip.word_id, q.answer)] += 1
    assert set(seen) == {(DONGXI, "5"), (BINGXIANG, "0"), (GUANJI, "0")}  # 高峰 unsure, 明天 not judged


def test_failed_sounds_become_units_worst_first_and_stay(store):
    record = {("initial", "zh"): snd.Tally(tries=11, right=4, heard=Counter({"x": 6})),
              ("final", "iii"): snd.Tally(tries=8, right=0), ("final", "e"): snd.Tally(tries=31, right=17),
              ("initial", "m"): snd.Tally(tries=29, right=29), ("initial", "q"): snd.Tally(tries=1, right=0),
              ("tone", "2"): snd.Tally(tries=33, right=10)}
    assert [u.id for u in crs.sound_units(store, record)] == ["final:iii", "initial:zh", "final:e"]
    record[("initial", "zh")] = snd.Tally(tries=30, right=29)
    record[("final", "eng")] = snd.Tally(tries=6, right=3)
    assert [u.id for u in crs.sound_units(store, record)] == ["final:iii", "initial:zh", "final:e", "final:eng"]


def test_a_sound_question_offers_the_sound_and_those_said_in_its_place(store):
    write_clips(SINGLES)
    unit = crs.Unit("initial", "sh")
    record = {("initial", "sh"): snd.Tally(tries=15, right=12, heard=Counter({"x": 3}))}
    choices = [c.key for c in crs.sound_choices(unit, record)]
    assert choices[:2] == ["sh", "x"] and len(choices) <= 3
    for k in range(100):
        q = crs.question(store, unit, record, rng=random.Random(k))
        assert snd.has(q.clip.pinyin, "initial", q.answer) and q.clip.tone


def heard(pinyin, tones=None, initial_ok=True):
    """What the judge heard of a word: each syllable's tones as given (else its own, surely)."""
    said = []
    for k, s in enumerate(ph.word_sounds(pinyin)):
        likely = tones[k] if tones else [0.9 if t == s.tone else 0.025 for t in range(1, 6)]
        said.append(speaking.Said(s.initial, s.finals[-1], s.tone, initial_ok, True, True, likely))
    return speaking.Heard(pinyin, said, True)


def test_a_word_said_counts_by_the_units_tone_or_sound_alone():
    first, sh = crs.Unit("tone", "1"), crs.Unit("initial", "sh")
    assert crs.say_right(first, heard("bīngxiāng"))
    assert not crs.say_right(first, heard("bīngxiāng", [[0.9, 0, 0, 0, 0], [0.3, 0.6, 0, 0, 0]]))
    assert not crs.say_right(crs.Unit("tone", "4"), heard("bīngxiāng"))  # no fourth tone in it
    assert crs.say_right(sh, heard("shū")) and not crs.say_right(sh, heard("shū", initial_ok=False))
    assert crs.say_right(crs.Unit("tone", "2"), heard("míngtiān", initial_ok=False))  # sounds don't count


def test_the_check_has_you_say_the_word_with_the_most_sounds_not_yet_said(store):
    write_clips(SINGLES)
    record = {(kind, label): snd.Tally(tries=5, right=5) for kind in ("initial", "final") for label in snd.ORDER[kind]}
    for key in (("initial", "ch"), ("final", "ang")):
        del record[key]
    assert {u.id for u in crs.untried(record)} == {"initial:ch", "final:ang"}
    clip, new = crs.check_next(store, record, rng=random.Random(0))
    assert clip.word_id == CHANG4 and {u.id for u in new} == {"initial:ch", "final:ang"}
    clip, new = crs.check_next(store, record, avoid={CHANG4}, rng=random.Random(0))
    assert clip.word_id in ("L1-0046", "L1-0036", "L3-0697", "L1-0230", "L1-0115") and len(new) == 1
    assert crs.check_next(store, {**record, ("initial", "ch"): snd.Tally(2, 1), ("final", "ang"): snd.Tally(3, 3)}) is None


class TonedEar(Ear):
    """The made-up listening process, with how likely each tone was: the word's own surely,
    except in the words named in `wrong`."""

    def ask(self, samples, pinyin, word_id=""):
        from PySide6.QtCore import QTimer

        self.n += 1
        n = self.n
        bad = word_id in self.wrong
        result = heard(pinyin, [[0.2, 0.7, 0.05, 0.03, 0.02]] * len(ph.word_sounds(pinyin)) if bad else None)
        self.files[n] = f"/tmp/said-{n}.wav"
        QTimer.singleShot(0, lambda: self.heard.emit(n, result))
        return n


def test_the_course_takes_you_through_a_tone_by_hearing_and_saying(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QPushButton

    from chinese_daily import window as window_module

    log = said_line("shū", "x", "v", False) * 3 + said_line("shū", "sh", "u", True)
    store, win, mic, _ = at_the_end(app, tmp_path, monkeypatch, [], log)
    ear = TonedEar()
    win = window_module.LessonWindow(store, win.settings, win.speech, mic, ear)
    win.resize(1500, 900)
    win.open()
    win.render_done()
    write_clips({**SINGLES, **PAIRS}, pitch=True)
    assert "Pronunciation  ·  C" in [b.text() for b in buttons(win, win.scroll.widget())]
    win.show_course()
    text = page_text(win)
    assert win.page == "course"
    for name in ("TONES", "First tone", "Fourth tone", "SOUNDS", "sh", "SOUNDS NOT YET SAID", "HEARING", "SAYING"):
        assert name in text, name
    assert store.course_units() == ["final:u", "initial:sh"]  # 书 heard as xü: both its sounds wrong
    win._enter()  # the first unit not passed
    text = page_text(win)
    assert win.page == "unit" and win.course_unit.id == "tone:1"
    assert "THE FIVE TONES" in text and "THE FIRST TONE" in text and "EXAMPLES" in text and "mother" in text
    assert footer(win) == ["Back to the course", "Saying  ·  ⌫", "Hearing  ⏎"]  # the main button last
    assert win.count.text() == "Lesson 1 of 7"  # five tones and two sounds (until 5 December 2026 "tone")

    for run in range(2):
        win._enter()  # ten questions on hearing
        for k in range(crs.RUN):
            assert win.page == "course-hear" and "Which tone do you hear?" in page_text(win)
            choices = [b.text() for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "choice"]
            assert choices == ["1   First tone", "0   Another tone"]
            q = win.course_ask.question
            given = q.answer if k or run else ("1" if q.answer == "0" else "0")  # the very first one wrong
            win._pick_key(int(given))
            last = "Done  ⏎" if k == crs.RUN - 1 else "Next  ⏎"
            assert win.course_ask.given == given and footer(win)[-1] == last
            assert win.course_pitch.text().startswith("<img ")  # the pitch measured in the clip played
            win._enter()
        assert win.page == "unit" and win.count.text() == f"{crs.RUN - 1 + run} of {crs.RUN} right just now"
    assert crs.progress(store, crs.Unit("tone", "1")).hearing_passed
    assert footer(win)[-1] == "Saying  ⏎"

    win._enter()  # six words to say: two syllables in the first tone
    ear.wrong = {GAOFENG}
    for _ in range(crs.SAY_RUN):
        assert win.page == "course-say" and win.drill.id in (BINGXIANG, GAOFENG, GUANJI)
        assert not mic.listening
        win._backspace()
        assert mic.listening
        mic.hear()
        settle(app)
        text = page_text(win)
        assert "This tone" in text and ("✗" in text) == (win.drill.id == GAOFENG)
        win._enter()
    said = store.course_marks("tone:1", "say")
    assert len(said) == crs.SAY_RUN and sum(said) == crs.SAY_RUN - 2  # 高峰 came up twice of the three words
    assert win.page == "unit"
    assert store.db.execute("SELECT count(*) FROM course_tries WHERE unit='tone:1' AND part='hear'").fetchone()[0] == 20


def test_a_sound_units_page_says_what_is_said_in_its_place(app, tmp_path, monkeypatch):
    log = said_line("shū", "x", "v", False) * 3 + said_line("shū", "sh", "u", True)
    store, win, mic, ear = at_the_end(app, tmp_path, monkeypatch, [], log, speech=False)  # no speaking tests
    write_clips(SINGLES)
    win.show_course()
    win.render_unit(crs.Unit("initial", "sh"))
    text = page_text(win)
    assert win.page == "unit" and "HOW IT IS SAID" in text and "SAID IN ITS PLACE" in text and "curls up" in text
    assert "THE FIVE TONES" not in text
    win._key_h()
    assert win.page == "course-hear" and "Which sound do you hear?" in page_text(win)
    q = win.course_ask.question
    wrong = next(i for i, c in enumerate(q.choices) if c.key != q.answer)
    win._pick_key(wrong + 1)
    assert win.course_ask.given == q.choices[wrong].key
    assert store.course_marks("initial:sh", "hear") == [False]
    win.render_unit(crs.Unit("initial", "sh"))
    win._backspace()  # the course listens with Speech off
    assert win.page == "course-say" and snd.has(win.drill.pinyin, "initial", "sh")
    ear.mishear = {win.drill.id: ("x", "v")}
    win._backspace()
    mic.hear()
    settle(app)
    assert "heard as x" in page_text(win) and store.course_marks("initial:sh", "say") == [False]


# ---------------------------------------------------------------- the course's lesson at the end of the day's round
WO = "L1-0380"  # 我


def round_of(store, **settings):
    """A round with 我 due and nothing else: no new word and no sentence."""
    from datetime import timedelta

    from chinese_daily.session import Session
    from chinese_daily.settings import Settings

    store.learn(WO, store.study_day() - timedelta(days=3))
    return Session(store, Settings(new_per_day=0, sentences_per_day=0, **settings))


def kinds_of(s) -> list[str]:
    """Each page of the round to its end, the tests answered right."""
    from chinese_daily.session import Attempt

    kinds = []
    while s.current().kind != "done":
        kinds.append(s.current().kind)
        if kinds[-1] == "test":
            s.answer_group([Attempt(1.0)] * len(s.group()))
        else:
            assert kinds[-1] == "course", kinds
            s.finish_course()
    return kinds


def test_the_days_round_ends_with_the_courses_current_lesson(store):
    write_clips(SINGLES)
    s = round_of(store)
    assert s.course_lesson().id == "tone:1"
    assert kinds_of(s) == ["test", "course"]
    assert store.is_done(store.study_day())


def test_no_lesson_ends_the_round_without_clips_or_with_tones_not_tested_or_once_practised_today(store, tmp_path):
    assert kinds_of(round_of(store)) == ["test"]  # no clips to ask about
    write_clips(SINGLES)
    other = Store(progress_path=tmp_path / "q.sqlite")
    assert kinds_of(round_of(other, test_tones=False)) == ["test"]
    third = Store(progress_path=tmp_path / "r.sqlite")
    third.record_course("tone:1", "hear", "x.ogg", "1", True)  # practised today already
    assert kinds_of(round_of(third)) == ["test"]


def test_the_lesson_that_ends_the_round_asks_one_run_and_goes_on(app, tmp_path):
    from chinese_daily import window as window_module
    from chinese_daily.session import Attempt
    from chinese_daily.settings import Settings

    class Speech:
        def __getattr__(self, name):
            return lambda *a, **k: False

    store = Store(progress_path=tmp_path / "p.sqlite")
    write_clips(SINGLES, pitch=True)
    round_of(store)
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False),
                                     Speech())
    win.resize(1200, 900)
    win.open()
    win.start()
    win.session.answer_group([Attempt(1.0)] * len(win.session.group()))
    win.render()
    assert win.page == "unit" and win.course_step and win.course_unit.id == "tone:1"
    assert footer(win) == ["Skip", "Saying  ·  ⌫", "Hearing  ⏎"]
    win._enter()
    for _ in range(crs.RUN):
        assert win.page == "course-hear"
        win._pick_key(int(win.course_ask.question.answer))
        win._enter()
    assert win.page == "unit" and footer(win)[-1] == "Next  ⏎" and "Hearing  ·  H" in footer(win)
    lesson_page = win.scroll.widget()
    win._enter()
    assert win.page == "done" and not win.session.queue
    assert len(store.course_marks("tone:1", "hear")) == crs.RUN
    win._go_back()  # the course's lesson, the round's last page (since 2026-12-07)
    assert win.scroll.widget() is lesson_page and footer(win) == ["Next  ⏎"]


def test_skip_passes_the_lesson_by(app, tmp_path):
    from chinese_daily import window as window_module
    from chinese_daily.session import Attempt
    from chinese_daily.settings import Settings

    class Speech:
        def __getattr__(self, name):
            return lambda *a, **k: False

    store = Store(progress_path=tmp_path / "p.sqlite")
    write_clips(SINGLES, pitch=True)
    round_of(store)
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False, speech=False),
                                     Speech())
    win.open()
    win.start()
    win.session.answer_group([Attempt(1.0)] * len(win.session.group()))
    win.render()
    assert win.page == "unit" and win.course_step
    win._finish_course_step()
    assert win.page == "done" and store.course_marks("tone:1", "hear") == []
