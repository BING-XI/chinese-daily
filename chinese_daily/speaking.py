"""
Judging a word said into the microphone: whether each syllable's initial, final and tone were the
word's.

`assess` takes the speech model's label probabilities for each 10 ms of a recording (listen.py), the
recording itself and the word's pinyin. A recording is no try at the word, and nothing is heard in it,
if it holds too little speech (LEAST_FRAMES) or too much: over LONGEST_S and PER_SYLLABLE_S a
syllable, or SPARE syllables more than the word has. (Native speakers take at most 0.9 s over a word
of one or two syllables, and at most two syllables too many are heard in theirs; a video talking in
the room gives ten in two seconds.) Otherwise it finds where each sound of the word lies in the
recording (phones.align), and judges each syllable:

- The initial and the final by how likely the model finds the word's own sound over its stretch of
  the recording, among the initials or among the finals whatever their tone. It is right if it is the
  likeliest there, or the next likeliest and at least SOUND_LEAST likely, or at least SOUND_OK likely;
  otherwise the likeliest is what was heard instead ("l" for "n", "an" for "ang"). The model takes one
  sound for its neighbour often enough in a word said alone and slowly (t for b, ao for a) that the
  next likeliest still passes, but not when the model is all but sure of the other (x at 98% and sh
  at 1% is x).
- The tone by the model's say for each tone, summed over the finals, across the final's stretch and
  across each third of it (a third tone said in full is low and then rises, which the model hears as a
  third tone followed by a second). The model learned its tones from running speech, where a third
  tone never rises and a tone is known by its neighbours, so what it says of a word said alone is put
  right by a small classifier (`ToneModel`, tone_model.json) trained on recordings of single words by
  native speakers (tools/train_tones.py). It takes those probabilities, the syllable's length and
  whether it is a word of its own, a word's last syllable or one before, and gives how likely each of
  the five tones is. The word's own tone is right if it is at least TONE_OK likely (the neutral tone,
  which speakers from Taiwan seldom use, half that); otherwise the likeliest is what was heard. A tone
  that speech changes counts as right either way (pinyin.tone_accepted: 不 bú, 一 yí and yì, a third
  tone before a third).

Measured on 640 syllables in 420 recordings of course words by twelve native speakers (Lingua Libre):
a sound is called wrong in 6% of the syllables, and a tone in 5%, when each speaker is judged by a
classifier trained on the others. So the judge is wrong about one right syllable in ten, and nine
recordings in ten pass as the word they say; the result page lets a word heard wrongly be counted as
said rightly (as it does a meaning, and it then scores as a word heard rightly does). A tone other
than the word's passes in 7% of cases, and a recording passes as another word in 1 of 420. Tones are
least sure in a word of one syllable: there a second tone passes for a third in two cases of five, and
a third for a second or a fourth, or a fourth for a third, in one of four, since a third tone said
alone either dips and rises like a second or stays low and falls like a fourth. The neutral tone is
judged loosely, because many of the speakers (those from Taiwan) say such syllables in full.
tools/check_speaking.py and tools/train_tones.py measure all this again.

A word heard rightly in every part scores from SPEAK_RIGHT (75%, the mark for right, as for writing)
to 100%, by how sure the judge was: the mean of how likely it found each part to be the word's own, a
part counting by what it is worth (INITIAL_COST, FINAL_COST, TONE_COST). Native speakers' recordings
score 98% at the median and 92% or more nine times in ten, so the score says how much like theirs the
word sounded to the judge; the result page names the part it was least sure of. It is not a teacher's
mark: the judge is least sure of what it hears worst (a third tone said alone), whoever says it. A
word with a part wrong scores as typed pinyin does (grading.py), and never as much as a word heard
rightly: each syllable is worth 1, and loses INITIAL_COST for a wrong initial, FINAL_COST for a wrong
final and TONE_COST for a wrong tone (a tone counts only with the final right), and the try loses
PINYIN_COST times the share lost. So one tone wrong in a word of one syllable scores 57%, and a word
has to be said rightly throughout to be right. Numpy only: the tests need no speech model.

The pitch of each syllable is kept for drawing (pitch.follow), in semitones about the middle of the
voice (`Voice`: the range a voice has been heard to speak in). It has no say in the tone: a third tone
is often said in a creak that has no pitch to follow.
"""

