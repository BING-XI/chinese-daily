"""
The writing pad: a full-screen window on the pen display where you write a test's characters.

You write the words from memory in empty boxes, one to a character, with a wider gap between words,
in one row or in two, whichever gives the bigger boxes. Each word is labelled with what the lesson window
shows of it (its pinyin and meanings, or one of them), and, where the window explains the parts of the
characters, the parts written in full so far are shown with it. The label goes on one line above the
word's boxes, and the parts on one line under them; or, for two words where that gives bigger boxes,
both go in a column to the left of the boxes, with each word in a row of its own (_layout). A label
too long for its room shows its first meaning alone, and only then is shrunk to fit, so that the boxes
keep their size; and it keeps clear of the word before's Skip button (until 5 December 2026 it began
16 px after it, so that "Skip yòng" read as one, and at 135% it was shrunk to 60%).

The words and characters may be written in any order: each stroke goes to the box it is written in.
With more than one word on the pad, each word has a Skip button at the end of its label. A skipped word
takes no more strokes and is left unfinished; its answer is shown with the others' after the test, and
the button then undoes the skip. The test is over when every word is written or skipped.

Each stroke is checked when the pen lifts (strokes.py). Strokes may come in any order and either way
round, and each has to be the right shape, and in the right place relative to the strokes already
written, allowing for the size, position and proportions of your writing. Strokes that meet at a
corner may be written in one, without lifting the pen, and a stroke that turns a corner may be written
in parts, each of which is right by itself and shows as that part of the printed stroke (part_outline).
Printed strokes are drawn in
the hanzi font of the reading pages (glyphs.py). A right stroke is replaced by the printed stroke,
drawn at the printed size and place in the box, whatever the size and place of your writing, as are
hints and the answer. A wrong one shows red and fades, and the top of the pad says why ("Wrong place",
"Too short"). A stroke taken as part of a turning stroke, and shown right, that turns out to be no
stroke once that stroke is written whole (strokes.Writing.stray; their request of 2026-12-19) counts as
wrong then, and fades in red too.

A character can start with a third of its strokes, chosen at random, already written for you (see
LessonWindow and strokes.strokes_to_give): they look like your own, the rest has to fit with them, and
they do not count towards the score. After two misses in a row in a box, the pad shows its next stroke
in pale red.

On a re-test (a writing test of a word whose last writing try that day was not right), each character
written right in that try is filled in (start with `filled`; LessonWindow._fill_in_right; their
request of 2026-12-11): its strokes are all given, in grey, so that it takes no strokes and counts
nothing in the score, and it is left out of the characters written (DrawingResult.chars, unaided), so
that it is not counted as written a second time that day.

A character written reliably (LessonWindow._drawn_whole: in full, with no stroke shown, on two days)
is drawn whole, whatever the other characters of its word: its strokes
are not checked as the pen lifts but stay as drawn, in ink, with no hint, no given strokes and nothing
said, so that no stroke can be tried and kept by guesswork (their request, 2026-12-02; for each
character on its own since 2026-12-04, when 人 in 家人 was written stroke by stroke because 家 was not
yet written reliably). **Undo** (or Backspace) at the start of the word's label line takes the last
stroke drawn whole back. **Done** at the end of the label line, or Enter in the lesson window for every
word, judges the strokes of the word's characters drawn whole in the order drawn, with the same checks
(until 2026-12-05 Undo stood just left of Done, 8 px apart, and Done cannot be taken back): right
ones are replaced by the printed strokes and wrong ones stay red, and a stroke drawn once the
character is complete is wrong too, as is a part of a turning stroke that is no stroke once that
stroke is written whole, right or messy (strokes.Writing.stray). Each character is then read as a
reader would (recognise.py): one that reads as another (末 drawn for 未, 不 with its vertical through
the top line, read as 木) shows that
character in red in its box's corner, with your strokes as drawn over the printed ones in pale red,
and its word scores at most MISREAD_SCORE, just under the mark
for right, unless you accept your writing (A in the lesson window). In one that does not, a wrong
stroke may be only messy (strokes.Writing.messy): the right stroke with poor proportions, but not
crossing another where it should not (their request of 2026-12-11, after 现 in 出现 failed on 见's 丨
and 𠃍, drawn too tall). A messy stroke shows in UNTIDY rather than red, is no mistake, and counts
MESSY_WORTH for each printed stroke it is taken as. A character right with messy strokes is untidy,
and so is one under the mark for right with no stroke wrong but messy ones that the reader reads
right (recognise.SURE), which scores the mark (WRITE_RIGHT; their request of 2026-12-10, after 59 of
268 characters drawn whole had a wrong stroke and read right; until 2026-12-11 whatever its wrong
strokes, which all showed in UNTIDY). So a character drawn whole is read as another, drawn wrong
(under the mark), right, or untidy, and the stroke log says which (`_Box.outcome`).

Each box has a switch above it, **Autocorrect | Freehand**, while its character is not yet
finished, which puts that character into one way or the other for this test, whichever the lesson
chose (their request of 2026-12-04; until 2026-12-05 one switch at the top right of the pad switched
every character at once). Strokes drawn freehand are checked in the order drawn when switched to
autocorrect, right ones kept and the rest counted as wrong; strokes already checked stay when
switched to freehand, and a character not yet begun loses the strokes drawn for it, which come
back if it is switched back before a stroke is drawn. A character switched to freehand after strokes
were checked is not read as a reader would (it was not drawn whole). The switches sit in a band above
the boxes, not in them, so that a stroke begun in a box's corner is never taken for a tap on its
switch. A switch, like the Skip, Undo and Done buttons, acts when the pen lifts from it without
having moved off it (a tap): a stroke begun on one and drawn into a box is a stroke in that box.
Until 5 December 2026 a switch acted as the pen touched it, so that a stroke begun a few pixels above
its box turned the character to freehand and was lost, and with it the strokes drawn for you.

A character not written right in a test is copied on the pad after the test's result
(LessonWindow.render_copy; start with `copy`): its printed character stands in a box of its own, as
strokes given, with an empty box beside it to draw it in whole, judged with Done (every copy since
the evening of 2026-12-05; that morning only a character drawn whole in the test was). Each pair is
a word of its own on the pad, whose label names the character copied (since 2026-12-06). A copy has
no switch and no score, and its strokes are logged as copied.

The test of characters mixed up in a writing test is written on the pad too
(LessonWindow.render_similar_test; their request of 2026-12-11): each gap of its words is a box of
its own, labelled with its word and that word's meaning, drawn whole at first. Each box has the
switch (their request of 2026-12-12): Autocorrect checks strokes against the gap's character, so a
stroke it turns down tells which character goes in the gap. For that reason the boxes had no switch
on 2026-12-11; they chose this over checking strokes against every character of the comparison.

A word scores the share of its strokes written from memory, each stroke counting by how close it came
to the printed one: 1 for a perfect stroke, 0.97 for a usual good one (at 0.7 of the checker's limits),
0.94 for one at the limits, 0.92 for one at the limits of nearly right, and half for one STROKE_HALF
times as far off (stroke_worth). A stroke shown, or not written, counts nothing, and each wrong stroke
takes off a quarter of a stroke (DrawingResult.score). After the test, show_answer() adds the strokes
you did not write, in pale red. Every stroke is logged to data/strokes.jsonl, to check the checker,
and so is how each character drawn whole reads.
"""

from __future__ import annotations

import dataclasses
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPainterPathStroker, QPen,
                           QScreen, QTextDocument)
from PySide6.QtWidgets import QWidget

from . import recognise
from . import theme as t
from .memory import WRITE_RIGHT
from .paths import DATA
from .glyphs import in_font, svg_path  # noqa: F401 (svg_path for the tests)
from .strokes import Character, Point, Writing, _cut, _length, is_tap

