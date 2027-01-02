"""Guided course for hearing and pronouncing Mandarin tones and problem sounds.

Manages unit progression, hearing clip selection, pronunciation pass thresholds, and the baseline
check for untested initials and finals. See docs/speaking.md for the course rules."""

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
FAIL_TRIES, FAIL_SHARE = 5, 0.75  # a sound said this often and heard right in under this share is failed
FAIL_WORDS = 2  # distinct words required when word tracking is available (avoids single-word noise)
RECOVERED_SHARE = 0.80  # a sound unit whose recent tally reaches this over >= FAIL_TRIES is auto-skipped in current()
SOUND_POOL_MIN = 5  # if single-syllable clips yield fewer than this for a sound, include 2-syllable clips too
TARGET_SHARE = 0.5  # the share of questions whose answer is the unit's own tone or sound
RUN = 10  # questions in a run of hearing
SAY_RUN = 6  # words in a run of saying
FIRST_WORDS = 8  # the next word to say is one of this many, the commonest first
CHECK_SOUNDS = 2  # a word of the check has at least this many sounds not yet said, if any word has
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
    found = sorted(
        (e.right / e.tries, kind, label)
        for (kind, label), e in record.items()
        if kind in ("initial", "final")
        and e.tries >= FAIL_TRIES
        and e.right / e.tries < FAIL_SHARE
        and (not getattr(e, "words", None) or len(e.words) >= FAIL_WORDS)
    )
    return [Unit(kind, label) for _, kind, label in found if snd.notes().sound(kind, label)]


def _recovered(unit: Unit, record: dict) -> bool:
    """Whether recent real-speech tallies already show this sound unit at >= RECOVERED_SHARE."""
    if unit.kind == "tone":
        return False
    entry = record.get((unit.kind, unit.label))
    return bool(entry is not None and entry.tries >= FAIL_TRIES and entry.right / entry.tries >= RECOVERED_SHARE)


def sound_units(store, record: dict) -> list[Unit]:
    """The course's sound units: those added before, then any sound failed since, which this adds."""
    have = store.course_units()
    new = [u.id for u in failing(record) if u.id not in have]
    if new:
        store.add_course_units(new)
        have += new
    return [Unit.parse(u) for u in have]


def ever_passed(marks: list[bool], last: int, right: int) -> bool:
    """Whether any contiguous window of `last` marks achieved at least `right` right."""
    if len(marks) < last:
        return False
    count = sum(marks[:last])
    if count >= right:
        return True
    for i in range(last, len(marks)):
        count += int(marks[i]) - int(marks[i - last])
        if count >= right:
            return True
    return False


def passed(marks: list[bool], last: int, right: int) -> bool:
    """Monotonic pass check: once any contiguous window of `last` marks reaches `right`, it stays passed."""
    return ever_passed(marks, last, right)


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


def is_open(store, unit: Unit, can_say: bool = True) -> bool:
    """A tone unit opens once the ones before it are passed (hearing alone when `can_say` is False);
    a sound unit is open at once."""
    if unit.kind != "tone":
        return True
    before = TONES[: TONES.index(unit.tone)]
    return all(
        progress(store, Unit("tone", str(t))).passed if can_say
        else progress(store, Unit("tone", str(t))).hearing_passed
        for t in before
    )


def _actionable(store, unit: Unit, can_say: bool, rec: dict) -> bool:
    if not is_open(store, unit, can_say=can_say):
        return False
    p = progress(store, unit)
    if p.passed:
        return False
    if _recovered(unit, rec):
        return False
    if not p.hearing_passed:
        return question(store, unit, rec) is not None
    return bool(can_say and say_next(store, unit) is not None)


def current(store, can_say: bool = True, record: dict | None = None) -> Unit | None:
    """The course's current lesson: interleaves open tone units and open failing sound units so
    problem sounds are not starved behind all five tones, while skipping sound units that have
    already recovered to >= RECOVERED_SHARE in recent speech."""
    rec = record or {}
    open_tone = next((u for u in tone_units() if _actionable(store, u, can_say, rec)), None)
    sound_list = [Unit.parse(u) for u in store.course_units()]
    open_sound = next((u for u in sound_list if _actionable(store, u, can_say, rec)), None)
    if open_tone is not None and open_sound is not None:
        last_u = store.last_course_unit() if hasattr(store, "last_course_unit") else None
        if last_u == open_tone.id:
            return open_sound
        return open_tone
    return open_tone or open_sound


