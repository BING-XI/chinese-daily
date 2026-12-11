"""
A character's strokes in the font used for reading, so that the writing pad looks like the page.

Make Me a Hanzi draws its strokes in a Kai (brush) style, from Arphic's AR PL KaitiM GB and AR PL UKai;
reading pages use the hanzi font setting (Noto Serif CJK SC or Noto Sans CJK SC). With the Writing pad
setting at Brush (Settings.pad_style), the pad draws Make Me a Hanzi's outlines and nothing is split.
Fonts do not say which stroke is which, so each glyph of the font is matched to Make Me a Hanzi's
strokes:

1. Make Me a Hanzi's centre lines are scaled onto the glyph's bounding box, and then each line is
   moved onto the pixels nearest to it. "Nearest" also weighs how far the ink runs through a pixel in
   the line's direction, so that the pixels of a crossing stroke count for less.
2. The glyph's outlines are taken one by one. The variable Noto Serif keeps most strokes as separate,
   overlapping outlines; Noto Sans joins touching strokes into one shape. An outline that holds most of
   one stroke goes to that stroke whole.
3. An outline that holds most of two strokes or more is cut where its edge turns sharply inwards,
   which is where strokes meet: each such corner's edges are continued across the outline (Noto Serif
   draws 艹 as one outline, the bar with two short strokes across it). Each piece goes to the stroke
   that most of its pixels are nearest to, or to two strokes where they cross or join. In the split
   taken (see below), a piece longer than a stroke is wide, and at least 1.5 times as long as it is
   wide, goes to one stroke alone if that stroke's line is the only one running along it. Noto Serif
   draws the right side of 中's 口 as an outline of its own, and the bottom bar, which meets it at its
   foot, used to share it with 𠃍, so that giving the bar before a writing test showed that side while
   𠃍 still had to be written. A piece that this leaves cut off from the rest of its stroke's ink then
   goes to the stroke beside it whose line is nearest: it is a serif or a corner of that stroke (the
   shoulder at the top of 木's 丨, given to 丿), which would show by itself when the other is written.
   It stays if the stroke's line reaches it by crossing an earlier stroke (艹's 丨 below the bar), which
   is drawn already when this one is shown, or if it is nearly as large as the stroke's largest piece,
   which makes it as likely to be the stroke's own.
4. Each centre line is then fitted to its own stroke's ink, and these lines replace Make Me a Hanzi's
   in the Character, so that strokes are checked against the shapes on the screen. The line of a stroke
   that gave a piece away is first cut back to the ink it has left, if it had been lengthened over the
   piece to more than half as long again as Make Me a Hanzi's (郎's dot).

A split is unsound if a stroke ends up with no ink; if two strokes' lines run along the same ink (尤's
bar in 就 taking the top of 口 from 𠃍); if much of a stroke's ink lies far from its line (the bottom bar
of 口 in 叫 taking 口's right side); if a line runs over the paper (the bottom bar of 口 in 呢 rising on
past 口 towards 尼); or if a stroke longer than a dot goes from its start to its end in a direction far
from Make Me a Hanzi's. An unsound split is made again with each part of the character (口 and 合 of
哈) first fitted to the pixels nearest to its lines, since parts differ in size between styles (口 is
three times as tall in 叫 in Noto Serif as in Make Me a Hanzi).

If that is unsound too, the lines are placed using whole outlines, since Noto Serif draws nearly every
stroke as an outline of its own (吧 has eight outlines for seven strokes). Each stroke is given the
outline that fits it best, with no outline given to two strokes (the Hungarian method) unless their
lines cross in it (艹), and each outline left over goes to the stroke nearest to it. Each part is then
fitted to the outlines its strokes were given, and each line placed on its stroke's outlines alone (of
an outline it shares, on the pixels nearest to it), so that no line runs along another stroke's ink.
Steps 2 to 4 then follow with these lines: Noto Serif draws 口's top bar with its left side, so that
𠃍 gets the top bar back from 丨.

Each split is judged as it is before its serifs are given back (step 3), since a serif far from its
line often marks a poor split (街's first, where two lines run along 圭's bar), and the first split
sound both before and after is taken. Failing that, the first sound before is taken as it is; failing
that, the first sound only after (窗).

A split should also keep each line heading where Make Me a Hanzi's does, step by step along its
length (_astray), since the checks above pass a stroke that holds another stroke's ink while its line
still points roughly the right way (in 喝, 日's 丨 took the slant of 勹; in 阵, 车's bottom bar took the
lower curve of 阝). So the ways above are tried first with this check too, made on each split as it
would be taken and only among the splits that pass the other checks as surely as any found (摊).
Failing that, the whole-outline ways are tried once more, with each line placed on only the pixels
of its outlines that are nearer to it than to any other line, and with the check, since such a line
cannot reach ink in an outline that went to another stroke (号's bar took the slant of 丂's ㇉, which
Noto Serif draws with the bar). This places 丨 in each 口 of 喜, which Noto Serif draws in one outline
with 口's top bar: placed on all of that outline, 丨's line turned towards the bar. Failing that too,
the first split sound without the check is taken, since Noto Serif draws some dots and hooks
otherwise than Kai (火's first dot curls to the left).

A character the font lacks, or one whose splits are all unsound, keeps Make Me a Hanzi's outlines: 50
of the course's 2,971 characters in Noto Serif. A split takes up to several seconds, so splits are kept
in data/glyphs.sqlite; tools/split_glyphs.py makes them all ahead of time.
"""

from __future__ import annotations

import dataclasses
import json
import re
import sqlite3
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPainterPathStroker,
                           QPolygonF)

from .paths import DATA
from .strokes import Character

EM = 1024  # the character square, as in Make Me a Hanzi
ASCENT = 0.88  # Noto CJK's ideographic em box runs from 0.88 em above the baseline to 0.12 below
RASTER = 256  # pixels across the square when measuring which stroke is where
PART_STEPS = 3  # rounds of fitting each part of the character (亻 and 也 of 他) to its pixels
SNAP_STEPS = 3
PLACE_STEPS = 6  # rounds of placing a centre line on its own outline
HELD = 0.5  # an outline holds each stroke with this share of its centre line in it
OVERLAP = 0.25  # parts overlapping less than this share along an axis keep apart along it
PLACE_MARGIN = 60  # how far a part's pixels may lie beyond its mapped place
AWAY = 3  # cost of each unit a pixel lies beyond that
SNAP_LIMIT = 60  # furthest a centre line moves onto the font's stroke in one step
STEP_TURN, STEP_SCALE = np.radians(8), 1.15  # most a centre line turns and grows or shrinks in one step
MAX_TURN, MAX_SCALE = np.radians(15), 1.4  # the same, when fitted to its own stroke at the end
CORNER = np.radians(35)  # an edge turning inwards this sharply marks where strokes meet
CUT_REACH = 250  # longest cut across an outline
BOTH = 0.3  # a piece goes to every stroke with this share of its pixels (a crossing, a corner)
LEG = 1.5  # ... but one this many times as long as wide goes alone to the one stroke whose line runs along it,
LEG_LENGTH = 100  # if it is at least this long: longer than a stroke is wide, so not a cap, corner or crossing
GROW = 6  # pieces overlap their neighbours by this much, so no seam shows
DIRECTIONS = 12  # directions in which the run of ink through each pixel is measured
REACH = 160  # longest run measured
ALONG = 120  # a pixel with less ink than this along a stroke's direction is less likely that stroke's
ENTRY = 80  # the brush's entry flick at the start of a stroke is at most this long
ENTRY_TURN = np.radians(20)
EXTEND = 200  # furthest a centre line is lengthened to reach the end of its ink
SPACING = 40  # most between the points of a centre line fitted to its own ink
PULL = 100  # furthest a pixel of a stroke's ink pulls its centre line
NEAR = 30  # a pixel this far from a centre line pulls it half as hard as one on it
SMOOTH = 20  # how strongly each point of a centre line keeps in line with its neighbours
HOLD = 1  # how strongly a point stays where it was, in pixels' worth
SETTLE_STEPS = 4
GAP = 8  # a centre line further than this from its ink has left it
CLIP = 24  # the ends of a centre line further than this from its stroke's own outline are cut off
SHARED = 12  # two lines this close run along the same ink
DOUBLED = 100  # longest stretch two strokes' lines may share (a crossing or a join shares less)
FAR = 80  # ink further than this from its stroke's line lies off it
STRAY = 0.2  # largest share of a stroke's ink that may lie off its line
INK_REACH = 12  # a point of a centre line this near ink is on it
PAPER = 40  # most of a centre line that may run over the paper (口's bottom bar in 呢 rising past 口)
LONG = 150  # a stroke shorter than this in Make Me a Hanzi is a dot, whose direction differs between styles
TURNED = 60  # most a stroke's line may turn from Make Me a Hanzi's, start to end
ASKEW = np.radians(40)  # a line heading further than this from Make Me a Hanzi's, where the two match, heads elsewhere
ASTRAY = 100  # longest stretch a line may head elsewhere in a split taken first (喝's 丨 along 勹's slant)
COURSE_STEP = 10  # length of the steps matched between a line and Make Me a Hanzi's
ACROSS = np.radians(45)  # a line meeting another at more than this crosses it, rather than running along it
JOIN_STEPS = 3  # rounds of giving cut-off pieces back
ALIKE = 0.7  # a piece at least this share of a stroke's largest may be the stroke's own, not a serif
LENGTHENED = 1.5  # a line this many times Make Me a Hanzi's length has been lengthened over other ink

