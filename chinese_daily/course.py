"""
A course in hearing and saying the tones and the sounds of Mandarin, asked for on 2026-12-02 by a
learner who could tell no tone from another and had several sounds heard as others in speaking
tests. It is a list of units, each an explainer page with questions on hearing and words to say.

Tone units come one at a time, in the order of TONES: the first tone, which learners hear most
easily, then the fourth, the second and the third, which they hear least easily (a study of English
speakers learning to identify tones, Frontiers in Psychology 2024, doi 10.3389/fpsyg.2024.1403816),
and last the neutral tone. A unit opens once the one before it is passed.

Hearing. A question plays a syllable said alone (a clip of hearing.py, of a word not begun) and
offers the tones learned so far, this unit's among them, and "Another tone" while any are left: the
first unit asks "first tone or another?", the second "first, fourth or another?". Half its clips are
in the unit's tone, and the rest in the other answers offered, evenly. The neutral unit plays words
of two syllables and asks whether the second is in the neutral tone or a full one, on clips whose
second syllable the judge found neutral at least NEUTRAL_SURE likely or under FULL_UNDER likely.
Hearing is passed once HEAR_RIGHT of the last HEAR_LAST answers are right, which guessing between
two reaches about one time in 170.

Saying. You say course words of two syllables in the unit's tone (SAY_PAIRS), each with a clip to
hear first. The judge is least sure of a syllable said alone, where it found a third tone at least
10% likely in two of five second tones said by native speakers; in words of two syllables it found
the tone of 89% to 96% of their syllables at least SAY_SURE likely, and another tone that likely in
at most 5% (for the neutral tone 77% and 3%), measured on 2026-12-02 on Lingua Libre's recordings
with each speaker judged by a classifier trained on the others. A word said counts as right if
each of its syllables in the unit's tone is at least SAY_SURE likely in that tone; its sounds don't
count. Saying is passed once SAY_RIGHT of the last SAY_LAST words are right.

Sound units are the initials and finals you have failed: said at least FAIL_TRIES times in speaking
tests and practice (data/speech.jsonl, sounds.tally) and heard right in under FAIL_SHARE of them.
They are added to the course (course_units in the store) worst first, and stay once added; each is
open at once. A question plays a syllable alone that has the sound or one of the sounds you said
instead (your record's "heard as", else the sounds the notes pair it with, two at most), half of
them the unit's own, and offers those sounds. Its words are course words with the sound, and one
counts as right if the sound is heard right wherever the word has it. The pass marks are those of
the tones.

The check of sounds not yet said has you say course words with the initials and finals said fewer
than FAIL_TRIES times, common words with at least two of them first, until each has been said that
often; any you then fail becomes a unit. Words to say are chosen among the commonest: those you have
begun, then by their place in the course.
"""

from __future__ import annotations

import random
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import hearing as hr
from . import phones as ph
from . import sounds as snd
from .paths import CONTENT_DIR

TONES = (1, 4, 2, 3, 5)  # the order of the tone units
HEAR_LAST, HEAR_RIGHT = 20, 16  # hearing is passed at HEAR_RIGHT of the last HEAR_LAST answers right
SAY_LAST, SAY_RIGHT = 6, 5  # saying at SAY_RIGHT of the last SAY_LAST words right
SAY_SURE = 0.5  # a syllable said counts as in a tone the judge finds at least this likely
NEUTRAL_SURE = 0.5  # a clip's second syllable is neutral if the judge found it at least this likely,
FULL_UNDER = 0.1  # and full if under this
FAIL_TRIES, FAIL_SHARE = 2, 0.75  # a sound said this often and heard right in under this share is failed
TARGET_SHARE = 0.5  # the share of questions whose answer is the unit's own tone or sound
RUN = 10  # questions in a run of hearing
SAY_RUN = 6  # words in a run of saying
FIRST_WORDS = 8  # the next word to say is one of this many, the commonest first
CHECK_SOUNDS = 2  # a word of the check has at least this many sounds not yet said, if any word has
OTHER = "0"  # the key of "Another tone" and "Full tone"
CHECK = "check"  # the id of the check of sounds not yet said
SAY_PAIRS = {
    1: {(1, 1)},
    4: {(4, 4), (1, 4), (4, 1)},
    2: {(2, 2), (1, 2), (2, 1), (2, 4), (4, 2)},
    3: {(3, 1), (3, 2), (3, 4), (1, 3), (2, 3), (4, 3)},  # no third tone before a third, which is said as a second
    5: {(1, 5), (2, 5), (3, 5), (4, 5)},
}