# ------------------------------------------------------------ hearing
@dataclass(frozen=True)
class Choice:
    key: str  # a tone as a digit ("1" to "5"), or a sound's label
    name: str


@dataclass(frozen=True)
class Question:
    unit: Unit
    clip: hr.Clip
    choices: tuple[Choice, ...]
    answer: str  # the key of the right choice


def tone_choices(unit: Unit) -> tuple[Choice, ...]:
    """The answers a tone unit's questions offer: all five tones, in numerical order."""
    notes = snd.notes()
    return tuple(Choice(str(t), notes.sound("tone", str(t)).name) for t in (1, 2, 3, 4, 5))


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
    if clip.pair[1] != 5 and likely < FULL_UNDER and hr.fixed(clip.pinyin, clip.hanzi):
        return False
    return None


def _pool(store, unit: Unit, choices: tuple[Choice, ...],
          clips: list[hr.Clip] | None = None) -> dict[str, dict[str, list[hr.Clip]]]:
    """The clips each answer of a question may be played from, grouped by sub-category.
    For sound units whose target sound has fewer than SOUND_POOL_MIN single-syllable clips
    (such as final:er), falls back to 2-syllable clips containing exactly one offered choice."""
    pool: dict[str, dict[str, list[hr.Clip]]] = {c.key: {} for c in choices}
    keys = {c.key for c in choices}
    source = hr.unbegun(store) if clips is None else clips
    for clip in source:
        if unit.tone == 5:
            neutral = neutral_second(clip)
            if neutral is True:
                pool["5"].setdefault("5", []).append(clip)
            elif neutral is False:
                k = str(clip.pair[1])
                if k in keys:
                    pool[k].setdefault(k, []).append(clip)
        elif unit.kind == "tone":
            if clip.tone and (clip.tone != 4 or hr.falls(clip)):
                k = str(clip.tone)
                if k in keys:
                    pool[k].setdefault(k, []).append(clip)
        elif clip.tone:  # a sound unit: a syllable alone with exactly one of the sounds offered
            has = [c.key for c in choices if snd.has(clip.pinyin, unit.kind, c.key)]
            if len(has) == 1:
                pool[has[0]].setdefault("", []).append(clip)
    if unit.kind != "tone":
        own_count = sum(len(v) for v in pool.get(unit.label, {}).values())
        if own_count < SOUND_POOL_MIN:
            for clip in source:
                if clip.pair:
                    has = [c.key for c in choices if snd.has(clip.pinyin, unit.kind, c.key)]
                    if len(has) == 1:
                        pool[has[0]].setdefault("pair", []).append(clip)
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
    if unit.kind != "tone" and (own not in have or not others):
        pool = _pool(store, unit, choices, clips=hr.clips())
        have = [c.key for c in choices if pool.get(c.key)]
        others = [k for k in have if k != own]
    if own not in have or not others:
        return None
    if unit.kind != "tone":
        choices = tuple(c for c in choices if c.key in have)
    fresh_others = [k for k in others if any(c.word_id not in avoid for grp in pool[k].values() for c in grp)] or others
    key = own if rng.random() < TARGET_SHARE else rng.choice(fresh_others)
    subgroups = sorted(pool[key])
    fresh_subgroups = [g for g in subgroups if any(c.word_id not in avoid for c in pool[key][g])] or subgroups
    group = pool[key][rng.choice(fresh_subgroups)]
    fresh = [c for c in group if c.word_id not in avoid] or group
    humans = [c for c in fresh if hr.is_human(c.voice)]
    return Question(unit, rng.choice(humans or fresh), choices, key)


def _is(clip: hr.Clip, unit: Unit, key: str) -> bool:
    """Whether a clip is an example of a question's answer `key`."""
    if unit.tone == 5:
        if key == "5":
            return neutral_second(clip) is True
        if key in ("1", "2", "3", "4"):
            return neutral_second(clip) is False and clip.pair is not None and clip.pair[1] == int(key)
        return False
    if unit.kind == "tone":
        if key == "5":
            return neutral_second(clip) is True
        if key in ("1", "2", "3", "4"):
            return clip.tone == int(key) and (key != "4" or hr.falls(clip))
        return False
    return bool(clip.tone) and snd.has(clip.pinyin, unit.kind, key)


def voices_of(clip: hr.Clip, unit: Unit) -> list[hr.Clip]:
    """The word's clips in its other voices that meet the same quality bar for `unit`."""
    if unit.tone == 5:
        want = neutral_second(clip)
        if want is not None:
            return hr.voices_of(clip, ok=lambda c: neutral_second(c) is want)
    return hr.voices_of(clip)


