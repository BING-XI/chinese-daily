"""Speech-recognition worker using Charsiu's Mandarin model (charsiu/zh_xlsr_fc_10ms).

    venv/bin/python -m chinese_daily.listen --serve                 # JSON requests on stdin
    venv/bin/python -m chinese_daily.listen clip.wav "nǐ hǎo"       # judge one recording

Runs out-of-process so the tray app stays light. See docs/speech-models.md and speaking.py."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

from . import speaking
from .paths import DATA
from .paths import model_cached as _cached

REPO_ID = "charsiu/zh_xlsr_fc_10ms"
SAMPLE_RATE = 16000
IDLE_EXIT_S = 15 * 60
VOICE_FILE = DATA / "voice.json"  # the pitch range of the voice heard so far (speaking.Voice)

log = logging.getLogger("listen")


def model_cached(repo_id: str = REPO_ID) -> bool:
    """Whether the speech model is in the Hugging Face cache (paths.hf_hub_cache)."""
    return _cached(repo_id)


def read_wav(path: str | Path) -> tuple[np.ndarray, int]:
    """A WAV file's samples as floats from -1 to 1 (the channels averaged) and its sample rate."""
    try:
        with wave.open(str(path), "rb") as f:
            rate, width, channels = f.getframerate(), f.getsampwidth(), f.getnchannels()
            raw = f.readframes(f.getnframes())
        if width not in (2, 4) or channels <= 0:
            raise wave.Error("sample width or channels")
        frame_bytes = width * channels
        whole = (len(raw) // frame_bytes) * frame_bytes
        if whole == 0:
            return np.zeros(0, dtype=np.float64), rate
        data = np.frombuffer(raw[:whole], dtype="<i2" if width == 2 else "<i4").astype(np.float64)
        data /= 32768.0 if width == 2 else 2147483648.0
        data = data.reshape(-1, channels).mean(axis=1)
    except (wave.Error, EOFError, ValueError):  # 24-bit or float files, FLAC, Ogg
        import soundfile as sf

        data, rate = sf.read(str(path), dtype="float64", always_2d=True)
        data = data.mean(axis=1)
    return data, rate


def resample(x: np.ndarray, rate: int, to: int = SAMPLE_RATE) -> np.ndarray:
    """The samples at another rate, low-passed first when the new rate is lower."""
    if rate == to or not len(x):
        return x
    if to < rate:  # a windowed-sinc low-pass at the new rate's limit, so higher sounds don't fold down
        half = min(48, (len(x) - 1) // 2)
        if half > 0:
            t = np.arange(-half, half + 1)
            kernel = np.sinc(t * to / rate) * np.hamming(2 * half + 1)
            x = np.convolve(x, kernel / kernel.sum(), mode="same")
    return np.interp(np.arange(0, len(x) / rate, 1 / to), np.arange(len(x)) / rate, x)


def _is_cuda_oom(exc: BaseException, torch_mod) -> bool:
    """Whether `exc` is a CUDA out-of-memory error (OutOfMemoryError or raw CUDA RuntimeError)."""
    oom_cls = getattr(getattr(torch_mod, "cuda", None), "OutOfMemoryError", ())
    if oom_cls and isinstance(exc, oom_cls):
        return True
    if isinstance(exc, RuntimeError):
        msg = str(exc).lower()
        return ("out of memory" in msg or "cudaerrormemoryallocation" in msg or "alloc_failed" in msg) and (
            "cuda" in msg or "cublas" in msg or "cudnn" in msg
        )
    return False


class Listener:
    def __init__(self, repo_id: str = REPO_ID, device: str | None = None, voice_file: Path | None = None):
        import torch
        from transformers import Wav2Vec2ForCTC

        self.torch = torch
        self.repo_id = repo_id
        self._model_cls = Wav2Vec2ForCTC
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        log.info("loading %s on %s", repo_id, self.device)
        # Charsiu's frame classifier has the layout of a CTC model: the encoder and one linear layer.
        try:
            self.model = Wav2Vec2ForCTC.from_pretrained(repo_id).to(self.device).eval()
        except Exception as exc:
            if self.device == "cpu" or not _is_cuda_oom(exc, torch):
                raise
            log.warning("CUDA out of memory loading %s; falling back to cpu", repo_id)
            try:
                torch.cuda.empty_cache()
            except RuntimeError:
                pass
            self.device = "cpu"
            self.model = Wav2Vec2ForCTC.from_pretrained(repo_id).to(self.device).eval()
        self.voice_file = voice_file
        self.voice = speaking.Voice.load(voice_file) if voice_file else None

    def _fallback_cpu(self) -> None:
        log.warning("CUDA out of memory during inference; falling back to cpu")
        self.device = "cpu"
        try:
            self.model.to("cpu")
        except RuntimeError:
            self.model = self._model_cls.from_pretrained(self.repo_id).to("cpu").eval()
        try:
            if self.torch.cuda.is_available():
                self.torch.cuda.empty_cache()
        except RuntimeError:
            pass

    def frames(self, audio: np.ndarray) -> np.ndarray:
        """The log-probability of each label (phones.PHONES) in each 10 ms frame of 16 kHz audio."""
        x = (audio - audio.mean()) / np.sqrt(audio.var() + 1e-7)
        try:
            with self.torch.inference_mode():
                logits = self.model(self.torch.tensor(x, dtype=self.torch.float32, device=self.device)[None]).logits[0]
                return self.torch.log_softmax(logits.float(), dim=-1).cpu().numpy().astype(np.float64)
        except Exception as exc:
            if self.device == "cpu" or not _is_cuda_oom(exc, self.torch):
                raise
            self._fallback_cpu()
            with self.torch.inference_mode():
                logits = self.model(self.torch.tensor(x, dtype=self.torch.float32, device="cpu")[None]).logits[0]
                return self.torch.log_softmax(logits.float(), dim=-1).cpu().numpy().astype(np.float64)

    def hear(self, audio: np.ndarray, rate: int, pinyin: str, hanzi: str = "") -> speaking.Heard:
        """What was said in a recording of the word with this pinyin."""
        audio = resample(np.asarray(audio, dtype=np.float64), rate)
        if len(audio) < SAMPLE_RATE // 10:
            return speaking.Heard.nothing(pinyin)
        heard = speaking.assess(self.frames(audio), audio, pinyin, self.voice, hanzi=hanzi)
        if heard.found and self.voice_file:
            self.voice.save(self.voice_file)
        return heard


def serve(factory) -> None:
    lines: list[str] = []
    cond = threading.Condition()
    closed = threading.Event()

    def reader():
        for line in sys.stdin:
            with cond:
                lines.append(line)
                cond.notify()
        closed.set()
        with cond:
            cond.notify()

    threading.Thread(target=reader, daemon=True).start()
    listener = None
    last_work = time.monotonic()
    while True:
        with cond:
            while not lines and not closed.is_set():
                if not cond.wait(timeout=60) and time.monotonic() - last_work > IDLE_EXIT_S:
                    return
            if not lines:
                return
            line = lines.pop(0)
        try:
            req = json.loads(line)
        except ValueError:
            continue
        if not isinstance(req, dict):
            continue
        try:
            if listener is None:
                listener = factory()
                print(json.dumps({"ready": True, "device": listener.device}), flush=True)
            if "wav" in req:
                audio, rate = read_wav(req["wav"])
                heard = listener.hear(audio, rate, req["pinyin"], hanzi=str(req.get("hanzi") or ""))
                print(json.dumps({"id": req.get("id"), "heard": heard.to_json()}), flush=True)
        except Exception as e:  # keep serving; report the failure
            log.exception("failed %s", line.strip())
            print(json.dumps({"id": req.get("id"), "error": str(e)}), flush=True)
        last_work = time.monotonic()


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--model", default=REPO_ID)
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("wav", nargs="?")
    ap.add_argument("pinyin", nargs="?")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="listen: %(message)s", stream=sys.stderr)
    if model_cached(args.model):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")  # no network check on every start
    # the app's process learns the voice it hears; a recording judged by hand leaves it alone
    factory = lambda: Listener(args.model, "cpu" if args.cpu else None,  # noqa: E731
                               VOICE_FILE if args.serve else None)
    if args.serve:
        serve(factory)
        return 0
    if not args.wav or not args.pinyin:
        ap.error("give a recording and the pinyin of the word said in it")
    audio, rate = read_wav(args.wav)
    heard = factory().hear(audio, rate, args.pinyin)
    print(heard.describe())
    return 0


if __name__ == "__main__":
    sys.exit(main())
