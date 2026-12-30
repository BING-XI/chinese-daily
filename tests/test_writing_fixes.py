"""Regression tests for Phase 1B fixes across strokes.py, drawing.py, glyphs.py, recognise.py, and tools."""

from __future__ import annotations

import json
import math
import os
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import (QHideEvent, QInputDevice, QMouseEvent, QPainterPath, QPointingDevice, QPolygonF, QTabletEvent)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from chinese_daily import drawing, glyphs, recognise, strokes
from chinese_daily.paths import CONTENT_DB, PROJECT
from chinese_daily.store import Store
from chinese_daily.strokes import (Character, IDENTITY, LENGTH, NEARLY, PART_LENGTH, PART_PLACE, Writing,
                                   _is_dot, _normalise, _resample, _subdivide, segments, without_hook)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    if not CONTENT_DB.exists():
        pytest.skip("run tools/build_content.py first")
    return Store(progress_path=tmp_path_factory.mktemp("p") / "p.sqlite")


@pytest.fixture
def pad(app, tmp_path, monkeypatch):
    monkeypatch.setattr(drawing, "STROKE_LOG", tmp_path / "strokes.jsonl")
    p = drawing.DrawingPad()
    p.resize(1422, 800)
    return p


def _draw(pad: drawing.DrawingPad, box: int, median):
    rect = pad._box_rects()[box]
    pts = [QPoint(round(rect.x() + x / 1024 * rect.width()), round(rect.y() + y / 1024 * rect.height()))
           for x, y in _resample(median, 25)]
    QTest.mousePress(pad, Qt.LeftButton, Qt.NoModifier, pts[0])
    for pt in pts[1:]:
        QTest.mouseMove(pad, pt)
    QTest.mouseRelease(pad, Qt.LeftButton, Qt.NoModifier, pts[-1])


# ======================================================================== strokes.py
def test_normalise_and_subdivide_cap_point_count_on_looped_and_backforth_strokes():
    loop = [(500 + 200 * math.cos(t), 500 + 200 * math.sin(t))
            for t in (i * 2 * math.pi / 40 for i in range(41))]
    backforth = [(500.0, 500.0), (800.0, 500.0), (200.0, 500.0), (500.0, 500.0)]
    dense_zigzag = [(100.0 + (i % 2) * 800.0, 100.0 + i * 5.0) for i in range(100)]
    for pts in (loop, backforth, dense_zigzag):
        norm = _normalise(pts)
        assert 2 <= len(norm) <= 200
        assert all(math.isfinite(x) and math.isfinite(y) for x, y in norm)
    assert len(_subdivide([(0.0, 0.0), (1000.0, 0.0)], max_len=0.05, max_points=200)) <= 200


def test_is_dot_rejects_turning_strokes_and_keeps_true_dots(store):
    for ch, k in (("了", 0), ("云", 2), ("会", 4), ("喝", 4)):
        assert not _is_dot(store.strokes(ch).medians[k]), (ch, k)
    assert _is_dot(store.strokes("点").medians[8])


def test_messy_does_not_starve_single_stroke_matches_on_he_stroke_8(store):
    ch = store.strokes("喝")
    for dx, dy in ((140, 0), (0, 140)):
        w = Writing(ch, given=frozenset(range(8)))
        shifted = [(x + dx, y + dy) for x, y in ch.medians[8]]
        assert w.messy([shifted]) == {0: [8]}


def test_over_parts_rejects_completed_part_written_duplicate_and_respects_avoid(store):
    char = store.strokes("对")
    w = Writing(char, given=frozenset({1, 2, 3, 4}))
    a, b = segments(char.medians[0])
    assert w.add(a).part
    assert w.add(b).ok and 0 in w.done
    dup = w.add(char.medians[0])
    assert not dup.ok and dup.reason == "Already written"

    # Also verify _over_parts respects avoid when turning stroke is only partially written
    w2 = Writing(char, given=frozenset({1, 2, 3, 4}))
    assert w2.add(a).part
    st = w2._stroke(char.medians[0])
    assert w2._over_parts(st, avoid={0}) is None
    assert w2._over_parts(st, avoid=frozenset()) is not None


