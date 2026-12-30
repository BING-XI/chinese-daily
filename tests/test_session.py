"""Simulated days against the real content database and a throwaway progress database."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from chinese_daily.memory import FIRST_HALF_LIFE, consolidation
from chinese_daily.paths import CONTENT_DB
from chinese_daily.session import Attempt, Session, Step
from chinese_daily.settings import Settings
from chinese_daily.store import Store

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")


class Clock:
    def __init__(self):
        # 10:00 local time on a fixed day
        self.t = datetime(2026, 11, 23, 10, 0).astimezone().astimezone(timezone.utc)

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def env(tmp_path):
    clock = Clock()
    store = Store(progress_path=tmp_path / "p.sqlite", clock=clock)
    return store, clock, Settings(new_per_day=3, sentences_per_day=3)


def run_day(session: Session, clock: Clock, right=lambda ref, n: True) -> dict[str, int]:
    """Go through the day; `right(word, nth_try_today)` decides each answer (a group of similar
    words' too). Tests that fill a gap or read a word learned today again are counted as
    "follow" and answered right."""
    seen = {"intro": 0, "test": 0, "similar": 0, "sentence": 0, "poem": 0, "follow": 0}
    tries: dict[str, int] = {}
    for _ in range(500):
        step = session.current()
        if step.kind == "done":
            return seen
        seen["follow" if step.follow else step.kind] += 1
        clock.advance(seconds=20)
        if step.kind == "intro":
            session.finish_intro()
        elif step.kind == "similar":
            session.finish_similar()
        elif step.follow:
            session.answer(True)
        elif step.kind == "test":
            n = tries[step.ref] = tries.get(step.ref, 0) + 1
            session.answer(right(step.ref, n))
        elif step.kind == "sentence":
            session.finish_sentence()
        elif step.kind == "poem":
            session.finish_poem()
    raise AssertionError("session never finished")


def test_first_day(env):
    store, clock, settings = env
    s = Session(store, settings)
    assert store.status(settings.new_per_day).left == 3
    seen = run_day(s, clock)
    assert seen["intro"] == 3
    assert seen["test"] == 6  # a new word is passed by getting it right twice in a row
    assert store.is_done(s.day)
    assert store.status(settings.new_per_day).left == 0
    assert store.streak(s.day) == 1
    assert Session(store, settings).current().kind == "done"
    for wid in store.passed_on(s.day):
        m = store.memory(wid)  # one day can't lift a word above 75%, and it is half gone tomorrow
        assert m.half_life == FIRST_HALF_LIFE and m.days == 1
        assert abs(m.score(s.day) - 0.75) < 1e-9
        assert abs(m.score(s.day + timedelta(days=1)) - 0.5) < 1e-9


def test_missed_word_comes_back_until_right_twice_in_a_row(env):
    """As before 3 December 2026, again since 6 December at their request: in between, a missed word
    came back once more and then left the round, to pass in a later one."""
    store, clock, settings = env
    settings.new_per_day = 1
    pattern = [False, True, False, True, True]
    seen = run_day(Session(store, settings), clock, right=lambda ref, n: pattern[n - 1])
    assert seen["test"] == 5
    (wid,) = store.passed_on(store.study_day())
    assert store.attempts(wid, store.study_day()) == pattern


def test_next_day_brings_yesterdays_words_and_one_new(env):
    store, clock, settings = env
    settings.new_per_day = 1
    run_day(Session(store, settings), clock)
    (first,) = store.passed_on(store.study_day())
    clock.advance(days=1)
    s = Session(store, settings)
    assert [(st.kind, st.ref) for st in s.queue if st.kind == "test"] == [("test", first)]
    assert s.new_left == 1
    seen = run_day(s, clock)
    assert seen["test"] == 1 + 2  # yesterday's word right first time, then the new word twice
    m = store.memory(first)
    assert m.half_life == 2 * FIRST_HALF_LIFE and m.days == 2
    assert m.score(s.day) == pytest.approx(0.8156, abs=1e-4)


def test_misses_while_learning_shorten_the_first_half_life(env):
    store, clock, settings = env
    settings.new_per_day = 1
    pattern = [0, 1, 1]
    run_day(Session(store, settings), clock, right=lambda ref, n: pattern[n - 1])
    (wid,) = store.passed_on(store.study_day())
    assert store.memory(wid).half_life == pytest.approx(FIRST_HALF_LIFE * 2 ** (2 / 3 - 1))


def test_a_word_kept_right_comes_back_less_often(env):
    store, clock, settings = env
    settings.new_per_day = 1
    start = store.study_day()
    run_day(Session(store, settings), clock)
    (wid,) = store.passed_on(start)
    settings.new_per_day = 0
    tested = []
    for day in range(1, 50):
        clock.advance(days=1)
        s = Session(store, settings)
        if any(st.ref == wid for st in s.queue):
            tested.append(day)
        run_day(s, clock)
    assert tested == [1, 3, 6, 13, 28]


def test_a_miss_cuts_the_half_life(env):
    store, clock, settings = env
    settings.new_per_day = 0
    day = store.study_day()
    wid = store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 1").fetchone()[0]
    store.learn(wid, day - timedelta(days=9), half_life=16, days=4)  # memory < 65%: due today
    s = Session(store, settings)
    assert [st.ref for st in s.queue] == [wid]
    seen = run_day(s, clock, right=lambda ref, n: n > 1)
    assert seen["test"] == 3  # missed, then right twice in a row
    m = store.memory(wid)
    assert 4 < m.half_life < 6 and 2 < m.days < 2.6 and m.last_day == day  # nearly as for a miss alone
    assert m.next_test() <= day + timedelta(days=2)


@pytest.mark.parametrize("pattern", [
    [0.5, 1, 1],  # 1.5 after two tries isn't enough
    [0.5, 0.5, 0.5, 0.5, 1],  # halves count, but the last try must be fully right
    [1, 0, 0.5, 1, 1],  # a miss starts the count again
])
def test_a_word_comes_back_until_it_passes_half_right_tries_counting_half(env, pattern):
    """As before 3 December 2026, again since 6 December at their request: in between, a word came
    back only once more after a try that wasn't right (RETRIES 1), and then left the round."""
    store, clock, settings = env
    settings.new_per_day = 1
    seen = run_day(Session(store, settings), clock, right=lambda ref, n: pattern[n - 1])
    assert seen["test"] == len(pattern)
    assert store.all_memory()[0].learned


def test_a_first_try_at_half_needs_two_more_and_barely_moves_the_half_life(env):
    store, clock, settings = env
    settings.new_per_day = 0
    day = store.study_day()
    wid = store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 1").fetchone()[0]
    store.learn(wid, day - timedelta(days=6), half_life=16)
    seen = run_day(Session(store, settings), clock, right=lambda ref, n: 0.5 if n == 1 else 1)
    assert seen["test"] == 3  # half, then right twice: one more than after a fully right first try
    assert 8 < store.memory(wid).half_life < 16  # gentle lapse, never inflates on a failed first try


def test_another_round_on_the_day_words_are_learned_counts_in_their_mean(env):
    store, clock, settings = env
    settings.new_per_day = 3
    s = Session(store, settings)
    run_day(s, clock)
    before = {m.word_id: m for m in store.all_memory()}
    assert s.next_round() == 3  # nothing due: the three words not due fill it
    assert not any(st.practice for st in s.queue)
    missed = s.queue[0].ref
    seen = run_day(s, clock, right=lambda ref, n: not (ref == missed and n == 1))
    assert seen["test"] == 3 + 2  # the missed word again, then right twice
    for wid, old in before.items():
        new = store.memory(wid)
        if wid == missed:  # 1, 1 in the lesson, then 0, 1, 1, and a 1 for each time it filled a gap
            scores = [score for score, _ in store.tries(wid, s.day)]
            mean = (len(scores) - 1) / len(scores)
            assert scores.count(0) == 1 and len(scores) >= 5
            assert new.days == pytest.approx(mean) and new.half_life == pytest.approx(FIRST_HALF_LIFE * 2 ** (mean - 1))
            assert new.last_day == s.day
        else:  # every try right
            assert new == old
    tries = store.attempts(missed, s.day)
    assert tries[tries.index(0):] == [0, 1, 1]  # after the miss, right twice, whatever came before
    assert store.first_tries(s.day) == (3, 3)  # the first round's tries were the day's first
    assert s.current().kind == "done" and store.is_done(s.day)


def test_restart_keeps_the_days_tries(env):
    store, clock, settings = env
    settings.new_per_day = 1
    s = Session(store, settings)
    wid = s.current().ref
    s.finish_intro()
    restarted = Session(store, settings)  # the app restarts before the first test
    step = restarted.current()
    assert step.ref == wid and step.first_test
    restarted.answer(False)
    again = Session(store, settings)
    assert not again.current().first_test
    again.answer(True)
    assert Session(store, settings).current().ref == wid  # one right isn't enough after a miss
    Session(store, settings).answer(True)
    assert store.memory(wid).last_day == store.study_day()


def test_new_word_is_tested_soon_after_its_intro(env):
    store, clock, settings = env
    settings.new_per_day = 5
    s = Session(store, settings)
    pages: list[tuple[str, str, bool]] = []
    while (step := s.current()).kind in ("intro", "test"):
        pages.append((step.kind, step.ref, step.first_test))
        s.finish_intro() if step.kind == "intro" else s.answer(True)
    kinds = "".join(k[0] for k, _, _ in pages)
    assert "iii" not in kinds  # never three new words in a row
    for n, (kind, ref, _) in enumerate(pages):
        if kind == "intro":
            test = next(m for m in range(n + 1, len(pages)) if pages[m][1] == ref)
            assert pages[test][2] and test - n <= 2  # first test after at most one other page


def test_catch_up_day_has_no_new_words(env):
    store, clock, settings = env
    day = store.study_day()
    for (wid,) in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 60").fetchall():
        store.learn(wid, day)
    clock.advance(days=30)
    s = Session(store, settings)
    assert s.catch_up
    assert not [st for st in s.queue if st.kind == "intro"]


def test_learn_more(env):
    store, clock, settings = env
    s = Session(store, settings)
    run_day(s, clock)
    completed = store._day_row(s.day)[0]
    assert completed is not None and store.streak(s.day) == 1
    s.learn_more(2)
    assert store.is_done(s.day) and store._day_row(s.day)[0] == completed and store.streak(s.day) == 1
    assert s.new_left == 2
    seen = run_day(s, clock)
    assert seen["sentence"] == 0 and seen["test"] == 4
    assert store.is_done(s.day) and store._day_row(s.day)[0] == completed


def test_sentences_use_only_known_words(env):
    store, clock, settings = env
    day = store.study_day()
    for (wid,) in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 80").fetchall():
        store.learn(wid, day)
    known = {m.word_id for m in store.all_memory()}
    sentences = store.choose_sentences(5, [])
    assert sentences
    for sent in sentences:
        for _text, word_id, _py, _gloss in sent.tokens:
            assert word_id is None or word_id in known


def test_poem_unlocks_at_three_quarters(env):
    store, clock, _settings = env
    target = set("床前明月光疑是地上霜举头望低思故乡")
    day = store.study_day()
    rows = store.db.execute("SELECT id, hanzi FROM c.words WHERE source='hsk' ORDER BY ord").fetchall()
    known: set[str] = set()
    for wid, hanzi in rows:
        if len(known & target) >= 0.75 * len(target):
            break
        if set(hanzi) & (target - known):
            store.learn(wid, day, days=2)  # passed on two days: counts as known
            known |= set(hanzi)
    poems = {p.id: p for p in store.new_poems(day)}
    assert "jing-ye-si" in poems
    unknown = {g[0] for g in poems["jing-ye-si"].glossed}
    assert unknown and not unknown & store.known_chars()
    store.mark_poem_shown("jing-ye-si")
    assert "jing-ye-si" not in {p.id for p in store.new_poems(day)}


def test_grammar_words_get_plain_meanings(env):
    from chinese_daily import meaning as mn

    store, _clock, _settings = env
    le = store.word("L1-0210")
    assert le.meanings == ["done; already", "now; any more"]
    assert le.examples[0] == ("我吃了。", "I've eaten.")
    for answer in ("done", "already", "past tense", "now", "completed action"):
        assert mn.check(le.answers(), answer), answer
    assert mn.check(store.word("L1-0227").answers(), "question")  # 吗
    assert mn.check(store.word("L1-0241").answers(), "plural")  # 们
    assert store.word("L1-0437").meanings  # 一点儿: an erhua variant takes 一点's meanings
    haiyou = store.word("L1-0134")  # 还有: two uses, and an answer added by an entry without text
    assert haiyou.meanings == ["there's still; there's more", "and; also; in addition"]
    assert mn.check(haiyou.answers(), "still have") and not mn.check(haiyou.answers(), "remain")
    youde = store.word("L1-0442")  # 有的 means "some"; "to exist" is 有
    assert youde.meanings == ["some (not all)"]
    for answer in ("some", "some people", "some of them", "some exist"):
        assert mn.check(youde.answers(), answer), answer
    assert not mn.check(youde.answers(), "to exist") and mn.check(store.word("L1-0441").answers(), "to exist")
    gan = store.word("L1-0113")  # 干 gàn means "to do"; "tree trunk" is 树干
    assert gan.meanings == ["to do", "to work (at a job)"] and mn.check(gan.answers(), "doing")
    assert store.char_readings("干")["gàn"][0] == "to do"  # the tone notes on 干, 干净 and 干杯
    for (wid,) in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 300"):
        w = store.word(wid)
        assert all(not mn.JARGON.search(m) for m in w.meanings), (w.hanzi, w.meanings)
        assert all(mn.check(w.answers(), mn.senses([m])[0]) for m in w.meanings if mn.senses([m])), w.hanzi


def test_a_meaning_of_one_of_a_words_characters_is_nearly_right(env):
    from chinese_daily import meaning as mn

    store, _clock, _settings = env
    youde = store.word("L1-0442")  # 有的
    parts = store.part_answers(youde)
    assert mn.grade(youde.answers(), "to exist", parts) == mn.NEARLY  # 有
    assert mn.grade(youde.answers(), "of", parts) == 0  # 的 is a particle
    assert mn.grade(youde.answers(), "some", parts) == 1
    assert store.part_answers(store.word("L1-0441")) == []  # 有 alone


NINE = ["L1-0067", "L1-0210", "L1-0380", "L1-0337", "L1-0271", "L1-0455", "L1-0034", "L1-0441", "L1-0354"]


def learned_session(env, word_ids, monkeypatch=None, size=None):
    from chinese_daily import session as session_module

    store, clock, _settings = env
    for wid in word_ids:
        store.learn(wid, store.study_day() - timedelta(days=3))  # due today
    if monkeypatch is not None and size is not None:
        monkeypatch.setattr(session_module.random, "randint", lambda a, b: min(b, size))
    return Session(store, Settings(new_per_day=0, sentences_per_day=0))


@pytest.mark.parametrize("learned, most", [(1, 1), (3, 1), (4, 2), (8, 2), (9, 3)])
def test_a_page_tests_at_most_the_square_root_of_the_words_learned(env, monkeypatch, learned, most):
    s = learned_session(env, NINE[:learned], monkeypatch, size=99)
    assert s.max_group() == most
    group = s.group()
    assert len(group) == most and len({st.ref for st in group}) == most
    assert all(a is b for a, b in zip(group, s.queue))
    assert s.group() is group  # the same page until it is answered


def test_group_sizes_vary_from_one_to_the_most(env):
    s = learned_session(env, NINE)
    sizes = {len(Session(s.store, s.settings).group()) for _ in range(200)}  # each lesson put on pages anew
    assert sizes == {1, 2, 3}


def test_a_group_stops_at_a_step_that_is_not_a_test(env, monkeypatch):
    from chinese_daily.session import Step

    s = learned_session(env, NINE, monkeypatch, size=3)
    s.queue = [Step("test", NINE[0]), Step("intro", NINE[1]), Step("test", NINE[2])]
    s._group = []
    assert [st.ref for st in s.group()] == [NINE[0]]


def test_words_missed_in_a_group_come_back_after_it(env, monkeypatch):
    from chinese_daily.session import WRONG_GAP, Attempt

    s = learned_session(env, NINE, monkeypatch, size=3)
    a, b, c = [st.ref for st in s.group()]
    outcomes = s.answer_group([Attempt(0), Attempt(1), Attempt(0.5)])
    assert [o.passed for o in outcomes] == [False, True, False]
    refs = [st.ref for st in s.queue if st.kind == "test" and st.direction != "similar"]  # 是, 在, 有 make a group
    assert b not in refs and len(refs) == 6 + 2
    # WRONG_GAP falls inside the next page of three put together when the lesson was built: after it
    assert refs.index(a) == 3 and refs.index(c) == 4
    store = env[0]
    assert [store.attempts(w, s.day) for w in (a, b, c)] == [[0.0], [1.0], [0.5]]


def test_a_day_of_groups_ends_with_every_word_passed(env, monkeypatch):
    from chinese_daily.session import Attempt

    s = learned_session(env, NINE, monkeypatch, size=3)
    tries: dict[str, int] = {}
    for _ in range(100):
        if s.current().kind == "similar":  # 是, 在 and 有 make a group of similar words
            s.finish_similar()
        group = s.group()
        if not group:
            break
        attempts = []
        for st in group:
            n = tries[st.ref] = tries.get(st.ref, 0) + 1
            attempts.append(Attempt(1 if n > 1 or st.ref != NINE[0] else 0))
        s.answer_group(attempts)
    assert s.current().kind == "done"
    assert all(not s.store.memory(w).due(s.day) for w in NINE)
    assert tries[NINE[0]] == 3  # missed, then right twice


# ---------------------------------------------------------------- reading and writing
WO, NI = "L1-0380", "L1-0271"  # 我, 你


def test_either_memory_brings_a_word_due(env):
    store, clock, _ = env
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))  # reading due
    store.learn(WO, day, direction="write")  # written today
    store.learn(NI, day - timedelta(days=3), half_life=30, days=5)  # well read
    assert store.due(day, writing=True) == [(WO, "read"), (NI, "write")]  # 你 has never been written
    assert store.due(day) == [(WO, "read")]  # without a pen display, writing doesn't count