from __future__ import annotations

import json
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
VOICE_MEMORY = 40  # each new utterance moves the range by at least one part in this many
TONE_MODEL = Path(__file__).with_name("tone_model.json")
POSITIONS = ("alone", "last", "inside")  # a word of one syllable, a longer word's last syllable, one before it


@dataclass
class Voice:
    """The pitch a voice speaks in: the low and the high it reaches in Hz, learned from what it has
    said (the 5th and 95th percentile of each utterance's voiced pitch, averaged over the
    utterances, the latest VOICE_MEMORY counting most). A syllable's pitch is drawn between them."""

    low: float = 0.0
    high: float = 0.0
    said: int = 0  # the utterances it was learned from

    @property
    def known(self) -> bool:
        return self.said >= VOICE_KNOWN and self.high > self.low > 0

    def learn(self, hz: np.ndarray) -> None:
        """Take an utterance's voiced pitch into the range."""
        if len(hz) < 10:
            return
        low, high = np.percentile(hz, [5, 95])
        share = 1 / min(self.said + 1, VOICE_MEMORY)
        if self.said:  # in semitones, so the average is of what is heard
            low = self.low * (low / self.low) ** share
            high = self.high * (high / self.high) ** share
        self.low, self.high, self.said = float(low), float(high), self.said + 1

    @classmethod
    def load(cls, path: Path) -> "Voice":
        try:
            return cls(**json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self)), encoding="utf-8")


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

    @property
    def sound_ok(self) -> bool:
        return self.initial_ok and self.final_ok

    @property
    def spelt(self) -> str:
        return ph.spelt(self.initial, self.final)

    def score(self, tones: bool = True) -> float:
        """What the syllable is worth with its wrong parts taken off, as for typed pinyin."""
        lost = (0 if self.initial_ok else INITIAL_COST)
        if not self.final_ok:
            lost += FINAL_COST + TONE_COST
        elif tones and not self.tone_ok:
            lost += TONE_COST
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

    @classmethod
    def nothing(cls, pinyin: str) -> "Heard":
        return cls(pinyin)

    def right(self, tones: bool = True) -> bool:
        """Whether every sound and tone of the word was heard as the word's."""
        return self.found and bool(self.syllables) and all(
            ok for s in self.syllables for _, ok, _, _ in s.parts(tones))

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
        """The try's score from 0 to 1 (see the top of this file); with `tones` False (tones not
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

    def numbered(self) -> str:
        """What was heard as pinyin with tone numbers ("ni3hao2"), "" if nothing was."""
        return "".join(f"{s.spelt.replace('ü', 'v')}{s.tone}" for s in self.syllables) if self.found else ""

    def check(self, tones: bool = True) -> py.CheckResult:
        """The syllables heard set against the word's, as typed pinyin is (for showing the result)."""
        try:
            expected = py.split_marked(self.pinyin)
        except ValueError:
            return py.CheckResult(readable=False)
        if not self.found or len(expected) != len(self.syllables):
            return py.CheckResult(readable=False)
        return py.CheckResult(readable=True, tones_given=True, syllables=[
            py.SyllableCheck(e, py.Syllable(s.spelt, s.tone), s.sound_ok, s.tone_ok or not tones)
            for e, s in zip(expected, self.syllables)])

    def describe(self) -> str:
        if not self.found:
            return f"{self.pinyin}: nothing heard"
        said = " ".join(f"{py.mark(s.spelt, s.tone)}{'' if s.sound_ok and s.tone_ok else '*'}" for s in self.syllables)
        tones = " | ".join(" ".join(f"{t}:{p:.2f}" for t, p in zip(ph.TONES, s.tones)) for s in self.syllables)
        return f"{self.pinyin}: heard {said}, score {self.score():.0%}  (tones {tones})"

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict) -> "Heard":
        return cls(data["pinyin"], [Said(**s) for s in data.get("syllables", [])], bool(data.get("found")),
                   float(data.get("low", -SPAN / 2)), float(data.get("high", SPAN / 2)))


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
    its stretch (it is the likeliest, the next likeliest and SOUND_LEAST likely, or SOUND_OK
    likely), the sound heard, and how likely the word's own was."""
    at = names.index(own)
    higher = int((likely > likely[at]).sum())
    ok = higher == 0 or (higher == 1 and likely[at] >= SOUND_LEAST) or likely[at] >= SOUND_OK
    return bool(ok), own if ok else names[int(likely.argmax())], float(likely[at])


