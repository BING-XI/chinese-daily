"""Characters written from memory against real stroke data: size, position, order, wrong
places, wrong lengths, other characters, and strokes logged from the pen display."""

import math
import random

import pytest

from chinese_daily.paths import CONTENT_DB
from chinese_daily.store import Store
from chinese_daily.strokes import Writing, _resample, legs, segments, without_hook

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return Store(progress_path=tmp_path_factory.mktemp("p") / "p.sqlite")


def written(median, scale=1.0, shift=(0, 0), squash=1.0, wobble=6, seed=1):
    """A hand-drawn version of a median: many points with a smooth wobble, scaled about the
    centre (the width by `squash` as well) and shifted."""
    rng = random.Random(seed)
    phase = rng.uniform(0, 6.3)
    pts = _resample(median, 40)
    return [(512 + (x - 512) * scale * squash + shift[0] + wobble * math.sin(i / 5 + phase),
             512 + (y - 512) * scale + shift[1] + wobble * math.cos(i / 7 + phase))
            for i, (x, y) in enumerate(pts)]


@pytest.mark.parametrize("ch", list("我你是的了在人大这们"))
def test_a_character_is_accepted_in_order_reversed_or_shuffled(store, ch):
    char = store.strokes(ch)
    orders = [list(range(len(char.medians)))]
    orders.append(orders[0][::-1])
    orders.append(random.Random(ch).sample(orders[0], len(orders[0])))
    for order in orders:
        w = Writing(char)
        for n in order:
            v = w.add(written(char.medians[n], seed=n))
            assert v.ok, (ch, order, n, v.reason)
        assert w.complete


def test_small_narrow_off_centre_writing_is_accepted(store):
    char = store.strokes("我")
    w = Writing(char)
    for n, median in enumerate(char.medians):
        assert w.add(written(median, scale=0.6, squash=0.8, shift=(-150, 120), seed=n)).ok, n
    sx, sy, _, _ = w.frame
    assert 0.5 < sy < 0.7 and sx < sy


def test_a_stroke_in_the_wrong_place_fails(store):
    char = store.strokes("是")
    w = Writing(char)
    for n in range(5):
        assert w.add(written(char.medians[n], seed=n)).ok
    v = w.add(written(char.medians[5], shift=(-260, 0)))  # the vertical under the long horizontal, far left
    assert not v.ok and v.reason == "Wrong place"
    assert w.add(written(char.medians[5])).ok


def test_a_short_stroke_is_not_taken_for_a_long_one(store):
    char = store.strokes("我")
    w = Writing(char)
    long_diagonal = char.medians[4]
    v = w.add(written(long_diagonal, scale=0.2, shift=(150, -250)))
    assert not v.ok and v.reason == "Too short"


def test_a_stroke_of_the_wrong_length_says_so(store):
    char = store.strokes("是")
    w = Writing(char)
    for n in (0, 1, 4):
        assert w.add(written(char.medians[n], seed=n)).ok
    m = char.medians[8]  # the last, sweeping stroke, drawn a third of its length
    v = w.add(_resample(m, 40)[:14])
    assert not v.ok and v.reason == "Too short"


def test_strokes_from_the_pen_a_straight_line_is_not_taken_for_a_sweeping_stroke(store):
    """Logged: 是's long horizontal, then a stroke far too long for any horizontal of 日. The
    second used to turn the first into the sweeping last stroke so that both fitted."""
    horizontal = [(263, 495), (261, 492), (261, 489), (272, 483), (293, 475), (319, 469), (352, 466), (393, 467),
                  (443, 470), (503, 469), (568, 465), (629, 464), (683, 464), (729, 469), (766, 473), (790, 476)]
    rising = [(289, 387), (284, 387), (280, 387), (282, 387), (294, 382), (315, 370), (345, 354), (379, 340),
              (417, 328), (455, 319), (495, 311), (537, 303), (579, 292), (620, 281), (651, 276), (661, 277)]
    w = Writing(store.strokes("是"))
    assert w.add(horizontal).stroke == 4
    # Once nearly-right tries all open candidates, `rising` is at most nearly-right ("Too long") for
    # 日's bottom bar (ratio ~2.45 <= 2.5) and never relabels `horizontal` into the sweeping stroke 8.
    v = w.add(rising)
    assert w.labels[0] == 4 and (not v.ok or (v.stroke == 3 and v.nearly == "Too long"))
    # Clearly past NEARLY length limit, it fails outright and leaves labels untouched.
    w2 = Writing(store.strokes("是"))
    assert w2.add(horizontal).stroke == 4
    too_long = [(280 + (x - 280) * 1.2, y) for x, y in rising]
    assert not w2.add(too_long).ok and w2.labels == [4]


