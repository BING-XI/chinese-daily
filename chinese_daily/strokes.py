"""Order-independent Chinese stroke matching against Make Me a Hanzi medians.

Checks stroke shape (discrete Fréchet distance) and placement relative to existing strokes,
handles joined corners, split turning strokes, stray parts, nearly-right hints, and messy-stroke
excusal for freehand drawings. Uses a 1024-unit character square with y pointing down (screen
y = 900 - y from Make Me a Hanzi). See docs/writing.md for the stroke-checking rules."""

from __future__ import annotations

import itertools
import math
import random
from collections import deque
from dataclasses import dataclass, field

import numpy as np

Point = tuple[float, float]

SHAPE = 0.55  # normalised Fréchet distance (Hanzi Writer allows 0.4 when tracing)
RESEMBLANCE = 0.25  # a stroke is only taken as printed strokes within this of the one it looks most like
ROTATIONS = [math.pi / 16, math.pi / 32, 0, -math.pi / 32, -math.pi / 16]
FLICK = 0.15  # a hook this share of a stroke's length, made as the pen lands or lifts, may be ignored
ANGLE = 30  # degrees by which the start-to-end direction may differ, after the fit (45 for dots)
PLACE = 100  # mean distance from the printed stroke, in 1024ths of the character, after the fit
SETTLE = 1.25  # a relabelled earlier stroke may lie this much further from its new printed stroke
PRIOR = 0.5  # the box's weight in the fit, in strokes: the character is expected to fill it
LENGTH = (0.5, 2.0)  # drawn ÷ printed length, after the fit (with 40 units' grace for dots)
SCALE = (0.5, 1.25)  # the size of your writing relative to the printed character
ASPECT = 1.4  # how much narrower or wider than printed your writing may be (width ÷ height)
SPILL = 100  # how far the fitted character may stick out of the box
TAP = 40  # a stroke smaller than this across is taken as the pen touching down by accident (is_tap)
PIECE = 12  # a piece of a stroke cut at its corners shorter than this is no stroke
NEARLY = 1.25  # multiplier on place, angle, and length tolerances for a nearly-right stroke
SHAPE_NEARLY = 0.585  # maximum shape distance for a nearly-right stroke
HOOK = 0.3  # a hook is at most this share of its stroke
HOOK_TURN = 60  # degrees by which a stroke turns into its hook
CORNER = 60  # degrees by which a turning stroke (𠃍, ㇇, く) turns at a corner
SOFT_CORNER = 30  # shallower bend tried as a fallback when splitting joined strokes (e.g. 了/子's ㇇ + 亅)
CORNER_LEG = 80  # the shortest part of a stroke on either side of a corner (a kink in a dot is none)
PART_LENGTH = (0.6, 1.6)  # drawn ÷ printed length of a part of a turning stroke written by itself
PART_PLACE = 80  # how far such a part may lie from where it belongs (less than PLACE, and with no SETTLE)
GONE_OVER = PLACE  # how far, on average, a part may lie from its stroke written whole later, to have been gone over (_went_over)
JOIN = 100  # how far the end of one printed stroke may lie from another for the two to meet there (_meet)
REACH = (0.3, 180)  # how far from its end a printed stroke may be met by another: this share of its length, and no further than this
MOST_CORNERS = 3  # the corners, the sharpest, at which a stroke as drawn may be cut into strokes written in one
POINTS = 16  # points compared along each stroke
BEAM = 24  # assignments kept while relabelling
GIVE_SHARE = 1 / 3  # the share of a character's strokes drawn for you before a writing test
# a messy stroke (Writing.messy): a wrong stroke of a character drawn whole, taken as a printed stroke
MESSY_PLACE = 3 * PLACE  # how far it may lie from its printed stroke, after the fit
MESSY_LENGTH = (1 / 3, 3.0)  # drawn ÷ printed length, after the fit (with 40 units' grace, as LENGTH)
MESSY_ANGLE = 45  # degrees by which its start-to-end direction may differ
MESSY_TURN_ANGLE = 75  # wider chord-angle grace for multi-segment turning strokes (e.g. ㄥ, ㇇, 乙)
KAI_FALLBACK_DIFF = 0.30  # when font median diverges this far from Make Me a Hanzi Kai median, allow either shape
DOT = 330  # a printed stroke whose ends lie less than this apart,
DOT_SLANT = (20, 80)  # slanting this many degrees from the horizontal, is a dot: drawn in any direction,
DOT_SHORT = 0.2  # and as short as this share of its length (instead of MESSY_LENGTH's)
CROSSED = (0.2, 60)  # a line goes through a junction at least this share of its length, and this many units, from its nearer end,
THROUGH = 100  # or this many units whatever its length;
APART = (0.15, 40)  # it stops there if less than this share of its length, or this many units, from its end,
APART_MOST = 60  # the share counting up to this many units (between stopping and going through, either way)
MESSY_READINGS = 4  # the most ways of taking one wrong stroke as printed strokes that are tried
MESSY_TRIES = 4000  # the most sets of ways of taking the wrong strokes that are tried together
MAX_RELABEL_CHAIN = 4  # longest augmenting chain of accepted strokes shifted to free a slot for a messy stroke
MAX_RELABEL_CANDIDATES = 24  # cap on relabelling candidates evaluated per messy-rescue pass

@dataclass
class Character:
    ch: str
    outlines: list[str]  # one SVG path per stroke, in Make Me a Hanzi's coordinates (y up)
    medians: list[list[Point]]  # one centre line per stroke, screen coordinates (y down)
    components: list[str] = field(default_factory=list)  # the top-level parts (亻 and 也 for 他)
    parts: list[int | None] = field(default_factory=list)  # each stroke's part, if known
    kai_medians: list[list[Point]] | None = None  # original Make Me a Hanzi medians preserved across font adaptation

    @classmethod
    def from_data(cls, ch: str, outlines: list[str], medians: list[list[list[float]]],
                  parts: dict | None = None) -> "Character":
        parts = parts or {}
        return cls(ch, outlines, [[(x, 900 - y) for x, y in m] for m in medians],
                   parts.get("components", []), parts.get("parts", []))


def strokes_to_give(char: Character) -> set[int]:
    """The strokes to draw for you before a writing test: GIVE_SHARE of them, rounded down, at
    random each time, so that what is left to write changes."""
    n = len(char.medians)
    return set(random.sample(range(n), int(n * GIVE_SHARE)))


def part_strokes(char: Character, part: int | None) -> set[int]:
    """The strokes of one of the character's top-level parts (none for None); for a part Make Me
    a Hanzi leaves unnamed (？), the strokes it gives to no part."""
    if part is None:
        return set()
    if char.components[part] == "？":
        return {k for k, p in enumerate(char.parts) if p is None}
    return {k for k, p in enumerate(char.parts) if p == part}


Frame = tuple[float, float, float, float]  # x scale, y scale, x offset, y offset: writing = scale × printed + offset
IDENTITY: Frame = (1.0, 1.0, 0.0, 0.0)


@dataclass
class Verdict:
    ok: bool
    stroke: int | None = None  # the printed stroke it was taken to be, or to be part of (the last of them, of several written in one)
    reason: str = ""  # why it failed: Wrong shape, Wrong place, Wrong angle, Too short, Too long, Already written
    nearly: str = ""  # for a stroke taken as nearly right, what was out: Wrong place, Wrong shape …
    tap: bool = False  # too short to count at all
    part: bool = False  # taken as part of a turning stroke, the rest of which is still to write


# ---------------------------------------------------------------- geometry
def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _length(points: list[Point]) -> float:
    return sum(_dist(a, b) for a, b in zip(points, points[1:]))


def is_tap(points: list[Point]) -> bool:
    """Whether a stroke is an accidental pen tap: bounding span smaller than TAP, regardless of
    micro-jitter path length while the stylus rests on the screen."""
    if len(points) < 2:
        return True
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return math.hypot(max(xs) - min(xs), max(ys) - min(ys)) < TAP


def _strip_duplicates(points: list[Point]) -> list[Point]:
    out: list[Point] = []
    for p in points:
        if not out or p != out[-1]:
            out.append(p)
    return out


def _resample(points: list[Point], n: int = 30) -> list[Point]:
    """n points spaced evenly along the curve."""
    total = _length(points)
    if total == 0:
        return [points[0]] * n
    step = total / (n - 1)
    out = [points[0]]
    walked, i, here = 0.0, 0, points[0]
    target = step
    while len(out) < n - 1 and i < len(points) - 1:
        nxt = points[i + 1]
        seg = _dist(here, nxt)
        if walked + seg >= target:
            t = (target - walked) / seg if seg else 0
            here = (here[0] + (nxt[0] - here[0]) * t, here[1] + (nxt[1] - here[1]) * t)
            walked = target
            out.append(here)
            target += step
        else:
            walked += seg
            here = nxt
            i += 1
    out.append(points[-1])
    return out


def _subdivide(points: list[Point], max_len: float = 0.05, max_points: int = 200) -> list[Point]:
    if len(points) >= max_points:
        return _resample(points, max_points)
    total = _length(points)
    step = max(max_len, total / max(1, max_points - len(points)))
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        pieces = max(1, math.ceil(_dist(a, b) / step))
        for k in range(1, pieces + 1):
            out.append((a[0] + (b[0] - a[0]) * k / pieces, a[1] + (b[1] - a[1]) * k / pieces))
    return out


def _normalise(points: list[Point]) -> list[Point]:
    """Resampled, centred on its mean, and scaled so its ends (or spread, for looped strokes) lie
    about 1 from the centre."""
    curve = _resample(points)
    mx = sum(p[0] for p in curve) / len(curve)
    my = sum(p[1] for p in curve) / len(curve)
    curve = [(x - mx, y - my) for x, y in curve]
    end_scale = math.sqrt(((curve[0][0] ** 2 + curve[0][1] ** 2) + (curve[-1][0] ** 2 + curve[-1][1] ** 2)) / 2)
    rms = math.sqrt(sum(x * x + y * y for x, y in curve) / len(curve))
    scale = max(end_scale, rms)
    if scale == 0:
        scale = 1.0
    return _subdivide([(x / scale, y / scale) for x, y in curve])