def test_a_new_word_is_read_until_it_is_passed_and_then_written(env):
    store, clock, settings = env
    s = Session(store, settings, writing=True)
    tests: dict[str, list[str]] = {}
    while (step := s.current()).kind != "done":
        if step.kind == "intro":
            s.finish_intro()
        elif step.kind == "similar":
            s.finish_similar()
        elif step.kind == "sentence":
            s.finish_sentence()
        elif step.kind == "poem":
            s.finish_poem()
        else:
            if not step.follow:
                tests.setdefault(step.ref, []).append(step.direction)
            s.answer(1)
    learned = store.passed_on(s.day)
    assert len(learned) == 3 and all(store.writable(w) for w in learned)
    for wid in learned:
        # read right twice (passed: a word is written only once its reading is), then written
        # right twice (passed). Until 2026-12-04 the session had it written after its first
        # reading, and the window gave that writing test as a reading test.
        assert tests[wid] == ["read", "read", "write", "write"]
        assert store.memory(wid, "write").learned
    clock.advance(days=1)
    tomorrow = store.study_day()
    assert {w for w, d in store.due(tomorrow, writing=True) if d == "write"} == set(learned)


def test_a_word_due_both_ways_is_written_first_and_read_once_written(env):
    store, clock, _ = env
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3))
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    assert [(st.ref, st.direction) for st in s.queue] == [(WO, "write")] and WO in s.held
    assert s.words_left == 1
    s.answer(0)  # not written
    assert s.current().direction == "write" and WO in s.held
    s.answer(1)
    s.answer(1)  # two right writes pass a word not yet learned in writing
    assert s.current().direction == "read" and not s.held
    s.answer(1)
    assert s.current().kind != "test"


