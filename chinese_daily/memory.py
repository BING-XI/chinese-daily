"""Memory model for tracking recall, consolidation, score bounds, and review intervals.

Maintains separate reading, writing, and speaking memories per word, computes pass thresholds,
same-day follow-up gaps, and writing inheritance from known characters. See docs/memory.md."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

THRESHOLD = 0.65
RIGHT = 0.9  # a reading try scoring this or more is right
WRITE_RIGHT = 0.75  # a writing try scoring this or more is right: a few wrong strokes, or one stroke
# shown after two misses in a character of eight strokes or more
SPEAK_RIGHT = WRITE_RIGHT  # and so is a speaking try: every sound and tone heard as the word's
LOWER_MARK = ("write", "speak")  # the directions whose tries are right from that lower mark
MISS = 0.5  # a try scoring less is a miss
FIRST_CEILING = 0.75  # consolidation after one perfect day
TENTH = 0.99  # consolidation after ten perfect days in a row
_FIRST_ODDS = math.log(FIRST_CEILING / (1 - FIRST_CEILING))
STEP = (math.log(TENTH / (1 - TENTH)) - _FIRST_ODDS) / 9  # log-odds added by each perfect day
FIRST_HALF_LIFE = 1 / math.log2(FIRST_CEILING / 0.5)  # 1.71 days: 75% today, 50% tomorrow
MIN_HALF_LIFE = FIRST_HALF_LIFE / 2
GROWTH = 2.0  # what a perfect day multiplies the half-life by
LAPSE = 0.25  # what a day scoring 0 multiplies the half-life by
MISS_COST = 1.0  # days a day scoring 0 takes off, unless halving them takes off more
LATER = 0.1  # each try of a day weighs this much of the one before in the day's grade
SPREAD = 4.0  # how many times shorter or longer the true half-life may be after one day of tests
KNOWN = 0.8  # consolidation from which a character counts as known (two right days: 81.6%)
# The gaps after which a word learned today is read again that day, each from its last reading try.
FOLLOW_UPS = (timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=3))


def lower_mark(direction: str | None) -> bool:
    """Whether tries in this direction are right from the lower mark (writing and speaking)."""
    return direction in LOWER_MARK


def right(score: float, writing: bool = False) -> bool:
    """Whether a try's score is right; `writing`: by the lower mark (a writing or a speaking try)."""
    return score >= (WRITE_RIGHT if writing else RIGHT)


def missed(score: float) -> bool:
    return score < MISS


def spread(tested_days: int) -> float:
    """How far out the half-life may be, as a factor: SPREAD after one day of tests, nearer 1
    with each day tested (SPREAD ** (1/√n))."""
    return SPREAD ** (1 / math.sqrt(max(1, tested_days)))


def consolidation(days: float) -> float:
    return 1 / (1 + math.exp(-(_FIRST_ODDS + (days - 1) * STEP)))


def percent(score: float) -> int:
    """A score as a whole percentage, rounded down and at most 99 (far up the curve,
    consolidation is 1 to the computer's precision)."""
    return min(99, math.floor(100 * score + 1e-9))


def day_grade(scores: list[float]) -> float:
    """A later day's tries as one grade: each weighs LATER of the one before."""
    weights = [LATER ** i for i in range(len(scores))]
    return sum(w * s for w, s in zip(weights, scores)) / sum(weights)


def _step(grade: float, rise: float, fall: float) -> float:
    """The change a day's grade makes: -fall at 0, nothing at ½ and +rise at 1, on an exponential
    curve through those three points, so every better grade makes a bigger change."""
    u = rise / fall
    if math.isclose(u, 1):
        return rise * (2 * grade - 1)
    return rise * (u ** (2 * grade - 1) - 1) / (u - 1)


def _next_test(half_life: float, days: float, last_day: date) -> date:
    """The first day the score is below the threshold."""
    c = consolidation(days)
    if c <= THRESHOLD:
        return last_day + timedelta(days=1)
    return last_day + timedelta(days=math.floor(half_life * math.log2(c / THRESHOLD)) + 1)


