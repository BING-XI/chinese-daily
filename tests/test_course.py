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


def write_clips(words: dict, voices=("cloned-A", "cloned-B"), tones: dict | None = None,
                pitch: bool | dict = False):
    """An index of clips of these words in these voices (the files need not exist); `tones` gives
    a word's judged tones, as the tool lists them, and `pitch` lists a pitch per syllable (when
    True, fourth tones fall cleanly and other tones are level)."""
    from chinese_daily import pinyin as py

    hearing.FOLDER.mkdir(parents=True, exist_ok=True)

    def clip_pitch(wid: str, pin: str):
        if isinstance(pitch, dict):
            return pitch.get(wid)
        if not pitch:
            return None
        return [[5.0, 3.5, 2.0, 0.5, -1.0] if s.tone == 4 else [1.0] * 5 for s in py.split_marked(pin)]

    clips = []
    for wid, (hz, pin) in words.items():
        p = clip_pitch(wid, pin)
        for v in voices:
            clips.append({"word_id": wid, "hanzi": hz, "pinyin": pin, "voice": v, "file": f"{v}/{wid}.ogg",
                          **({"tones": tones[wid]} if tones and wid in tones else {}),
                          **({"pitch": p} if p is not None else {})})
    hearing.INDEX.write_text(json.dumps({"voices": {}, "clips": clips}, ensure_ascii=False), encoding="utf-8")


def footer(win) -> list[str]:
    """The buttons shown in the window's footer."""
    from PySide6.QtWidgets import QApplication, QPushButton

    QApplication.processEvents()
    return [b.text() for b in win.footer.findChildren(QPushButton) if b.isVisibleTo(win)]


def test_tone_units_open_one_after_another_and_stay_open_monotonically(store):
    first, fourth, second = (crs.Unit("tone", t) for t in "142")
    assert [u.label for u in crs.tone_units()] == ["1", "4", "2", "3", "5"]
    assert crs.is_open(store, first) and not crs.is_open(store, fourth)
    for k in range(crs.HEAR_LAST):
        store.record_course(first.id, "hear", "x.ogg", "1", k >= 5)  # 15 of the last 20: not yet
    assert not crs.progress(store, first).hearing_passed
    store.record_course(first.id, "hear", "x.ogg", "1", True)
    assert crs.progress(store, first).hearing_passed and not crs.progress(store, first).passed
    # Without a microphone, passing hearing alone opens the next tone unit
    assert not crs.is_open(store, fourth, can_say=True)
    assert crs.is_open(store, fourth, can_say=False) and not crs.is_open(store, second, can_say=False)
    for right in (True, False, True, True, True, True):
        store.record_course(first.id, "say", "w", "w1", right)
    assert crs.progress(store, first).passed
    assert crs.is_open(store, fourth) and not crs.is_open(store, second)
    # Later misses must never re-lock a passed unit or later units
    for _ in range(10):
        store.record_course(first.id, "hear", "x.ogg", "2", False)
        store.record_course(first.id, "say", "w", "w1", False)
    assert crs.progress(store, first).hearing_passed
    assert crs.progress(store, first).saying_passed
    assert crs.progress(store, first).passed
    assert crs.is_open(store, fourth)


def test_a_tone_question_offers_all_five_tones_and_plays_its_own_half_the_time(store):
    write_clips(SINGLES)
    keys = {t: [c.key for c in crs.tone_choices(crs.Unit("tone", t))] for t in "14235"}
    assert keys == {t: ["1", "2", "3", "4", "5"] for t in "14235"}
    assert [c.name for c in crs.tone_choices(crs.Unit("tone", "4"))] == [
        "First tone", "Second tone", "Third tone", "Fourth tone", "Neutral tone"]
    store.learn(SHU1, store.study_day())  # begun: never played
    rng = random.Random(1)
    fourth = crs.Unit("tone", "4")
    answers = Counter()
    for _ in range(1000):
        q = crs.question(store, fourth, {}, rng=rng)
        answers[q.answer] += 1
        assert [c.key for c in q.choices] == ["1", "2", "3", "4", "5"]
        assert q.clip.word_id != SHU1 and q.clip.tone is not None
        assert q.clip.tone == int(q.answer)
    assert 0.44 < answers["4"] / 1000 < 0.56
    for other in ("1", "2", "3"):
        assert 0.11 < answers[other] / 1000 < 0.23
    # Filtering `avoid` before picking a distractor avoids repeating an exhausted tone's words
    avoid_tone3 = {"L5-0709", "L3-0472"}  # every Tone 3 word in SINGLES
    seen_non4 = {crs.question(store, fourth, {}, avoid=avoid_tone3, rng=random.Random(k)).clip.word_id
                 for k in range(100)}
    assert not (seen_non4 & avoid_tone3)