def test_each_direction_moves_only_its_own_memory(env):
    store, clock, _ = env
    day = store.study_day()
    store.learn(WO, day - timedelta(days=5), half_life=8, days=3)
    store.learn(WO, day - timedelta(days=5), half_life=8, days=3, direction="write")
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    s.answer(0)  # a writing miss
    write, read = store.memory(WO, "write"), store.memory(WO)
    assert write.half_life == 2 and read.half_life == 8
    assert store.attempts(WO, day, direction="write") == [0.0] and store.attempts(WO, day) == []



def due_by_score(store, n):
    """n words due for reading, the first the most forgotten."""
    day = store.study_day()
    ids = hsk_ids(store, n)
    for back, wid in enumerate(reversed(ids)):
        store.learn(wid, day - timedelta(days=3 + back))
    return ids


def test_the_day_s_round_tests_the_words_a_day_most_forgotten_first_and_the_rest_wait(env):
    store, clock, _ = env
    day = store.study_day()
    ids = due_by_score(store, 5)
    settings = Settings(new_per_day=0, sentences_per_day=0, words_per_day=3)
    s = Session(store, settings)
    assert {st.ref for st in s.queue if st.kind == "test"} == set(ids[:3])
    assert store.status(0, goal=3).due == 3 and not store.status(0, goal=3).done
    run_day(s, clock)
    assert store.is_done(day) and store.status(0, goal=3).done and store.streak(day) == 1
    assert sorted(store.due_ids(day)) == sorted(ids[3:])  # they wait for another round
    s = Session(store, settings)  # opened again later that day
    assert not s.queue
    assert s.next_round() == 3  # the two due, and one not due
    assert set(ids[3:]) < {st.ref for st in s.queue if st.kind == "test"}
    assert not any(st.practice for st in s.queue)


def test_the_day_s_round_comes_back_three_hours_after_it_is_finished_while_words_due_are_left(env):
    """Their request of 2026-12-15: until then a round once finished finished the day, and the due
    words it had no room for waited for the next day. A round that comes back counts only the words
    tested since it did, and has no sentences, poems or course's lesson, which come in the first."""
    from chinese_daily.store import ROUND_GAP

    store, clock, _ = env
    day = store.study_day()
    ids = due_by_score(store, 7)
    settings = Settings(new_per_day=0, sentences_per_day=3, words_per_day=3)
    tested: list[str] = []
    rounds = 0
    while store.due_ids(day):
        status = store.status(0, goal=3)
        s = Session(store, settings)
        words = {st.ref for st in s.queue if st.kind == "test" and st.direction != "similar"}
        groups = {st.ref for st in s.queue if st.kind == "similar"}  # each counts as a word
        assert status.waiting and not status.done and 0 < len(words | groups) == status.due + status.similar <= 3
        assert words <= set(ids) and not words & set(tested)
        tested += words
        seen = run_day(s, clock)
        assert (seen["sentence"] > 0) == (rounds == 0)  # the sentences come in the first round only
        assert store.is_done(day) and store.streak(day) == 1
        clock.advance(seconds=ROUND_GAP.total_seconds() - 60)
        assert store.is_done(day) and not Session(store, settings).queue  # not back yet
        clock.advance(seconds=60)
        rounds += 1
    assert rounds >= 3 and sorted(tested) == sorted(ids)
    status = store.status(0, goal=3)
    assert not store.is_done(day) and not status.waiting and status.done  # nothing left to come back with
    assert not Session(store, settings).queue
    assert store.study_day() == day


