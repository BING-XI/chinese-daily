"""
Memory scores: how sure the app is that you know a word, from recall and consolidation.

Recall is what you would remember now. It is 100% on the day a word's test is passed, and halves
every `half_life` days after that.

Consolidation is how far the word has been proved. `days` counts the right days, less what misses took
away, and consolidation rises with it on a log-odds curve, so that each right day closes less of the
gap to 100%: one perfect day gives 75%, ten in a row give 99%, and 100% is never reached.

    days             -4     -2      0      1      2      3      4      5      6      8     10     15
    consolidation  30.1%  48.3%  67.0%  75.0%  81.6%  86.7%  90.6%  93.4%  95.4%  97.9%  99.0%  99.9%

Scores are shown rounded down, so that 99.9% shows as 99%.

    score = consolidation × recall

A word is tested on every day its score is below THRESHOLD, so a word learned today is tested again
tomorrow, and a word you keep getting right comes back after 1, 1, 1, 3, 7, 14, 31, 64 ... days.

Every try scores from 0 to 1. A reading try is scored on the meaning and on the initial, final and tone
of each syllable (grading.py); a writing try on the strokes written from memory and how close each came
to the printed stroke (drawing.py). A try under MISS (½) is a miss, and one at RIGHT (90%) or more is
right. A writing try is right from WRITE_RIGHT (75%), since the test is to show that you know what the
characters look like, not that you write them neatly, while its score still shows how well they were
written. A speaking try is right from the same mark: the judge puts a word said rightly in every sound
and tone at 75% or more, by how sure it was of them, and any other below (speaking.py). A word is
passed for the day when the tries since its last miss add up to 2 (a right one counting 1 and any other
its score), ending with a right one; a word learned before that is right on its first try is passed at
once.

The day a word is first passed by a lesson sets its memory from the mean score of that day's tries,
practice included: `days` is the mean, and the half-life is FIRST_HALF_LIFE (1.7 days: 75% today, 50%
tomorrow) times 2 to the power of (mean − 1), so that a day of misses halves it.

On a later day, the day's tries in the lesson and in practice move the memory from where it stood
before the first of them. They make one grade, a mean in which each try weighs a tenth of the one
before, so that the first try, the one made after the gap, decides at least nine tenths of it. A grade
of ½ leaves the memory as it was. Above ½ the half-life grows, up to double at 1, and `days` rises, up
to a day at 1. Below ½ the half-life shrinks, down to a quarter at 0 (but never below MIN_HALF_LIFE),
and `days` falls, down to a day or half the days at 0, whichever is more. The change runs smoothly
between these ends (`_step`). A rise counts in proportion to how far the word had come towards its next
test, so that a test before the word is due raises it less; a fall always counts in full.

A word learned today is read again the same day, after gaps that widen by the clock (FOLLOW_UPS: 5
minutes, 30 minutes, 3 hours), whenever the lesson window is next open after a gap has run out
(`follow_up`). Each gap runs from the word's last reading try; a right try made after the gap moves on
to the next gap, and a miss starts the gaps again. These are practice tries, so on the day a word is
learned they count in its mean.

A score is also given as a range (Memory.bounds), for how sure the app can be of it. The half-life is
an estimate, and the true one may be SPREAD times shorter or longer after one day of tests, less the
more days a word has been tested (SPREAD ** (1/√n) after n days). The low end is the score with the
shortest half-life, and the high end with the longest, so that on the day of a test both are the score
itself; with each day after it the low end falls faster than the score (you may have forgotten the
word) and the high end more slowly (you may still know it). The range weighs the draw of practice rounds
(see session.py), but a word falls due by the score itself.

Each word has three memories, kept by the same rules: reading (the characters shown, type the pinyin
and meaning), writing (the pinyin and meaning shown, write the characters; for a word well learned, one
of them shown and the other typed besides, see session.py) and speaking (the characters shown, say the
word; see speaking.py). Each is moved only by tests in its own direction, since writing is far harder
than reading, a writing test usually shows the tones that a reading test asks for, and saying a tone is
another skill than knowing which one it is.

Writing a word is writing its characters, so a word of two or more characters shares what is known of
them. Until its own writing is passed, a word whose characters are each written well in other words
(writing consolidation KNOWN or more, two right days) starts its first writing test from the writing
memory of its least well written character (`inherit`): the test is a review of that memory, so one
right try passes it. Each character written rightly in such a word counts as a practice writing try of
the word of that character alone (see session.py).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

THRESHOLD = 0.8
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
KNOWN = THRESHOLD  # writing consolidation from which a character counts as written well (two right days)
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
    A right try counts for a gap when it comes at least that long after the try before it, a miss
    starts the gaps again, and the gap to wait runs from the last try, whatever it scored."""
    if not tries:
        return None
    gap = 0
    for (before, _), (at, score) in zip(tries, tries[1:]):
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
        return min(1.0, (self.day - self.last_day).days / interval)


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

    def move(self, start: Start, grade: float) -> None:
        """Set the memory to `start` moved by a later day's grade."""
        spacing = start.spacing()
        growth = _step(grade, math.log2(GROWTH), -math.log2(LAPSE))
        gain = _step(grade, 1.0, max(MISS_COST, start.days / 2))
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


def passes(scores: list[float], learned_before: bool, writing: bool = False) -> bool:
    """Whether the day's tries so far pass the word: a word learned before passes on a right try
    while every try has been right, and any word once the tries since its last miss add up to 2
    (a right one counting 1 and any other its score), ending with a right one. `writing`: the
    tries are writing or speaking tries, right from WRITE_RIGHT."""
    if not scores or not right(scores[-1], writing):
        return False
    need = 1 if learned_before and all(right(s, writing) for s in scores) else 2
    run = 0.0
    for s in reversed(scores):
        if missed(s):
            break
        run += 1 if right(s, writing) else s
    return run >= need


def update(mem: Memory, earlier: list[tuple[float, bool]], score: float, day: date,
           practice: bool = False, writing: bool = False) -> bool:
    """Change the memory for a try scoring `score`, after the day's `earlier` tries in the same
    direction ((score, practice) each, in order); whether the tries of its kind (lesson or
    practice) now pass the word. `writing`: they are writing or speaking tries."""
    if mem.start is None or mem.start.day != day:
        mem.start = Start(day, mem.half_life, mem.days, mem.last_day)
    tries = earlier + [(score, practice)]
    scores = [s for s, _ in tries]
    passed = passes([s for s, p in tries if p == practice], mem.start.learned or practice, writing)
    if not mem.start.learned:
        # Learning: a lesson has to pass the word; after that every try of the day counts.
        if mem.learned or (passed and not practice):
            mem.learn(scores, day)
        return passed
    mem.move(mem.start, day_grade(scores))
    if passed:
        mem.last_day = day
    return passed
