"""Out-of-process Mandarin TTS worker using Kokoro v1.1-zh (see docs/speech-models.md).

    venv/bin/python -m chinese_daily.tts --prefetch | --serve
    venv/bin/python -m chinese_daily.tts --word L1-0001 --sentence 1234 --poem jing-ye-si --tones --examples

Preloads course pinyin into pypinyin so heterographs use the course reading."""

from __future__ import annotations

import argparse
import collections
import contextlib
import json
import logging
import os
import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path

from . import pinyin as py
from .paths import AUDIO_DIR, CONTENT_DB, PROGRESS_DB
from .settings import Settings

REPO_ID = "hexgrad/Kokoro-82M-v1.1-zh"
SAMPLE_RATE = 24000
WORD_SPEED = 0.9
CARRIER = "下面是："  # "next is:"; the word is cut out after the colon
SENTENCE_SPEED = 0.9
IDLE_EXIT_S = 15 * 60
# The pinyin guide's examples: character, pinyin, meaning (kind "tone", ref "1" to "5").
TONE_EXAMPLES = {
    "1": ("妈", "mā", "mother"),
    "2": ("麻", "má", "hemp; numb"),
    "3": ("马", "mǎ", "horse"),
    "4": ("骂", "mà", "to scold"),
    "5": ("吗", "ma", "question word"),
}
# Chao tone letters (position 0-1, pitch level 1-5) and how much longer or shorter each tone is.
TONE_SHAPES = {
    "1": ([(0, 5), (1, 5)], 1.0),
    "2": ([(0, 3), (1, 5)], 1.0),
    "3": ([(0, 2), (0.55, 1), (1, 4)], 1.3),
    "4": ([(0, 5), (1, 1)], 0.85),
}

log = logging.getLogger("tts")


def audio_path(kind: str, ref: str | int, voice: str) -> Path:
    return AUDIO_DIR / voice / kind / f"{ref}.ogg"


def readings_for(hanzi: str, pinyin: str) -> list[str] | None:
    """One marked syllable per character, or None if they don't line up."""
    try:
        sylls = py.split_marked(pinyin)
    except ValueError:
        return None
    readings = [s.marked() for s in sylls]
    # Erhua: 一点儿 is written yìdiǎnr, two syllables for three characters.
    if len(readings) == len(hanzi) - 1 and hanzi.endswith("儿") and sylls[-1].base.endswith("r"):
        last = sylls[-1]
        readings[-1] = py.mark(last.plain, last.tone)
        readings.append("er")
    return readings if len(readings) == len(hanzi) else None


PUNCTUATION = ".,?!;:\"“”‘’()…—。，？！、：；（）《》【】「」『』·～"
_PUNCT_SPLIT = f"[{''.join(chr(92) + c if c in ']-\\\\^' else c for c in PUNCTUATION)}]+"


def sentence_words(zh: str, pinyin: str) -> list[tuple[str, list[str]]] | None:
    """The words of a sentence as its pinyin divides them, each with one marked syllable per
    character, or None if the pinyin and the characters don't line up."""
    import re

    hanzi = "".join(c for c in zh if "\u4e00" <= c <= "\u9fff")
    out, pos = [], 0
    for chunk in pinyin.split():
        for token in re.split(_PUNCT_SPLIT, chunk):
            if not token:
                continue
            try:
                sylls = py.split_marked(token)
            except ValueError:
                return None
            size = len(sylls)
            if hanzi[pos + size : pos + size + 1] == "儿" and sylls[-1].plain != sylls[-1].base:  # erhua: zhèr 这儿
                size += 1
            word = hanzi[pos : pos + size]
            readings = readings_for(word, token) if len(word) == size else None
            if not readings:
                return None
            out.append((word, readings))
            pos += size
    return out if pos == len(hanzi) else None


def find_example(ref: str) -> tuple[str, str] | None:
    """The sentence and pinyin of a comparison test's clip, by its name (Example.clip)."""
    from .store import load_similar

    for group in load_similar():
        for ex in group.examples:
            for hanzi in ex.parts()[1]:
                if ex.clip(hanzi) == ref:
                    return ex.filled(hanzi)
    return None


def _is_cuda_oom(exc: BaseException, torch_mod) -> bool:
    """Whether `exc` is a CUDA out-of-memory error (OutOfMemoryError or raw CUDA RuntimeError)."""
    oom_cls = getattr(getattr(torch_mod, "cuda", None), "OutOfMemoryError", ())
    if oom_cls and isinstance(exc, oom_cls):
        return True
    if isinstance(exc, RuntimeError):
        msg = str(exc).lower()
        if ("out of memory" in msg or "cudaerrormemoryallocation" in msg or "alloc_failed" in msg) and (
            "cuda" in msg or "cublas" in msg or "cudnn" in msg
        ):
            return True
        if "cudnn" in msg and ("unable to find an engine" in msg or "execution failed" in msg or "status_alloc" in msg):
            return True
    return False


