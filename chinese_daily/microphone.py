"""
The microphone: recording what is said, cutting it into utterances at the pauses, and asking the
listening process (python -m chinese_daily.listen --serve) what was said.

`Utterances` does the cutting (numpy only). It keeps track of how loud the room is: the first SETTLE_S
of a page are only listened to, and after that the level of the room follows the sound up within
RISE_S and down within FALL_S, so that it sits near the loudest thing going on in the room (a fan,
music, a video talking). Speech starts when the level of START_BLOCKS 10 ms blocks in a row is LOUDER
times that of the room, and ends after HANG_S under QUIETER times it; while speech goes on, the room's
level stays as it was. An utterance comes out with PRE_ROLL_S of sound before it and TAIL_S after it.
Anything with less than MIN_SPEECH_S of loud sound (a key click) is dropped, and so is anything that
reaches MAX_S, which is no word but the room grown louder: the room is then learned again. So a voice
has to stand out from the room to be heard at all, and what is cut out is still not taken for a word
unless the judge finds one in it (speaking.assess).

`Microphone` records from a sound input (by its PipeWire name, like the sound output) and emits each
utterance. `Hearing` saves an utterance as a WAV file under data/speech/, sends it to the listening
process with the word it should be, and emits what was heard (speaking.Heard). Every answer is logged
to data/speech.jsonl, and recordings older than KEEP_DAYS are deleted. `part` cuts one syllable out of
a recording, to be played by itself.
"""

from __future__ import annotations

import json
import logging
import time
import wave
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal
from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices

from . import listen, speaking
from .paths import DATA, PROJECT, VENV_PYTHON

log = logging.getLogger(__name__)

RATE = 16000
BLOCK = 160  # samples: 10 ms
START_BLOCKS = 3  # loud blocks in a row that start an utterance
HANG_S = 0.6  # quiet that ends one
PRE_ROLL_S = 0.3
TAIL_S = 0.25
MIN_SPEECH_S = 0.12
MAX_S = 4.0  # sound that goes on this long is no word
SETTLE_S = 0.25  # how long a page only listens to the room before anything can be said
RISE_S = 0.25  # how fast the room's level follows louder sound
FALL_S = 2.0  # and quieter sound
EARLY = 4.0  # the settling can make the room at most this many times louder than it was known to be
LOUDER = 3.0  # speech is at least this many times louder than the room
QUIETER = 2.0  # and has ended when the level is back under this many times the room's
FLOOR = 0.002  # the least the room's level is taken to be (full scale is 1)
SPEECH_DIR = DATA / "speech"
SPEECH_LOG = DATA / "speech.jsonl"
KEEP_DAYS = 30


def input_name(device) -> str:
    """A sound input's system name (the PipeWire source), which stays the same between runs."""
    return bytes(device.id()).decode(errors="replace")


def inputs() -> list[tuple[str, str]]:
    """(system name, description) of each sound input."""
    return [(input_name(d), d.description()) for d in QMediaDevices.audioInputs()]


def connected() -> bool:
    return bool(QMediaDevices.audioInputs())


