"""Microphone capture, utterance segmentation, and client for the speech-judging worker.

`Utterances` detects speech against room noise, `Microphone` captures PipeWire audio, and `Hearing`
saves WAV clips under data/speech/, logs judgements to data/speech.jsonl, and talks to
`python -m chinese_daily.listen --serve`. See docs/speaking.md and docs/speech-models.md."""

from __future__ import annotations

import json
import logging
import math
import os
import time
import wave
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSource, QMediaDevices

from . import listen, speaking
from .paths import DATA, PROJECT, VENV_PYTHON

log = logging.getLogger(__name__)

RATE = 16000
BLOCK = 160  # samples: 10 ms
START_BLOCKS = 3  # loud blocks in a row that start an utterance
HANG_S = 0.6  # quiet that ends one
PRE_ROLL_S = 0.3
TAIL_S = 0.25
MIN_SPEECH_S = 0.08
MAX_S = 4.0  # sound that goes on this long is no word
SETTLE_S = 0.15  # initial room calibration on a fresh stream before anything can be said
ROOM_WINDOW_S = 1.0  # rolling ambient history window for noise-floor estimation
ROOM_PCT = 55  # ambient percentile: tracks steady video/noise, ignores brief bumps or soft retries
LOUDER = 2.6  # speech is at least this many times louder than the room
QUIETER = 1.6  # and has ended when the level is back under this many times the room's
FLOOR = 0.0008  # the least the room's level is taken to be (full scale is 1)
HP_ALPHA = 0.96  # ~104 Hz 1st-order high-pass for detection only (cuts DC & desk thumps)
SPEECH_DIR = DATA / "speech"
SPEECH_LOG = DATA / "speech.jsonl"
KEEP_DAYS = 30
HEAR_TIMEOUT = 45  # seconds to wait for a judgment once the speech model is loaded
WARM_TIMEOUT = 120  # seconds to wait while the speech model is first loading
MAX_FILES = 200  # maximum recent request->wav entries kept in memory


def _meter_level(rms: float) -> float:
    """Map block RMS to a 0..1 meter reading that stays responsive on quiet dynamic mics."""
    return min(1.0, math.log1p(max(0.0, rms) * 120.0) / math.log1p(120.0 * 0.12))


def input_name(device) -> str:
    """A sound input's system name (the PipeWire source), which stays the same between runs."""
    return bytes(device.id()).decode(errors="replace")


def inputs() -> list[tuple[str, str]]:
    """(system name, description) of each sound input."""
    return [(input_name(d), d.description()) for d in QMediaDevices.audioInputs()]


def connected() -> bool:
    return bool(QMediaDevices.audioInputs())


def active_description(configured: str = "") -> tuple[str, bool]:
    """Human-readable name of the active microphone and whether an input device is connected."""
    devs = QMediaDevices.audioInputs()
    if not devs:
        return "No microphone", False
    if configured:
        for d in devs:
            if input_name(d) == configured:
                return d.description() or configured, True
        return f"{configured} (disconnected)", False
    default = QMediaDevices.defaultAudioInput()
    if default.isNull():
        return devs[0].description() or "Default", True
    return f"Default: {default.description()}", True


