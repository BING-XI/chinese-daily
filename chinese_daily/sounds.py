"""How the sounds of Mandarin are made, and how sounds often taken for one another differ
(content/sounds.toml, written for this project).

A speaking test hears each syllable's initial and final (speaking.py). When it hears another
sound than the word's, and the two are a pair the notes know (sh and x, e and ou), the lesson
follows the result with a page on the two sounds (Session._sounds_after). The Sounds list (V in
the lesson window) shows every tone, initial and final with how it has fared in what was said
(`tally`), and a page for each. A sound goes by the speech model's label for it (phones.py), with
its kind: "initial", "final" or "tone" (labels "1" to "5").
"""

from __future__ import annotations

import json
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

from . import phones as ph
from . import speaking
from .paths import CONTENT_DIR

KINDS = ("tone", "initial", "final")
# The order of the Sounds list: the tones, then initials and finals as a pinyin chart has them.
ORDER = {
    "tone": ("1", "2", "3", "4", "5"),
    "initial": ("b", "p", "m", "f", "d", "t", "n", "l", "g", "k", "h", "j", "q", "x", "zh", "ch", "sh", "r",
                "z", "c", "s"),
    "final": ("a", "o", "e", "i", "u", "v", "ai", "ei", "ao", "ou", "an", "en", "ang", "eng", "ong", "er",
              "ia", "ie", "iao", "iou", "ian", "in", "iang", "ing", "iong", "ua", "uo", "uai", "ui", "uan",
              "un", "uang", "ve", "van", "vn", "ii", "iii"),
}
DAYS = 7  # the days of speaking tries the list's records count


@dataclass(frozen=True)
class Sound:
    kind: str  # tone | initial | final
    label: str  # the speech model's label, without a tone; for a tone, "1" to "5"
    name: str  # as pinyin writes it
    made: str  # how it is said


@dataclass(frozen=True)
class Notes:
    sounds: dict[tuple[str, str], Sound]
    pairs: dict[frozenset[str], str]  # how two sounds differ, by their labels

    def sound(self, kind: str, label: str) -> Sound | None:
        return self.sounds.get((kind, label))

    def differ(self, a: str, b: str) -> str:
        """How the sounds labelled `a` and `b` differ; "" if they are no pair the notes know."""
        return self.pairs.get(frozenset((a, b)), "")

    def taken_for(self, kind: str, label: str) -> list[tuple[Sound, str]]:
        """The sounds this one is often taken for, each with how the two differ."""
        out = []
        for pair, differ in self.pairs.items():
            if label in pair:
                other = self.sound(kind, next(iter(pair - {label})))
                if other is not None:
                    out.append((other, differ))
        return out


@lru_cache(maxsize=4)
def notes(path: Path = CONTENT_DIR / "sounds.toml") -> Notes:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    sounds = {(kind, label): Sound(kind, label, entry["name"], entry["made"])
              for kind in KINDS for label, entry in raw.get(kind, {}).items()}
    pairs = {frozenset(pair["sounds"]): pair["differ"] for pair in raw.get("pair", [])}
    return Notes(sounds, pairs)


def has(pinyin: str, kind: str, label: str) -> bool:
    """Whether a word with this pinyin has the sound, or a syllable in the tone, in it."""
    word = ph.word_sounds(pinyin) or []
    if kind == "initial":
        return any(s.initial == label for s in word)
    if kind == "tone":
        return any(str(s.tone) == label for s in word)
    return any(label in s.finals for s in word)


@dataclass
class Tally:
    """How one sound or tone has fared in what was said."""

    tries: int = 0
    right: int = 0
    sure: float = 0.0  # the sum of how likely the judge found it each time
    heard: Counter = field(default_factory=Counter)  # what was heard in its place, by label

    @property
    def sureness(self) -> float:
        return self.sure / self.tries if self.tries else 0.0


def tally(log: Path, since: date | None = None) -> dict[tuple[str, str], Tally]:
    """How each sound and tone fared in the utterances logged (data/speech.jsonl, see
    microphone.Hearing), from the day `since` on: for (kind, label), how often it was to be said,
    how often it was heard right, and what was heard in its place. A tone counts only where its
    syllable's final was heard right, as in the tests."""
    out: dict[tuple[str, str], Tally] = {}

    def note(kind: str, label: str, ok: bool, sure: float | None, heard: str) -> None:
        entry = out.setdefault((kind, label), Tally())
        entry.tries += 1
        entry.right += ok
        # an utterance logged before the judge kept how sure it was says only right or wrong
        entry.sure += float(ok) if sure is None or (sure >= 1 and not ok) else sure
        if not ok:
            entry.heard[heard] += 1

    try:
        lines = log.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            row = json.loads(line)
            if since is not None and row["at"][:10] < since.isoformat():
                continue
            heard = speaking.Heard.from_json(row["heard"])
        except (ValueError, KeyError, TypeError):
            continue
        word = ph.word_sounds(heard.pinyin) or []
        if not heard.found or len(word) != len(heard.syllables):
            continue
        for own, said in zip(word, heard.syllables):
            if own.initial:
                note("initial", own.initial, said.initial_ok, said.initial_p, said.initial or "")
            note("final", own.finals[-1], said.final_ok, said.final_p, said.final)
            if said.final_ok:
                note("tone", str(own.tone), said.tone_ok, said.tone_p, str(said.tone))
    return out