def test_take_nearly_and_why_check_all_open_candidates(store):
    # 非 stroke 0 shifted -125: stroke 4 has lower shape distance, so old _take rejected stroke 0
    cf = store.strokes("非")
    w = Writing(cf, given=frozenset({1, 2, 3, 5, 6, 7}))
    v = w.add([(x - 125, y) for x, y in cf.medians[0]])
    assert v.ok and v.stroke == 0 and v.nearly == "Wrong place"

    # 是 stroke 6 drawn level and shifted +115 while other horizontals are open
    cs = store.strokes("是")
    w2 = Writing(cs, given=frozenset({0, 1, 4, 5, 7, 8}))
    m6 = cs.medians[6]
    y_mid = (m6[0][1] + m6[-1][1]) / 2 + 115
    level = [(m6[0][0], y_mid), (m6[-1][0], y_mid)]
    v2 = w2.add(level)
    assert v2.ok and v2.stroke == 6

    # _why picks the informative fault for the intended nearby stroke rather than a distant stroke
    # 非 stroke 0 drawn too short while stroke 4 (which has lower shape distance) is also open:
    w3 = Writing(cf, given=frozenset({1, 2, 3, 5, 6, 7}))
    m0 = cf.medians[0]
    short0 = [(m0[0][0] + (x - m0[0][0]) * 0.25, m0[0][1] + (y - m0[0][1]) * 0.25) for x, y in m0]
    v3 = w3.add(short0)
    assert not v3.ok and v3.reason == "Too short"


def test_messy_subset_search_not_starved_by_clashing_combinations(store):
    # 6 wrong strokes competing for only 5 open strokes: size 6 cannot avoid duplicate ks, so
    # backtracking skips clashes without wasting MESSY_TRIES and finds the valid 5-stroke subset.
    char = store.strokes("非")
    w = Writing(char, given=frozenset({0, 4, 7}))
    wrong = [
        [(x - 160, y) for x, y in char.medians[1]],
        [(x - 160, y) for x, y in char.medians[2]],
        [(x - 160, y) for x, y in char.medians[3]],
        [(x + 160, y) for x, y in char.medians[5]],
        [(x + 160, y) for x, y in char.medians[6]],
        [(x + 165, y + 5) for x, y in char.medians[6]],  # 6th stroke competing for the 5 open strokes
    ]
    res = w.messy(wrong)
    assert len(res) == 5
    covered = [k for ks in res.values() for k in ks]
    assert len(set(covered)) == len(covered)


def test_messy_uses_hookless_target_when_matched_hookless(store):
    char = store.strokes("就")
    k = 5  # 亅 with hook
    hookless = without_hook(char.medians[k])
    assert hookless is not None
    w = Writing(char, given=frozenset(set(range(len(char.medians))) - {k}))
    # Shifted 160 units without its hook: rejected by add(), rescued as messy using hookless target
    shifted = [(x + 160, y) for x, y in [hookless[0], hookless[-1]]]
    assert not w.add(shifted).ok
    assert w.messy([shifted]) == {0: [k]}


def test_drop_parts_resets_frame_when_strokes_empty_and_multiround_no_orphans(store):
    char = store.strokes("了")
    w = Writing(char)
    part0 = segments(char.medians[0])[0]
    shifted_part = [(x + 60, y + 60) for x, y in part0]
    assert w.add(shifted_part).part
    assert w.frame != IDENTITY
    line = np.array(_resample(char.medians[0], strokes.POINTS), dtype=float)
    w._drop_parts({0}, line, {0, *w._parts})
    assert not w.strokes and w.frame == IDENTITY

    # Multi-round rollback: if round 2 cannot cover a turning stroke dropped in round 1,
    # messy() rolls back to round 1's consistent state instead of leaving orphaned parts.
    w2 = Writing(char)
    assert w2.add([(x + 60, y + 60) for x, y in part0]).part
    orig_messy = w2._messy
    calls = 0

    def fake_messy(pool, required=frozenset()):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {0: [0]}
        return {}  # simulates round 2 dropping round 1's turning stroke

    w2._messy = fake_messy
    # Make stray grow during round 1 drop by passing a far line
    far_whole = [(x, y + 300) for x, y in char.medians[0]]
    res = w2.messy([far_whole])
    assert res == {0: [0]} and calls == 2
    assert len(w2.stray) == 1  # rolled back consistently to round 1's committed state
    w2._messy = orig_messy


