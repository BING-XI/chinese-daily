"""Pinyin-to-phone mapping and Viterbi alignment for Charsiu's Mandarin speech model.

Maps pinyin syllables to Charsiu phone labels and aligns model frame probabilities (`align`, `runs`)
using numpy only so tests need no speech model. See docs/speech-models.md and docs/speaking.md."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import pinyin as py

FRAME_S = 0.01  # the model gives one label per 10 ms
KIND = 0.1  # what a frame of another sound of the same kind (initial or final) counts for, in `align`
LINK = 5  # frames between two finals heard that still make them one syllable
SIL = "[SIL]"
INITIALS = ("b", "c", "ch", "d", "f", "g", "h", "j", "k", "l", "m", "n", "p", "q", "r", "rr", "s", "sh",
            "t", "x", "z", "zh")
FINALS = ("a", "ai", "an", "ang", "ao", "e", "ei", "en", "eng", "er", "i", "ia", "ian", "iang", "iao",
          "ie", "ii", "iii", "in", "ing", "iong", "iou", "o", "ong", "ou", "u", "ua", "uai", "uan",
          "uang", "ui", "un", "uo", "v", "van", "ve", "vn")
TONES = (1, 2, 3, 4, 5)


def _phones() -> tuple[str, ...]:
    """The model's labels in its own order: alphabetical, each final with tones 1 to 5."""
    out = []
    for name in sorted(INITIALS + FINALS):
        out += [name] if name in INITIALS else [f"{name}{t}" for t in TONES]
    return ("[PAD]", SIL, "[UNK]", *out)


PHONES = _phones()
INDEX = {p: i for i, p in enumerate(PHONES)}
SIL_ID = INDEX[SIL]
INITIAL_IDS = np.array([INDEX[p] for p in INITIALS if p != "rr"])
# FINAL_IDS[f, t - 1] is the label of final f with tone t
FINAL_IDS = np.array([[INDEX[f"{f}{t}"] for t in TONES] for f in FINALS])

# Syllables written with y or w, which have no initial, and the finals written otherwise after one.
_WHOLE = {"yi": "i", "ya": "ia", "yan": "ian", "yang": "iang", "yao": "iao", "ye": "ie", "yin": "in",
          "ying": "ing", "yong": "iong", "you": "iou", "yo": "o", "yu": "v", "yuan": "van", "yue": "ve",
          "yun": "vn", "wu": "u", "wa": "ua", "wai": "uai", "wan": "uan", "wang": "uang", "wei": "ui",
          "wen": "un", "wo": "uo"}
_AFTER = {"iu": "iou", "ü": "v", "üe": "ve", "ue": "ve", "üan": "van", "ün": "vn"}
_ROUNDED = {"u": "v", "ue": "ve", "uan": "van", "un": "vn"}  # after j, q and x, u is ü
_SPELT = ("zh", "ch", "sh", "b", "p", "m", "f", "d", "t", "n", "l", "g", "k", "h", "j", "q", "x", "r",
          "z", "c", "s")


@dataclass(frozen=True)
class Sounds:
    """A syllable as the model hears it."""

    initial: str | None
    finals: tuple[str, ...]  # one final, or two for weng (u + eng); without tones
    tone: int
    erhua: bool = False

    def phones(self, tone: int | None = None) -> list[str]:
        t = tone or self.tone
        return (([self.initial] if self.initial else []) + [f"{f}{t}" for f in self.finals]
                + (["rr"] if self.erhua else []))


def sounds(s: py.Syllable) -> Sounds | None:
    """A pinyin syllable's sounds; None for one the model has no labels for (hm, ng, m, n)."""
    base, tone = s.plain, s.tone or py.NEUTRAL
    erhua = s.plain != s.base
    if base == "weng":
        return Sounds(None, ("u", "eng"), tone, erhua)
    if base in _WHOLE:
        return Sounds(None, (_WHOLE[base],), tone, erhua)
    initial = next((i for i in _SPELT if base.startswith(i) and len(base) > len(i)), None)
    final = base[len(initial):] if initial else base
    if initial in ("zh", "ch", "sh", "r") and final == "i":
        final = "iii"
    elif initial in ("z", "c", "s") and final == "i":
        final = "ii"
    elif initial in ("j", "q", "x") and final in _ROUNDED:
        final = _ROUNDED[final]
    final = _AFTER.get(final, final)
    if final not in FINALS:
        return None
    return Sounds(initial, (final,), tone, erhua)


def word_sounds(pinyin: str) -> list[Sounds] | None:
    """The sounds of each syllable of dictionary pinyin; None if a syllable has none, or it isn't pinyin."""
    try:
        sylls = py.split_marked(pinyin)
    except ValueError:
        return None
    out = [sounds(s) for s in sylls]
    return out if out and all(out) else None