def follow_up(tries: list[tuple[datetime, float]]) -> datetime | None:
    """When a word learned today is to be read again, from the day's reading tries at it so far
    ((when, score) each, in order); None once it has been read right after each gap of FOLLOW_UPS.
    Initial learning tries up to and including the try that first passes the word do not consume
    post-learning follow-up slots. After that, a right try counts for a gap when it comes at least
    that long after the try before it, a miss starts the gaps again, and the gap to wait runs from
    the last try, whatever it scored."""
    if not tries:
        return None
    scores: list[float] = []
    passed_at: int | None = None
    for i, (_at, score) in enumerate(tries):
        scores.append(score)
        if passes(scores, False):
            passed_at = i
            break
    if passed_at is None:
        return None
    gap = 0
    for (before, _), (at, score) in zip(tries[passed_at:], tries[passed_at + 1 :]):
        if missed(score):
            gap = 0
        elif right(score) and gap < len(FOLLOW_UPS) and at - before >= FOLLOW_UPS[gap]:
            gap += 1
    return tries[-1][0] + FOLLOW_UPS[gap] if gap < len(FOLLOW_UPS) else None


@dataclass
class Start:
    """A memory as it stood before a day's first try."""

    day: date
    half_life: float
    days: float
    last_day: date | None

    @property
    def learned(self) -> bool:
        return self.half_life > 0 and self.last_day is not None

    def spacing(self) -> float:
        """How far the word had come towards its next test, from 0 on the day it was passed
        to 1 on the day it was due (or later)."""
        interval = (_next_test(self.half_life, self.days, self.last_day) - self.last_day).days
        return min(1.0, max(0, (self.day - self.last_day).days) / interval)


@dataclass
class Memory:
    word_id: str
    introduced_on: date
    half_life: float  # days; 0 until the word's test is first passed
    last_day: date | None  # the day the test was last passed
    days: float = 0.0  # right days, less what misses took away; can be below 0
    start: Start | None = None  # the memory before the first try on the day of the last try

    @property
    def learned(self) -> bool:
        return self.half_life > 0 and self.last_day is not None

    @property
    def consolidation(self) -> float:
        return consolidation(self.days) if self.learned else 0.0

    def recall(self, day: date) -> float:
        if not self.learned:
            return 0.0
        return 2 ** (-max(0, (day - self.last_day).days) / self.half_life)

    def score(self, day: date) -> float:
        return self.consolidation * self.recall(day) if self.learned else 0.0

    def bounds(self, day: date, tested_days: int) -> tuple[float, float]:
        """The lowest and highest the score may be on `day`, after tests on `tested_days` days:
        the score with the half-life `spread` times shorter and longer."""
        if not self.learned:
            return 0.0, 0.0
        k, gap = spread(tested_days), max(0, (day - self.last_day).days)
        return (self.consolidation * 2 ** (-gap * k / self.half_life),
                self.consolidation * 2 ** (-gap / (k * self.half_life)))

    def due(self, day: date) -> bool:
        return self.last_day != day and self.score(day) < THRESHOLD

    def learned_on(self, day: date) -> bool:
        """Whether the word was first passed on `day`, going by where it stood before the first
        try of the day it was last tried."""
        if not self.learned:
            return False
        if self.start is None:  # set by hand, with no tries: learned the day it was begun
            return self.introduced_on == day and self.last_day == day
        return self.start.day == day and not self.start.learned

    def next_test(self) -> date | None:
        """The first day the score is below the threshold."""
        return _next_test(self.half_life, self.days, self.last_day) if self.learned else None

    # ------------------------------------------------------------ changes
    def learn(self, scores: list[float], day: date) -> None:
        """Passed on the day it was first tested: the misses it took count against it."""
        mean = sum(scores) / len(scores)
        self.half_life = FIRST_HALF_LIFE * 2 ** (mean - 1)
        self.days = mean
        self.last_day = day

    def move(self, start: Start, grade: float, *, failed: bool = False, writing: bool = False) -> None:
        """Set the memory to `start` moved by a later day's grade. When `failed` is True (the day's
        first unassisted try did not pass), rescale `grade` below the pass mark into [0, 0.5] so
        partial credit makes the lapse gentler than a 0% blank without ever inflating half_life or
        days."""
        spacing = start.spacing()
        pass_mark = WRITE_RIGHT if writing else RIGHT
        eff = min(0.5, 0.5 * max(0.0, grade) / pass_mark) if failed else grade
        growth = _step(eff, math.log2(GROWTH), -math.log2(LAPSE))
        gain = _step(eff, 1.0, max(MISS_COST, start.days / 2))
        if failed:
            growth = min(0.0, growth)
            gain = min(0.0, gain)
        if growth > 0:
            growth *= spacing
            gain *= spacing
        self.half_life = max(min(start.half_life, MIN_HALF_LIFE), start.half_life * 2 ** growth)
        self.days = start.days + gain