def _rotate(points: list[Point], theta: float) -> list[Point]:
    c, s = math.cos(theta), math.sin(theta)
    return [(x * c - y * s, x * s + y * c) for x, y in points]


def _frechet_arr(pa: np.ndarray, pb: np.ndarray, within: float = math.inf) -> float:
    """Discrete Fréchet distance on (n, 2) float arrays (may return inf if guaranteed > within)."""
    d = np.hypot(pa[:, 0:1] - pb[None, :, 0], pa[:, 1:2] - pb[None, :, 1])
    if within < math.inf and (float(d.min(axis=1).max()) > within or float(d.min(axis=0).max()) > within):
        return math.inf
    rows = d.tolist()
    n = len(rows[0])
    prev = [0.0] * n
    m = 0.0
    for j, v in enumerate(rows[0]):
        if v > m:
            m = v
        prev[j] = m
    for row in rows[1:]:
        cur = [0.0] * n
        v0 = row[0]
        p0 = prev[0]
        c_prev = v0 if v0 > p0 else p0
        cur[0] = c_prev
        row_min = c_prev
        for j in range(1, n):
            p_diag = prev[j - 1]
            p_up = prev[j]
            best_prev = p_diag if p_diag < p_up else p_up
            if c_prev < best_prev:
                best_prev = c_prev
            v = row[j]
            c_prev = v if v > best_prev else best_prev
            cur[j] = c_prev
            if c_prev < row_min:
                row_min = c_prev
        if row_min > within:
            return math.inf
        prev = cur
    return prev[-1]


def _frechet(a: list[Point], b: list[Point], within: float = math.inf) -> float:
    """Discrete Fréchet distance (may return inf if guaranteed > within)."""
    return _frechet_arr(np.asarray(a, dtype=float), np.asarray(b, dtype=float), within)


def _norm_entry(pts: list[Point]) -> tuple[np.ndarray, float, float, float, float, float, float, float, float]:
    arr = np.asarray(pts, dtype=float)
    return (arr, float(arr[0, 0]), float(arr[0, 1]), float(arr[-1, 0]), float(arr[-1, 1]),
            float(arr[:, 0].min()), float(arr[:, 0].max()), float(arr[:, 1].min()), float(arr[:, 1].max()))


def _shape_distance_norm(a_entry, b_rotated: list, within: float = math.inf) -> float:
    pa, a0x, a0y, a1x, a1y, ax0, ax1, ay0, ay1 = a_entry
    best = math.inf
    for pb, b0x, b0y, b1x, b1y, bx0, bx1, by0, by1 in b_rotated:
        limit = within if within < best else best
        if (abs(ax0 - bx0) <= limit and abs(ax1 - bx1) <= limit
                and abs(ay0 - by0) <= limit and abs(ay1 - by1) <= limit
                and math.hypot(a0x - b0x, a0y - b0y) <= limit
                and math.hypot(a1x - b1x, a1y - b1y) <= limit):
            d = _frechet_arr(pa, pb, limit)
            if d < best:
                best = d
    return best


def shape_distance(points: list[Point], median: list[Point], within: float = math.inf) -> float:
    """How different the two curves are in shape alone (0 = the same; Fréchet, normalised). A
    distance over `within` may come back as infinity: a rotation is left out if the two curves'
    first points, or their last, already lie further apart than that, which the Fréchet distance
    cannot be less than. (Checking a stroke compares it with every printed stroke, and most are
    ruled out so.)"""
    a_entry, b = _norm_entry(_normalise(points)), _normalise(median)
    b_rot = [_norm_entry(_rotate(b, theta)) for theta in ROTATIONS]
    return _shape_distance_norm(a_entry, b_rot, within)


def _angle(u, v) -> float:
    nu, nv = math.hypot(*u), math.hypot(*v)
    if not nu or not nv:
        return 180.0
    return math.degrees(math.acos(max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (nu * nv)))))


def _cut(points: list[Point], at: float) -> tuple[list[Point], list[Point]]:
    """The curve split where `at` of its length has been walked."""
    target, walked = at * _length(points), 0.0
    for i, (a, b) in enumerate(zip(points, points[1:])):
        seg = _dist(a, b)
        if walked + seg >= target and seg:
            t = (target - walked) / seg
            mid = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            return points[: i + 1] + [mid], [mid] + points[i + 1 :]
        walked += seg
    return points, points[-1:]


def without_flicks(points: list[Point]) -> list[list[Point]]:
    """The stroke as drawn, and without a sharp hook at either end that is at most FLICK of its
    length (the pen skidding as it lands or lifts)."""
    head, rest = _cut(points, FLICK)
    body, tail = _cut(points, 1 - FLICK)
    at_start = _angle(_sub(head[-1], head[0]), _sub(_cut(rest, 0.3)[0][-1], rest[0])) > 60
    at_end = _angle(_sub(tail[-1], tail[0]), _sub(body[-1], _cut(body, 0.7)[1][0])) > 60
    variants = [points]
    if at_start:
        variants.append(rest)
    if at_end:
        variants.append(body)
    if at_start and at_end:
        variants.append(_cut(rest, (1 - 2 * FLICK) / (1 - FLICK))[0])
    return variants


def without_hook(median: list[Point]) -> list[Point] | None:
    """The printed stroke without the hook at its end (亅, 乚, 戈, 心), or None if it has none: the
    stroke up to its last turn of more than HOOK_TURN degrees that leaves between 7.5% and HOOK
    of it, if what is left goes back up (rising by more than a fifth of its run). A hook going
    down (冖's) is left alone, since in Make Me a Hanzi the end of 口's 𠃍 slants the same way."""
    pts = _resample(median, 41)
    for i in range(37, math.ceil(40 * (1 - HOOK)) - 1, -1):
        dx, dy = _sub(pts[-1], pts[i])
        if -dy > 0.2 * abs(dx) and _angle(_sub(pts[i], pts[i - 8]), (dx, dy)) > HOOK_TURN:
            return pts[: i + 1]
    return None


def _turns(median: list[Point]) -> tuple[list[Point], list[int]]:
    """A printed stroke as 41 evenly spaced points, and which of them are its corners. A corner is
    where it turns by more than CORNER degrees with at least a fifth of it, and CORNER_LEG, before
    and a quarter (and CORNER_LEG) after; a hook at its end (without_hook) is not one."""
    pts = _resample(without_hook(median) or median, 41)
    turns = [(_angle(_sub(pts[i], pts[i - 4]), _sub(pts[i + 4], pts[i])), i) for i in range(8, 31)]
    corners: list[int] = []
    for a, i in turns:
        if (a > CORNER and all(a >= b for b, j in turns if abs(j - i) <= 4) and (not corners or i - corners[-1] > 4)
                and min(_length(pts[: i + 1]), _length(pts[i:])) >= CORNER_LEG):
            corners.append(i)
    return pts, corners


def legs(median: list[Point]) -> list[list[Point]]:
    """What a pen lifted at a corner of a printed turning stroke would leave: the stroke up to
    each of its corners, then from each of them to its end (corners as in _turns)."""
    pts, corners = _turns(median)
    return [pts[: i + 1] for i in corners] + [pts[i:] for i in corners]


def segments(median: list[Point]) -> list[list[Point]]:
    """A printed turning stroke cut at each of its corners (as in _turns: without the hook at its
    end, if it has one); nothing for a stroke that turns no corner."""
    pts, corners = _turns(median)
    cuts = [0, *corners, len(pts) - 1]
    return [pts[a: b + 1] for a, b in zip(cuts, cuts[1:])] if corners else []


def drawn_corners(points: list[Point], angle: float = CORNER, most: int = MOST_CORNERS) -> list[float]:
    """Where a stroke as drawn turns a corner, as shares of its length: a turn of more than `angle`
    degrees, measured over a fifteenth of the stroke either way, and the sharpest within that
    reach; the `most` sharpest of them, in the order drawn."""
    pts = _resample(points, 61)
    turns = sorted(((_angle(_sub(pts[i], pts[i - 4]), _sub(pts[i + 4], pts[i])), i) for i in range(4, 57)),
                   reverse=True)
    found: list[int] = []
    for a, i in turns:
        if a > angle and len(found) < most and all(abs(i - j) > 4 for j in found):
            found.append(i)
    return [i / 60 for i in sorted(found)]


def _pieces(points: list[Point], shares: tuple[float, ...]) -> list[list[Point]]:
    """The curve cut where each of these shares of its length has been walked."""
    out, rest, walked = [], points, 0.0
    for share in shares:
        head, rest = _cut(rest, (share - walked) / (1 - walked))
        out.append(head)
        walked = share
    return out + [rest]


def _nearest(p: np.ndarray, line: np.ndarray) -> tuple[float, float, float]:
    """How far the point lies from the line through these points, how far along the line its
    nearest point is, and the line's length."""
    a, b = line[:-1], line[1:]
    ab = b - a
    seg = np.linalg.norm(ab, axis=1)
    t = np.clip(((p - a) * ab).sum(1) / np.maximum(seg**2, 1e-9), 0, 1)
    gaps = np.linalg.norm(a + t[:, None] * ab - p, axis=1)
    i = int(gaps.argmin())
    return float(gaps[i]), float(seg[:i].sum() + t[i] * seg[i]), float(seg.sum())


def _sub(a: Point, b: Point) -> Point:
    return a[0] - b[0], a[1] - b[1]


def smooth(points: list[Point], n: int = 24) -> list[Point]:
    """n points along the stroke, each averaged with its neighbours (the ends kept), so that the
    jitter of the pen doesn't add length or change the shape."""
    pts = _resample(points, n)
    return [pts[0]] + [
        ((a[0] + b[0] + c[0]) / 3, (a[1] + b[1] + c[1]) / 3) for a, b, c in zip(pts, pts[1:], pts[2:])
    ] + [pts[-1]]