@pytest.mark.parametrize("ch,first,shift", [("我", 2, (200, 0)), ("是", 0, (0, 150)), ("的", 5, (-150, 60))])
def test_a_stray_first_stroke_does_not_stop_the_rest(store, ch, first, shift):
    """Logged: 我's vertical hook, written well right of the rest, set where every later stroke
    was expected, so even strokes traced over the hint failed."""
    char = store.strokes(ch)
    w = Writing(char)
    assert w.add(written(char.medians[first], shift=shift)).ok
    rest = [w.add(written(m, seed=n)).ok for n, m in enumerate(char.medians) if n != first]
    assert sum(rest) >= len(rest) - 1


def test_an_early_stroke_is_relabelled_when_later_strokes_show_what_it_was(store):
    char = store.strokes("是")
    w = Writing(char)
    w.add(written(char.medians[3]))  # the bottom of 日, alone: it could be any short horizontal
    for n in (0, 1, 2, 4, 5, 6, 7, 8):
        assert w.add(written(char.medians[n], seed=n)).ok, n
    assert w.complete and w.labels[0] == 3


def test_a_flick_at_the_end_of_a_stroke_is_forgiven(store):
    char = store.strokes("人")
    w = Writing(char)
    stroke = written(char.medians[0])
    end = stroke[-1]
    stroke += [(end[0] + 12 * k, end[1] - 14 * k) for k in range(1, 6)]  # the pen skids up and right
    assert w.add(stroke).stroke == 0


def test_strokes_drawn_backwards_are_accepted(store):
    char = store.strokes("我")
    w = Writing(char)
    for n, median in enumerate(char.medians):
        assert w.add(written(median, seed=n)[::-1]).stroke == n, n
    assert w.complete


def test_a_tap_is_ignored_and_a_scribble_fails(store):
    w = Writing(store.strokes("大"))
    assert w.add([(500, 500), (503, 502)]).tap
    v = w.add([(100, 100), (900, 900), (100, 900), (900, 100)])
    assert not v.ok and not v.tap and v.reason


def test_a_dot_smaller_than_a_tap_across_is_a_tap_however_long_its_path(store):
    """Their request of 2026-12-13 (strokes.is_tap): this dot, drawn where 他's 丿 begins, is 8 by 11
    units across, but the pen's jitter made its path 15.5 long, and it counted as a wrong stroke."""
    dot = [(275, 86), (275, 86), (275, 85), (275, 85), (275, 84), (274, 84), (274, 84), (274, 84), (274, 84),
           (274, 83), (274, 83), (274, 83), (275, 82), (276, 81), (277, 80), (278, 78), (280, 77), (282, 75)]
    w = Writing(store.strokes("他"))
    assert w.add(dot).tap and not w.strokes
    assert w.add([(275, 86), (275, 116)]).tap  # 30 units: below TAP=40, treated as accidental tap
    assert not w.add([(275, 86), (275, 131)]).tap  # 45 units: too short for a stroke, but no tap


def test_the_same_stroke_twice_is_already_written(store):
    char = store.strokes("大")
    w = Writing(char)
    assert w.add(written(char.medians[0])).ok
    assert w.add(written(char.medians[1])).ok
    assert w.add(written(char.medians[0], seed=3)).reason == "Already written"


@pytest.mark.parametrize("ch,other", [("是", "我"), ("的", "在"), ("你", "是")])
def test_another_characters_strokes_mostly_fail(store, ch, other):
    w = Writing(store.strokes(ch))
    medians = store.strokes(other).medians
    for n, m in enumerate(medians):
        w.add(written(m, seed=n))
    assert sum(w.shares()) < len(medians) / 2 and not w.complete  # shared strokes, such as a long horizontal, may pass


