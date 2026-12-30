"""Verify, normalise, pitch-track, and index real human Mandarin recordings into data/audio/hearing/.

    venv/bin/python -I tools/import_human_audio.py [--drop-cloned] [--limit-syl-voices 3]

Imports Creative Commons / open-licensed native speaker recordings from:
  - data/sources/cc_mandarin_audio_pack/audio/ (Shtooka Yue Tan, Wei Gao, Congcong, Chinese-Lessons,
    Sinosplice, Forvo CC)
  - data/sources/audio-cmn/64k/syllabs/ (Chen Wang single syllables)
  - data/sources/davinfifield-pinyin/mp3/ (Davin Fifield single syllables)
  - data/sources/lingua-libre/ (Wikimedia Commons Lingua Libre speakers)
  - data/sources/wiktionary/ (Wikimedia Commons Wiktionary Mandarin recordings)

All imported voices use the `recorded-*` prefix so pronunciation tests can play real human speech only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chinese_daily import hearing  # noqa: E402
from chinese_daily import phones as ph  # noqa: E402
from chinese_daily import pinyin as py  # noqa: E402
from chinese_daily import pitch, speaking  # noqa: E402
from chinese_daily.listen import Listener, resample  # noqa: E402
from chinese_daily.paths import CONTENT_DB, SOURCES  # noqa: E402
from tools.make_hearing_clips import listed, save_index, slug, tidy  # noqa: E402

HANZI_RE = re.compile(r"[\u3400-\u9fff]+")
SYL_TOKEN_RE = re.compile(r"([a-zü]+?)([1-5])")


def _read_audio(path: Path) -> tuple[np.ndarray, int] | None:
    try:
        audio, rate = sf.read(path, dtype="float64")
    except Exception:
        return None
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if len(audio) < int(0.10 * rate):
        return None
    rms = float(np.sqrt(np.mean(audio ** 2)))
    if rms < 1e-4:
        return None
    return audio, int(rate)


def _write_ogg(out: Path, audio: np.ndarray, rate: int) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}.{os.getpid()}.part.ogg")
    try:
        sf.write(tmp, tidy(audio, rate), rate, format="OGG", subtype="VORBIS")
        os.replace(tmp, out)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _hardlink_or_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        dst.write_bytes(src.read_bytes())


def _parse_ascii_syllables(raw: str) -> list[tuple[str, int]] | None:
    """Parse ASCII numbered pinyin like 'ni2hao3' or 'yi1dianr3' into [(plain, tone), ...]."""
    s = raw.lower().replace("'", "").replace("-", "").replace(" ", "").replace("ü", "v")
    # Convert Davin-style luu/nuu -> lv/nv, luue/nuue -> lve/nve
    s = re.sub(r"([ln])uu(e?)", r"\1v\2", s)
    pos = 0
    out: list[tuple[str, int]] = []
    for m in SYL_TOKEN_RE.finditer(s):
        if m.start() != pos:
            return None
        plain, tone = m.group(1), int(m.group(2))
        out.append((plain, tone))
        pos = m.end()
    if pos != len(s) or not out:
        return None
    return out


def _expected_syllables(pinyin: str) -> list[tuple[str, int, bool]] | None:
    """Return [(plain_ascii_v, tone, erhua)] for a marked pinyin string."""
    try:
        sylls = py.split_marked(pinyin)
    except ValueError:
        return None
    out: list[tuple[str, int, bool]] = []
    for s in sylls:
        plain = s.plain.lower().replace("ü", "v")
        erhua = plain.endswith("r") and plain != "er"
        base = plain[:-1] if erhua else plain
        tone = s.tone or 5
        out.append((base, tone, erhua))
    return out


def _pinyin_matches(file_ascii: str, expected_pinyin: str, hanzi: str) -> bool:
    """Whether an ASCII numbered pinyin filename matches `expected_pinyin` (allowing sandhi / erhua)."""
    got = _parse_ascii_syllables(file_ascii)
    exp = _expected_syllables(expected_pinyin)
    if not got or not exp:
        return False
    # Handle trailing separate r5/er5 for erhua words (e.g. yi1dian3r5 vs yīdiǎnr)
    if len(got) == len(exp) + 1 and got[-1][0] in ("r", "er") and exp[-1][2]:
        got = got[:-1]
    if len(got) != len(exp):
        return False
    try:
        marked = py.split_marked(expected_pinyin)
    except ValueError:
        marked = []
    for i, ((gp, gt), (ep, et, er)) in enumerate(zip(got, exp)):
        gp_base = gp[:-1] if (er and gp.endswith("r") and len(gp) > 1) else gp
        if gp_base != ep:
            return False
        if gt == et:
            continue
        # Accept valid spoken tone sandhi (e.g. ni2hao3 for nǐ hǎo, bu2shi4 for bù shì, yi2ge4 for yī gè)
        if marked and py.tone_accepted(marked, i, gt, hanzi=hanzi):
            continue
        # For multi-syllable words where dictionary marks neutral 5, Shtooka occasionally writes citation tone
        if len(exp) >= 2 and et == 5:
            continue
        return False
    return True


def _measure(listener: Listener, audio: np.ndarray, rate: int, pinyin: str, hanzi: str) -> tuple[
    bool, bool, bool, list[list[float]], list[np.ndarray]
]:
    """Run Charsiu alignment + pitch tracking on `audio`.

    Returns (found, sounds_ok, tones_ok, tone_probs_per_syl, voiced_hz_per_syl).
    """
    a16 = resample(np.asarray(audio, dtype=np.float64), rate)
    word = ph.word_sounds(pinyin) or []
    if len(a16) < 1600 or not word:
        return False, False, False, [], []
    logp = listener.frames(a16)
    heard = speaking.assess(logp, a16, pinyin, hanzi=hanzi)
    if not heard.found or len(heard.syllables) != len(word):
        return False, False, False, [], []
    segments = ph.align(logp, word)
    f0 = pitch.follow(a16) if segments else None
    hz_list: list[np.ndarray] = []
    for k in range(len(word)):
        if segments and f0 is not None:
            finals = [g for g in segments if g.is_final and g.syllable == k]
            part = f0[finals[0].start: finals[-1].end] if finals else np.array([])
            hz_list.append(pitch.clean(part[~np.isnan(part)]))
        else:
            hz_list.append(np.array([]))
    sounds_ok = all(s.sound_ok for s in heard.syllables)
    tones_ok = all(s.tone_ok for s in heard.syllables)
    tones = [s.tones for s in heard.syllables]
    return True, sounds_ok, tones_ok, tones, hz_list


def _load_course_words() -> tuple[dict[str, tuple[str, str, str, int]], dict[str, list[str]], dict[str, list[str]]]:
    db = sqlite3.connect(f"file:{CONTENT_DB}?mode=ro", uri=True)
    words: dict[str, tuple[str, str, str, int]] = {}
    by_hanzi: dict[str, list[str]] = defaultdict(list)
    by_single_syl: dict[str, list[str]] = defaultdict(list)
    try:
        for wid, hz, pin, src, lvl in db.execute("SELECT id, hanzi, pinyin, source, level FROM words ORDER BY ord, id"):
            if "," in pin or ph.word_sounds(pin) is None:
                continue
            words[wid] = (hz, pin, src, lvl)
            by_hanzi[hz].append(wid)
            exp = _expected_syllables(pin)
            if len(hz) == 1 and exp and len(exp) == 1 and not exp[0][2]:
                plain, tone, _ = exp[0]
                if tone in (1, 2, 3, 4, 5):
                    by_single_syl[f"{plain}{tone}"].append(wid)
    finally:
        db.close()
    return words, dict(by_hanzi), dict(by_single_syl)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--drop-cloned", action="store_true",
                    help="remove synthetic cloned-* entries from data/audio/hearing/index.json")
    ap.add_argument("--skip-pitch", action="store_true", help="skip pitch recomputation (debug only)")
    args = ap.parse_args()

    words, by_hanzi, by_single_syl = _load_course_words()
    folder = hearing.FOLDER
    old = json.loads(hearing.INDEX.read_text(encoding="utf-8")) if hearing.INDEX.exists() else {"voices": {}, "clips": []}
    if args.drop_cloned:
        kept = {
            c["file"]: c for c in old["clips"]
            if hearing.is_human(c["voice"]) and (folder / c["file"]).exists()
        }
        voices = {k: dict(v) for k, v in old["voices"].items() if hearing.is_human(k)}
    else:
        kept = {c["file"]: c for c in old["clips"] if (folder / c["file"]).exists()}
        voices = {k: dict(v) for k, v in old["voices"].items()}

    listener = Listener()
    # Track voiced Hz per clip for computing per-voice middle_hz and pitch curves.
    pending_pitch: list[tuple[str, list[np.ndarray]]] = []
    stats: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # voice_group -> [added, rejected]

    def register_voice(vname: str, speaker: str, made: str, licence: list[str], extra: dict | None = None) -> None:
        meta = {**voices.get(vname, {}), "speaker": speaker, "made": made, "licence": licence}
        if extra:
            meta.update(extra)
        voices[vname] = meta

    def import_word_clip(
        src: Path, vname: str, wid: str, *, strict_reading: bool = False, group: str = ""
    ) -> bool:
        rel = f"{vname}/{wid}.ogg"
        if rel in kept and (folder / rel).exists():
            return True
        hz, pin, _, _ = words[wid]
        loaded = _read_audio(src)
        if loaded is None:
            stats[group or vname][1] += 1
            return False
        audio, rate = loaded
        found, sounds_ok, tones_ok, tones, hz_list = _measure(listener, audio, rate, pin, hz)
        if strict_reading:
            if not (found and sounds_ok and tones_ok):
                stats[group or vname][1] += 1
                return False
        else:
            # For already pinyin-matched studio human recordings, keep clean audio even on brief neutral syllables,
            # while rejecting clips Charsiu cannot find speech in unless it's a single neutral particle.
            exp = _expected_syllables(pin) or []
            is_neutral_single = len(exp) == 1 and exp[0][1] == 5
            if not found and not is_neutral_single:
                stats[group or vname][1] += 1
                return False
        _write_ogg(folder / rel, audio, rate)
        entry: dict = {"word_id": wid, "hanzi": hz, "pinyin": pin, "voice": vname, "file": rel}
        if tones:
            entry["tones"] = tones
        kept[rel] = entry
        if hz_list:
            pending_pitch.append((rel, hz_list))
        stats[group or vname][0] += 1
        return True

    # ------------------------------------------------------------ 1. Shtooka lossless FLAC sets
    pack_audio = SOURCES / "cc_mandarin_audio_pack" / "audio"
    shtooka_sets = [
        ("shtooka_caen_tan", "recorded-Yue_Tan", "Yue Tan", "Shtooka cmn-caen-tan (human FLAC)", ["CC BY-SA 3.0 US"], {"gender": "F", "kind": "word"}),
        ("shtooka_balm_hsk1", "recorded-Wei_Gao", "Wei Gao", "Shtooka chi-balm-hsk1 (human FLAC)", ["CC BY 2.0 FR"], {"gender": "M", "kind": "word"}),
        ("shtooka_balm_congcong", "recorded-Congcong", "Congcong", "Shtooka cmn-balm-congcong (human FLAC)", ["CC BY 3.0 US"], {"gender": "F", "kind": "word"}),
    ]
    for sub, vname, speaker, made, lic, extra in shtooka_sets:
        d = pack_audio / sub
        if not d.exists():
            continue
        register_voice(vname, speaker, made, lic, extra)
        files = sorted(d.glob("*.flac"))
        print(f"Importing {vname} from {len(files)} FLAC files...", flush=True)
        for p in files:
            parts = p.stem.split("_", 1)
            if len(parts) != 2:
                continue
            py_part, hz_part = parts
            cands = by_hanzi.get(hz_part, ())
            if not cands:
                continue
            for wid in cands:
                hz, pin, _, _ = words[wid]
                if _pinyin_matches(py_part, pin, hz):
                    import_word_clip(p, vname, wid, strict_reading=False, group=vname)
        print(f"  {vname}: +{stats[vname][0]} kept, {stats[vname][1]} skipped", flush=True)

    # Also catch any extra word in audio-cmn/64k/hsk missing from shtooka_caen_tan (such as 依旧).
    acmn_hsk = SOURCES / "audio-cmn" / "64k" / "hsk"
    if acmn_hsk.exists():
        vname = "recorded-Yue_Tan"
        for p in sorted(acmn_hsk.glob("cmn-*.mp3")):
            hz_part = p.stem[4:]
            if "_" in hz_part:
                continue
            cands = by_hanzi.get(hz_part, ())
            if len(cands) == 1:
                wid = cands[0]
                if f"{vname}/{wid}.ogg" not in kept:
                    import_word_clip(p, vname, wid, strict_reading=False, group=vname)

    # ------------------------------------------------------------ 2. Forvo CC & Sinosplice from CC pack
    forvo_dir = pack_audio / "forvo"
    if forvo_dir.exists():
        print("Importing Forvo CC human recordings...", flush=True)
        for p in sorted(forvo_dir.glob("*.mp3")):
            parts = p.stem.split("_")
            if len(parts) < 3:
                continue
            py_part, hz_part, spk = parts[0], parts[1], "_".join(parts[2:])
            cands = by_hanzi.get(hz_part, ())
            if not cands:
                continue
            vname = "recorded-Forvo_" + slug(spk)
            register_voice(vname, f"{spk} (Forvo)", "Forvo Creative Commons human recording", ["CC BY-NC-SA 3.0"], {"kind": "word"})
            for wid in cands:
                hz, pin, _, _ = words[wid]
                if _pinyin_matches(py_part, pin, hz):
                    import_word_clip(p, vname, wid, strict_reading=False, group="Forvo_CC")
        print(f"  Forvo_CC: +{stats['Forvo_CC'][0]} kept, {stats['Forvo_CC'][1]} skipped", flush=True)

    sino_dir = pack_audio / "sinosplice"
    if sino_dir.exists():
        vname = "recorded-Sinosplice"
        register_voice(vname, "Sinosplice", "Sinosplice tone-pair human recording", ["CC BY-NC-SA 3.0"], {"kind": "word"})
        # Build unambiguous pinyin -> word_id map for HSK 2-syllable words
        by_py: dict[str, list[str]] = defaultdict(list)
        for wid, (hz, pin, src, _) in words.items():
            if src == "hsk" and len(hz) == 2:
                exp = _expected_syllables(pin)
                if exp and len(exp) == 2:
                    key = "".join(f"{ep}{et}" for ep, et, _ in exp)
                    by_py[key].append(wid)
        for p in sorted(sino_dir.glob("*.mp3")):
            key = p.stem.lower()
            cands = by_py.get(key, ())
            if len(cands) == 1:
                import_word_clip(p, vname, cands[0], strict_reading=True, group=vname)
        print(f"  {vname}: +{stats[vname][0]} kept, {stats[vname][1]} skipped", flush=True)

    # ------------------------------------------------------------ 3. Lingua Libre (all downloaded speakers)
    ll_dir = SOURCES / "lingua-libre"
    if (ll_dir / "index.json").exists():
        ll_rows = json.loads((ll_dir / "index.json").read_text(encoding="utf-8"))
        print(f"Importing Lingua Libre human recordings ({len(ll_rows)} files)...", flush=True)
        for row in ll_rows:
            hz_part = row.get("hanzi", "")
            cands = by_hanzi.get(hz_part, ())
            if not cands:
                continue
            spk = row["speaker"]
            vname = "recorded-" + slug(spk)
            register_voice(vname, spk, "Lingua Libre human recording", [row.get("licence", "CC BY-SA 4.0")], {"kind": "word"})
            src_file = ll_dir / row["file"]
            if not src_file.exists():
                continue
            distinct_pins = {words[wid][1] for wid in cands}
            polyphone = len(distinct_pins) > 1
            for wid in cands:
                import_word_clip(src_file, vname, wid, strict_reading=polyphone, group="Lingua_Libre")
        print(f"  Lingua_Libre: +{stats['Lingua_Libre'][0]} kept, {stats['Lingua_Libre'][1]} skipped", flush=True)

    # ------------------------------------------------------------ 4. Wiktionary extra human recordings
    wk_dir = SOURCES / "wiktionary"
    if (wk_dir / "index.json").exists():
        wk_rows = json.loads((wk_dir / "index.json").read_text(encoding="utf-8"))
        vname = "recorded-Wiktionary"
        register_voice(vname, "Wiktionary Mandarin", "Wikimedia Commons / Wiktionary human recording", ["CC BY-SA 4.0"], {"kind": "word"})
        for row in wk_rows:
            wid = row.get("id")
            if wid not in words:
                continue
            src_file = wk_dir / row["file"]
            if src_file.exists():
                import_word_clip(src_file, vname, wid, strict_reading=True, group=vname)
        print(f"  {vname}: +{stats[vname][0]} kept, {stats[vname][1]} skipped", flush=True)

    # ------------------------------------------------------------ 5. Single-syllable human studio sets
    syl_sets = [
        ("recorded-Chen_Wang", "Chen Wang", "audio-cmn syllables (human)", ["CC BY-SA 3.0"], {"gender": "M", "kind": "syllable"},
         SOURCES / "audio-cmn" / "64k" / "syllabs", "cmn-"),
        ("recorded-Davin_Fifield", "Davin Fifield", "mp3-chinese-pinyin-sound (human)", ["Open / GitHub"], {"gender": "F", "kind": "syllable"},
         SOURCES / "davinfifield-pinyin" / "mp3", ""),
        ("recorded-Chinese_Lessons", "Chinese-Lessons", "chinese-lessons.com soundset (human)", ["CC BY-NC-ND 3.0 US"], {"gender": "F", "kind": "syllable"},
         pack_audio / "chinese_lessons", ""),
    ]
    for vname, speaker, made, lic, extra, sdir, prefix in syl_sets:
        if not sdir.exists():
            continue
        register_voice(vname, speaker, made, lic, extra)
        syl_files: dict[str, Path] = {}
        for p in sorted(sdir.glob("*.mp3")):
            stem = p.stem
            if prefix:
                if not stem.startswith(prefix):
                    continue
                stem = stem[len(prefix):]
            if stem.startswith("_"):
                continue
            parsed = _parse_ascii_syllables(stem)
            if parsed and len(parsed) == 1:
                plain, tone = parsed[0]
                syl_files[f"{plain}{tone}"] = p
        print(f"Importing {vname} ({len(syl_files)} unique syllables)...", flush=True)
        canon_dir = folder / vname / "_syl"
        for syl_key, src_path in sorted(syl_files.items()):
            wids = by_single_syl.get(syl_key, ())
            if not wids:
                continue
            # Check if every matching word_id is already indexed and on disk
            if all(f"{vname}/{wid}.ogg" in kept and (folder / f"{vname}/{wid}.ogg").exists() for wid in wids):
                continue
            rep_wid = wids[0]
            rep_hz, rep_pin, _, _ = words[rep_wid]
            loaded = _read_audio(src_path)
            if loaded is None:
                stats[vname][1] += 1
                continue
            audio, rate = loaded
            found, sounds_ok, tones_ok, tones, hz_list = _measure(listener, audio, rate, rep_pin, rep_hz)
            tone_num = int(syl_key[-1])
            if tone_num in (1, 2, 3, 4):
                # Keep authentic studio syllables as long as Charsiu finds speech and doesn't hear a totally different syllable
                tone_p = tones[0][tone_num - 1] if (tones and len(tones[0]) == 5) else 0.0
                if not found or (not sounds_ok and tone_p < 0.20):
                    stats[vname][1] += 1
                    continue
            canon_ogg = canon_dir / f"{syl_key}.ogg"
            if not canon_ogg.exists():
                _write_ogg(canon_ogg, audio, rate)
            for wid in wids:
                rel = f"{vname}/{wid}.ogg"
                hz, pin, _, _ = words[wid]
                _hardlink_or_copy(canon_ogg, folder / rel)
                entry = {"word_id": wid, "hanzi": hz, "pinyin": pin, "voice": vname, "file": rel}
                if tones:
                    entry["tones"] = tones
                kept[rel] = entry
                if hz_list:
                    pending_pitch.append((rel, hz_list))
                stats[vname][0] += 1
        print(f"  {vname}: +{stats[vname][0]} word clips kept, {stats[vname][1]} syllables skipped", flush=True)

    # ------------------------------------------------------------ 6. Compute per-voice middle_hz & pitch
    if not args.skip_pitch and pending_pitch:
        print(f"Computing pitch curves for {len(pending_pitch)} new clips...", flush=True)
        by_voice_hz: dict[str, list[np.ndarray]] = defaultdict(list)
        for rel, hz_list in pending_pitch:
            vname = kept[rel]["voice"]
            for arr in hz_list:
                if len(arr):
                    by_voice_hz[vname].append(arr)
        for vname, arrs in by_voice_hz.items():
            if not voices.setdefault(vname, {}).get("middle_hz"):
                all_hz = np.concatenate(arrs) if arrs else np.array([])
                voices[vname]["middle_hz"] = round(float(np.median(all_hz)), 1) if len(all_hz) else 0.0
        for rel, hz_list in pending_pitch:
            vname = kept[rel]["voice"]
            mid = float(voices.get(vname, {}).get("middle_hz") or 0.0)
            kept[rel]["pitch"] = [listed(hz, mid) for hz in hz_list]

    # Prune any voice metadata that has zero clips
    used_voices = {c["voice"] for c in kept.values()}
    voices = {k: v for k, v in voices.items() if k in used_voices}

    clips = sorted(kept.values(), key=lambda c: c["file"])
    save_index(voices, clips)
    human_clips = [c for c in clips if hearing.is_human(c["voice"])]
    print(
        f"Done: {len(clips)} total clips ({len(human_clips)} real human clips across "
        f"{len({c['voice'] for c in human_clips})} human voices covering "
        f"{len({c['word_id'] for c in human_clips})} unique words)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