def inherit(mem: Memory, hanzi: str, others: list[tuple[str, Memory]], day: date) -> Memory:
    """The writing memory a test of a word written `hanzi` starts from on `day`: its own (`mem`),
    or for a word of two or more characters not yet passed in writing (nor begun learning that
    day), the memory of its least well written character, if each is written well in another
    word. A character's memory is the best, by score on `day`, of the writing memories of the
    other words with it (`others`: each word's hanzi and writing memory) whose consolidation is
    KNOWN or more."""
    if len(hanzi) < 2 or mem.learned or (mem.start is not None and mem.start.day == day):
        return mem
    weakest = None
    for ch in set(hanzi):
        best = max((m for h, m in others if ch in h and m.word_id != mem.word_id and m.learned
                    and m.consolidation >= KNOWN), key=lambda m: m.score(day), default=None)
        if best is None:
            return mem
        if weakest is None or best.score(day) < weakest.score(day):
            weakest = best
    return Memory(mem.word_id, mem.introduced_on, weakest.half_life, weakest.last_day, weakest.days)


def passes(scores: list[float], learned_before: bool, writing: bool = False, one_try: bool = False) -> bool:
    """Whether the day's tries so far pass the word: a word learned before (or newly backfilled
    with a solid first try >= 0.80 when `one_try` is True) passes on a right try while every try
    has been right, and any word once the tries since its last miss add up to 2 (a right one
    counting 1 and any other its score), ending with a right one. `writing`: the tries are writing
    or speaking tries, right from WRITE_RIGHT."""
    if not scores or not right(scores[-1], writing):
        return False
    if one_try and len(scores) == 1 and scores[0] >= 0.80:
        return True
    need = 1 if learned_before and all(right(s, writing) for s in scores) else 2
    run = 0.0
    for s in reversed(scores):
        if missed(s):
            break
        run += 1 if right(s, writing) else s
    return run >= need


def update(mem: Memory, earlier: list[tuple[float, bool]], score: float, day: date,
           practice: bool = False, writing: bool = False, one_try: bool = False) -> bool:
    """Change the memory for a try scoring `score`, after the day's `earlier` tries in the same
    direction ((score, practice) each, in order); whether the tries of its kind (lesson or
    practice) now pass the word. `writing`: they are writing or speaking tries."""
    if mem.start is None or mem.start.day != day:
        mem.start = Start(day, mem.half_life, mem.days, mem.last_day)
    tries = earlier + [(score, practice)]
    scores = [s for s, _ in tries]
    passed = passes([s for s, p in tries if p == practice], mem.start.learned or practice, writing,
                    one_try=one_try and not mem.start.learned and not practice)
    if not mem.start.learned:
        # Learning: a lesson has to pass the word; after that every try of the day counts.
        if mem.learned or (passed and not practice):
            mem.learn(scores, day)
        return passed
    first_failed = not right(scores[0], writing)
    mem.move(mem.start, day_grade(scores), failed=first_failed, writing=writing)
    if passed:
        mem.last_day = day
    return passed
