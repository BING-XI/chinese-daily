"""Judging and scoring spoken Mandarin words against speech-model frame probabilities.

Aligns Charsiu phone probabilities (listen.py, phones.py), classifies tones with the single-word
tone model (tone_model.json), tracks speaker pitch range (pitch.py), and scores each syllable using
numpy only so tests need no speech model. See docs/speaking.md and docs/speech-models.md."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import phones as ph
from . import pinyin as py
from . import pitch
from .grading import FINAL_COST, INITIAL_COST, PINYIN_COST, TONE_COST
from .memory import SPEAK_RIGHT

SOUND_OK = 0.1  # a sound this likely over its stretch is right, even if two others are likelier
SOUND_LEAST = 0.02  # and the likeliest but one is right only if it is at least this likely
SOUND_MASS = 0.1  # at least this much probability must lie in the candidate group (not silence)
TONE_OK = 0.1  # a tone this likely is right
SPEECH = 0.5  # a frame is speech when silence is less likely than this
LEAST_FRAMES = 6  # speech shorter than this (60 ms) is no word
LONGEST_S = 1.0  # nor is speech longer than this and PER_SYLLABLE_S for each of the word's syllables
PER_SYLLABLE_S = 0.6
SPARE = 2  # or holding more than this many syllables beyond the word's
WRONG_UNDER = 0.01  # a word with a part wrong scores at least this much under the mark for right
POINTS = 16  # the points of a syllable's pitch kept for drawing
SPAN = 14.0  # the semitones from the bottom of a voice to its top, until the voice is known
LEAST_SPAN = 8.0  # and the least they are ever taken to be
VOICE_KNOWN = 5  # utterances from which a voice's range is trusted
VOICE_MEMORY = 60  # rolling history of recent utterances used to estimate across-utterance pitch range
TONE_MODEL = Path(__file__).with_name("tone_model.json")
POSITIONS = ("alone", "last", "inside")  # a word of one syllable, a longer word's last syllable, one before it


@dataclass
class Voice:
    """The pitch a voice speaks in: the low and high it reaches in Hz across utterances, learned
    from the rolling 10th percentile of utterance lows (p5) and 90th percentile of utterance highs
    (p95) over the last VOICE_MEMORY utterances. A syllable's pitch is drawn between them."""

    low: float = 0.0
    high: float = 0.0
    said: int = 0  # the utterances it was learned from
    recent: list[list[float]] = field(default_factory=list)  # [[u_low, u_high], ...]

    @property
    def known(self) -> bool:
        return self.said >= VOICE_KNOWN and self.high > self.low > 0

    def learn(self, hz: np.ndarray) -> None:
        """Take an utterance's voiced pitch into the across-utterance range."""
        hz = np.asarray(hz, dtype=float)
        hz = hz[np.isfinite(hz) & (hz > 0)]
        if len(hz) < 10:
            return
        u_low, u_high = float(np.percentile(hz, 5)), float(np.percentile(hz, 95))
        if u_low <= 0 or u_high <= 0:
            return
        if self.low <= 0 or self.high <= 0 or self.high <= self.low:
            self.recent = [[round(u_low, 1), round(u_high, 1)]]
            self.said = 1
            self.low, self.high = float(u_low), float(u_high)
            return
        self.recent.append([round(u_low, 1), round(u_high, 1)])
        if len(self.recent) > VOICE_MEMORY:
            del self.recent[:-VOICE_MEMORY]
        self.said += 1
        if len(self.recent) >= 2:
            lows = [r[0] for r in self.recent]
            highs = [r[1] for r in self.recent]
            self.low = float(np.percentile(lows, 10))
            self.high = float(np.percentile(highs, 90))
        else:
            self.low, self.high = float(u_low), float(u_high)

    @classmethod
    def load(cls, path: Path) -> "Voice":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return cls(
                low=float(raw.get("low", 0.0)),
                high=float(raw.get("high", 0.0)),
                said=int(raw.get("said", 0)),
                recent=[[float(a), float(b)] for a, b in raw.get("recent", []) if a > 0 and b > 0][-VOICE_MEMORY:],
            )
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        try:
            tmp.write_text(json.dumps(asdict(self)), encoding="utf-8")
            os.replace(tmp, path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise


@dataclass
class Said:
    """One syllable of the word as it was said."""

    initial: str | None  # the initial heard, as the model labels it
    final: str  # the final heard
    tone: int  # the tone heard, 1 to 5
    initial_ok: bool
    final_ok: bool
    tone_ok: bool
    tones: list[float] = field(default_factory=list)  # how likely each of tones 1 to 5 was
    start: float = 0.0  # seconds into the recording
    end: float = 0.0
    pitch: list[float] = field(default_factory=list)  # semitones about the middle of the voice, POINTS of them
    # how likely the judge found the word's own initial (None if it has none), final and tone
    initial_p: float | None = None
    final_p: float = 1.0
    tone_p: float = 1.0
    erhua_ok: bool = True

    @property
    def sound_ok(self) -> bool:
        return self.initial_ok and self.final_ok and self.erhua_ok

    @property
    def spelt(self) -> str:
        return ph.spelt(self.initial, self.final)

    def score(self, tones: bool = True) -> float:
        """What the syllable is worth with its wrong parts taken off, as for typed pinyin."""
        lost = (0 if self.initial_ok else INITIAL_COST)
        if not self.final_ok:
            lost += FINAL_COST + (TONE_COST if tones else 0)
        elif tones and not self.tone_ok:
            lost += TONE_COST
        if self.final_ok and not self.erhua_ok:
            lost += FINAL_COST
        return max(0.0, 1 - lost)

    def parts(self, tones: bool = True) -> list[tuple[str, bool, float, float]]:
        """The syllable's parts that are judged: (name, whether it was right, how likely the judge
        found the word's own, what the part is worth). A syllable with no initial has none to
        judge, and with `tones` False the tone isn't."""
        out = []
        if self.initial_p is not None:
            out.append(("initial", self.initial_ok, self.initial_p, INITIAL_COST))
        out.append(("final", self.final_ok, self.final_p, FINAL_COST))
        if tones:
            out.append(("tone", self.tone_ok, self.tone_p, TONE_COST))
        return out


@dataclass
class Heard:
    """What was heard in a recording of a word."""

    pinyin: str  # the word's
    syllables: list[Said] = field(default_factory=list)  # one for each of the word's, in order
    found: bool = False  # whether anything was said
    low: float = -SPAN / 2  # the bottom and the top of the voice, in the semitones `Said.pitch` is in
    high: float = SPAN / 2
    reason: str = ""  # short reason when found is False ("too quiet", "too long", "not recognised")

    @classmethod
    def nothing(cls, pinyin: str, reason: str = "") -> "Heard":
        return cls(pinyin, reason=reason)

    def right(self, tones: bool = True) -> bool:
        """Whether every sound and tone of the word was heard as the word's."""
        return self.found and bool(self.syllables) and all(
            s.erhua_ok and all(ok for _, ok, _, _ in s.parts(tones)) for s in self.syllables)

    def sureness(self, tones: bool = True) -> float:
        """How sure the judge was that the parts were the word's, from 0 to 1: the mean of how
        likely it found each, a part counting by what it is worth (a tone more than a sound)."""
        parts = [part for s in self.syllables for part in s.parts(tones)]
        worth = sum(w for _, _, _, w in parts)
        return sum(p * w for _, _, p, w in parts) / worth if worth else 0.0

    def least_sure(self, tones: bool = True) -> tuple[int, str, float] | None:
        """The part the judge was least sure of: (syllable, "initial", "final" or "tone", how likely)."""
        parts = [(p, k, name) for k, s in enumerate(self.syllables) for name, _, p, _ in s.parts(tones)]
        if not self.found or not parts:
            return None
        p, k, name = min(parts)
        return k, name, p

    def score(self, tones: bool = True, accepted: bool = False) -> float:
        """The try's score from 0 to 1 (see docs/speaking.md); with `tones` False (tones not
        tested) no tone counts either way. `accepted`: the word was heard wrong and accepted as
        said right, so it scores as a word heard right, by how sure the judge was."""
        if not self.found or not self.syllables:
            return 0.0
        if accepted or self.right(tones):
            return 1 - (1 - SPEAK_RIGHT) * (1 - self.sureness(tones))
        share = sum(s.score(tones) for s in self.syllables) / len(self.syllables)
        return min(SPEAK_RIGHT - WRONG_UNDER, max(0.0, 1 - PINYIN_COST * (1 - share)))

    def mistaken(self) -> tuple[tuple[str, str, str], ...]:
        """The sounds heard as another: ("initial" or "final", the word's sound, the sound heard)
        for each, by the speech model's labels."""
        out = []
        for said, own in zip(self.syllables, ph.word_sounds(self.pinyin) or []):
            if not said.initial_ok and own.initial and said.initial:
                out.append(("initial", own.initial, said.initial))
            if not said.final_ok and said.final != own.finals[-1]:
                out.append(("final", own.finals[-1], said.final))
        return tuple(out) if self.found else ()

    @staticmethod
    def _spelt_syllable(s: Said, expected: py.Syllable | None = None) -> str:
        exp_plain = expected.plain if expected is not None else ""
        if s.final_ok:
            base = ph.spelt(s.initial, s.final, exp_plain if s.initial_ok else "")
        else:
            base = s.spelt
            if exp_plain and base == exp_plain:
                base = ph.spelt(s.initial, s.final, disambiguate=True)
        if expected is not None and expected.plain != expected.base and s.erhua_ok:
            base += "r"
        return base

    def numbered(self) -> str:
        """What was heard as pinyin with tone numbers ("ni3hao2"), "" if nothing was."""
        if not self.found:
            return ""
        try:
            expected = py.split_marked(self.pinyin)
        except ValueError:
            expected = []
        out = []
        for i, s in enumerate(self.syllables):
            exp = expected[i] if i < len(expected) else None
            base = self._spelt_syllable(s, exp).replace("ü", "v")
            if exp is not None and exp.plain != exp.base and s.erhua_ok and base.endswith("r"):
                out.append(f"{base[:-1]}{s.tone}r")
            else:
                out.append(f"{base}{s.tone}")
        return "".join(out)

    def check(self, tones: bool = True) -> py.CheckResult:
        """The syllables heard set against the word's, as typed pinyin is (for showing the result)."""
        try:
            expected = py.split_marked(self.pinyin)
        except ValueError:
            return py.CheckResult(readable=False)
        if not self.found or len(expected) != len(self.syllables):
            return py.CheckResult(readable=False)
        return py.CheckResult(readable=True, tones_given=True, syllables=[
            py.SyllableCheck(e, py.Syllable(self._spelt_syllable(s, e), s.tone), s.sound_ok, s.tone_ok or not tones)
            for e, s in zip(expected, self.syllables)])

    def describe(self) -> str:
        if not self.found:
            return f"{self.pinyin}: nothing heard"
        try:
            expected = py.split_marked(self.pinyin)
        except ValueError:
            expected = []
        said = " ".join(
            f"{py.mark(self._spelt_syllable(s, expected[i] if i < len(expected) else None), s.tone)}"
            f"{'' if s.sound_ok and s.tone_ok else '*'}"
            for i, s in enumerate(self.syllables)
        )
        tones = " | ".join(" ".join(f"{t}:{p:.2f}" for t, p in zip(ph.TONES, s.tones)) for s in self.syllables)
        return f"{self.pinyin}: heard {said}, score {self.score():.0%}  (tones {tones})"

    def to_json(self) -> dict:
        data = asdict(self)
        if not self.reason:
            data.pop("reason", None)
        return data

    @classmethod
    def from_json(cls, data: dict) -> "Heard":
        return cls(data["pinyin"], [Said(**s) for s in data.get("syllables", [])], bool(data.get("found")),
                   float(data.get("low", -SPAN / 2)), float(data.get("high", SPAN / 2)),
                   str(data.get("reason", "")))


# ---------------------------------------------------------------- tones
def tone_evidence(p: np.ndarray, start: int, end: int, position: str) -> np.ndarray:
    """What the tone classifier is given for a final lying in frames `start` to `end` of the
    model's probabilities `p`: the log of how likely each of the five tones is across the whole
    stretch and across each third of it (summed over the finals), whether the syllable stands
    alone, last or inside its word, and the log of its length."""
    end = max(end, start + 1)
    cuts = np.linspace(start, end, 4).astype(int)

    def tones(a: int, b: int) -> np.ndarray:
        likely = p[a: max(a + 1, b)][:, ph.FINAL_IDS].sum(axis=1).mean(axis=0)
        return np.log(likely / max(likely.sum(), 1e-9) + 1e-3)

    return np.concatenate([tones(start, end), *(tones(cuts[i], cuts[i + 1]) for i in range(3)),
                           [float(position == q) for q in POSITIONS], [np.log((end - start) / 20)]])


@dataclass
class ToneModel:
    """The classifier that turns `tone_evidence` into how likely each tone is: one linear layer
    and a softmax, on the evidence standardised by its mean and spread in the training recordings."""

    mean: np.ndarray
    std: np.ndarray
    weights: np.ndarray  # one row for each piece of evidence, one column for each tone
    bias: np.ndarray

    def probabilities(self, evidence: np.ndarray) -> np.ndarray:
        z = ((evidence - self.mean) / self.std) @ self.weights + self.bias
        e = np.exp(z - z.max())
        return e / e.sum()

    @classmethod
    def load(cls, path: Path = TONE_MODEL) -> "ToneModel | None":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(*(np.array(data[k], dtype=float) for k in ("mean", "std", "weights", "bias")))
        except (OSError, ValueError, KeyError):
            return None

    def save(self, path: Path = TONE_MODEL, **notes) -> None:
        data = {k: np.round(getattr(self, k), 5).tolist() for k in ("mean", "std", "weights", "bias")}
        path.write_text(json.dumps({**notes, **data}, ensure_ascii=False) + "\n", encoding="utf-8")


@lru_cache(maxsize=1)
def tone_model() -> ToneModel | None:
    return ToneModel.load()


def tone_probabilities(evidence: np.ndarray, model: ToneModel | None = None) -> np.ndarray:
    """How likely each of tones 1 to 5 is, by the classifier; without one (tone_model.json
    missing), as the speech model has it across the final's whole stretch."""
    model = model or tone_model()
    if model is not None:
        return model.probabilities(evidence)
    raw = np.exp(evidence[:5])
    return raw / raw.sum()


def _position(k: int, n: int) -> str:
    return "alone" if n == 1 else "last" if k == n - 1 else "inside"


def _likeliest(likely: np.ndarray, names: list[str] | tuple[str, ...], own: str) -> tuple[bool, str, float]:
    """Whether the word's own sound is right, going by how likely each sound of its kind is over
    its stretch: requires at least SOUND_MASS total probability in the group and SOUND_LEAST raw
    probability for `own` so omitted sounds aligned to silence frames cannot pass, then judges
    within the group (likeliest, next likeliest and SOUND_LEAST, or SOUND_OK). Returns (ok, sound
    heard, raw probability of `own`)."""
    at = names.index(own)
    raw = float(likely[at])
    mass = float(likely.sum())
    if mass < SOUND_MASS or raw < SOUND_LEAST:
        return False, names[int(likely.argmax())], raw
    norm = likely / mass
    higher = int((norm > norm[at]).sum())
    ok = higher == 0 or (higher == 1 and norm[at] >= SOUND_LEAST) or norm[at] >= SOUND_OK
    return bool(ok), own if ok else names[int(norm.argmax())], raw


# ---------------------------------------------------------------- the judgement
def assess(logp: np.ndarray, audio: np.ndarray, pinyin: str, voice: Voice | None = None,
           tones: ToneModel | None = None, hanzi: str = "") -> Heard:
    """Assess a spoken recording of the word with this pinyin (see docs/speaking.md):
    `logp` is the speech model's frame log-probabilities and `audio` is 16 kHz samples.
    With a `voice`, pitch is placed in its range and updates the voice model.
    `tones`: override for the default classifier in tone_model.json.
    `hanzi`: optional characters for accurate 一/不 tone-sandhi rules."""
    word = ph.word_sounds(pinyin)
    if word is None:
        return Heard.nothing(pinyin, "not recognised")
    expected = py.split_marked(pinyin)
    p = np.exp(logp)
    speech = int((p[:, ph.SIL_ID] < SPEECH).sum()) * ph.FRAME_S
    if speech < LEAST_FRAMES * ph.FRAME_S:
        return Heard.nothing(pinyin, "too quiet")
    if speech > LONGEST_S + PER_SYLLABLE_S * len(word) or ph.syllables_heard(logp) > len(word) + SPARE:
        return Heard.nothing(pinyin, "background noise or too long")  # more than the word: a video talking, or someone else
    segments = ph.align(logp, word)
    if segments is None:
        return Heard.nothing(pinyin, "not recognised")
    f0 = pitch.follow(audio)
    f0 = np.append(f0, np.full(max(0, len(p) - len(f0)), np.nan))[: len(p)]
    voiced = pitch.clean(f0[~np.isnan(f0)])
    if voice is not None and voice.known:  # the middle of the voice, and its bottom and top about that
        middle = float(np.sqrt(voice.low * voice.high))
        half = max(LEAST_SPAN, 12 * float(np.log2(voice.high / voice.low))) / 2
    else:
        middle, half = (float(np.median(voiced)) if len(voiced) else 0.0), SPAN / 2
    initials = [ph.PHONES[i] for i in ph.INITIAL_IDS]
    out = []
    for k, sounds in enumerate(word):
        mine = [g for g in segments if g.syllable == k]
        first = next((g for g in mine if g.phone in initials), None)
        finals = [g for g in mine if g.is_final]
        a, b = finals[0].start, finals[-1].end
        initial, initial_ok, initial_p = sounds.initial, True, None
        if first is not None:
            init_p = p[first.start: first.end][:, ph.INITIAL_IDS].mean(axis=0)
            initial_ok, initial, initial_p = _likeliest(init_p, initials, sounds.initial)
            if not initial_ok and float(init_p.sum()) < SOUND_MASS:
                initial = None
        final, final_ok, final_p = sounds.finals[-1], True, 1.0
        for g, name in zip(finals, sounds.finals):  # weng is two: u and eng
            ok, said, sure = _likeliest(p[g.start: g.end][:, ph.FINAL_IDS].sum(axis=2).mean(axis=0), ph.FINALS, name)
            final_ok, final_p = final_ok and ok, min(final_p, sure)
            if not ok:
                final = said
        erhua_ok = True
        if sounds.erhua:
            rr = next((g for g in mine if g.phone == "rr"), None)
            if rr is not None:
                rr_frames = p[rr.start: rr.end]
                rr_p = float(rr_frames[:, ph.INDEX["rr"]].mean())
                non_sil = float((1.0 - rr_frames[:, ph.SIL_ID]).mean())
                erhua_ok = rr_p >= SOUND_LEAST and non_sil >= SOUND_MASS
            else:
                erhua_ok = False
        likely = tone_probabilities(tone_evidence(p, a, b, _position(k, len(word))), tones)
        if len(word) == 1 and sounds.tone == py.NEUTRAL:
            # Standalone neutral particles have no preceding syllable to anchor pitch.
            own = py.NEUTRAL
            tone_ok = True
            tone = py.NEUTRAL
        else:
            own = max((t for t in ph.TONES if py.tone_accepted(expected, k, t, hanzi=hanzi)), key=lambda t: likely[t - 1])
            tone_ok = bool(likely[own - 1] >= (TONE_OK / 2 if sounds.tone == py.NEUTRAL else TONE_OK))
            tone = sounds.tone if tone_ok else int(likely.argmax()) + 1
        hz = pitch.clean(f0[a:b][~np.isnan(f0[a:b])])
        drawn = (12 * np.log2(pitch.resample(hz, POINTS) / middle)).round(2).tolist() if len(hz) >= 2 and middle else []
        out.append(Said(initial, final, tone, initial_ok, final_ok, tone_ok,
                        [round(float(x), 3) for x in likely], round(mine[0].start * ph.FRAME_S, 2),
                        round(mine[-1].end * ph.FRAME_S, 2), drawn,
                        None if initial_p is None else round(initial_p, 3), round(final_p, 3),
                        round(float(likely[own - 1]), 3), erhua_ok))
    if voice is not None and out:
        voice.learn(voiced)
    return Heard(pinyin, out, True, -half, half)