def test_used_matches_fault_stretch_bounds_and_part_limits(store):
    char = store.strokes("对")
    w = Writing(char)
    # Whole stroke at upper nearly bound (LENGTH[1] * NEARLY = 2.5) must have _used <= NEARLY
    m = char.medians[1]
    pts_long = np.array(_resample(m, strokes.POINTS), dtype=float)
    length_at_nearly = (LENGTH[1] * NEARLY) * (w._lengths[1] + 40) - 40
    fake_stroke = strokes._Stroke(pts_long, {1: (pts_long, length_at_nearly, 0.0)})
    assert w._used(fake_stroke, 1, IDENTITY, 0.0) == pytest.approx(NEARLY, abs=1e-6)
    length_too_long = (LENGTH[1] * NEARLY + 0.1) * (w._lengths[1] + 40) - 40
    fake_too_long = strokes._Stroke(pts_long, {1: (pts_long, length_too_long, 0.0)})
    assert w._used(fake_too_long, 1, IDENTITY, 0.0) > NEARLY

    # Part uses PART_PLACE and PART_LENGTH in _used
    part_label = next(iter(w._parts))
    part_pts = w._printed[part_label]
    part_stroke = strokes._Stroke(part_pts, {part_label: (part_pts, w._lengths[part_label], 0.0)})
    assert w._used(part_stroke, part_label, IDENTITY, PART_PLACE) == pytest.approx(1.0, abs=1e-6)
    part_long_len = PART_LENGTH[1] * (w._lengths[part_label] + 40) - 40
    part_long_stroke = strokes._Stroke(part_pts, {part_label: (part_pts, part_long_len, 0.0)})
    assert w._used(part_long_stroke, part_label, IDENTITY, 0.0) == pytest.approx(1.0, abs=1e-6)


def test_messy_combinatorial_latency_on_jing_zigzags(store):
    char = store.strokes("警")
    w = Writing(char)
    zigzag = [(100.0, 100.0), (900.0, 100.0), (100.0, 500.0), (900.0, 500.0), (100.0, 900.0), (900.0, 900.0)]
    t0 = time.perf_counter()
    w.messy([zigzag, [(x, y + 10) for x, y in zigzag], [(x + 10, y) for x, y in zigzag]])
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0, f"took {elapsed:.2f}s"


# ======================================================================== drawing.py
def test_narrow_freehand_rows_and_beside_never_collapse_labels_or_overflow_undo(pad, store):
    chars = [store.strokes("我")] * 6
    labels = ["wǒ&nbsp;&nbsp;&nbsp;I; me; my"] * 6
    for size, words in (((1422, 800), [1, 1, 1, 1, 1, 1]), ((800, 600), [1, 1, 1, 1, 1, 1]),
                        ((900, 700), [1, 1, 1, 1]), ((1000, 700), [2, 2])):
        pad.resize(*size)
        pad.start(chars[:sum(words)], words, whole=[True] * sum(words), labels=labels[:len(words)], explain=True)
        lay = pad._layout()
        btns = {(name, w): rect for name, rect, w in pad._buttons()}
        for w in range(len(words)):
            undo, done = btns["Undo", w], btns["Done", w]
            col_left = lay.labels[w].left() if lay.beside else lay.boxes[pad._word_boxes(w)[0]].left()
            assert undo.left() >= col_left - 0.1
            assert done.left() - undo.right() >= 4.0
            if not lay.beside:
                lrect = pad._label_rects(w, lay)[-1]
                assert lrect.width() >= 100.0
                _doc, _r, scale = pad._fitting(pad._label_rects(w, lay), labels[w], least=drawing.MIN_LABEL_SCALE)
                assert scale >= drawing.MIN_LABEL_SCALE
        pad.grab()