def test_the_neutral_unit_asks_about_the_second_syllable_with_distinct_full_tone_answers(store):
    neutral, full, unsure = [0.1, 0, 0, 0, 0.8], [0.9, 0, 0, 0, 0.02], [0.5, 0, 0, 0, 0.3]
    jiqiao = "L4-0363"  # 技巧 jìqiǎo (4+3)
    words = {**PAIRS, jiqiao: ("技巧", "jìqiǎo")}
    write_clips(words, tones={DONGXI: [neutral, neutral], BINGXIANG: [full, full], GAOFENG: [full, unsure],
                              GUANJI: [full, full], jiqiao: [full, full]})
    seen = Counter()
    for k in range(300):
        q = crs.question(store, crs.Unit("tone", "5"), {}, rng=random.Random(k))
        assert [c.key for c in q.choices] == ["1", "2", "3", "4", "5"]
        seen[(q.clip.word_id, q.answer)] += 1
    assert set(seen) == {(DONGXI, "5"), (BINGXIANG, "1"), (GUANJI, "1"), (jiqiao, "3")}  # 高峰 unsure, 明天 not judged
    # Saying clips for Tone 5 must only include verified neutral-second clips
    assert set(crs.say_clips(store, crs.Unit("tone", "5"))) == {DONGXI}
    write_clips({DONGXI: ("东西", "dōngxi")}, tones={DONGXI: [full, unsure]})
    assert crs.say_clips(store, crs.Unit("tone", "5")) == {}


def test_tone4_single_clips_require_falling_pitch_and_neutral_example_works(store):
    neutral = [0.1, 0, 0, 0, 0.8]
    words = {SHU1: ("书", "shū"), CHANG4: ("唱", "chàng"), "L5-0490": ("骂", "mà"), DONGXI: ("东西", "dōngxi")}
    write_clips(words, tones={DONGXI: [neutral, neutral]},
                pitch={SHU1: [[1.0] * 5], CHANG4: [[5.0, 3.5, 2.0, 0.5, -1.0]], "L5-0490": [[1.0] * 5]})
    seen = {crs.question(store, crs.Unit("tone", "4"), {}, rng=random.Random(k)).clip.word_id for k in range(100)}
    assert CHANG4 in seen and "L5-0490" not in seen  # flat fourth tone excluded
    # Picking Neutral wrongly on Tone 1–4 finds a real neutral-tone example
    ex = crs.example(crs.Unit("tone", "1"), "5", "cloned-A")
    assert ex is not None and ex.word_id == DONGXI


def test_sound_questions_drop_dead_distractors_and_fallback_when_unbegun_runs_dry(store):
    write_clips(SINGLES)
    unit = crs.Unit("initial", "sh")
    record = {("initial", "sh"): snd.Tally(tries=15, right=12, heard=Counter({"x": 3}))}
    q = crs.question(store, unit, record, rng=random.Random(0))
    # 's' is paired with 'sh' in notes but has no clip in SINGLES -> omitted from choices
    assert [c.key for c in q.choices] == ["sh", "x"]
    # Mark every sh word in SINGLES as begun so unbegun(store) runs dry for sh
    for wid, (_, pin) in SINGLES.items():
        if snd.has(pin, "initial", "sh"):
            store.learn(wid, store.study_day())
    q2 = crs.question(store, unit, record, rng=random.Random(0))
    assert q2 is not None and q2.answer in ("sh", "x")


def test_current_advances_without_mic_and_skips_units_with_no_clips(store):
    write_clips(SINGLES)
    first = crs.Unit("tone", "1")
    for _ in range(crs.HEAR_LAST):
        store.record_course(first.id, "hear", "x.ogg", "1", True)
    # Without mic: hearing passed on Tone 1 advances straight to Tone 4
    assert crs.current(store, can_say=False) == crs.Unit("tone", "4")
    # With mic, Tone 1 has no 2-syllable saying clips in SINGLES, so current() skips to open sound unit
    store.add_course_units(["initial:sh"])
    assert crs.current(store, can_say=True) == crs.Unit("initial", "sh")


def test_check_next_falls_back_to_avoid_when_only_one_word_has_an_untried_sound(store):
    write_clips({CHANG4: ("唱", "chàng")})
    record = {(kind, label): snd.Tally(tries=5, right=5) for kind in ("initial", "final") for label in snd.ORDER[kind]}
    del record[("initial", "ch")]
    clip, new = crs.check_next(store, record, avoid={CHANG4}, rng=random.Random(0))
    assert clip.word_id == CHANG4 and [u.id for u in new] == ["initial:ch"]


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
    assert crs.check_next(store, {**record, ("initial", "ch"): snd.Tally(crs.FAIL_TRIES, 1),
                                  ("final", "ang"): snd.Tally(crs.FAIL_TRIES, 3)}) is None