VERSION = 18  # raise when the split changes, so that stored splits are made again
CACHE_FILE = DATA / "glyphs.sqlite"

Split = tuple[Character, list[QPainterPath]]  # a character's centre lines and outlines in the font
_cache: dict[tuple[str, str], tuple[Character, list[QPainterPath]]] = {}
_db: sqlite3.Connection | None = None
_db_file: Path | None = None


def svg_path(d: str) -> QPainterPath:
    """A Make Me a Hanzi stroke outline (absolute M, L, Q, C, Z; y up) in the 1024 square, y down."""
    path = QPainterPath()
    tokens = re.findall(r"[MLQCZ]|-?\d+(?:\.\d+)?", d)
    i, cmd = 0, None

    def pt() -> QPointF:
        nonlocal i
        x, y = float(tokens[i]), float(tokens[i + 1])
        i += 2
        return QPointF(x, 900 - y)

    while i < len(tokens):
        if tokens[i] in "MLQCZ":
            cmd = tokens[i]
            i += 1
            if cmd == "Z":
                path.closeSubpath()
                continue
        if cmd == "M":
            path.moveTo(pt())
            cmd = "L"
        elif cmd == "L":
            path.lineTo(pt())
        elif cmd == "Q":
            c = pt()
            path.quadTo(c, pt())
        elif cmd == "C":
            c1 = pt()
            c2 = pt()
            path.cubicTo(c1, c2, pt())
        else:
            i += 1
    return path


def printed(char: Character) -> list[QPainterPath]:
    """Make Me a Hanzi's own stroke outlines."""
    return [svg_path(d) for d in char.outlines]


def in_font(char: Character, family: str | None) -> tuple[Character, list[QPainterPath]]:
    """The character with its centre lines moved onto the font's strokes, and one outline per
    stroke in that font; Make Me a Hanzi's if there is no family or the split fails."""
    if not family:
        return char, printed(char)
    key = (char.ch, family)
    if key not in _cache:
        found, split = _stored(char, family)
        if not found:
            split = _split(char, family)
            _store(char.ch, family, split)
        _cache[key] = split or (char, printed(char))
    return _cache[key]


def _connect() -> sqlite3.Connection:
    global _db, _db_file
    if _db is None or _db_file != CACHE_FILE:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _db, _db_file = sqlite3.connect(CACHE_FILE), CACHE_FILE
        _db.execute("CREATE TABLE IF NOT EXISTS splits(font TEXT NOT NULL, ch TEXT NOT NULL, version INTEGER NOT NULL,"
                    " split TEXT, PRIMARY KEY(font, ch))")
    return _db


def _stored(char: Character, family: str) -> tuple[bool, tuple[Character, list[QPainterPath]] | None]:
    """(True, the stored split or None if it failed) if this version has split it before."""
    try:
        row = _connect().execute("SELECT version, split FROM splits WHERE font=? AND ch=?",
                                 (family, char.ch)).fetchone()
    except sqlite3.Error:
        return False, None
    if not row or row[0] != VERSION:
        return False, None
    if row[1] is None:
        return True, None
    data = json.loads(row[1])
    if len(data["medians"]) != len(char.medians):  # the stroke data has changed since
        return False, None
    outlines = []
    for rings in data["outlines"]:
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        for ring in rings:
            path.addPolygon(QPolygonF([QPointF(x, y) for x, y in ring]))
            path.closeSubpath()
        outlines.append(path)
    medians = [[(x, y) for x, y in m] for m in data["medians"]]
    return True, (dataclasses.replace(char, medians=medians), outlines)


def encode(split: tuple[Character, list[QPainterPath]] | None) -> str | None:
    """A split as stored: its centre lines and outlines as JSON, or None for no sound split."""
    return None if split is None else json.dumps({
        "medians": [[[round(x, 1), round(y, 1)] for x, y in m] for m in split[0].medians],
        "outlines": [[[[round(q.x(), 1), round(q.y(), 1)] for q in ring] for ring in path.toSubpathPolygons()]
                     for path in split[1]],
    }, separators=(",", ":"))


def store_encoded(rows: list[tuple[str, str, str | None]]) -> None:
    """Store (font, character, encoded split) rows made by this version."""
    try:
        db = _connect()
        db.executemany("INSERT OR REPLACE INTO splits VALUES (?, ?, ?, ?)",
                       [(family, ch, VERSION, data) for family, ch, data in rows])
        db.commit()
    except sqlite3.Error:
        pass


def _store(ch: str, family: str, split: tuple[Character, list[QPainterPath]] | None) -> None:
    store_encoded([(family, ch, encode(split))])


def _glyph(ch: str, family: str) -> QPainterPath | None:
    font = QFont(family)
    font.setPixelSize(EM)
    if not QFontMetricsF(font).inFontUcs4(ord(ch)):
        return None
    path = QPainterPath()
    path.addText(0, ASCENT * EM, font, ch)
    return path


def _shapes(glyph: QPainterPath) -> list[QPainterPath]:
    """The glyph's outlines, each with any holes inside it (the inside of Noto Sans's 口)."""
    polys = [p for p in glyph.toSubpathPolygons() if len(p) >= 3]
    if not polys:
        return []
    areas = [_area(p) for p in polys]
    outer = np.sign(max(areas, key=abs))
    shells = [i for i, a in enumerate(areas) if np.sign(a) == outer]
    shapes = {i: [polys[i]] for i in shells}
    for i, a in enumerate(areas):
        if np.sign(a) != outer:
            around = [j for j in shells if polys[j].containsPoint(polys[i][0], Qt.OddEvenFill)]
            if around:
                shapes[min(around, key=lambda j: abs(areas[j]))].append(polys[i])
    paths = []
    for parts in shapes.values():
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)  # as fonts fill: an outline overlapping itself stays filled
        for poly in parts:
            path.addPolygon(poly)
            path.closeSubpath()
        paths.append(_combine([path.simplified()]))
    return paths