def test_set_freehand_preserves_partial_strokes_clears_undone_and_emits_stroke_done(pad, store):
    char = store.strokes("对")
    pad.start([char], given=[{1}])
    part0 = segments(char.medians[0])[0]
    _draw(pad, 0, part0)
    box = pad.boxes[0]
    assert box.writing.part_lines()
    # Switching to freehand must NOT wipe the partial turning stroke
    pad.set_freehand(0, True)
    assert box.whole and box.checked and box.writing.part_lines() and box.given == {1}

    # Undo then switch mode clears self.undone
    _draw(pad, 0, char.medians[2])
    assert pad.undo() and pad.undone
    emitted = []
    pad.stroke_done.connect(lambda: emitted.append(True))
    pad.set_freehand(0, False)
    assert not pad.undone and not emitted  # nothing inked left

    # Freehand -> Autocorrect with inked strokes emits stroke_done and advances current on completion
    pad.start([store.strokes("人"), store.strokes("大")], words=[1, 1], whole=[True, False])
    for m in store.strokes("人").medians:
        _draw(pad, 0, m)
    emitted.clear()
    pad.set_freehand(0, False)
    assert emitted and pad.boxes[0].complete and pad.current == 1


def test_hinted_stroke_not_shown_in_freehand_and_excluded_from_messy_recalled(pad, store):
    char = store.strokes("点")
    pad.start([char], whole=[False])
    box = pad.boxes[0]
    box.hinted.add(8)
    box.messy = {0: [8]}
    assert box.recalled == 0.0  # hinted stroke gets no messy credit
    pad.set_freehand(0, True)
    assert box.whole and box.checked
    pad.grab()  # renders without hint overlay


def test_unaided_excludes_misread_and_reduplicated_char_scores_by_index(pad, store):
    class SecondMisread:
        def warm(self):
            pass

        def __init__(self):
            self.calls = 0

        def read(self, strokes_, asked, most=5):
            self.calls += 1
            if self.calls == 1:
                return recognise.Reading(asked, 0.95, ((asked, 0.95),))
            return recognise.Reading(asked, 0.001, (("射", 0.95), (asked, 0.001)))

    xie = store.strokes("谢")
    pad.reader = SecondMisread()
    pad.start([xie, xie], words=[2], whole=[True, True])
    for b in (0, 1):
        for m in xie.medians:
            _draw(pad, b, m)
    [r] = pad.results()
    assert pad.unaided() == ["谢"]  # only the non-misread box
    assert len(r.char_scores) == 2
    assert r.char_scores[0][1] > 0.9
    assert r.char_scores[1][1] == drawing.MISREAD_SCORE


def test_start_resets_transient_state_and_handles_empty_chars(pad, store):
    pad.start([store.strokes("人")])
    pad.message = "Wrong place"
    pad.message_nearly = True
    pad.tablet_down = True
    pad.pressed = (lambda: None, QRectF(0, 0, 10, 10))
    pad.fade.start(5000)
    pad.message_timer.start(5000)

    pad.start([])
    assert pad.words == [] and pad.boxes == [] and pad.done
    assert pad.pressed is None and not pad.tablet_down and not pad.message_nearly
    assert not pad.fade.isActive() and not pad.message_timer.isActive()
    assert pad.results() == [] and pad.result().score == 1.0
    pad.grab()


