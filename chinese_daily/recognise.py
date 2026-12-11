"""
Reading a character drawn whole on the pen display as a reader would (drawing.py), to catch one that
the stroke checker passes but that reads as another character: 末 drawn for 未, 已 for 己, or 不 with its
vertical through the top line, which reads as 木. Asked for on 2026-12-02.

The model is PaddleOCR's PP-OCRv5 server text recogniser (Apache-2.0, Baidu), which reads printed and
handwritten Chinese, converted to ONNX by tools/make_reader.py and run with onnxruntime. The strokes
are drawn as black lines on white, in the box as you drew them (`render`), and the model gives, for
each step along the image, how likely each of its characters is. Summed over the steps among Chinese
characters only (it also reads Latin letters and digits, and took one 了 for a 7), that is how likely
the drawing is each character (`Reading`). A character the model finds less than LEAST likely is
taken as read as another, and one it finds SURE likely or more as read right, so that a character
drawn whole that scores under the mark by its strokes, with no stroke wrong but messy ones
(strokes.Writing.messy), and that is read right counts as right, only untidy (drawing.py; their
request of 2026-12-10, and since 2026-12-11 only with no stroke outright wrong).

Measured on 2026-12-02 with this rendering:
- of the printed strokes of the 2,971 course characters, it read 99.8% as themselves;
- of 986 characters you drew by hand (data/strokes.jsonl), it read 89.7% as themselves, and found
  3.7% less than LEAST likely (2.1% of those drawn with no stroke rejected). About half of those look
  misread to a reader too: 不 with the vertical through the top line (read as 木), 人 with its strokes
  apart (八), 们 with a straight 亻 (门), 有 (在);
- of the 39 pairs of course characters where the stroke checker passes one's printed strokes as the
  other's (已 for 己, 末 for 未, 干 for 千, 无 for 天, 儿 for 几), it read every one as the character
  drawn, and found the character asked for less than LEAST likely in 35 (90%); not 已 and 己 either
  way round, 叼 for 叨, or 挎 for 垮.
The smaller mobile model read 84% of your drawings as themselves. The server model loads in about
0.2 s and reads a character in about 25 ms on the processor; `warm` loads it as a pad with a word
drawn whole appears.
"""

from __future__ import annotations

import logging
import threading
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
    """Where tools/make_reader.py saves the model: data/paddleocr/, which the repository keeps, so that
    a clone reads characters drawn whole too (since 2026-12-07; until then it was in the shared
    models folder, AI_MODELS_DIR, which friends don't have)."""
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
        self._failed = False

    def available(self) -> bool:
        return (not self._failed and self.path is not None and self.path.exists()
                and self.path.with_suffix(".chars.txt").exists())

    def warm(self) -> None:
        """Load the model in the background, so that the first reading doesn't wait for it."""
        if self.available() and self._session is None:
            threading.Thread(target=self._load, daemon=True).start()

    def _load(self) -> bool:
        with self._lock:
            if self._session is not None:
                return True
            if not self.available():
                return False
            try:
                import onnxruntime

                listed = self.path.with_suffix(".chars.txt").read_text(encoding="utf-8").split("\n")[:-1]
                self._chars = ["", *listed, " "]  # the CTC blank first, a space last (as PaddleOCR decodes)
                self._index = {c: i for i, c in enumerate(self._chars) if c}
                self._chinese = np.array([len(c) == 1 and ("一" <= c <= "鿿" or "㐀" <= c <= "䶿")
                                          for c in self._chars])
                self._session = onnxruntime.InferenceSession(str(self.path), providers=["CPUExecutionProvider"])
            except Exception:
                log.exception("could not load %s", self.path)
                self._failed = True
                return False
            return True

    def read(self, strokes: list[list[tuple[float, float]]], asked: str, most: int = 5) -> Reading | None:
        """How likely the drawing is the character asked for, and the likeliest characters."""
        if not strokes or not self._load():
            return None
        grey = render(strokes) / 255
        line = np.zeros((1, 3, HEIGHT, LINE), dtype=np.float32)  # padded as PaddleOCR pads a line
        line[0, :, :, :HEIGHT] = (grey - 0.5) / 0.5
        steps = self._session.run(None, {self._session.get_inputs()[0].name: line})[0][0]
        held = (steps * self._chinese).sum(axis=0)
        likely = held / max(float(held.sum()), 1e-9)
        best = np.argsort(-likely)[:most]
        own = float(likely[self._index[asked]]) if asked in self._index else 0.0
        return Reading(asked, own, tuple((self._chars[i], float(likely[i])) for i in best))


_shared: Reader | None = None


def shared() -> Reader:
    """The reader the app's pads use."""
    global _shared
    if _shared is None:
        _shared = Reader()
    return _shared
