"""Playing clips, and talking to the speech process (python -m chinese_daily.tts --serve)."""

from __future__ import annotations

import json
import logging
import os

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer

from . import hearing
from .paths import PROJECT, VENV_PYTHON, model_cached
from .tts import REPO_ID, audio_path

log = logging.getLogger(__name__)

SEQUENCE_PAUSE_MS = 350  # silence between the clips of a sequence


def output_name(device) -> str:
    """A sound output's system name (the PipeWire sink), which stays the same between runs."""
    return bytes(device.id()).decode(errors="replace")


def outputs() -> list[tuple[str, str]]:
    """(system name, description) of each sound output."""
    return [(output_name(d), d.description()) for d in QMediaDevices.audioOutputs()]


def active_output_description(configured: str = "") -> str:
    """Human-readable name of the active audio output device."""
    devs = QMediaDevices.audioOutputs()
    if not devs:
        return "No audio output"
    if configured:
        for d in devs:
            if output_name(d) == configured:
                return d.description() or configured
        return f"{configured} (disconnected)"
    default = QMediaDevices.defaultAudioOutput()
    if default.isNull():
        return devs[0].description() or "Default"
    return f"Default: {default.description()}"


def _model_cached() -> bool:
    return model_cached(REPO_ID)


class Speech(QObject):
    """Plays clips; asks the speech process for missing ones and plays them when they arrive."""

    ready = Signal(str, str)  # kind, ref
    finished = Signal()  # emitted when playback (or a queued sequence) finishes or cannot play

    def __init__(self, voice: str, parent=None, accent: str = "human"):
        super().__init__(parent)
        self.voice = voice
        self.accent = accent
        self._output_name = ""
        self.output = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.output)
        self._devices = QMediaDevices(self)
        self._devices.audioOutputsChanged.connect(self._on_outputs_changed)
        self.proc: QProcess | None = None
        self.waiting_to_play: tuple[str, str] | None = None
        self._waiting_prefer_verified: bool = True
        self.sequence: list[tuple[str, str]] = []  # clips still to play after this one
        self._sequence_human_only: bool = False
        self._word_cycle: dict[str, int] = {}  # next verified recording index per word_id
        self._tone_cycle: dict[str, int] = {}  # next verified recording index per tone example
        self.player.mediaStatusChanged.connect(self._status)
        self.player.errorOccurred.connect(self._player_error)
        self.pause = QTimer(self, singleShot=True, interval=SEQUENCE_PAUSE_MS, timeout=self._play_next)
        self.failed: set[tuple[str, str]] = set()
        self._buf = b""

    def configure(self, volume: int, output: str = "") -> None:
        """Volume in per cent, and the sound output by its system name ("" for the default)."""
        self._output_name = output
        self.output.setVolume(max(0, min(100, volume)) / 100)
        device = next((d for d in QMediaDevices.audioOutputs() if output_name(d) == output), None)
        self.output.setDevice(device or QMediaDevices.defaultAudioOutput())

    def _on_outputs_changed(self) -> None:
        if not self._output_name:
            self.output.setDevice(QMediaDevices.defaultAudioOutput())
        else:
            device = next((d for d in QMediaDevices.audioOutputs() if output_name(d) == self._output_name), None)
            if device is not None:
                self.output.setDevice(device)

    def set_voice(self, voice: str) -> None:
        """Switch voices; the speech process restarts with the new one when next needed."""
        if voice != self.voice:
            self.shutdown()
            self.failed.clear()
            self.voice = voice

    def set_accent(self, accent: str) -> None:
        """Switch preferred verified word-clip accent (`"northeastern"` or `""`)."""
        if accent != self.accent:
            self.accent = accent
            self._word_cycle.clear()

    def word_paths(self, ref: str, *, human_only: bool = False) -> list[str]:
        """Verified clip paths for a word in playback order (real human recordings only when `human_only`)."""
        return [str(c.path) for c in hearing.word_clips(str(ref), self.accent, human_only=human_only)]

    def human_tone_paths(self, ref: str) -> list[str]:
        """Real human clip paths for a tone example (`1`–`4`, mā/má/mǎ/mà)."""
        return [str(c.path) for c in hearing.tone_example_clips(str(ref), human_only=True)]

    def has_human(self, kind: str, ref) -> bool:
        """Whether at least one real human recording exists on disk for `(kind, ref)`."""
        if kind == "file":
            return os.path.exists(str(ref))
        if kind == "word":
            return bool(self.word_paths(str(ref), human_only=True))
        if kind == "tone":
            return bool(self.human_tone_paths(str(ref)))
        return False

    def path(self, kind: str, ref) -> str:
        """The clip's file; for the kind "file", `ref` is the file itself (a recording)."""
        if kind == "file":
            return str(ref)
        if kind == "word":
            verified = self.word_paths(str(ref))
            if verified:
                return verified[0]
        if kind == "tone":
            tones = self.human_tone_paths(str(ref))
            if tones:
                return tones[0]
        return str(audio_path(kind, ref, self.voice))

    def has(self, kind: str, ref) -> bool:
        return os.path.exists(self.path(kind, ref))

    def play(self, kind: str, ref, *, prefer_verified: bool = True, human_only: bool = False) -> bool:
        self.sequence = []
        self._sequence_human_only = False
        self.pause.stop()
        return self._play(kind, ref, prefer_verified=prefer_verified, human_only=human_only)

    def play_all(self, items: list[tuple[str, str]], *, human_only: bool = False) -> None:
        """Play clips one after another."""
        if not items:
            return
        first, *self.sequence = [(kind, str(ref)) for kind, ref in items]
        self._sequence_human_only = human_only
        self.pause.stop()
        if not human_only:
            for kind, ref in self.sequence:
                self.request(kind, ref, urgent=True)
        self._play(*first, human_only=human_only)

    def play_files(self, files: list[str]) -> None:
        """Play sound files one after another (the recordings of a speaking test)."""
        self.play_all([("file", f) for f in files if os.path.exists(f)])

    def _status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self.sequence:
                self.pause.start()
            else:
                self.finished.emit()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            log.warning("media player reported InvalidMedia")
            if self.sequence:
                self._play_next()
            else:
                self.finished.emit()

    def _player_error(self, error, error_string: str = "") -> None:
        if error == QMediaPlayer.Error.NoError:
            return
        log.warning("media player error (%s): %s", error, error_string)
        if self.sequence:
            self._play_next()
        else:
            self.finished.emit()

    def _play_next(self) -> None:
        if self.sequence:
            item = self.sequence.pop(0)
            if self._sequence_human_only:
                self._play(*item, human_only=True)
            else:
                self._play(*item)

    def _start_file(self, file_path: str) -> None:
        url = QUrl.fromLocalFile(file_path)
        self.player.stop()
        if self.player.source() == url:
            self.player.setSource(QUrl())
        self.player.setSource(url)
        self.player.play()

    def _play(self, kind: str, ref, *, prefer_verified: bool = True, human_only: bool = False) -> bool:
        ref = str(ref)
        if (kind, ref) in self.failed:
            self.waiting_to_play = None
            if self.sequence:
                self._play_next()
            else:
                self.finished.emit()
            return False
        if kind == "word" and (prefer_verified or human_only):
            verified = self.word_paths(ref, human_only=human_only)
            if verified:
                idx = self._word_cycle.get(ref, 0) % len(verified)
                self._word_cycle[ref] = idx + 1
                self.waiting_to_play = None
                self._start_file(verified[idx])
                return True
            if human_only:
                self.waiting_to_play = None
                if self.sequence:
                    self._play_next()
                else:
                    self.finished.emit()
                return False
        if kind == "tone" and (prefer_verified or human_only):
            tones = self.human_tone_paths(ref)
            if tones:
                idx = self._tone_cycle.get(ref, 0) % len(tones)
                self._tone_cycle[ref] = idx + 1
                self.waiting_to_play = None
                self._start_file(tones[idx])
                return True
            if human_only:
                self.waiting_to_play = None
                if self.sequence:
                    self._play_next()
                else:
                    self.finished.emit()
                return False
        if human_only and kind != "file":
            self.waiting_to_play = None
            if self.sequence:
                self._play_next()
            else:
                self.finished.emit()
            return False
        tts_path = str(ref) if kind == "file" else str(audio_path(kind, ref, self.voice))
        if os.path.exists(tts_path):
            self.waiting_to_play = None
            self._start_file(tts_path)
            return True
        if kind == "file":
            self.failed.add((kind, ref))
            self.waiting_to_play = None
            log.warning("missing audio file: %s", ref)
            if self.sequence:
                self._play_next()
            else:
                self.finished.emit()
            return False
        self.waiting_to_play = (kind, ref)
        self._waiting_prefer_verified = prefer_verified
        self.request(kind, ref, urgent=True, allow_verified=prefer_verified)
        return False

    def stop(self) -> None:
        self.waiting_to_play = None
        self.sequence = []
        self.pause.stop()
        self.player.stop()
        self.player.setSource(QUrl())

    # ------------------------------------------------------------ speech process
    def _detach_proc(self, p: QProcess) -> None:
        for sig, slot in ((p.readyReadStandardOutput, self._read),
                          (p.readyReadStandardError, self._read_errors),
                          (p.errorOccurred, self._proc_error),
                          (p.finished, self._proc_finished)):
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
            log.warning("speech process python missing: %s", VENV_PYTHON)
            return None
        p = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        if _model_cached():
            env.insert("HF_HUB_OFFLINE", "1")  # no network check on every start
        p.setProcessEnvironment(env)
        p.setWorkingDirectory(str(PROJECT))
        p.setProgram(str(VENV_PYTHON))
        p.setArguments(["-I", "-m", "chinese_daily.tts", "--serve", "--voice", self.voice])
        p.readyReadStandardOutput.connect(self._read)
        p.readyReadStandardError.connect(self._read_errors)
        p.errorOccurred.connect(self._proc_error)
        p.finished.connect(self._proc_finished)
        p.start()
        self.proc = p
        self._buf = b""
        self._stderr_tail = ""
        return p

    def _fail_pending(self, reason: str) -> None:
        if self.waiting_to_play is not None:
            item = self.waiting_to_play
            self.waiting_to_play = None
            log.warning("speech failed for %s/%s: %s", item[0], item[1], reason)
            if self.sequence:
                self._play_next()
            else:
                self.finished.emit()

    def _proc_error(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._fail_pending("speech process failed to start")

    def _proc_finished(self, exit_code: int = 0, _exit_status=None) -> None:
        if exit_code != 0 and getattr(self, "_stderr_tail", ""):
            log.warning("speech process exited (%s): %s", exit_code, self._stderr_tail[-1200:].strip())
        self._fail_pending(f"speech process stopped ({exit_code})")

    def _read_errors(self) -> None:
        if self.proc is None:
            return
        text = bytes(self.proc.readAllStandardError()).decode(errors="replace")
        if text:
            self._stderr_tail = (getattr(self, "_stderr_tail", "") + text)[-2048:]
            log.debug(text)

    def request(self, kind: str, ref, urgent: bool = False, *, allow_verified: bool = True,
                human_only: bool = False) -> None:
        ref = str(ref)
        if human_only or kind == "file" or (kind, ref) in self.failed:
            return
        if allow_verified and self.has(kind, ref):
            return
        if not allow_verified and os.path.exists(str(audio_path(kind, ref, self.voice))):
            return
        p = self._ensure_proc()
        if p is None:
            self._fail_pending("speech process unavailable")
            return
        p.write((json.dumps({"kind": kind, "ref": ref, "urgent": urgent}) + "\n").encode())

    def prefetch(self, items: list[tuple[str, str]]) -> None:
        for kind, ref in items:
            self.request(kind, ref)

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
            if "done" in msg:
                kind, ref = msg["done"].split("/", 1)
                self.ready.emit(kind, ref)
                if self.waiting_to_play == (kind, ref):
                    self._play(kind, ref, prefer_verified=self._waiting_prefer_verified)
            elif "error" in msg:
                kind, ref = msg["error"].split("/", 1)
                self.failed.add((kind, ref))
                log.warning("speech failed for %s: %s", msg["error"], msg.get("message"))
                if self.waiting_to_play == (kind, ref):
                    self.waiting_to_play = None
                    if self.sequence:
                        self._play_next()
                    else:
                        self.finished.emit()

    def shutdown(self) -> None:
        self.waiting_to_play = None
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