def test_cancelled_tap_and_mouse_tablet_hazards(pad, store):
    pad.start([store.strokes("人"), store.strokes("大")], words=[1, 1], whole=[True, False])
    # Start on Done button, drag off into top margin (never entering any box) -> cancelled cleanly
    done_rect = next(r for n, r, w in pad._buttons() if n == "Done" and w == 0)
    start = done_rect.center().toPoint()
    outside = QPoint(start.x(), 2)
    QTest.mousePress(pad, Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(pad, outside)
    QTest.mouseRelease(pad, Qt.LeftButton, Qt.NoModifier, outside)
    assert not pad.boxes[0].judged and not pad.boxes[0].inked and pad.boxes[0].wrong == 0

    # mouseMove without LeftButton does not append points
    pad.points = [QPointF(100, 100)]
    pad.widths = [0.5]
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(150, 150), QPointF(150, 150),
                     Qt.NoButton, Qt.NoButton, Qt.NoModifier)
    pad.mouseMoveEvent(ev)
    assert len(pad.points) == 1

    # hideEvent / leaveEvent clear stuck tablet_down
    pad.tablet_down = True
    pad.leaveEvent(QEvent(QEvent.Type.Leave))
    assert not pad.tablet_down
    pad.tablet_down = True
    pad.hideEvent(QHideEvent())
    assert not pad.tablet_down

    # Eraser and barrel/right button tablet events are ignored
    eraser_dev = QPointingDevice("pen", 1, QInputDevice.DeviceType.Stylus,
                                 QPointingDevice.PointerType.Eraser,
                                 QInputDevice.Capability.Position, 1, 3)
    te = QTabletEvent(QEvent.Type.TabletPress, eraser_dev, QPointF(200, 200), QPointF(200, 200),
                      0.5, 0, 0, 0, 0, 0, Qt.NoModifier, Qt.LeftButton, Qt.LeftButton)
    pad.tabletEvent(te)
    assert not pad.tablet_down and not pad.points

    pen_dev = QPointingDevice("pen", 2, QInputDevice.DeviceType.Stylus,
                              QPointingDevice.PointerType.Pen,
                              QInputDevice.Capability.Position, 1, 3)
    te_right = QTabletEvent(QEvent.Type.TabletPress, pen_dev, QPointF(200, 200), QPointF(200, 200),
                            0.5, 0, 0, 0, 0, 0, Qt.NoModifier, Qt.RightButton, Qt.RightButton)
    pad.tabletEvent(te_right)
    assert not pad.tablet_down and not pad.points

    # Tiny window paints without pointSizeF <= 0 errors
    pad.resize(80, 80)
    pad.grab()


def test_show_on_none_pen_display_tokens_and_dead_active_removed(pad, app, monkeypatch):
    assert not hasattr(drawing.DrawingPad, "active")
    pad.show_on(None)  # safe no-op
    assert not pad.isVisible()

    for token in ("Wacom Cintiq 16", "Huion Kamvas 13", "XP-Pen Artist 12", "Ugee M708"):
        fake = SimpleNamespace(manufacturer=lambda t=token: t, model=lambda: "", name=lambda: "")
        monkeypatch.setattr(drawing.QGuiApplication, "screens", staticmethod(lambda s=fake: [s]))
        assert drawing.pen_display() is fake


