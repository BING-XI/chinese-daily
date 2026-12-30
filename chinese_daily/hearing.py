"""Tone-hearing questions built from unbegun words.

Loads clips indexed in data/audio/hearing/index.json (made by tools/make_hearing_clips.py), tracks
progress through the two-tone contrasts and five-tone pairs, and selects the next clip to play.
See docs/speaking.md for the hearing-practice rules."""

from __future__ import annotations

import json
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from . import pinyin as py
from .paths import AUDIO_DIR

FOLDER = AUDIO_DIR / "hearing"
INDEX = FOLDER / "index.json"
DAYS = 14  # the record of hearing covers this many study days, today included
PAIRS = tuple((a, b) for a in (1, 2, 3, 4) for b in (1, 2, 3, 4, 5))
RUN = 10  # questions in a practice run (Tones page)
# the two tones a question of the first stage offers, in the order they open: by my judgement the
# easiest first (level against falling, rising against falling) and the second against the third,
# which learners take for each other most, last
CONTRASTS = ((1, 4), (2, 4), (1, 3), (3, 4), (1, 2), (2, 3))
PASS_LAST = 20  # a contrast is passed once PASS_RIGHT of its last PASS_LAST syllables were heard right:
PASS_RIGHT = 16  # 80%, which guessing between two reaches about one time in 170
# the semitones about the middle of a voice that the five lines of a clip's pitch drawing run between
PITCH_LOW, PITCH_HIGH = -8.0, 8.0
FALL = 2.5  # the semitones a fourth tone falls, at least, in a clip that a question of the first stage plays


@dataclass(frozen=True)
class Clip:
    word_id: str
    hanzi: str
    pinyin: str
    voice: str  # the speaker the voice was cloned from, or who said a recording
    file: str  # within FOLDER
    # how likely the judge found each of tones 1 to 5 in each syllable (course.neutral_second), if it
    # was kept
    tones: tuple[tuple[float, ...], ...] | None = None
    # the pitch over each syllable's final as measured in the clip, in semitones above the middle of
    # its voice, at evenly spread points; () for a syllable too little voiced to follow; None for a
    # clip not measured (tools/make_hearing_clips.py --repitch)
    pitch: tuple[tuple[float, ...], ...] | None = None

    @property
    def path(self) -> Path:
        return FOLDER / self.file

    @property
    def pair(self) -> tuple[int, int] | None:
        return pair_of(self.pinyin)

    @property
    def tone(self) -> int | None:
        """The tone of a clip of one syllable (course.py)."""
        return tone_of(self.pinyin)


@dataclass
class Tally:
    right: int = 0
    tries: int = 0
    heard: Counter = field(default_factory=Counter)  # the tones given in its place, as digits


def pair_of(pinyin: str) -> tuple[int, int] | None:
    """The tones a word of two syllables writes, or None for another word."""
    try:
        sylls = py.split_marked(pinyin)
    except ValueError:
        return None
    if len(sylls) != 2 or sylls[0].tone in (None, py.NEUTRAL) or sylls[1].tone is None:
        return None
    return sylls[0].tone, sylls[1].tone


def tone_of(pinyin: str) -> int | None:
    """The tone of a word of one syllable in tones 1 to 4, or None for another word."""
    try:
        sylls = py.split_marked(pinyin)
    except ValueError:
        return None
    return sylls[0].tone if len(sylls) == 1 and sylls[0].tone in (1, 2, 3, 4) else None


_loaded: dict[tuple[str, float], list[Clip]] = {}


def clips() -> list[Clip]:
    """Every clip in the index ([] before tools/make_hearing_clips.py has run)."""
    try:
        key = (str(INDEX), INDEX.stat().st_mtime)
    except OSError:
        return []
    if key not in _loaded:
        try:
            rows = json.loads(INDEX.read_text(encoding="utf-8"))["clips"]
        except (OSError, ValueError, KeyError):
            return []
        _loaded.clear()
        _loaded[key] = [Clip(r["word_id"], r["hanzi"], r["pinyin"], r["voice"], r["file"],
                             tuple(tuple(t) for t in r["tones"]) if r.get("tones") else None,
                             tuple(tuple(s) for s in r["pitch"]) if r.get("pitch") else None) for r in rows]
    return _loaded[key]


def unbegun(store) -> list[Clip]:
    """The clips of words not begun that share no character with a word begun."""
    begun = [store.word(m.word_id) for m in store.all_memory()]
    ids = {w.id for w in begun}
    chars = set("".join(w.hanzi for w in begun))
    return [c for c in clips() if c.word_id not in ids and not set(c.hanzi) & chars]


