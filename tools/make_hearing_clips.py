"""Generate, verify, and index audio clips for tone-hearing practice (data/audio/hearing/index.json).

    venv/bin/python -I tools/make_hearing_clips.py --qwen-python PATH [--words 40] [--voices A,B] [--single]
    venv/bin/python -I tools/make_hearing_clips.py --retone | --repitch

Clones voices via tools/qwen_say.py, filters clips with speaking.py, and indexes pitch/tones. See docs/speaking.md."""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chinese_daily import hearing  # noqa: E402
from chinese_daily import phones as ph  # noqa: E402
from chinese_daily import pitch, speaking  # noqa: E402
from chinese_daily.listen import resample  # noqa: E402
from chinese_daily.paths import CONTENT_DB, SOURCES  # noqa: E402

RECORDINGS = SOURCES / "lingua-libre"
VOICES = ("Luilui6666", "Vickylin77amis", "Jouketou", "Assassas77")
REFERENCES = 6  # recordings of words of two or more characters a voice is cloned from
LEVEL = 0.1  # the RMS of a clip's sound, once evened
QUIET = 0.04  # sound below this share of a clip's loudest stretch is silence at its ends
MARGIN_S = 0.05  # silence kept at each end
QWEN = Path(__file__).resolve().parent / "qwen_say.py"
SURE = 0.7  # a syllable said alone is kept only if the judge finds its own tone at least this likely
PITCH_POINTS = 12  # the points a syllable's pitch is listed at
# Semitone bounds around the voice median beyond which a tracked pitch is likely an octave error
# (such as a creaking third or fourth tone) and is omitted.
PITCH_BAND = (-11.0, 9.0)


def slug(name: str) -> str:
    return re.sub(r"[^\w-]+", "_", name).strip("_")


def words(per_pair: int) -> list[tuple[str, str, str]]:
    """(id, hanzi, pinyin) of `per_pair` course words of each tone pair, picked at random, the
    same on every run."""
    db = sqlite3.connect(f"file:{CONTENT_DB}?mode=ro", uri=True)
    try:
        by_pair: dict[tuple[int, int], list[tuple[str, str, str]]] = {}
        for wid, hz, pin in db.execute("SELECT id, hanzi, pinyin FROM words WHERE source='hsk' ORDER BY id"):
            pair = hearing.pair_of(pin)
            if len(hz) == 2 and "," not in pin and pair:
                by_pair.setdefault(pair, []).append((wid, hz, pin))
    finally:
        db.close()
    out = []
    for pair in hearing.PAIRS:
        found = by_pair.get(pair, [])
        random.Random(f"{pair[0]}{pair[1]}").shuffle(found)
        out += found[:per_pair]
    return out


def singles() -> list[tuple[str, str, str]]:
    """(id, hanzi, pinyin) of every course word of one character with one reading, in tones 1 to 4."""
    db = sqlite3.connect(f"file:{CONTENT_DB}?mode=ro", uri=True)
    try:
        return [(wid, hz, pin) for wid, hz, pin in
                db.execute("SELECT id, hanzi, pinyin FROM words WHERE source='hsk' AND length(hanzi)=1 ORDER BY id")
                if "," not in pin and hearing.tone_of(pin)]
    finally:
        db.close()


def single_heard(listener, audio: np.ndarray, rate: int, pinyin: str,
                 hanzi: str = "") -> tuple[bool, np.ndarray, float, list]:
    """Whether the judge hears a syllable said alone with its own sounds, and its own tone at
    least SURE likely; its voiced pitch over the final (Hz); the share of the final voiced; and how
    likely the judge found each tone."""
    a16 = resample(np.asarray(audio, dtype=np.float64), rate)
    if len(a16) < 1600:
        return False, np.array([]), 0.0, []
    logp = listener.frames(a16)
    heard = speaking.assess(logp, a16, pinyin, hanzi=hanzi)
    word = ph.word_sounds(pinyin)
    segments = ph.align(logp, word) if heard.found and word else None
    if not segments:
        return False, np.array([]), 0.0, []
    said = heard.syllables[0]
    finals = [g for g in segments if g.is_final]
    if not finals:
        return False, np.array([]), 0.0, []
    f0 = pitch.follow(a16)[finals[0].start: finals[-1].end]
    voiced = f0[~np.isnan(f0)]
    ok = said.sound_ok and said.tones[word[0].tone - 1] >= SURE
    return ok, pitch.clean(voiced), len(voiced) / max(1, len(f0)), [said.tones]


PAIR_SURE = 0.50  # minimum tone confidence on full tones in a verified two-syllable clip