class Utterances:
    """Cuts a stream of samples (floats from -1 to 1 at RATE) into utterances."""

    def __init__(self):
        self.room = 0.0  # how loud the room is; 0 until it has been listened to
        self._room_hist: deque[float] = deque(maxlen=int(ROOM_WINDOW_S * RATE / BLOCK))
        self.reset()

    def reset(self) -> None:
        """Start afresh, for another page. When the room level is already known from earlier in the
        session, keep listening immediately without a deaf settling window."""
        self.rest = np.zeros(0)  # samples not yet making a whole block
        self.blocks: list[np.ndarray] = []  # the current utterance, or the last PRE_ROLL_S while quiet
        self.before = self.room  # the room as it was known before this page
        if self.before > 0:
            self.room = max(FLOOR, self.before)
            self.settling: list[float] | None = None
            if not self._room_hist:
                self._room_hist.extend([self.room] * 20)
        else:
            self._room_hist.clear()
            self.settling = []
        self.speaking = False
        self.loud_run = 0
        self.loud = 0  # loud blocks in the current utterance
        self.quiet = 0  # quiet blocks since the last loud one
        self.level = 0.0  # the last block's high-passed level
        self.peak_level = 0.0  # loudest block level in the most recent feed() call
        self._hp_x = 0.0
        self._hp_y = 0.0

    def _hp_level(self, block: np.ndarray) -> float:
        """RMS of `block` after a 1st-order ~104 Hz high-pass (cuts DC and low desk thumps)."""
        dx = np.empty_like(block)
        dx[0] = block[0] - self._hp_x
        dx[1:] = block[1:] - block[:-1]
        self._hp_x = float(block[-1])
        y = np.empty_like(block)
        prev = self._hp_y
        a = HP_ALPHA
        for i in range(len(block)):
            prev = a * (prev + dx[i])
            y[i] = prev
        self._hp_y = prev
        return float(np.sqrt(np.mean(y * y)))

    def feed(self, samples: np.ndarray) -> list[np.ndarray]:
        """Take more samples; returns the utterances that have ended with them."""
        data = np.concatenate([self.rest, np.asarray(samples, dtype=np.float64)])
        whole = len(data) // BLOCK * BLOCK
        self.rest = data[whole:]
        self.peak_level = 0.0
        out = []
        for i in range(0, whole, BLOCK):
            done = self._block(data[i: i + BLOCK])
            if self.level > self.peak_level:
                self.peak_level = self.level
            if done is not None:
                out.append(done)
        return out

    def _follow(self, level: float) -> None:
        """Update the room's ambient level from a rolling percentile of non-speaking blocks."""
        self._room_hist.append(level)
        self.room = max(FLOOR, float(np.percentile(self._room_hist, ROOM_PCT)))

    def _block(self, block: np.ndarray) -> np.ndarray | None:
        level = self._hp_level(block)
        self.level = level
        self.blocks.append(block)
        if self.settling is not None:  # initial room calibration on a fresh stream
            self.settling.append(level)
            del self.blocks[:-int(PRE_ROLL_S * RATE / BLOCK)]
            if len(self.settling) * BLOCK >= SETTLE_S * RATE:
                self._room_hist.clear()
                self._room_hist.extend(self.settling)
                self.room = max(FLOOR, float(np.percentile(self._room_hist, 50)))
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
            self._room_hist.clear()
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
        """End an utterance that is still going, if there is one, and clear the pre-roll tail."""
        if not self.speaking:
            return None
        done = self._end()
        self.blocks = []
        return done