def test_multiword_freehand_skip_and_undo_skip_in_above_and_beside_layouts(pad, store):
    chars = [store.strokes(c) for c in "你好我们"]
    labels = ["nǐ&nbsp;&nbsp;&nbsp;you", "hǎo&nbsp;&nbsp;&nbsp;good", "wǒ&nbsp;&nbsp;&nbsp;I"]

    # Check geometry (zero overlap, inside pad, clear of labels/notes/boxes) at 1422x800 and 1000x700
    cases = [
        ((1422, 800), [1, 1], False),      # above, 2 words
        ((1000, 700), [1, 1], False),      # above, 2 words narrow
        ((1422, 800), [1, 1, 1], False),   # above, 3 words
        ((1000, 700), [1, 1, 1], False),   # above, 3 words narrow (stacked)
        ((1422, 800), [2, 2], True),       # beside, 2 two-char words
        ((1000, 700), [2, 2], True),       # beside, 2 two-char words narrow
    ]
    for size, words, expect_beside in cases:
        pad.resize(*size)
        pad.start(chars[:sum(words)], words, whole=[True] * sum(words),
                  labels=labels[:len(words)], explain=True)
        lay = pad._layout()
        assert lay.beside is expect_beside, (size, words)
        btns = pad._buttons()
        by_word: dict[int, dict[str, QRectF]] = {}
        for name, rect, w in btns:
            by_word.setdefault(w, {})[name] = rect
            assert rect.left() >= 0 and rect.right() <= size[0] + 0.5, (size, words, name, rect)
            assert rect.top() >= 0 and rect.bottom() <= size[1] + 0.5, (size, words, name, rect)
            for box_r in lay.boxes:
                assert not rect.intersects(box_r), (size, words, name, rect, box_r)
        # Every word has Undo, Skip, and Done
        for w in range(len(words)):
            assert set(by_word[w]) == {"Done", "Undo", "Skip"}, (size, words, w, by_word[w])
            if lay.beside:
                assert not by_word[w]["Undo"].intersects(lay.notes[w])
                assert not by_word[w]["Done"].intersects(lay.notes[w])
                assert not by_word[w]["Undo"].intersects(lay.labels[w])
                assert by_word[w]["Skip"].top() >= by_word[w]["Done"].bottom()
            else:
                lrect = pad._label_rects(w, lay)[-1]
                assert lrect.width() >= 100.0, (size, words, w, lrect)
                for name, r in by_word[w].items():
                    assert not r.intersects(lrect), (size, words, w, name, r, lrect)
        # Zero pairwise button overlap across all buttons on the pad
        all_rects = [r for _n, r, _w in btns]
        for i, a in enumerate(all_rects):
            for b in all_rects[i + 1:]:
                assert not a.intersects(b), (size, words, a, b)
        pad.grab()

    # Interactive flow: draw a stroke on freehand word 0, tap Skip, tap Undo skip, then Skip and finish word 1
    for size, words in (((1422, 800), [1, 1]), ((1000, 700), [2, 2])):
        pad.resize(*size)
        done = []
        pad.finished.connect(lambda d=done: d.append(True))
        pad.start(chars[:sum(words)], words, whole=[True] * sum(words), labels=labels[:len(words)])
        _draw(pad, 0, pad.boxes[0].char.medians[0])
        assert len(pad.boxes[0].inked) == 1

        # Tap Skip on word 0
        skip0 = next(r for n, r, w in pad._buttons() if n == "Skip" and w == 0)
        QTest.mouseClick(pad, Qt.LeftButton, Qt.NoModifier, skip0.center().toPoint())
        assert pad.skipped == {0} and not done
        w0_names = [n for n, _r, w in pad._buttons() if w == 0]
        assert w0_names == ["Undo skip"]
        assert not any(i in pad._word_boxes(0) for i, _m, _r in pad._mode_rects())
        # Ctrl+Z / undo must not touch strokes of a skipped word
        assert not pad.undo()
        assert len(pad.boxes[0].inked) == 1

        # Tap Undo skip on word 0 -> restores Done/Undo/Skip and inked stroke
        undo_skip0 = next(r for n, r, w in pad._buttons() if n == "Undo skip" and w == 0)
        QTest.mouseClick(pad, Qt.LeftButton, Qt.NoModifier, undo_skip0.center().toPoint())
        assert pad.skipped == set()
        assert {n for n, _r, w in pad._buttons() if w == 0} == {"Done", "Undo", "Skip"}
        assert len(pad.boxes[0].inked) == 1

        # Skip word 0 again and finish word 1 -> emits finished, skipped word is not judged
        skip0 = next(r for n, r, w in pad._buttons() if n == "Skip" and w == 0)
        QTest.mouseClick(pad, Qt.LeftButton, Qt.NoModifier, skip0.center().toPoint())
        done1 = next(r for n, r, w in pad._buttons() if n == "Done" and w == 1)
        QTest.mouseClick(pad, Qt.LeftButton, Qt.NoModifier, done1.center().toPoint())
        assert done and pad.done
        res = pad.results()
        assert res[0].skipped and res[0].score == 0.0 and not pad.boxes[0].judged
        assert not res[1].skipped and all(pad.boxes[i].judged for i in pad._word_boxes(1))
        pad.grab()