HINT_AFTER = 2  # misses in a row before the pad shows a stroke
MISTAKE_COST = 0.25  # strokes' worth of the score each wrong stroke takes off
MISREAD_SCORE = WRITE_RIGHT - 0.01  # a character drawn whole that reads as another scores at most this
MESSY_WORTH = 0.75  # what a messy stroke counts for, for each printed stroke it is taken as (a right one up to 1)
STROKE_HALF = 3.5  # a stroke this many times its checker's limits off counts half (stroke_worth)
FADE_MS = 600
PART_CORNER = 60  # how far round a corner, in box units, a part's share of the printed stroke goes
PART_LANE = 260  # the width, in box units, of the band along a part's line that its share of the printed stroke lies in
MESSAGE_MS = 1800
STROKE_LOG = DATA / "strokes.jsonl"
GAP, WORD_GAP, ROW_GAP = 16, 64, 20  # between a word's boxes, between words, between rows
SIDE_GAP = 24  # between a column of labels and the boxes
MESSAGE_BAND = 40  # room at the top for what the pad says about a stroke
MARGIN = 10  # at the bottom, and between the outermost label or Skip button and the pad's edge
WIDTH_USED = 0.97  # of the pad's width, at most
SKIP_WIDTH, SKIP_HEIGHT = 100, 36  # a Skip button, at the end of its word's label
OVERHANG = WORD_GAP / 2 - 8  # how far a label line and its Skip button reach past the word's boxes
TAP_SLACK = 8  # how far the pen may stray off a switch or button it touched and still tap it
UNDO_GAP = 40  # at least, between Undo, at the start of its word's label line, and Done, at the end
MODES = ("Autocorrect", "Freehand")  # a box's switch: each stroke checked as the pen lifts, or the character drawn whole
MODE_WIDTH, MODE_HEIGHT = 124, 32  # each of its halves, at most: the switch is no wider than its box
LINE_GAP = 6  # between a label line and its boxes, and between the boxes and their notes
PIECE_GAP = "&nbsp;&nbsp;&nbsp;"  # between the pieces of a label (pinyin, meanings) or of the notes (parts)
LABEL_PT, TEXT_PT, PART_PT = 22, 12, 18  # a label's meanings or pinyin alone, other text, a part's character
READING_PT = 32  # a label's pinyin beside its meanings, larger than they are (LessonWindow._pad_label, _copy_label)
LABEL_SIZE = re.compile(r"font-size:\s*([\d.]+)pt")  # the sizes a label's text is set in (start)
# how far a note, or a label beside its boxes, too long for its room is shrunk (then cut off); a label
# on its line above the boxes is shrunk until it fits (paintEvent)
MIN_TEXT_SCALE = 0.6


def part_outline(outline: QPainterPath, line: list[Point], rest: list[list[Point]] = ()) -> QPainterPath:
    """The share of a printed stroke's outline that lies along this part of its line (a part of a
    turning stroke written by itself: Writing.part_lines): what is within half PART_LANE of the
    line, cut square at its ends, and not along the `rest` of the stroke further than PART_CORNER
    from where that leaves the part (the corner itself goes with the part)."""
    def band(points: list[Point]) -> QPainterPath:
        path = QPainterPath(QPointF(*points[0]))
        for x, y in points[1:]:
            path.lineTo(x, y)
        stroker = QPainterPathStroker()
        stroker.setWidth(PART_LANE)
        stroker.setCapStyle(Qt.FlatCap)
        stroker.setJoinStyle(Qt.RoundJoin)
        return stroker.createStroke(path)

    shown = outline.intersected(band(line))
    for other in rest:
        length = _length(other)
        if length <= PART_CORNER:
            continue
        at_start = min(math.dist(other[0], q) for q in (line[0], line[-1])) < min(math.dist(other[-1], q) for q in (line[0], line[-1]))
        head, tail = _cut(other, PART_CORNER / length if at_start else 1 - PART_CORNER / length)
        shown = shown.subtracted(band(tail if at_start else head))
    return shown


def stroke_worth(closeness: float) -> float:
    """What a stroke counts for, from 1 down, by how much of its checker's limits it used
    (Writing.closeness), falling ever faster the further off it was."""
    return 2 ** -((closeness / STROKE_HALF) ** 2)


@dataclass
class DrawingResult:
    strokes: int  # strokes in the word, besides those given
    drawn: int  # strokes drawn right, besides those given
    mistakes: int  # wrong strokes, besides messy ones
    hinted: int  # strokes the pad had to show
    given: int = 0  # strokes drawn for you before the test
    nearly: int = 0  # strokes taken as only nearly right
    skipped: bool = False  # the word was skipped on the pad
    recalled: float | None = None  # what the strokes drawn without being shown count for (stroke_worth,
    # and MESSY_WORTH for a messy one); all those drawn, at 1 each, if None
    chars: tuple[tuple[str, float], ...] = ()  # each character and its own score, in order, as its strokes go
    misread: tuple[tuple[str, str], ...] = ()  # each character drawn whole that reads as another, and that one
    untidy: tuple[str, ...] = ()  # each character drawn whole that counts as right but is messy (_Box.untidy)
    messy: int = 0  # wrong strokes of characters drawn whole that are only messy (strokes.Writing.messy)
    accepted: bool = False  # the writing was accepted as right although a character reads as another
    whole: tuple[str, ...] = ()  # the characters drawn whole, in order
    filled: tuple[str, ...] = ()  # the characters filled in on a re-test (_Box.filled), in order: none in `chars`

    @property
    def complete(self) -> bool:
        return self.drawn == self.strokes

    @property
    def score(self) -> float:
        """The share of the strokes written from memory: each stroke drawn without being shown
        counts by how close it came (stroke_worth), each wrong stroke takes off MISTAKE_COST, and
        a stroke shown or not written counts nothing. A word with a character drawn whole that reads
        as another (recognise.py) scores at most MISREAD_SCORE, unless the writing was accepted."""
        if not self.strokes:
            return 1.0
        recalled = self.drawn if self.recalled is None else self.recalled
        score = max(0.0, recalled - MISTAKE_COST * self.mistakes) / self.strokes
        return min(score, MISREAD_SCORE) if self.misread and not self.accepted else score

    @property
    def char_scores(self) -> tuple[tuple[str, float], ...]:
        """Each character and its own score, a character that reads as another at most MISREAD_SCORE
        unless the writing was accepted."""
        wrong = {ch for ch, _ in self.misread} if not self.accepted else set()
        return tuple((ch, min(score, MISREAD_SCORE) if ch in wrong else score) for ch, score in self.chars)


