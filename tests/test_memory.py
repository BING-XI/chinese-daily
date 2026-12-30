"""The memory rules (memory.py), on their own."""

from datetime import date, datetime, timedelta

import pytest

from chinese_daily.memory import (FIRST_HALF_LIFE, FOLLOW_UPS, MIN_HALF_LIFE, Memory, Start, consolidation,
                                  follow_up, passes, percent, update)

DAY = date(2026, 11, 1)
LATER_DAY = DAY + timedelta(days=60)  # long after any of the memories below are due


def learned(days: float = 1.0, half_life: float = FIRST_HALF_LIFE) -> Memory:
    return Memory("w", DAY, half_life, DAY, days)


def moved(grade: float, days: float = 3.0, half_life: float = 8.0, day: date = LATER_DAY) -> Memory:
    m = learned(days, half_life)
    update(m, [], grade, day)
    return m


def test_ten_perfect_days_in_a_row_give_99_percent_and_never_100():
    m = Memory("w", DAY, 0.0, None)
    update(m, [], 1, DAY)
    update(m, [(1, False)], 1, DAY)
    shown = [percent(m.consolidation)]
    for _ in range(9):
        assert update(m, [], 1, m.next_test())
        shown.append(percent(m.consolidation))
    assert shown == [75, 81, 86, 90, 93, 95, 96, 97, 98, 99]
    for _ in range(5):  # (the half-life soon runs past the calendar)
        update(m, [], 1, m.next_test())
    assert percent(m.consolidation) == 99


def test_misses_while_learning_start_the_word_lower():
    clean, slow = Memory("w", DAY, 0.0, None), Memory("w", DAY, 0.0, None)
    clean.learn([1, 1], DAY)
    slow.learn([0, 0, 1, 1], DAY)
    assert clean.days == 1 and slow.days == 0.5
    assert clean.half_life == FIRST_HALF_LIFE and slow.half_life == pytest.approx(FIRST_HALF_LIFE * 2 ** -0.5)
    assert percent(clean.score(DAY)) == 75 and percent(slow.score(DAY)) == 71


@pytest.mark.parametrize("before, after", [(1.5, 0.5), (0.0, -1.0), (2.0, 1.0), (6.0, 3.0), (10.0, 5.0)])
def test_a_day_scoring_0_takes_off_a_day_or_half_the_days(before, after):
    m = moved(0, before, half_life=16)
    assert m.days == pytest.approx(after) and m.half_life == pytest.approx(4)


def test_a_day_scoring_0_never_takes_the_half_life_below_the_least():
    assert moved(0, half_life=2).half_life == MIN_HALF_LIFE
    assert moved(0, half_life=0.6).half_life == 0.6  # nor raises one already below it


def test_a_day_scoring_a_half_leaves_the_memory_as_it_was():
    """A failed first try scoring 0.5 must never inflate half_life or days: it lapses gently
    (staying strictly above a 0% blank miss and strictly below the prior state)."""
    m = moved(0.5)
    zero = moved(0.0)
    assert zero.days < m.days < 3.0 and zero.half_life < m.half_life < 8.0


def test_a_perfect_day_doubles_the_half_life_and_adds_a_day():
    m = moved(1)
    assert m.days == pytest.approx(4) and m.half_life == pytest.approx(16) and m.last_day == LATER_DAY


@pytest.mark.parametrize("days", [0.0, 3.0, 10.0])
def test_every_better_grade_moves_the_memory_further(days):
    """There are no steps: the change grows smoothly with the grade, however proven the word."""
    grades = [g / 20 for g in range(21)]
    mems = [moved(g, days) for g in grades]
    assert all(a.half_life < b.half_life and a.days < b.days for a, b in zip(mems, mems[1:]))


def test_a_miss_counts_more_the_further_up_the_word_is():
    low, high = moved(0, 2.0), moved(0, 10.0)
    assert percent(low.consolidation) == 75 and percent(high.consolidation) == 93


def test_each_later_try_of_the_day_weighs_a_tenth_of_the_one_before():
    m = learned(3.0, half_life=8)
    assert not update(m, [], 0, LATER_DAY)
    assert m.days == pytest.approx(1.5) and m.half_life == pytest.approx(2)  # half the days
    assert not update(m, [(0, False)], 1, LATER_DAY)
    assert update(m, [(0, False), (1, False)], 1, LATER_DAY)  # right twice after the miss: passed
    expected = moved((0 + 0.1 + 0.01) / (1 + 0.1 + 0.01))
    assert m.days == pytest.approx(expected.days) and m.half_life == pytest.approx(expected.half_life)
    assert m.last_day == LATER_DAY