# ---------------------------------------------------------------- fitting
def fit_frame(drawn: np.ndarray, printed: np.ndarray, weights: np.ndarray | None = None) -> Frame:
    """The scale and offset, per axis, that best map the printed points onto the drawn ones
    (weighted least squares; arrays of shape (n, 2) with matching rows). Width and height may be
    scaled differently, by up to ASPECT, unless the printed points barely spread along an axis."""
    w = np.ones(len(drawn)) if weights is None else weights
    total = float(w.sum())
    pm = (w[:, None] * printed).sum(0) / total
    um = (w[:, None] * drawn).sum(0) / total
    pc, uc = printed - pm, drawn - um
    var = float((w[:, None] * pc**2).sum())
    s = float((w[:, None] * pc * uc).sum()) / var if var > 0 else 1.0
    s = min(SCALE[1], max(SCALE[0], s))
    r = math.sqrt(ASPECT)
    scales = []
    for axis in (0, 1):
        v = float((w * pc[:, axis] ** 2).sum())
        a = float((w * pc[:, axis] * uc[:, axis]).sum()) / v if v > total * 60**2 else s
        scales.append(min(SCALE[1], max(SCALE[0], min(s * r, max(s / r, a)))))
    sx, sy = scales
    return sx, sy, float(um[0] - sx * pm[0]), float(um[1] - sy * pm[1])


def undo_frame(points: np.ndarray, frame: Frame) -> np.ndarray:
    sx, sy, dx, dy = frame
    return (points - (dx, dy)) / (sx, sy)


# ---------------------------------------------------------------- crossings (Writing.messy)
Spot = tuple[float, float]  # where a junction lies along a line: the share of its length, and the units, from its nearer end


def _line(points, n: int = 32) -> np.ndarray:
    return np.array(_resample([(float(x), float(y)) for x, y in points], n), dtype=float)


def _walked(line: np.ndarray) -> np.ndarray:
    """How far along the line each of its points lies."""
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])


def crossing(p: np.ndarray, q: np.ndarray) -> tuple[Spot, Spot] | None:
    """Where two lines cross, on each: at their deepest crossing (the one furthest from an end of
    either), or None if they do not cross."""
    if (p[:, 0].max() < q[:, 0].min() or q[:, 0].max() < p[:, 0].min()
            or p[:, 1].max() < q[:, 1].min() or q[:, 1].max() < p[:, 1].min()):
        return None
    lp, lq = _walked(p), _walked(q)
    if lp[-1] <= 0 or lq[-1] <= 0:
        return None
    best, deepest = None, -1.0
    r, s = p[1:] - p[:-1], q[1:] - q[:-1]
    for i in range(len(r)):
        den = r[i, 0] * s[:, 1] - r[i, 1] * s[:, 0]
        qp = q[:-1] - p[i]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (qp[:, 0] * s[:, 1] - qp[:, 1] * s[:, 0]) / den
            u = (qp[:, 0] * r[i, 1] - qp[:, 1] * r[i, 0]) / den
        for j in np.nonzero((np.abs(den) > 1e-9) & (t >= 0) & (t <= 1) & (u >= 0) & (u <= 1))[0]:
            a = lp[i] + t[j] * np.linalg.norm(r[i])
            b = lq[j] + u[j] * np.linalg.norm(s[j])
            a, b = min(a, lp[-1] - a), min(b, lq[-1] - b)
            if min(a / lp[-1], b / lq[-1]) > deepest:
                best, deepest = ((a / lp[-1], a), (b / lq[-1], b)), min(a / lp[-1], b / lq[-1])
    return best


def junction(p: np.ndarray, q: np.ndarray) -> tuple[Spot, Spot] | None:
    """Where two printed strokes meet, on each: where they cross, or else where an end of one comes
    within JOIN of the other (the centre lines of strokes that touch often stop short of each other)."""
    found = crossing(p, q)
    if found:
        return found
    best, gap = None, JOIN
    for x, y, flip in ((p, q, False), (q, p, True)):
        for end in (x[0], x[-1]):
            g, along, length = _nearest(end, y)
            if g <= gap and length > 0:
                spot = (min(along, length - along) / length, min(along, length - along))
                best, gap = ((spot, (0.0, 0.0)) if flip else ((0.0, 0.0), spot)), g
    return best


def _through(spot: Spot) -> bool:
    """Whether a line goes on well past a junction (CROSSED, THROUGH)."""
    return (spot[0] >= CROSSED[0] and spot[1] >= CROSSED[1]) or spot[1] >= THROUGH


def _stops(spot: Spot) -> bool:
    """Whether a line stops at a junction, or barely passes it: within APART's fraction of its
    length (capped at APART_MOST units so long turning strokes do not over-trigger) or within
    APART's absolute unit margin."""
    return not _through(spot) and ((spot[0] < APART[0] and spot[1] < APART_MOST) or spot[1] < APART[1])


def clash(printed: tuple[Spot, Spot] | None, drawn: tuple[Spot, Spot] | None) -> bool:
    """Whether two strokes meet as drawn where print has them otherwise: one passes through the
    other (which goes on past it too) where in print it stops at that one or the two do not meet, or
    they cross in print and as drawn one stops at the other or they do not meet."""
    if drawn:
        for i in (0, 1):
            if _through(drawn[i]) and not _stops(drawn[1 - i]) and (printed is None or _stops(printed[i])):
                return True
    return bool(printed) and all(_through(spot) for spot in printed) and (not drawn or any(_stops(spot) for spot in drawn))


def _ends_meet(a: list[Point], b: list[Point]) -> bool:
    """Whether two printed strokes meet near an end: an end of one within JOIN of the other, no
    further from that one's end than REACH allows (as Writing._meet, at whichever end)."""
    for x, y in ((a, b), (b, a)):
        line = np.asarray(y, dtype=float)
        for end in (np.asarray(x[0], dtype=float), np.asarray(x[-1], dtype=float)):
            gap, along, length = _nearest(end, line)
            if gap <= JOIN and min(along, length - along) <= min(REACH[1], REACH[0] * length):
                return True
    return False


def _is_dot(median: list[Point]) -> bool:
    """Whether a printed stroke counts as a dot for a messy stroke: short (arc length < DOT),
    slanting (DOT_SLANT), and without sharp corners, as 丶 is, and short 丿 and 提 strokes too."""
    if _length(median) >= DOT or segments(median):
        return False
    dx, dy = abs(median[-1][0] - median[0][0]), abs(median[-1][1] - median[0][1])
    return DOT_SLANT[0] <= math.degrees(math.atan2(dy, dx)) <= DOT_SLANT[1]


# ---------------------------------------------------------------- writing
@dataclass
class _Stroke:
    points: np.ndarray  # POINTS evenly spaced points along the stroke as drawn
    fits: dict[int, tuple[np.ndarray, float, float]]  # printed strokes of the same shape: the points
    # and length of the stroke (turned round, or without a flick, if that is what matches) and
    # its shape distance
    hookless: set[int] = field(default_factory=set)  # printed strokes it is like only without their hook
    trimmed: set[int] = field(default_factory=set)  # printed strokes matched using a flick-trimmed variant
    drawn: list[Point] | None = None  # as the pen drew it, once taken (Writing.add); None for a stroke given