def test_a_day_s_round_left_half_done_goes_on_where_it_was(env):
    store, clock, _ = env
    ids = due_by_score(store, 6)
    settings = Settings(new_per_day=0, sentences_per_day=0, words_per_day=4)
    s = Session(store, settings)
    words = {st.ref for st in s.queue if st.kind == "test" and st.direction != "similar"}
    groups = {st.ref for st in s.queue if st.kind == "similar"}  # each counts as a word
    assert len(words | groups) == 4 and words <= set(ids)
    answered = [s.queue[0].ref]
    s.answer(1)
    answered.append(s.queue[0].ref)
    s.answer(1)
    s = Session(store, settings)  # the app started again
    assert {st.ref for st in s.queue if st.kind == "test" and st.direction != "similar"} == words - set(answered)
    assert {st.ref for st in s.queue if st.kind == "similar"} == groups
    assert set(answered) <= s.words_today and s.progress > 0  # the words done count in its progress

def test_a_word_not_due_filling_a_round_is_tested_one_way_the_weaker_more_often(env):
    from collections import Counter

    store, clock, _ = env
    day = store.study_day()
    for wid, (read, write) in {WO: (60, 16), NI: (16, 60)}.items():  # WO's writing is the weaker, NI's reading
        store.learn(wid, day - timedelta(days=1), half_life=read, days=3)
        store.learn(wid, day - timedelta(days=1), half_life=write, days=3, direction="write")
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    assert not s.queue  # nothing due
    ways = Counter()
    for _ in range(1000):
        s.next_round()
        assert sorted(st.ref for st in s.queue) == sorted([WO, NI])
        ways.update((st.ref, st.direction) for st in s.queue)
    assert ways[WO, "write"] > ways[WO, "read"] > 0 and ways[NI, "read"] > ways[NI, "write"] > 0


def hsk_ids(store, n):
    return [r[0] for r in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT ?", (n,))]


def word_id(store, hanzi):
    return store.db.execute("SELECT id FROM c.words WHERE hanzi=? ORDER BY ord", (hanzi,)).fetchone()[0]


def test_a_well_learned_word_is_written_from_its_pinyin_or_its_meaning(env):
    store, clock, _ = env
    day = store.study_day()
    for direction in ("read", "write"):
        store.learn(WO, day - timedelta(days=20), half_life=8, days=6, direction=direction)  # well learned, due
        store.learn(NI, day - timedelta(days=20), half_life=8, days=3, direction=direction)  # not well learned
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    prompts = {st.ref: st.prompt for st in s.queue if st.direction == "write"}
    assert prompts[WO] in ("pinyin", "meaning") and prompts[NI] == "both"
    first = s.queue[0]
    s.answer(0)  # a miss brings the test back the same way
    again = next(st for st in s.queue if st.ref == first.ref and st.direction == "write")
    assert again.prompt == first.prompt


@pytest.mark.parametrize("tested, never", [({"test_pinyin": False}, "meaning"), ({"test_meaning": False}, "pinyin")])
def test_a_word_is_written_from_its_meaning_only_with_pinyin_tested_and_from_its_pinyin_only_with_meanings(
        env, tested, never):
    """Written from the meaning alone, a word asks for its pinyin besides; from the pinyin alone, for its meaning."""
    store, clock, _ = env
    for direction in ("read", "write"):
        store.learn(WO, store.study_day() - timedelta(days=20), half_life=8, days=6, direction=direction)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0, **tested), writing=True)
    assert {s._prompt(WO) for _ in range(30)} == {"pinyin", "meaning"} - {never}


def test_a_word_is_shown_by_its_pinyin_or_meaning_only_when_no_other_word_begun_fits(env):
    store, clock, _ = env
    day = store.study_day()
    ta, ta_she, nin = word_id(store, "他"), word_id(store, "她"), word_id(store, "您")
    for wid in (WO, NI, ta):
        store.learn(wid, day)
    assert store.clear_from(ta, "pinyin") and store.clear_from(NI, "meaning")
    store.learn(ta_she, day)
    store.learn(nin, day)
    assert not store.clear_from(ta, "pinyin") and store.clear_from(ta, "meaning")  # tā: 他 or 她
    assert not store.clear_from(NI, "meaning") and store.clear_from(NI, "pinyin")  # you: 你 or 您


def test_words_not_due_filling_a_round_are_weak_ones_more_often_and_a_few_well_learned_ones(env):
    from collections import Counter

    from chinese_daily.session import WELL_WRITTEN

    store, clock, _ = env
    day = store.study_day()
    ids = hsk_ids(store, 20)
    well, weak = ids[:6], ids[6:]
    for wid in well:
        for direction in ("read", "write"):
            store.learn(wid, day - timedelta(days=1), half_life=60, days=6, direction=direction)
    for n, wid in enumerate(weak):  # none of them due
        store.learn(wid, day - timedelta(days=1), half_life=16 + n, days=3)
        store.learn(wid, day - timedelta(days=1), half_life=16 + n, days=3, direction="write")
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0, words_per_day=10), writing=True)
    drawn = Counter()
    for _ in range(300):
        assert s.next_round() + s.similar_left == 10  # a group of similar words counts as a word
        shown = [st for st in s.queue if st.direction == "write" and st.prompt != "both"]
        # a well-learned word drawn besides is written from one of them too
        assert len(shown) >= WELL_WRITTEN and all(st.ref in well and st.direction == "write" for st in shown)
        drawn.update(st.ref for st in s.queue)
    weakest, least_weak = weak[:7], weak[7:]  # the shortest half-lives first
    assert sum(drawn[w] for w in weakest) > sum(drawn[w] for w in least_weak) and min(drawn[w] for w in weak) > 0


def test_memories_are_rebuilt_from_the_logged_tries(env, tmp_path):
    """Scores made under earlier rules are worked out again from every logged try; a reading
    memory with no tries logged is kept."""
    store, clock, settings = env
    s = Session(store, settings, writing=True)
    run_day(s, clock, right=lambda ref, n: n > 1)
    clock.advance(days=1)
    run_day(Session(store, settings, writing=True), clock)
    made = {(m.word_id, d): m for d in ("read", "write") for m in store.all_memory(d)}
    store.db.execute("UPDATE memory SET half_life=99, days=9")
    store.db.execute("UPDATE writing SET half_life=99, days=9")
    (old,) = store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 1 OFFSET 100").fetchone()
    store.learn(old, s.day - timedelta(days=30), half_life=50, days=7)  # from before tries were logged
    store.db.execute("PRAGMA user_version = 0")
    store.db.commit()
    store = Store(progress_path=tmp_path / "p.sqlite", clock=clock)
    from chinese_daily.store import MEMORY_RULES

    assert store.db.execute("PRAGMA user_version").fetchone()[0] == MEMORY_RULES
    for (wid, d), m in made.items():
        assert store.memory(wid, d) == m, (wid, d)
    assert store.memory(old).half_life == 50 and store.memory(old).days == 7


def hanzi(store, ids):
    return [store.word(i).hanzi for i in ids]


def test_a_combined_word_of_characters_learned_comes_after_each_one_character_word(env):
    store, _clock, _settings = env
    day = store.study_day()
    first = [wid for (wid,) in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 25")]
    for wid in first:
        store.learn(wid, day)  # 的 了 我 … 们 我们 要 … 到: the last one a single character
    learned = set("".join(hanzi(store, first)))
    picks = hanzi(store, store.next_new(10))
    assert picks[:6] == ["他们", "上", "你们", "来", "有的", "很"]  # not 来到: 来 isn't learned yet
    for before, word in zip(["到"] + picks, picks):
        assert (len(word) > 1) == (len(before) == 1)  # every other one, since there are enough
        assert len(word) == 1 or set(word) <= learned


def test_characters_introduced_but_not_yet_passed_make_no_combined_word(env):
    store, _clock, _settings = env
    day = store.study_day()
    for (wid,) in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 25"):
        store.introduce(wid, day)
    assert hanzi(store, store.next_new(2)) == ["上", "来"]  # in course order: no 他们 yet


def test_a_combined_word_comes_from_at_most_one_level_beyond_the_course(env):
    store, _clock, _settings = env
    day = store.study_day()
    first = store.next_new(1)
    assert hanzi(store, first) == ["的"]
    for ch in "是就":
        (wid,) = store.db.execute("SELECT id FROM c.words WHERE hanzi=? AND source='hsk'", (ch,)).fetchone()
        store.learn(wid, day)
    assert store.db.execute("SELECT level FROM c.words WHERE hanzi='就是'").fetchone()[0] == 3
    assert store.next_new(1) == first  # not 就是, since the course is still at level 1


def test_introducing_the_words_picked_leaves_the_rest_of_the_picks_as_they_were(env):
    store, _clock, _settings = env
    day = store.study_day()
    picks = store.next_new(12)
    for k, wid in enumerate(picks):
        assert store.next_new(12 - k) == picks[k:]
        store.introduce(wid, day)


def test_a_word_tested_often_today_makes_way_for_others_filling_a_round(env):
    """Words scoring alike are drawn alike, less often the more they were tried today, but each
    comes up now and then."""
    from collections import Counter

    store, clock, _ = env
    day = store.study_day()
    ids = hsk_ids(store, 20)
    for wid in ids:  # not due
        store.learn(wid, day - timedelta(days=1), half_life=16, days=3)
        store.record_attempt(wid, day, 1.0)
    often = ids[:10]
    for wid in often:
        for _ in range(4):
            store.record_attempt(wid, day, 1.0, practice=True)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0, words_per_day=10))
    drawn = Counter()
    for _ in range(300):
        assert s.next_round() + s.similar_left == 10  # a group of similar words counts as a word
        drawn.update(st.ref for st in s.queue)
    assert min(drawn[w] for w in ids[10:]) > max(drawn[w] for w in often) and min(drawn[w] for w in often) > 0