def test_the_first_try_of_the_day_decides_at_least_nine_tenths():
    m = learned(3.0, half_life=8)
    tries = []
    for score in [0] + [1] * 30:
        update(m, tries, score, LATER_DAY)
        tries.append((score, False))
    assert m.days == pytest.approx(moved(0.1).days)


def test_practice_after_the_lesson_moves_the_day_too():
    lesson, both = learned(3.0, half_life=8), learned(3.0, half_life=8)
    update(lesson, [], 1, LATER_DAY)
    update(both, [], 1, LATER_DAY)
    assert not update(both, [(1, False)], 0.4, LATER_DAY, practice=True)
    assert both.days < lesson.days and both.days == pytest.approx(moved((1 + 0.1 * 0.4) / 1.1).days)
    assert both.last_day == LATER_DAY  # still passed by the lesson


def test_a_test_before_the_word_is_due_raises_it_less():
    proven = learned(6.0, half_life=16)
    interval = (proven.next_test() - DAY).days
    assert interval == 9
    early = moved(1, 6.0, 16, day=DAY + timedelta(days=2))
    assert early.days == pytest.approx(6 + 2 / 9) and early.half_life == pytest.approx(16 * 2 ** (2 / 9))
    on_time = moved(1, 6.0, 16, day=DAY + timedelta(days=9))
    assert on_time.days == pytest.approx(7) and on_time.half_life == pytest.approx(32)
    missed_early = moved(0, 6.0, 16, day=DAY + timedelta(days=1))  # a miss always counts in full
    assert missed_early.days == pytest.approx(3) and missed_early.half_life == pytest.approx(4)


def test_a_writing_grade_moves_the_memory_by_how_much_was_written():
    """Writing scores move smoothly without ever inflating on a failed recall."""
    good, fair, poor = learned(3.0, half_life=8), learned(3.0, half_life=8), learned(3.0, half_life=8)
    assert update(good, [], 0.95, LATER_DAY, writing=True)  # right, passed at once
    assert 3.9 < good.days < 4 and 15 < good.half_life < 16
    assert not update(fair, [], 0.7, LATER_DAY, writing=True)  # below WRITE_RIGHT: gentle lapse, never inflates
    assert 2.5 < fair.days < 3.0 and 6 < fair.half_life < 8
    assert not update(poor, [], 0.4, LATER_DAY, writing=True)  # steeper lapse than 0.7
    assert poor.days < fair.days < 3.0 and poor.half_life < fair.half_life < 8


def test_two_writing_tries_with_a_wrong_stroke_each_pass_a_new_word():
    m = Memory("w", DAY, 0.0, None)
    assert not update(m, [], 0.95, DAY)
    assert update(m, [(0.95, False)], 0.95, DAY)  # each right one counts 1 towards the 2 needed
    assert m.days == pytest.approx(0.95) and m.half_life == pytest.approx(FIRST_HALF_LIFE * 2 ** -0.05)
    assert percent(m.score(DAY)) == 74 and consolidation(0.95) < 0.75


def test_practice_on_the_day_a_word_is_learned_counts_in_its_mean():
    m = Memory("w", DAY, 0.0, None)
    update(m, [], 1, DAY)
    update(m, [(1, False)], 1, DAY)
    update(m, [(1, False), (1, False)], 0, DAY, practice=True)
    assert m.days == pytest.approx(2 / 3) and m.last_day == DAY


def test_practice_never_learns_a_word():
    m = Memory("w", DAY, 0.0, None)
    assert update(m, [], 1, DAY, practice=True)  # passed for the round
    assert not m.learned


# ---------------------------------------------------------------- reading a new word again
T0 = datetime(2026, 11, 28, 10, 0)


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def test_a_word_just_learned_is_read_again_after_five_minutes():
    assert follow_up([]) is None
    assert follow_up([(at(0), 1), (at(0.1), 1)]) == at(5.1)  # two tries seconds apart count for no gap
    assert FOLLOW_UPS == (timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=3))


