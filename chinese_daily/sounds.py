"""Mandarin sound notes, confusable sound pairs, and spoken-accuracy tallies.

Loads pronunciation guides from content/sounds.toml and summarises per-sound accuracy from
data/speech.jsonl for the Sounds list and pair explainers. See docs/speaking.md."""

from __future__ import annotations

import json
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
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


# Self-contained pronunciation cues for Mandarin initials, finals, and deceptive pinyin spellings
# that have no close English equivalent (shown on speaking tests and pronunciation course drills).
ALIEN_INITIALS: dict[str, tuple[str, str]] = {
    "j": ("j", "Keep your tongue tip down behind your lower teeth, press the flat of your tongue to the roof of your mouth with spread lips, and release with no puff of air. It sounds flatter and sharper than English ‘j’."),
    "q": ("q", "Keep your tongue tip down behind your lower teeth, press the flat of your tongue to the roof of your mouth with spread lips, and release with a strong puff of air. It is flatter than English ‘ch’ and never sounds like ‘kw’."),
    "x": ("x", "Keep your tongue tip down behind your lower teeth, spread your lips, and breathe a soft hiss over the flat of your tongue. It sits between English ‘s’ and ‘sh’, never ‘ks’ or ‘z’."),
    "zh": ("zh", "Curl your tongue tip up and back behind the tooth ridge, keep your lips flat rather than rounded, and release without a puff of air."),
    "ch": ("ch", "Curl your tongue tip up and back behind the tooth ridge, keep your lips flat rather than rounded, and release with a strong puff of air."),
    "sh": ("sh", "Curl your tongue tip up and back behind the tooth ridge and hiss with flat, unrounded lips. Your tongue sits further back than in English ‘sh’."),
    "r": ("r", "Curl your tongue tip up and back to the same spot as ‘sh’ without touching the roof of your mouth, turn your voice on, and keep your lips flat instead of rounding them as in English ‘red’."),
    "z": ("z", "Press your tongue tip behind your upper teeth and release it without voicing or a puff of air, like the ‘ds’ in ‘kids’ rather than a buzzing English ‘z’."),
    "c": ("c", "Press your tongue tip behind your upper teeth and release it with a strong puff of air, like the ‘ts’ in ‘cats’, never ‘k’ or ‘s’."),
    "h": ("h", "Raise the back of your tongue towards your soft palate and breathe out with a light rasp, rougher than English ‘h’ and closer to Scottish ‘loch’."),
}

ALIEN_FINALS: dict[str, tuple[str, str]] = {
    "ii": ("i (after z, c, s)", "This is not ‘ee’. Leave your tongue tip behind your upper teeth where ‘z’, ‘c’, or ‘s’ placed it, spread your lips, and voice a steady buzz."),
    "iii": ("i (after zh, ch, sh, r)", "This is not ‘ee’. Keep your tongue tip curled back where ‘zh’, ‘ch’, ‘sh’, or ‘r’ placed it, hold your lips flat rather than rounded, and voice straight through."),
    "v": ("ü", "Say ‘ee’ as in ‘see’, then round your lips tightly as if saying ‘oo’ without moving your tongue back."),
    "ve": ("üe", "Start with a brief ‘ü’ (‘ee’ with rounded lips) and glide into the ‘e’ of ‘bed’."),
    "van": ("üan", "Start with a brief ‘ü’ (‘ee’ with rounded lips) and glide into ‘en’ as in ‘bed’ plus ‘n’, not ‘oo-ahn’."),
    "vn": ("ün", "Say ‘ü’ (‘ee’ with rounded lips) and finish straight on ‘n’."),
    "e": ("e", "Say a rounded ‘o’ with your tongue pulled back, then spread your lips flat without moving your tongue. It sounds like a tense ‘uh’, not ‘eh’ or ‘ee’."),
    "er": ("er", "Say a relaxed ‘uh’ vowel in the middle of your mouth while curling your tongue tip up and back, closer to an American ‘er’."),
    "ian": ("ian / yan", "Although pinyin writes an ‘a’, you say ‘e’ as in ‘bed’. Glide from a brief ‘ee’ into ‘en’ so it rhymes with ‘yen’, not ‘ee-ahn’."),
    "ui": ("ui", "There is an unspoken ‘e’ in the middle, so glide from a brief ‘oo’ into ‘ay’ (like ‘way’, not ‘oo-ee’)."),
    "iou": ("iu", "There is an unspoken ‘o’ in the middle, so glide from a brief ‘ee’ into ‘oh’ (like ‘yoh’, not ‘ee-oo’)."),
    "un": ("un", "There is an unspoken ‘e’ in the middle, so glide from a brief ‘oo’ into ‘uhn’ (like ‘wun’, not ‘oon’)."),
    "iong": ("iong / yong", "Start with a brief rounded ‘ü’ rather than a flat ‘ee’, and glide into ‘ong’."),
    "o": ("o (after b, p, m, f)", "Add a brief ‘oo’ glide before the ‘o’ so it sounds like ‘wo’ (as in ‘bwo’ or ‘mwo’), rather than a plain English ‘o’."),
}
NEUTRAL_E_TIP = ("e (neutral)", "Say a short, light ‘uh’ like the ‘a’ in ‘sofa’, keeping it brief and your lips unrounded.")
ERHUA_TIP = ("-r (erhua)", "Curl your tongue tip up and back at the end of the syllable so the ‘r’ blends straight into the vowel.")