class Utterances:
    """Cuts a stream of samples (floats from -1 to 1 at RATE) into utterances."""

    def __init__(self):
        self.room = 0.0  # how loud the room is; 0 until it has been listened to
        self.reset()

    def reset(self) -> None:
        """Start afresh, for another page. What is known of the room is kept as a limit on what
        the first SETTLE_S of the new page can make of it."""
        self.rest = np.zeros(0)  # samples not yet making a whole block
        self.blocks: list[np.ndarray] = []  # the current utterance, or the last PRE_ROLL_S while quiet
        self.before = self.room  # the room as it was known before this page
        self.settling: list[float] = []  # the levels heard while the room is being learned
        self.speaking = False
        self.loud_run = 0
        self.loud = 0  # loud blocks in the current utterance
        self.quiet = 0  # quiet blocks since the last loud one
        self.level = 0.0  # the last block's level

    def feed(self, samples: np.ndarray) -> list[np.ndarray]:
        """Take more samples; returns the utterances that have ended with them."""
        data = np.concatenate([self.rest, np.asarray(samples, dtype=np.float64)])
        whole = len(data) // BLOCK * BLOCK
        self.rest = data[whole:]
        out = []
        for i in range(0, whole, BLOCK):
            done = self._block(data[i: i + BLOCK])
            if done is not None:
                out.append(done)
        return out

    def _follow(self, level: float) -> None:
        """Move the room's level towards a block's: quickly up, slowly down."""
        share = BLOCK / RATE / (RISE_S if level > self.room else FALL_S)
        self.room = max(FLOOR, self.room + (level - self.room) * share)

    def _block(self, block: np.ndarray) -> np.ndarray | None:
        level = float(np.sqrt(np.mean(block ** 2)))
        self.level = level
        self.blocks.append(block)
        if self.settling is not None:  # learning the room: nothing said in this time is taken
            self.settling.append(level)
            del self.blocks[:-int(PRE_ROLL_S * RATE / BLOCK)]
            if len(self.settling) * BLOCK >= SETTLE_S * RATE:
                heard = float(np.percentile(self.settling, 90))
                # a voice that starts within these moments must not pass for the room: it is taken
                # for no more than EARLY times what the room was before
                self.room = max(FLOOR, min(heard, EARLY * self.before) if self.before else heard)
                self.settling = None
            return None
        if not self.speaking:
            self.loud_run = self.loud_run + 1 if level >= LOUDER * self.room else 0
            if not self.loud_run:
                self._follow(level)
            keep = int(PRE_ROLL_S * RATE / BLOCK) + self.loud_run
            del self.blocks[:-keep]
            if self.loud_run >= START_BLOCKS:
                self.speaking, self.loud, self.quiet = True, self.loud_run, 0
            return None
        if level >= QUIETER * self.room:
            self.loud += 1
            self.quiet = 0
        else:
            self.quiet += 1
        if self.quiet * BLOCK >= HANG_S * RATE:
            return self._end()
        if len(self.blocks) * BLOCK >= MAX_S * RATE:
            # too long for a word: the room has grown louder (music, a video), so learn it again
            self._end()
            self.settling, self.before = [], 0.0
        return None

    def _end(self) -> np.ndarray | None:
        """End the current utterance: its samples, or None if too little of it was loud."""
        spare = max(0, self.quiet - int(TAIL_S * RATE / BLOCK))
        blocks = self.blocks[: len(self.blocks) - spare]
        enough = self.loud * BLOCK >= MIN_SPEECH_S * RATE
        self.blocks = self.blocks[-int(PRE_ROLL_S * RATE / BLOCK):]
        self.speaking, self.loud_run, self.loud, self.quiet = False, 0, 0, 0
        return np.concatenate(blocks) if enough and blocks else None

    def flush(self) -> np.ndarray | None:
        """End an utterance that is still going, if there is one."""
        return self._end() if self.speaking else None


