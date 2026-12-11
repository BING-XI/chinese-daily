"""Splitting the reading font's glyphs into Make Me a Hanzi's strokes (glyphs.py)."""

import itertools
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QFont, QFontDatabase, QPainterPath  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily import glyphs  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.store import Store  # noqa: E402
from chinese_daily.strokes import Writing  # noqa: E402

SERIF, SANS = "Noto Serif CJK SC", "Noto Sans CJK SC"

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return Store(progress_path=tmp_path_factory.mktemp("p") / "p.sqlite")


def has(family):
    QApplication.instance() or QApplication([])
    return family in QFontDatabase.families()


fonts = pytest.mark.parametrize("family", [
    pytest.param(f, marks=pytest.mark.skipif(not has(f), reason=f"{f} not installed")) for f in (SERIF, SANS)])


@fonts
@pytest.mark.parametrize("ch", list("我你是的了在人大这们他有不一个十口目国爱谢喜欢中好很么吗没看想说就会要日哈早唉哪"))
def test_every_stroke_gets_part_of_the_glyph_and_together_they_cover_it(app, store, family, ch):
    raw = store.strokes(ch)
    char, outlines = glyphs.in_font(raw, family)
    assert glyphs._sound(char, outlines, raw)
    if char == raw:
        return  # no sound split in this font: Make Me a Hanzi's strokes are used
    assert outlines is not None and len(outlines) == len(char.medians)
    for path in outlines:
        assert glyphs._mask(path).sum() >= 10  # each stroke has some ink
    glyph = np.any([glyphs._mask(s) for s in glyphs._shapes(glyphs._glyph(ch, family))], axis=0)
    union = QPainterPath()
    union.setFillRule(Qt.WindingFill)
    for path in outlines:  # each turned the same way round, so they add up
        union.addPath(path)
    drawn = glyphs._mask(union)
    assert (glyph & ~drawn).sum() <= 0.005 * glyph.sum()  # no gaps
    assert (drawn & ~glyph).sum() <= 0.002 * glyph.sum()  # nothing outside the glyph


@fonts
def test_strokes_that_meet_or_cross_are_split_where_they_meet(app, store, family):
    def owners(ch, x, y):
        _, outlines = glyphs.in_font(store.strokes(ch), family)
        return {k for k, path in enumerate(outlines) if path.contains(QPointF(x, y))}

    def ink(ch, x, y, dx=0, dy=0):
        """The first point on the glyph's ink from (x, y), going (dx, dy) at a time, moved 8 into it."""
        glyph = glyphs._combine(glyphs._shapes(glyphs._glyph(ch, family)))
        while not glyph.contains(QPointF(x, y)):
            x, y = x + dx, y + dy
        return x + 8 * np.sign(dx), y + 8 * np.sign(dy)

    box = glyphs._glyph("日", family).boundingRect()
    middle = box.center()
    assert owners("日", *ink("日", middle.x(), 0, dy=1)) == {1}  # the top bar belongs to 𠃍, not to the left side
    assert owners("日", *ink("日", 1024, middle.y() + 100, dx=-1)) == {1}
    assert owners("日", *ink("日", 0, middle.y() + 100, dx=1)) == {0}
    _, (bar, upright) = glyphs.in_font(store.strokes("十"), family)
    left = bar.boundingRect().left() + 100
    _, y = ink("十", left, bar.boundingRect().bottom(), dy=-1)  # the bar's body (its serif makes it look taller)
    crossing = (upright.boundingRect().center().x(), y)
    assert owners("十", *crossing) == {0, 1}  # a crossing belongs to both


@fonts
def test_a_bar_does_not_take_the_top_of_the_box_beside_it(app, store, family):
    """尤's bar in 就 lines up with the top of 口 and almost touches it. Its line used to run on
    over that top, so the top was drawn as part of 尤 and 𠃍 had to be written without it."""
    char, _ = glyphs.in_font(store.strokes("就"), family)
    bar, corner = np.array(char.medians[8]), np.array(char.medians[3])
    assert bar[:, 0].min() > corner[:, 0].max() - 30


BOTTOM_BAR = {"叫": 2, "吧": 2, "听": 2, "只": 2, "可": 3, "同": 5, "中": 2, "串": 5, "居": 1, "何": 5, "属": 1, "事": 3}


