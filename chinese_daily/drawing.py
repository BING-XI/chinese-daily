"""
The writing pad: a full-screen window on the pen display where you write a test's characters.

You write the words from memory in empty boxes, one to a character, with a wider gap between words,
in one row or in two, whichever gives the bigger boxes. Each word is labelled with what the lesson window
shows of it (its pinyin and meanings, or one of them), and, where the window explains the parts of the
characters, the parts written in full so far are shown with it. The label goes on one line above the
word's boxes, and the parts on one line under them; or, for two words where that gives bigger boxes,
both go in a column to the left of the boxes, with each word in a row of its own (_layout). Text too
long for its room is shrunk to fit, so that the boxes keep their size.

The words and characters may be written in any order: each stroke goes to the box it is written in.
With more than one word on the pad, each word has a Skip button at the end of its label. A skipped word
takes no more strokes and is left unfinished; its answer is shown with the others' after the test, and
the button then undoes the skip. The test is over when every word is written or skipped.

Each stroke is checked when the pen lifts (strokes.py). Strokes may come in any order and either way
round, and each has to be the right shape, and in the right place relative to the strokes already
written, allowing for the size, position and proportions of your writing. Printed strokes are drawn in
the hanzi font of the reading pages (glyphs.py). A right stroke is replaced by the printed stroke,
drawn at the printed size and place in the box, whatever the size and place of your writing, as are
hints and the answer. A wrong one shows red and fades, and the top of the pad says why ("Wrong place",
"Too short").

A character can start with a third of its strokes, chosen at random, already written for you (see
LessonWindow and strokes.strokes_to_give): they look like your own, the rest has to fit with them, and
they do not count towards the score. After two misses in a row in a box, the pad shows its next stroke
in pale red.

A word written well (its writing learned to WELL_LEARNED, four right days) is drawn whole: its strokes
are not checked as the pen lifts but stay as drawn, in ink, with no hint, no given strokes and nothing
said, so that no stroke can be tried and kept by guesswork (their request, 2026-12-02). **Undo**
(or Backspace) takes the last stroke back. **Done** at the end of the word's label, or Enter in the
lesson window for every word, judges the strokes in the order drawn, with the same checks: right
ones are replaced by the printed strokes and wrong ones stay red, and a stroke drawn once the
character is complete is wrong too. Each character is then read as a reader would (recognise.py): one
that reads as another (末 drawn for 未, 不 with its vertical through the top line, read as 木) shows that
character in red in its box's corner, with your strokes as drawn over the printed ones in pale red,
and its word scores at most MISREAD_SCORE, just under the mark
for right, unless you accept your writing (A in the lesson window).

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
from dataclasses import dataclass, field
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen, QScreen, QTextDocument
from PySide6.QtWidgets import QWidget

from . import recognise
from . import theme as t
from .memory import WRITE_RIGHT
from .paths import DATA
from .glyphs import in_font, svg_path  # noqa: F401 (svg_path for the tests)
from .strokes import TAP, Character, Point, Writing, _length

HINT_AFTER = 2  # misses in a row before the pad shows a stroke
MISTAKE_COST = 0.25  # strokes' worth of the score each wrong stroke takes off
MISREAD_SCORE = WRITE_RIGHT - 0.01  # a character drawn whole that reads as another scores at most this
STROKE_HALF = 3.5  # a stroke this many times its checker's limits off counts half (stroke_worth)
FADE_MS = 600
MESSAGE_MS = 1800
STROKE_LOG = DATA / "strokes.jsonl"
GAP, WORD_GAP, ROW_GAP = 16, 64, 20  # between a word's boxes, between words, between rows
SIDE_GAP = 24  # between a column of labels and the boxes
MESSAGE_BAND = 40  # room at the top for what the pad says about a stroke
MARGIN = 10  # at the bottom, and between the outermost label or Skip button and the pad's edge
WIDTH_USED = 0.97  # of the pad's width, at most
SKIP_WIDTH, SKIP_HEIGHT = 100, 36  # a Skip button, at the end of its word's label
LINE_GAP = 6  # between a label line and its boxes, and between the boxes and their notes
PIECE_GAP = "&nbsp;&nbsp;&nbsp;"  # between the pieces of a label (pinyin, meanings) or of the notes (parts)
LABEL_PT, TEXT_PT, PART_PT = 22, 12, 18  # a label's pinyin, other text, a part's character
MIN_TEXT_SCALE = 0.6  # how far a label or note too long for its line is shrunk (then cut off)


def stroke_worth(closeness: float) -> float:
    """What a stroke counts for, from 1 down, by how much of its checker's limits it used
    (Writing.closeness), falling ever faster the further off it was."""
    return 2 ** -((closeness / STROKE_HALF) ** 2)


@dataclass
class DrawingResult:
    strokes: int  # strokes in the word, besides those given
    drawn: int  # strokes drawn right, besides those given
    mistakes: int  # wrong strokes
    hinted: int  # strokes the pad had to show
    given: int = 0  # strokes drawn for you before the test
    nearly: int = 0  # strokes taken as only nearly right
    skipped: bool = False  # the word was skipped on the pad
    recalled: float | None = None  # what the strokes drawn without being shown count for (stroke_worth);
    # all those drawn, at 1 each, if None
    chars: tuple[tuple[str, float], ...] = ()  # each character and its own score, in order, as its strokes go
    misread: tuple[tuple[str, str], ...] = ()  # each character drawn whole that reads as another, and that one
    accepted: bool = False  # the writing was accepted as right although a character reads as another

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
    judged: bool = False  # drawn whole and judged
    inked: list[list[Point]] = field(default_factory=list)  # drawn whole: the strokes as drawn, in box units
    wrong_ink: list[list[Point]] = field(default_factory=list)  # drawn whole: those judged wrong
    reading: recognise.Reading | None = None  # drawn whole: how the drawing reads (recognise.py)
    writing: Writing | None = None
    outlines: list[QPainterPath] = field(default_factory=list)

    def __post_init__(self):
        if self.char:
            self.char, self.outlines = in_font(self.char, self.font)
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
    def recalled(self) -> float:
        """What the strokes drawn without being shown count for."""
        if not self.writing:
            return 0.0
        return float(sum(stroke_worth(x) for k, x in zip(self.writing.labels, self.writing.closeness())
                         if k not in self.hinted and k not in self.given))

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
        self.notes: list[str] = []  # each word's parts written so far (HTML), shown under its boxes
        self.explain = False  # whether there is room for notes
        self.skipped: set[int] = set()  # words skipped
        self.whole: set[int] = set()  # words drawn whole (judged all at once)
        self.inked_order: list[int] = []  # the boxes of the strokes drawn whole, in the order drawn
        self.unfinished: set[int] = set()  # boxes outlined as not yet written (mark_unfinished)
        self.tablet_down = False
        self.message = ""
        self.message_nearly = False  # the message says a stroke was nearly right (orange, not red)
        self.fade = QTimer(self, singleShot=True, timeout=self._clear_failed)
        self.message_timer = QTimer(self, singleShot=True, timeout=self._clear_message)

    # ------------------------------------------------------------ word
    def start(self, chars: list[Character | None], words: list[int] | None = None,
              given: list[set[int]] | None = None, font: str | None = None,
              labels: list[str] | None = None, explain: bool = False, whole: list[bool] | None = None) -> None:
        """Boxes for the characters of one or more words; `words` gives each word's length,
        `given` the strokes of each character drawn for you, `font` the hanzi font to draw
        strokes in, `labels` each word's label (HTML), `explain` whether to leave room under
        each word for the parts written (set_notes), and `whole` whether each word is drawn whole
        (judged at the end, with no strokes given)."""
        self.mode = "write"
        self.words = words or [len(chars)]
        assert sum(self.words) == len(chars)
        self.whole = {w for w, on in enumerate(whole or []) if on}
        if self.whole:
            self.reader.warm()
        drawn_whole = [w in self.whole for w, n in enumerate(self.words) for _ in range(n)]
        given = given or [set()] * len(chars)
        self.boxes = [_Box(c, set(g) if c and not dw else set(), font=font, whole=dw)
                      for c, g, dw in zip(chars, given, drawn_whole)]
        self.inked_order = []
        self.labels = list(labels) if labels else [""] * len(self.words)
        self.notes = [""] * len(self.words)
        self.explain = explain
        self.skipped = set()
        self.unfinished = set()
        self.current = self._next_open(-1)
        self.points, self.widths, self.failed = [], [], []
        self.message = ""
        self.update()

    def mark_unfinished(self) -> bool:
        """Outline in orange each box of a word not skipped whose character isn't written in full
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
                chars=tuple((b.char.ch, self._result([b]).score) for b in boxes if b.char),
                misread=tuple((b.char.ch, b.reading.read_as) for b in boxes if b.char and b.reading
                              and b.reading.misread)))
        return out

    @staticmethod
    def _result(boxes: list[_Box]) -> DrawingResult:
        given = sum(len(b.given) for b in boxes)
        return DrawingResult(sum(b.total for b in boxes) - given, sum(len(b.drawn) for b in boxes) - given,
                             sum(b.wrong for b in boxes), sum(len(b.hinted) for b in boxes), given,
                             sum(b.writing.nearly_right for b in boxes if b.writing),
                             recalled=sum(b.recalled for b in boxes))

    def unaided(self) -> list[str]:
        """The characters written in full without a stroke shown (given strokes allowed)."""
        return [b.char.ch for b in self.boxes if b.char and b.complete and not b.hinted]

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

    def _judged(self, word: int) -> bool:
        return all(self.boxes[i].judged for i in self._word_boxes(word) if self.boxes[i].char)

    def judge(self, word: int | None = None) -> None:
        """Judge the strokes of a word drawn whole (or of every such word), in the order drawn:
        each as the pen would have had it lift, except that a wrong one stays (wrong_ink) and
        one drawn once the character is complete is wrong; then read each character as a reader
        would (recognise.py), to catch one that reads as another."""
        for w in sorted(self.whole) if word is None else [word]:
            for i in self._word_boxes(w):
                box = self.boxes[i]
                if not box.char or box.judged:
                    continue
                for drawn in box.inked:
                    verdict = None if box.complete else box.writing.add(drawn)
                    if verdict is not None and verdict.tap:
                        continue
                    if verdict is not None:
                        self._log(box, verdict, drawn, whole=True)
                    if verdict is None or not verdict.ok:
                        box.wrong += 1
                        box.wrong_ink.append(drawn)
                box.reading = self.reader.read(box.inked, box.char.ch) if box.inked else None
                if box.reading is not None:
                    self._log_reading(box)
                box.judged = True
        self.inked_order = [i for i in self.inked_order if not self.boxes[i].judged]
        self.update()

    def finish_word(self, word: int) -> None:
        """Done with a word drawn whole: judge it; the test is over once every word is written,
        judged or skipped."""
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
                self.boxes[i].inked.pop()
                self.update()
                return True
        return False

    def _written(self, word: int) -> bool:
        return all(self.boxes[i].complete for i in self._word_boxes(word) if self.boxes[i].char)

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
        line = QFontMetricsF(t.font(LABEL_PT)).lineSpacing() if any(self.labels) else 0.0
        if len(self.words) > 1 or self.whole:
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

    def _row_width(self, row: list[int], size: float) -> float:
        return (sum(self.words[w] for w in row) * size + GAP * sum(self.words[w] - 1 for w in row)
                + WORD_GAP * (len(row) - 1))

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
        """Each word's label on a line above its boxes and its notes on a line under them, the
        words in these rows, centred under the message band."""
        label, note = self._bands()
        w, h = self.width(), self.height()
        tall = (h - MESSAGE_BAND - MARGIN - len(rows) * (label + note) - (len(rows) - 1) * ROW_GAP) / len(rows)
        margin = WORD_GAP / 2 - 8  # how far a label and its Skip button reach past the word's boxes
        room = min(w * WIDTH_USED, w - 2 * (margin + MARGIN))  # so that the last Skip button stays on the pad
        wide = min((room - self._row_width(row, 0)) / sum(self.words[i] for i in row) for row in rows)
        size = max(8.0, min(tall, wide, h * 0.82))
        row_height = label + size + note
        total = len(rows) * row_height + (len(rows) - 1) * ROW_GAP
        top = MESSAGE_BAND + max(0.0, (h - MESSAGE_BAND - MARGIN - total) / 2)
        out = _Layout(False, size, [QRectF() for _ in self.boxes], *([QRectF() for _ in self.words] for _ in range(3)))
        for r, row in enumerate(rows):
            y = top + r * (row_height + ROW_GAP)
            x = (w - self._row_width(row, size)) / 2
            for k, word in enumerate(row):
                if k:
                    x += WORD_GAP
                left = x
                for j, b in enumerate(self._word_boxes(word)):
                    if j:
                        x += GAP
                    out.boxes[b] = QRectF(x, y + label, size, size)
                    x += size
                line = max(0.0, label - LINE_GAP)
                out.labels[word] = QRectF(left - margin, y, x - left + 2 * margin, line)
                out.notes[word] = QRectF(left - margin, y + label + size + LINE_GAP, x - left + 2 * margin,
                                         max(0.0, note - LINE_GAP))
                out.skips[word] = QRectF(x + margin - SKIP_WIDTH, y + (line - SKIP_HEIGHT) / 2, SKIP_WIDTH,
                                         SKIP_HEIGHT)
        return out

    def _beside(self) -> _Layout:
        """Each word in a row of its own, with its label, notes and Skip button in a column left of
        its boxes: the label at the top, the Skip button level with the boxes' bottom edge and
        the notes just above it."""
        w, h = self.width(), self.height()
        n, most = len(self.words), max(self.words)
        side = min(320.0, max(200.0, w * 0.2))
        tall = (h - MESSAGE_BAND - MARGIN - (n - 1) * ROW_GAP) / n
        wide = (w * WIDTH_USED - side - SIDE_GAP - GAP * (most - 1)) / most
        size = max(8.0, min(tall, wide, h * 0.82))
        left = (w - side - SIDE_GAP - most * size - (most - 1) * GAP) / 2
        top = MESSAGE_BAND + max(0.0, (h - MESSAGE_BAND - MARGIN - n * size - (n - 1) * ROW_GAP) / 2)
        note = 2 * QFontMetricsF(t.font(PART_PT)).lineSpacing() if self.explain else 0.0
        out = _Layout(True, size, [QRectF() for _ in self.boxes], *([QRectF() for _ in self.words] for _ in range(3)))
        for word in range(n):
            y = top + word * (size + ROW_GAP)
            for j, b in enumerate(self._word_boxes(word)):
                out.boxes[b] = QRectF(left + side + SIDE_GAP + j * (size + GAP), y, size, size)
            out.skips[word] = QRectF(left + side - SKIP_WIDTH, y + size - SKIP_HEIGHT, SKIP_WIDTH, SKIP_HEIGHT)
            out.notes[word] = QRectF(left, out.skips[word].top() - LINE_GAP - note, side, note)
            out.labels[word] = QRectF(left, y, side, max(0.0, out.notes[word].top() - LINE_GAP - y))
        return out

    def _box_rects(self) -> list[QRectF]:
        return self._layout().boxes

    def _skip_rects(self) -> list[QRectF]:
        """A Skip button for each word, when there is more than one; none otherwise."""
        return self._layout().skips if len(self.words) > 1 else []

    def _buttons(self) -> list[tuple[str, QRectF, int]]:
        """The buttons at the end of each word's label, as (name, place, word): for a word drawn
        whole and not yet judged, Done and Undo left of it; for another word not yet written,
        when there is more than one word, Skip (or Undo skip)."""
        out = []
        many = len(self.words) > 1
        for word, rect in enumerate(self._layout().skips):
            if word in self.whole and not self._judged(word) and word not in self.skipped:
                out += [("Done", rect, word), ("Undo", rect.translated(-(SKIP_WIDTH + 8), 0), word)]
            elif many and not self._written(word) and not (word in self.whole and self._judged(word)):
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

    # ------------------------------------------------------------ input
    def _begin(self, pos: QPointF, pressure: float) -> None:
        if self.mode == "answer":
            return
        for name, rect, word in self._buttons():
            if rect.contains(pos):
                {"Done": self.finish_word, "Undo": self.undo}.get(name, self.skip)(word)
                return
        if self.done:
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
        at = self._box_at(points) if len(points) >= 2 and not self.done else None
        if at is None:
            self.update()
            return
        box = self.boxes[at]
        rect = self._box_rects()[at]
        drawn = [self._to_char(p, rect) for p in points]
        if not self._open(at):  # written already, or skipped: the stroke fades, uncounted
            if _length(drawn) >= TAP:
                self.message = "Skipped" if self._word_of(at) in self.skipped else "Already written"
                self.message_nearly = False
                self.message_timer.start(MESSAGE_MS)
                self._fade(points, at)
            self.update()
            return
        self.current = at
        if box.whole:  # kept as drawn, to be judged with the rest (judge)
            if len(drawn) >= 2 and _length(drawn) >= TAP:
                box.inked.append(drawn)
                self.inked_order.append(at)
                self.unfinished.discard(at)
                self.stroke_done.emit()
            self.update()
            return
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
                    "frame": [round(v, 3) for v in w.frame],
                    "points": [[round(x), round(y)] for x, y in drawn],
                    **({"whole": True} if whole else {}),
                }, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _log_reading(self, box: _Box) -> None:
        """How a character drawn whole reads, logged after its strokes."""
        r = box.reading
        try:
            with open(STROKE_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "char": box.char.ch,
                                    "whole": True, "own": round(r.own, 4),
                                    "read": [[c, round(p, 4)] for c, p in r.likeliest]}, ensure_ascii=False) + "\n")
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
            written = QColor(t.MUTED) if skipped else hint if misread else ink
            for brush, strokes in ((hint, shown), (written, sorted(box.drawn))):  # drawn strokes (given too) on top
                p.setBrush(brush)
                for n in strokes:
                    p.drawPath(box.outlines[n])
            p.setBrush(Qt.NoBrush)
            for colour, strokes in ((ink, box.inked if misread or not box.judged else []), (red, box.wrong_ink)):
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
        if len(self.points) > 1:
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
        layout = self._layout()
        for word, (rect, text) in enumerate(zip(layout.labels, self.labels)):
            if not text:
                continue
            buttons = sum(1 for _name, _rect, w in self._buttons() if w == word)
            inset = (SKIP_WIDTH + 8) * (buttons or (len(self.words) > 1))  # clear of the buttons
            if layout.beside:
                self._paint_block(p, rect, text.replace(PIECE_GAP, "<br>"))
            else:  # centred over the word, or if that's too narrow, in all the room left of Skip
                self._paint_line(p, [rect.adjusted(inset, 0, -inset, 0), rect.adjusted(0, 0, -inset, 0)], text,
                                 bottom=True)
        if self.explain:
            for rect, text in zip(layout.notes, self.notes):
                if text and layout.beside:
                    self._paint_block(p, rect, text.replace(PIECE_GAP, "<br>"), bottom=True)
                elif text:
                    self._paint_line(p, [rect], text)
        if self.message and self.boxes:
            p.setPen(QColor(t.TONE_COLOURS[2]) if self.message_nearly else red)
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
        doc.setHtml(f"<div align='right' style='color:{t.INK}'>{text}</div>")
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

    def _paint_line(self, p: QPainter, rects: list[QRectF], text: str, bottom: bool = False) -> None:
        """Rich text on one line, centred in the first of `rects` it fits in, or else shrunk to fit
        the last (down to MIN_TEXT_SCALE, then cut off); `bottom`: against its bottom edge."""
        doc = QTextDocument()
        doc.setDocumentMargin(0)
        doc.setDefaultFont(t.font(TEXT_PT))
        doc.setHtml(f"<div style='color:{t.INK}; white-space:nowrap'>{text}</div>")
        width, height = doc.idealWidth(), doc.size().height()
        rect = next((r for r in rects if width <= r.width()), rects[-1])
        if rect.width() <= 0 or width <= 0:
            return
        scale = max(MIN_TEXT_SCALE, min(1.0, rect.width() / width))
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
        colour = t.TONE_COLOURS[2] if unfinished else t.ACCENT if highlighted else t.LINE
        p.setPen(QPen(QColor(colour), 4 if unfinished else 3 if highlighted else 2,
                      Qt.DashLine if skipped else Qt.SolidLine))
        p.drawRoundedRect(rect, 14, 14)
        dashed = QPen(QColor(t.LINE), 1.5, Qt.DashLine)
        p.setPen(dashed)
        p.drawLine(QPointF(rect.center().x(), rect.top()), QPointF(rect.center().x(), rect.bottom()))
        p.drawLine(QPointF(rect.left(), rect.center().y()), QPointF(rect.right(), rect.center().y()))