class TonedEar(Ear):
    """The made-up listening process, with how likely each tone was: the word's own surely,
    except in the words named in `wrong`."""

    def ask(self, samples, pinyin, word_id="", hanzi=""):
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

    log = (said_line("shū", "x", "v", False) * 3 + said_line("shú", "x", "v", False) * 2
           + said_line("shū", "sh", "u", True))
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
    win._enter()  # launches straight into the first unfinished unit's Hearing drill
    assert win.page == "course-hear" and win.course_unit.id == "tone:1"
    assert "Which tone do you hear?" in page_text(win)
    # Unit overview page is still directly reachable via render_unit / Notes pill, without a premature Saying choice
    win.render_unit(crs.Unit("tone", "1"))
    text = page_text(win)
    assert win.page == "unit" and win.course_unit.id == "tone:1"
    assert "THE FIVE TONES" in text and "THE FIRST TONE" in text and "HOW IT IS SAID" in text and "EXAMPLES" in text and "mother" in text
    assert footer(win) == ["Back to the course", "Start hearing  ⏎"]
    assert win.count.text() == "Lesson 1 of 7"  # five tones and two sounds (until 5 December 2026 "tone")

    for run in range(2):
        win._enter()  # ten questions on hearing
        for k in range(crs.RUN):
            assert win.page == "course-hear" and "Which tone do you hear?" in page_text(win)
            choices = [b.text() for b in win.scroll.widget().findChildren(QPushButton) if b.objectName() == "choice"]
            assert choices == ["1   First tone", "2   Second tone", "3   Third tone", "4   Fourth tone", "5   Neutral tone"]
            q = win.course_ask.question
            given = q.answer if k or run else ("2" if q.answer == "1" else "1")  # the very first one wrong
            win._pick_key(int(given))
            last = "Done  ⏎" if k == crs.RUN - 1 else "Next  ⏎"
            assert win.course_ask.given == given and footer(win)[-1] == last
            assert win.course_pitch.text().startswith("<img ")  # the pitch measured in the clip played
            win._enter()
        assert win.page == "unit" and win.count.text() == f"{crs.RUN - 1 + run} of {crs.RUN} right just now"
    assert crs.progress(store, crs.Unit("tone", "1")).hearing_passed
    assert footer(win)[-1] == "Start saying  ⏎"

    win._enter()  # six words to say: two syllables in the first tone (mic auto-starts on each word)
    ear.wrong = {GAOFENG}
    for _ in range(crs.SAY_RUN):
        assert win.page == "course-say" and win.drill.id in (BINGXIANG, GAOFENG, GUANJI)
        assert mic.listening and footer(win) == ["Stop", "Skip word"]
        mic.hear()
        settle(app)
        text = page_text(win)
        assert "This tone" in text and ("✗" in text) == (win.drill.id == GAOFENG)
        assert "Say again  ·  ⌫" in footer(win)
        win._enter()
    said = store.course_marks("tone:1", "say")
    assert len(said) == crs.SAY_RUN and sum(said) == crs.SAY_RUN - 2  # 高峰 came up twice of the three words
    assert win.page == "unit"
    assert store.db.execute("SELECT count(*) FROM course_tries WHERE unit='tone:1' AND part='hear'").fetchone()[0] == 20


def test_a_sound_units_page_says_what_is_said_in_its_place(app, tmp_path, monkeypatch):
    log = (said_line("shū", "x", "v", False) * 3 + said_line("shú", "x", "v", False) * 2
           + said_line("shū", "sh", "u", True))
    store, win, mic, ear = at_the_end(app, tmp_path, monkeypatch, [], log, speech=False)  # no speaking tests
    write_clips(SINGLES)
    win.show_course()
    win.render_unit(crs.Unit("initial", "sh"))
    text = page_text(win)
    notes = snd.notes()
    assert win.page == "unit" and "HOW IT IS SAID" in text and "SAID IN ITS PLACE" in text
    assert notes.sound("initial", "sh").made in text and notes.differ("sh", "x") in text
    assert "THE FIVE TONES" not in text
    win._key_h()
    assert win.page == "course-hear" and "Which sound do you hear?" in page_text(win)
    q = win.course_ask.question
    wrong = next(i for i, c in enumerate(q.choices) if c.key != q.answer)
    win._pick_key(wrong + 1)
    assert win.course_ask.given == q.choices[wrong].key
    assert store.course_marks("initial:sh", "hear") == [False]
    win.render_unit(crs.Unit("initial", "sh"))
    win.course_saying()  # the course can still run saying practice with a mic connected
    assert win.page == "course-say" and snd.has(win.drill.pinyin, "initial", "sh") and mic.listening
    ear.mishear = {win.drill.id: ("x", "v")}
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
    # Launches directly into the Hearing drill without stopping on an intermediate Hearing-vs-Saying choice hub
    assert win.page == "course-hear" and win.course_step and win.course_unit.id == "tone:1"
    assert footer(win) == ["Skip"]
    for _ in range(crs.RUN):
        assert win.page == "course-hear"
        win._pick_key(int(win.course_ask.question.answer))
        win._enter()
    assert win.page == "done" and not win.session.queue
    assert len(store.course_marks("tone:1", "hear")) == crs.RUN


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
    assert win.page == "course-hear" and win.course_step
    assert "Skip" in footer(win)
    win._stop_course_run()
    assert win.page == "done" and store.course_marks("tone:1", "hear") == []