@fonts
@pytest.mark.parametrize("ch", list(BOTTOM_BAR))
def test_the_bottom_bar_of_a_box_keeps_to_the_bottom(app, store, family, ch):
    """口 is far taller in the left of 叫 in Noto Serif than in Make Me a Hanzi; its bottom bar
    used to take the lower half of 口's right side, and its line ran up it. In 中, Noto Serif
    draws 𠃍's right side as an outline of its own, which went to both 𠃍 and the bar, so giving
    the bar before a writing test showed that side while 𠃍 still had to be written."""
    char, outlines = glyphs.in_font(store.strokes(ch), family)
    k = BOTTOM_BAR[ch]
    assert np.ptp(np.array(char.medians[k])[:, 1]) < 60
    assert outlines[k].boundingRect().height() < 100


@pytest.mark.parametrize("ch", list("哪吗吧吃啊"))
def test_a_box_far_taller_in_the_font_keeps_its_top_with_its_corner(app, store, ch):
    """口 in 哪 is five times as tall in Noto Serif as in Make Me a Hanzi, and Noto Serif draws
    its top bar with its left side. These characters used to keep Make Me a Hanzi's strokes;
    now 𠃍 (stroke 1) runs along 口's top as well as down its right side."""
    if not has(SERIF):
        pytest.skip(f"{SERIF} not installed")
    raw = store.strokes(ch)
    char, outlines = glyphs.in_font(raw, SERIF)
    assert char != raw
    box = outlines[0].boundingRect().united(outlines[1].boundingRect()).united(outlines[2].boundingRect())
    corner = np.array(char.medians[1])
    assert corner[:, 0].min() < box.left() + 0.3 * box.width()  # it starts at the left of the top
    assert outlines[1].boundingRect().width() > 0.6 * box.width()
    assert corner[:, 1].min() < box.top() + 60


def test_a_box_drawn_with_its_top_on_its_left_side_gives_the_top_to_its_corner_in_xi(app, store):
    """Noto Serif draws each 口 of 喜 with its left side and top bar as one outline. 丨's line,
    placed on all of that outline, turned towards the bar, so every split was unsound and 喜
    kept Make Me a Hanzi's strokes on the pad (their report of 2026-12-11). Each line is now
    placed on the pixels nearer to it than to any other line, after the other ways fail."""
    if not has(SERIF):
        pytest.skip(f"{SERIF} not installed")
    raw = store.strokes("喜")
    char, outlines = glyphs.in_font(raw, SERIF)
    assert char != raw
    for left, corner, bottom in ((3, 4, 5), (9, 10, 11)):
        box = outlines[left].boundingRect().united(outlines[corner].boundingRect()).united(
            outlines[bottom].boundingRect())
        line = np.array(char.medians[left])
        assert np.ptp(line[:, 0]) < 0.3 * np.ptp(line[:, 1])  # upright
        assert outlines[left].boundingRect().width() < 0.3 * box.width()  # without the top bar
        assert outlines[corner].boundingRect().width() > 0.8 * box.width()  # with it
        assert np.array(char.medians[corner])[:, 1].min() < box.top() + 0.25 * box.height()  # along the top


def test_a_line_heading_elsewhere_than_make_me_a_hanzis_for_long_is_astray():
    """_astray matches the steps along two lines in order, so a stroke whose parts differ in
    length between styles does not head elsewhere; 号's bar, which took the slant of 丂's ㇉
    before the long bar, does."""
    bar = np.array([[0, 0], [400, 0.0]])
    assert glyphs._astray(np.array([[0, 0], [150, 0], [900, 0.0]]), bar) == 0
    corner = np.array([[0, 0], [300, 0], [300, 300.0]])
    assert glyphs._astray(np.array([[0, 0], [500, 0], [500, 100.0]]), corner) == 0  # 𠃍, wide and short
    assert glyphs._astray(np.array([[0, 190], [110, 0], [500, 0.0]]), bar) > glyphs.ASTRAY


def test_the_left_side_of_ri_in_he_runs_down_rather_than_along_the_slant_below_it(app, store):
    """In 喝, 日's 丨 (stroke 3) used to run down the slant of 勹 below 日, which belongs to 勹's
    丿 (stroke 7). A split is now taken first only if each line keeps heading where Make Me a
    Hanzi's does (_astray)."""
    if not has(SERIF):
        pytest.skip(f"{SERIF} not installed")
    raw = store.strokes("喝")
    char, outlines = glyphs.in_font(raw, SERIF)
    assert char != raw
    side = np.array(char.medians[3])
    assert np.ptp(side[:, 0]) < 0.3 * np.ptp(side[:, 1])  # upright
    slant = outlines[7].boundingRect()
    assert slant.width() > 200 and slant.height() > 200  # the whole slant


