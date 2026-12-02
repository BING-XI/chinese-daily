"""Playing clips, and talking to the speech process (python -m chinese_daily.tts --serve)."""

from __future__ import annotations

import json
import logging
import os

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer

from .paths import PROJECT, VENV_PYTHON
from .tts import REPO_ID, audio_path

log = logging.getLogger(__name__)

SEQUENCE_PAUSE_MS = 350  # silence between the clips of a sequence


def output_name(device) -> str:
    """A sound output's system name (the PipeWire sink), which stays the same between runs."""
    return bytes(device.id()).decode(errors="replace")


def outputs() -> list[tuple[str, str]]:
    """(system name, description) of each sound output."""
    return [(output_name(d), d.description()) for d in QMediaDevices.audioOutputs()]


def _model_cached() -> bool:
    home = os.environ.get("HF_HOME")
    return bool(home) and os.path.isdir(
        os.path.join(home, "hub", "models--" + REPO_ID.replace("/", "--"))
    )


class Speech(QObject):
    """Plays clips; asks the speech process for missing ones and plays them when they arrive."""

    ready = Signal(str, str)  # kind, ref

    def __init__(self, voice: str, parent=None):
        super().__init__(parent)
        self.voice = voice
        self.output = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.output)
        self.proc: QProcess | None = None
        self.waiting_to_play: tuple[str, str] | None = None
        self.sequence: list[tuple[str, str]] = []  # clips still to play after this one
        self.player.mediaStatusChanged.connect(self._status)
        self.pause = QTimer(self, singleShot=True, interval=SEQUENCE_PAUSE_MS, timeout=self._play_next)
        self.failed: set[tuple[str, str]] = set()
        self._buf = b""

    def configure(self, volume: int, output: str = "") -> None:
        """Volume in per cent, and the sound output by its system name ("" for the default)."""
        self.output.setVolume(max(0, min(100, volume)) / 100)
        device = next((d for d in QMediaDevices.audioOutputs() if output_name(d) == output), None)
        self.output.setDevice(device or QMediaDevices.defaultAudioOutput())

    def set_voice(self, voice: str) -> None:
        """Switch voices; the speech process restarts with the new one when next needed."""
        if voice != self.voice:
            self.shutdown()
            self.proc = None
            self.failed.clear()
            self.voice = voice

    def path(self, kind: str, ref) -> str:
        """The clip's file; for the kind "file", `ref` is the file itself (a recording)."""
        return str(ref) if kind == "file" else str(audio_path(kind, ref, self.voice))

    def has(self, kind: str, ref) -> bool:
        return os.path.exists(self.path(kind, ref))

    def play(self, kind: str, ref) -> bool:
        self.sequence = []
        self.pause.stop()
        return self._play(kind, ref)

    def play_all(self, items: list[tuple[str, str]]) -> None:
        """Play clips one after another."""
        if not items:
            return
        first, *self.sequence = [(kind, str(ref)) for kind, ref in items]
        self.pause.stop()
        for kind, ref in self.sequence:
            self.request(kind, ref, urgent=True)
        self._play(*first)

    def play_files(self, files: list[str]) -> None:
        """Play sound files one after another (the recordings of a speaking test)."""
        self.play_all([("file", f) for f in files if os.path.exists(f)])

    def _status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia and self.sequence:
            self.pause.start()

    def _play_next(self) -> None:
        if self.sequence:
            self._play(*self.sequence.pop(0))

    def _play(self, kind: str, ref) -> bool:
        ref = str(ref)
        if (kind, ref) in self.failed and self.sequence:
            self._play_next()
            return False
        if self.has(kind, ref):
            self.waiting_to_play = None
            self.player.stop()
            self.player.setSource(QUrl.fromLocalFile(self.path(kind, ref)))
            self.player.play()
            return True
        self.waiting_to_play = (kind, ref)
        self.request(kind, ref, urgent=True)
        return False

    def stop(self) -> None:
        self.waiting_to_play = None
        self.sequence = []
        self.pause.stop()
        self.player.stop()

    # ------------------------------------------------------------ speech process
    def _ensure_proc(self) -> QProcess:
        if self.proc and self.proc.state() != QProcess.NotRunning:
            return self.proc
        p = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        if _model_cached():
            env.insert("HF_HUB_OFFLINE", "1")  # no network check on every start
        p.setProcessEnvironment(env)
        p.setWorkingDirectory(str(PROJECT))
        p.setProgram(str(VENV_PYTHON))
        p.setArguments(["-I", "-m", "chinese_daily.tts", "--serve", "--voice", self.voice])
        p.readyReadStandardOutput.connect(self._read)
        p.readyReadStandardError.connect(lambda: log.debug(bytes(p.readAllStandardError()).decode(errors="replace")))
        p.start()
        self.proc = p
        self._buf = b""
        return p

    def request(self, kind: str, ref, urgent: bool = False) -> None:
        ref = str(ref)
        if self.has(kind, ref) or (kind, ref) in self.failed:
            return
        p = self._ensure_proc()
        p.write((json.dumps({"kind": kind, "ref": ref, "urgent": urgent}) + "\n").encode())

    def prefetch(self, items: list[tuple[str, str]]) -> None:
        for kind, ref in items:
            self.request(kind, ref)

    def _read(self) -> None:
        self._buf += bytes(self.proc.readAllStandardOutput())
        *lines, self._buf = self._buf.split(b"\n")
        for line in lines:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if "done" in msg:
                kind, ref = msg["done"].split("/", 1)
                self.ready.emit(kind, ref)
                if self.waiting_to_play == (kind, ref):
                    self._play(kind, ref)
            elif "error" in msg:
                kind, ref = msg["error"].split("/", 1)
                self.failed.add((kind, ref))
                log.warning("speech failed for %s: %s", msg["error"], msg.get("message"))
                if self.waiting_to_play == (kind, ref):
                    self.waiting_to_play = None
                    self._play_next()

    def shutdown(self) -> None:
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.proc.closeWriteChannel()
            if not self.proc.waitForFinished(3000):
                self.proc.kill()