# ======================================================================== glyphs.py
def test_cut_at_corners_severs_rotated_shapes_at_every_angle(app):
    def rotated(pts, deg):
        rad = math.radians(deg)
        c, s = math.cos(rad), math.sin(rad)
        poly = QPolygonF([QPointF(500 + x * c - y * s, 500 + x * s + y * c) for x, y in pts])
        path = QPainterPath()
        path.addPolygon(poly)
        path.closeSubpath()
        return path

    l_pts = [(0, 0), (120, 0), (120, 40), (40, 40), (40, 120), (0, 120)]
    t_pts = [(0, 0), (160, 0), (160, 40), (100, 40), (100, 140), (60, 140), (60, 40), (0, 40)]
    for deg in range(0, 360, 3):
        assert len(glyphs._cut_at_corners(rotated(l_pts, deg))) >= 2, deg
        assert len(glyphs._cut_at_corners(rotated(t_pts, deg))) >= 2, deg


def test_glyph_missing_font_does_not_substitute_or_poison_sqlite(app, store, tmp_path, monkeypatch):
    cache = tmp_path / "glyphs.sqlite"
    monkeypatch.setattr(glyphs, "CACHE_FILE", cache)
    glyphs._cache.clear()
    try:
        assert not glyphs.font_available("Definitely Not A Real Font XYZ")
        assert glyphs._glyph("我", "Definitely Not A Real Font XYZ") is None
        char = store.strokes("我")
        out_char, _ = glyphs.in_font(char, "Definitely Not A Real Font XYZ")
        assert out_char is char
        # Ensure nothing (not even split=NULL) was cached into glyphs.sqlite for the missing font
        with sqlite3.connect(cache) as db:
            rows = db.execute("SELECT * FROM splits").fetchall()
        assert rows == []
    finally:
        glyphs._cache.clear()
        glyphs.close_db()


def test_astray_does_not_overcount_horizontal_dtw_steps():
    short_line = np.array([[0.0, 0.0], [30.0, 0.0]])  # 30 units long
    long_perp = np.array([[0.0, 0.0], [0.0, 300.0]])  # 300 units perpendicular
    astray = glyphs._astray(short_line, long_perp)
    assert astray <= 30.0 + 1e-6


def test_glyphs_edge_cases_corrupt_cache_zero_span_and_degenerate_polys(app, store, tmp_path, monkeypatch):
    cache = tmp_path / "corrupt.sqlite"
    monkeypatch.setattr(glyphs, "CACHE_FILE", cache)
    glyphs._cache.clear()
    try:
        db = glyphs._connect()
        db.execute("INSERT INTO splits VALUES (?, ?, ?, ?)", ("Noto Serif CJK SC", "一", glyphs.VERSION, "{bad json"))
        db.commit()
        found, split = glyphs._stored(store.strokes("一"), "Noto Serif CJK SC")
        assert not found and split is None

        # Degenerate 3-point closed polygon [A, B, A] has < 4 points and is dropped cleanly
        degen = QPainterPath()
        degen.addPolygon(QPolygonF([QPointF(0, 0), QPointF(10, 0), QPointF(0, 0)]))
        assert glyphs._shapes(degen) == []
        assert glyphs._rings(degen) == []

        # Zero-span line fails _sound when Make Me a Hanzi median is >= LONG
        char = store.strokes("一")
        collapsed = Character(char.ch, char.outlines, [[(500.0, 500.0), (500.0, 500.0)]])
        assert not glyphs._sound(collapsed, glyphs.printed(char), char)
    finally:
        glyphs._cache.clear()
        glyphs.close_db()