def test_a_split_is_judged_by_where_its_lines_head_only_as_it_is_taken(app, store):
    """Judging each attempt's lines before its serifs or legs were given back passed over sound
    splits of 嚼, 妒 and 霞 for worse ones: the line of 寸's dot in 嚼 (stroke 19) started about
    180 units from the dot, the end of 女's bar in 妒 (stroke 2) went to 丿, and in 霞 the second
    bars (strokes 9 and 14) shared the right sides of the boxes above them."""
    if not has(SERIF):
        pytest.skip(f"{SERIF} not installed")
    char, outlines = glyphs.in_font(store.strokes("嚼"), SERIF)
    dot = outlines[19].boundingRect().adjusted(-40, -40, 40, 40)
    assert dot.contains(QPointF(*char.medians[19][0]))
    _, outlines = glyphs.in_font(store.strokes("妒"), SERIF)
    assert outlines[2].boundingRect().right() > outlines[1].boundingRect().right()
    _, outlines = glyphs.in_font(store.strokes("霞"), SERIF)
    assert outlines[9].boundingRect().height() < 100 and outlines[14].boundingRect().height() < 100


def test_the_bottom_bar_of_che_in_zhen_runs_level_and_leaves_the_lower_curve_to_its_own_stroke(app, store):
    """In 阵, 车's bottom bar (stroke 4) used to take the lower curve of 阝's ㇌ (stroke 0) as
    well, its line running down that curve and then along the bar."""
    if not has(SERIF):
        pytest.skip(f"{SERIF} not installed")
    raw = store.strokes("阵")
    char, outlines = glyphs.in_font(raw, SERIF)
    assert char != raw
    ear, side = outlines[0].boundingRect(), outlines[1].boundingRect()
    assert ear.bottom() > side.top() + 0.6 * side.height()  # down to the lower curve
    assert np.ptp(np.array(char.medians[4])[:, 1]) < 60
    assert outlines[4].boundingRect().height() < 100


@fonts
@pytest.mark.parametrize("ch", list("呢吸"))
def test_the_bottom_bar_of_a_box_stops_at_the_box(app, store, family, ch):
    """口's bottom bar in 呢 used to rise on past 口's right side, across the paper towards 尼."""
    char, outlines = glyphs.in_font(store.strokes(ch), family)
    assert np.array(char.medians[2])[:, 0].max() < outlines[1].boundingRect().right() + 20


@pytest.mark.parametrize("ch", list("节花茶草英苦"))
def test_the_short_strokes_of_cao_keep_the_ink_below_the_bar(app, store, ch):
    """Noto Serif draws 艹 as one outline: the bar with two short strokes across it. The cuts
    where they meet used to leave a bridge at each corner, so the short strokes got only their
    tips above the bar, and these characters kept Make Me a Hanzi's strokes."""
    if not has(SERIF):
        pytest.skip(f"{SERIF} not installed")
    raw = store.strokes(ch)
    char, outlines = glyphs.in_font(raw, SERIF)
    assert char != raw
    bar = np.array(char.medians[0])[:, 1].max()
    for k in (1, 2):
        assert outlines[k].boundingRect().bottom() > bar + 40  # down past the bar
        line = np.array(char.medians[k])
        assert np.ptp(line[:, 0]) < 0.5 * np.ptp(line[:, 1])  # upright, not slanting off across the paper


@pytest.mark.parametrize("ch", list("木马在我国官沉楚起谈体桌集秘久啊森窗熄厨遵溶窟灌吼摊铺"))
def test_no_stroke_has_a_piece_of_another_strokes_ink_by_itself(app, store, ch):
    """Noto Serif's serifs and corners are cut off from their strokes where the outline turns
    inwards, and the vote used to give some to a stroke nearby: the shoulder at the top of 木's
    丨 to 丿, the triangle ending 我's long bar to the dot of 戈, the top right corner of 官's 㠯
    to the hook of 宀. Each showed by itself when that stroke was written. In 体 丿's line was
    lengthened up along 丨 into its shoulder, and in 森 the right 木's bar along the left one's
    into its end. 窗 and 熄 kept Make Me a Hanzi's strokes once the serifs went back, until the
    lines lengthened over them were cut back."""
    if not has(SERIF):
        pytest.skip(f"{SERIF} not installed")
    raw = store.strokes(ch)
    char, outlines = glyphs.in_font(raw, SERIF)
    assert char != raw
    for path in outlines:
        numbers = glyphs._pieces_of(glyphs._mask(path))
        assert numbers.max() == 0 or len(np.unique(numbers[numbers > 0])) == 1