@dataclass(frozen=True)
class Unit:
    kind: str  # tone | initial | final
    label: str  # the tone as a digit, or the speech model's label of the sound

    @property
    def id(self) -> str:
        return f"{self.kind}:{self.label}"

    @property
    def tone(self) -> int | None:
        return int(self.label) if self.kind == "tone" else None

    @property
    def name(self) -> str:
        sound = snd.notes().sound(self.kind, self.label)
        return sound.name if sound else self.label

    @classmethod
    def parse(cls, unit_id: str) -> "Unit":
        kind, label = unit_id.split(":", 1)
        return cls(kind, label)


@dataclass(frozen=True)
class Content:
    intro: str  # the five tones, on the first unit's page
    listen: dict[str, str]  # for each tone, what to listen for


@lru_cache(maxsize=2)
def content(path: Path = CONTENT_DIR / "course.toml") -> Content:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    return Content(raw["intro"]["text"].strip(), {k: v.strip() for k, v in raw["listen"].items()})


# ------------------------------------------------------------ units and their progress
def tone_units() -> list[Unit]:
    return [Unit("tone", str(t)) for t in TONES]


def failing(record: dict) -> list[Unit]:
    """The initials and finals failed in what was said (sounds.tally), the worst first."""
    found = sorted((e.right / e.tries, kind, label) for (kind, label), e in record.items()
                   if kind in ("initial", "final") and e.tries >= FAIL_TRIES and e.right / e.tries < FAIL_SHARE)
    return [Unit(kind, label) for _, kind, label in found if snd.notes().sound(kind, label)]


def sound_units(store, record: dict) -> list[Unit]:
    """The course's sound units: those added before, then any sound failed since, which this adds."""
    have = store.course_units()
    new = [u.id for u in failing(record) if u.id not in have]
    if new:
        store.add_course_units(new)
        have += new
    return [Unit.parse(u) for u in have]


def passed(marks: list[bool], last: int, right: int) -> bool:
    tail = marks[-last:]
    return len(tail) == last and sum(tail) >= right


@dataclass
class Progress:
    heard: list[bool]  # each answer to a question of the unit, the oldest first
    said: list[bool]  # each word said

    @property
    def hearing_passed(self) -> bool:
        return passed(self.heard, HEAR_LAST, HEAR_RIGHT)

    @property
    def saying_passed(self) -> bool:
        return passed(self.said, SAY_LAST, SAY_RIGHT)

    @property
    def passed(self) -> bool:
        return self.hearing_passed and self.saying_passed

    @property
    def hearing_right(self) -> int:
        return sum(self.heard[-HEAR_LAST:])

    @property
    def saying_right(self) -> int:
        return sum(self.said[-SAY_LAST:])


def progress(store, unit: Unit) -> Progress:
    return Progress(store.course_marks(unit.id, "hear"), store.course_marks(unit.id, "say"))


def is_open(store, unit: Unit) -> bool:
    """A tone unit opens once the ones before it are passed; a sound unit is open at once."""
    if unit.kind != "tone":
        return True
    before = TONES[: TONES.index(unit.tone)]
    return all(progress(store, Unit("tone", str(t))).passed for t in before)


def current(store, can_say: bool = True) -> Unit | None:
    """The course's current lesson: the first unit open and not passed, the tones before the
    sounds added so far, if there is something in it to do: a question on hearing to ask, or, once
    its hearing is passed, a word to say (with `can_say`: a microphone and the speech model)."""
    for unit in tone_units() + [Unit.parse(u) for u in store.course_units()]:
        if not is_open(store, unit):
            continue
        p = progress(store, unit)
        if p.passed:
            continue
        if not p.hearing_passed:
            return unit if question(store, unit, {}) is not None else None
        return unit if can_say and say_next(store, unit) is not None else None
    return None


# ------------------------------------------------------------ hearing
@dataclass(frozen=True)
class Choice:
    key: str  # a tone as a digit, OTHER, or a sound's label
    name: str


@dataclass(frozen=True)
class Question:
    unit: Unit
    clip: hr.Clip
    choices: tuple[Choice, ...]
    answer: str  # the key of the right choice


def tone_choices(unit: Unit) -> tuple[Choice, ...]:
    """The answers a tone unit's questions offer: the tones learned so far by the course's order,
    this one's among them, by number, and "Another tone" while any are left."""
    notes = snd.notes()
    if unit.tone == 5:
        return Choice("5", notes.sound("tone", "5").name), Choice(OTHER, "Full tone")
    learned = TONES[: TONES.index(unit.tone) + 1]
    out = [Choice(str(t), notes.sound("tone", str(t)).name) for t in sorted(learned)]
    if len(learned) < 4:
        out.append(Choice(OTHER, "Another tone"))
    return tuple(out)