def examples(unit: Unit, key: str | None = None, most: int = 4) -> list[hr.Clip]:
    """Clips of the unit's tone or sound (or of the answer `key`), each in another voice and of
    another word, real human recordings first, the same ones each time."""
    key = key or (str(unit.tone) if unit.kind == "tone" else unit.label)
    found = sorted((c for c in hr.clips() if _is(c, unit, key)),
                   key=lambda c: (not hr.is_human(c.voice), c.word_id, c.voice))
    out: list[hr.Clip] = []
    for clip in found:
        if all(c.voice != clip.voice and c.word_id != clip.word_id for c in out):
            out.append(clip)
            if len(out) == most:
                break
    return out


def example(unit: Unit, key: str, voice: str, rng: random.Random | None = None) -> hr.Clip | None:
    """A clip of the answer `key`, in `voice` if there is one, to hear what a wrong answer sounds
    like."""
    found = [c for c in hr.clips() if _is(c, unit, key)]
    humans = [c for c in found if hr.is_human(c.voice)]
    pool = humans or found
    same = [c for c in pool if c.voice == voice] or pool
    return (rng or random).choice(same) if same else None


# ------------------------------------------------------------ saying
def say_clips(store, unit: Unit) -> dict[str, list[hr.Clip]]:
    """The words a unit has you say, by id, each with its clips: course words of two syllables in
    the unit's tone (SAY_PAIRS, with no tone that speech changes, and neutral second syllables
    verified for Tone 5), or course words with the unit's sound, that the judge can hear."""
    out: dict[str, list[hr.Clip]] = {}
    for clip in hr.clips():
        if unit.kind == "tone":
            fits = clip.pair in SAY_PAIRS[unit.tone] and hr.fixed(clip.pinyin, clip.hanzi)
            if fits and unit.tone == 5:
                fits = neutral_second(clip) is True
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
    pool = words[rng.choice(first[:FIRST_WORDS])]
    humans = [c for c in pool if hr.is_human(c.voice)]
    return rng.choice(humans or pool)


def say_tone_eval(tone: int, said) -> tuple[bool, float]:
    """Evaluate a single spoken syllable for a tone unit, returning (ok, score_probability).
    For full tones (1–4), normalises across the four full tones so word-final neutral bleed
    cannot contradict a green speaking grade; for Tone 5, uses the raw neutral probability."""
    if len(said.tones) != 5:
        return False, 0.0
    if tone in (1, 2, 3, 4):
        full = sum(said.tones[:4])
        share = (said.tones[tone - 1] / full) if full > 1e-6 else 0.0
        return bool(said.tone_ok and share >= SAY_SURE), share
    likely = said.tones[tone - 1]
    return bool(likely >= SAY_SURE), likely


def say_right(unit: Unit, heard) -> bool:
    """Whether a word said counts as right for the unit (see docs/speaking.md): uses
    `say_tone_eval` for tones and `initial_ok`/`final_ok` for sounds."""
    word = ph.word_sounds(heard.pinyin) if heard.found else None
    if not word or len(word) != len(heard.syllables):
        return False
    marks = []
    for sounds, said in zip(word, heard.syllables):
        if unit.kind == "tone":
            if sounds.tone == unit.tone:
                marks.append(say_tone_eval(unit.tone, said)[0])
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
    begun before the rest and then by their place in the course. Falls back to ignoring `avoid`
    if every remaining word for an untried sound is in `avoid`. None once every sound has been
    said FAIL_TRIES times, or no word has any of those left."""
    rng = rng or random.Random()
    left = untried(record)
    if not left:
        return None
    all_found: dict[str, list[tuple[hr.Clip, list[Unit]]]] = {}
    for clip in hr.clips():
        if not store.speakable(clip.word_id):
            continue
        sounds = sounds_in(clip.pinyin)
        has = [u for u in left if (u.kind, u.label) in sounds]
        if has:
            all_found.setdefault(clip.word_id, []).append((clip, has))
    if not all_found:
        return None
    found = {w: v for w, v in all_found.items() if w not in avoid} or all_found
    most = min(CHECK_SOUNDS, max(len(v[0][1]) for v in found.values()))
    begun = {m.word_id for m in store.all_memory()}
    first = sorted((w for w, v in found.items() if len(v[0][1]) >= most), key=lambda w: (w not in begun, w))
    pool = found[rng.choice(first[:FIRST_WORDS])]
    humans = [pair for pair in pool if hr.is_human(pair[0].voice)]
    return rng.choice(humans or pool)