class Microphone(QObject):
    """Records from a sound input while `listening` and emits each utterance."""

    utterance = Signal(object)  # the samples, a numpy array of floats at RATE
    level = Signal(float, bool)  # the sound level from 0 to 1, and whether speech is going on

    def __init__(self, device: str = "", parent=None):
        super().__init__(parent)
        self.device = device  # a sound input by its system name; "" for the system default
        self.source: QAudioSource | None = None
        self.io = None
        self.cutter = Utterances()

    def configure(self, device: str) -> None:
        if device != self.device:
            was = self.listening
            self.stop()
            self.device = device
            if was:
                self.start()

    @property
    def listening(self) -> bool:
        return self.source is not None

    def start(self) -> bool:
        """Start recording; False if there is no sound input."""
        if self.source is not None:
            return True
        found = next((d for d in QMediaDevices.audioInputs() if input_name(d) == self.device), None)
        device = found or QMediaDevices.defaultAudioInput()
        if device.isNull():
            return False
        fmt = QAudioFormat()
        fmt.setSampleRate(RATE)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.Int16)
        self.cutter.reset()
        self.source = QAudioSource(device, fmt, self)
        self.io = self.source.start()
        if self.io is None:
            self.source = None
            return False
        self.io.readyRead.connect(self._read)
        return True

    def stop(self) -> None:
        if self.source is not None:
            self.source.stop()
            self.source.deleteLater()
            self.source, self.io = None, None
        self.cutter.reset()

    def flush(self) -> None:
        """Take what is being said now as an utterance, without waiting for the pause after it."""
        done = self.cutter.flush()
        if done is not None:
            self.utterance.emit(done)

    def _read(self) -> None:
        if self.io is None:
            return
        raw = bytes(self.io.readAll())
        samples = np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2").astype(np.float64) / 32768.0
        for done in self.cutter.feed(samples):
            self.utterance.emit(done)
        self.level.emit(min(1.0, self.cutter.level * 8), self.cutter.speaking)