@dataclass
class _Box:
    char: Character | None
    given: set[int] = field(default_factory=set)  # strokes drawn for you before the test
    misses: int = 0  # misses since the last right stroke
    wrong: int = 0  # wrong strokes in all
    hinted: set[int] = field(default_factory=set)
    font: str | None = None  # the hanzi font to draw strokes in; Make Me a Hanzi's own if None
    whole: bool = False  # drawn whole: judged all at once (judge), not stroke by stroke
    filled: bool = False  # filled in on a re-test, as written right in the try before: every stroke given (start)
    judged: bool = False  # drawn whole and judged
    inked: list[list[Point]] = field(default_factory=list)  # drawn whole: the strokes as drawn, in box units
    wrong_ink: list[list[Point]] = field(default_factory=list)  # drawn whole: those judged wrong
    # drawn whole: the wrong strokes that are only messy, by their place in wrong_ink, and the printed
    # strokes each is taken as (strokes.Writing.messy)
    messy: dict[int, list[int]] = field(default_factory=dict)
    reading: recognise.Reading | None = None  # drawn whole: how the drawing reads (recognise.py)
    checked: bool = False  # switched to freehand after strokes were checked: not read as a reader would
    writing: Writing | None = None
    outlines: list[QPainterPath] = field(default_factory=list)
    offered: set[int] = field(default_factory=set)  # the strokes given at the start, which come back (set_freehand)

    def __post_init__(self):
        self.offered = set(self.given)
        if self.char:
            self.char, self.outlines = in_font(self.char, self.font)
            if self.filled:  # its strokes as the font has them
                self.given = set(range(len(self.char.medians)))
            self.writing = Writing(self.char, given=frozenset(self.given))

    @property
    def drawn(self) -> set[int]:
        """The printed strokes drawn right (which may change as later strokes are written)."""
        return self.writing.done if self.writing else set()

    @property
    def total(self) -> int:
        return len(self.char.medians) if self.char else 0

    @property
    def complete(self) -> bool:
        return len(self.drawn) == self.total

    @property
    def outright(self) -> int:
        """The wrong strokes that are not only messy."""
        return self.wrong - len(self.messy)

    @property
    def recalled(self) -> float:
        """What the strokes drawn without being shown count for: each right one by how close it came
        (stroke_worth), and each messy one MESSY_WORTH for each printed stroke it is taken as."""
        if not self.writing:
            return 0.0
        w = self.writing  # a part of a turning stroke counts for its share of the stroke
        return float(sum(stroke_worth(x) * share for k, x, share in zip(w.owners(), w.closeness(), w.shares())
                         if k not in self.hinted and k not in self.given)
                     + MESSY_WORTH * sum(len(ks) for ks in self.messy.values()))

    @property
    def own_score(self) -> float:
        """The character's score by its strokes alone (as DrawingResult.score)."""
        strokes = self.total - len(self.given)
        return max(0.0, self.recalled - MISTAKE_COST * self.outright) / strokes if strokes else 1.0

    @property
    def untidy(self) -> bool:
        """Drawn whole, judged and not read as another, and right by its strokes with messy ones; or
        under the mark for right with no stroke wrong but messy ones, and read right by the reader
        (recognise.Reading.read_right)."""
        if not self.judged or (self.reading is not None and self.reading.misread):
            return False
        if self.own_score >= WRITE_RIGHT:
            return bool(self.messy)
        return not self.outright and self.reading is not None and self.reading.read_right

    @property
    def credited(self) -> float:
        """What the strokes count for in the score (recalled): for an untidy character under the mark,
        as much as makes its own score the mark."""
        if self.untidy and self.own_score < WRITE_RIGHT:
            return WRITE_RIGHT * (self.total - len(self.given)) + MISTAKE_COST * self.outright
        return self.recalled

    @property
    def outcome(self) -> str:
        """For a character drawn whole and judged: "misread" (read as another), "untidy", "right" or
        "wrong" (drawn wrong: under the mark for right)."""
        if self.reading is not None and self.reading.misread:
            return "misread"
        return "untidy" if self.untidy else "right" if self.own_score >= WRITE_RIGHT else "wrong"

    @property
    def next_stroke(self) -> int:
        """The first stroke, in the proper order, not yet drawn."""
        return next(k for k in range(self.total) if k not in self.drawn)


def pen_display() -> QScreen | None:
    """The pen display, found by its name (a Wacom, Huion or XP-Pen screen), if one is connected."""
    for screen in QGuiApplication.screens():
        text = f"{screen.manufacturer()} {screen.model()} {screen.name()}".lower()
        if any(brand in text for brand in ("wacom", "huion", "xp-pen", "xppen", "gaomon")):
            return screen
    return None


@dataclass
class _Layout:
    """Where everything on the pad goes."""

    beside: bool  # labels in a column left of the boxes, each word in a row of its own (else above)
    size: float  # each box's side
    boxes: list[QRectF]
    labels: list[QRectF]  # each word's
    notes: list[QRectF]
    skips: list[QRectF]
    switches: list[QRectF] = field(default_factory=list)  # each box's Autocorrect | Freehand switch, above it


