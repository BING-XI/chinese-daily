"""
Rounds of tests as a queue of steps: tests and new words, then the day's sentences and poems.

A round tests at most as many words as the settings give (settings.words_per_day, "Words in a round":
10 since their request of 2026-12-15, 20 until then). The most urgent come first: words tested in a
round that day and not yet passed, then the words due (see memory.py) and the groups of similar words
due, each group counting as a word, from the lowest score up (Store.most_urgent). The day's round tests
only words that are due, less those already tested in rounds that day, so that a round left half done
is taken up where it stopped. Once it is done, it is done for store.ROUND_GAP (three hours), and then
comes back with the words due that day and not yet passed, if any are left, less those tested since it
came back (Store.round_back). Finishing it once keeps the day's streak. Until their request of
2026-12-15 a finished round finished the day, and a due word it had no room for waited for the next
day. Another round (next_round) may follow whenever you like, filled up with words not due when fewer
are due (_fillers); every try, in any round, counts the same.

A test asks for the pinyin and the meaning of a word. Tests come in groups: each page tests 1 to √n
words, at random, where n is the number of words learned so far. At most PAD_CHARS characters are
written at once, since each one more makes the pad's boxes smaller, and a longer word is written alone
(_pad_takes). A lesson's tests are put on their pages when it is built, the pages taking turns between
writing, reading and speaking (_alternate); tests queued later make pages of the next 1 to √n in the
queue. A word stays in the queue until its test is passed (see memory.py), however many tries that
takes (their request of 2026-12-06, when they found that the repeat testing after a miss was what
they needed). From 2026-12-03, when lessons dragged on with words tried again and again, a word came
back only once more that way after a try that was not right, and then left the round, still due
(RETRIES, `_spent`). A try that is not right brings it back after WRONG_GAP other
words, and a right answer that is not yet enough after RIGHT_GAP, or after the page that gap falls
in, so that no page is split. When too few steps are left for that
gap, the day's sentences and poems are queued first, so that the test comes back after them rather than
straight away. If the queue is still too short for a reading test's gap (a word added with "Learn 1
more word" has the queue to itself), reading tests of other words fill the gap (_fill).

A page of reading tests, or of speaking tests showing the characters alone, has each other word
begun that is written as a word on it (倒 dǎo and 倒 dào), since the characters don't say which is
meant. That word's own test that way comes onto the page from later in the queue. With no test of its
own it is tested too, by a practice try that doesn't come back, on the day's first test that way of
the word it is written as; on a repeat test of that word it is shown filled in and not tested again
(_with_same_written, shown_with). Such a word not yet begun, at the HSK levels reached, is begun
first: its new-word page comes before the page of reading tests, without being asked for
(_bring_other_readings).

A word learned today is read again that day after gaps that widen by the clock (memory.FOLLOW_UPS), in
however many sittings the day has. Each time a session is built, and each time its queue runs out, the
words whose gap has run out are queued (queue_follow_ups). These tests, and the ones that fill a gap,
are practice tries (Step.follow). A right try at one is done, even where a miss earlier that day
leaves it short of a pass, and a try that is not right brings it back as above. They never reopen a
day that is done.

Each word has a reading and a writing memory (see memory.py), and either can bring it due. With
writing possible (the pen display connected), pages of writing tests and of reading tests take turns,
writing first. A word due both ways is read only once its writing has passed for the day, since a
reading test shows the characters, and on a page put between two pages without reading tests
(_release). A word being learned (not passed by reading before today) is read first instead, until its
reading is passed (_left), and then its tests take turns: each try brings it back after WRONG_GAP or
RIGHT_GAP as above, the other way if it has yet to pass that way today, and otherwise the same way,
until it has passed both (_turn). A
writing test shows the pinyin and meanings; for a word well learned both ways (WELL_LEARNED) it shows
only one of them, at random, and asks for the other besides the characters, if the other words begun
leave no doubt which word it means (Store.clear_from).

With speaking possible (a microphone and the speech model, see speaking.py), each word has a third
memory, kept by the same rules and moved only by speaking tests: the word is said into the microphone
and judged on each syllable's initial, final and tone. Pages of speaking tests take turns with the
others, at most SAID_MAX words to a page, and a word's speaking test comes on a page after its writing
and reading tests. A speaking test shows the characters with their pinyin until saying the word is
known (consolidation KNOWN: two right days), so that only saying it is tested, and after that the
characters alone (_spoken_from). A word being learned takes turns all three ways (TURNS), and words
not due that fill a round are drawn for speaking as for the others.

Words whose English meanings overlap come in groups (content/similar.toml, Store.due_similar). Once
two words of a group are learned, a page teaches what each is used for, and a test after it gives
sentences with a gap for one of them to fill, SIMILAR_GAPS at a time. The group has a memory of its
own, kept by the same rules as a word's, which brings it back to be tested; when another of its words
is learned, the page teaches the group again, with that word too.

A round after the day's, with fewer words due than it has room for, fills up with words not due: up to
WELL_WRITTEN words well learned both ways, written from the pinyin or the meaning, then words drawn at
random (draw). A word's chance of being drawn, and of being tested in each direction, rises with how
far its score may fall short of 100% (1 − the low end of its range, Memory.bounds) and falls with each
try at it that way today (_want). A weak word therefore comes up more often than a strong one, and a
word tested again and again today makes way for the others.

A sound said as another is taught as it is heard: when a speaking test hears another initial or final
than the word's, and the two are a pair that sounds.toml has a note on (sh and x, e and ou), a page on
the two sounds follows the result, once a day for each pair (_sounds_after).

A character written as another is taught as the two characters: when a character drawn whole in a
writing test is another character you know (LessonWindow._mixed_up: 点 drawn for 地), the try isn't
counted, no writing test of the word comes again for it, and the character isn't copied; the page of
the two follows the result instead, once a day for each pair, and its test after the page
(_mixups_after). The pair is a group of look-alikes of its own (Store.mixup_group), unless a group of
content/lookalikes.toml, or of characters read alike (Store._sound_groups), has both, and its memory
brings its test back as any group's does (their request of 2026-12-06: copying 地 and writing it again
was pointless where 点 had been written for it).

Characters read alike, as 到 and 道 are, come in groups of look-alikes too (Store._sound_groups),
made from the words learned: their page and test are those of the look-alikes, and up to NEW_SOUNDS
groups a day are taught for the first time (Store.due_similar; their request of 2026-12-06).

A tone a word changes is taught as it is got wrong: when a try gets wrong the tone of a syllable that
the word says otherwise than its character alone, or in the neutral tone (tones.changes), an explainer
page of that tone's rule follows the result, once a day for each word.

Hearing the tones is practised in the course (course.py), not among a round's tests: the day's first
round ends with the course's current lesson (Step "course", after the sentences and poems, which also
come only in the first round), where one run of its questions, or of its words to say, is the day's
practice. Until 2026-12-04 a question on the tones of a word not begun came after every sixth page of
word tests instead (hearing.py; the Tones page still asks them, in runs), while the course, which
teaches one tone at a time, went unopened: 152 syllables were answered that way with 86 right, and the
first of its six contrasts was never passed.

The settings say what is tested (settings.drawing, speech, test_pinyin, test_tones, test_meaning). A
reading test asks for the meaning, the pinyin or both. With tones not tested, a tone typed or said
wrong, or left out, costs nothing, and neither tone explainers nor tone questions come. A writing test
from the pinyin alone asks for the meaning, so it comes only with meanings tested; one from the meaning
alone comes only with pinyin tested.

Writing a word of two or more characters writes each of them, so each character written rightly in it
(its own stroke score WRITE_RIGHT or more) counts as a practice writing try of each word begun that is
the character alone (他 in 他们), if that word's writing has been passed and it is not on the same page
(_credit). If that passes the word's writing for the day, its writing test waiting in the queue is
dropped. A lesson therefore writes a word of one character after the longer words due with it, and a
page stops before a word that shares a character with a longer word on it. Of the words not due that
fill a round, a word of one character is written only when no longer word written in the round has the
character, unless nothing else is left to test. A new word made of characters already written well
starts its writing from theirs (memory.inherit).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace
from itertools import takewhile
from datetime import date, datetime
from pathlib import Path

from . import course as crs
from . import families as fam
from . import hearing
from . import pinyin as py
from . import sounds as snd
from .memory import KNOWN, Memory, follow_up, lower_mark, passes, right, update
from .settings import Settings
from .store import Example, Store

QUIZ_GAP = 1  # a new word is tested after this many other steps, so at most two intros run together
WRONG_GAP = 2
RIGHT_GAP = 3
# after a try that isn't right, how many times a word comes back in a direction that day; None: until it
# passes (since 2026-12-06; 1 from 2026-12-03)
RETRIES: int | None = None
WELL_WRITTEN = 3  # of the words not due that fill a round, at most this many well learned both ways,
# written from the pinyin or the meaning
WELL_LEARNED = 0.9  # consolidation both ways (four right days each) from which a word is well learned
SIMILAR_GAPS = 3  # the sentences in a test of similar words
PAD_CHARS = 3  # the characters written on the pad at once, at most (a longer word is written alone)
SAID_MAX = 4  # the words said on one page, at most
# the order in which a lesson's pages take turns, and a word's own tests come
ORDER = {"write": 0, "read": 1, "speak": 2, "similar": 3}
TURNS = ("read", "write", "speak")  # the order in which a word being learned is tested each way


@dataclass
class Step:
    # test | intro | similar (a group of similar words taught) | sentence | poem | explain (a tone
    # explainer) | tone | sound (a page on sounds heard as others) | course (the course's current
    # lesson, the last page of the day's round) | done
    kind: str
    ref: str | int | None = None  # a word's id, or for "similar" a group's
    first_test: bool = False
    practice: bool = False
    # read: the characters shown; write: the characters to write; speak: the word to say; similar: a group's gaps to fill;
    # hear (a tone question): the word played and not shown
    direction: str = "read"
    # what a writing test shows: both the pinyin and meanings, "pinyin" or "meaning"; what a speaking
    # test shows: the characters and pinyin ("pinyin") or the characters alone ("hanzi")
    prompt: str = "both"
    follow: bool = False  # a reading test of a word learned today, due again by the clock, or one filling a gap
    # explain (a tone explainer): the syllables whose tone was got wrong
    at: tuple[int, ...] = ()
    # sound: the sounds heard as others in the word, ("initial" or "final", the word's, the one heard)
    sounds: tuple[tuple[str, str, str], ...] = ()
    page: int | None = None  # the page a lesson's test was put on when the lesson was built (`_alternate`)
    clip: str | None = None  # tone, "hear": the clip played, within hearing.FOLDER (its folder is the voice)
    tones: tuple[int, ...] = ()  # tone: the two tones a question of the first stage offers (all five if empty)
    family: str | None = None  # a family test's family (families.py), whose words share its page
    # a practice reading test put on the page of a word written the same way (_with_same_written)
    same_written: bool = False


@dataclass
class Attempt:
    score: float  # from 0 to 1 (memory.py)
    pinyin: str | None = None
    pinyin_ok: bool = False
    meaning: str | None = None
    meaning_ok: float = 0.0  # 1 right, ½ nearly right, 0 wrong
    accepted: bool = False
    duration_ms: int | None = None
    direction: str | None = None  # the direction tested, if not the step's
    chars: tuple[tuple[str, float], ...] = ()  # a writing try's characters, each with its own stroke score
    # a speaking try's sounds heard as others (speaking.Heard.mistaken)
    sounds: tuple[tuple[str, str, str], ...] = ()
    # a writing try's characters written as others you know, (asked for, written) each
    # (LessonWindow._mixed_up): the try isn't counted (answer_group, _mixups_after)
    mixed: tuple[tuple[str, str], ...] = ()


@dataclass
class Outcome:
    passed: bool
    next_test: date | None  # when the word is tested again, if it passed
    again: datetime | None = None  # when a word learned today is read again today, if it passed
    returns: bool = False  # whether a test of the word comes again in this round, if it did not pass
    memory: Memory | None = None  # preview: the word's memory in the direction tested, as the try leaves it


class Session:
    def __init__(self, store: Store, settings: Settings, writing: bool = False, speaking: bool = False):
        self.store = store
        self.settings = settings
        self.writing = writing  # whether writing tests are possible
        self.speaking = speaking  # whether speaking tests are possible
        self.held: dict[str, Step] = {}  # reading tests waiting for the word's writing to pass
        self.day: date = store.study_day()
        self.queue: list[Step] = []
        self.new_today: list[str] = []
        self.words_today: set[str] = set()
        self.tail_built = False
        self.tail_done = 0
        self.catch_up = False
        self._group: list[Step] = []
        self.next_page = 0  # the number for the next page put together (Step.page)
        self.explained: set[str] = set()  # words whose tone explainer has come today
        self.sounds_explained: set[tuple[str, str, str]] = set()  # the sounds whose page has come today
        self.mixups_reviewed: set[str] = set()  # the groups whose page a mix-up has brought today
        self.build()

    def build(self, more: bool = False) -> None:
        """Queue the day's round, or with `more` another round after it (see the top of this file)."""
        s = self.store
        due = s.due(self.day, self.writing, self.speaking)
        random.shuffle(due)
        ways: dict[str, list[str]] = {}
        for w, d in due:
            ways.setdefault(w, []).append(d)
        done = s.is_done(self.day)
        self.catch_up = s.catch_up_day(self.day, len(ways), self.settings.new_per_day)
        new = s.new_ids(self.day, len(ways), self.settings.new_per_day)
        introduced = s.introduced_on(self.day)
        self.new_today = new + [w for w in introduced if w not in new]
        back = s.round_back(self.day)  # set once the day's round has been finished: it is done, or has come back
        tried = s.round_words(self.day, None if more or done else back)
        goal = self.settings.words_per_day
        unfinished = [w for w in ways if w in tried]  # tested in a round today and not yet passed
        room = max(0, goal - len(unfinished)) if more else 0 if done else max(0, goal - len(tried) - len(new))
        similar = s.due_similar(self.day) if more or not done else []
        waiting, similar = s.most_urgent(self.day, {w: d for w, d in ways.items() if w not in tried}, similar, room)
        words = set(unfinished) | set(waiting)
        due = [(w, d) for w, d in due if w in words]
        written_with = {c for w, d in due if d == "write" and len(s.hanzi(w)) > 1 for c in s.hanzi(w)}
        # writing first, a word of one character after the longer words due with its character
        due.sort(key=lambda d: (ORDER[d[1]], d[1] == "write" and s.hanzi(d[0]) in written_with))
        written = {w for w, d in due if d == "write"}
        self.held = {w: Step("test", w) for w, d in due if d == "read" and w in written}
        steps = [
            Step("test", w, first_test=d == "read" and w in introduced and not s.attempts(w, self.day), direction=d,
                 prompt=self._shown(w, d))
            for w, d in due if not (d == "read" and w in written)
        ]
        if more:
            steps += self._fillers(room - len(waiting) - len(similar), words | set(new), steps)
        late = set(s.late_characters())  # overdue: their compound is begun (喜 and 欢 of 喜欢)
        self.queue = [Step("intro", w) for w in new if w in late] + self._alternate(steps)
        self.queue += [Step("intro", w) for w in new if w not in late]
        self.queue += [self._similar_step(g) for g in similar]
        if more or not done:
            self.queue += self._family_steps()
        self.words_today = {st.ref for st in steps} | set(self.held) | set(new) | set(similar)
        if not (more or done):  # the day's round counts the words it has passed already
            self.words_today |= tried - set(ways)
        # the sentences, poems and course's lesson come once a day, in its first round
        self.tail_built = done or more or back is not None
        self.tail_done = 0
        self.queue_follow_ups()

    def _family_steps(self) -> list[Step]:
        """The pages of the family tests due today (families.py): each family's words as practice
        reading tests sharing a page."""
        out = []
        for f in fam.due(self.store, self.day):
            out += [Step("test", w, practice=True, family=f.id) for w in fam.test_words(self.store, f, self.day)]
        return out

    def next_round(self) -> int:
        """Another round after the day's (`build`); returns how many words it tests."""
        self.build(more=True)
        return self.words_left

    def _fillers(self, n: int, taken: set[str], steps: list[Step]) -> list[Step]:
        """Tests of up to `n` learned words not among `taken` or `steps`, for a round with room left:
        up to WELL_WRITTEN words well learned both ways, written from the pinyin or the meaning, then
        words drawn at random, each tested the way drawn (see the top of this file)."""
        if n <= 0:
            return []
        taken = taken | {st.ref for st in steps}
        reading = {m.word_id: m for m in self.store.all_memory() if m.learned and m.word_id not in taken}
        writing = {m.word_id: m for m in self.store.all_memory("write")} if self.writing else {}
        speaking = {m.word_id: m for m in self.store.all_memory("speak")} if self.speaking else {}
        well = [w for w in reading if self.writing and self._well_learned(w)]
        random.shuffle(well)
        out: list[Step] = []
        for w in well:
            if len(out) == min(n, WELL_WRITTEN):
                break
            prompt = self._prompt(w)
            if prompt != "both":
                out.append(Step("test", w, direction="write", prompt=prompt))
        tried = {d: self.store.try_counts(self.day, d) for d in TURNS}

        def wants(wid: str) -> dict[str, float]:
            """How much a test of the word is wanted in each direction it can be tested."""
            ways = {"read": self._want(reading[wid], "read", tried["read"].get(wid, 0))}
            if wid in writing and self.store.writing_counts(reading[wid]):
                ways["write"] = self._want(writing[wid], "write", tried["write"].get(wid, 0))
            if wid in speaking and self.store.speaking_counts(reading[wid]):
                ways["speak"] = self._want(speaking[wid], "speak", tried["speak"].get(wid, 0))
            return ways

        want = {w: wants(w) for w in reading if w not in {st.ref for st in out}}
        # each word drawn by how much it is wanted in all, then its direction by how much each way
        picks = [(w, draw(want[w])[0]) for w in draw({w: sum(ways.values()) for w, ways in want.items()})]
        for w, direction in self._apart(steps + out, picks, n - len(out)):
            out.append(Step("test", w, direction=direction, prompt=self._shown(w, direction)))
        return out

    def _alternate(self, steps: list[Step]) -> list[Step]:
        """A lesson's tests (`steps`, each way in the order they come) put on pages that take turns
        between writing, reading and speaking, in that order, skipping a way with no test ready. A
        page holds 1 to as many tests as a page of its kind holds (`group`), at random, and a word's
        speaking test is ready only once its writing and reading tests are on earlier pages."""
        piles = {d: [st for st in steps if st.direction == d] for d in ORDER}
        out: list[Step] = []
        kinds = [d for d in ORDER if d != "similar"]
        turn = len(kinds) - 1  # so that writing comes first
        while any(piles.values()):
            before = {st.ref for d in ("write", "read") for st in piles[d]}
            ready = {d: [st for st in piles[d] if d != "speak" or st.ref not in before] for d in kinds}
            for k in range(1, len(kinds) + 1):
                kind = kinds[(turn + k) % len(kinds)]
                if ready[kind]:
                    turn = (turn + k) % len(kinds)
                    break
            else:  # nothing but tests of similar words (none are put here) left
                return out + piles["similar"]
            size = random.randint(1, self._most(kind))
            page: list[Step] = []
            for st in ready[kind]:
                if len(page) == size or (kind == "write" and not self._pad_takes(st.ref, page)):
                    break
                page.append(st)
            for st in page:
                piles[kind].remove(st)
                out.append(replace(st, page=self.next_page))
            self.next_page += 1
        return out

    def _release(self, steps: list[Step]) -> None:
        """Queue the reading tests let out of `held` (their words' writing passed) as a page of their
        own, at the first place RIGHT_GAP steps ahead or more that is between two pages and has no
        reading test on either side, so that the kinds go on taking turns; else at the end."""
        if not steps:
            return
        q = self.queue

        def kind(i: int) -> str | None:
            return q[i].direction if 0 <= i < len(q) and q[i].kind == "test" else None

        at = next((i for i in range(min(RIGHT_GAP, len(q)), len(q))
                   if self._between_pages(i) == i and kind(i - 1) != "read" and kind(i) != "read"), len(q))
        q[at:at] = [replace(st, page=self.next_page) for st in steps]
        self.next_page += 1

    # ------------------------------------------------------------ progress counters
    @property
    def words_left(self) -> int:
        return len({st.ref for st in self.queue if st.kind in ("test", "intro") and st.direction != "similar"}
                   | set(self.held))

    @property
    def similar_left(self) -> int:
        """Groups of similar words still to teach or pass today."""
        return len({st.ref for st in self.queue if st.kind == "similar" or st.direction == "similar"})

    @property
    def new_left(self) -> int:
        return sum(1 for st in self.queue if st.kind == "intro")

    @property
    def progress(self) -> float:
        """Share of today's lesson done: words and groups of similar words passed, then sentences,
        poems and the course's lesson."""
        words_done = len(self.words_today) - self.words_left - self.similar_left
        if self.tail_built:
            tail_left = sum(1 for st in self.queue if st.kind in ("sentence", "poem", "course"))
        else:
            tail_left = max(0, self.settings.sentences_per_day - self.store.sentences_done(self.day))
        total = len(self.words_today) + self.tail_done + tail_left
        return (words_done + self.tail_done) / total if total else 1.0

    # ------------------------------------------------------------ stepping
    def current(self) -> Step:
        if not self.queue and not self.tail_built:
            self._build_tail()
        if not self.queue:
            self.queue_follow_ups()
        if not self.queue:
            if not self.store.is_done(self.day):
                self.store.complete_day(self.day)
            return Step("done")
        self._bring_characters()
        self._bring_other_readings()
        return self.queue[0]

    def _bring_characters(self) -> None:
        """Before the new-word page of a word of two or more characters, the pages of the words that
        are its characters as it reads them, not yet begun (Store.characters_of: 喜 xǐ and 欢 huān
        before 喜欢, 些 before 这些), on top of the day's new words (extra_new); one already waiting
        as a new word comes forward. They are owed with the compound (Store.owe_companions), so that
        after a restart they and then the compound are the next new words. Their request of
        2026-12-11, when 喜欢 came without 欢: "huan5 should have come first"."""
        if self.queue[0].kind != "intro" or len(self.store.hanzi(self.queue[0].ref)) < 2:
            return
        lead = self.queue[0].ref
        words = self.store.characters_of(lead)
        if not words:
            return
        waiting = [st for st in self.queue if st.kind == "intro" and st.ref in words]
        self.queue = [st for st in self.queue if not any(st is w for w in waiting)]
        fresh = [wid for wid in words if wid not in {st.ref for st in waiting}]
        self.store.owe_companions(words, lead, self.day)
        if fresh:
            self.store.add_extra_new(self.day, len(fresh))
            self.new_today += fresh
            self.words_today |= set(fresh)
        self.queue[:0] = [Step("intro", wid) for wid in words]
        self._group = []

    def _bring_other_readings(self) -> None:
        """Before a page of reading tests, the new-word page of each word not begun that is
        written as a word on it, at the HSK levels reached (Store.other_readings_of: 地 dì, earth,
        before a test of 地 de, -ly), so that no test shows characters alone that may be another
        word you were not asked for; the page then reads both (_with_same_written). Such a word
        comes without being asked for, on top of the day's new words (extra_new), and one already
        waiting as a new word comes forward.

        Their request of 2026-12-04, twice. The first answer made these words the next new words,
        which only Learn 1 more word brought; they asked for none that evening, and 地 de was
        tested alone again, with "particle" under it."""
        if self.queue[0].kind != "test" or self.queue[0].direction != "read":
            return
        ahead = takewhile(lambda st: st.kind == "test" and st.direction == "read", self.queue[:self._most("read")])
        if not any(self.store.other_readings_of(st.ref) for st in ahead):
            return  # the usual case, decided without putting the page together
        needed = list(dict.fromkeys(wid for st in self.group() for wid in self.store.other_readings_of(st.ref)))
        if not needed:
            return
        waiting = [st for st in self.queue if st.kind == "intro" and st.ref in needed]
        self.queue = [st for st in self.queue if not any(st is w for w in waiting)]
        fresh = [wid for wid in needed if wid not in {st.ref for st in waiting}]
        if fresh:
            self.store.add_extra_new(self.day, len(fresh))
            self.new_today += fresh
            self.words_today |= set(fresh)
        self.queue[:0] = [Step("intro", wid) for wid in needed]
        self._group = []

    def _build_tail(self) -> None:
        s = self.store
        self.tail_built = True
        n = self.settings.sentences_per_day - s.sentences_done(self.day)
        for sent in s.choose_sentences(n, self.new_today):
            self.queue.append(Step("sentence", sent.id))
        for poem in s.new_poems(self.day):
            self.queue.append(Step("poem", poem.id))
        if self.course_lesson() is not None:
            self.queue.append(Step("course"))

    def course_lesson(self) -> crs.Unit | None:
        """The course's lesson that ends the day's first round: its current one (course.current), with
        tones tested, unless the course was already practised today."""
        if not self.settings.test_tones or self.store.course_tried(self.day):
            return None
        return crs.current(self.store, can_say=self.speaking)

    def finish_course(self) -> None:
        step = self.queue.pop(0)
        assert step.kind == "course"
        self.tail_done += 1
        if not self.queue:
            self.current()

    def queue_follow_ups(self) -> int:
        """Put a reading test of each word learned today that is due to be read again now
        (Store.follow_ups_due) at the front of the queue, the longest due first; returns how many.
        A word with a test waiting is left until that test is done."""
        waiting = {st.ref for st in self.queue if st.kind in ("test", "intro")} | set(self.held)
        steps = [Step("test", w, practice=True, follow=True)
                 for w in self.store.follow_ups_due(self.day) if w not in waiting]
        self.queue[:0] = steps
        self.words_today |= {st.ref for st in steps}
        return len(steps)

    def _fill(self, again: list[tuple[int, Step]]) -> None:
        """Queue reading tests of other words where the queue is too short for the gap before a
        reading test that comes back, so that the test isn't taken again within seconds. They are
        the words learned today that are due to be read again now (the longest due first), then
        words drawn at random as for the words that fill a round (`_want`). A test that fills a gap gets none
        filled for it when it comes back."""
        need = max((gap for gap, st in again if st.direction == "read" and not st.follow), default=0)
        need -= len(self.queue)
        if need <= 0:
            return
        waiting = {st.ref for st in self.queue} | set(self.held) | {st.ref for _, st in again}
        words = {m.word_id: m for m in self.store.all_memory() if m.learned and m.word_id not in waiting}
        soon = [w for w in self.store.follow_ups_due(self.day) if w in words]
        read = self.store.try_counts(self.day)
        ids = soon + draw({w: self._want(m, "read", read.get(w, 0)) for w, m in words.items() if w not in soon})
        self.queue += [Step("test", w, practice=True, follow=True) for w in ids[:need]]
        self.words_today |= set(ids[:need])

    def _advance(self) -> None:
        self.tail_done += 1
        self.queue.pop(0)
        if not self.queue:
            self.current()  # completes the day

    def finish_intro(self) -> None:
        step = self.queue[0]
        assert step.kind == "intro"
        self.store.introduce(step.ref, self.day)
        self.queue.pop(0)
        self.queue.insert(self._between_pages(min(QUIZ_GAP, len(self.queue))), Step("test", step.ref, first_test=True))
        self._bring_companions(step.ref)

    def _bring_companions(self, lead: str) -> None:
        """After the page of a compound with a character in no other word begun, the pages of the
        words that come with it (Store.companions_of: 那些, 一些 and 有些 with 这些), on top of the
        day's new words (extra_new); one already waiting as a new word comes forward. Their request
        of 2026-12-08. The character's own word comes before the compound (_bring_characters)."""
        words = self.store.companions_of(lead)
        if not words:
            return
        waiting = [st for st in self.queue if st.kind == "intro" and st.ref in words]
        self.queue = [st for st in self.queue if not any(st is w for w in waiting)]
        fresh = [wid for wid in words if wid not in {st.ref for st in waiting}]
        if fresh:
            self.store.owe_companions(fresh, lead, self.day)
            self.store.add_extra_new(self.day, len(fresh))
            self.new_today += fresh
            self.words_today |= set(fresh)
        self.queue[:0] = [Step("intro", wid) for wid in words]
        self._group = []

    # ------------------------------------------------------------ similar words
    def _similar_step(self, group_id: str) -> Step:
        """The group's page, if it has not taught all the group's learned words or the group has
        no test (no examples), else its test."""
        s = self.store
        if s.taught(group_id) != s.similar_words(group_id) or not s.similar_group(group_id).examples:
            return Step("similar", group_id)
        return Step("test", group_id, direction="similar",
                    first_test=not s.memory(group_id, "similar").learned and not s.tries(group_id, self.day, "similar"))

    def _new_similar(self) -> None:
        """Queue the page of each group a word just learned has begun or joined (the page's test
        then takes the place of any test of the group waiting)."""
        for g in self.store.due_similar(self.day):
            if (self.store.taught(g) != self.store.similar_words(g)
                    and not any(st.ref == g and st.kind == "similar" for st in self.queue)):
                self.queue.append(Step("similar", g))
                self.words_today.add(g)

    def finish_similar(self) -> None:
        """The group's page has been read: its test follows after QUIZ_GAP steps, in place of any
        test of the group already waiting, unless the group has no test (no examples)."""
        step = self.queue[0]
        assert step.kind == "similar"
        self.store.teach(step.ref, self.store.similar_words(step.ref), self.day)
        self.queue = [st for st in self.queue[1:] if st.ref != step.ref]
        if not self.store.similar_group(step.ref).examples:
            return
        first = not self.store.memory(step.ref, "similar").learned
        self.queue.insert(self._between_pages(min(QUIZ_GAP, len(self.queue))),
                          Step("test", step.ref, first_test=first, direction="similar"))

    def gaps(self, group_id: str) -> list[tuple[Example, list[str]]]:
        """SIMILAR_GAPS of the group's sentences at random, each with the learned words that fill
        its gap (of those the sentence lists), among them one that only that word fits for each
        word that has one; of a group of look-alike characters, a word for each
        character and then others up to SIMILAR_GAPS, all of them words you have learned. A
        character you have learned in no word of two characters or more is asked for as the word
        it is alone (Store.shape_examples), or else in a course word that has a meaning and only
        characters you have learned; with neither, it is not asked for."""
        ids = self.store.similar_words(group_id)
        hanzi = {self.store.word(w).hanzi: w for w in ids}
        group = self.store.similar_group(group_id)
        usable = []
        for ex in group.examples:
            fits = [hanzi[h] for h in ex.parts()[1] if h in hanzi]
            if fits:
                usable.append((ex, fits))
        if group.kind != "shape":
            # a sentence that only that word fits for each word first, where there is one, so that
            # no word goes untested (their request of 2026-12-10: 真 was almost never the answer)
            own = [random.choice(alone) for w in ids
                   if (alone := [u for u in usable if u[1] == [w]])][:SIMILAR_GAPS]
            rest = [u for u in usable if not any(u is o for o in own)]
            picked = own + random.sample(rest, min(SIMILAR_GAPS - len(own), len(rest)))
            random.shuffle(picked)
            return picked
        # Look-alike characters: a word for each character first, so that every one is asked about.
        # A word not learned yet can only be guessed, so it is asked for only where a character has
        # no learned word. (Until 2026-12-04 the words were drawn at random from the examples, and a
        # test of 做 and 作 asked for 做法, 作用 and 动作 with 做到 and 工作 learned.)
        def learned(u) -> bool:
            mem = self.store.memory(u[0].word) if u[0].word else None
            return mem is not None and mem.learned

        # A course word stands in only if it can be worked out: until 2026-12-06 any did, and 很 was
        # asked for in 很难说, which has no meaning in the course, with 难 not learned (their report).
        known = self.store.learned_chars()

        def workable(u) -> bool:
            return bool(u[0].en) and set(u[0].filled(u[0].parts()[1][0])[0]) <= known

        own = [u for u in usable if learned(u)]
        first = []
        for w in ids:
            pool = [u for u in own if u[1] == [w]] or [u for u in usable if u[1] == [w] and workable(u)]
            if pool:
                first.append(random.choice(pool))
        rest = [u for u in own if u not in first]
        random.shuffle(rest)
        picked = first + rest[:max(0, SIMILAR_GAPS - len(first))]
        random.shuffle(picked)
        return picked

    def _plan(self, step: Step, score: float, direction: str) -> tuple[Memory, bool]:
        """The word's memory in the direction tested after this answer, and whether the answer
        passes the word that way (a right try at a test that reads a word again or fills a gap
        always does)."""
        if direction == "write":
            mem = self.store.writing_start(step.ref, self.day)
        else:
            mem = self.store.memory(step.ref, direction)
        earlier = self.store.tries(step.ref, self.day, direction)
        lower = lower_mark(direction)
        return mem, update(mem, earlier, score, self.day, step.practice, lower) or (step.follow and right(score, lower))

    def _credit(self, wid: str, chars: tuple[tuple[str, float], ...], on_page: set[str]) -> list[str]:
        """Count each character written right in the word `wid` of two or more characters (`chars`:
        each with its own stroke score) as a practice writing try of each word begun that is the
        character alone, if that word's writing has been passed and it is not one of `on_page`.
        Returns the words whose writing that passes for the day."""
        if len(self.store.hanzi(wid)) < 2:
            return []
        worst: dict[str, float] = {}
        for ch, score in chars:  # a character written twice (谢谢) counts by the worse
            worst[ch] = min(score, worst.get(ch, 1.0))
        passed = []
        for ch, score in worst.items():
            if not right(score, writing=True):
                continue
            for single in self.store.alone(ch):
                mem = self.store.memory(single, "write")
                if single in on_page or not mem.learned:
                    continue
                ok = update(mem, self.store.tries(single, self.day, "write"), score, self.day, practice=True,
                            writing=True)
                self.store.record_attempt(single, self.day, score, practice=True, direction="write", via=wid)
                self.store.save_memory(mem, "write")
                if ok:
                    passed.append(single)
        return passed

    def _learning(self, wid: str) -> bool:
        """Whether the word is being learned: not passed by reading before today."""
        mem = self.store.memory(wid)
        return not mem.learned or mem.learned_on(self.day)

    def _left(self, wid: str, direction: str) -> bool:
        """Whether the word is still to pass its test in this direction today. A word not yet
        passed by reading has only its reading left: its writing and its speaking count once it
        has been (Store.writing_counts, speaking_counts), and the lesson window gives no other
        test of it till then (LessonWindow._can_write, _can_speak).

        Until 2026-12-04 its writing was left from the start. With a pen display, a new word
        missed at reading therefore came back as a writing test, which the window gave as a
        reading test: of that word alone, though a word written the same way was begun (地 dì
        without 地 de), and again after every miss, because no try at writing was ever on record
        to use up its tries (_spent)."""
        reading = self.store.memory(wid)
        if direction == "write" and not (self.writing and self.store.writing_counts(reading)):
            return False
        if direction == "speak" and not (self.speaking and self.store.speaking_counts(reading)):
            return False
        return self.store.memory(wid, direction).due(self.day)

    def _turn(self, wid: str, direction: str) -> str | None:
        """The direction of the next test of a word being learned, after a try in `direction`: the
        next way in TURNS that the word is still to pass today and has tries left in (`_spent`), and
        the same way only if no other is left; None once there is none."""
        at = TURNS.index(direction)
        ways = TURNS[at + 1:] + TURNS[:at + 1]
        return next((d for d in ways if self._left(wid, d) and not self._spent(wid, d)), None)

    def _spent(self, wid: str, direction: str, practice: bool = False, score: float | None = None) -> bool:
        """Whether the word has had its tries in a direction today: RETRIES more after the first that
        wasn't right (of lesson tries, or with `practice` of practice tries); with `score`, whether
        it will have had them after a try with that score, not yet on record. Never, with RETRIES
        None: the word comes back until it passes."""
        if RETRIES is None:
            return False
        scores = [s for s, p in self.store.tries(wid, self.day, direction) if p == practice]
        if score is not None:
            scores.append(score)
        lower = lower_mark(direction)
        first = next((k for k, s in enumerate(scores) if not right(s, lower)), None)
        return first is not None and len(scores) - first > RETRIES

    def _well_learned(self, wid: str) -> bool:
        reading = self.store.memory(wid)
        return (reading.consolidation >= WELL_LEARNED and self.store.writing_counts(reading)
                and self.store.memory(wid, "write").consolidation >= WELL_LEARNED)

    def _prompt(self, wid: str) -> str:
        """What a writing test of the word shows: the pinyin and meanings ("both"), or for a word
        well learned both ways one of them at random ("pinyin" or "meaning"), of those that leave
        no doubt which word it means and ask for something tested (the meaning, for "pinyin")."""
        if not self._well_learned(wid):
            return "both"
        asks = {"pinyin": self.settings.test_meaning, "meaning": self.settings.test_pinyin}
        clear = [shown for shown in ("pinyin", "meaning") if asks[shown] and self.store.clear_from(wid, shown)]
        return random.choice(clear) if clear else "both"

    def _spoken_from(self, wid: str) -> str:
        """What a speaking test of the word shows: its characters and pinyin ("pinyin"), so that
        only saying it is tested, until its speaking is known (consolidation KNOWN: two right
        days), and from then on its characters alone ("hanzi"), so that its reading is too."""
        return "hanzi" if self.store.memory(wid, "speak").consolidation >= KNOWN else "pinyin"

    def _shown(self, wid: str, direction: str) -> str:
        """A test's `prompt`: what a writing or a speaking test of the word shows."""
        return {"write": self._prompt, "speak": self._spoken_from}.get(direction, lambda _wid: "both")(wid)

    def preview(self, step: Step, score: float, direction: str | None = None, counted: bool = True) -> Outcome:
        """What answer_group will make of a try with this score: a try not `counted` (a character
        written as another, Attempt.mixed) leaves the word's memory as it is and doesn't bring it
        back."""
        direction = direction or step.direction
        if not counted:
            return Outcome(False, None, memory=self.store.memory(step.ref, direction))
        mem, passed = self._plan(step, score, direction)
        if not passed:
            return Outcome(False, None, returns=self._returns(step, score, direction), memory=mem)
        again = None
        if direction == "read" and mem.learned_on(self.day):
            now = self.store.now()
            again = follow_up(self.store.reading_times(step.ref, self.day) + [(now, score)])
            if again is not None and again >= self.store.day_end(self.day):
                again = None
        return Outcome(True, mem.next_test(), again, memory=mem)

    def regrade(self, step: Step, attempt_id: int, direction: str, score: float, meaning_ok: float,
                accepted: bool) -> Outcome:
        """A try already on record counted again, its meaning accepted on a result page looked back at
        (since 2026-12-08, at their request): the record takes the new marks, the word's memory that
        way is worked out again from where the day began and the day's tries, and once the word passes,
        a test of it that the miss brought back, and not yet on the page, leaves the round."""
        self.store.regrade_attempt(attempt_id, score, meaning_ok, accepted)
        mem = self.store.memory(step.ref, direction)
        if mem.start is not None and mem.start.day == self.day:
            mem.half_life, mem.days, mem.last_day = mem.start.half_life, mem.start.days, mem.start.last_day
        tries = self.store.tries(step.ref, self.day, direction)
        lower = lower_mark(direction)
        for i, (s, practice) in enumerate(tries):
            update(mem, tries[:i], s, self.day, practice, lower)
        self.store.save_memory(mem, direction)
        learned = mem.start.learned if mem.start is not None else mem.learned
        passed = (passes([s for s, p in tries if p == step.practice], learned or step.practice, lower)
                  or (step.follow and right(score, lower)))
        if passed:
            on_page = {id(st) for st in self.group()}
            for i, st in enumerate(self.queue):
                if (id(st) not in on_page and st.kind == "test" and st.ref == step.ref and st.direction == direction
                        and st.practice == step.practice and not st.follow and not st.family and not st.same_written):
                    del self.queue[i]
                    break
            again = None
            if direction == "read" and mem.learned_on(self.day):
                again = follow_up(self.store.reading_times(step.ref, self.day))
                if again is not None and again >= self.store.day_end(self.day):
                    again = None
            return Outcome(True, mem.next_test(), again, memory=mem)
        returns = step.ref in self.held or any(st.kind == "test" and st.ref == step.ref for st in self.queue)
        return Outcome(False, None, returns=returns, memory=mem)

    def _returns(self, step: Step, score: float, direction: str) -> bool:
        """Whether a test of the word comes again in this round after a try with this score that
        does not pass it, as answer_group will have it: the word has tries left that way (_spent),
        or, being learned, another way to be tested; or another test of it is waiting. A word on a
        family's page, or on the page of a word written the same way, is not brought back for it."""
        waiting = step.ref in self.held or any(st.kind == "test" and st.ref == step.ref and st is not step
                                                for st in self.queue)
        spent = self._spent(step.ref, direction, step.practice, score)
        if not step.practice and direction != "similar" and self._learning(step.ref):
            other = any(d != direction and self._left(step.ref, d) and not self._spent(step.ref, d) for d in TURNS)
            return waiting or other or not spent
        return waiting or not (step.family or step.same_written or spent)

    # ------------------------------------------------------------ groups of tests
    def max_group(self) -> int:
        """The most words one page tests: √(words learned so far), at least 1."""
        return max(1, math.isqrt(sum(1 for m in self.store.all_memory() if m.learned)))

    def _most(self, direction: str) -> int:
        """The most tests a page of tests in this direction holds: max_group(), PAD_CHARS at most
        for writing (words of one character) and SAID_MAX for speaking, and one group of similar
        words."""
        return {"similar": 1, "write": min(PAD_CHARS, self.max_group()),
                "speak": min(SAID_MAX, self.max_group())}.get(direction, self.max_group())

    def group(self) -> list[Step]:
        """The tests on the current page: the tests put on the page of the first when the lesson
        was built (`_alternate`), or else the next 1 to `_most` tests in the queue, at random; all
        in the same direction and, for writing, showing the same, and words the pad takes together
        (`_pad_takes`)."""
        if not self.queue or self.queue[0].kind != "test":
            return []
        g = self._group
        if not g or len(g) > len(self.queue) or any(a is not b for a, b in zip(g, self.queue)):
            first = self.queue[0]
            most = self._most(first.direction)
            size = most if first.page is not None else random.randint(1, most)
            if first.family:  # a family's words, all on one page
                size = sum(1 for _ in takewhile(lambda st: st.family == first.family, self.queue))
            alike = takewhile(
                lambda st: (st.kind == "test" and st.direction == first.direction and st.prompt == first.prompt
                            and st.practice == first.practice and st.follow == first.follow
                            and st.page == first.page and st.family == first.family),
                self.queue)
            self._group = []
            for st in alike:
                if len(self._group) == size or (st.direction == "write" and not self._pad_takes(st.ref, self._group)):
                    break
                self._group.append(st)
            self._group = self._with_same_written(self._group)
        return self._group

    def _with_same_written(self, page: list[Step], kind: str | None = None) -> list[Step]:
        """A page of reading tests, or of speaking tests showing the characters alone, with the
        tests of the words begun that are written as a word on it (Store.same_written; for
        speaking, if their speaking counts), since the characters alone don't say which of them is
        meant (倒 is dǎo, to fall, and dào, to pour). Such a word's own test that way comes onto
        the page, from later in the queue or from the reading tests held for its writing. One with
        no test of its own gets a practice one that doesn't come back (Step.same_written), on the
        day's first test that way of the word it is written as. On a repeat test of that word (it
        has been tested that way today, Store.tried) it gets none: the page shows it filled in
        (shown_with). With `kind`, the page is taken as one of that kind (read_instead).

        Their requests of 2026-12-04: first, that the words be tested on one page; then, when
        地 dì came back alone after a miss, that a repeat test show them all, with those not
        tested again filled in. The lesson window takes the answers, or what is said, in any
        order (LessonWindow._matched, _judge_next)."""
        if not page:
            return page
        kind = kind or page[0].direction
        prompt = "both" if kind == "read" else page[0].prompt
        if not (kind == "read" or (kind == "speak" and prompt == "hanzi")):
            return page
        on = {st.ref for st in page}
        added: list[Step] = []
        for st in page:
            repeat = self.store.tried(st.ref, self.day, kind)
            for other in self.store.same_written(st.ref):
                if other in on or (kind == "speak" and not (
                        self.speaking and self.store.speaking_counts(self.store.memory(other)))):
                    continue
                later = next((k for k in range(len(page), len(self.queue)) if self.queue[k].kind == "test"
                              and self.queue[k].ref == other and self.queue[k].direction == kind), None)
                if later is not None:
                    step = self.queue.pop(later)
                elif kind == "read" and other in self.held:
                    step = self.held.pop(other)
                elif repeat:
                    continue  # shown filled in
                else:
                    step = Step("test", other, practice=True, direction=kind, same_written=True)
                on.add(other)
                # shown as the page shows its words: a speaking test's pinyin would say which is which
                added.append(replace(step, page=page[0].page, family=page[0].family, prompt=prompt))
        self.queue[len(page):len(page)] = added
        return page + added

    def shown_with(self, page: list[Step], kind: str | None = None) -> list[str]:
        """The words begun that are written as a word on a page of reading tests, or of speaking
        tests showing the characters alone (given as `kind`, if not the page's own), and are not
        tested on it, in course order. The lesson window shows each of them filled in, so that
        every word the characters may be is on the page (_with_same_written)."""
        if not page:
            return []
        kind = kind or page[0].direction
        if not (kind == "read" or (kind == "speak" and page[0].prompt == "hanzi")):
            return []
        on = {st.ref for st in page}
        return list(dict.fromkeys(other for st in page for other in self.store.same_written(st.ref) if other not in on))

    def read_instead(self) -> list[Step]:
        """The current page as the lesson window gives it where it cannot give the page's writing
        or speaking tests (the pen display or the microphone has gone since the round was built):
        as reading tests, with the tests of the words written as a word on it, as any page of
        reading tests has (_with_same_written)."""
        self._group = self._with_same_written(self.group(), "read")
        return self._group

    def _between_pages(self, at: int) -> int:
        """The first place in the queue from `at` on that doesn't split a page put together when
        the lesson was built, or a family's page. (Until 2026-12-04 a new word's first test went
        in after one step whatever that step was, so after Learn 1 more word a family's first word
        came on a page of its own, then the new word, then the rest of the family.)"""
        q = self.queue

        def together(a: Step, b: Step) -> bool:
            return (a.page is not None and a.page == b.page) or (a.family is not None and a.family == b.family)

        while 0 < at < len(q) and together(q[at], q[at - 1]):
            at += 1
        return at

    def _pad_takes(self, wid: str, steps: list[Step]) -> bool:
        """Whether the word can be written on the pad with those of `steps`: it shares no character
        with them (`_shares`), and together they have PAD_CHARS characters at most, so that the
        pad's boxes stay big. A word alone is always taken, however long."""
        if not steps:
            return True
        chars = len(self.store.hanzi(wid)) + sum(len(self.store.hanzi(st.ref)) for st in steps)
        return chars <= PAD_CHARS and not self._shares(wid, steps)

    def _shares(self, wid: str, steps: list[Step]) -> bool:
        """Whether the word is one character of a longer word among `steps`, or a longer word
        with the character of a word of one character among them."""
        h = self.store.hanzi(wid)
        for st in steps:
            other = self.store.hanzi(st.ref)
            if (len(h) == 1 and len(other) > 1 and h in other) or (len(other) == 1 and len(h) > 1 and other in h):
                return True
        return False

    def _want(self, mem: Memory, direction: str, tries_today: int) -> float:
        """How much a test of the memory's word in this direction is wanted, for a word not due: how far its
        score may fall short of 100% (1 − the low end of its range), divided by one more than the
        tries at it in that direction today."""
        return (1 - self.store.score_range(mem, direction, self.day)[0]) / (1 + tries_today)

    def _apart(self, steps: list[Step], picks: list[tuple[str, str]], room: int) -> list[tuple[str, str]]:
        """The first `room` of `picks` ((word, direction) each, in order) for a round that already
        has `steps`, leaving out the writing of a word of one character whose character a
        longer word written in the round has, unless nothing else is left."""
        s, later = self.store, set()
        while True:
            chosen = [p for p in picks if p[0] not in later][:room]
            written = [st.ref for st in steps if st.direction == "write"] + [w for w, d in chosen if d == "write"]
            covered = {c for w in written if len(s.hanzi(w)) > 1 for c in s.hanzi(w)}
            more = {w for w, d in chosen if d == "write" and len(s.hanzi(w)) == 1 and s.hanzi(w) in covered}
            if not more:
                return (chosen + [p for p in picks if p[0] in later])[:room]
            later |= more

    def answer_group(self, attempts: list[Attempt]) -> list[Outcome]:
        """Record the tries on the current page's tests, one per word, in the group's order."""
        steps = self.group()
        assert steps and len(attempts) == len(steps)
        outcomes, again, released, credited = [], [], [], []
        on_page = {st.ref for st in steps}
        for step, a in zip(steps, attempts):
            direction = a.direction or step.direction
            if direction == "write" and a.mixed:
                # A character written as another you know is no try at the word: nothing is recorded
                # and no writing test of it comes again; the two characters' page follows instead
                # (_mixups_after). Its other characters written right still count for their own words.
                credited += self._credit(step.ref, a.chars, on_page)
                turn = self._turn(step.ref, direction) if not step.practice and self._learning(step.ref) else None
                if turn not in (None, direction):
                    again.append((RIGHT_GAP, Step("test", step.ref, direction=turn, prompt=self._shown(step.ref, turn))))
                if step.ref in self.held:
                    released.append(self.held.pop(step.ref))
                outcomes.append(Outcome(False, None, memory=self.store.memory(step.ref, direction)))
                continue
            mem, passed = self._plan(step, float(a.score), direction)
            self.store.record_attempt(step.ref, self.day, float(a.score), a.pinyin, a.pinyin_ok, a.meaning,
                                      a.meaning_ok, a.accepted, a.duration_ms, practice=step.practice,
                                      direction=direction, chars=a.chars if direction == "write" else ())
            self.store.save_memory(mem, direction)
            if direction == "write":
                credited += self._credit(step.ref, a.chars, on_page)
            gap = RIGHT_GAP if right(a.score, lower_mark(direction)) else WRONG_GAP
            before = len(again)
            if not step.practice and direction != "similar" and self._learning(step.ref):
                # reading, writing and speaking take turns; a try that doesn't pass it brings it back
                # the same way, even once its memory has passed that way today (in a later round)
                spent = self._spent(step.ref, direction)
                if turn := self._turn(step.ref, direction) or (None if passed or spent else direction):
                    again.append((gap, Step("test", step.ref, direction=turn, prompt=self._shown(step.ref, turn))))
            elif not passed and not step.family and not step.same_written and not self._spent(step.ref, direction,
                                                                                              step.practice):
                again.append((gap, Step("test", step.ref, practice=step.practice, direction=direction,
                                        prompt=step.prompt if direction == step.direction else "both",
                                        follow=step.follow)))
            elif direction == "write" and step.ref in self.held:
                released.append(self.held.pop(step.ref))
            back = len(again) > before or any(st.ref == step.ref for st in released) or any(
                st.kind == "test" and st.ref == step.ref for st in self.queue[len(steps):])
            outcomes.append(Outcome(passed, mem.next_test() if passed else None, returns=not passed and back))
        del self.queue[:len(steps)]
        self._group = []
        if steps[0].family and (f := fam.find(self.store, steps[0].family)):
            self.store.family_tested(f.id, list(f.words), self.day)
        for wid in credited:  # written right in a longer word: its own writing test is done for the day
            # a word being learned that is still to pass its reading has that test in its turn
            reading = [Step("test", wid)] if self._learning(wid) and self._left(wid, "read") else []
            self.queue = [new for st in self.queue
                          for new in (reading if st.ref == wid and st.direction == "write" else [st])]
            if wid in self.held:
                released.append(self.held.pop(wid))
        if again and not self.tail_built and len(self.queue) < max(gap for gap, _ in again):
            self._build_tail()  # the sentences and poems, so that the test doesn't come straight back
        self._fill(again)
        last = -1
        for i, (gap, step) in enumerate(sorted(again, key=lambda g: g[0])):
            last = max(last + 1, self._between_pages(min(gap + i, len(self.queue))))
            self.queue.insert(last, step)
        self._release(released)
        if not steps[0].practice and any(st.direction == "read" for st in steps):
            self._new_similar()
        if steps[0].direction != "similar":
            self._tones_after(steps, attempts)
            self._sounds_after(steps, attempts)
            self._mixups_after(attempts)
        if not self.queue:
            self.current()
        return outcomes

    # ------------------------------------------------------------ tones
    def _tones_after(self, steps: list[Step], attempts: list[Attempt]) -> None:
        """After a page of word tests, an explainer for each word whose tone was got wrong on a
        changed syllable, if it hasn't had one today; none with tones not tested
        (settings.test_tones)."""
        if not self.settings.test_tones:
            return
        flags = {"practice": steps[0].practice, "follow": steps[0].follow}
        front = []
        for step, a in zip(steps, attempts):
            missed = self.tones_missed(step.ref, a.pinyin)
            if missed and step.ref not in self.explained:
                self.explained.add(step.ref)
                front.append(Step("explain", step.ref, at=missed, **flags))
        self.queue[:0] = front

    def _sounds_after(self, steps: list[Step], attempts: list[Attempt]) -> None:
        """After a page of speaking tests, a page on the sounds heard as others in each word: those
        that are a pair the notes know (sounds.toml: sh and x, e and ou), so that a word mistaken
        altogether brings none, and each pair once a day."""
        front = []
        for step, a in zip(steps, attempts):
            new = tuple(s for s in dict.fromkeys(a.sounds)
                        if s not in self.sounds_explained and snd.notes().differ(s[1], s[2]))
            if new:
                self.sounds_explained |= set(new)
                front.append(Step("sound", step.ref, practice=step.practice, follow=step.follow, sounds=new))
        self.queue[:0] = front

    def _mixups_after(self, attempts: list[Attempt]) -> None:
        """After a page of writing tests, the page of each pair of characters mixed up on it (a
        character written as another you know, Attempt.mixed), once a day for each pair. The pair
        is a group of look-alikes (Store.mixup_group): its page shows the two side by side, its test
        follows the page (finish_similar), and its memory brings the test back as any group's does."""
        front = []
        for a in attempts:
            for asked, written in a.mixed:
                group = self.store.mixup_group(asked, written, self.day)
                if group not in self.mixups_reviewed and len(self.store.similar_words(group)) >= 2:
                    self.mixups_reviewed.add(group)
                    self.words_today.add(group)
                    front.append(Step("similar", group))
        self.queue[:0] = front

    def finish_sound(self) -> None:
        step = self.queue.pop(0)
        assert step.kind == "sound"
        if not self.queue:
            self.current()

    def tones_missed(self, wid: str, typed: str | None) -> tuple[int, ...]:
        """The syllables of a word's changed tones (tones.changes) whose tone the pinyin typed got
        wrong."""
        if not typed:
            return ()
        w = self.store.word(wid)
        res = py.check(w.pinyin, typed)
        if not res.readable or not res.tones_given:
            return ()
        changed = {ch.index for ch in self.store.tone_changes(w)}
        return tuple(i for i, sc in enumerate(res.syllables)
                     if i in changed and sc.typed is not None and not sc.tone_ok)

    def _tone_question(self) -> Step | None:
        """A question on the tones heard in a word not begun (hearing.question: two tones offered
        in the first stage, five after it), or None if no clip fits. A learned word is never asked
        about. No round asks one of itself since 2026-12-04 (see the top of this file)."""
        found = hearing.question(self.store, self.day)
        if found is None:
            return None
        clip, contrast = found
        return Step("tone", clip.word_id, direction="hear", clip=clip.file, tones=contrast or ())

    def finish_explain(self) -> None:
        step = self.queue.pop(0)
        assert step.kind == "explain"
        if not self.queue:
            self.current()

    def answer_tone(self, typed: str, right: bool) -> None:
        """Record the answer to the tone question at the front of the queue (`typed`: the tones
        given, as digits)."""
        step = self.queue.pop(0)
        assert step.kind == "tone"
        self.store.record_tone(step.ref, self.day, step.direction, None, typed, right,
                               voice=Path(step.clip).parent.name if step.clip else None,
                               choices="".join(map(str, step.tones)) or None)
        if not self.queue:
            self.current()

    def answer(
        self,
        score: float,  # from 0 to 1 (True and False work too)
        pinyin: str | None = None,
        pinyin_ok: bool = False,
        meaning: str | None = None,
        meaning_ok: bool = False,
        accepted: bool = False,
        duration_ms: int | None = None,
    ) -> Outcome:
        """Answer the next test on its own."""
        assert self.queue[0].kind == "test"
        self._group = [self.queue[0]]
        return self.answer_group([Attempt(float(score), pinyin, pinyin_ok, meaning, meaning_ok, accepted,
                                          duration_ms)])[0]

    def finish_sentence(self, typed: str | None = None, mark: float = 0.0, accepted: bool = False,
                        credit: tuple[str, ...] = (), score: float = 0.0, grader: str = "words") -> None:
        """The sentence at the front of the queue is read. `typed` is the English given for it, if
        it was asked for, with its `mark`, its `score` and the `grader` that gave them
        (translation.Grade), and whether it was `accepted` as right; `credit` the words whose
        meaning a right answer showed (meaning.shows). Each of
        those counts as a practice reading try of the word, right, as a word written in a longer
        one counts for its character (_credit), so a word due is passed by being read in a
        sentence. A word is counted only if it was passed by reading before; an answer not right
        counts against no word, since it does not say which word was not known."""
        step = self.queue[0]
        self.store.mark_sentence_seen(step.ref, self.day)
        if typed is not None:
            self.store.record_sentence_try(step.ref, self.day, typed, mark, accepted, score, grader)
        for wid in dict.fromkeys(credit):
            mem = self.store.memory(wid)
            if mem is None or not mem.learned:
                continue
            update(mem, self.store.tries(wid, self.day, "read"), 1.0, self.day, practice=True)
            self.store.record_attempt(wid, self.day, 1.0, practice=True, via=f"sentence:{step.ref}")
            self.store.save_memory(mem, "read")
        self._advance()

    def finish_poem(self) -> None:
        step = self.queue[0]
        self.store.mark_poem_shown(step.ref)
        self._advance()

    def learn_more(self, n: int) -> None:
        """Extra new words after the day is done, shown next: their pages come before any tests the
        rebuilt round has, which would otherwise come first (their request, 2026-12-02)."""
        self.store.add_extra_new(self.day, n)
        self.store.reopen_day(self.day)
        self.build()
        self.tail_built = True  # the sentences were already done today
        self.queue.sort(key=lambda st: st.kind != "intro")  # stable: the rest keep their order


def heard(pinyin: str) -> list[py.Syllable]:
    """A word's syllables, as a question on the tones heard asks for them ([] if it isn't pinyin)."""
    try:
        return py.split_marked(pinyin)
    except ValueError:
        return []


def draw(weights: dict) -> list:
    """The keys in a random order, drawn one at a time, each with a chance in proportion to its
    weight among those not yet drawn, and keys of weight 0 last. Each key gets a waiting time from
    an exponential distribution with its weight as the rate, and the keys come in the order of
    their times."""
    return sorted(weights, key=lambda k: random.expovariate(weights[k]) if weights[k] > 0 else math.inf)