def _decode_pcm(raw: bytes, fmt: QAudioFormat) -> tuple[np.ndarray, bytes]:
    """Decode raw PCM bytes in `fmt` to mono float64 samples at RATE, returning (samples, remainder)."""
    sf = fmt.sampleFormat()
    channels = max(1, fmt.channelCount())
    rate = fmt.sampleRate() or RATE
    if sf == QAudioFormat.SampleFormat.Int16:
        width, dtype = 2, "<i2"
    elif sf == QAudioFormat.SampleFormat.Int32:
        width, dtype = 4, "<i4"
    elif sf == QAudioFormat.SampleFormat.Float:
        width, dtype = 4, "<f4"
    elif sf == QAudioFormat.SampleFormat.UInt8:
        width, dtype = 1, "u1"
    else:
        return np.zeros(0, dtype=np.float64), b""
    frame_bytes = width * channels
    whole = (len(raw) // frame_bytes) * frame_bytes
    if whole == 0:
        return np.zeros(0, dtype=np.float64), raw
    arr = np.frombuffer(raw[:whole], dtype=dtype).astype(np.float64)
    if sf == QAudioFormat.SampleFormat.Int16:
        arr /= 32768.0
    elif sf == QAudioFormat.SampleFormat.Int32:
        arr /= 2147483648.0
    elif sf == QAudioFormat.SampleFormat.UInt8:
        arr = (arr - 128.0) / 128.0
    if channels > 1:
        arr = arr.reshape(-1, channels).mean(axis=1)
    if rate != RATE:
        arr = listen.resample(arr, rate, RATE)
    return arr, raw[whole:]


class Microphone(QObject):
    """Records from a sound input while `listening` and emits each utterance."""

    utterance = Signal(object)  # the samples, a numpy array of floats at RATE
    level = Signal(float, bool)  # the sound level from 0 to 1, and whether speech is going on

    def __init__(self, device: str = "", parent=None):
        super().__init__(parent)
        self.device = device  # a sound input by its system name; "" for the system default
        self.source: QAudioSource | None = None
        self.io = None
        self._fmt: QAudioFormat | None = None
        self._remainder = b""
        self.cutter = Utterances()

    def configure(self, device: str) -> None:
        if device != self.device:
            was = self.listening
            self.stop()
            self.cutter.room = 0.0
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
        if not device.isFormatSupported(fmt):
            fmt = device.preferredFormat()
            if not fmt.isValid():
                return False
        self.cutter.reset()
        self._remainder = b""
        self._fmt = fmt
        self.source = QAudioSource(device, fmt, self)
        self.source.stateChanged.connect(self._on_source_state)
        self.io = self.source.start()
        if self.io is None:
            self.source.deleteLater()
            self.source = None
            self._fmt = None
            return False
        self.io.readyRead.connect(self._read)
        return True

    def _on_source_state(self, state) -> None:
        if self.source is not None and state == QAudio.State.StoppedState:
            err = self.source.error()
            if err != QAudio.Error.NoError:
                log.warning("microphone stopped with audio error: %s", err)

    def stop(self) -> None:
        if self.source is not None:
            if self.io is not None:
                try:
                    self.io.readyRead.disconnect(self._read)
                except RuntimeError:
                    pass
            try:
                self.source.stateChanged.disconnect(self._on_source_state)
            except RuntimeError:
                pass
            self.source.stop()
            self.source.deleteLater()
            self.source, self.io = None, None
        self._fmt = None
        self._remainder = b""
        self.cutter.reset()

    def flush(self) -> None:
        """Take what is being said now as an utterance, without waiting for the pause after it."""
        done = self.cutter.flush()
        if done is not None:
            self.utterance.emit(done)

    def _read(self) -> None:
        if self.io is None or self._fmt is None:
            return
        raw = self._remainder + bytes(self.io.readAll())
        samples, self._remainder = _decode_pcm(raw, self._fmt)
        if not len(samples):
            return
        for done in self.cutter.feed(samples):
            self.utterance.emit(done)
        self.level.emit(_meter_level(self.cutter.peak_level), self.cutter.speaking)


def save_wav(path: Path, samples: np.ndarray, rate: int = RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    tmp = path.with_name(f".{path.stem}.{os.getpid()}.tmp.wav")
    try:
        with wave.open(str(tmp), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(rate)
            f.writeframes(pcm.tobytes())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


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
        self.timer = QTimer(self, interval=1000, timeout=self._check_timeouts)
        try:
            prune()
        except OSError:
            log.exception("could not prune old recordings")

    @staticmethod
    def available() -> bool:
        """Whether spoken words can be judged: the speech model is on this machine."""
        return listen.model_cached() and VENV_PYTHON.exists()

    def _detach_proc(self, p: QProcess) -> None:
        for sig, slot in ((p.readyReadStandardOutput, self._read),
                          (p.readyReadStandardError, self._read_errors),
                          (p.errorOccurred, self._error),
                          (p.finished, self._finished)):
            try:
                sig.disconnect(slot)
            except RuntimeError:
                pass

    def _ensure_proc(self) -> QProcess | None:
        if self.proc is not None:
            if self.proc.state() != QProcess.NotRunning:
                return self.proc
            self._detach_proc(self.proc)
            self.proc.deleteLater()
            self.proc = None
        if not VENV_PYTHON.exists():
            log.warning("listening process python missing: %s", VENV_PYTHON)
            return None
        p = QProcess(self)
        p.setProcessEnvironment(QProcessEnvironment.systemEnvironment())
        p.setWorkingDirectory(str(PROJECT))
        p.setProgram(str(VENV_PYTHON))
        p.setArguments(["-I", "-m", "chinese_daily.listen", "--serve"])
        p.readyReadStandardOutput.connect(self._read)
        p.readyReadStandardError.connect(self._read_errors)
        p.errorOccurred.connect(self._error)
        p.finished.connect(self._finished)
        p.start()
        self.proc, self._buf, self.is_ready = p, b"", False
        self._stderr_tail = ""
        return p

    def _read_errors(self) -> None:
        if self.proc is None:
            return
        text = bytes(self.proc.readAllStandardError()).decode(errors="replace")
        if text:
            self._stderr_tail = (getattr(self, "_stderr_tail", "") + text)[-2048:]
            log.debug(text)

    def warm(self) -> None:
        """Load the speech model now, so that the first word said isn't kept waiting for it."""
        if self.available():
            p = self._ensure_proc()
            if p is not None:
                p.write(b'{"warm": true}\n')

    def reset(self) -> None:
        """Forget any unlogged pending answers (e.g. when leaving a page)."""
        self.unlogged.clear()

    def ask(self, samples: np.ndarray, pinyin: str, word_id: str = "", same_as: int | None = None,
            log: bool = True, hanzi: str = "", source: str = "test") -> int:
        """Send an utterance to be judged as the word with this pinyin; returns the request's
        number, which comes back with `heard` or `failed`. `same_as`: an earlier request whose
        utterance this is too, judged as another word (its recording is not saved again). `log`:
        whether to log the answer as it comes, or keep it for `log_answer`, so that an utterance
        judged as several words or retried in a test is logged cleanly (speech.jsonl gives
        what was meant to be said, for the sounds course and tools/train_tones.py)."""
        self._next += 1
        n = self._next
        now = datetime.now().astimezone()
        earlier = self.asked.get(same_as, {}).get("wav") or self.files.get(same_as)
        if earlier:
            path = Path(earlier)
        else:
            path = SPEECH_DIR / now.strftime("%Y-%m-%d") / f"{now.strftime('%H%M%S')}-{n:04d}-{word_id or 'word'}.wav"
            try:
                save_wav(path, samples)
            except OSError as e:
                globals()["log"].exception("could not save %s", path)
                QTimer.singleShot(0, lambda n=n, msg=str(e): self.failed.emit(n, f"could not save recording: {msg}"))
                return n
        p = self._ensure_proc()
        if p is None:
            QTimer.singleShot(0, lambda n=n: self.failed.emit(n, "the listening process is unavailable"))
            return n
        self.asked[n] = {"at": now.isoformat(timespec="seconds"), "word": word_id, "pinyin": pinyin,
                         "hanzi": hanzi, "wav": str(path), "sent": time.monotonic(), "log": log,
                         "source": source, "shared": bool(earlier)}
        p.write((json.dumps({"id": n, "wav": str(path), "pinyin": pinyin, "hanzi": hanzi}) + "\n").encode())
        self.timer.start()
        return n

    def _read(self) -> None:
        if self.proc is None:
            return
        self._buf += bytes(self.proc.readAllStandardOutput())
        *lines, self._buf = self._buf.split(b"\n")
        for line in lines:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            if msg.get("ready"):
                self.is_ready = True
                self.ready.emit()
                continue
            n = msg.get("id")
            req = self.asked.pop(n, None)
            if req is None:
                continue
            req["ms"] = round((time.monotonic() - req["sent"]) * 1000)
            self.files[n] = req["wav"]
            while len(self.files) > MAX_FILES:
                self.files.pop(next(iter(self.files)))
            if "heard" in msg:
                heard = speaking.Heard.from_json(msg["heard"])
                if not heard.found:
                    # Do not log ambient noise / unrecognised clips; remove unshared temp WAVs.
                    wav = req["wav"]
                    in_use = req.get("shared") or any(r.get("wav") == wav for r in self.asked.values())
                    if not in_use:
                        try:
                            Path(wav).unlink(missing_ok=True)
                        except OSError:
                            pass
                elif req.get("log", True):
                    self._log(req, msg["heard"])
                else:
                    self.unlogged[n] = (req, msg["heard"])
                self.heard.emit(n, heard)
            else:
                log.warning("listening failed for %s: %s", req["pinyin"], msg.get("error"))
                self.failed.emit(n, str(msg.get("error")))
        if not self.asked:
            self.timer.stop()

    def log_answer(self, n: int, others: list[int] = (), accepted: bool = False) -> None:
        """Log the answer to request `n`, asked not to be logged yet, and forget the `others`' answers
        (the same utterance judged as other words)."""
        entry = self.unlogged.pop(n, None)
        if entry is not None:
            self._log(*entry, accepted=accepted)
        for k in others:
            self.unlogged.pop(k, None)

    def _log(self, req: dict, heard: dict, *, accepted: bool = False) -> None:
        if not heard.get("found"):
            return
        entry = {k: req[k] for k in ("at", "word", "pinyin", "wav")}
        entry["source"] = req.get("source", "test")
        if accepted:
            entry["accepted"] = True
        entry["ms"] = req.get("ms", round((time.monotonic() - req["sent"]) * 1000))
        entry["heard"] = heard
        try:
            with SPEECH_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            log.exception("could not write %s", SPEECH_LOG)

    def _check_timeouts(self) -> None:
        now = time.monotonic()
        limit = HEAR_TIMEOUT if self.is_ready else WARM_TIMEOUT
        for n, req in list(self.asked.items()):
            if now - req["sent"] > limit:
                self.asked.pop(n, None)
                self.failed.emit(n, f"no reply from the listening process in {limit} s")
        if not self.asked:
            self.timer.stop()

    def _error(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.is_ready = False
            for n in list(self.asked):
                self.asked.pop(n, None)
                self.failed.emit(n, "the listening process could not start")
            self.timer.stop()

    def _finished(self, exit_code: int = 0, _exit_status=None) -> None:
        """The process has gone (idle for a while, or crashed): what was asked gets no answer."""
        if exit_code != 0 and getattr(self, "_stderr_tail", ""):
            log.warning("listening process exited (%s): %s", exit_code, self._stderr_tail[-1200:].strip())
        self.is_ready = False
        for n in list(self.asked):
            self.asked.pop(n, None)
            self.failed.emit(n, "the listening process stopped")
        self.timer.stop()

    def shutdown(self) -> None:
        self.timer.stop()
        if self.proc is not None:
            p = self.proc
            self.proc = None
            self._detach_proc(p)
            if p.state() != QProcess.NotRunning:
                p.closeWriteChannel()
                if not p.waitForFinished(3000):
                    p.kill()
                    p.waitForFinished(1000)
            p.deleteLater()