def test_every_course_character_has_strokes(store):
    chars = set("".join(r[0] for r in store.db.execute("SELECT hanzi FROM c.words WHERE source='hsk'")))
    missing = [c for c in chars if "一" <= c <= "鿿" and store.strokes(c) is None]
    assert not missing


@pytest.mark.parametrize("ch, n", [("会", 2), ("他", 1), ("想", 4), ("人", 0), ("一", 0)])
def test_a_third_of_the_strokes_rounded_down_is_given_at_random(store, ch, n):
    from chinese_daily.strokes import strokes_to_give

    char = store.strokes(ch)
    picks = [strokes_to_give(char) for _ in range(60)]
    assert all(len(p) == n for p in picks)
    if n:
        assert set().union(*picks) == set(range(len(char.medians)))  # every stroke is given now and then


def test_an_unnamed_part_is_the_strokes_no_named_part_has(store):
    from chinese_daily.strokes import part_strokes

    char = store.strokes("有")  # a hand Make Me a Hanzi doesn't name, and 月
    assert part_strokes(char, char.components.index("？")) == {0, 1}


def test_the_rest_fits_with_the_given_strokes(store):
    from chinese_daily.strokes import strokes_to_give

    random.seed(3)
    for ch in "你是的在我有不了他好想会":
        char = store.strokes(ch)
        for _ in range(3):
            given = strokes_to_give(char)
            w = Writing(char, given=frozenset(given))
            for k in range(len(char.medians)):
                if k not in w.given:
                    assert w.add(written(char.medians[k], scale=0.9, shift=(20, -15), seed=k)).ok, (ch, w.given, k)
            assert w.complete


def test_the_rest_has_to_fit_with_the_given_strokes(store):
    char = store.strokes("你")
    given = frozenset({0, 1})
    w = Writing(char, given=given)
    assert w.done == given and not w.complete
    assert w.add(written(char.medians[0], seed=0)).reason == "Already written"
    for k in range(2, len(char.medians)):
        assert w.add(written(char.medians[k], scale=0.9, shift=(20, -15), seed=k)).ok
    assert w.complete
    far = Writing(char, given=given)
    verdicts = [far.add(written(char.medians[k], scale=0.6, shift=(-150, 120), seed=k)) for k in range(2, 7)]
    assert sum(v.ok for v in verdicts) <= 1 and not far.complete


def test_the_build_splits_a_decomposition_into_its_top_level_parts():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    from build_strokes import top_parts

    assert top_parts("⿰亻也") == ["亻", "也"]
    assert top_parts("⿱⿰木木一") == ["⿰木木", "一"]
    assert top_parts("⿲彳亍丨") == ["彳", "亍", "丨"]
    assert top_parts("？") == [] and top_parts("") == [] and top_parts("⿰亻") == []


def test_part_notes_fit_the_characters_they_are_on(store):
    """content/parts.toml: a note naming an unnamed part is on a character that has one, its
    meanings are for parts the character has, and a 'whole' character names no part."""
    from chinese_daily.store import load_part_notes

    notes = load_part_notes()
    assert notes
    for ch, note in notes.items():
        char = store.strokes(ch)
        assert char is not None and len(ch) == 1, ch
        assert note.origin or store.char(ch).etym_hint, ch  # how the character came about
        if note.whole:
            assert not note.part and not note.meanings, ch
        if note.part:
            assert "？" in char.components and None in char.parts, ch
        assert set(note.meanings) <= set(char.components), ch
        assert note.sound in (None, "") or note.sound in char.components, ch


@pytest.mark.parametrize("shift, ok, nearly", [(100, True, ""), (170, True, "Wrong place"), (180, False, ""),
                                                (250, False, "")])  # 180 was nearly right before 2026-11-30
def test_a_stroke_a_little_out_of_place_is_nearly_right(store, shift, ok, nearly):
    """Strokes failing a check by less than a quarter of its limit again are taken, as nearly right."""
    char = store.strokes("十")
    w = Writing(char, given=frozenset({1}))
    v = w.add([(x, y + shift) for x, y in char.medians[0]])  # the bar, too low
    assert (v.ok, v.nearly) == (ok, nearly)
    assert w.nearly_right == (1 if nearly else 0)