# ---------------------------------------------------------------- the judgement
def assess(logp: np.ndarray, audio: np.ndarray, pinyin: str, voice: Voice | None = None,
           tones: ToneModel | None = None) -> Heard:
    """What was said in a recording of the word with this pinyin (see the top of this file):
    `logp` the speech model's log-probabilities for each frame, `audio` the samples at 16 kHz.
    With a `voice`, the pitch is placed in its range, and the voice learns from the recording.
    `tones`: the tone classifier, if not the one in tone_model.json."""
    word = ph.word_sounds(pinyin)
    if word is None:
        return Heard.nothing(pinyin)
    expected = py.split_marked(pinyin)
    p = np.exp(logp)
    speech = int((p[:, ph.SIL_ID] < SPEECH).sum()) * ph.FRAME_S
    if speech < LEAST_FRAMES * ph.FRAME_S:
        return Heard.nothing(pinyin)
    if speech > LONGEST_S + PER_SYLLABLE_S * len(word) or ph.syllables_heard(logp) > len(word) + SPARE:
        return Heard.nothing(pinyin)  # more than the word: a video talking, or someone else
    segments = ph.align(logp, word)
    if segments is None:
        return Heard.nothing(pinyin)
    f0 = pitch.follow(audio)
    f0 = np.append(f0, np.full(max(0, len(p) - len(f0)), np.nan))[: len(p)]
    voiced = f0[~np.isnan(f0)]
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
            initial_ok, initial, initial_p = _likeliest(p[first.start: first.end][:, ph.INITIAL_IDS].mean(axis=0),
                                                        initials, sounds.initial)
        final, final_ok, final_p = sounds.finals[-1], True, 1.0
        for g, name in zip(finals, sounds.finals):  # weng is two: u and eng
            ok, said, sure = _likeliest(p[g.start: g.end][:, ph.FINAL_IDS].sum(axis=2).mean(axis=0), ph.FINALS, name)
            final_ok, final_p = final_ok and ok, min(final_p, sure)
            if not ok:
                final = said
        likely = tone_probabilities(tone_evidence(p, a, b, _position(k, len(word))), tones)
        own = max((t for t in ph.TONES if py.tone_accepted(expected, k, t)), key=lambda t: likely[t - 1])
        tone_ok = bool(likely[own - 1] >= (TONE_OK / 2 if sounds.tone == py.NEUTRAL else TONE_OK))
        tone = sounds.tone if tone_ok else int(likely.argmax()) + 1
        hz = pitch.clean(f0[a:b][~np.isnan(f0[a:b])])
        drawn = (12 * np.log2(pitch.resample(hz, POINTS) / middle)).round(2).tolist() if len(hz) >= 2 and middle else []
        out.append(Said(initial, final, tone, initial_ok, final_ok, tone_ok,
                        [round(float(x), 3) for x in likely], round(mine[0].start * ph.FRAME_S, 2),
                        round(mine[-1].end * ph.FRAME_S, 2), drawn,
                        None if initial_p is None else round(initial_p, 3), round(final_p, 3),
                        round(float(likely[own - 1]), 3)))
    if voice is not None:
        voice.learn(voiced)
    return Heard(pinyin, out, True, -half, half)