def test_each_right_try_after_its_gap_moves_on_to_the_next_gap():
    tries = [(at(0), 1), (at(0.1), 1), (at(6), 1)]
    assert follow_up(tries) == at(36)
    tries.append((at(50), 1))
    assert follow_up(tries) == at(50 + 180)
    tries.append((at(50 + 200), 1))
    assert follow_up(tries) is None  # read right after each gap: nothing more today


def test_a_right_try_before_the_gap_is_over_counts_for_nothing_and_the_gap_runs_from_it():
    assert follow_up([(at(0), 1), (at(0.1), 1), (at(6), 1), (at(20), 1)]) == at(50)


def test_a_miss_starts_the_gaps_again_and_a_try_half_right_stays_where_it_is():
    assert follow_up([(at(0), 1), (at(0.1), 1), (at(6), 1), (at(40), 0), (at(40.2), 1)]) == at(45.2)
    assert follow_up([(at(0), 1), (at(0.1), 1), (at(6), 1), (at(40), 0.57)]) == at(70)
    assert follow_up([(at(0), 1), (at(0.1), 1), (at(6), 1), (at(40), 1), (at(300), 1), (at(310), 0.2)]) == at(315)


def test_initial_learning_retries_do_not_consume_follow_up_slots():
    assert follow_up([(at(0), 1)]) is None  # not passed yet
    assert follow_up([(at(0), 0), (at(10), 1), (at(20), 1)]) == at(25)  # first follow-up is 5 min after passing


def test_start_spacing_clamps_negative_day_delta():
    s = Start(DAY, FIRST_HALF_LIFE, 1.0, DAY + timedelta(days=2))
    assert s.spacing() == 0.0


def test_a_word_is_learned_on_the_day_it_is_first_passed():
    yesterday = DAY - timedelta(days=1)
    assert Memory("w", DAY, FIRST_HALF_LIFE, DAY, 1).learned_on(DAY)
    assert not Memory("w", DAY, 0.0, None).learned_on(DAY)  # begun, not yet passed
    assert not Memory("w", yesterday, FIRST_HALF_LIFE, DAY, 2).learned_on(DAY)  # passed again today
    late = Memory("w", yesterday, FIRST_HALF_LIFE, DAY, 1, Start(DAY, 0.0, 0.0, None))
    assert late.learned_on(DAY) and not late.learned_on(yesterday)  # begun yesterday, first passed today


def test_after_a_miss_a_word_needs_two_right_whatever_came_before():
    assert passes([1], True) and not passes([1], False)
    assert passes([1, 1, 1], True)
    assert not passes([1, 0, 1], True) and passes([1, 0, 1, 1], True)  # an earlier right try is no pass
    assert passes([1, 0, 1, 1, 1], True)  # and once passed, a right try passes it again
    assert passes([1, 0.57, 1], True)  # a try half right is no miss: 0.57 + 1 + 1 since the start


def test_a_writing_try_is_right_from_a_lower_score_than_a_reading_try():
    """A writing try shows you know the characters with a few wrong strokes in it: 80% passes a
    word learned before by writing, and twice passes a new one, but not by reading."""
    assert passes([0.8], True, writing=True) and not passes([0.8], True)
    assert passes([0.8, 0.8], False, writing=True) and not passes([0.8, 0.8], False)
    assert not passes([0.7], True, writing=True)


def test_a_score_has_a_range_that_widens_with_time_and_narrows_with_tests():
    """On the day of a test the range is the score; after it the low end falls faster than the
    score and the high end more slowly, and more days of tests make it narrower."""
    from chinese_daily.memory import SPREAD, spread

    d0 = date(2026, 1, 1)
    mem = Memory("w", d0, FIRST_HALF_LIFE, d0, 1.0)
    assert mem.bounds(d0, 1) == pytest.approx((mem.score(d0), mem.score(d0)))
    week = d0 + timedelta(days=7)
    low, high = mem.bounds(week, 1)
    assert low < mem.score(week) < high
    assert high == pytest.approx(mem.consolidation * 2 ** (-7 / (SPREAD * FIRST_HALF_LIFE)))
    narrower = mem.bounds(week, 9)
    assert low < narrower[0] < mem.score(week) < narrower[1] < high
    assert spread(1) == SPREAD and spread(4) == pytest.approx(SPREAD ** 0.5) and spread(0) == SPREAD
    assert Memory("w", d0, 0, None).bounds(week, 3) == (0.0, 0.0)  # not learned