def test_a_draw_comes_first_in_proportion_to_its_weight():
    from collections import Counter

    from chinese_daily.session import draw

    firsts = Counter()
    for _ in range(4000):
        order = draw({"a": 3, "b": 1, "c": 0})
        assert order[-1] == "c"
        firsts[order[0]] += 1
    assert 0.7 < firsts["a"] / 4000 < 0.8 and firsts["c"] == 0


def test_a_test_that_would_come_straight_back_waits_behind_the_sentences(env):
    store, clock, settings = env
    day = store.study_day()
    for (wid,) in store.db.execute("SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT 80").fetchall():
        store.learn(wid, day - timedelta(days=1), half_life=30, days=4)  # sentences can be read; nothing is due
    store.similar_groups = lambda: []  # no groups of similar words either, nor of characters read alike
    settings.new_per_day = 1
    s = Session(store, settings)
    assert [st.kind for st in s.queue] == ["intro"]
    s.finish_intro()
    assert s.current().kind == "test"
    s.answer(1.0)  # right, but a new word needs two
    kinds = [st.kind for st in s.queue]
    assert kinds[0] == "sentence" and kinds.index("test") >= 2


# ------------------------------------------------------------ words made of characters written well
TA, MEN, TAMEN = "L1-0354", "L1-0241", "L1-0355"  # 他, 们, 他们


def write_both(store, wid, on, half_life, days):
    store.learn(wid, on, half_life=half_life, days=days)
    store.learn(wid, on, half_life=half_life, days=days, direction="write")


def test_a_word_of_characters_written_well_starts_its_writing_from_theirs(env):
    store, clock, _ = env
    day = store.study_day()
    write_both(store, TA, day - timedelta(days=1), 20, 4)  # written well, not due
    write_both(store, MEN, day - timedelta(days=1), 10, 4)  # written well, not due, the weaker
    store.learn(TAMEN, day)  # read today; never written
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    assert [(st.ref, st.direction) for st in s.queue] == [(TAMEN, "write")]
    assert s.answer(1).passed  # one right try passes it, as for a word written before
    mem, men = store.memory(TAMEN, "write"), store.memory(MEN, "write")
    assert mem.start.half_life == men.half_life == 10 and mem.start.days == 4  # 们's memory, reviewed
    assert mem.half_life > 10 and mem.days > 4 and mem.last_day == day
    assert s.current().kind != "test"


def test_a_word_with_a_character_not_written_well_is_learned_in_writing_as_usual(env):
    store, clock, _ = env
    day = store.study_day()
    write_both(store, TA, day - timedelta(days=1), 20, 4)
    store.learn(MEN, day - timedelta(days=1), half_life=20, days=4)
    store.learn(MEN, day, half_life=10, days=1, direction="write")  # one right day: not yet written well
    store.learn(TAMEN, day)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    assert not s.answer(1).passed  # a word not yet written needs two right tries
    assert s.answer(1).passed
    assert store.memory(TAMEN, "write").half_life == FIRST_HALF_LIFE


def test_a_character_written_right_in_a_longer_word_counts_for_the_word_of_it_alone(env):
    from chinese_daily.session import Attempt

    store, clock, _ = env
    day = store.study_day()
    for wid in (TA, MEN, TAMEN):
        store.learn(wid, day - timedelta(days=1), half_life=30, days=5)  # read well
        store.learn(wid, day - timedelta(days=3), half_life=2, days=3, direction="write")  # writing due
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    order = [st.ref for st in s.queue]
    assert order[0] == TAMEN and set(order[1:]) == {TA, MEN}  # the longer word is written first
    s.answer_group([Attempt(1.0, chars=(("他", 0.95), ("们", 0.6)))])
    assert [st.ref for st in s.queue] == [MEN]  # 他 was written right in 他们; 们 wasn't
    assert store.tries(TA, day, "write") == [(0.95, True)] and store.tries(MEN, day, "write") == []
    assert store.db.execute("SELECT via FROM attempts WHERE word_id=?", (TA,)).fetchone()[0] == TAMEN
    assert store.memory(TA, "write").last_day == day and store.memory(TA, "write").half_life > 2
    assert {w for w, d in store.due(day, writing=True)} == {MEN}  # 他 stays done in a later sitting


def test_each_characters_own_score_is_recorded_with_a_writing_try(env):
    import json

    from chinese_daily.session import Attempt

    store, clock, _ = env
    day = store.study_day()
    for wid in (TA, MEN, TAMEN):
        store.learn(wid, day - timedelta(days=1), half_life=30, days=5)
        store.learn(wid, day - timedelta(days=3), half_life=2, days=3, direction="write")
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    s.answer_group([Attempt(0.78, chars=(("他", 0.95), ("们", 0.6)))])  # 他们: 们 is the one that failed
    word, kept = store.db.execute("SELECT word_id, chars FROM attempts WHERE via IS NULL AND direction='write'").fetchone()
    assert word == TAMEN and json.loads(kept) == [["他", 0.95], ["们", 0.6]]
    assert store.character_scores("们") == [(day, TAMEN, 0.6)] and store.character_scores("他") == [(day, TAMEN, 0.95)]
    assert store.character_scores("好") == []
    # 他's credit as a word of its own carries no characters, and neither does a reading try
    assert store.db.execute("SELECT chars FROM attempts WHERE via IS NOT NULL").fetchall() == [(None,)]
    assert s.current().ref == MEN
    s.answer_group([Attempt(0.9, chars=(("们", 0.9),))])
    assert store.character_scores("们") == [(day, MEN, 0.9), (day, TAMEN, 0.6)]  # the latest first
    store.record_attempt(TA, day, 1.0, pinyin="ta1")
    assert store.db.execute("SELECT chars FROM attempts WHERE direction='read'").fetchall() == [(None,)]


def test_a_progress_file_from_before_gets_the_column_for_the_characters(tmp_path):
    import sqlite3

    path = tmp_path / "old.sqlite"
    store = Store(progress_path=path)
    store.db.execute("ALTER TABLE attempts DROP COLUMN chars")  # as it was before 2026-12-01
    store.record_written("他", store.study_day())
    store.db.close()
    again = Store(progress_path=path)
    assert "chars" in {r[1] for r in again.db.execute("PRAGMA table_info(attempts)")}
    again.record_attempt(TAMEN, again.study_day(), 0.8, direction="write", chars=(("他", 1.0), ("们", 0.5)))
    assert again.character_scores("们") == [(again.study_day(), TAMEN, 0.5)]
    assert sqlite3.connect(path).execute("SELECT count(*) FROM written").fetchone() == (1,)