@pytest.mark.parametrize("ch, k, hooked", [("就", 5, True), ("了", 1, True), ("他", 2, True), ("他", 4, True),
                                           ("心", 1, True), ("中", 1, False), ("口", 1, False), ("家", 2, False),
                                           ("断", 6, False), ("一", 0, False)])
def test_only_a_hook_that_goes_back_up_can_be_left_out(store, ch, k, hooked):
    """亅, 乚 and the like end in a hook going back up. 冖's hook goes down, as does the end of
    口's 𠃍 in Make Me a Hanzi, so a bar written alone isn't taken for 𠃍 without its hook."""
    assert (without_hook(store.strokes(ch).medians[k]) is not None) == hooked


@pytest.mark.parametrize("ch, k, nearly", [("就", 5, "No hook"), ("小", 0, "")])
def test_a_stroke_written_without_its_hook_is_taken(store, ch, k, nearly):
    """就's 亅 written as a straight line was Wrong shape, however often it was tried: a straight
    line looks more like 口's 丨 than like 亅. Now it is nearly right; with a shorter hook (小) it is
    right already."""
    char = store.strokes(ch)
    w = Writing(char, given=frozenset(set(range(len(char.medians))) - {k}))
    hookless = without_hook(char.medians[k])
    v = w.add(written([hookless[0], hookless[-1]]))  # straight from where the stroke starts to where its hook begins
    assert (v.ok, v.stroke, v.nearly) == (True, k, nearly)
    assert w.complete


def test_a_turning_stroke_may_be_written_in_parts_each_right_by_itself(store):
    """又's ㇇ in 对 as a horizontal and then the rest (their request, 6 December 2026): each part is
    right when written, and the stroke is written once both are. Until then the horizontal alone was
    refused with "This stroke turns a corner, so the pen must stay down as you round it"."""
    char = store.strokes("对")
    w = Writing(char)
    for n in (3, 2, 4, 1):  # 寸 and the dot first, as written on 2026-11-29
        assert w.add(written(char.medians[n])).ok
    first, rest = segments(char.medians[0])
    verdict = w.add(written(first))
    assert verdict.ok and verdict.part and verdict.stroke == 0 and 0 not in w.done and not w.complete
    assert [k for k, _line, _rest in w.part_lines()] == [0]
    assert not w.add(written(first)).ok  # the same part again
    verdict = w.add(written(rest)[::-1])  # either way round
    assert verdict.ok and not verdict.part and verdict.stroke == 0 and w.complete and not w.part_lines()
    assert max(w.closeness()) < 1


def test_the_parts_of_a_turning_stroke_may_come_in_any_order(store):
    """艮's 𠃍 in 很: the vertical first, other strokes between, then the horizontal."""
    char = store.strokes("很")
    k = next(k for k, m in enumerate(char.medians) if len(segments(m)) == 2 and char.parts and char.parts[k] == 1)
    w = Writing(char)
    for n in range(k):  # 彳 first
        assert w.add(written(char.medians[n])).ok
    across, down = segments(char.medians[k])
    assert w.add(written(down)).part and k not in w.done
    assert w.add(written(char.medians[k + 1])).ok
    assert w.add(written(across)).ok  # which may be taken for another horizontal of 艮 until that is written
    for n in range(k + 2, len(char.medians)):
        assert w.add(written(char.medians[n])).ok
    assert w.complete and not w.part_lines()


def test_a_turning_stroke_begun_in_parts_may_still_be_written_whole(store):
    char = store.strokes("对")
    w = Writing(char)
    for n in (3, 2, 4, 1):
        assert w.add(written(char.medians[n])).ok
    assert w.add(written(segments(char.medians[0])[0])).part
    assert w.add(written(char.medians[0])).ok and w.complete and not w.part_lines()
    assert len(w.strokes) == 5  # the part is dropped, uncounted


def test_a_part_of_a_turning_stroke_in_the_wrong_place_is_wrong(store):
    char = store.strokes("对")
    w = Writing(char)
    for n in (3, 2, 4, 1):
        assert w.add(written(char.medians[n])).ok
    low = [(x, y + 400) for x, y in segments(char.medians[0])[0]]
    assert not w.add(written(low)).ok and not w.part_lines()