def spelt(initial: str | None, final: str | tuple[str, ...], expected: str = "", disambiguate: bool = False) -> str:
    """Toneless pinyin for an initial and a final (or finals tuple) as the model labels them:
    (None, "iou") -> "you", ("j", "v") -> "ju", ("sh", "iii") -> "shi", ("l", "v") -> "lü",
    (None, ("u", "eng")) -> "weng", (None, "o", "yo") -> "yo". With `disambiguate`, combinations
    that would otherwise spell like another Mandarin syllable keep a hyphen (e.g. ("sh", "i") ->
    "sh-i", ("j", "u") -> "j-u")."""
    if isinstance(final, tuple):
        if initial is None and final == ("u", "eng"):
            return "weng"
        final = final[-1]
    if final in ("ii", "iii"):
        return (initial or "") + "i"
    if initial is None:
        if final == "eng" and expected == "weng":
            return "weng"
        if final == "o" and expected == "yo":
            return "yo"
        whole = {v: k for k, v in _WHOLE.items() if k != "yo"}
        return whole.get(final, final)
    if disambiguate:
        if initial in ("zh", "ch", "sh", "r", "z", "c", "s") and final == "i":
            return f"{initial}-i"
        if initial in ("j", "q", "x") and final in ("u", "uan", "un"):
            return f"{initial}-{final}"
    if final in ("v", "ve", "van", "vn"):
        if initial in ("j", "q", "x"):
            return initial + {"v": "u", "ve": "ue", "van": "uan", "vn": "un"}[final]
        return initial + {"v": "ü", "ve": "üe", "van": "üan", "vn": "ün"}[final]
    return initial + {"iou": "iu"}.get(final, final)


# ---------------------------------------------------------------- reading the frames
def runs(logp: np.ndarray, least: int = 3) -> list[tuple[str, int, int]]:
    """The model's most likely label for each stretch of frames, as (label, first frame, frame
    after the last), with silence and stretches shorter than `least` frames left out."""
    if not len(logp):
        return []
    ids = logp.argmax(axis=1)
    out: list[tuple[str, int, int]] = []
    start = 0
    for i in range(1, len(ids) + 1):
        if i == len(ids) or ids[i] != ids[start]:
            if ids[start] != SIL_ID and ids[start] > 2 and i - start >= least:
                out.append((PHONES[ids[start]], start, i))
            start = i
    return out


def syllables_heard(logp: np.ndarray) -> int:
    """How many syllables the frames hold, read without a word in mind: the stretches of finals,
    counting finals that follow one another with no initial and at most LINK frames between them as
    one (a final said slowly is often heard as two, ao as a and then u)."""
    count, last = 0, None
    for name, start, end in runs(logp):
        if not name[-1].isdigit():
            last = None
            continue
        if last is None or start - last > LINK:
            count += 1
        last = end
    return count


@dataclass
class Segment:
    """Where one sound of a word lies in a recording."""

    phone: str  # the label looked for, such as "zh" or "ong1"
    syllable: int  # which syllable of the word it belongs to
    start: int  # first frame
    end: int  # the frame after the last

    @property
    def is_final(self) -> bool:
        return self.phone[-1].isdigit()


def align(logp: np.ndarray, word: list[Sounds], tone_free: bool = True) -> list[Segment] | None:
    """Where each sound of the word lies in the frames: the most likely path through its sounds in
    order, each lasting at least one frame, with silence allowed at either end and between
    syllables. With `tone_free`, a final may be said with any tone (its frames score by the
    likeliest tone at each), so that a wrong tone doesn't move the sounds' edges. None if the
    recording has fewer frames than the word has sounds."""
    if not word or not len(logp):
        return None
    states: list[tuple[str, int] | None] = [None]  # None: silence, which may be skipped
    for k, s in enumerate(word):
        states += [(p, k) for p in s.phones()] + [None]
    n, frames = len(states), len(logp)
    if n < 2 or frames < sum(st is not None for st in states):
        return None
    p = np.exp(logp)
    any_final = p[:, FINAL_IDS.ravel()].sum(axis=1)
    any_initial = p[:, INITIAL_IDS].sum(axis=1) + p[:, INDEX["rr"]]
    emit = np.empty((frames, n))
    for j, st in enumerate(states):
        if st is None:
            emit[:, j] = logp[:, SIL_ID]
        elif st[0][-1].isdigit():
            own = p[:, FINAL_IDS[FINALS.index(st[0][:-1])]].max(axis=1) if tone_free else p[:, INDEX[st[0]]]
            other = np.maximum(0.0, any_final - own)
            emit[:, j] = np.log(np.clip(own + KIND * other, 1e-12, 1.0))
        else:
            own = p[:, INDEX[st[0]]]
            other = np.maximum(0.0, any_initial - own)
            emit[:, j] = np.log(np.clip(own + KIND * other, 1e-12, 1.0))
    skip = np.array([j >= 2 and states[j - 1] is None for j in range(n)])  # over a silence
    score = np.full(n, -np.inf)
    score[0] = emit[0, 0]
    score[1] = emit[0, 1]
    back = np.zeros((frames, n), dtype=np.int8)  # how far back the best path came from: 0, 1 or 2
    for t in range(1, frames):
        stay = score
        step = np.concatenate(([-np.inf], score[:-1]))
        jump = np.where(skip, np.concatenate(([-np.inf, -np.inf], score[:-2])), -np.inf)
        options = np.stack([stay, step, jump])
        back[t] = options.argmax(axis=0)
        score = options.max(axis=0) + emit[t]
    j = n - 1 if score[n - 1] >= score[n - 2] else n - 2
    if not np.isfinite(score[j]):
        return None
    path = np.empty(frames, dtype=int)
    for t in range(frames - 1, -1, -1):
        path[t] = j
        j -= back[t, j]
    out: list[Segment] = []
    for j, st in enumerate(states):
        if st is None:
            continue
        at = np.nonzero(path == j)[0]
        if not len(at):
            return None
        out.append(Segment(st[0], st[1], int(at[0]), int(at[-1]) + 1))
    return out