def instead(unit: Unit, record: dict) -> list[str]:
    """The sounds said in place of a sound unit's, most often first (`record`, sounds.tally), and
    after them those the notes pair it with: two at most."""
    notes = snd.notes()
    entry = record.get((unit.kind, unit.label))
    heard = [label for label, _ in entry.heard.most_common()] if entry else []
    out: list[str] = []
    for label in heard + [s.label for s, _ in notes.taken_for(unit.kind, unit.label)]:
        if label != unit.label and label not in out and notes.sound(unit.kind, label):
            out.append(label)
    return out[:2]


def sound_choices(unit: Unit, record: dict) -> tuple[Choice, ...]:
    notes = snd.notes()
    return tuple(Choice(label, notes.sound(unit.kind, label).name) for label in [unit.label] + instead(unit, record))


def neutral_second(clip: hr.Clip) -> bool | None:
    """Whether the judge found a word's second syllable neutral (True), full (False), or neither
    surely enough (None, and None for a clip it gave no tones for)."""
    if not clip.tones or len(clip.tones) != 2 or not clip.pair:
        return None
    likely = clip.tones[1][4]
    if clip.pair[1] == 5 and likely >= NEUTRAL_SURE:
        return True
    if clip.pair[1] != 5 and likely < FULL_UNDER and hr.fixed(clip.pinyin):
        return False
    return None


def _pool(store, unit: Unit, choices: tuple[Choice, ...]) -> dict[str, dict[str, list[hr.Clip]]]:
    """The clips each answer of a question may be played from, in groups drawn evenly (the tones
    that "Another tone" stands for)."""
    pool: dict[str, dict[str, list[hr.Clip]]] = {c.key: {} for c in choices}
    keys = {c.key for c in choices}
    for clip in hr.unbegun(store):
        if unit.tone == 5:
            neutral = neutral_second(clip)
            if neutral is not None:
                pool["5" if neutral else OTHER].setdefault("", []).append(clip)
        elif unit.kind == "tone":
            if clip.tone:
                key = str(clip.tone) if str(clip.tone) in keys else OTHER
                if key in keys:
                    pool[key].setdefault(str(clip.tone), []).append(clip)
        elif clip.tone:  # a sound unit: a syllable alone with exactly one of the sounds offered
            has = [c.key for c in choices if snd.has(clip.pinyin, unit.kind, c.key)]
            if len(has) == 1:
                pool[has[0]].setdefault("", []).append(clip)
    return pool


def question(store, unit: Unit, record: dict, avoid: set[str] = frozenset(),
             rng: random.Random | None = None) -> Question | None:
    """A question on hearing for the unit, on a word not in `avoid` if one is left; None if there
    are no clips of the unit's own tone or sound, or of no other answer."""
    rng = rng or random.Random()
    choices = tone_choices(unit) if unit.kind == "tone" else sound_choices(unit, record)
    pool = _pool(store, unit, choices)
    own = str(unit.tone) if unit.kind == "tone" else unit.label
    have = [c.key for c in choices if pool.get(c.key)]
    others = [k for k in have if k != own]
    if own not in have or not others:
        return None
    key = own if rng.random() < TARGET_SHARE else rng.choice(others)
    group = pool[key][rng.choice(sorted(pool[key]))]
    fresh = [c for c in group if c.word_id not in avoid] or group
    return Question(unit, rng.choice(fresh), choices, key)


def _is(clip: hr.Clip, unit: Unit, key: str) -> bool:
    """Whether a clip is an example of a question's answer `key` (OTHER only for the neutral unit)."""
    if unit.tone == 5:
        return neutral_second(clip) is (key == "5")
    if unit.kind == "tone":
        return key != OTHER and clip.tone == int(key)
    return bool(clip.tone) and snd.has(clip.pinyin, unit.kind, key)


def examples(unit: Unit, key: str | None = None, most: int = 4) -> list[hr.Clip]:
    """Clips of the unit's tone or sound (or of the answer `key`), each in another voice and of
    another word, the cloned voices first, the same ones each time."""
    key = key or (str(unit.tone) if unit.kind == "tone" else unit.label)
    found = sorted((c for c in hr.clips() if _is(c, unit, key)),
                   key=lambda c: (not c.voice.startswith("cloned"), c.word_id))
    out: list[hr.Clip] = []
    for clip in found:
        if all(c.voice != clip.voice and c.word_id != clip.word_id for c in out):
            out.append(clip)
            if len(out) == most:
                break
    return out


def example(unit: Unit, key: str, voice: str, rng: random.Random | None = None) -> hr.Clip | None:
    """A clip of the answer `key`, in `voice` if there is one, to hear what a wrong answer sounds
    like; None for "Another tone"."""
    found = [c for c in hr.clips() if _is(c, unit, key)]
    same = [c for c in found if c.voice == voice] or found
    return (rng or random).choice(same) if same else None