@dataclass
class Writing:
    """A character being written from memory: add() each stroke as the pen lifts."""

    char: Character
    strokes: list[_Stroke] = field(default_factory=list)  # accepted, in the order written
    # what each one is taken to be: a printed stroke, or (a number from the count of printed strokes
    # on) a part of a turning one (_parts)
    labels: list[int] = field(default_factory=list)
    frame: Frame = IDENTITY  # where the printed character sits in your writing
    given: frozenset[int] = frozenset()  # printed strokes drawn for you, which count as written
    near: list[bool] = field(default_factory=list)  # whether each stroke was taken as only nearly right
    placed: list[bool] = field(default_factory=list)  # whether each was taken for lying where the box has it (_in_place)
    # strokes taken as parts of a turning stroke, dropped when it was written whole, and no stroke when
    # judged again: wrong, unless messy (messy), as drawn, in the order dropped (_went_over)
    stray: list[list[Point]] = field(default_factory=list)

    def __post_init__(self):
        # what a stroke may be taken as: each printed stroke, then each run of segments of a turning
        # stroke, short of the whole (its printed stroke, first and last segment, and share of the stroke)
        self._medians: list[list[Point]] = list(self.char.medians)
        self._parts: dict[int, tuple[int, int, int, float]] = {}
        self._segments: dict[int, int] = {}
        for k, m in enumerate(self.char.medians):
            found = segments(m)
            if found:
                self._segments[k] = len(found)
            for i in range(len(found)):
                for j in range(i, len(found)):
                    if j - i + 1 < len(found):
                        self._parts[len(self._medians)] = (k, i, j, (j - i + 1) / len(found))
                        self._medians.append(found[i] + [q for seg in found[i + 1: j + 1] for q in seg[1:]])
        self._printed = np.array([_resample(m, POINTS) for m in self._medians], dtype=float)
        self._box = self._printed[: len(self.char.medians)].reshape(-1, 2)  # the character as if it filled the box
        self._lengths = [_length(m) for m in self._medians]
        self._hookless = {k: h for k, m in enumerate(self.char.medians) if (h := without_hook(m))}
        self._hookless_printed = {k: (np.array(_resample(h, POINTS), dtype=float), _length(h))
                                  for k, h in self._hookless.items()}
        self._norm_medians = [[_norm_entry(_rotate(n, theta)) for theta in ROTATIONS]
                              for m in self._medians for n in (_normalise(m),)]
        self._norm_hookless = {k: [_norm_entry(_rotate(n, theta)) for theta in ROTATIONS]
                               for k, h in self._hookless.items() for n in (_normalise(h),)}
        # Preserve original Make Me a Hanzi Kai medians for dot detection and distorted Song radicals (e.g. 口).
        kai = self.char.kai_medians
        self._kai_medians = kai if kai is not None and len(kai) == len(self.char.medians) else None
        self._short_dots: set[int] = set()
        self._kai_alt: dict[int, list[tuple[np.ndarray, np.ndarray]]] = {}
        for k, m in enumerate(self.char.medians):
            km = self._kai_medians[k] if self._kai_medians is not None else None
            if math.dist(m[0], m[-1]) <= 150:
                self._short_dots.add(k)
            if km is not None and k in self._segments:
                k_rot = [_norm_entry(_rotate(_normalise(km), theta)) for theta in ROTATIONS]
                diff = _shape_distance_norm(_norm_entry(_normalise(m)), k_rot, SHAPE_NEARLY)
                if diff > KAI_FALLBACK_DIFF:
                    self._kai_alt[k] = k_rot
        self._printed_lines: dict[tuple[int, bool], np.ndarray] = {}
        self._junctions: dict[tuple[tuple[int, bool], tuple[int, bool]], tuple[Spot, Spot] | None] = {}
        self._ends_meet_cache: dict[tuple[int, int], bool] = {}
        corners = np.array([p for m in self.char.medians for p in m], dtype=float)
        self._extent = (corners.min(0), corners.max(0))
        self._seen: dict = {}  # the strokes and pieces compared during one add(), and their shape distances
        for k in sorted(self.given):  # written exactly as printed, and never taken as another stroke
            self.strokes.append(_Stroke(self._printed[k], {k: (self._printed[k], self._lengths[k], 0.0)}))
            self.labels.append(k)
            self.near.append(False)
            self.placed.append(False)

    @property
    def done(self) -> set[int]:
        """The printed strokes written: whole, or in parts that make up every segment."""
        return self._whole(self.labels)

    def _whole(self, labels: list[int]) -> set[int]:
        covered: dict[int, int] = {}
        for label in labels:
            if label in self._parts:
                k, i, j, _share = self._parts[label]
                covered[k] = covered.get(k, 0) + j - i + 1
        return ({k for k in labels if k not in self._parts}
                | {k for k, n in covered.items() if n == self._segments[k]})

    def _free(self, label: int, labels: list[int]) -> bool:
        """Whether a stroke may still be taken as this, with these taken: not taken itself, and no
        part of a stroke taken whole, the whole of a stroke taken in part, or a part sharing a
        segment with one taken."""
        if label in labels:
            return False
        if label not in self._parts:
            return not any(other in self._parts and self._parts[other][0] == label for other in labels)
        k, i, j, _share = self._parts[label]
        return k not in labels and not any(
            other in self._parts and self._parts[other][0] == k and self._parts[other][1] <= j and i <= self._parts[other][2]
            for other in labels)

    def _open(self, labels, avoid: frozenset[int] | set[int] = frozenset()) -> set[int]:
        """Those of `labels` a new stroke may be taken as."""
        return {k for k in labels if k not in avoid and self._free(k, self.labels)}

    def owners(self) -> list[int]:
        """The printed stroke each stroke written is, or is part of, in the order written."""
        return [self._parts[k][0] if k in self._parts else k for k in self.labels]

    def shares(self) -> list[float]:
        """How much of its printed stroke each stroke written is: 1, or a part's share of the segments."""
        return [self._parts[k][3] if k in self._parts else 1.0 for k in self.labels]

    def part_lines(self) -> list[tuple[int, list[Point], list[list[Point]]]]:
        """The parts written of turning strokes not yet whole: the printed stroke, the printed line
        of the part, and the lines of the rest of the stroke (before the part, and after it)."""
        done, out = self.done, []
        for label in self.labels:
            if label in self._parts and self._parts[label][0] not in done:
                k, i, j, _share = self._parts[label]
                found = segments(self.char.medians[k])
                rest = [[q for n, seg in enumerate(side) for q in seg[bool(n):]] for side in (found[:i], found[j + 1:])]
                out.append((k, self._medians[label], [line for line in rest if line]))
        return out

    @property
    def complete(self) -> bool:
        return len(self.done) == len(self.char.medians)

    @property
    def nearly_right(self) -> int:
        """How many strokes were taken as only nearly right."""
        return sum(self.near)

    def closeness(self) -> list[float]:
        """For each stroke, in the order written, the largest share of one of its limits that it
        uses with the whole character fitted (or with the box as the frame, if that is closer, for
        a stroke taken for where it lies in the box): shape (SHAPE), place (PLACE), angle (ANGLE) or
        length (LENGTH). 1 is at a limit; a nearly
        right stroke goes up to NEARLY, and place can go further once later strokes have moved the
        fit. A stroke written without its hook is at least halfway from 1 to NEARLY, and a stroke
        drawn for you is 0."""
        if not self.strokes:
            return []
        drawn = [s.fits[k][0] for s, k in zip(self.strokes, self.labels)]
        targets = [self._target(s, k) for s, k in zip(self.strokes, self.labels)]
        frame, misplaced = self._fit(drawn, [m for m, _ in targets])
        out = []
        for i, (s, k) in enumerate(zip(self.strokes, self.labels)):
            if k in self.given:
                out.append(0.0)
                continue
            used = self._used(s, k, frame, misplaced[i])
            if self.placed[i]:
                used = min(used, self._used_in_box(s, k))
            x = max(s.fits[k][2] / SHAPE, used)
            out.append(max(x, (1 + NEARLY) / 2) if k in s.hookless else x)
        return out

    def _used(self, stroke: _Stroke, k: int, frame: Frame, misplaced: float) -> float:
        """The largest share of its limit of place, angle or length that the stroke uses as
        printed stroke k, with the printed character at `frame` in your writing and the stroke
        `misplaced` from it once that frame is undone. 1 is at a limit."""
        m, length = self._target(stroke, k)
        part = k in self._parts
        short, long = PART_LENGTH if part else LENGTH
        place = PART_PLACE if part else PLACE
        ratio = (stroke.fits[k][1] / math.sqrt(frame[0] * frame[1]) + 40) / (length + 40)
        if ratio < short:
            stretch = short / max(ratio, 1e-9)
        elif ratio < 1:
            stretch = (1 - ratio) / (1 - short)
        elif ratio <= long:
            stretch = (ratio - 1) / (long - 1)
        else:
            stretch = ratio / long
        u = undo_frame(stroke.fits[k][0], frame)
        turn = _angle(u[-1] - u[0], m[-1] - m[0]) / (ANGLE if part or k not in self._short_dots else 45)
        return max(misplaced / place, turn, stretch)

    def _used_in_box(self, stroke: _Stroke, k: int) -> float:
        """_used, with the box as the frame: the printed character where the pad draws it."""
        gap = float(np.linalg.norm(stroke.fits[k][0] - self._target(stroke, k)[0], axis=1).mean())
        return self._used(stroke, k, IDENTITY, gap)

    def _in_place(self, stroke: _Stroke, avoid: frozenset[int] | set[int] = frozenset()) -> tuple[list[int], Frame] | None:
        """The labels and frame with the stroke taken as a printed stroke of its shape not yet
        written that it lies on in the box itself, within the limits of place, angle and length;
        None if there is none. The pad draws hints and right strokes where they are in the box, so
        a stroke written there is right even when the strokes before it have made the fit of your
        writing go wrong (着 begun with its third horizontal, taken for one inside 目). Tried only
        for a stroke that is not even nearly right against the fit."""
        fits = {k: used for k in self._open(stroke.fits, avoid) if (used := self._used_in_box(stroke, k)) <= 1}
        if not fits:
            return None
        strokes, labels = self.strokes + [stroke], self.labels + [min(fits, key=fits.get)]
        frame, _ = self._fit([s.fits[k][0] for s, k in zip(strokes, labels)],
                             [self._target(s, k)[0] for s, k in zip(strokes, labels)])
        return labels, frame

    def add(self, points: list[Point]) -> Verdict:
        pts = _strip_duplicates(points)
        if is_tap(pts):
            return Verdict(False, tap=True)
        self._seen = {}
        before = list(self.strokes)
        saved = self._state()
        # Try a strict single stroke first; if it only matched by trimming a 15% flick or via a
        # loose fallback (nearly right / box-placed), prefer a strict multi-stroke split so joined
        # strokes (such as ㇇ + 亅 in 好) are not swallowed as one stroke. Parts are tried last.
        verdict = self._take(pts, strict=True)
        if (verdict is not None and len(self.strokes) == len(before) + 1
                and self.labels[-1] in self.strokes[-1].trimmed):
            taken_state = self._state()
            self._restore(saved)
            if not self._has_untrimmed_fit(smooth(pts)):
                split = self._several(pts, strict=True)
                if split is not None:
                    verdict = split
                else:
                    self._restore(taken_state)
            else:
                self._restore(taken_state)
        if verdict is None:
            loose = self._take(pts, loose_only=True)
            if loose is not None:
                loose_state = self._state()
                self._restore(saved)
                verdict = self._several(pts, strict=True)
                if verdict is None:
                    self._restore(loose_state)
                    verdict = loose
            else:
                verdict = (self._several(pts) or self._take(pts, parts=True)
                           or Verdict(False, reason=self._why(self._stroke(smooth(pts)))))
        if verdict.ok:
            self._taken(before, list(points))
        return verdict

    def _taken(self, before: list[_Stroke], drawn: list[Point], avoid: frozenset[int] | set[int] = frozenset()) -> None:
        """Once a stroke drawn so (`drawn`) is taken, with `before` the strokes written until then: the
        strokes taken for it are marked as drawn so, and those it dropped, as parts of a turning stroke
        it is taken as whole (_over_parts), are judged again (_went_over)."""
        known = {id(s) for s in before}
        for s in self.strokes:
            if id(s) not in known:
                s.drawn = drawn
        kept = {id(s) for s in self.strokes}
        dropped = [s for s in before if id(s) not in kept]
        if dropped:
            self._went_over(dropped, self.strokes[-1].points, avoid)

    def _went_over(self, dropped: list[_Stroke], line: np.ndarray, avoid: frozenset[int] | set[int] = frozenset()) -> None:
        """The strokes taken as parts of a turning stroke and dropped when it was written whole (`line`,
        its points as drawn): one that lies along it, on average within GONE_OVER of it at the size of
        the printed character, was gone over, and stays dropped, uncounted. Another was some other
        stroke: it is judged again, as if drawn now, but never as a printed stroke to `avoid`, and is
        wrong (stray) if it is no stroke then."""
        scale = math.sqrt(self.frame[0] * self.frame[1])
        for s in dropped:
            if s.drawn is None or np.mean([_nearest(p, line)[0] for p in s.points]) / scale <= GONE_OVER:
                continue
            before, pts = list(self.strokes), _strip_duplicates(s.drawn)
            if self._take(pts, avoid=avoid) or self._take(pts, avoid=avoid, parts=True):
                self._taken(before, s.drawn, avoid)
            else:
                self.stray.append(s.drawn)

    def _take(self, pts: list[Point], relabel: bool = True, avoid: frozenset[int] | set[int] = frozenset(),
              parts: bool = False, strict: bool = False, loose_only: bool = False) -> Verdict | None:
        """The stroke taken as a printed stroke not yet written, if it is right, nearly right, or
        lies where the box has one (see docs/writing.md); without `relabel`, only with every
        earlier stroke taken as it was; never as one of the printed strokes to `avoid`. With
        `parts`, taken as a part of a turning stroke instead, or as a whole stroke with an earlier
        stroke now taken as a part: only if it is right (a part is never nearly right, or taken
        for its place in the box alone). `strict` tries only exact matches (_assign and _over_parts);
        `loose_only` skips those and tries only nearly-right and box-placed fallbacks."""
        pts = smooth(pts)
        stroke = self._stroke(pts)
        found, nearly, placed = None, "", False
        if not loose_only:
            found = self._assign(stroke, relabel=relabel, avoid=avoid, parts=parts)
        if not found and not parts and not strict:  # nearly right: open printed strokes within NEARLY times the limits
            loose = self._stroke(pts, SHAPE_NEARLY)
            candidates = self._open(loose.fits, avoid | self._parts.keys())  # a part is right or wrong, never nearly
            best = None
            for k in sorted(candidates, key=lambda k: loose.fits[k][2]):
                checked = self._check(self.strokes + [loose], self.labels + [k], loose=NEARLY)
                if checked and (best is None or checked[0] < best[0]):
                    best = checked
            if best:
                found = best[1], best[2]
                stroke, nearly = loose, self._what_was_out(loose, found[0])
        if not found and not parts and not strict:
            found = self._in_place(stroke, avoid | self._parts.keys())
            placed = bool(found)
        if not found and relabel and not parts and not loose_only:
            found = self._over_parts(stroke, avoid=avoid)
        if found:
            self.labels, self.frame = found
            self.strokes.append(stroke)
            self.near.append(bool(nearly))
            self.placed.append(placed)
            k = self.owners()[-1]
            return Verdict(True, k, nearly=nearly, part=k not in self.done)
        return None

    def _has_untrimmed_fit(self, pts: list[Point]) -> bool:
        """Whether `pts` (already smoothed) strictly matches any open whole printed stroke without flick trimming."""
        raw = [pts, pts[::-1]]
        norm_raw = [_norm_entry(_normalise(v)) for v in raw]
        whole = len(self.char.medians)
        shapes = [min((_shape_distance_norm(nv, b, SHAPE), i) for i, nv in enumerate(norm_raw))
                  for b in self._norm_medians[:whole]]
        limit = min(SHAPE, min(shapes)[0] + RESEMBLANCE)
        fits = {
            k: (np.array(_resample(raw[v], POINTS), dtype=float), _length(raw[v]), d)
            for k, (d, v) in enumerate(shapes)
            if d <= limit
        }
        probe = _Stroke(np.array(_resample(pts, POINTS), dtype=float), fits)
        return self._assign(probe, relabel=True, avoid=frozenset(), parts=False) is not None

    def _over_parts(self, stroke: _Stroke, avoid: frozenset[int] | set[int] = frozenset()) -> tuple[list[int], Frame] | None:
        """The labels and frame with the stroke taken as a turning stroke written in part before,
        whole: the parts written of it are dropped, uncounted, if the stroke is right without them."""
        done = self.done
        best = None
        for k in stroke.fits:
            if k in self._parts or k in avoid or k in done:
                continue
            mine = [n for n, label in enumerate(self.labels) if label in self._parts and self._parts[label][0] == k]
            if not mine:
                continue
            keep = [n for n in range(len(self.labels)) if n not in mine]
            strokes, labels = [self.strokes[n] for n in keep], [self.labels[n] for n in keep]
            # judged as _check judges a new stroke, the kept strokes as they were taken
            fault, cost, frame = self._fault(strokes + [stroke], labels + [k], given=labels)
            if not fault and (best is None or cost < best[0]):
                best = (cost, keep, strokes, labels + [k], frame)
        if best is None:
            return None
        _cost, keep, strokes, new_labels, frame = best
        self.strokes, self.near, self.placed = strokes, [self.near[n] for n in keep], [self.placed[n] for n in keep]
        return new_labels, frame

    def _several(self, pts: list[Point], strict: bool = False) -> Verdict | None:
        """Several strokes written in one, the pen kept down round the corners where they meet: the
        stroke cut at corners of its own (drawn_corners; at as few as will do), and its pieces
        taken (_in_one), first in the order drawn and then the other way. Falls back to shallower
        bends (SOFT_CORNER) when no split at sharp corners matches."""
        shape_limit = SHAPE if strict else SHAPE_NEARLY

        def try_cuts(corners: list[float], tried: frozenset[float] = frozenset()) -> Verdict | None:
            for n in range(1, len(corners) + 1):
                for cuts in itertools.combinations(corners, n):
                    if tried and all(c in tried for c in cuts):
                        continue
                    pieces = _pieces(pts, cuts)
                    if any(len(p) < 2 or _length(p) < PIECE for p in pieces):
                        continue
                    if any(not self._open(self._stroke(smooth(p), shape_limit).fits, self._parts) for p in pieces):
                        continue  # a piece like no stroke not yet written
                    for order in (range(len(pieces)), range(len(pieces) - 1, -1, -1)):
                        before = self._state()
                        verdict = self._in_one(pieces, list(order), strict=strict)
                        if verdict:
                            return verdict
                        self._restore(before)
            return None

        sharp = drawn_corners(pts)
        verdict = try_cuts(sharp)
        if verdict is None:
            soft = drawn_corners(pts, SOFT_CORNER, MOST_CORNERS + 1)
            if len(soft) > len(sharp):
                verdict = try_cuts(soft, frozenset(sharp))
        return verdict

    def _state(self):
        return list(self.strokes), list(self.labels), self.frame, list(self.near), list(self.placed)

    def _restore(self, state) -> None:
        self.strokes, self.labels, self.frame, self.near, self.placed = (
            list(state[0]), list(state[1]), state[2], list(state[3]), list(state[4]))

    def _in_one(self, pieces: list[list[Point]], order: list[int], strict: bool = False) -> Verdict | None:
        """The pieces of one stroke, placed in this order: each taken as a stroke by itself (_take,
        the earlier strokes left as they were taken; as each printed stroke it can be, the likeliest
        first), so that the printed strokes meet at each cut (_meet). With `strict`, every piece must
        pass within the strict limits (1.0); otherwise pieces may lie within NEARLY times the limits
        with the character fitted once to everything written. None if the pieces cannot be placed so;
        the state is then as it was."""
        where: dict[int, int] = {}  # each piece's place among self.strokes
        got: list[Verdict] = []

        def meets(i: int) -> bool:
            return all(self._meet(self._target(self.strokes[where[a]], self.labels[where[a]])[0],
                                  self._target(self.strokes[where[a + 1]], self.labels[where[a + 1]])[0], pieces[a][-1])
                       for a in (i - 1, i) if a in where and a + 1 in where)

        def together() -> bool:
            targets = [self._target(s, k)[0] for s, k in zip(self.strokes, self.labels)]
            frame, misplaced = self._fit([s.fits[k][0] for s, k in zip(self.strokes, self.labels)], targets)
            limit = 1.0 if strict else NEARLY
            return all(self._used(self.strokes[w], self.labels[w], frame, misplaced[w]) <= limit for w in where.values())

        def place(n: int) -> bool:
            if n == len(order):
                return together()
            i, avoid, before = order[n], set(self._parts), self._state()  # whole strokes only
            while True:
                verdict = self._take(pieces[i], relabel=False, avoid=avoid, strict=strict)
                if verdict is None:
                    return False
                where[i] = len(self.strokes) - 1
                got.append(verdict)
                if meets(i) and place(n + 1):
                    return True
                avoid.add(self.labels[where[i]])
                self._restore(before)
                del where[i]
                got.pop()

        if not place(0):
            return None
        return Verdict(True, self.labels[max(where.values())], nearly=next((v.nearly for v in got if v.nearly), ""))

    def _meet(self, a: np.ndarray, b: np.ndarray, joint: Point) -> bool:
        """Whether two printed strokes meet where the pen went from one to the other, at `joint` in
        your writing: the end of one of them lies within JOIN of the other, nearest to it at a point
        no further from its end there than REACH allows (女's 撇 begins a little above the end of its
        rising stroke, and 文's a quarter of the bar from its end; 王's upright meets the middle of
        its bar, which is no corner)."""
        at = undo_frame(np.array(joint, dtype=float), self.frame)
        a = a if np.linalg.norm(a[-1] - at) <= np.linalg.norm(a[0] - at) else a[::-1]  # ending at the joint
        b = b if np.linalg.norm(b[0] - at) <= np.linalg.norm(b[-1] - at) else b[::-1]  # starting there

        def near(end: np.ndarray, line: np.ndarray) -> bool:  # a line that starts at the joint
            gap, along, length = _nearest(end, line)
            return gap <= JOIN and along <= min(REACH[1], REACH[0] * length)

        return near(a[-1], b) or near(b[0], a[::-1])

    def _what_was_out(self, stroke: _Stroke, labels: list[int]) -> str:
        """For a stroke taken as nearly right, the check it would have failed."""
        if labels[-1] in stroke.hookless:
            return "No hook"
        if stroke.fits[labels[-1]][2] > SHAPE:
            return "Wrong shape"
        fault = self._fault(self.strokes + [stroke], labels)[0]
        return {"short": "Too short", "long": "Too long", "angle": "Wrong angle", "place": "Wrong place",
                "spill": "Wrong place"}.get(fault, "")

    # The new stroke keeps every earlier label if it can; otherwise earlier strokes are
    # relabelled (a beam search over assignments in the order written).
    def _assign(self, new: _Stroke, loose: float = 1.0, relabel: bool = True,
                avoid: frozenset[int] | set[int] = frozenset(), parts: bool = False) -> tuple[list[int], Frame] | None:
        best = None
        for k in self._open(new.fits, avoid if parts else avoid | self._parts.keys()):
            found = self._check(self.strokes + [new], self.labels + [k], loose=loose)
            if found and (best is None or found[0] < best[0]):
                best = found
        if best is None and self.strokes and relabel:
            best = self._relabel(self.strokes + [new], loose, parts, avoid)
        if best is None:
            return None
        _, labels, frame = best
        return labels, frame

    def _relabel(self, strokes: list[_Stroke], loose: float = 1.0, parts: bool = False,
                 avoid: frozenset[int] | set[int] = frozenset()):
        """Without `parts`, no stroke is newly taken as a part (one taken as a part stays so, or
        becomes a whole stroke); no stroke is taken as one of `avoid` (those a messy stroke is
        taken as, for a stroke judged again: _went_over)."""
        beam: list[tuple[float, list[int]]] = [(0.0, [])]
        for i, s in enumerate(strokes):
            grown = []
            for _, labels in beam:
                for k in s.fits:
                    if k in avoid or not self._free(k, labels) or (
                            k in self._parts and not parts and not (i < len(self.labels) and self.labels[i] == k)):
                        continue
                    found = self._check(strokes[: i + 1], labels + [k], final=i == len(strokes) - 1, loose=loose)
                    if found:
                        grown.append((found[0], labels + [k]))
            if not grown:
                return None
            grown.sort(key=lambda g: g[0])
            beam = grown[:BEAM]
        labels = beam[0][1]
        return self._check(strokes, labels, loose=loose)

    def _check(self, strokes: list[_Stroke], labels: list[int], final: bool = True, loose: float = 1.0):
        """(cost, labels, frame) if the strokes can be taken as these printed strokes, else None;
        `loose` widens the limits (NEARLY for a nearly right stroke)."""
        fault, cost, frame = self._fault(strokes, labels, final, loose)
        return None if fault else (cost, labels, frame)

    def _target(self, stroke: _Stroke, k: int) -> tuple[np.ndarray, float]:
        """The points and length of printed stroke k as the stroke is checked against it: without
        its hook if the stroke has none."""
        if k in stroke.hookless:
            return self._hookless_printed[k]
        return self._printed[k], self._lengths[k]

    def _fit(self, drawn: list[np.ndarray], targets: list[np.ndarray]) -> tuple[Frame, np.ndarray]:
        """The frame of your writing, and how far each stroke lies from the printed stroke it is
        taken as (`targets`) once it is undone. Strokes (and the box) that lie further than PLACE
        count for less, so the fit settles on what most of the strokes agree on."""
        n = len(targets)
        points = np.concatenate(drawn + [self._box])
        printed = np.concatenate(targets + [self._box])
        stroke_weights, box_weight = np.ones(n), PRIOR
        for _ in range(5):
            weights = np.concatenate(
                [np.repeat(stroke_weights, POINTS), np.full(len(self._box), box_weight / len(self.char.medians))]
            )
            frame = fit_frame(points, printed, weights)
            undone = undo_frame(points, frame)
            gaps = np.linalg.norm(undone - printed, axis=1)
            misplaced = gaps[: n * POINTS].reshape(n, POINTS).mean(1)
            box_gap = float(gaps[n * POINTS :].mean())
            stroke_weights = np.minimum(1.0, (PLACE / np.maximum(misplaced, 1e-9)) ** 2)
            box_weight = PRIOR * min(1.0, (PLACE / max(box_gap, 1e-9)) ** 2)
        return frame, misplaced

    def _fault(self, strokes: list[_Stroke], labels: list[int], final: bool = True, loose: float = 1.0,
               given: list[int] | None = None):
        """What is wrong with taking the strokes as these printed strokes: "spill", "short",
        "long", "angle", "place" or "". Judged are the new stroke (the last, when `final`),
        held to PLACE, and any earlier stroke given a different label, held to PLACE × SETTLE;
        the rest were accepted already. The cost is the mean misplacement, capped per stroke."""
        drawn = [s.fits[k][0] for s, k in zip(strokes, labels)]
        targets = [self._target(s, k) for s, k in zip(strokes, labels)]
        frame, misplaced = self._fit(drawn, [t[0] for t in targets])
        sx, sy, dx, dy = frame
        low, high = self._extent
        if min(sx * low[0] + dx, sy * low[1] + dy) < -SPILL or max(sx * high[0] + dx, sy * high[1] + dy) > 1024 + SPILL:
            return "spill", 0.0, frame
        was = self.labels if given is None else given  # what the earlier strokes were taken as
        judged = {i: PLACE * SETTLE * loose for i, k in enumerate(labels[: len(was)]) if k != was[i]}
        if final:
            judged[len(labels) - 1] = PLACE * loose
        scale = math.sqrt(sx * sy)
        for i, limit in judged.items():
            s, k = strokes[i], labels[i]
            m, length = targets[i]
            ratio = (s.fits[k][1] / scale + 40) / (length + 40)
            part = k in self._parts  # held to closer limits: a short straight line is easily like one
            short, long = PART_LENGTH if part else LENGTH
            if ratio < short / loose:
                return "short", 0.0, frame
            if ratio > long * loose:
                return "long", 0.0, frame
            u = undo_frame(drawn[i], frame)
            if _angle(u[-1] - u[0], m[-1] - m[0]) > (ANGLE if part or k not in self._short_dots else 45) * loose:
                return "angle", 0.0, frame
            if misplaced[i] > (min(limit, PART_PLACE) if part else limit):
                return "place", 0.0, frame
        return "", float(np.minimum(misplaced, 2 * PLACE).mean()), frame

    def _stroke(self, pts: list[Point], shape: float = SHAPE, whole_only: bool = False) -> _Stroke:
        """The drawn stroke, with the printed strokes it may be: those within `shape` of it. With
        a shape limit beyond SHAPE (a nearly right stroke), a printed stroke ending in a hook is
        also compared without its hook. Resemblance floor is measured against open strokes so
        already-written straight strokes do not block open turning/dot strokes."""
        key = (len(pts), pts[0], pts[len(pts) // 2], pts[-1])
        open_sig = frozenset(self.labels)
        cache_key = (shape, key, whole_only, open_sig)
        if cache_key in self._seen:
            return self._seen[cache_key]
        if whole_only and (shape, key, False, open_sig) in self._seen:
            return self._seen[shape, key, False, open_sig]

        def closest(norm_variants, b_rotated):  # exact up to SHAPE_NEARLY, the furthest any stroke is taken from
            return min((_shape_distance_norm(nv, b_rotated, SHAPE_NEARLY), i)
                       for i, nv in enumerate(norm_variants))

        whole = len(self.char.medians)
        if key not in self._seen:
            variants = without_flicks(pts)
            variants += [v[::-1] for v in variants]  # either way round
            norm_variants = [_norm_entry(_normalise(v)) for v in variants]
            base = []
            for k, b in enumerate(self._norm_medians[:whole]):
                best_k = closest(norm_variants, b)
                if k in self._kai_alt and best_k[0] > 0.05:
                    alt = closest(norm_variants, self._kai_alt[k])
                    if alt < best_k:
                        best_k = alt
                base.append(best_k)
            if not whole_only:
                base += [closest(norm_variants, b) for b in self._norm_medians[whole:]]
            self._seen[key] = variants, norm_variants, base
        else:
            variants, norm_variants, base = self._seen[key]
            if not whole_only and len(base) < len(self._norm_medians):
                base = base + [closest(norm_variants, b) for b in self._norm_medians[len(base):]]
                self._seen[key] = variants, norm_variants, base
        shapes = list(base[:whole] if whole_only else base)
        hookless = set()
        if shape > SHAPE:
            for k, b_rot in self._norm_hookless.items():  # only if the whole stroke is too far off
                if shapes[k][0] > shape and (without := closest(norm_variants, b_rot)) < shapes[k]:
                    shapes[k] = without
                    hookless.add(k)
        # Measure resemblance against OPEN strokes so already-written straight strokes cannot lock out open strokes.
        open_whole = [shapes[k][0] for k in range(whole) if self._free(k, self.labels)]
        open_all = [shapes[k][0] for k in range(len(shapes)) if self._free(k, self.labels)]
        min_whole = min(open_whole) if open_whole else min(shapes[:whole])[0]
        min_all = min(open_all) if open_all else min(shapes)[0]
        limits = [min(shape, min_whole + RESEMBLANCE), min(shape, min_all + RESEMBLANCE)]
        fits = {
            k: (np.array(_resample(variants[v], POINTS), dtype=float), _length(variants[v]), d)
            for k, (d, v) in enumerate(shapes)
            if d <= limits[k >= whole]
        }
        n_base = len(variants) // 2
        trimmed = {k for k, (_d, v) in enumerate(shapes) if k in fits and v % n_base != 0}
        self._seen[cache_key] = _Stroke(np.array(_resample(pts, POINTS), dtype=float), fits,
                                        hookless & fits.keys(), trimmed)
        return self._seen[cache_key]

    def _already(self, stroke: _Stroke) -> bool:
        """Whether the stroke is the same as a stroke already written, in the same place."""
        if self.strokes:
            undone = undo_frame(stroke.points, self.frame)
            for k in self.done | set(self.labels):
                gap = min(np.linalg.norm(u - self._printed[k], axis=1).mean() for u in (undone, undone[::-1]))
                if gap <= PLACE:
                    return True
        return False

    def _why(self, stroke: _Stroke) -> str:
        if self._already(stroke):
            return "Already written"
        candidates = self._open(stroke.fits)
        if not candidates:
            return "Wrong shape"
        pool = (candidates - self._parts.keys()) or candidates
        best = None
        for k in pool:
            fault, _cost, frame = self._fault(self.strokes + [stroke], self.labels + [k])
            m, _length = self._target(stroke, k)
            misplaced = float(np.linalg.norm(undo_frame(stroke.fits[k][0], frame) - m, axis=1).mean())
            rank = (self._used(stroke, k, frame, misplaced), stroke.fits[k][2])
            if best is None or rank < best[0]:
                best = (rank, fault)
        return {"short": "Too short", "long": "Too long", "angle": "Wrong angle"}.get(best[1], "Wrong place")

    def _printed_line(self, k: int, hookless: bool = False) -> np.ndarray:
        key = (k, hookless)
        if key not in self._printed_lines:
            pts = self._hookless[k] if hookless and k in self._hookless else self._medians[k]
            self._printed_lines[key] = _line(pts)
        return self._printed_lines[key]

    def _printed_junction(self, a: tuple[int, bool], b: tuple[int, bool]) -> tuple[Spot, Spot] | None:
        key = (a, b)
        if key not in self._junctions:
            self._junctions[key] = junction(self._printed_line(*a), self._printed_line(*b))
        return self._junctions[key]

    def _strokes_meet(self, a: int, b: int) -> bool:
        key = (a, b) if a < b else (b, a)
        if key not in self._ends_meet_cache:
            self._ends_meet_cache[key] = _ends_meet(self.char.medians[a], self.char.medians[b])
        return self._ends_meet_cache[key]

    def messy(self, wrong: list[list[Point]], *, relax_clash: bool = False) -> dict[int, list[int]]:
        """Identify which rejected strokes (in drawn order) qualify as messy rather than wrong:
        maps each stroke index to the printed stroke indices it covers (see docs/writing.md).
        When a messy stroke covers a turning stroke previously matched in part, `_drop_parts`
        releases those parts; any released stroke that no longer matches joins `stray` and is
        re-checked for messiness, indexed after `wrong` in `stray` order. `relax_clash`: skip
        borderline junction clashes when OCR confirms the character at high confidence with the
        exact expected stroke count."""
        since = len(self.stray)
        dropped_owners: set[int] = set()
        committed_found: dict[int, list[int]] = {}
        committed_state = self._state()
        committed_stray_len = len(self.stray)
        found: dict[int, list[int]] = {}
        for _ in range(len(self.char.medians) + 1):  # each round takes a part back, of which there are few
            had = len(self.stray)
            pool = wrong + self.stray[since:]
            required = dropped_owners - self.done
            raw_found = (self._messy(pool, required=required, relax_clash=True)
                         if relax_clash else self._messy(pool, required=required))
            part_completed = {self._parts[k][0] for ks in raw_found.values() for k in ks if k in self._parts}
            found = {i: [self._parts[k][0] if k in self._parts else k for k in ks] for i, ks in raw_found.items()}
            taken = {k for ks in found.values() for k in ks}
            if required and not required <= taken:
                self._restore(committed_state)
                del self.stray[committed_stray_len:]
                return committed_found
            part_owners = {self._parts[label][0] for label in self.labels if label in self._parts}
            to_drop = (taken & part_owners) - part_completed
            if not to_drop:
                return self._relabel_for_messy(pool, found, required, relax_clash=relax_clash)
            avoid = taken | {label for label, (k, *_rest) in self._parts.items() if k in taken}
            for i, ks in found.items():
                drop_ks = {k for k in ks if k in to_drop}
                if drop_ks:
                    line = np.array(_resample(smooth(_strip_duplicates(pool[i])), POINTS), dtype=float)
                    self._drop_parts(drop_ks, line, avoid)
            dropped_owners |= to_drop
            committed_found = found
            committed_state = self._state()
            committed_stray_len = len(self.stray)
            if len(self.stray) == had:
                break
        return self._relabel_for_messy(wrong + self.stray[since:], found, dropped_owners - self.done,
                                       relax_clash=relax_clash)

    def _relabel_for_messy(self, pool: list[list[Point]], found: dict[int, list[int]],
                           required: frozenset[int] | set[int], *, relax_clash: bool = False) -> dict[int, list[int]]:
        """When unmatched rejected strokes and uncovered printed strokes remain, try shifting a
        short augmenting chain of accepted whole strokes (e.g. parallel sweeps in 家 that shifted
        one slot during the strict pass while a stroke was set aside) if every shifted accepted
        stroke still passes `_fault` and `_messy` strictly covers more printed strokes."""
        whole = len(self.char.medians)
        for _ in range(len(pool)):
            done = self.done
            part_owners = {self._parts[label][0] for label in self.labels if label in self._parts}
            covered = {k for ks in found.values() for k in ks}
            still_open = [k for k in range(whole) if k not in done and k not in covered and k not in part_owners]
            unmatched = [i for i in range(len(pool))
                         if i not in found and not is_tap(_strip_duplicates(pool[i]))]
            if not still_open or not unmatched:
                break
            holder = {
                k: idx for idx, k in enumerate(self.labels)
                if k not in self._parts and k not in self.given
            }
            if not holder:
                break
            open_set = set(still_open)
            dots = {
                k for k in holder
                if _is_dot(self.char.medians[k])
                or (self._kai_medians is not None and _is_dot(self._kai_medians[k]))
            }
            candidates: list[list[int]] = []
            seen: set[tuple[int, ...]] = set()
            for ui in unmatched:
                pts = smooth(_strip_duplicates([(float(p[0]), float(p[1])) for p in pool[ui]]))
                if len(pts) < 2:
                    continue
                su = self._stroke(pts, SHAPE_NEARLY, whole_only=True)
                starts = [k for k in holder if k in su.fits or k in dots]
                q: deque[list[int]] = deque([holder[k]] for k in starts)
                while q and len(candidates) < MAX_RELABEL_CANDIDATES:
                    path = q.popleft()
                    last_idx = path[-1]
                    s_last = self.strokes[last_idx]
                    for alt_k in s_last.fits:
                        if alt_k in self._parts or alt_k in self.given or alt_k == self.labels[last_idx]:
                            continue
                        if alt_k in open_set:
                            nl = list(self.labels)
                            for a, b in zip(path, path[1:]):
                                nl[a] = self.labels[b]
                            nl[path[-1]] = alt_k
                            key = tuple(nl)
                            if key not in seen:
                                seen.add(key)
                                candidates.append(nl)
                                if len(candidates) >= MAX_RELABEL_CANDIDATES:
                                    break
                        elif len(path) < MAX_RELABEL_CHAIN and alt_k in holder and holder[alt_k] not in path:
                            q.append(path + [holder[alt_k]])
            if not candidates:
                break
            orig_state = self._state()
            old_labels = list(self.labels)
            old_cover = len(covered)
            old_size = len(found)
            best = None
            for nl in candidates:
                fault, cost, new_frame = self._fault(self.strokes, nl, final=False, loose=1.0, given=old_labels)
                if fault:
                    continue
                self.labels, self.frame = nl, new_frame
                raw_new = (self._messy(pool, required=required, relax_clash=True)
                           if relax_clash else self._messy(pool, required=required))
                new_found = {i: [self._parts[k][0] if k in self._parts else k for k in ks]
                             for i, ks in raw_new.items()}
                new_covered = {k for ks in new_found.values() for k in ks}
                self._restore(orig_state)
                if (len(new_covered) > old_cover and len(new_found) >= old_size
                        and (not required or required <= new_covered)):
                    score_key = (len(new_covered), len(new_found), -cost)
                    if best is None or score_key > best[0]:
                        best = (score_key, nl, new_frame, new_found)
            if best is None:
                break
            _, nl, new_frame, new_found = best
            self.labels, self.frame = nl, new_frame
            for idx, (old_k, new_k) in enumerate(zip(old_labels, nl)):
                if new_k != old_k:
                    self.near[idx] = False
                    self.placed[idx] = False
            found = new_found
        return found

    def _messy(self, wrong: list[list[Point]], required: frozenset[int] | set[int] = frozenset(),
               *, relax_clash: bool = False) -> dict[int, list[int]]:
        """Which of the wrong strokes are messy, by their index in `wrong`, without mutating `self`."""
        owners = self.owners()
        done = self.done
        free = [k for k in range(len(self.char.medians)) if k not in done]  # not written, or written in part
        if not free or not wrong:
            return {}
        if required and not set(required) <= set(free):
            return {}
        part_owners = {self._parts[label][0] for label in self.labels if label in self._parts}
        # Open part labels that complete a partially written turning stroke (e.g. 出, 道, 些).
        completing_parts = {
            label: info[0]
            for label, info in self._parts.items()
            if info[0] in part_owners and self._free(label, self.labels)
            and info[0] in self._whole(self.labels + [label])
        }
        dots = {
            k for k in free
            if _is_dot(self.char.medians[k])
            or (self._kai_medians is not None and _is_dot(self._kai_medians[k]))
        }
        meets = {a: {b for b in free if b != a and self._strokes_meet(a, b)} for a in free}

        def taken_as(pts: list[Point]) -> list[tuple[float, np.ndarray, float, int, bool]]:
            """The free printed strokes (or completing turning-stroke parts) a stroke as drawn may be."""
            pts = smooth(pts)
            stroke = self._stroke(pts, SHAPE_NEARLY, whole_only=not completing_parts)
            out = [(stroke.fits[k][2], stroke.fits[k][0], stroke.fits[k][1], k, k in stroke.hookless)
                   for k in free if k in stroke.fits]
            for label in completing_parts:
                if label in stroke.fits:
                    out.append((stroke.fits[label][2], stroke.fits[label][0], stroke.fits[label][1], label, False))
            line = np.array(_resample(pts, POINTS), dtype=float)
            here = undo_frame(line, self.frame)
            for k in dots - stroke.fits.keys():  # a dot of another shape
                printed = self._printed[k]
                way = line if np.dot(here[-1] - here[0], printed[-1] - printed[0]) >= 0 else line[::-1]
                out.append((SHAPE_NEARLY, way, _length(pts), k, False))
            return out

        written = [(s.fits[k][0], s.fits[k][1], k, self._target(s, k), owner, k in s.hookless)
                   for s, k, owner in zip(self.strokes, self.labels, owners)]

        def failing(chosen: dict[int, list[tuple[np.ndarray, float, int, bool]]]) -> tuple[set[int], float]:
            """Those of the chosen wrong strokes that fail, taken with every stroke written, and how far
            the chosen ones lie from print in all. The parts written of a printed stroke that one is
            taken as whole are left out; parts of a stroke being completed by a part stay."""
            covered_whole = {k for pieces in chosen.values() for _line, _len, k, _hl in pieces if k not in self._parts}
            rows = [(line, length, (k, hl), target, None)
                    for line, length, k, target, owner, hl in written if owner not in covered_whole]
            for i, pieces in chosen.items():
                for line, length, k, hl in pieces:
                    target = self._hookless_printed[k] if hl and k in self._hookless_printed else (self._printed[k], self._lengths[k])
                    rows.append((line, length, (k, hl), target, i))
            frame, misplaced = self._fit([r[0] for r in rows], [r[3][0] for r in rows])
            scale = math.sqrt(frame[0] * frame[1])
            drawn = [_line(undo_frame(r[0], frame)) for r in rows]
            failed: set[int] = set()
            for pos, (line, length, (k, _hl), (m, printed_length), i) in enumerate(rows):
                if i is None or i in failed:
                    continue
                ratio = (length / scale + 40) / (printed_length + 40)
                u = undo_frame(line, frame)
                angle_limit = MESSY_TURN_ANGLE if k in self._segments else MESSY_ANGLE
                if (misplaced[pos] > MESSY_PLACE
                        or not (DOT_SHORT if k in dots else MESSY_LENGTH[0]) <= ratio <= MESSY_LENGTH[1]
                        or (k not in dots and _angle(u[-1] - u[0], m[-1] - m[0]) > angle_limit)):
                    failed.add(i)
                    continue
                if not relax_clash:
                    for other, row in enumerate(rows):
                        if other != pos and clash(self._printed_junction(rows[pos][2], row[2]), crossing(drawn[pos], drawn[other])):
                            failed |= {i} if row[4] is None else {i, row[4]}
                            break
            return failed, float(sum(misplaced[pos] for pos, r in enumerate(rows) if r[4] is not None))

        # Each wrong stroke's passing readings: keep top single-stroke and multi-stroke candidates
        # separately so noisy corner cuts never crowd out clean 1-stroke matches.
        alone: dict[int, list[list[tuple[np.ndarray, float, int, bool]]]] = {}
        for i, pts in enumerate(wrong):
            pts = _strip_duplicates([(float(x), float(y)) for x, y in pts])
            if is_tap(pts):
                alone[i] = []
                continue
            singles = sorted(
                [(d, [(line, length, k, hl)]) for d, line, length, k, hl in taken_as(pts)],
                key=lambda f: f[0],
            )
            def collect_multi(corners: list[float],
                              tried: frozenset[float] = frozenset()) -> list[list[tuple[np.ndarray, float, int, bool]]]:
                multi_best: dict[tuple[int, ...], tuple[float, list[tuple[np.ndarray, float, int, bool]]]] = {}
                for n in range(1, len(corners) + 1):
                    for cuts in itertools.combinations(corners, n):
                        if tried and all(c in tried for c in cuts):
                            continue
                        pieces = _pieces(pts, cuts)
                        if any(len(p) < 2 or _length(p) < PIECE for p in pieces):
                            continue
                        opts = [taken_as(p) for p in pieces]
                        if any(not o for o in opts):
                            continue

                        def walk(depth: int, prev_k: int | None, used: set[int],
                                 acc: list[tuple[np.ndarray, float, int, bool]], max_d: float) -> None:
                            if depth == len(opts):
                                ks = tuple(k for _line, _len, k, _hl in acc)
                                prev = multi_best.get(ks)
                                if prev is None or max_d < prev[0]:
                                    multi_best[ks] = (max_d, list(acc))
                                return
                            for d, line, length, k, hl in opts[depth]:
                                if k in self._parts:
                                    continue
                                if k in used or (prev_k is not None and k not in meets[prev_k]):
                                    continue
                                used.add(k)
                                acc.append((line, length, k, hl))
                                walk(depth + 1, k, used, acc, max(max_d, d))
                                acc.pop()
                                used.remove(k)

                        walk(0, None, set(), [], 0.0)

                multis = sorted(multi_best.values(), key=lambda f: (-len(f[1]), f[0]))[: MESSY_READINGS * 4]
                found = []
                for _d, pieces in multis:
                    if not failing({i: pieces})[0]:
                        found.append(pieces)
                        if len(found) >= MESSY_READINGS:
                            break
                return found

            sharp = drawn_corners(pts)
            ok_multi = collect_multi(sharp)
            if not ok_multi:
                soft = drawn_corners(pts, SOFT_CORNER, MOST_CORNERS + 1)
                if len(soft) > len(sharp):
                    ok_multi = collect_multi(soft, frozenset(sharp))
            ok_single = []
            for _d, pieces in singles:
                if not failing({i: pieces})[0]:
                    ok_single.append(pieces)
                    if len(ok_single) >= MESSY_READINGS:
                        break
            alone[i] = ok_multi + ok_single

        ids = [i for i in sorted(alone) if alone[i]]
        if not ids:
            return {}
        req = set(required)
        if req and not req <= {k for i in ids for pieces in alone[i] for _l, _len, k, _hl in pieces}:
            return {}

        # Precompute owner-stroke frozensets per reading so two strokes never cover the same printed stroke.
        opts_with_ks: dict[int, list[tuple[list[tuple[np.ndarray, float, int, bool]], frozenset[int]]]] = {
            i: [(pieces, frozenset(self._parts[k][0] if k in self._parts else k for _l, _len, k, _hl in pieces))
                for pieces in alone[i]]
            for i in ids
        }

        def non_clashing(group: tuple[int, ...]):
            # Order by fewest options first so conflicts prune early.
            ordered = sorted(group, key=lambda idx: len(opts_with_ks[idx]))
            suffix_union: list[set[int]] = [set() for _ in range(len(ordered) + 1)]
            for pos in range(len(ordered) - 1, -1, -1):
                u = set(suffix_union[pos + 1])
                for _p, ks in opts_with_ks[ordered[pos]]:
                    u |= ks
                suffix_union[pos] = u
            if req and not req <= suffix_union[0]:
                return

            chosen: dict[int, list[tuple[np.ndarray, float, int, bool]]] = {}
            used_ks: set[int] = set()

            def backtrack(pos: int):
                if pos == len(ordered):
                    yield dict(chosen), len(used_ks)
                    return
                if req and not (req - used_ks) <= suffix_union[pos]:
                    return
                idx = ordered[pos]
                for pieces, ks in opts_with_ks[idx]:
                    if not used_ks.isdisjoint(ks):
                        continue
                    chosen[idx] = pieces
                    used_ks.update(ks)
                    yield from backtrack(pos + 1)
                    used_ks.difference_update(ks)
                    del chosen[idx]

            yield from backtrack(0)

        best: dict[int, list[tuple[np.ndarray, float, int, bool]]] = {}
        best_size, best_cover, best_off = 0, 0, math.inf
        remaining = MESSY_TRIES
        for size in range(len(ids), 0, -1):
            if size < best_size or remaining <= 0:
                break
            groups = list(itertools.combinations(ids, size))
            level_budget = remaining if size == 1 else max(1, remaining // size)
            level_used = 0
            for g_idx, group in enumerate(groups):
                if level_used >= level_budget:
                    break
                groups_left = len(groups) - g_idx
                group_budget = max(1, (level_budget - level_used) // groups_left)
                group_used = 0
                for chosen, cover in non_clashing(group):
                    if cover < best_cover:
                        continue
                    group_used += 1
                    level_used += 1
                    remaining -= 1
                    failed, off = failing(chosen)
                    if not failed and (cover > best_cover or off < best_off):
                        best, best_size, best_cover, best_off = chosen, size, cover, off
                    if group_used >= group_budget or level_used >= level_budget:
                        break
        return {i: [k for _line, _len, k, _hl in pieces] for i, pieces in sorted(best.items())}

    def _drop_parts(self, printed: set[int], line: np.ndarray, avoid: set[int]) -> None:
        """Drop the strokes taken as parts of these printed strokes, which a messy stroke (`line`, its
        points as drawn) is taken as whole, as a right stroke written whole over them drops them
        (_over_parts), so that each counts once, as messy, and shows so; then judge them again
        (_went_over), never as a printed stroke a messy stroke is taken as, or a part of one (`avoid`)."""
        mine = [n for n, k in enumerate(self.labels) if k in self._parts and self._parts[k][0] in printed]
        if not mine:
            return
        dropped = [self.strokes[n] for n in mine]
        keep = [n for n in range(len(self.labels)) if n not in mine]
        self.strokes, self.labels, self.near, self.placed = (
            [xs[n] for n in keep] for xs in (self.strokes, self.labels, self.near, self.placed))
        if self.strokes:
            self.frame = self._fit([s.fits[k][0] for s, k in zip(self.strokes, self.labels)],
                                   [self._target(s, k)[0] for s, k in zip(self.strokes, self.labels)])[0]
        else:
            self.frame = IDENTITY
        self._went_over(dropped, line, avoid)
