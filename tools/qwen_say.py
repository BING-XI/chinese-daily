"""Say words with Qwen3-TTS in voices cloned from recordings, for tools/make_hearing_clips.py.

    QWEN_PYTHON -I tools/qwen_say.py JOBS.json

This runs in another Python environment, one that has the qwen-tts package, which needs
transformers 4.57 while the app's speech judge needs 5; so it imports nothing from the app.
JOBS.json holds {"voices": {name: {"audio": [wav files], "text": [the word said in each]}},
"words": [{"hanzi": "冰箱", "voice": name, "out": wav file}]}. Each voice is cloned from its
recordings joined with short pauses. A word whose file is already there is skipped. The model now
and then runs on without stopping (once, 655 s for one word), so a word is cut at five seconds;
the speech judge then leaves it out. The model is loaded from the Hugging Face cache by its repo id.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel

REPO_ID = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
PAUSE_S = 0.3  # between the recordings a voice is cloned from
MOST_TOKENS = 60  # five seconds of speech at 12 tokens a second: a word that runs on is cut there


def reference(files: list[str]) -> tuple[np.ndarray, int]:
    """The recordings joined with pauses, at the rate of the first. Every recording must be in
    it, since the text it is cloned with names each one's word: given text for a recording left
    out, the model says more than the word asked for."""
    parts, rate = [], None
    for f in files:
        audio, r = sf.read(f, dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        rate = rate or r
        if r != rate:
            audio = librosa.resample(audio, orig_sr=r, target_sr=rate)
        parts += [audio, np.zeros(int(PAUSE_S * rate), np.float32)]
    return np.concatenate(parts), rate


def main() -> int:
    jobs = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    cuda = torch.cuda.is_available()
    model = Qwen3TTSModel.from_pretrained(REPO_ID, device_map="cuda" if cuda else "cpu",
                                          torch_dtype=torch.bfloat16 if cuda else torch.float32)
    prompts = {name: model.create_voice_clone_prompt(ref_audio=reference(v["audio"]),
                                                     ref_text="，".join(v["text"]) + "。")
               for name, v in jobs["voices"].items()}
    done = 0
    for job in jobs["words"]:
        out = Path(job["out"])
        if out.exists():
            continue
        wavs, rate = model.generate_voice_clone(text=job["hanzi"] + "。", language="Chinese",
                                                voice_clone_prompt=prompts[job["voice"]], max_new_tokens=MOST_TOKENS)
        out.parent.mkdir(parents=True, exist_ok=True)
        sf.write(out, wavs[0], rate)
        done += 1
        if done % 100 == 0:
            print(f"said {done} of {len(jobs['words'])}", flush=True)
    print(f"said {done}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