class Speaker:
    def __init__(self, voice: str):
        import jieba
        import torch
        from kokoro import KModel, KPipeline
        from pypinyin import load_phrases_dict

        jieba.setLogLevel(logging.WARNING)
        self.jieba = jieba
        self.load_phrases_dict = load_phrases_dict
        self.voice = voice
        self._kmodel_cls = KModel
        self._kpipeline_cls = KPipeline
        device = "cuda" if torch.cuda.is_available() else "cpu"
        log.info("loading Kokoro on %s", device)
        self.torch = torch
        try:
            model = KModel(repo_id=REPO_ID).to(device).eval()
        except Exception as exc:
            if device == "cpu" or not _is_cuda_oom(exc, torch):
                raise
            log.warning("CUDA out of memory loading Kokoro; falling back to cpu")
            try:
                torch.cuda.empty_cache()
            except RuntimeError:
                pass
            device = "cpu"
            model = KModel(repo_id=REPO_ID).to(device).eval()
        self.device = device
        self.model = model
        self.pipeline = KPipeline(lang_code="z", repo_id=REPO_ID, model=model, en_callable=lambda t: "")
        self.db = sqlite3.connect(CONTENT_DB, check_same_thread=False)

    def close(self) -> None:
        if getattr(self, "db", None) is not None:
            self.db.close()
            self.db = None

    def _fallback_cpu(self) -> None:
        log.warning("CUDA out of memory during synthesis; falling back to cpu")
        self.device = "cpu"
        try:
            self.model.to("cpu")
        except RuntimeError:
            self.model = self._kmodel_cls(repo_id=REPO_ID).to("cpu").eval()
            self.pipeline = self._kpipeline_cls(lang_code="z", repo_id=REPO_ID, model=self.model, en_callable=lambda t: "")
        try:
            if self.torch.cuda.is_available():
                self.torch.cuda.empty_cache()
        except RuntimeError:
            pass

    def _run_pipeline(self, text: str, speed: float) -> list:
        try:
            with self.torch.inference_mode():
                return list(self.pipeline(text, voice=self.voice, speed=speed))
        except Exception as exc:
            if self.device == "cpu" or not _is_cuda_oom(exc, self.torch):
                raise
            self._fallback_cpu()
            with self.torch.inference_mode():
                return list(self.pipeline(text, voice=self.voice, speed=speed))

    def _force(self, text: str, readings: list[str]) -> None:
        self.load_phrases_dict({text: [[r] for r in readings]})
        self.jieba.add_word(text, freq=10**7)

    @contextlib.contextmanager
    def _forced_words(self, words: list[tuple[str, list[str]]]):
        """Read the words as given while the block runs, and as before afterwards, so a reading
        that one word, poem or sentence needs (还 huán, 得 de) doesn't carry over to another."""
        if not words:
            yield
            return
        from pypinyin.constants import PHRASES_DICT
        from pypinyin.contrib import mmseg

        dt = self.jieba.dt
        dt.check_initialized()
        saved_phrases = {w: PHRASES_DICT.get(w) for w, _ in words}
        saved_freq: dict[str, int | None] = {}
        for w, _ in words:
            for k in range(1, len(w) + 1):
                frag = w[:k]
                if frag not in saved_freq:
                    saved_freq[frag] = dt.FREQ.get(frag)
        total = dt.total
        try:
            for word, readings in words:
                self._force(word, readings)
            yield
        finally:
            for word, phrase in saved_phrases.items():
                if phrase is None:
                    PHRASES_DICT.pop(word, None)
                else:
                    PHRASES_DICT[word] = phrase
            mmseg.retrain(mmseg.seg)
            for frag, freq in saved_freq.items():
                if freq is None:
                    dt.FREQ.pop(frag, None)
                else:
                    dt.FREQ[frag] = freq
            dt.total = total

    def _speak_word(self, hanzi: str) -> "object":
        """Kokoro was trained on sentences and adds stray sounds to a lone word, so say it at the
        end of a carrier sentence and cut it out at the pause, using the model's phoneme durations."""
        results = self._run_pipeline(CARRIER + hanzi + "。", WORD_SPEED)
        if len(results) != 1 or results[0].audio is None:
            return self._speak(hanzi + "。", WORD_SPEED)
        res = results[0]
        audio = res.audio.cpu().numpy() if hasattr(res.audio, "cpu") else res.audio
        if len(audio) == 0 or res.pred_dur is None or ":" not in (res.phonemes or ""):
            return self._speak(hanzi + "。", WORD_SPEED)
        dur = res.pred_dur.cpu().numpy() if hasattr(res.pred_dur, "cpu") else res.pred_dur
        dur_sum = float(dur.sum())
        if dur_sum <= 0:
            return self._speak(hanzi + "。", WORD_SPEED)
        samples_per_unit = len(audio) / dur_sum
        k = res.phonemes.index(":")
        start = int(dur[: k + 2].sum() * samples_per_unit)  # +1 for the start token, +1 to include ":"
        # End a little after the word's last phoneme, before the full stop's pause and any tail noise.
        last = res.phonemes.rstrip().rstrip(".").rstrip()
        end = int(dur[: len(last) + 1].sum() * samples_per_unit) + int(0.15 * SAMPLE_RATE)
        a = max(0, start - int(0.03 * SAMPLE_RATE))
        b = min(len(audio), end)
        if a >= b:
            return self._speak(hanzi + "。", WORD_SPEED)
        return audio[a:b]

    def _tone_example(self, ref: str) -> "object":
        """Kokoro says lone syllables with blurred tones (its 麻 má and 马 mǎ both dip and rise, and
        lone 吗 ma stretches nearly a second with an 8-st dip-rise), so tones 1-5 are one level
        妈 mā reshaped to the textbook pitch shapes (neutral tone short, light, mid-low)."""
        import numpy as np

        from . import pitch

        if ref not in TONE_EXAMPLES:
            raise KeyError(ref)
        with self._forced_words([("妈", ["mā"])]):
            base = np.asarray(self._speak_word("妈"), dtype=np.float64)
        if len(base) == 0:
            raise RuntimeError("empty base audio for tone example")
        f0 = pitch.track(base, SAMPLE_RATE)
        voiced = f0[~np.isnan(f0)]
        if not len(voiced):
            return base.astype(np.float32)
        high = float(np.median(voiced)) * 1.07
        if ref == "5":
            out = pitch.reshape(base, SAMPLE_RATE, pitch.chao([(0, 3.0), (1, 2.7)], high * 0.63, high), 0.45)
            gain = 0.65 * float(np.abs(base).max())
            return (out / max(1e-9, float(np.abs(out).max())) * gain).astype(np.float32)
        shape, stretch = TONE_SHAPES[ref]
        out = pitch.reshape(base, SAMPLE_RATE, pitch.chao(shape, high * 0.63, high), stretch)
        return (out / max(1e-9, float(np.abs(out).max())) * float(np.abs(base).max())).astype(np.float32)

    def _speak(self, text: str, speed: float) -> "object":
        import numpy as np

        chunks = [r.audio for r in self._run_pipeline(text, speed)]
        chunks = [c.cpu().numpy() if hasattr(c, "cpu") else c for c in chunks if c is not None]
        if not chunks:
            raise RuntimeError(f"no audio for {text!r}")
        gap = np.zeros(int(SAMPLE_RATE * 0.25), dtype=chunks[0].dtype)
        out = [chunks[0]]
        for c in chunks[1:]:
            out += [gap, c]
        return np.concatenate(out)

    def make(self, kind: str, ref: str) -> Path:
        import soundfile as sf

        path = audio_path(kind, ref, self.voice)
        if path.exists():
            return path
        if kind == "word":
            row = self.db.execute("SELECT hanzi, pinyin FROM words WHERE id=?", (ref,)).fetchone()
            if not row:
                raise KeyError(ref)
            hanzi, pin = row
            readings = readings_for(hanzi, pin)
            with self._forced_words([(hanzi, readings)] if readings else []):
                audio = self._speak_word(hanzi)
        elif kind == "tone":
            audio = self._tone_example(ref)
        elif kind == "sentence":
            row = self.db.execute("SELECT zh, pinyin FROM sentences WHERE id=?", (int(ref),)).fetchone()
            if not row:
                raise KeyError(ref)
            zh, pin = row
            with self._forced_words(sentence_words(zh, pin or "") or []):
                audio = self._speak(zh, SENTENCE_SPEED)
        elif kind == "news":
            pdb = sqlite3.connect(f"file:{PROGRESS_DB}?mode=ro", uri=True, timeout=5)
            try:
                row = pdb.execute("SELECT zh FROM news_sentences WHERE id=?", (int(ref),)).fetchone()
            finally:
                pdb.close()
            if not row:
                raise KeyError(ref)
            audio = self._speak(row[0], SENTENCE_SPEED)
        elif kind == "example":
            found = find_example(ref)
            if not found:
                raise KeyError(ref)
            zh, pin = found
            with self._forced_words(sentence_words(zh, pin) or []):
                audio = self._speak(zh, SENTENCE_SPEED)
        elif kind == "poem":
            row = self.db.execute("SELECT lines, pinyin FROM poems WHERE id=?", (ref,)).fetchone()
            if not row:
                raise KeyError(ref)
            lines, pinyins = json.loads(row[0]), json.loads(row[1])
            forced = [(line, r) for line, pin in zip(lines, pinyins) if (r := readings_for(line, pin))]
            with self._forced_words(forced):
                audio = self._speak("，".join(lines) + "。", SENTENCE_SPEED * 0.9)
        else:
            raise ValueError(kind)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.part.ogg")
        try:
            sf.write(tmp, audio, SAMPLE_RATE, format="OGG", subtype="VORBIS")
            os.replace(tmp, path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return path


def prefetch_list(settings: Settings, upcoming: int, store=None) -> list[tuple[str, str]]:
    """Words to test today, today's new words, and the next new words."""
    from . import hearing
    from .store import Store

    store = store or Store(day_start_hour=settings.day_starts_hour)
    day = store.study_day()
    due = store.due_ids(day)
    ids = due + store.new_ids(day, len(due), settings.new_per_day, readonly=True)
    ids += store.next_new(upcoming)
    seen, out = set(), []
    for i in ids:
        if i not in seen and not hearing.word_clips(i) and not audio_path("word", i, settings.voice).exists():
            seen.add(i)
            out.append(("word", i))
    return out


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass


def serve(speaker_factory) -> None:
    """Requests on stdin, one JSON object per line: {"kind": "word", "ref": "L1-0001", "urgent": true}."""
    queue: collections.deque[tuple[str, str]] = collections.deque()
    cond = threading.Condition()
    closed = threading.Event()

    def reader():
        for line in sys.stdin:
            try:
                req = json.loads(line)
                if not isinstance(req, dict):
                    continue
                item = (req["kind"], str(req["ref"]))
            except (ValueError, KeyError, TypeError):
                continue
            with cond:
                if item in queue:
                    queue.remove(item)
                (queue.appendleft if req.get("urgent") else queue.append)(item)
                cond.notify()
        closed.set()
        with cond:
            cond.notify()

    threading.Thread(target=reader, daemon=True).start()
    speaker = None
    last_work = time.monotonic()
    try:
        while True:
            with cond:
                while not queue and not closed.is_set():
                    if not cond.wait(timeout=60) and time.monotonic() - last_work > IDLE_EXIT_S:
                        return
                if not queue:
                    return
                kind, ref = queue.popleft()
            try:
                if speaker is None:
                    speaker = speaker_factory()
                    print(json.dumps({"ready": True}), flush=True)
                path = speaker.make(kind, ref)
                print(json.dumps({"done": f"{kind}/{ref}", "path": str(path)}), flush=True)
            except Exception as e:  # keep serving; report the failure
                log.exception("failed %s %s", kind, ref)
                print(json.dumps({"error": f"{kind}/{ref}", "message": str(e)}), flush=True)
            last_work = time.monotonic()
    finally:
        if speaker is not None and hasattr(speaker, "close"):
            speaker.close()


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--prefetch", action="store_true")
    ap.add_argument("--upcoming", type=int, default=30)
    ap.add_argument("--word", nargs="*", default=[])
    ap.add_argument("--sentence", nargs="*", default=[])
    ap.add_argument("--poem", nargs="*", default=[])
    ap.add_argument("--tones", action="store_true", help="the pinyin guide's five example syllables")
    ap.add_argument("--examples", action="store_true", help="the sentences of the comparison tests")
    ap.add_argument("--voice")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="tts: %(message)s", stream=sys.stderr)
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    settings = Settings.load()
    voice = args.voice or settings.voice

    if args.serve:
        serve(lambda: Speaker(voice))
        return 0
    items = [("word", w) for w in args.word] + [("sentence", s) for s in args.sentence]
    items += [("poem", p) for p in args.poem]
    if args.tones:
        items += [("tone", n) for n in TONE_EXAMPLES]
    if args.examples:
        from .store import load_similar

        items += [("example", ex.clip(h)) for g in load_similar() for ex in g.examples for h in ex.parts()[1]]
    if args.prefetch:
        items += prefetch_list(settings, args.upcoming)
    items = [it for it in items if not audio_path(it[0], it[1], voice).exists()]
    if not items:
        return 0
    speaker = Speaker(voice)
    t0 = time.time()
    try:
        for n, (kind, ref) in enumerate(items, 1):
            try:
                path = speaker.make(kind, ref)
                print(f"{n}/{len(items)} {path}", flush=True)
            except Exception:
                log.exception("failed %s %s", kind, ref)
    finally:
        speaker.close()
    log.info("%d clips in %.0f s", len(items), time.time() - t0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