def usable(store) -> list[Clip]:
    """The clips of words of two syllables not begun that share no character with a word begun."""
    return [c for c in unbegun(store) if c.pair]


def find(file: str) -> Clip | None:
    """The clip in this file (within FOLDER), if it is in the index."""
    return next((c for c in clips() if c.file == file), None)


def voices_of(clip: Clip, ok=None) -> list[Clip]:
    """The word's clips in its other voices, keeping only those that satisfy `ok` (if given) and
    whose fourth tones fall (`falls`) when `clip`'s do."""
    check_fall = falls(clip)
    return [
        c for c in clips()
        if c.word_id == clip.word_id
        and c.voice != clip.voice
        and (not check_fall or falls(c))
        and (ok is None or ok(c))
    ]


def tallies(store, day: date) -> tuple[dict[tuple[int, int], Tally], dict[int, Tally]]:
    """Over the last DAYS study days: for each tone pair, how many questions on it were answered
    right of how many; for each tone, how often a syllable said in it was given its tone, and the
    tones given in its place. A syllable whose tone speech may change (a third tone before a third,
    一, 不) counts for no tone, since more than one answer is right for it."""
    pairs: dict[tuple[int, int], Tally] = defaultdict(Tally)
    tones: dict[int, Tally] = defaultdict(Tally)
    for wid, typed, right in store.hearing_tries(day - timedelta(days=DAYS - 1), day):
        w = store.word(wid)
        pair = pair_of(w.pinyin)
        if pair is None:
            continue
        pairs[pair].tries += 1
        pairs[pair].right += right
        sylls = py.split_marked(w.pinyin)
        for i, (s, given) in enumerate(zip(sylls, typed)):
            if not given.isdigit() or any(py.tone_accepted(sylls, i, t, hanzi=w.hanzi) for t in range(1, 6) if t != s.tone):
                continue
            tones[s.tone].tries += 1
            if int(given) == s.tone:
                tones[s.tone].right += 1
            else:
                tones[s.tone].heard[given] += 1
    return dict(pairs), dict(tones)


def miss_share(tally: Tally | None) -> float:
    """A pair's share of wrong answers, counting one wrong and one right besides."""
    tries, right = (tally.tries, tally.right) if tally else (0, 0)
    return (tries - right + 1) / (tries + 2)


def _contrast_weights(pairs: list[tuple[int, int]], contrast: tuple[int, int],
                      tally: dict[tuple[int, int], Tally]) -> list[float]:
    """Pair weights for a two-tone contrast drill. When one homogeneous pair is unavailable (such
    as (3, 3), which changes to 2+3), downweight the lone homogeneous pair so the two tones appear
    roughly equally often across syllables instead of 67%/33%."""
    a, b = contrast
    pair_set = set(pairs)
    has_aa, has_bb = (a, a) in pair_set, (b, b) in pair_set
    n_mixed = int((a, b) in pair_set) + int((b, a) in pair_set)
    lone_same = (a, a) if (has_aa and not has_bb) else ((b, b) if (has_bb and not has_aa) else None)
    weights = []
    for p in pairs:
        w = miss_share(tally.get(p))
        if lone_same is not None and n_mixed and p == lone_same:
            w *= 0.1 * n_mixed
        weights.append(w)
    return weights


# Voices whose cloned clips had substantially lower learner intelligibility in telemetry;
# kept as a fallback only when no other voice exists for a word.
DEPRIORITISED_VOICES = frozenset({"cloned-Luilui6666"})


def pick(store, day: date, avoid: set[str] = frozenset(), pair: tuple[int, int] | None = None,
         rng: random.Random | None = None, contrast: tuple[int, int] | None = None) -> Clip | None:
    """A clip for a question on hearing: of `pair` if given, else of a pair drawn by its share of
    wrong answers, and with `contrast` only a pair a question offering those two tones can be
    asked on (`fits`); in 5-tone mode too, prefers clips whose fourth tones clearly fall (`falls`),
    falling back only if a pair would otherwise have none; of a word not in `avoid` and asked least
    today; in one of its clearer voices. None if no clip fits."""
    rng = rng or random.Random()
    by_pair: dict[tuple[int, int], dict[str, list[Clip]]] = defaultdict(lambda: defaultdict(list))
    fallback_by_pair: dict[tuple[int, int], dict[str, list[Clip]]] = defaultdict(lambda: defaultdict(list))
    for c in usable(store):
        if c.word_id in avoid or (pair is not None and c.pair != pair):
            continue
        if contrast is not None:
            if fits(c, contrast):
                by_pair[c.pair][c.word_id].append(c)
        elif falls(c):
            by_pair[c.pair][c.word_id].append(c)
        else:
            fallback_by_pair[c.pair][c.word_id].append(c)
    if contrast is None:
        for p_key, words_map in fallback_by_pair.items():
            if p_key not in by_pair:
                by_pair[p_key] = words_map
    if not by_pair:
        return None
    tally, _ = tallies(store, day)
    pairs = sorted(by_pair)
    weights = (_contrast_weights(pairs, contrast, tally) if contrast is not None
               else [miss_share(tally.get(p)) for p in pairs])
    chosen = rng.choices(pairs, weights=weights)[0]
    asked = store.tone_counts(day)
    words = by_pair[chosen]
    least = min(asked.get(wid, 0) for wid in words)
    wid = rng.choice(sorted(wid for wid in words if asked.get(wid, 0) == least))
    pool = [c for c in words[wid] if c.voice not in DEPRIORITISED_VOICES] or words[wid]
    return rng.choice(pool)