def test_a_stroke_crossed_by_an_earlier_one_keeps_its_ink_beyond_the_crossing(app, store):
    """车's 丨 starts well above the turn of 𠄌, written before it, which takes the crossing."""
    if not has(SERIF):
        pytest.skip(f"{SERIF} not installed")
    char, outlines = glyphs.in_font(store.strokes("车"), SERIF)
    assert outlines[3].boundingRect().top() < np.array(char.medians[1])[:, 1].max() - 100


def test_a_stroke_that_took_a_larger_piece_of_another_keeps_its_own(app, store):
    """The vote gave 扌's bar in 掘 a piece of 尸's bar larger than its own; taking the larger
    piece for the stroke's own gave the real bar away. In 街 the first split, where 圭's bar and
    亍's second bar both run along 圭's bar, passed the checks once its serifs went back; it is
    judged before they do."""
    if not has(SERIF):
        pytest.skip(f"{SERIF} not installed")
    char, outlines = glyphs.in_font(store.strokes("掘"), SERIF)
    assert np.array(char.medians[0])[:, 0].max() < outlines[3].boundingRect().left()  # left of 尸
    assert outlines[0].boundingRect().right() < outlines[3].boundingRect().left()
    char, outlines = glyphs.in_font(store.strokes("街"), SERIF)
    assert np.array(char.medians[5])[:, 0].min() < np.array(char.medians[10])[:, 0].min() - 200  # 圭's bar
    assert outlines[10].boundingRect().left() > outlines[5].boundingRect().left() + 200


def test_each_row_gets_the_column_that_makes_the_total_least(app):
    rng = np.random.default_rng(1)
    for _ in range(100):
        n = int(rng.integers(1, 5))
        cost = rng.random((n, int(rng.integers(n, 7))))
        cols = glyphs._assign(cost)
        assert len(set(cols)) == n
        best = min(sum(cost[i, p[i]] for i in range(n)) for p in itertools.permutations(range(cost.shape[1]), n))
        assert cost[np.arange(n), cols].sum() == pytest.approx(best)


@fonts
def test_strokes_written_like_the_font_are_accepted(app, store, family):
    for ch in "我是的好国":
        char, _ = glyphs.in_font(store.strokes(ch), family)
        w = Writing(char)
        for median in reversed(char.medians):
            assert w.add(median).ok, (ch, family)
        assert w.complete


@fonts
@pytest.mark.parametrize("ch, k", [("我", 1), ("口", 1), ("了", 0), ("他", 2), ("他", 4), ("不", 0), ("十", 0),
                                   ("有", 3), ("是", 1), ("是", 2), ("日", 1), ("月", 1), ("在", 0)])
def test_each_line_runs_the_whole_length_of_its_stroke(app, store, family, ch, k):
    """我's bar is level in the font and rises in Make Me a Hanzi; the line used to stop where it
    left the bar, halfway, so a bar written right across was 'Wrong place'. Corners (口, 了,
    也) and hooks keep their whole line too."""
    char, outlines = glyphs.in_font(store.strokes(ch), family)
    py, px = np.nonzero(glyphs._mask(outlines[k]))
    pixels = np.stack([(px + 0.5) * glyphs.EM / glyphs.RASTER, (py + 0.5) * glyphs.EM / glyphs.RASTER], 1)
    far = glyphs._nearest(pixels, np.array(char.medians[k]))[0] > 80
    assert far.mean() <= 0.03


@fonts
def test_a_bar_written_right_across_is_taken_as_the_bar(app, store, family):
    char, outlines = glyphs.in_font(store.strokes("我"), family)
    bar = glyphs._mask(outlines[1])
    row = int(bar.sum(1).argmax())  # the bar's body, below its end serif
    xs = np.flatnonzero(bar[row]) * glyphs.EM / glyphs.RASTER
    y = (row + 0.5) * glyphs.EM / glyphs.RASTER
    w = Writing(char, given=frozenset(set(range(len(char.medians))) - {1}))
    verdict = w.add([(x, y) for x in np.linspace(xs.min() + 10, xs.max() - 10, 40)])
    assert verdict.ok and verdict.stroke == 1