def _rings(path: QPainterPath) -> list[tuple[QPolygonF, bool]]:
    """A path's closed outlines (none crossing another), each marked as a hole or not by how
    deeply it is nested."""
    polys = [p for p in path.toSubpathPolygons() if len(p) >= 3]
    return [(p, sum(q.containsPoint(p[0], Qt.OddEvenFill) for j, q in enumerate(polys) if j != i) % 2 == 1)
            for i, p in enumerate(polys)]


def _combine(paths: list[QPainterPath]) -> QPainterPath:
    """One path filling everything any of the paths fills. Each outline is turned so outer edges
    go one way round and holes the other, so overlaps add up under the winding rule (Qt's union
    fails on the shared edges of pieces that two strokes both take)."""
    out = QPainterPath()
    out.setFillRule(Qt.WindingFill)
    for path in paths:
        for poly, hole in _rings(path):
            if (_area(poly) > 0) == hole:
                poly = QPolygonF(list(reversed(list(poly))))
            out.addPolygon(poly)
            out.closeSubpath()
    return out


def _pieces(path: QPainterPath) -> list[QPainterPath]:
    """A path's separate pieces, each with the holes inside it."""
    rings = _rings(path)
    outers = [p for p, hole in rings if not hole]
    holes: dict[int, list[QPolygonF]] = {i: [] for i in range(len(outers))}
    for p, hole in rings:
        if hole:
            around = [i for i, o in enumerate(outers) if o.containsPoint(p[0], Qt.OddEvenFill)]
            if around:
                holes[min(around, key=lambda i: abs(_area(outers[i])))].append(p)
    pieces = []
    for i, outer in enumerate(outers):
        piece = QPainterPath()
        for poly in [outer, *holes[i]]:
            piece.addPolygon(poly)
            piece.closeSubpath()
        pieces.append(_combine([piece]))
    return pieces