# ======================================================================== recognise.py
def test_reader_warm_single_thread_oov_and_blank_handling(app, tmp_path):
    if not recognise.model_path().exists():
        pytest.skip("model missing")
    r = recognise.Reader()
    # Empty / off-canvas strokes return None (never bogus '袤')
    assert r.read([[]], "一") is None
    assert r.read([[(5000.0, 5000.0), (6000.0, 6000.0)]], "一") is None
    # Out-of-vocabulary character returns None (never misread=True)
    assert r.read([[(100.0, 500.0), (900.0, 500.0)]], "\ue000") is None
    r.close()

    # Concurrent warm() spawns at most one background loader thread
    r2 = recognise.Reader()
    loads = []
    orig_load = r2._load

    def tracked():
        loads.append(threading.current_thread().ident)
        return orig_load()

    r2._load = tracked
    for _ in range(8):
        r2.warm()
    r2.close()
    assert len(loads) <= 1


def test_reader_validates_chars_dimension_and_handles_run_errors(app, tmp_path):
    model = recognise.model_path()
    if not model.exists():
        pytest.skip("model missing")
    bad_model = tmp_path / "bad.onnx"
    bad_model.symlink_to(model)
    (tmp_path / "bad.chars.txt").write_text("一\n二\n", encoding="utf-8")
    r = recognise.Reader(bad_model)
    assert not r._load() and r._failed
    r.close()


# ======================================================================== tools
def test_build_strokes_preserves_existing_table_on_bad_graphics(tmp_path):
    sys.path.insert(0, str(PROJECT / "tools"))
    import build_strokes

    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE words(hanzi TEXT)")
    db.execute("INSERT INTO words VALUES ('一')")
    db.execute("CREATE TABLE strokes(ch TEXT PRIMARY KEY, outlines TEXT, medians TEXT, parts TEXT)")
    db.execute("INSERT INTO strokes VALUES ('一', '[]', '[]', NULL)")
    db.commit()

    dict_path = tmp_path / "dictionary.txt"
    dict_path.write_text("", encoding="utf-8")
    bad_graphics = tmp_path / "graphics.txt"
    bad_graphics.write_text("{not valid json\n", encoding="utf-8")

    with pytest.raises(ValueError):
        build_strokes.add_strokes(db, graphics=bad_graphics, dictionary=dict_path)
    # Existing strokes table must still be intact!
    assert db.execute("SELECT ch FROM strokes").fetchall() == [("一",)]

    # Duplicate entries in graphics.txt succeed via INSERT OR REPLACE
    good_graphics = tmp_path / "good.txt"
    entry = json.dumps({"character": "一", "strokes": ["M 0 0"], "medians": [[[0, 0], [100, 0]]]})
    good_graphics.write_text(f"{entry}\n{entry}\n", encoding="utf-8")
    n = build_strokes.add_strokes(db, graphics=good_graphics, dictionary=dict_path)
    assert n == 2
    assert db.execute("SELECT COUNT(*) FROM strokes WHERE ch='一'").fetchone()[0] == 1
    db.close()


def test_split_glyphs_rejects_uninstalled_font():
    proc = subprocess.run(
        [sys.executable, "-I", str(PROJECT / "tools" / "split_glyphs.py"), "Definitely Not A Font XYZ"],
        capture_output=True, text=True, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    assert proc.returncode == 1
    assert "not installed" in proc.stderr.lower()


def test_make_reader_fails_cleanly_when_env_unset():
    env = {k: v for k, v in os.environ.items() if k not in ("AI_MODELS_DIR", "PADDLE_PDX_CACHE_HOME")}
    proc = subprocess.run(
        [sys.executable, "-I", str(PROJECT / "tools" / "make_reader.py")],
        capture_output=True, text=True, env=env,
    )
    assert proc.returncode == 1
    assert "AI_MODELS_DIR" in proc.stderr