@pytest.mark.skipif(not has(SERIF), reason=f"{SERIF} not installed")
def test_a_stroke_written_where_the_pad_draws_it_is_right_when_the_fit_has_gone_wrong(app, store, monkeypatch):
    """Logged, 着 in the serif font, every fourth point: begun with a horizontal of the top and a
    curve, taken for 目's inner horizontals, then 目's 𠃍, taken as nearly right, the fit put the
    character at half its height, so 目's left side, the long horizontal and the 丿 traced over its
    hint all failed as 'Wrong place', though each lies where the pad draws that stroke in the box.
    The 𠃍 is checked with the nearly right limits of the time, since the narrower ones reject it."""
    from chinese_daily import strokes

    monkeypatch.setattr(strokes, "NEARLY", 1.5)
    monkeypatch.setattr(strokes, "SHAPE_NEARLY", 0.62)
    char, _ = glyphs.in_font(store.strokes("着"), SERIF)
    w = Writing(char)
    begun = [
        [(445, 365), (449, 365), (461, 364), (485, 364), (530, 368), (602, 372), (697, 374), (799, 375), (859, 380)],
        [(338, 528), (343, 524), (362, 510), (390, 490), (422, 473), (461, 463), (524, 459), (618, 463), (722, 481),
         (746, 487)],
        [(312, 450), (321, 452), (346, 454), (380, 454), (415, 454), (451, 454), (495, 455), (548, 454), (602, 452),
         (647, 452), (672, 456), (679, 458), (688, 459), (703, 461), (712, 462), (724, 461), (736, 462), (756, 466),
         (776, 469), (782, 479), (789, 514), (791, 581), (791, 661), (790, 712), (786, 723)],
    ]
    for points in begun:
        assert w.add(points).ok
    assert w.frame[1] < 0.7  # squashed
    left = [(321, 542), (324, 544), (329, 549), (335, 572), (339, 638), (338, 755), (336, 892), (336, 983), (335, 1000)]
    long = [(1, 471), (5, 470), (33, 465), (90, 462), (168, 472), (257, 498), (353, 531), (468, 549), (603, 546),
            (742, 532), (852, 517), (913, 509), (921, 509)]
    sweep = [(518, 63), (517, 66), (514, 79), (509, 102), (502, 125), (487, 159), (459, 220), (419, 301), (367, 400),
             (306, 522), (247, 649), (202, 749), (171, 816), (149, 856), (133, 873), (125, 875)]
    assert [w.add(points).stroke for points in (left, long, sweep)] == [6, 4, 5]


@fonts
def test_a_line_stops_at_a_gap_in_the_paper(app, store, family):
    """我's dot is given a piece of the serif at the end of the bar below it; its line must not
    run on across the paper to it."""
    char, _ = glyphs.in_font(store.strokes("我"), family)
    dot, bar = np.array(char.medians[6]), np.array(char.medians[1])
    assert dot[:, 1].max() < bar[:, 1].mean() - 60


def test_pieces_of_ink_are_told_apart(app):
    mask = np.zeros((8, 8), bool)
    mask[1, 1:4] = mask[2, 4] = True  # touching corner to corner: one piece
    mask[5:7, 1] = True  # another
    pieces = glyphs._pieces_of(mask)
    assert pieces[1, 1] == pieces[2, 4] != pieces[5, 1] > 0
    assert (pieces > 0).sum() == mask.sum()


def test_without_a_font_or_its_glyph_the_strokes_stay_make_me_a_hanzis(app, store, monkeypatch):
    char = store.strokes("我")
    same, outlines = glyphs.in_font(char, None)
    assert same is char and len(outlines) == len(char.outlines)
    monkeypatch.setattr(glyphs, "_glyph", lambda ch, family: None)
    glyphs._cache.clear()
    same, _ = glyphs.in_font(char, "No Such Font")
    assert same is char
    glyphs._cache.clear()


def test_the_glyph_sits_in_the_character_square(app):
    if not has(SERIF):
        pytest.skip(f"{SERIF} not installed")
    box = glyphs._glyph("国", SERIF).boundingRect()
    assert 0 <= box.left() < 200 and 824 < box.right() <= 1024
    assert 0 <= box.top() < 200 and 824 < box.bottom() <= 1024
    assert QFont(SERIF).family() == SERIF


def test_a_split_is_stored_and_read_back_the_same(app, store, monkeypatch, tmp_path):
    if not has(SERIF):
        pytest.skip(f"{SERIF} not installed")
    monkeypatch.setattr(glyphs, "CACHE_FILE", tmp_path / "glyphs.sqlite")
    glyphs._cache.clear()
    char = store.strokes("国")
    made, outlines = glyphs.in_font(char, SERIF)
    glyphs._cache.clear()
    monkeypatch.setattr(glyphs, "_split", lambda char, family: pytest.fail("split again"))
    read, stored = glyphs.in_font(char, SERIF)
    assert np.allclose(np.array(read.medians[3]), np.array(made.medians[3]), atol=0.1)
    for a, b in zip(outlines, stored):
        assert abs(glyphs._mask(a).sum() - glyphs._mask(b).sum()) <= 2
    glyphs._cache.clear()