def test_a_word_being_learned_written_right_in_a_longer_word_is_read_in_its_turn(env):
    from chinese_daily.session import Attempt, Step

    store, clock, _ = env
    day = store.study_day()
    store.learn(TA, day - timedelta(days=1), direction="write")  # written yesterday, never passed by reading
    store.learn(TAMEN, day - timedelta(days=1), half_life=30, days=5)
    store.learn(TAMEN, day - timedelta(days=3), half_life=2, days=3, direction="write")
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    s.queue = [Step("test", TAMEN, direction="write"), Step("test", TA, direction="write")]
    s.answer_group([Attempt(1.0, chars=(("他", 1.0), ("们", 1.0)))])
    assert store.memory(TA, "write").last_day == day  # its writing passed in 他们
    assert [(st.ref, st.direction) for st in s.queue] == [(TA, "read")]


def test_a_word_of_one_character_held_for_its_writing_is_read_once_credited(env):
    from chinese_daily.session import Attempt

    store, clock, _ = env
    day = store.study_day()
    store.learn(TA, day - timedelta(days=3), half_life=2, days=3)  # due both ways
    store.learn(TA, day - timedelta(days=3), half_life=2, days=3, direction="write")
    write_both(store, TAMEN, day - timedelta(days=3), 2, 3)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    assert [(st.ref, st.direction) for st in s.queue] == [(TAMEN, "write"), (TA, "write")]
    s.answer_group([Attempt(1.0, chars=(("他", 1.0), ("们", 1.0)))])
    assert [(st.ref, st.direction) for st in s.queue] == [(TAMEN, "read"), (TA, "read")]


def test_a_page_stops_before_a_word_sharing_a_character_with_a_longer_word_on_it(env, monkeypatch):
    from chinese_daily import session as session_module

    store, clock, _ = env
    day = store.study_day()
    for wid in (TAMEN, TA, WO, NI):
        store.learn(wid, day - timedelta(days=1), half_life=30, days=5)
        store.learn(wid, day - timedelta(days=3), half_life=2, days=3, direction="write")
    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    s.queue = sorted((replace(st, page=None) for st in s.queue), key=lambda st: [TAMEN, TA, WO, NI].index(st.ref))
    assert [st.ref for st in s.group()] == [TAMEN]
    s.queue.sort(key=lambda st: [WO, TA, NI, TAMEN].index(st.ref))
    s._group = []
    assert [st.ref for st in s.group()] == [WO, TA]  # max_group is 2 with four words learned


def test_a_writing_page_takes_three_characters_at_most_and_a_longer_word_alone(env, monkeypatch):
    from chinese_daily import session as session_module

    store, clock, _ = env
    day = store.study_day()
    shenme, sorry = "L1-0328", "L2-0036"  # 什么, 不好意思
    de, le, zai, you, zhe = "L1-0067", "L1-0210", "L1-0455", "L1-0441", "L1-0464"  # 的 了 在 有 这
    words = [shenme, sorry, WO, NI, de, le, zai, you, zhe]  # nine learned: three words a page at most
    for wid in words:
        store.learn(wid, day - timedelta(days=1), half_life=30, days=5)
        store.learn(wid, day - timedelta(days=3), half_life=2, days=3, direction="write")
    monkeypatch.setattr(session_module.random, "randint", lambda a, b: b)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    writes = [st for st in s.queue if st.direction == "write"]
    pages: dict[int, list[str]] = {}
    for st in writes:  # the pages put together when the lesson was built
        pages.setdefault(st.page, []).append(store.hanzi(st.ref))
    assert {st.ref for st in writes} == set(words) and any(len(p) > 1 for p in pages.values())
    assert all(len(p) == 1 or sum(map(len, p)) <= session_module.PAD_CHARS == 3 for p in pages.values())

    def page(*first):  # the page made of the writing tests with these words first
        s.queue = sorted((replace(st, page=None) for st in writes),
                         key=lambda st: first.index(st.ref) if st.ref in first else len(first))
        s._group = []
        return [st.ref for st in s.group()]

    assert page(shenme, NI, de) == [shenme, NI]  # 什么 and 你 fill the pad
    assert page(NI, shenme, de) == [NI, shenme]
    assert page(NI, de, le, WO) == [NI, de, le]
    assert page(NI, de, shenme) == [NI, de]  # 什么 would make four
    assert page(sorry, NI) == [sorry]  # four characters: alone
    assert page(NI, sorry) == [NI]



def test_a_lesson_with_words_due_for_writing_and_others_for_reading_takes_turns(env, monkeypatch):
    from chinese_daily import session as session_module

    store, clock, _ = env
    day = store.study_day()
    for wid in (WO, NI, TA):  # due for writing only
        store.learn(wid, day - timedelta(days=1), half_life=30, days=5)
        store.learn(wid, day - timedelta(days=3), half_life=2, days=3, direction="write")
    for wid in ("L1-0067", "L1-0210", "L1-0455"):  # due for reading only
        store.learn(wid, day - timedelta(days=3))
        store.learn(wid, day, direction="write")
    monkeypatch.setattr(session_module.random, "randint", lambda a, b: a)  # a test to a page
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    assert [st.direction for st in s.queue if st.kind == "test"] == ["write", "read"] * 3


def test_a_lesson_s_pages_take_turns_and_a_word_is_said_after_it_is_written_and_read(env, monkeypatch):
    from chinese_daily.session import Step

    s = learned_session(env, NINE, monkeypatch, size=99)  # pages as full as they get: three tests
    written = [WO, NI, TA]
    read = [w for w in NINE if w not in written]
    steps = ([Step("test", w, direction="write") for w in written] + [Step("test", w, direction="read") for w in read]
             + [Step("test", w, direction="speak") for w in (read[0], WO)])
    out = s._alternate(steps)
    pages = [[st for st in out if st.page == p] for p in dict.fromkeys(st.page for st in out)]
    assert [(page[0].direction, [st.ref for st in page]) for page in pages] == [
        ("write", written), ("read", read[:3]), ("speak", [read[0], WO]), ("read", read[3:])]


def test_reading_tests_let_out_by_a_written_word_go_between_pages_of_other_kinds(env):
    from chinese_daily.session import Step

    s = learned_session(env, NINE)
    pages = [("write", 10), ("read", 11), ("read", 11), ("write", 12), ("write", 13), ("read", 14)]
    s.queue = [Step("test", w, direction=d, page=p) for w, (d, p) in zip(NINE, pages)]
    s._release([Step("test", NINE[6]), Step("test", NINE[7])])
    assert [st.ref for st in s.queue] == NINE[:4] + NINE[6:8] + NINE[4:6]  # between the two writing pages
    assert s.queue[4].page == s.queue[5].page and s.queue[4].page not in (12, 13)
    s.queue = [Step("test", w, direction=d, page=p) for w, d, p in zip(NINE, ["write", "read"] * 2, range(4))]
    s._release([Step("test", NINE[8])])
    assert s.queue[-1].ref == NINE[8]  # no such place: at the end

def test_words_filling_a_round_write_a_character_alone_only_without_a_longer_word_with_it(env):
    store, clock, _ = env
    day = store.study_day()
    long_ago = day - timedelta(days=1)  # nothing due
    store.learn(TAMEN, long_ago, half_life=60, days=6)
    store.learn(TAMEN, long_ago, half_life=30, days=3, direction="write")
    store.learn(TA, long_ago, half_life=60, days=6)
    store.learn(TA, long_ago, half_life=16, days=3, direction="write")  # the weakest: written
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    together = 0
    for _ in range(100):
        s.next_round()
        tests = {(st.ref, st.direction) for st in s.queue}
        assert {ref for ref, _ in tests} == {TAMEN, TA}  # nothing else left
        together += tests >= {(TAMEN, "write"), (TA, "write")}
    assert together
    for wid in hsk_ids(store, 40):
        if wid not in (TA, MEN) and len(store.hanzi(wid)) == 1:
            write_both(store, wid, long_ago, 16, 3)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0, words_per_day=10), writing=True)
    rounds = 0
    for _ in range(100):
        s.next_round()
        tests = {(st.ref, st.direction) for st in s.queue}
        if (TAMEN, "write") in tests:
            rounds += 1
            assert (TA, "write") not in tests
    assert rounds


