"""
Mandarin audio with Kokoro v1.1-zh, in a process of its own so that the tray app stays light.

    venv/bin/python -m chinese_daily.tts --prefetch       # today's words and the next new ones, then exit
    venv/bin/python -m chinese_daily.tts --serve          # read JSON requests on stdin (used by the app)
    venv/bin/python -m chinese_daily.tts --word L1-0001 --sentence 1234 --poem jing-ye-si --tones --examples

Words, poems and the sentences of the comparison tests (kind "example") are read with the exact pinyin
of the course (还 hái against huán), by loading it into pypinyin, which the Chinese front end of Kokoro
(misaki) uses. The model comes from Hugging Face by repo id, so that it lands in the shared HF_HOME
cache.
"""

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
from pathlib import Path

from . import pinyin as py
from .paths import AUDIO_DIR, CONTENT_DB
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


PUNCTUATION = ".,?!;:\"“”‘’()…—"


def sentence_words(zh: str, pinyin: str) -> list[tuple[str, list[str]]] | None:
    """The words of a sentence as its pinyin divides them, each with one marked syllable per
    character, or None if the pinyin and the characters don't line up."""
    hanzi = "".join(c for c in zh if "\u4e00" <= c <= "\u9fff")
    out, pos = [], 0
    for token in pinyin.split():
        token = token.strip(PUNCTUATION)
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
        device = "cuda" if torch.cuda.is_available() else "cpu"
        log.info("loading Kokoro on %s", device)
        self.torch = torch
        model = KModel(repo_id=REPO_ID).to(device).eval()
        self.pipeline = KPipeline(lang_code="z", repo_id=REPO_ID, model=model, en_callable=lambda t: "")
        self.db = sqlite3.connect(CONTENT_DB, check_same_thread=False)

    def _force(self, text: str, readings: list[str]) -> None:
        self.load_phrases_dict({text: [[r] for r in readings]})
        self.jieba.add_word(text, freq=10**7)

    @contextlib.contextmanager
    def _forced_words(self, words: list[tuple[str, list[str]]]):
        """Read the words as given while the block runs, and as before afterwards, so a reading
        that one sentence needs (得 de) doesn't carry over to another (得 děi)."""
        from pypinyin.constants import PHRASES_DICT

        dt = self.jieba.dt
        dt.check_initialized()
        saved = {w: (PHRASES_DICT.get(w), dt.FREQ.get(w)) for w, _ in words}
        total = dt.total
        for word, readings in words:
            self._force(word, readings)
        try:
            yield
        finally:
            for word, (phrase, freq) in saved.items():
                if phrase is None:
                    PHRASES_DICT.pop(word, None)
                else:
                    PHRASES_DICT[word] = phrase
                dt.FREQ[word] = freq or 0
            dt.total = total

    def _speak_word(self, hanzi: str) -> "object":
        """Kokoro was trained on sentences and adds stray sounds to a lone word, so say it at the
        end of a carrier sentence and cut it out at the pause, using the model's phoneme durations."""
        with self.torch.inference_mode():
            results = list(self.pipeline(CARRIER + hanzi + "。", voice=self.voice, speed=WORD_SPEED))
        res = results[0]
        audio = res.audio.cpu().numpy()
        if len(results) != 1 or res.pred_dur is None or ":" not in (res.phonemes or ""):
            return self._speak(hanzi + "。", WORD_SPEED)
        dur = res.pred_dur.cpu().numpy()
        samples_per_unit = len(audio) / dur.sum()
        k = res.phonemes.index(":")
        start = int(dur[: k + 2].sum() * samples_per_unit)  # +1 for the start token, +1 to include ":"
        # End a little after the word's last phoneme, before the full stop's pause and any tail noise.
        last = res.phonemes.rstrip().rstrip(".").rstrip()
        end = int(dur[: len(last) + 1].sum() * samples_per_unit) + int(0.15 * SAMPLE_RATE)
        return audio[max(0, start - int(0.03 * SAMPLE_RATE)) : min(len(audio), end)]

    def _tone_example(self, ref: str) -> "object":
        """Kokoro says lone syllables with blurred tones (its 麻 má and 马 mǎ both dip and rise),
        so tones 1-4 are one level 妈 mā reshaped to the textbook pitch shapes."""
        import numpy as np

        from . import pitch

        if ref == "5":
            hanzi, pin, _meaning = TONE_EXAMPLES[ref]
            self._force(hanzi, [pin])
            return self._speak_word(hanzi)
        self._force("妈", ["mā"])
        base = np.asarray(self._speak_word("妈"), dtype=np.float64)
        f0 = pitch.track(base, SAMPLE_RATE)
        high = float(np.nanmedian(f0)) * 1.07
        shape, stretch = TONE_SHAPES[ref]
        out = pitch.reshape(base, SAMPLE_RATE, pitch.chao(shape, high * 0.63, high), stretch)
        return (out / max(1e-9, np.abs(out).max()) * np.abs(base).max()).astype(np.float32)

    def _speak(self, text: str, speed: float) -> "object":
        import numpy as np

        with self.torch.inference_mode():
            chunks = [r.audio for r in self.pipeline(text, voice=self.voice, speed=speed)]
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
            if readings:
                self._force(hanzi, readings)
            audio = self._speak_word(hanzi)
        elif kind == "tone":
            audio = self._tone_example(ref)
        elif kind == "sentence":
            row = self.db.execute("SELECT zh FROM sentences WHERE id=?", (int(ref),)).fetchone()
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
            for line, pin in zip(lines, pinyins):
                readings = readings_for(line, pin)
                if readings:
                    self._force(line, readings)
            audio = self._speak("，".join(lines) + "。", SENTENCE_SPEED * 0.9)
        else:
            raise ValueError(kind)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.stem + ".part.ogg")
        sf.write(tmp, audio, SAMPLE_RATE, format="OGG", subtype="VORBIS")
        tmp.replace(path)
        return path


def prefetch_list(settings: Settings, upcoming: int, store=None) -> list[tuple[str, str]]:
    """Words to test today, today's new words, and the next new words."""
    from .store import Store

    store = store or Store(day_start_hour=settings.day_starts_hour)
    day = store.study_day()
    due = store.due_ids(day)
    ids = due + store.new_ids(day, len(due), settings.new_per_day)
    ids += store.next_new(upcoming)
    seen, out = set(), []
    for i in ids:
        if i not in seen and not audio_path("word", i, settings.voice).exists():
            seen.add(i)
            out.append(("word", i))
    return out


def serve(speaker_factory) -> None:
    """Requests on stdin, one JSON object per line: {"kind": "word", "ref": "L1-0001", "urgent": true}."""
    queue: collections.deque[tuple[str, str]] = collections.deque()
    cond = threading.Condition()
    closed = threading.Event()

    def reader():
        for line in sys.stdin:
            try:
                req = json.loads(line)
                item = (req["kind"], str(req["ref"]))
            except (ValueError, KeyError):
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


def main(argv: list[str] | None = None) -> int:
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
    for n, (kind, ref) in enumerate(items, 1):
        try:
            path = speaker.make(kind, ref)
            print(f"{n}/{len(items)} {path}", flush=True)
        except Exception:
            log.exception("failed %s %s", kind, ref)
    log.info("%d clips in %.0f s", len(items), time.time() - t0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