def alien_tips(pinyins: list[str]) -> list[tuple[str, str]]:
    """Deduplicated `(label, explanation)` cues for Mandarin sounds in `pinyins` that are foreign or
    deceptively spelt for an English speaker, in order of appearance."""
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []

    def add(key: tuple[str, str], item: tuple[str, str]) -> None:
        if key not in seen:
            seen.add(key)
            out.append(item)

    for pinyin in pinyins:
        for s in ph.word_sounds(pinyin) or ():
            if s.initial in ALIEN_INITIALS:
                add(("initial", s.initial), ALIEN_INITIALS[s.initial])
            for f in s.finals:
                if f == "e":
                    if s.tone == 5:
                        add(("final", "e5"), NEUTRAL_E_TIP)
                    else:
                        add(("final", "e"), ALIEN_FINALS["e"])
                elif f in ("iou", "ui", "un") and s.initial is None:
                    continue  # written transparently as you / wei / wen without an initial
                elif f == "o" and s.initial not in ("b", "p", "m", "f"):
                    continue  # hidden u-glide applies after labials b, p, m, f
                elif f in ("v", "ve", "van", "vn"):
                    name, tip = ALIEN_FINALS[f]
                    if s.initial in ("j", "q", "x") or s.initial is None:
                        spelt = {"v": "u / yu", "ve": "ue / yue", "van": "uan / yuan", "vn": "un / yun"}[f]
                        name = f"{name} (written {spelt})"
                    add(("final", f), (name, tip))
                elif f in ALIEN_FINALS:
                    add(("final", f), ALIEN_FINALS[f])
            if s.erhua:
                add(("erhua", "rr"), ERHUA_TIP)
    return out


MAX_PER_WORD_DAY = 3  # cap retries per word per study day so retry storms cannot dominate tallies


@dataclass
class Tally:
    """How one sound or tone has fared in what was said."""

    tries: int = 0
    right: int = 0
    sure: float = 0.0  # the sum of how likely the judge found it each time
    heard: Counter = field(default_factory=Counter)  # what was heard in its place, by label
    words: set[str] = field(default_factory=set)  # distinct words contributing to this tally

    @property
    def sureness(self) -> float:
        return self.sure / self.tries if self.tries else 0.0


def _study_day(at: str, day_start_hour: int = 4) -> date | None:
    """Convert an ISO timestamp (local naive or timezone-aware) into its local study day."""
    if not isinstance(at, str):
        return None
    if len(at) == 10:
        try:
            return date.fromisoformat(at)
        except ValueError:
            return None
    try:
        dt = datetime.fromisoformat(at)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone()
    return (dt - timedelta(hours=day_start_hour)).date()


_TALLY_CACHE: dict[tuple[str, date | None, int], tuple[int, int, dict[tuple[str, str], Tally]]] = {}


def tally(log: Path, since: date | None = None, day_start_hour: int = 4) -> dict[tuple[str, str], Tally]:
    """How each sound and tone fared in the utterances logged (data/speech.jsonl, see
    microphone.Hearing), from the study day `since` on: for (kind, label), how often it was to be
    said, how often it was heard right, and what was heard in its place. Skips accepted overrides,
    caps each word to at most MAX_PER_WORD_DAY latest tries per study day, and counts tones only
    where the syllable's final was heard right. Cached by file (mtime_ns, size)."""
    cache_key = (str(log), since, day_start_hour)
    try:
        st = log.stat()
    except OSError:
        return {}
    cached = _TALLY_CACHE.get(cache_key)
    if cached is not None and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
        return cached[2]
    out: dict[tuple[str, str], Tally] = {}

    def note(kind: str, label: str, ok: bool, sure: float | None, heard: str, word_key: str) -> None:
        entry = out.setdefault((kind, label), Tally())
        entry.tries += 1
        entry.right += ok
        # an utterance logged before the judge kept how sure it was says only right or wrong
        entry.sure += float(ok) if sure is None or (sure >= 1 and not ok) else sure
        if not ok:
            entry.heard[heard] += 1
        if word_key:
            entry.words.add(word_key)

    try:
        lines = log.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    parsed: list[tuple[str, date | None, speaking.Heard, list]] = []
    for line in lines:
        try:
            row = json.loads(line)
            if row.get("accepted"):
                continue
            day = _study_day(row["at"], day_start_hour)
            if since is not None and (day is None or day < since):
                continue
            heard = speaking.Heard.from_json(row["heard"])
        except (ValueError, KeyError, TypeError):
            continue
        word = ph.word_sounds(heard.pinyin) or []
        if not heard.found or len(word) != len(heard.syllables):
            continue
        word_key = f"{row.get('word') or ''}:{heard.pinyin}"
        parsed.append((word_key, day, heard, word))
    # Keep at most the latest MAX_PER_WORD_DAY tries per (word, study day) so retry storms do not skew tallies.
    buckets: dict[tuple[str, date | None], list[int]] = {}
    for idx, (word_key, day, _heard, _word) in enumerate(parsed):
        buckets.setdefault((word_key, day), []).append(idx)
    kept_indices: set[int] = set()
    for idxs in buckets.values():
        kept_indices.update(idxs[-MAX_PER_WORD_DAY:])
    for idx in sorted(kept_indices):
        word_key, _day, heard, word = parsed[idx]
        for own, said in zip(word, heard.syllables):
            if own.initial:
                note("initial", own.initial, said.initial_ok, said.initial_p, said.initial or "", word_key)
            note("final", own.finals[-1], said.final_ok, said.final_p, said.final, word_key)
            if said.final_ok:
                tp = said.tone_p
                if (tp is None or (tp >= 1 and not said.tone_ok)) and len(said.tones) == 5:
                    tp = said.tones[own.tone - 1]
                note("tone", str(own.tone), said.tone_ok, tp, str(said.tone), word_key)
    _TALLY_CACHE[cache_key] = (st.st_mtime_ns, st.st_size, out)
    return out
