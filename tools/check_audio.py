"""Spot-check generated TTS clips by transcribing them with Whisper (large-v3).

    venv/bin/python -I tools/check_audio.py [--limit 50]

Catches mumbled or misread words (Whisper does not judge tones). See docs/development.md."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys

import numpy as np
import soundfile as sf
from faster_whisper import WhisperModel

from chinese_daily.paths import AUDIO_DIR, CONTENT_DB
from chinese_daily.tts import find_example
from chinese_daily.settings import Settings

HAN = re.compile(r"[一-鿿]")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=50)
    args = ap.parse_args()
    voice = Settings.load().voice
    db = sqlite3.connect(CONTENT_DB)
    try:
        model = WhisperModel("Systran/faster-whisper-large-v3", device="cpu", compute_type="int8")
        files = sorted((AUDIO_DIR / voice).glob("*/*.ogg"))[: args.limit]
        ok = checked = 0
        for f in files:
            kind, ref = f.parent.name, f.stem
            if kind == "tone":
                continue  # single syllables reshaped for the pinyin guide; check their pitch instead
            if kind == "word":
                row = db.execute("SELECT hanzi FROM words WHERE id=?", (ref,)).fetchone()
                if not row:
                    continue
                expected = row[0]
            elif kind == "sentence":
                try:
                    sid = int(ref)
                except ValueError:
                    continue
                row = db.execute("SELECT zh FROM sentences WHERE id=?", (sid,)).fetchone()
                if not row:
                    continue
                expected = row[0]
            elif kind == "example":
                found = find_example(ref)
                if not found:
                    continue  # the sentence has since changed in content/similar.toml
                expected = found[0]
            elif kind == "poem":
                row = db.execute("SELECT lines FROM poems WHERE id=?", (ref,)).fetchone()
                if not row:
                    continue
                expected = "".join(json.loads(row[0]))
            else:
                continue
            audio, rate = sf.read(f, dtype="float32")
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            if not len(audio):
                continue
            # 24 kHz -> 16 kHz for Whisper (PyAV in this venv can't open the files)
            t_new = np.arange(0, len(audio) / rate, 1 / 16000)
            audio16 = np.interp(t_new, np.arange(len(audio)) / rate, audio).astype("float32")
            segs, _ = model.transcribe(audio16, language="zh", beam_size=5,
                                       initial_prompt="以下是普通话的句子。")
            heard = "".join(s.text for s in segs)
            a, b = "".join(HAN.findall(expected)), "".join(HAN.findall(heard))
            good = a == b
            checked += 1
            ok += good
            print(f"{'OK ' if good else '-- '} {kind:8} {ref:12} {expected}  heard: {heard}")
        print(f"{ok}/{checked} exact matches (Whisper may write homophones or traditional forms)")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