class DrawingPad(QWidget):
    finished = Signal()  # every word written or skipped
    stroke_done = Signal()  # the pen lifted

    def __init__(self, keys_to: QWidget | None = None):
        super().__init__(None, Qt.Window)
        self.keys_to = keys_to  # the lesson window, which gets any keys typed here
        self.reader = recognise.shared()  # reads a character drawn whole, as a reader would
        self.setWindowTitle("Chinese Daily: writing pad")
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowFlag(Qt.WindowDoesNotAcceptFocus)
        self.setCursor(Qt.CrossCursor)
        self.setMinimumSize(400, 300)
        self.mode = "write"
        self.boxes: list[_Box] = []
        self.current = 0  # the box written in last, or the next one to write in; outlined
        self.points: list[QPointF] = []
        self.widths: list[float] = []
        self.failed: list[tuple[QPainterPath, int]] = []  # (pen path, box) fading out
        self.words: list[int] = []  # characters in each word, in order
        self.labels: list[str] = []  # each word's label (HTML), shown above its boxes
        self.label_pt = LABEL_PT  # the largest size of the labels' text (start), whose line their line is as high as
        self.short_labels: list[str] = []  # each shortened, for a label too long for its room (LessonWindow._pad_label)
        self.notes: list[str] = []  # each word's parts written so far (HTML), shown under its boxes
        self.explain = False  # whether there is room for notes
        self.skipped: set[int] = set()  # words skipped
        self.whole: set[int] = set()  # the boxes drawn whole (judged all at once)
        self.copy = False  # characters copied from the printed ones beside them, after a test (start)
        self.inked_order: list[int] = []  # the boxes of the strokes drawn whole, in the order drawn
        self.undone: list[tuple[int, list[Point]]] = []  # strokes drawn whole taken back (undo), with their boxes
        self.unfinished: set[int] = set()  # boxes outlined as not yet written (mark_unfinished)
        self.tablet_down = False
        self.pressed: tuple[Callable[[], None], QRectF] | None = None  # the switch or button the pen touched
        self.message = ""
        self.message_nearly = False  # the message says a stroke was nearly right (in ink, not red)
        self.fade = QTimer(self, singleShot=True, timeout=self._clear_failed)
        self.message_timer = QTimer(self, singleShot=True, timeout=self._clear_message)

    # ------------------------------------------------------------ word
    def start(self, chars: list[Character | None], words: list[int] | None = None,
              given: list[set[int]] | None = None, font: str | None = None,
              labels: list[str] | None = None, explain: bool = False, whole: list[bool] | None = None,
              copy: bool = False, short_labels: list[str] | None = None,
              filled: list[bool] | None = None) -> None:
        """Boxes for the characters of one or more words; `words` gives each word's length,
        `given` the strokes of each character drawn for you, `font` the hanzi font to draw
        strokes in, `labels` each word's label (HTML), `short_labels` each one shortened
        (LessonWindow._pad_label), for a label too long for its room, `explain` whether to leave
        room under each word for the parts written (set_notes), `whole` whether each character is drawn
        whole (judged at the end, with no strokes given), and `filled` whether each is filled in on a
        re-test (every stroke given, in grey, and nothing to write: see the top of this file). With
        `copy` the boxes are for copying characters after a test: a box given every stroke is the
        printed character to copy, and the pad has no Autocorrect | Freehand switch."""
        self.mode = "write"
        self.copy = copy
        self.words = words or [len(chars)]
        assert sum(self.words) == len(chars)
        filled = [bool(c) and bool(filled and i < len(filled) and filled[i]) for i, c in enumerate(chars)]
        self.whole = {i for i, on in enumerate(whole or []) if on and i < len(chars) and chars[i] and not filled[i]}
        if self.whole:
            self.reader.warm()
        given = given or [set()] * len(chars)
        self.boxes = [_Box(c, set(g) if c and i not in self.whole else set(), font=font, whole=i in self.whole,
                           filled=filled[i])
                      for i, (c, g) in enumerate(zip(chars, given))]
        self.inked_order = []
        self.undone = []
        self.labels = list(labels) if labels else [""] * len(self.words)
        self.label_pt = max([LABEL_PT, *(float(s) for text in self.labels for s in LABEL_SIZE.findall(text))])
        self.short_labels = list(short_labels) if short_labels else [""] * len(self.words)
        self.notes = [""] * len(self.words)
        self.explain = explain
        self.skipped = set()
        self.unfinished = set()
        self.current = self._next_open(-1)
        self.points, self.widths, self.failed = [], [], []
        self.message = ""
        self.update()

    def mark_unfinished(self) -> bool:
        """Outline in ink each box of a word not skipped whose character isn't written in full
        (until it is), or, drawn whole, has no stroke yet; whether there is one."""
        self.unfinished = {i for i in range(len(self.boxes)) if self._open(i) and not self.boxes[i].inked}
        self.update()
        return bool(self.unfinished)

    def set_notes(self, notes: list[str]) -> None:
        """Each word's parts written in full so far, as HTML, shown under its boxes."""
        self.notes = list(notes) + [""] * (len(self.words) - len(notes))
        self.update()

    def show_answer(self) -> None:
        """Stop taking strokes and add the ones not written, in pale red."""
        self.mode = "answer"
        self.current = len(self.boxes)
        self.points, self.widths, self.failed = [], [], []
        self.message = ""
        self.update()

    @property
    def active(self) -> bool:
        return any(b.char for b in self.boxes)

    def result(self) -> DrawingResult:
        """The result for everything on the pad."""
        return self._result(self.boxes)

    def results(self) -> list[DrawingResult]:
        """The result for each word, once the words drawn whole are judged."""
        self.judge()
        out = []
        for w in range(len(self.words)):
            boxes = [self.boxes[i] for i in self._word_boxes(w)]
            out.append(dataclasses.replace(
                self._result(boxes), skipped=w in self.skipped,
                whole=tuple(b.char.ch for b in boxes if b.char and b.whole),
                chars=tuple((b.char.ch, self._result([b]).score) for b in boxes if b.char and not b.filled),
                misread=tuple((b.char.ch, b.reading.read_as) for b in boxes if b.char and b.reading
                              and b.reading.misread),
                untidy=tuple(b.char.ch for b in boxes if b.char and b.untidy),
                filled=tuple(b.char.ch for b in boxes if b.char and b.filled)))
        return out

    @staticmethod
    def _result(boxes: list[_Box]) -> DrawingResult:
        given = sum(len(b.given) for b in boxes)  # every stroke of a character filled in too, which counts nothing
        filled = sum(b.total for b in boxes if b.filled)
        return DrawingResult(sum(b.total for b in boxes) - given, sum(len(b.drawn) for b in boxes) - given,
                             sum(b.outright for b in boxes), sum(len(b.hinted) for b in boxes), given - filled,
                             sum(b.writing.nearly_right for b in boxes if b.writing),
                             recalled=sum(b.credited for b in boxes), messy=sum(len(b.messy) for b in boxes))

    def unaided(self) -> list[str]:
        """The characters written in full without a stroke shown (given strokes allowed): not one
        filled in, which was not written."""
        return [b.char.ch for b in self.boxes if b.char and b.complete and not b.hinted and not b.filled]

    def _word_boxes(self, word: int) -> range:
        start = sum(self.words[:word])
        return range(start, start + self.words[word])

    def _word_of(self, box: int) -> int:
        return next(w for w in range(len(self.words)) if box in self._word_boxes(w))

    def _open(self, box: int) -> bool:
        """Whether the box takes strokes: it has a character not yet written (or drawn whole, not
        yet judged), in a word not skipped."""
        if self.mode != "write" or not 0 <= box < len(self.boxes):
            return False
        b = self.boxes[box]
        return (b.char is not None and not b.judged and not b.complete
                and self._word_of(box) not in self.skipped)

    def _has_whole(self, word: int) -> bool:
        """Whether the word has a character drawn whole."""
        return any(i in self.whole for i in self._word_boxes(word))

    def _judged(self, word: int) -> bool:
        """Whether the word's characters drawn whole are judged."""
        return all(self.boxes[i].judged for i in self._word_boxes(word) if i in self.whole)

    def judge(self, word: int | None = None, drawn_only: bool = False) -> bool:
        """Judge the strokes of the characters drawn whole (in `word`, if given; with `drawn_only`,
        only those with a stroke drawn), in the order drawn: each as the pen would have had it
        lift, except that a wrong one stays (wrong_ink) and one drawn once the character is
        complete is wrong; then read each character as a reader would (recognise.py), to catch one
        that reads as another, and in one that does not, find the wrong strokes that are only messy
        (strokes.Writing.messy). Whether there was one to judge."""
        judged = False
        for i in sorted(self.whole):
            if word is None or i in self._word_boxes(word):
                box = self.boxes[i]
                if box.judged or (drawn_only and not box.inked):
                    continue
                judged = True
                self._check_inked(box, keep_wrong=True)
                box.reading = self.reader.read(box.inked, box.char.ch) if box.inked and not box.checked else None
                if box.wrong_ink and not (box.reading is not None and box.reading.misread):
                    since = len(box.writing.stray)
                    box.messy = box.writing.messy(box.wrong_ink)
                    self._count_stray(box, since, keep_wrong=True)  # after the messy ones, whose places they keep
                box.judged = True
                if box.reading is not None:
                    self._log_reading(box)
        self.inked_order = [i for i in self.inked_order if not self.boxes[i].judged]
        self.update()
        return judged

    def _check_inked(self, box: _Box, keep_wrong: bool) -> None:
        """Check the strokes drawn freehand in the order drawn, each as the pen would have had it
        lift: a wrong one, or one drawn once the character is complete, counts as wrong (and with
        `keep_wrong` stays, in wrong_ink), and so does an earlier one that a stroke shows to be no
        stroke (_count_stray)."""
        for drawn in box.inked:
            since = len(box.writing.stray)
            verdict = None if box.complete else box.writing.add(drawn)
            if verdict is not None and verdict.tap:
                continue
            if verdict is not None:
                self._log(box, verdict, drawn, whole=True)
            if verdict is None or not verdict.ok:
                box.wrong += 1
                if keep_wrong:
                    box.wrong_ink.append(drawn)
            self._count_stray(box, since, keep_wrong)

    def _count_stray(self, box: _Box, since: int, keep_wrong: bool) -> list[list[Point]]:
        """Count as wrong the strokes the judge has found to be no stroke since it had `since` of them:
        each taken as part of a turning stroke, and dropped when that was written whole
        (strokes.Writing.stray); with `keep_wrong` they stay, in wrong_ink. They are returned."""
        stray = box.writing.stray[since:]
        box.wrong += len(stray)
        if keep_wrong:
            box.wrong_ink += stray
        return stray

    def set_freehand(self, i: int, on: bool) -> None:
        """Switch the character in box i, if not yet finished, to freehand (drawn whole and judged
        at the end) or to autocorrect (each stroke checked as the pen lifts); see the top of this file."""
        box = self.boxes[i]
        if self._open(i) and (i in self.whole) != on:
            if on:
                begun = bool(box.drawn - box.given)
                if box.given and not begun:  # no strokes drawn for you in a character drawn whole
                    box.given = set()
                    box.writing = Writing(box.char, given=frozenset())
                box.checked = begun
                box.whole = True
                self.whole.add(i)
            else:
                untouched = not box.inked and not box.drawn
                self._check_inked(box, keep_wrong=False)
                box.inked = []
                box.whole = False
                self.whole.discard(i)
                if untouched and box.offered:  # switched back before a stroke: the strokes drawn for you return
                    box.given = set(box.offered)
                    box.writing = Writing(box.char, given=frozenset(box.given))
        self.inked_order = [i for i in self.inked_order if i in self.whole]
        if self.whole:
            self.reader.warm()
        self.unfinished = {i for i in self.unfinished if self._open(i)}
        self.update()
        if self.done:
            self.finished.emit()

    def _mode_rects(self) -> list[tuple[int, str, QRectF]]:
        """The halves of each box's switch, as (box, way, place), for each box whose character is
        not yet finished; none in a copy."""
        if self.mode != "write" or self.copy:
            return []
        out = []
        for i, rect in enumerate(self._layout().switches):
            if self._open(i) and not rect.isEmpty():
                half = rect.width() / len(MODES)
                out += [(i, name, QRectF(rect.x() + k * half, rect.y(), half, rect.height()))
                        for k, name in enumerate(MODES)]
        return out

    def finish_word(self, word: int) -> None:
        """Done with the characters of a word drawn whole: judge them; the test is over once every
        character is written, judged or skipped."""
        self.judge(word)
        if self.done:
            self.finished.emit()

    def undo(self, word: int | None = None) -> bool:
        """Take back the last stroke drawn whole (in `word`, if given) and not yet judged; whether
        there was one."""
        for k in range(len(self.inked_order) - 1, -1, -1):
            i = self.inked_order[k]
            if word is None or i in self._word_boxes(word):
                del self.inked_order[k]
                self.undone.append((i, self.boxes[i].inked.pop()))
                self.update()
                return True
        return False

    def redo(self) -> bool:
        """Put back the last stroke taken back (undo) whose character is still drawn whole and not
        yet judged; whether there was one. A stroke drawn whole clears what can be put back."""
        while self.undone:
            i, drawn = self.undone.pop()
            if i in self.whole and self._open(i):
                self.boxes[i].inked.append(drawn)
                self.inked_order.append(i)
                self.unfinished.discard(i)
                self.update()
                return True
        return False

    def _written(self, word: int) -> bool:
        """Whether each character of the word is written in full, or drawn whole and judged."""
        return all(self.boxes[i].complete or self.boxes[i].judged for i in self._word_boxes(word) if self.boxes[i].char)

    @property
    def done(self) -> bool:
        """Every word written or skipped."""
        return not any(self._open(i) for i in range(len(self.boxes)))

    def _next_open(self, after: int) -> int:
        """The first box after this one (going round to the start) that takes strokes; past the
        last box if none does."""
        n = len(self.boxes)
        return next((i % n for i in range(after + 1, after + 1 + n) if self._open(i % n)), n)

    def skip(self, word: int) -> None:
        """Skip a word not yet written, or take it back if skipped; the test is over once every
        word is written or skipped."""
        if self.mode != "write" or self._written(word):
            return
        self.skipped ^= {word}
        if word not in self.skipped and not self._open(self.current):
            self.current = self._open_in(word)
        elif not self._open(self.current):
            self.current = self._next_open(self.current)
        self.update()
        if self.done:
            self.finished.emit()

    def _open_in(self, word: int) -> int:
        return next(i for i in self._word_boxes(word) if self._open(i))

    def show_on(self, screen: QScreen) -> None:
        if self.screen() is not screen:
            self.setScreen(screen)
        self.setGeometry(screen.geometry())
        if not self.isVisible():
            self.showFullScreen()

    # ------------------------------------------------------------ geometry
    def _bands(self) -> tuple[float, float]:
        """The height above each row's boxes for its label line (the words' labels and Skip
        buttons), and under them for the line of notes, with labels above the boxes."""
        line = QFontMetricsF(t.font(self.label_pt)).lineSpacing() if any(self.labels) else 0.0
        if len(self.words) > 1 or self.whole or not self.copy:  # room for Done and Undo, whichever way a box is switched
            line = max(line, SKIP_HEIGHT)
        label = line + LINE_GAP if line else 0.0
        note = QFontMetricsF(t.font(PART_PT)).lineSpacing() + LINE_GAP if self.explain else 0.0
        return label, note

    def _arrangements(self) -> list[list[list[int]]]:
        """The ways to put the words in rows, the one taken among equals first: all in one row,
        then in two rows split after each word, the split nearest the middle first (the first
        row the longer)."""
        words = list(range(len(self.words)))
        half = (len(words) + 1) // 2
        splits = sorted(range(1, len(words)), key=lambda k: (abs(k - half), -k))
        return [[words]] + [[words[:k], words[k:]] for k in splits]

    def _gap_before(self, j: int) -> float:
        """The room before a word's j-th box: GAP; in a copy, WORD_GAP between one character's pair
        of boxes (printed, and to copy in) and the next, so that the pairs read as pairs (until
        5 December 2026 你, an empty box, 们 and an empty box stood evenly spaced)."""
        return WORD_GAP if self.copy and j and j % 2 == 0 else GAP

    def _gaps(self, n: int) -> float:
        """The room between the first n boxes of a word."""
        return sum(self._gap_before(j) for j in range(1, n))

    def _row_width(self, row: list[int], size: float) -> float:
        return (sum(self.words[w] for w in row) * size + sum(self._gaps(self.words[w]) for w in row)
                + WORD_GAP * (len(row) - 1))

    def _switch_band(self) -> float:
        """The height above each row of boxes for their switches: none in a copy."""
        return 0.0 if self.copy else MODE_HEIGHT + LINE_GAP

    @staticmethod
    def _switch_over(box: QRectF) -> QRectF:
        """A box's switch: centred over it, at the top of the band above it, no wider than the box."""
        width = min(len(MODES) * MODE_WIDTH, box.width())
        return QRectF(box.center().x() - width / 2, box.top() - LINE_GAP - MODE_HEIGHT, width, MODE_HEIGHT)

    def _layout(self) -> _Layout:
        """Labels above the boxes, in the rows that give the biggest boxes (_arrangements); or for
        two words, beside them if that gives bigger boxes still."""
        if not self.words:
            return _Layout(False, 0.0, [QRectF() for _ in self.boxes], [], [], [])
        above = max((self._above(rows) for rows in self._arrangements()), key=lambda layout: layout.size)
        if len(self.words) == 2:
            beside = self._beside()
            if beside.size > above.size:
                return beside
        return above

    def _above(self, rows: list[list[int]]) -> _Layout:
        """Each word's label on a line above its boxes, then their switches, and its notes on a line
        under them, the words in these rows, centred under the message band."""
        label, note = self._bands()
        band = self._switch_band()
        w, h = self.width(), self.height()
        tall = (h - MESSAGE_BAND - MARGIN - len(rows) * (label + band + note) - (len(rows) - 1) * ROW_GAP) / len(rows)
        margin = OVERHANG  # how far a label and its Skip button reach past the word's boxes
        room = min(w * WIDTH_USED, w - 2 * (margin + MARGIN))  # so that the last Skip button stays on the pad
        wide = min((room - self._row_width(row, 0)) / sum(self.words[i] for i in row) for row in rows)
        size = max(8.0, min(tall, wide, h * 0.82))
        row_height = label + band + size + note
        total = len(rows) * row_height + (len(rows) - 1) * ROW_GAP
        top = MESSAGE_BAND + max(0.0, (h - MESSAGE_BAND - MARGIN - total) / 2)
        out = _Layout(False, size, [QRectF() for _ in self.boxes], *([QRectF() for _ in self.words] for _ in range(3)),
                      [QRectF() for _ in self.boxes])
        for r, row in enumerate(rows):
            y = top + r * (row_height + ROW_GAP)
            x = (w - self._row_width(row, size)) / 2
            for k, word in enumerate(row):
                if k:
                    x += WORD_GAP
                left = x
                for j, b in enumerate(self._word_boxes(word)):
                    if j:
                        x += self._gap_before(j)
                    out.boxes[b] = QRectF(x, y + label + band, size, size)
                    if band:
                        out.switches[b] = self._switch_over(out.boxes[b])
                    x += size
                line = max(0.0, label - LINE_GAP)
                out.labels[word] = QRectF(left - margin, y, x - left + 2 * margin, line)
                out.notes[word] = QRectF(left - margin, y + label + band + size + LINE_GAP, x - left + 2 * margin,
                                         max(0.0, note - LINE_GAP))
                out.skips[word] = QRectF(x + margin - SKIP_WIDTH, y + (line - SKIP_HEIGHT) / 2, SKIP_WIDTH,
                                         SKIP_HEIGHT)
        return out

    def _beside(self) -> _Layout:
        """Each word in a row of its own, with its label, notes and Skip button in a column left of
        its boxes: the label at the top, the Skip button level with the boxes' bottom edge and
        the notes just above it. The boxes' switches are above them."""
        w, h = self.width(), self.height()
        n = len(self.words)
        band = self._switch_band()
        side = min(320.0, max(200.0, w * 0.2))
        tall = (h - MESSAGE_BAND - MARGIN - (n - 1) * ROW_GAP) / n - band
        wide = min((w * WIDTH_USED - side - SIDE_GAP - self._gaps(k)) / k for k in self.words)
        size = max(8.0, min(tall, wide, h * 0.82))
        left = (w - side - SIDE_GAP - max(k * size + self._gaps(k) for k in self.words)) / 2
        top = MESSAGE_BAND + max(0.0, (h - MESSAGE_BAND - MARGIN - n * (band + size) - (n - 1) * ROW_GAP) / 2)
        note = 2 * QFontMetricsF(t.font(PART_PT)).lineSpacing() if self.explain else 0.0
        out = _Layout(True, size, [QRectF() for _ in self.boxes], *([QRectF() for _ in self.words] for _ in range(3)),
                      [QRectF() for _ in self.boxes])
        for word in range(n):
            y = top + word * (band + size + ROW_GAP)
            for j, b in enumerate(self._word_boxes(word)):
                out.boxes[b] = QRectF(left + side + SIDE_GAP + j * size + self._gaps(j + 1), y + band, size, size)
                if band:
                    out.switches[b] = self._switch_over(out.boxes[b])
            out.skips[word] = QRectF(left + side - SKIP_WIDTH, y + band + size - SKIP_HEIGHT, SKIP_WIDTH, SKIP_HEIGHT)
            out.notes[word] = QRectF(left, out.skips[word].top() - LINE_GAP - note, side, note)
            out.labels[word] = QRectF(left, y, side, max(0.0, out.notes[word].top() - LINE_GAP - y))
        return out

    def _box_rects(self) -> list[QRectF]:
        return self._layout().boxes

    def _skip_rects(self) -> list[QRectF]:
        """A Skip button for each word, when there is more than one; none otherwise."""
        return self._layout().skips if len(self.words) > 1 else []

    def _buttons(self) -> list[tuple[str, QRectF, int]]:
        """The buttons on each word's label line, as (name, place, word): for a word with a
        character drawn whole and not yet judged, Done at its end and Undo at its start, over the left
        edge of the word's first box, so that it stands UNDO_GAP clear of the word before's Skip, and
        at least UNDO_GAP from Done; for another word not yet written, when there is more than one
        word, Skip (or Undo skip) at its end."""
        out = []
        many = len(self.words) > 1
        layout = self._layout()
        for word, rect in enumerate(layout.skips):
            if self._has_whole(word) and not self._judged(word) and word not in self.skipped:
                left = layout.labels[word].left() if layout.beside else layout.boxes[self._word_boxes(word)[0]].left()
                left = min(left, rect.left() - UNDO_GAP - SKIP_WIDTH)
                out += [("Done", rect, word), ("Undo", QRectF(left, rect.top(), SKIP_WIDTH, SKIP_HEIGHT), word)]
            elif many and not self._written(word):
                out.append(("Undo skip" if word in self.skipped else "Skip", rect, word))
        return out

    def _box_at(self, points: list[QPointF]) -> int | None:
        """The box with most of the stroke in it, or else the nearest to it, of those with a character."""
        rects = self._box_rects()
        boxes = [i for i, b in enumerate(self.boxes) if b.char]
        if not boxes:
            return None
        inside = {i: sum(rects[i].contains(p) for p in points) for i in boxes}
        if max(inside.values()):
            return max(boxes, key=lambda i: inside[i])
        x = sum(p.x() for p in points) / len(points)
        y = sum(p.y() for p in points) / len(points)
        return min(boxes, key=lambda i: (rects[i].center().x() - x) ** 2 + (rects[i].center().y() - y) ** 2)

    def _to_char(self, p: QPointF, rect: QRectF) -> Point:
        return ((p.x() - rect.x()) / rect.width() * 1024, (p.y() - rect.y()) / rect.height() * 1024)

    def _from_char(self, p: Point, rect: QRectF) -> QPointF:
        """Where a point of the character square lies on the pad, in the box at `rect` (_to_char undone)."""
        return QPointF(rect.x() + p[0] / 1024 * rect.width(), rect.y() + p[1] / 1024 * rect.height())

    # ------------------------------------------------------------ input
    def _control_at(self, pos: QPointF) -> tuple[Callable[[], None], QRectF] | None:
        """The half of a switch or the button under the pen, as (what it does, its place)."""
        for i, name, rect in self._mode_rects():
            if rect.contains(pos):
                return (lambda: self.set_freehand(i, name == MODES[1])), rect
        for name, rect, word in self._buttons():
            if rect.contains(pos):
                return (lambda: {"Done": self.finish_word, "Undo": self.undo}.get(name, self.skip)(word)), rect
        return None

    @staticmethod
    def _within(rect: QRectF, points: list[QPointF]) -> bool:
        """Whether the pen has stayed on a switch or button it touched (within TAP_SLACK of it)."""
        near = rect.adjusted(-TAP_SLACK, -TAP_SLACK, TAP_SLACK, TAP_SLACK)
        return all(near.contains(p) for p in points)

    def _begin(self, pos: QPointF, pressure: float) -> None:
        """The pen touches down: a stroke begins, or, on a switch or button, what may be a tap
        on it, which acts when the pen lifts without having moved off it (_end)."""
        if self.mode == "answer":
            return
        self.pressed = self._control_at(pos)
        if self.done and self.pressed is None:
            return
        self.points, self.widths = [pos], [pressure]
        self.update()

    def _move(self, pos: QPointF, pressure: float) -> None:
        if self.points:
            self.points.append(pos)
            self.widths.append(pressure)
            self.update()

    def _end(self) -> None:
        points, self.points, self.widths = self.points, [], []
        pressed, self.pressed = self.pressed, None
        if pressed is not None and points and self._within(pressed[1], points):  # a tap on a switch or button
            pressed[0]()
            self.update()
            return
        at = self._box_at(points) if len(points) >= 2 and not self.done else None
        if at is None:
            self.update()
            return
        box = self.boxes[at]
        rect = self._box_rects()[at]
        drawn = [self._to_char(p, rect) for p in points]
        if not self._open(at):  # written already, or skipped: the stroke fades, uncounted
            if not is_tap(drawn):
                self.message = "Skipped" if self._word_of(at) in self.skipped else "Already written"
                self.message_nearly = False
                self.message_timer.start(MESSAGE_MS)
                self._fade(points, at)
            self.update()
            return
        self.current = at
        if box.whole:  # kept as drawn, to be judged with the rest (judge)
            if not is_tap(drawn):
                box.inked.append(drawn)
                self.inked_order.append(at)
                self.undone = []
                self.unfinished.discard(at)
                self.stroke_done.emit()
            self.update()
            return
        since = len(box.writing.stray)
        verdict = box.writing.add(drawn)
        if verdict.tap:
            self.update()
            return
        self._log(box, verdict, drawn)
        self.message = verdict.reason or (f"Nearly right: {verdict.nearly.lower()}" if verdict.nearly else "")
        self.message_nearly = bool(verdict.nearly)
        if self.message:
            self.message_timer.start(MESSAGE_MS)
        if verdict.ok:
            box.misses = 0
            for stray in self._count_stray(box, since, keep_wrong=False):  # shown right until now: it fades in red
                self._fade([self._from_char(p, rect) for p in stray], at)
            if box.complete:
                self.current = self._next_open(at)
        else:
            box.wrong += 1
            box.misses += 1
            if box.misses >= HINT_AFTER:
                box.hinted.add(box.next_stroke)
            self._fade(points, at)
        self.update()
        self.unfinished = {i for i in self.unfinished if self._open(i)}
        self.stroke_done.emit()
        if self.done:
            self.finished.emit()

    def _fade(self, points: list[QPointF], box: int) -> None:
        """Show the pen's stroke in red, fading out."""
        path = QPainterPath(points[0])
        for p in points[1:]:
            path.lineTo(p)
        self.failed.append((path, box))
        self.fade.start(FADE_MS)

    def tabletEvent(self, event):
        kind = event.type()
        if kind == event.Type.TabletPress:
            self.tablet_down = True
            self._begin(event.position(), event.pressure())
        elif kind == event.Type.TabletMove and self.tablet_down:
            self._move(event.position(), event.pressure())
        elif kind == event.Type.TabletRelease:
            self.tablet_down = False
            self._end()
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and not self.tablet_down:
            self._begin(event.position(), 0.5)

    def mouseMoveEvent(self, event):
        if not self.tablet_down:
            self._move(event.position(), 0.5)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and not self.tablet_down:
            self._end()

    def keyPressEvent(self, event):
        """Keys belong to the lesson window (the pen display may take focus when touched)."""
        if self.keys_to is not None and hasattr(self.keys_to, "pad_key"):
            self.keys_to.pad_key(event)

    def _log(self, box: _Box, verdict, drawn: list[Point], whole: bool = False) -> None:
        w = box.writing
        try:
            STROKE_LOG.parent.mkdir(parents=True, exist_ok=True)
            with open(STROKE_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps({
                    "at": datetime.now().isoformat(timespec="seconds"),
                    "char": box.char.ch, "font": box.font, "stroke": verdict.stroke, "labels": w.labels,
                    "of": box.total,
                    "ok": verdict.ok, "reason": verdict.reason, "nearly": verdict.nearly,
                    **({"part": True} if verdict.part else {}),  # part of a turning stroke, the rest still to write
                    "frame": [round(v, 3) for v in w.frame],
                    "points": [[round(x), round(y)] for x, y in drawn],
                    **({"whole": True} if whole else {}),
                    **({"copy": True} if self.copy else {}),  # copied from the printed character beside it
                }, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _log_reading(self, box: _Box) -> None:
        """How a character drawn whole reads, logged after its strokes, with its messy strokes (by their
        place among the wrong ones, and the printed strokes each is taken as) and its outcome."""
        r = box.reading
        try:
            with open(STROKE_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "char": box.char.ch,
                                    "whole": True, "own": round(r.own, 4),
                                    "read": [[c, round(p, 4)] for c, p in r.likeliest],
                                    **({"messy": [[i, ks] for i, ks in box.messy.items()]} if box.messy else {}),
                                    "outcome": box.outcome,
                                    **({"copy": True} if self.copy else {})}, ensure_ascii=False) + "\n")
        except OSError:
            pass

    # ------------------------------------------------------------ timers
    def _clear_failed(self) -> None:
        self.failed = []
        self.update()

    def _clear_message(self) -> None:
        self.message = ""
        self.update()

    # ------------------------------------------------------------ painting
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(t.SURFACE))
        ink, red, paper = QColor(t.INK), QColor(t.ACCENT), QColor(t.BG)
        a = 70 / 255  # pale red, opaque so that overlapping strokes don't show darker
        hint = QColor.fromRgbF(*(a * x + (1 - a) * y for x, y in zip(red.getRgbF()[:3], paper.getRgbF()[:3])))
        for i, (box, rect) in enumerate(zip(self.boxes, self._box_rects())):
            skipped = self.mode == "write" and bool(box.char) and self._word_of(i) in self.skipped
            self._paint_grid(p, rect, highlighted=(i == self.current and self._open(i)), skipped=skipped,
                             unfinished=i in self.unfinished and self._open(i))
            if not box.char:
                continue
            p.save()
            p.translate(rect.topLeft())
            p.scale(rect.width() / 1024, rect.height() / 1024)  # printed strokes fill the box, however you write
            p.setPen(Qt.NoPen)
            shown = [n for n in range(box.total) if n not in box.drawn and (
                self.mode == "answer" or (self._open(i) and n == box.next_stroke and n in box.hinted))]
            # a character drawn whole that reads as another: your strokes as drawn, over the printed ones in pale red
            misread = box.judged and box.reading is not None and box.reading.misread
            written = QColor(t.MUTED) if skipped or box.filled else hint if misread else ink
            for brush, strokes in ((hint, shown), (written, sorted(box.drawn))):  # drawn strokes (given too) on top
                p.setBrush(brush)
                for n in strokes:
                    p.drawPath(box.outlines[n])
            for n, line, rest in box.writing.part_lines():  # the parts written of a turning stroke not yet whole
                p.drawPath(part_outline(box.outlines[n], line, rest))
            p.setBrush(Qt.NoBrush)
            wrong = [s for n, s in enumerate(box.wrong_ink) if n not in box.messy]
            messy = [s for n, s in enumerate(box.wrong_ink) if n in box.messy]
            for colour, strokes in ((ink, box.inked if misread or not box.judged else []), (red, wrong),
                                    (QColor(t.UNTIDY), messy)):
                p.setPen(QPen(colour, 30, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))  # in box units
                for drawn in strokes:
                    path = QPainterPath(QPointF(*drawn[0]))
                    for x, y in drawn[1:]:
                        path.lineTo(x, y)
                    p.drawPath(path)
            p.setPen(Qt.NoPen)
            p.restore()
            if misread:  # what it reads as, in the corner
                side = rect.height() / 6
                corner = QRectF(rect.right() - side - 6, rect.top() + 6, side, side)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t.SURFACE))
                p.drawRoundedRect(corner, 8, 8)
                p.setPen(red)
                font = t.font(family=box.font or t.SERIF_CJK)
                font.setPixelSize(round(side * 0.8))
                p.setFont(font)
                p.drawText(corner, Qt.AlignCenter, box.reading.read_as)
        # strokes being drawn, and wrong ones fading out
        base = min((r.width() for r in self._box_rects()), default=400) / 36
        for path, _box in self.failed:
            p.setPen(QPen(red, base, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        if len(self.points) > 1 and not (self.pressed and self._within(self.pressed[1], self.points)):
            for a, b, w in zip(self.points, self.points[1:], self.widths[1:]):
                p.setPen(QPen(ink, base * (0.6 + 0.8 * w), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawLine(a, b)
        if self.mode == "write":
            p.setFont(t.font(13))
            for name, rect, _word in self._buttons():
                p.setBrush(QColor(t.BG))
                p.setPen(QPen(QColor(t.ACCENT if name == "Done" else t.LINE), 2))
                p.drawRoundedRect(rect, 12, 12)
                p.setPen(QColor(t.ACCENT if name == "Done" else t.MUTED))
                p.drawText(rect, Qt.AlignCenter, name)
            switches: dict[int, list[tuple[str, QRectF]]] = {}
            for i, name, rect in self._mode_rects():
                switches.setdefault(i, []).append((name, rect))
            for i, halves in switches.items():  # each box's: one rounded box, the way it is written in pale red
                p.setBrush(QColor(t.BG))
                p.setPen(QPen(QColor(t.LINE), 2))
                p.drawRoundedRect(halves[0][1].united(halves[-1][1]), 12, 12)
                current = MODES[1 if i in self.whole else 0]
                for name, rect in halves:
                    if name == current:
                        p.setPen(Qt.NoPen)
                        p.setBrush(hint)
                        p.drawRoundedRect(rect.adjusted(4, 4, -4, -4), 9, 9)
                    font = t.font(13, bold=name == current)
                    wide = QFontMetricsF(font).horizontalAdvance(name)
                    if wide > rect.width() - 12:  # a narrow box: the words shrunk to fit
                        font.setPointSizeF(font.pointSizeF() * (rect.width() - 12) / wide)
                    p.setFont(font)
                    p.setPen(QColor(t.ACCENT if name == current else t.MUTED))
                    p.drawText(rect, Qt.AlignCenter, name)
        layout = self._layout()
        for word, (rect, text) in enumerate(zip(layout.labels, self.labels)):
            if not text:
                continue
            if layout.beside:
                self._paint_block(p, rect, text.replace(PIECE_GAP, "<br>"))
            else:  # the label, or else its shorter form (short_labels), and that shrunk as far as need be
                short = self.short_labels[word] if word < len(self.short_labels) else ""
                # never cut off (their request, 2026-12-06, when the larger labels were, at MIN_TEXT_SCALE)
                self._paint_line(p, self._label_rects(word, layout), text, bottom=True, shorter=short, least=0.0)
        if self.explain:
            for rect, text in zip(layout.notes, self.notes):
                if text and layout.beside:
                    self._paint_block(p, rect, text.replace(PIECE_GAP, "<br>"), bottom=True)
                elif text:
                    self._paint_line(p, [rect], text)
        if self.message and self.boxes:
            p.setPen(ink if self.message_nearly else red)  # nearly right in ink: orange is the second tone's
            p.setFont(t.font(15, bold=True))
            p.drawText(QRectF(0, 0, self.width(), MESSAGE_BAND), Qt.AlignCenter, self.message)
        p.end()

    def _paint_block(self, p: QPainter, rect: QRectF, text: str, bottom: bool = False) -> None:
        """Rich text wrapped to a rectangle's width and set against its right edge, at its top (or
        `bottom`), shrunk to fit its height (down to MIN_TEXT_SCALE, then cut off)."""
        if rect.width() <= 0 or rect.height() <= 0:
            return
        doc = QTextDocument()
        doc.setDocumentMargin(0)
        doc.setDefaultFont(t.font(TEXT_PT))
        doc.setHtml(f"<div align='right' style='color:{t.INK}'>{t.rich(text)}</div>")
        scale = 1.0
        for scale in (1.0, 0.9, 0.8, 0.7, MIN_TEXT_SCALE):
            doc.setTextWidth(rect.width() / scale)
            if doc.size().height() * scale <= rect.height():
                break
        height = doc.size().height() * scale
        p.save()
        p.setClipRect(rect)
        p.translate(rect.left(), rect.bottom() - height if bottom else rect.top())
        p.scale(scale, scale)
        doc.drawContents(p)
        p.restore()

    def _label_rects(self, word: int, layout: _Layout) -> list[QRectF]:
        """Where a word's label may go on its line above the boxes (_paint_line): centred over the
        word, clear of its buttons (Undo at the start, Done or Skip at the end); or else in all the
        room between them, clear of the word before's Skip."""
        rect = layout.labels[word]
        buttons = {name: place for name, place, w in self._buttons() if w == word}
        undo = buttons.pop("Undo", None)
        left = max(0.0, undo.right() + 8 - rect.left()) if undo is not None else 0.0
        right = (SKIP_WIDTH + 8) * bool(buttons or len(self.words) > 1)
        inset = max(left, right)
        start = max(left, OVERHANG if len(self.words) > 1 else 0.0)
        return [rect.adjusted(inset, 0, -inset, 0), rect.adjusted(start, 0, -right, 0)]

    @staticmethod
    def _fitting(rects: list[QRectF], text: str, shorter: str = "",
                 least: float = MIN_TEXT_SCALE) -> tuple[QTextDocument, QRectF, float]:
        """Where a line of rich text goes (_paint_line): the text laid out, the rect and the scale,
        which is no less than `least`."""
        for candidate in [text] + ([shorter] if shorter and shorter != text else []):
            doc = QTextDocument()
            doc.setDocumentMargin(0)
            doc.setDefaultFont(t.font(TEXT_PT))
            doc.setHtml(f"<div style='color:{t.INK}; white-space:nowrap'>{t.rich(candidate)}</div>")
            width = doc.idealWidth()
            rect = next((r for r in rects if width <= r.width()), None)
            if rect is not None:
                return doc, rect, 1.0
        rect = rects[-1]
        return doc, rect, max(least, min(1.0, rect.width() / width)) if width > 0 else 1.0

    def _paint_line(self, p: QPainter, rects: list[QRectF], text: str, bottom: bool = False,
                    shorter: str = "", least: float = MIN_TEXT_SCALE) -> None:
        """Rich text on one line, centred in the first of `rects` it fits in; or else `shorter` (a
        label with one meaning), likewise; or else the last tried, shrunk to fit the last of `rects`,
        down to `least` and then cut off (a label's `least` is 0, so that it shrinks until it fits);
        `bottom`: against its bottom edge."""
        doc, rect, scale = self._fitting(rects, text, shorter, least)
        width, height = doc.idealWidth(), doc.size().height()
        if rect.width() <= 0 or width <= 0:
            return
        p.save()
        p.setClipRect(rect)
        p.translate(rect.left() + max(0.0, (rect.width() - width * scale) / 2),
                    rect.bottom() - height * scale if bottom else rect.top())
        p.scale(scale, scale)
        doc.drawContents(p)
        p.restore()

    def _paint_grid(self, p: QPainter, rect: QRectF, highlighted: bool, skipped: bool = False,
                    unfinished: bool = False) -> None:
        p.setBrush(QColor(t.SURFACE if skipped else t.BG))
        colour = t.INK if unfinished else t.ACCENT if highlighted else t.LINE
        p.setPen(QPen(QColor(colour), 4 if unfinished else 3 if highlighted else 2,
                      Qt.DashLine if skipped else Qt.SolidLine))
        p.drawRoundedRect(rect, 14, 14)
        dashed = QPen(QColor(t.LINE), 1.5, Qt.DashLine)
        p.setPen(dashed)
        p.drawLine(QPointF(rect.center().x(), rect.top()), QPointF(rect.center().x(), rect.bottom()))
        p.drawLine(QPointF(rect.left(), rect.center().y()), QPointF(rect.right(), rect.center().y()))