def test_rebuilt_memories_start_a_word_from_its_characters_too(env, tmp_path):
    store, clock, _ = env
    day = store.study_day()
    for wid in (TA, MEN):
        store.introduce(wid, day - timedelta(days=3))
        for back in (3, 3, 2, 1):  # learned in writing three days ago, right on each day since
            store.record_attempt(wid, day - timedelta(days=back), 1.0, direction="write")
    store.learn(TAMEN, day)
    store.db.execute("PRAGMA user_version = 0")
    store = Store(progress_path=tmp_path / "p.sqlite", clock=clock)  # rebuilt from the tries
    assert store.memory(MEN, "write").consolidation >= 0.8
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    assert s.answer(1).passed
    made = store.memory(TAMEN, "write")
    store.db.execute("PRAGMA user_version = 0")
    store = Store(progress_path=tmp_path / "p.sqlite", clock=clock)
    assert store.memory(TAMEN, "write") == made


def test_a_wayland_display_without_a_socket_gives_way_to_one_that_has_one(tmp_path):
    from chinese_daily.app import wayland_display

    env = {"XDG_RUNTIME_DIR": str(tmp_path), "XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-1"}
    assert wayland_display(env) is None  # no socket at all: nothing better to offer
    (tmp_path / "wayland-0").touch()
    (tmp_path / "wayland-0.lock").touch()
    assert wayland_display(env) == "wayland-0"
    assert wayland_display({**env, "WAYLAND_DISPLAY": "wayland-0"}) is None  # it exists
    assert wayland_display({**env, "XDG_SESSION_TYPE": "x11"}) is None
    assert wayland_display({**env, "QT_QPA_PLATFORM": "offscreen"}) is None


def test_read_instead_releases_held_reading_step(env):
    store, clock, _ = env
    day = store.study_day()
    past = day - timedelta(days=5)
    store.learn(TA, past)
    store.learn(TA, past, direction="write")
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    assert TA in s.held and s.queue[0].direction == "write"
    page = s.read_instead()
    assert len(page) == 1
    s.answer_group([Attempt(1.0, direction="read")])
    assert TA not in s.held and s.words_left == 0


def test_regrade_handles_held_turns_similar_and_follow_retries(env):
    store, clock, _ = env
    day = store.study_day()
    past = day - timedelta(days=5)
    # 1. Regrading a failed writing test releases self.held[wid] and removes the write retry
    store.learn(TA, past)
    store.learn(TA, past, direction="write")
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    step = s.group()[0]
    s.answer_group([Attempt(0.0)])
    assert TA in s.held and any(st.ref == TA and st.direction == "write" for st in s.queue)
    attempt_id = store.db.execute("SELECT max(id) FROM attempts WHERE word_id=?", (TA,)).fetchone()[0]
    out = s.regrade(step, attempt_id, "write", 1.0, 1.0, True)
    assert out.passed and TA not in s.held
    assert not any(st.ref == TA and st.direction == "write" for st in s.queue)
    assert any(st.ref == TA and st.direction == "read" for st in s.queue)

    # 2. Regrading a failed follow-up test removes its follow=True retry step without calling group()
    s.queue = [Step("test", TA, practice=True, follow=True)]
    s._group = []
    fstep = s.group()[0]
    s.answer_group([Attempt(0.0)])
    assert any(st.ref == TA and st.follow for st in s.queue)
    aid2 = store.db.execute("SELECT max(id) FROM attempts WHERE word_id=?", (TA,)).fetchone()[0]
    out2 = s.regrade(fstep, aid2, "read", 1.0, 1.0, True)
    assert out2.passed and not any(st.ref == TA and st.follow for st in s.queue)

    # 3. Regrading a newly learned word's reading test queues its writing turn and similar group
    s2 = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    SHI, ZAI = "L1-0337", "L1-0455"  # 是 and 在 form similar group "be"
    store.learn(SHI, past)
    store.introduce(ZAI, day)
    s2.queue = [Step("test", ZAI, first_test=True), Step("test", ZAI)]
    s2._group = []
    s2.answer(1.0)  # first try right
    step2 = Step("test", ZAI)
    s2.queue = [step2]
    s2._group = []
    s2.answer(0.0)  # second try missed -> retry queued, still unlearned
    aid3 = store.db.execute("SELECT max(id) FROM attempts WHERE word_id=?", (ZAI,)).fetchone()[0]
    out3 = s2.regrade(step2, aid3, "read", 1.0, 1.0, True)
    assert out3.passed and store.memory(ZAI).learned
    assert any(st.ref == ZAI and st.direction == "write" for st in s2.queue)
    assert any(st.kind == "similar" and st.ref == "be" for st in s2.queue)


def test_answer_group_does_not_duplicate_speak_for_word_learned_today(env):
    store, clock, _ = env
    day = store.study_day()
    store.learn(TA, day)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True, speaking=True)
    assert any(st.ref == TA and st.direction == "write" for st in s.queue)
    assert sum(1 for st in s.queue if st.ref == TA and st.direction == "speak") == 1
    while s.queue[0].direction != "write":
        s.queue.append(s.queue.pop(0))
    s._group = []
    s.answer(1.0)  # passes write (1/2) -> turn is speak, already queued -> must not duplicate
    assert sum(1 for st in s.queue if st.ref == TA and st.direction == "speak") == 1


def test_progress_never_negative_with_family_tests(env, monkeypatch):
    from chinese_daily import families as fam

    monkeypatch.setattr(fam, "FAMILIES_A_DAY", 3)
    store, clock, _ = env
    day = store.study_day()
    for wid in ("L1-0328", "L1-0460"):  # 什么, 怎么 -> question-words family
        store.learn(wid, day)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    assert any(st.family for st in s.queue)
    assert 0.0 <= s.progress <= 1.0


def test_credit_keeps_single_cue_write_and_queues_speak_when_learning(env, tmp_path):
    store, clock, _ = env
    day = store.study_day()
    past = day - timedelta(days=5)
    # 1. Single-cue ("pinyin" / "meaning") writing test must NOT be dropped by _credit
    store.learn(TA, past, half_life=60, days=6)
    store.learn(TA, past, half_life=60, days=6, direction="write")
    store.learn(TAMEN, past)
    store.learn(TAMEN, past, direction="write")
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    s.queue = [Step("test", TAMEN, direction="write"), Step("test", TA, direction="write", prompt="pinyin")]
    s._group = [s.queue[0]]
    s.answer_group([Attempt(1.0, chars=(("他", 1.0), ("们", 1.0)))])
    assert any(st.ref == TA and st.direction == "write" and st.prompt == "pinyin" for st in s.queue)

    # 2. Learning word's plain ("both") writing test credited replaces with "speak" when speaking is on
    store2 = Store(progress_path=tmp_path / "p2.sqlite", clock=clock)
    store2.learn(TA, day)
    store2.learn(TA, past, direction="write")  # already learned writing before, wait: learning reading today!
    store2.learn(TAMEN, past)
    store2.learn(TAMEN, past, direction="write")
    s2 = Session(store2, Settings(new_per_day=0, sentences_per_day=0), writing=True, speaking=True)
    s2.queue = [Step("test", TAMEN, direction="write"), Step("test", TA, direction="write", prompt="both")]
    s2._group = [s2.queue[0]]
    s2.answer_group([Attempt(1.0, chars=(("他", 1.0), ("们", 1.0)))])
    assert not any(st.ref == TA and st.direction == "write" for st in s2.queue)
    assert any(st.ref == TA and st.direction == "speak" for st in s2.queue)


