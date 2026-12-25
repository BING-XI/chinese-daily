"""Whole-character handwriting recognition using PaddleOCR PP-OCRv5 (ONNX).

Renders freehand strokes from drawing.py and classifies the character with onnxruntime to catch
miswritten look-alikes and forgive messy but legible drawings. See docs/writing.md."""

from __future__ import annotations

import atexit
import logging
import threading
import weakref
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .paths import PROJECT

log = logging.getLogger("recognise")

NAME = "PP-OCRv5_server_rec"
LEAST = 0.02  # a character found less likely than this is taken as read as another
SURE = 0.9  # and one found this likely or more as read right
SIZE, MARGIN, WIDTH = 96, 12, 3  # the drawing's picture: its side, the room round the box, the line, in pixels
HEIGHT = 48  # the model reads lines this many pixels high,
LINE = 320  # and at least this wide


def model_path() -> Path:
    """Path to the bundled PP-OCRv5 ONNX model produced by tools/make_reader.py in data/paddleocr/."""
    return PROJECT / "data" / "paddleocr" / f"{NAME}.onnx"


@dataclass(frozen=True)
class Reading:
    asked: str  # the character asked for
    own: float  # how likely the model found it
    likeliest: tuple[tuple[str, float], ...]  # the likeliest characters, most likely first

    @property
    def misread(self) -> bool:
        return self.own < LEAST

    @property
    def read_right(self) -> bool:
        return self.own >= SURE

    @property
    def read_as(self) -> str:
        """The character the drawing reads as."""
        return self.likeliest[0][0] if self.likeliest else ""


def render(strokes: list[list[tuple[float, float]]]) -> np.ndarray:
    """The strokes (points in the 1024-unit box) as a grey picture HEIGHT pixels square, black on
    white, the box filling it but for a margin, so that the drawing keeps its size and place in it."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

    img = QImage(SIZE, SIZE, QImage.Format_Grayscale8)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("black"), WIDTH, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    scale = (SIZE - 2 * MARGIN) / 1024
    for stroke in strokes:
        if not stroke:
            continue
        points = [QPointF(MARGIN + x * scale, MARGIN + y * scale) for x, y in stroke]
        path = QPainterPath(points[0])
        for q in points[1:] or points:
            path.lineTo(q)
        p.drawPath(path)
    p.end()
    small = img.scaled(HEIGHT, HEIGHT, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    row = small.bytesPerLine()
    data = np.frombuffer(small.constBits(), dtype=np.uint8, count=row * HEIGHT).reshape(HEIGHT, row)
    return data[:, :HEIGHT].astype(np.float32)


_readers: weakref.WeakSet["Reader"] = weakref.WeakSet()


def _shutdown_readers() -> None:
    for reader in list(_readers):
        reader.close()


atexit.register(_shutdown_readers)


class Reader:
    """The model, loaded on first use or by `warm`; unavailable (None from `read`) if its files or
    onnxruntime are missing."""

    def __init__(self, path: Path | None = None):
        self.path = path if path is not None else model_path()
        self._session = None
        self._chars: list[str] = []
        self._index: dict[str, int] = {}
        self._chinese = None
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._loading = False
        self._thread: threading.Thread | None = None
        self._closing = False
        self._failed = False
        _readers.add(self)

    def available(self) -> bool:
        return (not self._failed and self.path is not None and self.path.exists()
                and self.path.with_suffix(".chars.txt").exists())

    def warm(self) -> None:
        """Load the model in the background, so that the first reading doesn't wait for it."""
        with self._state_lock:
            if self._closing or self._loading or self._session is not None or not self.available():
                return
            self._loading = True
            thread = threading.Thread(target=self._load_bg, daemon=True)
            self._thread = thread
        thread.start()

    def _load_bg(self) -> None:
        try:
            self._load()
        finally:
            with self._state_lock:
                self._loading = False
                self._thread = None

    def close(self, timeout: float = 5.0) -> None:
        """Stop warming and wait briefly for any background ORT load to finish before shutdown."""
        with self._state_lock:
            self._closing = True
            thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)

    def _load(self) -> bool:
        with self._lock:
            if self._session is not None:
                return True
            if self._closing or not self.available():
                return False
            try:
                import onnxruntime

                listed = self.path.with_suffix(".chars.txt").read_text(encoding="utf-8").split("\n")[:-1]
                chars = ["", *listed, " "]  # the CTC blank first, a space last (as PaddleOCR decodes)
                index = {c: i for i, c in enumerate(chars) if c}
                chinese = np.array([len(c) == 1 and ("一" <= c <= "鿿" or "㐀" <= c <= "䶿")
                                    for c in chars])
                session = onnxruntime.InferenceSession(str(self.path), providers=["CPUExecutionProvider"])
                out_shape = session.get_outputs()[0].shape if session.get_outputs() else ()
                out_dim = out_shape[-1] if out_shape else None
                if isinstance(out_dim, int) and out_dim != len(chars):
                    raise ValueError(f"character list has {len(chars)} entries, model outputs {out_dim}")
                self._chars = chars
                self._index = index
                self._chinese = chinese
                self._session = session
            except Exception:
                log.exception("could not load %s", self.path)
                self._failed = True
                return False
            return True

    def read(self, strokes: list[list[tuple[float, float]]], asked: str, most: int = 5) -> Reading | None:
        """How likely the drawing is the character asked for, and the likeliest characters."""
        if not strokes or not self._load() or asked not in self._index:
            return None
        grey = render(strokes) / 255
        if not np.any(grey < 250 / 255):  # empty or off-canvas drawing
            return None
        line = np.zeros((1, 3, HEIGHT, LINE), dtype=np.float32)  # padded as PaddleOCR pads a line
        line[0, :, :, :HEIGHT] = (grey - 0.5) / 0.5
        try:
            steps = self._session.run(None, {self._session.get_inputs()[0].name: line})[0][0]
        except Exception:
            log.exception("could not read %s", asked)
            return None
        if steps.shape[-1] != len(self._chars):
            return None
        held = (steps * self._chinese).sum(axis=0)
        total = float(held.sum())
        if total < 1e-3:
            return None
        likely = held / total
        best = np.argsort(-likely)[:most]
        own = float(likely[self._index[asked]])
        return Reading(asked, own, tuple((self._chars[i], float(likely[i])) for i in best))


_shared: Reader | None = None


def shared() -> Reader:
    """The reader the app's pads use."""
    global _shared
    if _shared is None:
        _shared = Reader()
    return _shared
