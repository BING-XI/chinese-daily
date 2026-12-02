"""A Hare on a rounded tile, with a red dot while today's lesson is waiting: a new Hare at every
start, another every hour after that, and the launcher's icon changed at the start too. Without any
Hare pictures (data/hare-icons/implemented-hare-icons) it shows the 学 tile instead."""

from __future__ import annotations

import random
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap

from .paths import HARE_DIR, LAUNCHER_HARE, LAUNCHER_ICON

INK = QColor("#263238")
PAPER = QColor("#f6e7c8")
RED = QColor("#e53935")

_shown: Path | None = None  # the Hare chosen for the icon; the first file until one is chosen
_opened = False  # whether this session has had its first choice
_fitted: dict[tuple[Path, int, int], QImage] = {}


def hares() -> list[Path]:
    return sorted(HARE_DIR.glob("*.png"))


def first() -> Path | None:
    found = hares()
    return found[0] if found else None


def current() -> Path | None:
    return _shown if _shown in hares() else first()


def _another(exclude: Path | None) -> Path | None:
    """A Hare at random, never this one, unless it is the only one."""
    found = hares()
    return random.choice([h for h in found if h != exclude] or found) if found else None


def pinned() -> Path | None:
    """The Hare the launcher's icon shows now (None if there is none, or it is gone)."""
    try:
        kept = HARE_DIR / LAUNCHER_HARE.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return kept if kept in hares() else None


def pin(hare: Path | None = None) -> Path | None:
    """Make this Hare (the first one unless given) the launcher's icon, and remember which it is."""
    hare = hare or first()
    if hare is None:
        return None
    part = LAUNCHER_ICON.with_name(LAUNCHER_ICON.name + ".part")
    if not draw(256, dot=False, hare=hare).save(str(part), "PNG"):
        part.unlink(missing_ok=True)
        return None
    part.replace(LAUNCHER_ICON)  # whole at once: the panel never reads a half-written icon
    LAUNCHER_HARE.write_text(hare.name + "\n", encoding="utf-8")
    return hare


def choose() -> Path | None:
    """The Hare for the icons. A start takes a new one, never the one the launcher shows, and makes it
    the launcher's too, so that every icon changes together; after that, a new one at random each
    hour, with the launcher's left as it was at the start."""
    global _shown, _opened
    if _opened:
        _shown = _another(current())
    else:
        _opened = True
        _shown = _another(pinned()) or first()
        pin(_shown)
    return _shown


def _tile(size: int) -> QPainterPath:
    m = size * 0.04
    path = QPainterPath()
    path.addRoundedRect(QRectF(m, m, size - 2 * m, size - 2 * m), size * 0.2, size * 0.2)
    return path


def _fitted_to_tile(path: Path, inner: int) -> QImage:
    """The square crop at the tile's size, averaged down once and kept until the file changes."""
    try:
        key = (path, inner, path.stat().st_mtime_ns)
    except OSError:  # listed a moment ago, gone now
        return QImage()
    if key not in _fitted:
        _fitted[key] = QImage(str(path)).scaled(inner, inner, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return _fitted[key]


def draw(size: int, dot: bool, hare: Path | None = None) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setRenderHint(QPainter.TextAntialiasing)
    rect = _tile(size).boundingRect()
    img = _fitted_to_tile(hare or current(), max(1, round(rect.width()))) if (hare or current()) else QImage()
    if img.isNull():  # no pictures (or the file just went away): the 学 tile
        p.fillPath(_tile(size), INK)
        font = QFont("Noto Serif CJK SC")
        font.setPixelSize(int(size * 0.68))
        font.setWeight(QFont.Bold)
        p.setFont(font)
        p.setPen(PAPER)
        p.drawText(rect.adjusted(0, -size * 0.02, 0, 0), Qt.AlignCenter, "学")
    else:
        p.save()
        p.setClipPath(_tile(size))
        p.drawImage(rect, img)
        p.restore()
    if dot:
        r = size * 0.21
        m = size * 0.04
        c = QRectF(size - 2 * r - m * 0.2, m * 0.2, 2 * r, 2 * r)
        p.setPen(QPen(QColor("white"), max(1.0, size * 0.045)))
        p.setBrush(RED)
        p.drawEllipse(c)
    p.end()
    return pm


def icon(dot: bool) -> QIcon:
    ic = QIcon()
    for s in (16, 22, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(draw(s, dot))
    return ic