def test_status_readonly_reading_in_migration_settings_and_model_cached(env, tmp_path, monkeypatch):
    from chinese_daily import paths

    store, clock, _ = env
    day = store.study_day()
    # status() must not mutate days or companions even when late_characters exist
    store.learn("L1-0388", day - timedelta(days=2))  # 喜欢
    store.owe_companions(["C-喜", "C-欢"], "L1-0388", day - timedelta(days=1))
    before_days = store.db.execute("SELECT * FROM days").fetchall()
    before_comp = store.db.execute("SELECT * FROM companions").fetchall()
    st = store.status(new_per_day=0)
    assert st.new_left == 2
    assert store.db.execute("SELECT * FROM days").fetchall() == before_days
    assert store.db.execute("SELECT * FROM companions").fetchall() == before_comp

    # reading_in handles erhua (有空儿 -> 空 kòng)
    r, _m = store.reading_in("空", "有空儿", "yǒukòngr")
    assert r == "kòng"

    # _migrate adds START_COLS to similar and survives NULL score in _rebuild_memories
    p = tmp_path / "mig.sqlite"
    s2 = Store(progress_path=p, clock=clock)
    assert "start_day" in {r[1] for r in s2.db.execute("PRAGMA table_info(similar)")}
    s2.db.execute(
        "INSERT INTO attempts(word_id, day, at, right, pinyin_ok, meaning_ok, accepted, score, practice, direction)"
        " VALUES (?,?,?,0,0,0,0,NULL,0,'read')",
        (TA, day.isoformat(), clock().isoformat()),
    )
    s2.db.execute("PRAGMA user_version = 0")
    s2.db.close()
    s3 = Store(progress_path=p, clock=clock)
    s3.db.close()

    # Settings.load clamps day_starts_hour and survives non-dict JSON
    cfg = tmp_path / "settings.json"
    cfg.write_text('{"day_starts_hour": 99}', encoding="utf-8")
    assert Settings.load(cfg).day_starts_hour == 23
    cfg.write_text('{"day_starts_hour": -5}', encoding="utf-8")
    assert Settings.load(cfg).day_starts_hour == 0
    cfg.write_text("[1, 2, 3]", encoding="utf-8")
    assert Settings.load(cfg).day_starts_hour == 4

    # paths.model_cached requires non-empty files inside snapshots/
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    model_dir = tmp_path / "hub" / "models--org--demo"
    model_dir.mkdir(parents=True)
    assert not paths.model_cached("org/demo")
    snap = model_dir / "snapshots" / "abc123"
    snap.mkdir(parents=True)
    assert not paths.model_cached("org/demo")
    (snap / "weights.bin").write_bytes(b"1234")
    assert paths.model_cached("org/demo")


def test_wave3_retry_cap_five_graduates_stuck_word(env):
    """After 5 retries following the first failure (RETRIES = 5), a stuck word leaves the round."""
    from chinese_daily.session import RETRIES

    assert RETRIES == 5
    store, clock, settings = env
    settings.new_per_day = 1
    settings.sentences_per_day = 0
    s = Session(store, settings)
    s.finish_intro()
    tries = 0
    while s.current().kind == "test":
        tries += 1
        s.answer(0.0)
        if tries > 15:
            raise AssertionError("infinite retry loop")
    assert tries == RETRIES + 1  # 1 initial fail + 5 retries = 6 tries total, then moves on


def test_wave3_backlog_70_30_ordering_and_backfill_cap(env):
    """most_urgent allocates ~70% of slots to rescuable due words (highest score first) and ~30%
    to deeply overdue words, while capping similar groups and drip-introducing speaking backfill."""
    from chinese_daily.store import BACKFILL_PER_DAY, MAX_SIMILAR_PER_ROUND

    store, _clock, _settings = env
    day = store.study_day()
    ids = hsk_ids(store, 25)
    # 10 fresh/rescuable due words (score ~0.50: learned yesterday) + 15 deeply overdue words (score < 0.25)
    fresh = ids[:10]
    deep = ids[10:]
    for i, wid in enumerate(fresh):
        store.learn(wid, day - timedelta(days=1), half_life=1.7 + 0.05 * i, days=1.0)
    for i, wid in enumerate(deep):
        store.learn(wid, day - timedelta(days=10 + i), half_life=1.7, days=1.0)
    ways = {w: ["read"] for w in ids}
    picked_w, picked_g = store.most_urgent(day, ways, ["g1", "g2", "g3", "g4"], 10)
    assert len(picked_g) == 1  # backlog caps similar groups to 1 so words get 9 of 10 slots
    assert len(picked_w) == 9
    fresh_picked = [w for w in picked_w if w in fresh]
    deep_picked = [w for w in picked_w if w in deep]
    assert len(fresh_picked) >= 6 and len(deep_picked) >= 2  # ~70% rescue / ~30% deep overdue

    # Speaking backfill is capped at BACKFILL_PER_DAY per day (and pauses when deep in backlog)
    capped_due = [w for w, d in store.due(day, speaking=True, backfill=BACKFILL_PER_DAY) if d == "speak"]
    assert len(capped_due) == BACKFILL_PER_DAY
    paused_due = [w for w, d in store.due(day, speaking=True, backfill=BACKFILL_PER_DAY, backlog_goal=10) if d == "speak"]
    assert paused_due == []  # 25 overdue learned words > 2 * 10 pauses backfill until backlog clears


def test_wave3_one_off_mixup_vs_recurring_and_held_preserved(env):
    """A one-off mixup between structurally distant characters shows the comparison page once
    without queueing a recurring test, and keeps self.held[wid] held until the mixup page finishes."""
    store, _clock, _settings = env
    day = store.study_day()
    # 一 (1 stroke) vs 谢谢's 谢 (12 strokes): stroke diff = 11 > 3
    yi, xie = word_id(store, "一"), word_id(store, "谢谢")
    store.learn(yi, day - timedelta(days=5))
    store.learn(xie, day - timedelta(days=5))
    store.learn(xie, day - timedelta(days=5), direction="write")
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0), writing=True)
    assert xie in s.held
    s.queue = [Step("test", xie, direction="write")]
    s._group = list(s.queue)
    s.answer_group([Attempt(0.2, chars=(("谢", 0.1), ("谢", 0.9)), mixed=(("谢", "一"),))])
    assert xie in s.held  # reading stays held while mixup page is shown
    assert s.current().kind == "similar" and s.current().ref == "mixup-谢一"
    assert not store.mixup_recurring("mixup-谢一")
    s.finish_similar()  # one-off reminder: no recurring test queued, and held reading releases cleanly
    assert not any(st.direction == "similar" for st in s.queue)
    assert xie not in s.held and any(st.ref == xie and st.direction == "read" for st in s.queue)
    assert "mixup-谢一" not in store.due_similar(day + timedelta(days=5))


def test_wave3_families_round_robin_includes_part_families(env, monkeypatch):
    """families.due round-robins across kind, char, and part so part: families are never starved."""
    from chinese_daily import families as fam

    monkeypatch.setattr(fam, "FAMILIES_A_DAY", 3)
    store, _clock, _settings = env
    day = store.study_day()
    # Words that form multiple kind, char, and part families
    for hz in ("什么", "怎么", "工作", "昨天", "想", "今天", "明天", "大", "天", "太"):
        store.learn(word_id(store, hz), day - timedelta(days=3))
    due = fam.due(store, day, limit=3)
    kinds_picked = {f.kind for f in due}
    assert {"kind", "char", "part"} <= kinds_picked


def test_wave3_sentence_credit_skips_unresolved_tone_mistake(env):
    """finish_sentence must not credit reading for a word with an unresolved recent tone mistake."""
    store, _clock, _settings = env
    day = store.study_day()
    store.learn(WO, day - timedelta(days=3), half_life=4.0, days=2.0)
    store.record_attempt(WO, day, 0.575, pinyin="wo4", pinyin_ok=False, meaning="I", meaning_ok=1.0)
    before = store.memory(WO)
    s = Session(store, Settings(new_per_day=0, sentences_per_day=0))
    sid = store.db.execute("SELECT id FROM c.sentences LIMIT 1").fetchone()[0]
    s.queue = [Step("sentence", sid)]
    s.finish_sentence(typed="I", mark=1.0, credit=(WO,))
    after = store.memory(WO)
    assert after.half_life == before.half_life and after.last_day == before.last_day