def test_a_stroke_with_two_corners_may_be_written_in_three_parts_or_two(store):
    char = next(c for c in map(store.strokes, "马弓与") if c and any(len(segments(m)) == 3 for m in c.medians))
    k = next(k for k, m in enumerate(char.medians) if len(segments(m)) == 3)
    a, b, c = segments(char.medians[k])
    w = Writing(char)
    assert w.add(written(a)).part and w.add(written(c)).part and k not in w.done
    assert w.add(written(b)).ok and k in w.done
    w = Writing(char)
    assert w.add(written(a + b[1:])).part  # the first two segments in one
    assert w.add(written(c)).ok and k in w.done


def test_two_strokes_that_meet_at_a_corner_may_be_written_in_one(store):
    """女's rising stroke and its 撇 meet in the corner that is one stroke, ㇇, in 又: written
    in one, along and then down, they are both taken. Until 6 December 2026 that was a wrong
    stroke, as it was for them four times that night in 好."""
    for ch in "她好":
        char = store.strokes(ch)
        w = Writing(char)
        assert w.add(written(char.medians[0])).ok
        verdict = w.add(written(char.medians[2]) + written(char.medians[1]))
        assert verdict.ok and {1, 2} <= w.done, ch
        assert all(w.add(written(m)).ok for m in char.medians[3:]) and w.complete


def test_two_strokes_meeting_at_a_corner_may_still_be_two_strokes(store):
    char = store.strokes("她")
    w = Writing(char)
    assert all(w.add(written(m)).ok for m in char.medians) and w.complete


def test_a_box_may_be_written_in_one_stroke(store):
    """口 as one loop: up its left side, along the top and down the right, and back along the bottom."""
    char = store.strokes("口")
    w = Writing(char)
    verdict = w.add(written(char.medians[0])[::-1] + written(char.medians[1]) + written(char.medians[2])[::-1])
    assert verdict.ok and w.complete


def test_a_stroke_and_part_of_another_written_in_one_are_wrong(store):
    """口 as its top, left side and bottom in one: the top is only part of 𠃍, so nothing is taken."""
    char = store.strokes("口")
    w = Writing(char)
    verdict = w.add(written(legs(char.medians[1])[0])[::-1] + written(char.medians[0]) + written(char.medians[2]))
    assert not verdict.ok and not w.done


def test_strokes_that_do_not_meet_are_not_written_in_one(store):
    """八's two strokes do not meet: an angle drawn in one stroke is not 八."""
    char = store.strokes("八")
    top = tuple((p + q) / 2 for p, q in zip(char.medians[0][0], char.medians[1][0]))
    w = Writing(char)
    assert not w.add(written([char.medians[0][-1], top]) + written([top, char.medians[1][-1]], seed=2)).ok
    assert not w.done


def test_printed_strokes_meet_near_an_end_and_not_in_the_middle(store):
    """口's left side and its bottom meet in a corner. 王's upright meets the middle of each bar, so
    a bar and the upright written in one are no 王."""
    kou, wang, ba = (Writing(store.strokes(ch)) for ch in "口王八")
    assert kou._meet(kou._printed[0], kou._printed[2], kou.char.medians[2][0])
    assert kou._meet(kou._printed[1], kou._printed[2], kou.char.medians[2][-1])
    upright = wang.char.medians[2]
    assert not wang._meet(wang._printed[0], wang._printed[2], upright[0])
    assert not wang._meet(wang._printed[2], wang._printed[3], upright[-1])
    assert not ba._meet(ba._printed[0], ba._printed[1], ba.char.medians[0][0])
    char = wang.char
    assert not wang.add(written(char.medians[0]) + written(char.medians[2])).ok and not wang.done