def fixed(pinyin: str, hanzi: str = "") -> bool:
    """Whether every syllable is said in the tone it is written with: no third tone before a third,
    no 一 or 不, whose tones speech changes."""
    try:
        sylls = py.split_marked(pinyin)
    except ValueError:
        return False
    return not any(py.tone_accepted(sylls, i, t, hanzi=hanzi) for i, s in enumerate(sylls) for t in range(1, 6) if t != s.tone)


def falls(clip: Clip) -> bool:
    """Whether each fourth tone in the clip falls FALL semitones or more, as measured (Clip.pitch):
    from the highest point of the first half of its syllable to the lowest of the second. Works for
    both two-syllable (`clip.pair`) and single-syllable (`clip.tone`) clips. A clip not measured
    counts as falling; a fourth tone too little voiced to follow does not."""
    tones = clip.pair if clip.pair is not None else ((clip.tone,) if clip.tone is not None else None)
    if not clip.pitch or not tones:
        return True
    for tone, contour in zip(tones, clip.pitch):
        if tone != 4:
            continue
        half = len(contour) // 2
        if len(contour) < 2 or max(contour[:half + 1]) - min(contour[half:]) < FALL:
            return False
    return True


def fits(clip: Clip, contrast: tuple[int, int]) -> bool:
    """Whether a two-tone contrast question can use this clip: every syllable belongs to `contrast`,
    no syllable undergoes tone sandhi, and any fourth tone falls clearly (`falls`) so the contrast
    is genuinely audible in the clip."""
    return bool(clip.pair) and set(clip.pair) <= set(contrast) and fixed(clip.pinyin, clip.hanzi) and falls(clip)


def contrast_record(store) -> dict[tuple[int, int], list[bool]]:
    """For each contrast, whether each syllable answered in a question offering its two tones was
    heard right, the oldest first."""
    out: dict[tuple[int, int], list[bool]] = defaultdict(list)
    for wid, typed, choices in store.contrast_tries():
        contrast = tuple(int(c) for c in choices)
        sylls = py.split_marked(store.word(wid).pinyin)
        out[contrast] += [given.isdigit() and int(given) == s.tone for s, given in zip(sylls, typed)]
    return dict(out)


def passed(heard: list[bool]) -> bool:
    """Whether any contiguous window of PASS_LAST syllables achieved at least PASS_RIGHT right."""
    if len(heard) < PASS_LAST:
        return False
    right = sum(heard[:PASS_LAST])
    if right >= PASS_RIGHT:
        return True
    for i in range(PASS_LAST, len(heard)):
        right += int(heard[i]) - int(heard[i - PASS_LAST])
        if right >= PASS_RIGHT:
            return True
    return False


def open_contrasts(record: dict[tuple[int, int], list[bool]] | None = None) -> list[tuple[int, int]]:
    """All six two-tone contrasts are always open as optional two-syllable drills."""
    return list(CONTRASTS)


def question(store, day: date, avoid: set[str] = frozenset(),
             rng: random.Random | None = None) -> tuple[Clip, tuple[int, int] | None] | None:
    """The clip of the next question on hearing, offering all five tones (None), drawn by each
    pair's share of misses; None if no clip fits."""
    clip = pick(store, day, avoid, rng=rng)
    return (clip, None) if clip else None


def example(pair: tuple[int, int], store, rng: random.Random | None = None) -> Clip | None:
    """A clip of a word of this tone pair, to hear it (Tones page)."""
    found = [c for c in usable(store) if c.pair == pair]
    return (rng or random).choice(found) if found else None