# ------------------------------------------------------------ saying
def say_clips(store, unit: Unit) -> dict[str, list[hr.Clip]]:
    """The words a unit has you say, by id, each with its clips: course words of two syllables in
    the unit's tone (SAY_PAIRS, with no tone that speech changes), or course words with the unit's
    sound, that the judge can hear."""
    out: dict[str, list[hr.Clip]] = {}
    for clip in hr.clips():
        if unit.kind == "tone":
            fits = clip.pair in SAY_PAIRS[unit.tone] and hr.fixed(clip.pinyin)
        else:
            fits = snd.has(clip.pinyin, unit.kind, unit.label)
        if fits and store.speakable(clip.word_id):
            out.setdefault(clip.word_id, []).append(clip)
    return out


def say_next(store, unit: Unit, avoid: set[str] = frozenset(), rng: random.Random | None = None) -> hr.Clip | None:
    """The next word to say: of those said least often in the unit and not in `avoid`, one of the
    first FIRST_WORDS, words begun before the rest and then by their place in the course (an id
    orders the course: L1-0001 is its first word); in one of its voices."""
    rng = rng or random.Random()
    words = say_clips(store, unit)
    if not words:
        return None
    asked = store.course_counts(unit.id, "say")
    begun = {m.word_id for m in store.all_memory()}
    fresh = [w for w in words if w not in avoid] or list(words)
    least = min(asked.get(w, 0) for w in fresh)
    first = sorted((w for w in fresh if asked.get(w, 0) == least), key=lambda w: (w not in begun, w))
    return rng.choice(words[rng.choice(first[:FIRST_WORDS])])


def say_right(unit: Unit, heard) -> bool:
    """Whether a word said counts as right for the unit (see the top of this file): every syllable
    in its tone found at least SAY_SURE likely in it, or its sound heard right wherever it is."""
    word = ph.word_sounds(heard.pinyin) if heard.found else None
    if not word or len(word) != len(heard.syllables):
        return False
    marks = []
    for sounds, said in zip(word, heard.syllables):
        if unit.kind == "tone":
            if sounds.tone == unit.tone:
                marks.append(len(said.tones) == 5 and said.tones[unit.tone - 1] >= SAY_SURE)
        elif unit.kind == "initial":
            if sounds.initial == unit.label:
                marks.append(said.initial_ok)
        elif unit.label in sounds.finals:
            marks.append(said.final_ok)
    return bool(marks) and all(marks)


# ------------------------------------------------------------ the check of sounds not yet said
def untried(record: dict) -> list[Unit]:
    """The initials and finals said fewer than FAIL_TRIES times, in the order of a pinyin chart."""
    out = []
    for kind in ("initial", "final"):
        for label in snd.ORDER[kind]:
            entry = record.get((kind, label))
            if (entry.tries if entry else 0) < FAIL_TRIES and snd.notes().sound(kind, label):
                out.append(Unit(kind, label))
    return out


@lru_cache(maxsize=None)
def sounds_in(pinyin: str) -> frozenset[tuple[str, str]]:
    """The initials and finals of a word, as (kind, label)."""
    word = ph.word_sounds(pinyin) or []
    return frozenset({("initial", s.initial) for s in word if s.initial} | {("final", f) for s in word for f in s.finals})


def check_next(store, record: dict, avoid: set[str] = frozenset(),
               rng: random.Random | None = None) -> tuple[hr.Clip, list[Unit]] | None:
    """The next word for the check, and its sounds not yet said: of the course words with clips
    that have the most of those sounds, up to CHECK_SOUNDS, one of the first FIRST_WORDS, words
    begun before the rest and then by their place in the course. None once every sound has been
    said FAIL_TRIES times, or no word has any of those left."""
    rng = rng or random.Random()
    left = untried(record)
    if not left:
        return None
    found: dict[str, list[tuple[hr.Clip, list[Unit]]]] = {}
    for clip in hr.clips():
        if clip.word_id in avoid or not store.speakable(clip.word_id):
            continue
        sounds = sounds_in(clip.pinyin)
        has = [u for u in left if (u.kind, u.label) in sounds]
        if has:
            found.setdefault(clip.word_id, []).append((clip, has))
    if not found:
        return None
    most = min(CHECK_SOUNDS, max(len(v[0][1]) for v in found.values()))
    begun = {m.word_id for m in store.all_memory()}
    first = sorted((w for w, v in found.items() if len(v[0][1]) >= most), key=lambda w: (w not in begun, w))
    return rng.choice(found[rng.choice(first[:FIRST_WORDS])])