def _area(poly) -> float:
    xy = np.array([(p.x(), p.y()) for p in poly])
    x, y = xy[:, 0], xy[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def _mask(path: QPainterPath) -> np.ndarray:
    img = QImage(RASTER, RASTER, QImage.Format_Grayscale8)
    img.fill(0)
    p = QPainter(img)
    p.scale(RASTER / EM, RASTER / EM)
    p.fillPath(path, QColor(255, 255, 255))
    p.end()
    a = np.frombuffer(img.constBits(), np.uint8).reshape(RASTER, img.bytesPerLine())[:, :RASTER]
    return a > 127


def _nearest(points: np.ndarray, line: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Each point's distance to a polyline, the nearest point on it, and that point's segment."""
    a, b = (line[:-1], line[1:]) if len(line) > 1 else (line, line)
    ab = b - a
    t = np.clip(((points[:, None] - a[None]) * ab[None]).sum(2) / np.maximum((ab ** 2).sum(1), 1e-9)[None], 0, 1)
    q = a[None] + t[..., None] * ab[None]
    d = np.linalg.norm(points[:, None] - q, axis=2)
    j = d.argmin(1)
    rows = np.arange(len(points))
    return d[rows, j], q[rows, j], j


def _shifted(mask: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """mask[y + dy, x + dx] at each (y, x), False beyond the edge."""
    out = np.zeros_like(mask)
    h, w = mask.shape
    out[max(0, -dy):h - max(0, dy), max(0, -dx):w - max(0, dx)] = \
        mask[max(0, dy):h - max(0, -dy), max(0, dx):w - max(0, -dx)]
    return out


def _runs(mask: np.ndarray) -> np.ndarray:
    """For each direction (DIRECTIONS steps through 180°), the length of ink through each pixel."""
    step = EM / RASTER
    reach = int(REACH / step / 2)
    runs = np.ones((DIRECTIONS, *mask.shape), np.float32)
    for d in range(DIRECTIONS):
        u = np.array([np.cos(np.pi * d / DIRECTIONS), np.sin(np.pi * d / DIRECTIONS)])
        for sign in (1, -1):
            alive = mask.copy()
            for s in range(1, reach + 1):
                dx, dy = np.rint(sign * s * u).astype(int)
                alive &= _shifted(mask, dx, dy)
                runs[d] += alive
    return runs * step


def _snap(line: np.ndarray, points: np.ndarray, max_turn: float = 0.0, max_scale: float = 1.0) -> np.ndarray:
    """The centre line moved, turned and scaled to fit the points best, within limits."""
    _, q, _ = _nearest(points, line)
    mq, mp = q.mean(0), points.mean(0)
    move = mp - mq
    if np.linalg.norm(move) > SNAP_LIMIT:
        mp = mq + move * SNAP_LIMIT / np.linalg.norm(move)
    a, b = q - mq, points - points.mean(0)
    spread = (a ** 2).sum() / len(a)
    if spread < 1:
        return line + (mp - mq)
    u, sv, vt = np.linalg.svd(b.T @ a / len(a))
    d = 1.0 if np.linalg.det(u @ vt) >= 0 else -1.0
    turn = u @ np.diag([1, d]) @ vt
    angle = float(np.clip(np.arctan2(turn[1, 0], turn[0, 0]), -max_turn, max_turn))
    scale = float(np.clip((sv[0] + d * sv[1]) / spread, 1 / max_scale, max_scale))
    c, s_ = np.cos(angle), np.sin(angle)
    return mp + scale * (line - mq) @ np.array([[c, -s_], [s_, c]]).T


def _drop_entry(line: np.ndarray) -> np.ndarray:
    """The line without the brush's entry flick: points within ENTRY of the start that turn
    more than ENTRY_TURN away from the way the stroke then goes."""
    def heading(v):
        return np.arctan2(v[1], v[0])
    lengths = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    start = 0
    while start < len(line) - 2 and lengths[start + 1] < ENTRY:
        ahead = int(np.searchsorted(lengths, lengths[start + 1] + 100))
        rest = line[min(ahead, len(line) - 1)] - line[start + 1]
        turn = abs((heading(line[start + 1] - line[start]) - heading(rest) + np.pi) % (2 * np.pi) - np.pi)
        if turn < ENTRY_TURN:
            break
        start += 1
    return line[start:]


def _ink_at(ink: np.ndarray, p: np.ndarray) -> bool:
    i, j = int(p[1] * RASTER / EM), int(p[0] * RASTER / EM)
    return 0 <= i < RASTER and 0 <= j < RASTER and bool(ink[i, j])


def _grown(mask: np.ndarray, by: float) -> np.ndarray:
    """The mask with every pixel within `by` (in the square's units) of it added; for numbered
    pieces (see _pieces_of), each added pixel takes the highest number near it."""
    r = int(round(by * RASTER / EM))
    out = mask.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy <= r * r:
                out = np.maximum(out, _shifted(mask, dx, dy))
    return out


def _pieces_of(mask: np.ndarray) -> np.ndarray:
    """A number for each pixel of the mask, shared by the pixels that touch (also corner to
    corner); 0 where there is no ink. Rows are taken as runs of pixels, so this is quick."""
    padded = np.zeros((mask.shape[0], mask.shape[1] + 2), np.int8)
    padded[:, 1:-1] = mask
    ys, xs = np.nonzero(np.diff(padded, axis=1))  # each row's runs start and end in turn
    runs = list(zip(ys[::2].tolist(), xs[::2].tolist(), xs[1::2].tolist()))
    parent = list(range(len(runs)))

    def root(r: int) -> int:
        while parent[r] != r:
            parent[r] = parent[parent[r]]
            r = parent[r]
        return r

    above, row, y_now = [], [], -1
    for r, (y, start, end) in enumerate(runs):
        if y != y_now:
            above, row, y_now = (row if y == y_now + 1 else []), [], y
        for other in above:
            _, s, e = runs[other]
            if s <= end and e >= start:
                parent[root(r)] = root(other)
        row.append(r)
    numbers = np.zeros(mask.shape, np.int32)
    for r, (y, start, end) in enumerate(runs):
        numbers[y, start:end] = root(r) + 1
    return numbers


def _trim_end(line: np.ndarray, ink: np.ndarray, near: np.ndarray | None = None,
              glyph: np.ndarray | None = None) -> np.ndarray:
    """The line cut where it leaves its ink (by more than GAP), going from its middle to its end,
    and then back onto its ink by up to GAP. It goes on where it comes back to a piece of ink it
    has run through already (it cut a corner, or passed a blob of another stroke), or where it ran
    over the glyph's ink meanwhile (a stroke crossing it took the crossing). Ink beyond a gap in
    the paper belongs to another stroke (the serif at the end of 我's bar, beyond its dot).
    `near` is the ink's pieces grown by GAP, and `glyph` the glyph's ink grown by GAP."""
    near = _grown(_pieces_of(ink), GAP) if near is None else near
    lengths = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    total = lengths[-1]
    if total < 4:
        return line

    def at(d):
        d = np.minimum(np.atleast_1d(np.asarray(d, float)), total)
        i = np.clip(np.searchsorted(lengths, d, side="right") - 1, 0, len(line) - 2)
        t = (d - lengths[i]) / np.maximum(lengths[i + 1] - lengths[i], 1e-9)
        return i, line[i] + t[:, None] * (line[i + 1] - line[i])

    def look(mask, points):
        i, j = (points[:, 1] * RASTER / EM).astype(int), (points[:, 0] * RASTER / EM).astype(int)
        inside = (i >= 0) & (i < RASTER) & (j >= 0) & (j < RASTER)
        found = np.zeros(len(points), mask.dtype)
        found[inside] = mask[i[inside], j[inside]]
        return found

    steps = np.arange(total / 2, total + 2, 2)
    points = at(steps)[1]
    piece = look(near, points)
    if not piece[0]:
        return line
    crossed = look(glyph, points) if glyph is not None else np.zeros(len(steps), bool)
    reached = set()
    n = 0
    while n < len(steps):
        if piece[n]:
            reached.add(int(piece[n]))  # touching pieces count as one
            n += 1
            continue
        back = n
        while n < len(steps) and not piece[n]:
            n += 1
        if n < len(steps):  # the line comes back to ink
            if np.isin(piece[n:], list(reached)).any():
                continue
            if crossed[back:n].all():
                reached.add(int(piece[n]))
                continue
        left = steps[back - 1]
        end = left
        while end > max(total / 2, left - GAP) and not _ink_at(ink, at(end)[1][0]):
            end -= 2
        i, p = at(end)
        return np.vstack([line[:i[0] + 1], p])
    return line


def _extend_end(line: np.ndarray, ink: np.ndarray, runs: np.ndarray | None = None) -> np.ndarray:
    """The line with its end lengthened, in the direction it was going, to the end of the ink: at
    most half its length, and (given the runs of ink in each direction) only while the ink across
    it stays about as wide, since wider ink is another stroke it runs into."""
    end, k, back = line[-1], len(line) - 2, 0.0
    while k > 0 and np.linalg.norm(end - line[k]) < 25:
        k -= 1
    u = end - line[k]
    if np.linalg.norm(u) < 1e-6:
        return line
    u = u / np.linalg.norm(u)
    reach = min(EXTEND, 0.5 * float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum()))

    def across(p):
        i, j = int(p[1] * RASTER / EM), int(p[0] * RASTER / EM)
        if runs is None or not (0 <= i < RASTER and 0 <= j < RASTER):
            return None
        d = int(np.rint((np.arctan2(u[1], u[0]) % np.pi) / (np.pi / DIRECTIONS) + DIRECTIONS / 2)) % DIRECTIONS
        return float(runs[d, i, j])

    width = across(end) if _ink_at(ink, end) else None
    while back < reach and _ink_at(ink, end + u * (back + 2)):
        w = across(end + u * (back + 2))
        if width and w is not None and w > max(1.5 * width, width + 24):
            break
        back += 2
    out = line.copy()
    out[-1] = end + u * back
    return out


def _lengthen(line: np.ndarray, ink: np.ndarray, runs: np.ndarray | None = None) -> np.ndarray:
    """The line lengthened at both ends to where its ink ends."""
    if len(line) < 2:
        return line
    return _extend_end(_extend_end(line, ink, runs)[::-1], ink, runs)[::-1]


def _clip(line: np.ndarray, pixels: np.ndarray) -> np.ndarray:
    """The line without the stretches at its ends lying further than CLIP from the pixels."""
    lengths = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    along = np.arange(0, lengths[-1] + 4, 4.0)
    dense = np.stack([np.interp(along, lengths, line[:, 0]), np.interp(along, lengths, line[:, 1])], 1)
    near = np.zeros(len(dense), bool)
    for i in range(0, len(dense), 64):
        gaps = dense[i:i + 64, None] - pixels[None, ::2]
        near[i:i + 64] = ((gaps ** 2).sum(2) <= CLIP ** 2).any(1)
    on = np.flatnonzero(near)
    if len(on) < 2:
        return line
    start, end = along[on[0]], min(along[on[-1]], lengths[-1])
    inside = (lengths > start) & (lengths < end)
    return np.vstack([dense[on[0]], line[inside], dense[on[-1]]])


def _length(line: np.ndarray) -> float:
    """The length of a polyline."""
    return float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum())


def _cross(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two polylines cross."""
    p, q = a[:-1, None], a[1:, None]
    r, t = b[None, :-1], b[None, 1:]

    def side(o, d, x):
        return np.sign((d[..., 0] - o[..., 0]) * (x[..., 1] - o[..., 1]) - (d[..., 1] - o[..., 1]) * (x[..., 0] - o[..., 0]))

    return bool(((side(p, q, r) * side(p, q, t) < 0) & (side(r, t, p) * side(r, t, q) < 0)).any())


def _inside(line: np.ndarray, mask: np.ndarray) -> float:
    """The share of the line lying on the mask's pixels."""
    along = _dense(line, 4)
    i, j = (along * RASTER / EM).astype(int).clip(0, RASTER - 1).T[::-1]
    return float(mask[i, j].mean())


def _leg_owner(piece: QPainterPath, shapes: list[np.ndarray], strokes: list[int]) -> set[int]:
    """Of the strokes a piece's pixels voted for, the one it belongs to alone if it is a leg of
    that stroke: the piece is at least LEG times as long as it is wide and LEG_LENGTH long, and of
    the strokes' lines (`shapes`: Make Me a Hanzi's, moved onto the ink but not yet bent to it),
    that one alone runs along it near it, for at least a quarter of its length (𠃍 turns down 口's
    right side; the bottom bar, which meets that side at its foot, runs across it). Otherwise all
    of them, as at a join."""
    ys, xs = np.nonzero(_mask(piece))
    if len(xs) < 3:
        return set(strokes)
    pixels = np.stack([xs + 0.5, ys + 0.5], 1) * EM / RASTER
    centre = pixels.mean(0)
    spread, axes = np.linalg.eigh(np.cov((pixels - centre).T))
    if spread[1] < LEG ** 2 * max(spread[0], 1e-9):  # (a rectangle's spreads are as its sides squared)
        return set(strokes)
    axis = axes[:, 1]
    length, width = np.sqrt(12 * spread[1]), np.sqrt(12 * spread[0])
    if length < LEG_LENGTH:  # the cap on 什's 丨, which 丿 runs along
        return set(strokes)
    middle = np.array([centre - axis * length / 2, centre + axis * length / 2])
    runs = []
    for line in shapes:
        along = _dense(line, 4)
        steps = np.diff(along, axis=0)
        near = _nearest(along, middle)[0] <= width / 2 + FAR / 2
        lengthwise = np.abs(steps @ axis) > np.cos(np.radians(45)) * np.linalg.norm(steps, axis=1)
        runs.append(float(np.linalg.norm(steps, axis=1)[near[:-1] & near[1:] & lengthwise].sum()))
    owners = [k for k, run in zip(strokes, runs) if run >= length / 4]
    return {owners[0]} if len(owners) == 1 else set(strokes)


def _dense(line: np.ndarray, spacing: float) -> np.ndarray:
    """The line with points added so that none is more than `spacing` from the next."""
    out = [line[0]]
    for a, b in zip(line[:-1], line[1:]):
        k = max(1, int(np.ceil(np.linalg.norm(b - a) / spacing)))
        out += [a + (b - a) * s / k for s in range(1, k + 1)]
    return np.array(out)


def _settle(line: np.ndarray, ink: np.ndarray, runs: np.ndarray | None = None) -> np.ndarray:
    """The line moved onto the middle of its ink (我's bar rises in Make Me a Hanzi and is level in
    Noto Serif, and 氵's rising stroke curves): with a point every SPACING, the points are fitted
    by least squares to the ink's pixels, each pixel within PULL pulling the nearest place on the
    line, while each point keeps in line with its neighbours (SMOOTH). A pixel pulls less the
    further it lies from the line (beyond NEAR) and, given the runs of ink in each direction, the
    less its ink runs the way the line goes: the stubs of strokes crossing 艹's bar barely pull."""
    py, px = np.nonzero(ink)
    py, px = py[(py + px) % 2 == 0], px[(py + px) % 2 == 0]  # every other pixel is enough
    pts = np.stack([(px + 0.5) * EM / RASTER, (py + 0.5) * EM / RASTER], 1)
    line = _dense(line, SPACING)
    n = len(line)
    if n < 3 or not len(pts):
        return line
    second = np.zeros((n - 2, n))
    for i in range(n - 2):
        second[i, i:i + 3] = (1, -2, 1)
    keep_in_line = SMOOTH * second.T @ second + HOLD * np.eye(n)
    widest = runs[:, py, px].max(0) if runs is not None else None
    for _ in range(SETTLE_STEPS):
        a, ab = line[:-1], np.diff(line, axis=0)
        t = np.clip(((pts[:, None] - a[None]) * ab[None]).sum(2) / np.maximum((ab ** 2).sum(1), 1e-9)[None], 0, 1)
        gap = pts[:, None] - (a[None] + t[..., None] * ab[None])
        j = (gap ** 2).sum(2).argmin(1)
        rows = np.arange(len(pts))
        t, d = t[rows, j], np.linalg.norm(gap[rows, j], axis=1)
        w = (d < PULL) / (1 + (d / NEAR) ** 2)
        if widest is not None:
            way = np.rint(np.arctan2(ab[j, 1], ab[j, 0]) % np.pi / (np.pi / DIRECTIONS)).astype(int) % DIRECTIONS
            w *= (runs[way, py, px] / np.maximum(widest, 1e-9)) ** 2
        # ink beyond an end pulls that end only sideways: how far a line goes is left to
        # _extend_end, which stops at a gap (我's dot and the serif at the end of its bar)
        target = pts.copy()
        for end, seg, at in ((0, 0, 0.0), (n - 1, n - 2, 1.0)):
            u = ab[seg] / max(np.linalg.norm(ab[seg]), 1e-9)
            beyond = (j == seg) & (t == at)
            target[beyond] -= np.outer((pts[beyond] - line[end]) @ u, u)
        pull = np.zeros((len(pts), n))
        pull[rows, j], pull[rows, j + 1] = 1 - t, t
        weighted = pull * w[:, None]
        line = np.linalg.solve(weighted.T @ pull + keep_in_line, weighted.T @ target + HOLD * line)
    return line


def _fit_ends(line: np.ndarray, ink: np.ndarray, runs: np.ndarray | None = None,
              glyph: np.ndarray | None = None) -> np.ndarray:
    """The line moved onto the middle of its ink, and trimmed or lengthened at both ends to where
    its ink ends. Given the glyph's ink, the line goes on over a crossing its stroke lost."""
    if len(line) < 2:
        return line
    near = _grown(_pieces_of(ink), GAP)
    near_glyph = _grown(glyph, GAP) if glyph is not None else None
    line = _settle(line, ink, runs)
    for _ in range(2):
        line = _extend_end(_trim_end(line, ink, near, near_glyph), ink)[::-1]
    return line


def _ray(origin: np.ndarray, way: np.ndarray, starts: np.ndarray, ends: np.ndarray) -> float | None:
    """How far a ray goes before it meets one of the edges (starts → ends)."""
    edge = ends - starts
    denom = way[0] * edge[:, 1] - way[1] * edge[:, 0]
    rel = starts - origin
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (rel[:, 0] * edge[:, 1] - rel[:, 1] * edge[:, 0]) / denom
        u = (rel[:, 0] * way[1] - rel[:, 1] * way[0]) / denom
    hits = t[(np.abs(denom) > 1e-9) & (t > 0.5) & (u >= 0) & (u <= 1)]
    return float(hits.min()) if len(hits) else None


def _cut_at_corners(shape: QPainterPath) -> list[QPainterPath]:
    """The outline cut into pieces by continuing the edges at each sharp inward corner across it."""
    polys = [np.array([(p.x(), p.y()) for p in poly])[:-1] for poly in shape.toSubpathPolygons() if len(poly) >= 4]
    if not polys:
        return [shape]
    starts = np.concatenate(polys)
    ends = np.concatenate([np.roll(poly, -1, axis=0) for poly in polys])
    cuts = QPainterPath()
    cuts.setFillRule(Qt.WindingFill)  # where two cuts overlap (at a corner) stays cut
    for poly in polys:
        for i in range(len(poly)):
            before, at, after = poly[i - 1], poly[i], poly[(i + 1) % len(poly)]
            come, go = at - before, after - at
            if np.linalg.norm(come) < 1e-6 or np.linalg.norm(go) < 1e-6:
                continue
            come, go = come / np.linalg.norm(come), go / np.linalg.norm(go)
            if np.arccos(np.clip(come @ go, -1, 1)) < CORNER:
                continue
            for way in (come, -go):  # the edges carried on past the corner
                if not shape.contains(QPointF(*(at + 2 * way))):
                    continue  # an outward corner
                reach = _ray(at, way, starts, ends)
                if reach is None or not 3 < reach < CUT_REACH:
                    continue
                side = np.array([-way[1], way[0]]) * 0.5
                end = at + way * reach
                cuts.addPolygon(QPolygonF([QPointF(*q) for q in (at + side, end + side, end - side, at - side)]))
                cuts.closeSubpath()
    if cuts.isEmpty():
        return [shape]
    return _pieces(shape.subtracted(cuts)) or [shape]


def _split(char: Character, family: str) -> tuple[Character, list[QPainterPath]] | None:
    """The split, made the simple way first; if that is unsound (_sound, or a stroke with no ink),
    made again with each part fitted first (口 of 哈 is taller in Song than in Kai), first keeping
    parts apart and then not; then the same three ways again with the lines placed using whole
    outlines; then those three again with each line placed on only the pixels nearest to it (喜).
    None if no split is sound."""
    glyph = _glyph(char.ch, family)
    shapes = _shapes(glyph) if glyph is not None else []
    if not shapes or not char.medians:
        return None
    n = len(char.medians)
    printed_outlines = printed(char)

    mmh = QRectF()
    for path in printed_outlines:
        mmh = mmh.united(path.boundingRect())
    box = QRectF()
    for path in shapes:
        box = box.united(path.boundingRect())
    sx, sy = box.width() / max(mmh.width(), 1), box.height() / max(mmh.height(), 1)

    def on_glyph(x: float, y: float) -> tuple[float, float]:
        """A point of Make Me a Hanzi's square on the glyph's bounding box."""
        return box.left() + (x - mmh.left()) * sx, box.top() + (y - mmh.top()) * sy

    masks = [_mask(s) for s in shapes]
    ink = np.any(masks, axis=0)
    ys, xs = np.nonzero(ink)
    points = np.stack([(xs + 0.5) * EM / RASTER, (ys + 0.5) * EM / RASTER], 1)
    run_map = _runs(ink)
    runs = run_map[:, ys, xs]
    cut = [_cut_at_corners(shape) for shape in shapes]
    covers = [[_mask(piece)[ys, xs] for piece in pieces] for pieces in cut]  # which pixels each piece covers
    insides = [mask[ys, xs] for mask in masks]  # which pixels each outline covers

    groups: dict[int | None, list[int]] = {}
    for k in range(n):
        groups.setdefault(char.parts[k] if len(char.parts) == n else 0, []).append(k)

    def frame(strokes: list[int]) -> QRectF:
        """The box around the strokes' Make Me a Hanzi outlines."""
        b = QRectF()
        for k in strokes:
            b = b.united(printed_outlines[k].boundingRect())
        return b

    # where each stroke's pixels belong: within its part's place, along the axes where the parts
    # don't overlap (口 is left of 合 in 哈), so that one part's lines don't take another's pixels
    low, high = np.full((n, 2), -np.inf), np.full((n, 2), np.inf)
    places = {part: tuple(np.array(on_glyph(*c)) for c in (frame(strokes).topLeft().toTuple(),
                                                          frame(strokes).bottomRight().toTuple()))
              for part, strokes in groups.items()}
    for part, (lo, hi) in places.items():
        for axis in (0, 1):
            overlap = max((min(hi[axis], h[axis]) - max(lo[axis], l[axis]) for other, (l, h) in places.items()
                           if other != part), default=np.inf)
            if overlap < OVERLAP * (hi[axis] - lo[axis]):
                for k in groups[part]:
                    low[k, axis], high[k, axis] = lo[axis] - PLACE_MARGIN, hi[axis] + PLACE_MARGIN

    def attempt(fit_parts: bool, keep_apart: bool, whole: bool, nearest_only: bool = False,
                legs: bool = False) -> tuple[Split | None, Split | None]:
        """The split without its serifs given back (_join), and with them if any were; with `legs`,
        each stroke's leg its own alone (_leg_owner); with `whole` and `nearest_only`, each line
        placed on only the pixels of its outlines that are nearer to it than to any other line."""
        # 1. Make Me a Hanzi's centre lines on the glyph
        lines = [_drop_entry(np.array([on_glyph(x, y) for x, y in m])) for m in char.medians]

        def costs() -> np.ndarray:
            """Each pixel's distance to each line, counting ink missing along the line's direction as distance."""
            cost = []
            for k, line in enumerate(lines):
                d, _, j = _nearest(points, line)
                seg = np.diff(line, axis=0) if len(line) > 1 else np.zeros((1, 2))
                bins = np.rint(np.arctan2(seg[:, 1], seg[:, 0]) % np.pi / (np.pi / DIRECTIONS)).astype(int) % DIRECTIONS
                want = min(ALONG, 0.7 * float(np.linalg.norm(seg, axis=1).sum()))
                c = d + np.maximum(0, want - runs[bins[j], np.arange(len(points))])
                if keep_apart:
                    c = c + AWAY * (np.maximum(0, low[k] - points) + np.maximum(0, points - high[k])).sum(1)
                cost.append(c)
            return np.stack(cost, 1)

        def nearest() -> np.ndarray:
            """The line each pixel is nearest to."""
            return costs().argmin(1)

        def fit_part(strokes: list[int], mine: np.ndarray) -> None:
            """The part's lines stretched from its box in Make Me a Hanzi onto the box of its pixels."""
            if len(mine) < 20:
                return
            b = frame(strokes)
            (x0, y0), (x1, y1) = np.percentile(mine, 2, axis=0), np.percentile(mine, 98, axis=0)
            fx, fy = (x1 - x0) / max(b.width(), 1), (y1 - y0) / max(b.height(), 1)
            for k in strokes:
                lines[k] = _drop_entry(np.array([(x0 + (x - b.left()) * fx, y0 + (y - b.top()) * fy)
                                                 for x, y in char.medians[k]]))

        if fit_parts:  # each part onto the box of the pixels nearest to its lines
            for _ in range(PART_STEPS):
                near = nearest()
                for strokes in groups.values():
                    fit_part(strokes, points[np.isin(near, strokes)])

        start = [line.copy() for line in lines]
        planned = [_length(line) for line in lines]  # Make Me a Hanzi's lengths, before snapping
        for _ in range(SNAP_STEPS):  # each line onto the pixels nearest to it
            near = nearest()
            lines = [_lengthen(_snap(line, points[near == k], STEP_TURN, STEP_SCALE), ink, run_map)
                     if (near == k).sum() >= 3 else line
                     for k, line in enumerate(lines)]
        if whole:  # each stroke given its own outline, and its line placed again on that alone
            # an outline holds the strokes that have most of their lines in it and cross each
            # other there (艹 holds three); lines merely lying along each other in it were snapped
            # onto the same stroke (both bars of 那 onto the upper one)
            held = np.array([[_inside(line, mask) >= HELD for mask in masks] for line in lines])
            room = [max(1, sum(any(_cross(lines[k], lines[j]) for j in ks if j != k) for k in ks))
                    for ks in (np.flatnonzero(column) for column in held.T)]
            columns = np.repeat(np.arange(len(shapes)), room)
            if len(columns) < n:
                return None, None
            cost = costs()
            mean = np.array([cost[inside].mean(0) if inside.any() else cost.max(0) for inside in insides])
            owners = [set() for _ in shapes]
            for k, s in enumerate(columns[_assign(mean[columns].T)]):
                owners[s].add(k)
            for s, who in enumerate(owners):
                if not who:
                    who.add(int(mean[s].argmin()))

            def own(strokes: list[int]) -> np.ndarray:
                """The pixels of the strokes' outlines; of an outline they share with other strokes,
                only those nearest to their lines."""
                mine = np.zeros(len(points), bool)
                for inside, who in zip(insides, owners):
                    if who & set(strokes):
                        sharers = sorted(who)
                        mine |= inside & np.isin(np.array(sharers)[cost[:, sharers].argmin(1)], strokes)
                return mine

            lines = start
            for strokes in groups.values():  # 口 of 哪 is five times as tall in Noto Serif as in Make Me a Hanzi
                fit_part(strokes, points[own(strokes)])
            cost = costs()
            nearest_line = cost.argmin(1)
            for k in range(n):
                mine = own([k])
                if nearest_only:  # Noto Serif draws 口's top bar with its left side (喜)
                    mine &= nearest_line == k
                mine = points[mine]
                for _ in range(PLACE_STEPS if len(mine) >= 3 else 0):
                    lines[k] = _snap(lines[k], mine, STEP_TURN, STEP_SCALE)
        near = nearest()

        # 2. each outline cut where strokes meet, and each piece given to its strokes
        given: list[tuple[QPainterPath, set[int]]] = []
        grow = QPainterPathStroker()
        grow.setWidth(GROW)
        for shape, parts, cover in zip(shapes, cut, covers):
            takers = []
            for piece, pixels in zip(parts, cover):
                votes = np.bincount(near[pixels], minlength=n)
                if votes.sum():
                    voted = [k for k in range(n) if votes[k] >= BOTH * votes.sum()]
                    if legs and len(voted) > 1:
                        takers.append(_leg_owner(piece, [lines[k] for k in voted], voted))
                    else:
                        takers.append(set(voted) or {int(votes.argmax())})
                else:  # a sliver too thin to cover a pixel's centre
                    c = np.array([piece.boundingRect().center().x(), piece.boundingRect().center().y()])
                    takers.append({min(range(n), key=lambda k: _nearest(c[None], lines[k])[0][0])})
            if all(t == takers[0] for t in takers):  # the outline is one stroke (or one crossing)
                given.append((shape, takers[0]))
                continue
            for piece, t in zip(parts, takers):
                given.append((piece.united(grow.createStroke(piece)).intersected(shape), t))
        plain = [(path, set(t)) for path, t in given]
        gave = _join(given, lines)

        # 3. each stroke's outline, and its centre line fitted to it
        def finish(given: list[tuple[QPainterPath, set[int]]], gave: set[int]) -> Split | None:
            outlines, fitted = [], []
            for k in range(n):
                path = _combine([path for path, t in given if k in t])
                mine = _mask(path)
                if mine.sum() < 3:
                    return None
                py, px = np.nonzero(mine)
                own = np.stack([(px + 0.5) * EM / RASTER, (py + 0.5) * EM / RASTER], 1)
                line = lines[k]
                if whole:  # placed again, now on all of its ink (口's top bar, part of 丨's outline, for 𠃍)
                    for _ in range(PLACE_STEPS):
                        line = _snap(line, own, STEP_TURN, STEP_SCALE)
                    line = _clip(line, own)
                elif k in gave and _length(line) > LENGTHENED * planned[k]:  # cut back to what it has left (郎's
                    line = _clip(line, own)  # dot, its line lengthened over the piece of bar it gave back)
                fitted.append(_fit_ends(_snap(line, own, MAX_TURN, MAX_SCALE), mine, run_map, ink))
                outlines.append(path)
            medians = [[(float(x), float(y)) for x, y in line] for line in fitted]
            return dataclasses.replace(char, medians=medians), outlines

        return finish(plain, set()), (finish(given, gave) if gave else None)

    # An attempt is judged as the checks find it without its serifs given back, since a serif far
    # from its line is often the sign of a poor attempt (吼's first; 街's, where two lines run along
    # 圭's bar). The first attempt sound both without and with its serifs given back is taken; else
    # the first sound without them (with its serifs where they were); else the first sound with them
    # (窗, whose lines were lengthened over the serifs).
    #
    # The split taken, whichever way it was found, is then made again with each stroke's leg its
    # own alone, and that is taken if it is sound too. Judging attempts with legs alone would let
    # through faults that a shared leg had made unsound (号, where the bar took the slant of 丂's ㇉
    # once 𠃍 had 口's top bar).
    #
    # A split is also judged along each line's length (_astray), since the checks above pass a
    # stroke that holds another stroke's ink (喝's 丨 in 日 on the slant of 勹). The first split sound
    # by every check is taken, but only from the splits as sound by the other checks as any found:
    # in 摊, a split sound only with its serifs given back, which gave 隹's top bar to its 丨, passed
    # where those sound both ways did not. Only the split that would be taken is judged along its
    # lines, without its legs alone if it fails with them, and not the attempts it was made from: in
    # 嚼, 妒 and 霞 a line heads elsewhere only before the serifs or legs are given back. Failing all
    # that, the lines are placed on their nearest pixels alone (喜), and failing that too, the first
    # split sound by the other checks is taken: Noto Serif draws some dots and hooks otherwise than
    # Kai (火's first dot curls to the left).
    def sound(plain: Split | None, split: Split | None) -> bool:
        return plain is not None and _sound(*plain, char) and (split is None or _sound(*split, char))

    ways = [(False, False)] + ([(True, True), (True, False)] if len(groups) > 1 else [])
    made: dict[tuple[bool, ...], tuple[Split | None, Split | None]] = {}

    def attempted(*way: bool, legs: bool = False) -> tuple[Split | None, Split | None]:
        """attempt, made once for each way."""
        if (*way, legs) not in made:
            made[(*way, legs)] = attempt(*way, legs=legs)
        return made[(*way, legs)]

    def first_sound(passes: list[tuple[bool, bool]], along: bool) -> Split | None:
        """The first sound split, made in each way with each pass's `whole` and `nearest_only`; with
        `along`, the first whose lines also keep heading where Make Me a Hanzi's do, from the splits
        as sound as any found (None if those all head elsewhere)."""
        def taken(*choices: Split | None) -> Split | None:
            return next((c for c in choices if c is not None and (not along or _sound(*c, char, True))), None)

        tried, heads_elsewhere = [], False
        for whole, nearest_only in passes:
            for fit_parts, keep_apart in ways:
                way = (fit_parts, keep_apart, whole, nearest_only)
                plain, split = attempted(*way)
                if sound(plain, split):
                    legs = attempted(*way, legs=True)
                    if found := taken((legs[1] or legs[0]) if sound(*legs) else None, split or plain):
                        return found
                    heads_elsewhere = True
                tried.append((way, plain, split))
        for which in (0, 1):  # the first sound without its serifs given back, else the first sound with them
            if heads_elsewhere:  # a sounder split was found
                return None
            for way, *pair in tried:
                if pair[which] is not None and _sound(*pair[which], char):
                    legs = attempted(*way, legs=True)[which]
                    if found := taken(legs if legs is not None and _sound(*legs, char) else None, pair[which]):
                        return found
                    heads_elsewhere = True
        return None

    plainly = [(False, False), (True, False)]
    return (first_sound(plainly, True) or first_sound([(True, True)], True)
            or first_sound(plainly, False))


def _join(given: list[tuple[QPainterPath, set[int]]], lines: list[np.ndarray]) -> set[int]:
    """Gives each piece of a stroke's ink cut off from its largest piece to the stroke whose line
    is nearest of those whose own ink touches or covers it. Such a piece is a serif or corner the
    vote gave to a stroke nearby (the shoulder at the top of 木's 丨 to 丿, the triangle ending
    我's long bar to the dot of 戈, the top right corner of 官's 㠯 to the hook of 宀), which would
    show by itself when that stroke is written.

    A piece stays if the stroke's line runs on into it across an earlier stroke, so the gap is
    filled when the stroke is shown (艹's 丨 goes on below the bar, which took the crossing; 车's
    丨 starts above the turn of 𠄌): the line must meet the earlier stroke's line steeply and
    cross it in no more than its width. A line lengthened along another stroke's ink into its
    serif (丿 of 体 up 丨, the bar of 森's right 木 along the left one's) runs along it instead.
    A piece also stays if it is nearly as large as the stroke's largest, since it may be the
    stroke's own (掘's bar of 扌 also took a slightly larger piece of 尸's bar).

    This is done again while pieces move, since a serif may touch only a piece that goes back in
    the same round. Returns the strokes that gave pieces away."""
    masks = [_mask(path) for path, _ in given]
    pixel = EM / RASTER
    gave: set[int] = set()
    for _ in range(JOIN_STEPS):
        inks = [np.any([m for m, (_, t) in zip(masks, given) if k in t] + [np.zeros((RASTER, RASTER), bool)], axis=0)
                for k in range(len(lines))]
        before = np.logical_or.accumulate([np.zeros((RASTER, RASTER), bool)] + inks[:-1])  # the ink of the strokes before each
        kept = [ink.copy() for ink in inks]  # each stroke's ink without its cut-off pieces
        cut_off = []
        for k, line in enumerate(lines):
            numbers = _pieces_of(inks[k])
            found = np.unique(numbers[numbers > 0]).tolist()
            if len(found) < 2:
                continue
            along = _dense(line, 2)
            row, col = (along / pixel).astype(int).clip(0, RASTER - 1).T[::-1]
            on, unfilled = numbers[row, col], ~before[k][row, col]
            steps = np.r_[0, np.linalg.norm(np.diff(along, axis=0), axis=1)]  # from the point before to each

            def across(gap: list[int]) -> bool:
                """Whether the line gets over the gap (its points between two pieces) by crossing an
                earlier stroke's ink: meeting its line steeply, and taking no longer to cross it
                than it is wide (丿 of 集 runs up across 丨 into its shoulder, slanting)."""
                if not gap:
                    return True
                if unfilled[gap].all() or (steps[gap] * unfilled[gap]).sum() > pixel:
                    return False  # over the paper, or a stroke not yet written
                j = max(range(k), key=lambda j: inks[j][row[gap], col[gap]].sum())  # the stroke crossed
                seg = int(_nearest(along[gap[len(gap) // 2]][None], lines[j])[2][0])
                u = along[gap[-1]] - along[gap[0] - 1]
                v = lines[j][min(seg + 1, len(lines[j]) - 1)] - lines[j][seg]
                sine = abs(u[0] * v[1] - u[1] * v[0]) / max(float(np.linalg.norm(u) * np.linalg.norm(v)), 1e-9)
                width = inks[j].sum() * pixel ** 2 / max(float(np.linalg.norm(np.diff(lines[j], axis=0), axis=1).sum()), 1)
                return sine >= np.sin(ACROSS) and steps[gap].sum() * sine <= width

            parent = {c: c for c in found}

            def root(c: int) -> int:
                while parent[c] != c:
                    c = parent[c]
                return c
            last, gap = 0, []  # the piece the line was last in, and its points since
            for s, c in enumerate(on.tolist()):
                if not c:
                    gap.append(s)
                    continue
                if last and c != last and across(gap):
                    parent[root(c)] = root(last)
                last, gap = c, []
            size = {c: int((numbers == c).sum()) for c in found}
            main = max(found, key=size.get)
            for c in found:
                if root(c) != root(main) and size[c] < ALIKE * size[main]:
                    cut_off.append((k, numbers == c))
                    kept[k] &= numbers != c
        moves = []
        for k, piece in cut_off:
            near = _grown(piece, 2 * pixel)
            others = [j for j in range(len(lines)) if j != k and (near & kept[j]).any()]
            if not others:
                continue
            ys, xs = np.nonzero(piece)
            p = np.stack([xs + 0.5, ys + 0.5], 1) * pixel
            j = min(others, key=lambda j: _nearest(p, lines[j])[0].mean())
            moves += [(i, k, j) for i, (m, (_, t)) in enumerate(zip(masks, given))
                      if k in t and 2 * (m & piece).sum() > m.sum() > 0]
        if not moves:
            break
        for i, k, j in moves:
            given[i][1].discard(k)
            given[i][1].add(j)
        gave |= {k for _, k, _ in moves}
    return gave


def _assign(cost: np.ndarray) -> np.ndarray:
    """For each row, a different column, so that the sum of their costs is least (the Hungarian
    method; no more rows than columns)."""
    n, m = cost.shape
    u, v = np.zeros(n + 1), np.zeros(m + 1)
    row_of = np.zeros(m + 1, int)  # the row (from 1) in each column (from 1); 0 for none
    way = np.zeros(m + 1, int)
    for i in range(1, n + 1):
        row_of[0], j0 = i, 0
        least, used = np.full(m + 1, np.inf), np.zeros(m + 1, bool)
        while row_of[j0]:
            used[j0] = True
            i0 = row_of[j0]
            reduced = cost[i0 - 1] - u[i0] - v[1:]
            better = ~used[1:] & (reduced < least[1:])
            least[1:][better], way[1:][better] = reduced[better], j0
            free = np.flatnonzero(~used[1:]) + 1
            j1 = free[least[free].argmin()]
            delta = least[j1]
            u[row_of[used]] += delta
            v[used] -= delta
            least[~used] -= delta
            j0 = j1
        while j0:
            row_of[j0] = row_of[way[j0]]
            j0 = way[j0]
    cols = np.zeros(n, int)
    for j in range(1, m + 1):
        if row_of[j]:
            cols[row_of[j] - 1] = j - 1
    return cols


def _astray(line: np.ndarray, median: np.ndarray) -> float:
    """The longest stretch of the line that heads more than ASKEW away from Make Me a Hanzi's
    centre line, with each step along the one matched in order to a step along the other (dynamic
    time warping), so that a stroke whose parts are longer or shorter in the font than in Make Me a
    Hanzi does not count as heading elsewhere."""
    def headings(points: np.ndarray) -> np.ndarray:
        at = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
        even = np.arange(0, at[-1] + COURSE_STEP, COURSE_STEP).clip(max=at[-1])
        steps = np.diff(np.stack([np.interp(even, at, points[:, 0]), np.interp(even, at, points[:, 1])], 1), axis=0)
        steps = steps[np.linalg.norm(steps, axis=1) > 1e-6]
        return np.arctan2(steps[:, 1], steps[:, 0])

    a, b = headings(line), headings(median)
    if not len(a) or not len(b):
        return 0.0
    turn = np.abs((a[:, None] - b[None, :] + np.pi) % (2 * np.pi) - np.pi)
    total = np.full((len(a) + 1, len(b) + 1), np.inf)  # the least turning of any matching up to each pair of steps
    total[0, 0] = 0
    for i in range(1, len(a) + 1):  # a row at once: a run of steps along the row adds up their turns
        before = turn[i - 1] + np.minimum(total[i - 1, 1:], total[i - 1, :-1])
        along = np.cumsum(turn[i - 1])
        total[i, 1:] = along + np.minimum.accumulate(before - along)
    i, j, run, longest = len(a), len(b), 0, 0
    while i and j:  # back along the matching with least turning
        run = run + 1 if turn[i - 1, j - 1] > ASKEW else 0
        longest = max(longest, run)
        i, j = min(((i - 1, j - 1), (i - 1, j), (i, j - 1)), key=lambda p: total[p])
    return longest * COURSE_STEP


def _sound(char: Character, outlines: list[QPainterPath], printed_char: Character | None = None,
           along: bool = False) -> bool:
    """Whether no two strokes' lines run along each other for more than DOUBLED, no more than
    STRAY of any stroke's ink lies further than FAR from its line, no line runs over the paper
    (further than INK_REACH from any ink) for more than PAPER, and (given Make Me a Hanzi's
    strokes) no line of a stroke longer than a dot (LONG) goes from its start to its end more
    than TURNED degrees from Make Me a Hanzi's (喜's 丨 taking the shape of 𠃍 beside it), nor,
    with `along`, heads elsewhere than Make Me a Hanzi's line for more than ASTRAY of its length
    (_astray)."""
    lines = [np.array(m, float) for m in char.medians]
    for line, median in zip(lines, printed_char.medians if printed_char else ()):
        median = np.array(median, float)
        u, v = line[-1] - line[0], median[-1] - median[0]
        if (np.linalg.norm(np.diff(median, axis=0), axis=1).sum() >= LONG
                and (u @ v < np.cos(np.radians(TURNED)) * np.linalg.norm(u) * np.linalg.norm(v)
                     or along and _astray(line, _drop_entry(median)) > ASTRAY)):
            return False
    on_ink = _grown(np.any([_mask(path) for path in outlines], axis=0), INK_REACH)
    for line in lines:
        along = _dense(line, 4)
        i, j = (along * RASTER / EM).astype(int).clip(0, RASTER - 1).T[::-1]
        if 4 * (~on_ink[i, j]).sum() > PAPER:
            return False
    for i, line in enumerate(lines):
        along = _dense(line, 4)
        steps = np.linalg.norm(np.diff(along, axis=0), axis=1)
        for j, other in enumerate(lines):
            if i != j:
                near = _nearest(along, other)[0] < SHARED
                if steps[near[:-1] & near[1:]].sum() > DOUBLED:
                    return False
    for line, path in zip(lines, outlines):
        py, px = np.nonzero(_mask(path))
        pixels = np.stack([(px + 0.5) * EM / RASTER, (py + 0.5) * EM / RASTER], 1)
        if len(pixels) and (_nearest(pixels, line)[0] > FAR).mean() > STRAY:
            return False
    return True