def pair_heard(listener, audio: np.ndarray, rate: int, pinyin: str, hanzi: str = "") -> tuple[bool, list]:
    """Whether the judge hears every sound and tone of a word as its own (with >= PAIR_SURE
    confidence on full tones), and how likely it found each tone in each syllable."""
    heard = listener.hear(audio, rate, pinyin, hanzi=hanzi)
    word = ph.word_sounds(pinyin) or []
    ok = (
        heard.found
        and len(word) == len(heard.syllables)
        and all(
            s.sound_ok and s.tone_ok and (own.tone == 5 or s.tone_p >= PAIR_SURE)
            for own, s in zip(word, heard.syllables)
        )
    )
    return ok, [s.tones for s in heard.syllables] if heard.found else []


def read(path: Path) -> tuple[np.ndarray, int]:
    audio, rate = sf.read(path, dtype="float64")
    return (audio.mean(axis=1) if audio.ndim > 1 else audio), rate


def save_index(voices: dict, clips: list[dict]) -> None:
    """Write the index whole, then put it in place, since the app may be reading it."""
    hearing.INDEX.parent.mkdir(parents=True, exist_ok=True)
    part = hearing.INDEX.with_name(f".{hearing.INDEX.name}.{os.getpid()}.part")
    try:
        part.write_text(json.dumps({"made": date.today().isoformat(), "voices": voices, "clips": clips},
                                   ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(part, hearing.INDEX)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def retone() -> int:
    """Add the judge's tones to every clip listed without them."""
    from chinese_daily.listen import Listener

    index = json.loads(hearing.INDEX.read_text(encoding="utf-8"))
    listener = Listener()
    added = 0
    for clip in index["clips"]:
        if clip.get("tones"):
            continue
        audio, rate = read(hearing.FOLDER / clip["file"])
        if hearing.tone_of(clip["pinyin"]):
            tones = single_heard(listener, audio, rate, clip["pinyin"], clip.get("hanzi", ""))[3]
        else:
            tones = pair_heard(listener, audio, rate, clip["pinyin"], clip.get("hanzi", ""))[1]
        if tones:
            clip["tones"] = tones
            added += 1
    save_index(index["voices"], index["clips"])
    print(f"added the tones of {added} of {len(index['clips'])} clips")
    return 0


def finals_pitch(listener, audio: np.ndarray, rate: int, pinyin: str) -> list[np.ndarray]:
    """The voiced pitch (Hz) over the final of each syllable of a clip, as the judge places the
    word's sounds in it; an empty array for a syllable with no final found or no voiced pitch."""
    word = ph.word_sounds(pinyin) or []
    a16 = resample(np.asarray(audio, dtype=np.float64), rate)
    if len(a16) < 1600 or not word:
        return [np.array([]) for _ in word]
    segments = ph.align(listener.frames(a16), word)
    if not segments:
        return [np.array([]) for _ in word]
    f0 = pitch.follow(a16)
    out = []
    for k in range(len(word)):
        finals = [g for g in segments if g.is_final and g.syllable == k]
        part = f0[finals[0].start: finals[-1].end] if finals else np.array([])
        out.append(pitch.clean(part[~np.isnan(part)]))
    return out


def listed(hz: np.ndarray, middle: float) -> list[float]:
    """A syllable's pitch as the index lists it: in semitones above the middle of its voice at
    PITCH_POINTS points; [] if too little of it was followed, or it was followed an octave off."""
    above = pitch.semitones(hz, middle, PITCH_POINTS)
    return above if above and PITCH_BAND[0] <= min(above) and max(above) <= PITCH_BAND[1] else []


def add_pitch(listener, voices: dict, clips: list[dict]) -> int:
    """List the pitch of every clip listed without it ("pitch"), in semitones above the middle of
    its voice. A voice with no middle listed (one with no syllables said alone) gets the median of
    the pitch measured here."""
    found = [(clip, finals_pitch(listener, *read(hearing.FOLDER / clip["file"]), clip["pinyin"]))
             for clip in clips if "pitch" not in clip]
    for name in {clip["voice"] for clip, _ in found}:
        if not voices.setdefault(name, {}).get("middle_hz"):
            heights = np.concatenate([hz for clip, sylls in found if clip["voice"] == name for hz in sylls]
                                     + [np.array([])])
            voices[name]["middle_hz"] = round(float(np.median(heights)), 1) if len(heights) else 0.0
    for clip, sylls in found:
        clip["pitch"] = [listed(hz, voices[clip["voice"]]["middle_hz"]) for hz in sylls]
    return len(found)


def repitch() -> int:
    """Add the pitch as measured to every clip listed without it."""
    from chinese_daily.listen import Listener

    index = json.loads(hearing.INDEX.read_text(encoding="utf-8"))
    added = add_pitch(Listener(), index["voices"], index["clips"])
    save_index(index["voices"], index["clips"])
    print(f"added the pitch of {added} of {len(index['clips'])} clips")
    return 0


def shape(hz: np.ndarray, voiced: float, middle: float) -> dict | None:
    """The shape of a syllable's pitch, in semitones from the middle of the voice: the mean of its
    first and of its last fifth, where its lowest point falls (0 at the start, 1 at the end), its
    mean, and the share of the final voiced. None if too little of it is voiced to tell."""
    if len(hz) < 5 or not middle:
        return None
    st = 12 * np.log2(hz / middle)
    fifth = max(1, len(st) // 5)
    return {"start": float(st[:fifth].mean()), "end": float(st[-fifth:].mean()),
            "lowest_at": float(st.argmin() / (len(st) - 1)), "mean": float(st.mean()), "voiced": voiced}


# SHAPE_CHECK: on the same 199 recordings, the shape alone fits 91%, 71%, 73% and 71% of syllables in
# the first to the fourth tone, and fits a second tone as a third in 21% and a third as a second in
# 25%, which the judge then mostly turns down. The bounds are set from those recordings' pitch: a
# first tone stays within 2 semitones and at the middle or above, voiced nearly throughout; a second
# rises from at or below the middle, its lowest point in the first half or so; a third lies low, its
# lowest point late or its voice creaking (much of it unvoiced); a fourth falls from the middle or
# above. A third tone whose pitch can't be followed (creak) fits.
def fits(found: dict | None, tone: int) -> bool:
    """Whether a syllable's pitch shape (`shape`) is that of its tone."""
    if found is None:
        return tone == 3
    rise = found["end"] - found["start"]
    if tone == 1:
        return abs(rise) <= 2 and found["mean"] >= -1 and found["voiced"] >= 0.7
    if tone == 2:
        return rise >= 1.5 and found["lowest_at"] <= 0.6 and found["start"] <= 0
    if tone == 3:
        return found["mean"] <= -1.5 and found["start"] <= 1 and (found["lowest_at"] >= 0.45 or found["voiced"] < 0.6)
    return rise <= -2.5 and found["start"] >= 0


def tidy(audio: np.ndarray, rate: int) -> np.ndarray:
    """The clip without the silence at its ends, at an even loudness."""
    if not len(audio):
        return np.asarray(audio, dtype=np.float32)
    hop = min(len(audio), max(1, rate // 100))
    energy = np.sqrt(np.convolve(audio ** 2, np.ones(hop) / hop, mode="same"))
    max_e = float(energy.max())
    if max_e <= 0:
        return np.asarray(audio, dtype=np.float32)
    loud = np.flatnonzero(energy > QUIET * max_e)
    margin = int(MARGIN_S * rate)
    audio = audio[max(0, loud[0] - margin): loud[-1] + margin] if len(loud) else audio
    voiced = energy[loud] if len(loud) else energy
    audio = audio * (LEVEL / max(1e-6, float(np.sqrt(np.mean(voiced ** 2)))))
    peak = float(np.abs(audio).max())
    return (audio * (0.97 / peak) if peak > 0.97 else audio).astype(np.float32)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--qwen-python", default=os.environ.get("QWEN_PYTHON"),
                    help="a Python that has the qwen-tts package (or set QWEN_PYTHON)")
    ap.add_argument("--words", type=int, default=40, help="words of each tone pair")
    ap.add_argument("--voices", default=",".join(VOICES), help="Lingua Libre speakers to clone, by name")
    ap.add_argument("--single", action="store_true", help="words of one syllable, for the course")
    ap.add_argument("--retone", action="store_true", help="add the judge's tones to the clips listed without them")
    ap.add_argument("--repitch", action="store_true", help="add the pitch as measured to the clips listed without it")
    args = ap.parse_args()
    if args.retone:
        return retone()
    if args.repitch:
        return repitch()
    if not args.qwen_python:
        ap.error("give --qwen-python or set QWEN_PYTHON")
    index = json.loads((RECORDINGS / "index.json").read_text(encoding="utf-8"))
    folder, new = hearing.FOLDER, hearing.FOLDER / "new"
    old = json.loads(hearing.INDEX.read_text(encoding="utf-8")) if hearing.INDEX.exists() else {"voices": {}, "clips": []}
    kept = {c["file"]: c for c in old["clips"] if (folder / c["file"]).exists()}
    voices = {k: dict(v) for k, v in old["voices"].items()}

    jobs: dict = {"voices": {}, "words": []}
    todo: list[tuple[Path, str, str, str, str]] = []  # (wav, voice folder, id, hanzi, pinyin)
    chosen = singles() if args.single else words(args.words)
    for speaker in args.voices.split(","):
        refs = [e for e in index if e["speaker"] == speaker and len(e["hanzi"]) >= 2][:REFERENCES]
        if not refs:
            raise SystemExit(f"no recordings of {speaker!r} in {RECORDINGS}")
        name = "cloned-" + slug(speaker)
        voices[name] = {**voices.get(name, {}), "speaker": speaker,
                        "made": "Qwen3-TTS, cloned from Lingua Libre recordings",
                        "licence": sorted({e["licence"] for e in refs})}
        jobs["voices"][name] = {"audio": [str(RECORDINGS / e["file"]) for e in refs], "text": [e["hanzi"] for e in refs]}
        for wid, hz, pin in chosen:
            if f"{name}/{wid}.ogg" not in kept:
                wav = new / name / f"{wid}.wav"
                jobs["words"].append({"hanzi": hz, "voice": name, "out": str(wav)})
                todo.append((wav, name, wid, hz, pin))
    db = sqlite3.connect(f"file:{CONTENT_DB}?mode=ro", uri=True)
    try:
        for e in index:  # Lingua Libre's own recordings
            row = db.execute("SELECT hanzi, pinyin FROM words WHERE id=?", (e.get("id"),)).fetchone()
            if row and (len(row[0]) == 1 and hearing.tone_of(row[1]) if args.single
                        else len(row[0]) == 2 and hearing.pair_of(row[1])):
                name = "recorded-" + slug(e["speaker"])
                voices[name] = {**voices.get(name, {}), "speaker": e["speaker"],
                                "made": "Lingua Libre recording", "licence": [e["licence"]]}
                if f"{name}/{e['id']}.ogg" not in kept:
                    todo.append((RECORDINGS / e["file"], name, e["id"], row[0], row[1]))
    finally:
        db.close()

    if jobs["words"]:
        new.mkdir(parents=True, exist_ok=True)
        (new / "jobs.json").write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8")
        print(f"saying {len(jobs['words'])} words with Qwen3-TTS", flush=True)
        subprocess.run([args.qwen_python, "-I", str(QWEN), str(new / "jobs.json")], check=True)

    from chinese_daily.listen import Listener

    listener = Listener()
    passed = failed = 0
    found: list[tuple[Path, str, str, str, str, bool, np.ndarray, float, list]] = []
    for wav, name, wid, hz, pin in todo:
        if not wav.exists():
            continue
        audio, rate = read(wav)
        if args.single:
            ok, contour, voiced, tones = single_heard(listener, audio, rate, pin, hz)
        else:
            (ok, tones), contour, voiced = pair_heard(listener, audio, rate, pin, hz), np.array([]), 0.0
        found.append((wav, name, wid, hz, pin, ok, contour, voiced, tones))
    middles: dict[str, float] = {}
    if args.single:  # the middle of each voice, from the pitch of all its syllables
        for name in {f[1] for f in found}:
            existing = float(voices[name].get("middle_hz") or 0.0)
            if existing > 0:
                middles[name] = existing
            else:
                heights = np.concatenate([f[6] for f in found if f[1] == name] + [np.array([])])
                middles[name] = float(np.median(heights)) if len(heights) else 0.0
                voices[name]["middle_hz"] = round(middles[name], 1)
    for wav, name, wid, hz, pin, ok, contour, voiced, tones in found:
        if args.single and ok:
            ok = fits(shape(contour, voiced, middles[name]), hearing.tone_of(pin))
        if ok:
            audio, rate = read(wav)
            out = folder / name / f"{wid}.ogg"
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_name(f".{out.stem}.{os.getpid()}.part.ogg")
            try:
                sf.write(tmp, tidy(audio, rate), rate, format="OGG", subtype="VORBIS")
                os.replace(tmp, out)
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
            kept[f"{name}/{wid}.ogg"] = {"word_id": wid, "hanzi": hz, "pinyin": pin, "voice": name,
                                         "file": f"{name}/{wid}.ogg", "tones": tones}
            passed += 1
        else:
            failed += 1
    shutil.rmtree(new, ignore_errors=True)
    clips = sorted(kept.values(), key=lambda c: c["file"])
    add_pitch(listener, voices, clips)
    save_index(voices, clips)
    print(f"kept {passed}, left out {failed}; {len(clips)} clips of {len({c['word_id'] for c in clips})} words")
    return 0


if __name__ == "__main__":
    sys.exit(main())