def test_hooks_are_not_corners(store):
    corners = {ch: [len(legs(m)) // 2 for m in store.strokes(ch).medians] for ch in "对我口马"}
    assert corners == {"对": [1, 0, 0, 0, 0], "我": [0] * 7, "口": [0, 1, 0], "马": [1, 2, 0]}  # 亅 and 戈 hook


def test_joined_zi_strokes_with_shallow_bend_split_instead_of_flick_trimming(store):
    """Logged on 好 (2026-12-24): 子's ㇇ and 亅 drawn in one continuous stroke had only a ~41°
    bend at the ㇇→亅 join and looked like 亅 alone once without_flicks trimmed 15% off the start.
    The strict multi-stroke split at the shallower bend must beat the flick-trimmed or loose
    single-stroke match, and messy() must also rescue it when shifted out of place."""
    hao = store.strokes("好")
    # Logged third stroke of 好 (㇇ + 亅 in one), shifted into Make Me a Hanzi coordinates
    joined = [
        (584, 179), (620, 171), (661, 170), (702, 171), (742, 172), (783, 175), (820, 183),
        (809, 218), (786, 251), (759, 282), (730, 310), (711, 344), (715, 384), (719, 425),
        (721, 465), (722, 506), (723, 547), (722, 588), (718, 628), (717, 669), (718, 710),
        (712, 750), (706, 791), (704, 832), (696, 871), (659, 883), (619, 888), (578, 889),
        (537, 886), (500, 871),
    ]
    w = Writing(hao, given=frozenset({0, 1, 2}))
    v = w.add(joined)
    assert v.ok and not v.nearly and {3, 4} <= w.done

    # Shifted far enough to fail add(), messy() still splits and rescues both strokes
    w_messy = Writing(hao, given=frozenset({0, 1, 2}))
    shifted = [(x + 150, y + 160) for x, y in joined]
    assert not w_messy.add(shifted).ok
    assert w_messy.messy([shifted]) == {0: [3, 4]}


@pytest.mark.parametrize("ch, pair", [("字", (3, 4)), ("孩", (0, 1)), ("好", (3, 4)), ("了", (0, 1))])
def test_printed_zi_component_drawn_in_one_splits_at_shallow_bend(store, ch, pair):
    """字 and 孩 have printed ㇇→亅 joins under 60°, so drawing them in one stroke relies on the
    softer-bend fallback."""
    char = store.strokes(ch)
    a, b = pair
    others = frozenset(set(range(len(char.medians))) - {a, b})
    w = Writing(char, given=others)
    v = w.add(list(char.medians[a]) + list(char.medians[b][1:]))
    assert v.ok and w.complete


def test_hooked_single_stroke_drawn_first_is_not_falsely_split(store):
    """A single hooked stroke (到's 亅 or 间's 𠃌) that matches strictly untrimmed must not be split
    into two strokes just because without_flicks also offers a hook-trimmed variant."""
    for ch, k in (("到", 7), ("间", 2)):
        char = store.strokes(ch)
        w = Writing(char)
        v = w.add(written(char.medians[k]))
        assert v.ok and len(w.done) == 1, (ch, w.done)


def test_open_stroke_resemblance_and_partial_turning_messy_completion(store):
    """Open-stroke resemblance ensures already-written straight strokes do not lock out open
    strokes, and messy() can finish a turning stroke whose first part already matched."""
    from chinese_daily.strokes import segments

    ch = store.strokes("又")
    # Stroke 0 of 又 is a turning stroke (㇇); draw its first part cleanly, then a shifted second part
    w = Writing(ch)
    parts = segments(ch.medians[0])
    assert len(parts) == 2
    assert w.add(parts[0]).part
    shifted_rest = [(x + 140, y + 120) for x, y in parts[1]]
    assert not w.add(shifted_rest).ok
    assert w.messy([shifted_rest]) == {0: [0]}


def test_in_font_preserves_kai_medians(app, store):
    from PySide6.QtGui import QFontDatabase
    from chinese_daily.glyphs import in_font

    if "Noto Serif CJK SC" not in QFontDatabase.families():
        pytest.skip("Noto Serif CJK SC not installed")
    base = store.strokes("吃")
    adapted, _ = in_font(base, "Noto Serif CJK SC")
    assert adapted.kai_medians is not None and len(adapted.kai_medians) == len(base.medians)


def test_messy_relabels_shifted_parallel_strokes_in_jia(app, store):
    """Regression for 家 (2026-12-29): when one of three parallel sweeps (strokes 4, 6, 7) fails
    strict placement, the strict relabeller shifts strokes 4 and 6 down to 6 and 7, stranding
    stroke 4 far above the rejected bottom sweep. messy() must shift the accepted strokes back
    to 4 and 6 and recognise the rejected bottom sweep as messy stroke 7 (even with strict
    junction checking)."""
    from PySide6.QtGui import QFontDatabase
    from chinese_daily.glyphs import in_font

    if "Noto Serif CJK SC" not in QFontDatabase.families():
        pytest.skip("Noto Serif CJK SC not installed")
    base = store.strokes("家")
    ch, _ = in_font(base, "Noto Serif CJK SC")
    drawn = [
        [(226, 128), (335, 117), (444, 137), (555, 136), (666, 132), (776, 125), (886, 128), (838, 183)],
        [(237, 66), (226, 77), (216, 95), (206, 114), (196, 133), (187, 152), (177, 171), (168, 190)],
        [(525, 35), (535, 47), (546, 59), (560, 67), (575, 74), (591, 79), (607, 83), (622, 89)],
        [(136, 284), (244, 281), (352, 279), (460, 276), (569, 275), (678, 274), (786, 277), (892, 282)],
        [(585, 266), (567, 347), (519, 427), (458, 495), (389, 557), (308, 601), (221, 629), (130, 644)],
        [(519, 452), (609, 528), (686, 616), (732, 723), (680, 825), (572, 871), (455, 891), (337, 889)],
        [(677, 634), (642, 672), (596, 700), (547, 722), (497, 740), (446, 756), (394, 771), (342, 782)],
        [(580, 552), (556, 570), (520, 600), (482, 626), (441, 649), (398, 668), (353, 682), (307, 685)],
        [(654, 551), (668, 539), (692, 520), (715, 501), (737, 481), (758, 458), (778, 436), (794, 412)],
        [(736, 497), (759, 531), (781, 566), (812, 595), (844, 623), (881, 643), (922, 653), (964, 654)],
    ]
    w = Writing(ch)
    wrong = [pts for pts in drawn if not w.add(pts).ok]
    assert len(wrong) == 1
    found = w.messy(wrong, relax_clash=False)
    assert found == {0: [7]}
    assert w.done | {7} == set(range(10))
    assert 4 in w.done and 6 in w.done


def test_messy_relabels_shifted_parallel_strokes_in_base_jia(store):
    """Font-independent regression for parallel-sweep relabelling in 家 (also runs on Windows CI)."""
    ch = store.strokes("家")
    drawn = [
        [(226, 128), (335, 117), (444, 137), (555, 136), (666, 132), (776, 125), (886, 128), (838, 183)],
        [(237, 66), (226, 77), (216, 95), (206, 114), (196, 133), (187, 152), (177, 171), (168, 190)],
        [(525, 35), (535, 47), (546, 59), (560, 67), (575, 74), (591, 79), (607, 83), (622, 89)],
        [(136, 284), (244, 281), (352, 279), (460, 276), (569, 275), (678, 274), (786, 277), (892, 282)],
        [(585, 266), (567, 347), (519, 427), (458, 495), (389, 557), (308, 601), (221, 629), (130, 644)],
        [(519, 452), (609, 528), (686, 616), (732, 723), (680, 825), (572, 871), (455, 891), (337, 889)],
        [(677, 714), (642, 752), (596, 780), (547, 802), (497, 820), (446, 836), (394, 851), (342, 862)],
        [(580, 552), (556, 570), (520, 600), (482, 626), (441, 649), (398, 668), (353, 682), (307, 685)],
        [(654, 551), (668, 539), (692, 520), (715, 501), (737, 481), (758, 458), (778, 436), (794, 412)],
        [(736, 497), (759, 531), (781, 566), (812, 595), (844, 623), (881, 643), (922, 653), (964, 654)],
    ]
    w = Writing(ch)
    wrong = [pts for pts in drawn if not w.add(pts).ok]
    assert len(wrong) == 1
    assert 4 not in w.done
    found = w.messy(wrong, relax_clash=False)
    assert found == {0: [7]}
    assert w.done | {7} == set(range(10))
    assert 4 in w.done and 6 in w.done