def save_wav(path: Path, samples: np.ndarray, rate: int = RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(pcm.tobytes())


def part(path: str | Path, start: float, end: float, margin: float = 0.05) -> str | None:
    """The stretch of a recording from `start` to `end` seconds, with `margin` more at either end,
    as a file beside it (made the first time it is asked for): one syllable of a word said. None
    if the recording is gone or can't be read."""
    source = Path(path)
    out = source.with_name(f"{source.stem}-{round(start * 100):04d}-{round(end * 100):04d}.wav")
    if out.exists():
        return str(out)
    try:
        with wave.open(str(source), "rb") as f:
            params, rate = f.getparams(), f.getframerate()
            first = max(0, int((start - margin) * rate))
            last = min(f.getnframes(), int((end + margin) * rate))
            f.setpos(first)
            frames = f.readframes(max(0, last - first))
        with wave.open(str(out), "wb") as f:
            f.setparams(params)
            f.writeframes(frames)
    except (OSError, wave.Error, EOFError):
        return None
    return str(out)


def prune(folder: Path = SPEECH_DIR, days: int = KEEP_DAYS) -> None:
    """Delete the recordings of days more than `days` ago (each day's are in a folder of its own)."""
    limit = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    for day in folder.glob("????-??-??"):
        if day.is_dir() and day.name < limit:
            for f in day.glob("*.wav"):
                f.unlink(missing_ok=True)
            try:
                day.rmdir()
            except OSError:
                pass


class Hearing(QObject):
    """Asks the listening process what was said in an utterance."""

    heard = Signal(int, object)  # the request's number and a speaking.Heard
    failed = Signal(int, str)
    ready = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc: QProcess | None = None
        self._buf = b""
        self._next = 0
        self.asked: dict[int, dict] = {}  # requests not yet answered
        self.files: dict[int, str] = {}  # the recording each answered request was saved to
        self.unlogged: dict[int, tuple[dict, dict]] = {}  # answers asked to wait to be logged (`log_answer`)
        self.is_ready = False
        try:
            prune()
        except OSError:
            log.exception("could not prune old recordings")

    @staticmethod
    def available() -> bool:
        """Whether spoken words can be judged: the speech model is on this machine."""
        return listen.model_cached() and VENV_PYTHON.exists()

    def _ensure_proc(self) -> QProcess:
        if self.proc is not None and self.proc.state() != QProcess.NotRunning:
            return self.proc
        p = QProcess(self)
        p.setProcessEnvironment(QProcessEnvironment.systemEnvironment())
        p.setWorkingDirectory(str(PROJECT))
        p.setProgram(str(VENV_PYTHON))
        p.setArguments(["-I", "-m", "chinese_daily.listen", "--serve"])
        p.readyReadStandardOutput.connect(self._read)
        p.readyReadStandardError.connect(lambda: log.debug(bytes(p.readAllStandardError()).decode(errors="replace")))
        p.finished.connect(self._finished)
        p.start()
        self.proc, self._buf, self.is_ready = p, b"", False
        return p

    def warm(self) -> None:
        """Load the speech model now, so that the first word said isn't kept waiting for it."""
        if self.available():
            self._ensure_proc().write(b'{"warm": true}\n')

    def ask(self, samples: np.ndarray, pinyin: str, word_id: str = "", same_as: int | None = None,
            log: bool = True) -> int:
        """Send an utterance to be judged as the word with this pinyin; returns the request's
        number, which comes back with `heard` or `failed`. `same_as`: an earlier request whose
        utterance this is too, judged as another word (its recording is not saved again). `log`:
        whether to log the answer as it comes, or keep it for `log_answer`, so that an utterance
        judged as several words is logged only as the word it is taken as (speech.jsonl gives
        what was meant to be said, for the sounds course and tools/train_tones.py)."""
        self._next += 1
        n = self._next
        now = datetime.now()
        earlier = self.asked.get(same_as, {}).get("wav") or self.files.get(same_as)
        if earlier:
            path = Path(earlier)
        else:
            path = SPEECH_DIR / now.strftime("%Y-%m-%d") / f"{now.strftime('%H%M%S')}-{n:04d}-{word_id or 'word'}.wav"
            save_wav(path, samples)
        self.asked[n] = {"at": now.isoformat(timespec="seconds"), "word": word_id, "pinyin": pinyin,
                         "wav": str(path), "sent": time.monotonic(), "log": log}
        self._ensure_proc().write((json.dumps({"id": n, "wav": str(path), "pinyin": pinyin}) + "\n").encode())
        return n

    def _read(self) -> None:
        self._buf += bytes(self.proc.readAllStandardOutput())
        *lines, self._buf = self._buf.split(b"\n")
        for line in lines:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("ready"):
                self.is_ready = True
                self.ready.emit()
                continue
            n = msg.get("id")
            req = self.asked.pop(n, None)
            if req is None:
                continue
            self.files[n] = req["wav"]
            if "heard" in msg:
                heard = speaking.Heard.from_json(msg["heard"])
                if req.get("log", True):
                    self._log(req, msg["heard"])
                else:
                    self.unlogged[n] = (req, msg["heard"])
                self.heard.emit(n, heard)
            else:
                log.warning("listening failed for %s: %s", req["pinyin"], msg.get("error"))
                self.failed.emit(n, str(msg.get("error")))

    def log_answer(self, n: int, others: list[int] = ()) -> None:
        """Log the answer to request `n`, asked not to be logged yet, and forget the `others`' answers
        (the same utterance judged as other words)."""
        entry = self.unlogged.pop(n, None)
        if entry is not None:
            self._log(*entry)
        for k in others:
            self.unlogged.pop(k, None)

    def _log(self, req: dict, heard: dict) -> None:
        entry = {k: req[k] for k in ("at", "word", "pinyin", "wav")}
        entry["ms"] = round((time.monotonic() - req["sent"]) * 1000)
        entry["heard"] = heard
        try:
            with SPEECH_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            log.exception("could not write %s", SPEECH_LOG)

    def _finished(self) -> None:
        """The process has gone (idle for a while, or crashed): what was asked gets no answer."""
        self.is_ready = False
        for n in list(self.asked):
            self.asked.pop(n)
            self.failed.emit(n, "the listening process stopped")

    def shutdown(self) -> None:
        if self.proc is not None and self.proc.state() != QProcess.NotRunning:
            self.proc.finished.disconnect(self._finished)
            self.proc.closeWriteChannel()
            if not self.proc.waitForFinished(3000):
                self.proc.kill()
