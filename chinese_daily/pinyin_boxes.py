"""
The pinyin of a test typed into a box for each syllable, each with a box for its tone number beside
it (their request of 2026-12-03, after the syllables of answers typed in one box were taken for the
wrong ones). Typing goes on as in one box: letters go into the syllable's box, a tone number (0 to 5)
into its tone box and on to the next syllable, a space or an apostrophe on to the next syllable
without a tone, and Backspace in an empty box back into the box before it, taking its last
character. Letters typed into a tone box go on into the next syllable's box, and from the last
syllable's tone box into the word's meaning box (`after`; their request of 2026-12-18, when they
went back into the last syllable's box). An r typed there after the tone number of a word that ends
in an erhua r (na3r for 哪儿 nǎr) joins the syllable. A syllable's box that holds the letters of
several syllables when its tone is typed ("zuihao" then 3) has them spread over the empty boxes after
it, the tone going with the last. With tones not tested there are no tone boxes, and a number moves
on to the next syllable.

`text()` gives what was typed as one answer ("zui4 hao3"), which is checked as one box's answer was
(pinyin.check), and `setText()` spreads an answer over the boxes.

A syllable can be linked to a syllable of another word's boxes (`link`): it shows what is typed
there and takes no typing or focus, and typing passes over it. A page links the syllable of a
character that an earlier word on it has in the same reading (LessonWindow._pinyin_boxes). `fill()`
shows an answer in all the boxes in the same way, for a word shown on a page and not tested on it.
`give()` shows one syllable's letters in the same way, with or without its tone number: given
without it, the syllable's tone box alone is typed into (a re-test, which fills in what the try
before it got right: LessonWindow._fill_in_right).
"""

from __future__ import annotations

import re

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLineEdit, QSizePolicy, QWidget

from . import pinyin as py
from . import theme as t

TONE_WIDTH, GAP = 44, 10  # a tone box, where there is room, and the room between syllables
LEAST_SYLLABLE, LEAST_TONE = 48, 28  # where there isn't
PLACEHOLDER_ROOM = 90  # a syllable's box this wide at least shows "pinyin" in the first
TONES = "012345"  # 0 and 5 are the neutral tone
NEXT = " '’"  # keys that end a syllable without a tone


class _Box(QLineEdit):
    """A syllable's box or its tone box, whose keys its PinyinBoxes handles first."""

    def __init__(self, owner: "PinyinBoxes", index: int, tone: bool):
        super().__init__()
        self.owner, self.index, self.tone = owner, index, tone
        # a syllable's box joined to its tone box, or with tones not tested a box of its own
        self.setObjectName("tone" if tone else "syllable" if owner.tested_tones else "answer")
        self.setFont(t.font(16))
        self.setMinimumHeight(52)
        if tone:
            self.setMaxLength(1)
            self.setAlignment(Qt.AlignCenter)
        self.textEdited.connect(lambda _text: owner.edited.emit())

    def keyPressEvent(self, event):
        if not self.owner.key(self, event):
            super().keyPressEvent(event)


class PinyinBoxes(QWidget):
    edited = Signal()  # anything typed or taken back
    passing = False  # a key sent to the whole is being passed to a box (keyPressEvent)

    def __init__(self, syllables: int, tones: bool = True, width: int = 400, placeholder: str = "pinyin",
                 erhua: bool = False):
        super().__init__()
        self.tested_tones = tones
        self.erhua = erhua  # the last syllable ends in an erhua r (哪儿 nǎr)
        self.syllables: list[_Box] = []
        self.tones: list[_Box] = []
        self.extra = ""  # what setText() had beyond the last box
        self.linked: set[int] = set()  # syllables showing what is typed in another word's (link)
        self.given: dict[int, bool] = {}  # syllables given (give): whether with their tone number
        self.after: QLineEdit | None = None  # the word's meaning box (LessonWindow._chain_tabs)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        n = max(1, syllables)
        # `width` wide, as one box would be, or narrower where there isn't room: the syllables share
        # what the tones leave
        tone_width = (TONE_WIDTH if width - GAP * (n - 1) >= n * (TONE_WIDTH + LEAST_SYLLABLE) else LEAST_TONE) if tones else 0
        self.least = n * (LEAST_SYLLABLE + tone_width) + GAP * (n - 1)
        self.wanted = max(width, self.least)
        self.setMinimumWidth(self.least)
        self.setMaximumWidth(self.wanted)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        for i in range(n):
            if i:
                row.addSpacing(GAP)
            s = _Box(self, i, tone=False)
            s.setMinimumWidth(LEAST_SYLLABLE)
            s.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            if i == 0 and (self.wanted - GAP * (n - 1)) / n - tone_width >= PLACEHOLDER_ROOM:
                s.setPlaceholderText(placeholder)  # where it fits
            self.syllables.append(s)
            row.addWidget(s, 1)
            if tones:
                k = _Box(self, i, tone=True)
                k.setFixedWidth(tone_width)
                self.tones.append(k)
                row.addWidget(k)
        self.setFocusProxy(self.syllables[0])

    def sizeHint(self) -> QSize:
        return QSize(self.wanted, super().sizeHint().height())

    # ------------------------------------------------------------ as one answer
    def text(self) -> str:
        """What was typed, as one answer: each syllable's letters and tone number, with spaces between."""
        parts = [s.text().strip() + (self.tones[i].text() if self.tones else "")
                 for i, s in enumerate(self.syllables) if s.text().strip()]
        return " ".join(parts + ([self.extra] if self.extra else []))

    def setText(self, text: str) -> None:
        """Spread an answer over the boxes: a syllable to each, its tone number in its tone box, and
        anything beyond the last box kept with it; a linked or given syllable keeps what it shows,
        and one given without its tone takes the tone number alone."""
        for box in self.boxes():
            box.clear()
        tokens: list[tuple[str, str]] = []
        for chunk in re.split(r"[\s'’\-·,，]+", text.strip()):
            for letters, digit in re.findall(r"([^\d]+)(\d?)", chunk):
                if letters.lower() == "r" and tokens:  # dian3r: erhua typed after the tone number
                    tokens[-1] = (tokens[-1][0] + letters, tokens[-1][1])
                    continue
                base, _ = py._letters_and_tones(py._normalise(letters))
                seg = py.segment(base)
                pieces, pos = [], 0
                for s in seg if seg and len(seg) > 1 else [base]:
                    pieces.append(letters[pos:pos + len(s)])
                    pos += len(s)
                tokens += [(p, "") for p in pieces[:-1]] + [(pieces[-1], digit)]
        n = len(self.syllables)
        for i, (letters, digit) in enumerate(tokens[:n]):
            if i in self.linked or self.given.get(i):
                continue
            if i in self.given:  # given without its tone
                self.tones[i].setText(digit)
                continue
            self.syllables[i].setText(letters)
            if self.tones:
                self.tones[i].setText(digit)
        self.extra = " ".join(letters + digit for letters, digit in tokens[n:])

    def setFocus(self, *args) -> None:
        """The first syllable left empty where it is typed in (entries), or the first; none if no
        syllable is typed in."""
        typed_in = self.entries()
        target = next((s for s in typed_in if not s.text().strip()), typed_in[0] if typed_in else None)
        if target is not None:
            target.setFocus(*args)

    def entries(self) -> list[_Box]:
        """Where each syllable typed in is typed: its own box, or the tone box of a syllable given
        without its tone; nothing of a linked syllable, or of one given with its tone."""
        return [self.tones[i] if i in self.given else s for i, s in enumerate(self.syllables)
                if i not in self.linked and not self.given.get(i)]

    def boxes(self) -> list[QLineEdit]:
        """Every box typed into, in the order typed into: none of a linked syllable, and of a given
        one only the tone box of one given without its tone."""
        out = []
        for i, s in enumerate(self.syllables):
            if i in self.linked or self.given.get(i):
                continue
            out += ([] if i in self.given else [s]) + ([self.tones[i]] if self.tones else [])
        return out

    def blank(self) -> bool:
        """Whether nothing is typed where the syllables are typed in (entries); False if no syllable
        is typed in, as there is nothing to type."""
        typed_in = self.entries()
        return bool(typed_in) and not any(s.text().strip() for s in typed_in)

    def keyPressEvent(self, event):
        """A key sent to the whole goes to the first box. A key a box did not take (Ctrl+Z with
        nothing to undo, say) comes up from it and goes on up; until 4 December it was sent back
        to the box, over and over, until Python's recursion limit stopped it."""
        boxes = self.boxes()
        if self.passing or any(b.hasFocus() for b in boxes) or not boxes:
            event.ignore()
            return
        self.passing = True
        try:
            QApplication.sendEvent(boxes[0], event)
        finally:
            self.passing = False

    def link(self, i: int, source: "PinyinBoxes", j: int) -> None:
        """Show in syllable i, and its tone box, what is typed in syllable j of `source` (another
        word's boxes, with the same character in the same reading); they take no typing or focus."""
        self.linked.add(i)
        pairs = [(self.syllables[i], source.syllables[j])]
        if self.tones and source.tones:
            pairs.append((self.tones[i], source.tones[j]))
        for mine, theirs in pairs:
            mine.setReadOnly(True)
            mine.setFocusPolicy(Qt.NoFocus)
            mine.setPlaceholderText("")
            _set(mine, "linked", True)
            mine.setText(theirs.text())
            theirs.textChanged.connect(mine.setText)
        self._refocus()

    def give(self, i: int, letters: str, tone: str | None = None) -> None:
        """Show syllable i's letters, and its tone number unless `tone` is None, as given: those
        boxes take no typing or focus, and typing passes over them, so that a syllable given
        without its tone has its tone box alone to type in (LessonWindow._fill_in_right)."""
        whole = tone is not None or not self.tones
        self.given[i] = whole
        self.syllables[i].setText(letters)
        shown = [self.syllables[i]]
        if self.tones and whole:
            self.tones[i].setText(tone)
            shown.append(self.tones[i])
        for box in shown:
            box.setReadOnly(True)
            box.setFocusPolicy(Qt.NoFocus)
            box.setPlaceholderText("")
            _set(box, "linked", True)
        self._refocus()

    def _refocus(self) -> None:
        """Focus goes to the first box typed into, and to none if no box is."""
        typed_in = self.boxes()
        self.setFocusProxy(typed_in[0] if typed_in else None)
        if not typed_in:
            self.setFocusPolicy(Qt.NoFocus)

    def fill(self, text: str) -> None:
        """Show an answer in the boxes, which from then on take no typing or focus: the pinyin of
        a word that a page shows and does not test (LessonWindow._filled_boxes)."""
        self.setText(text)
        for box in self.syllables + self.tones:
            box.setReadOnly(True)
            box.setFocusPolicy(Qt.NoFocus)
            box.setPlaceholderText("")
            _set(box, "linked", True)
        self.linked = set(range(len(self.syllables)))
        self.setFocusProxy(None)
        self.setFocusPolicy(Qt.NoFocus)

    # ------------------------------------------------------------ tone numbers missing
    def mark_missing(self, expected_pinyin: str) -> bool:
        """Outline each empty tone box of a syllable typed as the word's syllable in its place;
        whether there is one."""
        try:
            expected = py.split_marked(expected_pinyin)
        except ValueError:
            expected = []
        found = False
        for i, (s, k) in enumerate(zip(self.syllables, self.tones)):
            typed, _ = py._letters_and_tones(py._normalise(s.text().strip()))
            missing = (i not in self.linked and i < len(expected) and typed and not k.text()
                       and py.Syllable(typed, None).plain == expected[i].plain)
            _mark(k, bool(missing))
            found = found or bool(missing)
        self.setProperty("unfinished", found)
        return found

    def unmark(self) -> None:
        for k in self.tones:
            _mark(k, False)
        self.setProperty("unfinished", False)

    def focus_marked(self) -> None:
        box = next((k for k in self.tones if k.property("unfinished")), None)
        (box or self.syllables[-1]).setFocus()

    # ------------------------------------------------------------ typing
    def _before(self, box: _Box) -> _Box | None:
        boxes = self.boxes()
        k = boxes.index(box)
        return boxes[k - 1] if k else None

    def _next_syllable(self, i: int) -> _Box | None:
        """Where the next syllable after i typed into is typed (its box, or the tone box of one given
        without its tone), if there is one."""
        return next((self.tones[k] if k in self.given else self.syllables[k] for k in range(i + 1, len(self.syllables))
                     if k not in self.linked and not self.given.get(k)), None)

    def _next_letters(self, i: int) -> _Box | None:
        """The box of the next syllable after i whose letters are typed, if there is one."""
        return next((self.syllables[k] for k in range(i + 1, len(self.syllables))
                     if k not in self.linked and k not in self.given), None)

    def _go(self, box: QLineEdit) -> None:
        box.setFocus()
        box.end(False)

    def _spread(self, i: int) -> int:
        """Spread the letters of syllable i over the empty boxes after it if they are the letters
        of several syllables and there is room; the tone typed goes to the last. Returns the last
        syllable's place."""
        letters = self.syllables[i].text().strip()
        base, _ = py._letters_and_tones(py._normalise(letters))
        seg = py.segment(base)
        if not seg or len(seg) < 2 or i + len(seg) > len(self.syllables):
            return i
        later = range(i + 1, i + len(seg))
        if any(j in self.linked or self.syllables[j].text() or (self.tones and self.tones[j].text()) for j in later):
            return i
        tone = self.tones[i].text() if self.tones else ""
        pos = 0
        for j, s in zip(range(i, i + len(seg)), seg):
            self.syllables[j].setText(letters[pos:pos + len(s)])
            pos += len(s)
            if self.tones:
                self.tones[j].setText("")
        last = i + len(seg) - 1
        if self.tones:
            self.tones[last].setText(tone)
        return last

    def key(self, box: _Box, event) -> bool:
        """Handle a key typed into one of the boxes; whether it was handled here."""
        text = event.text()
        if event.matches(QKeySequence.Paste):
            self.setText(QApplication.clipboard().text())
            self.setFocus()
            self.edited.emit()
            return True
        if event.key() == Qt.Key_Backspace and box.cursorPosition() == 0 and not box.hasSelectedText():
            before = self._before(box)
            if before is None:
                return False
            if box.tone and box.text():
                return False  # takes its own number
            self._go(before)
            before.backspace()
            self.edited.emit()
            return True
        if not text or not text.isprintable() or event.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            return False  # Backspace, Delete, arrows and shortcuts as in any box
        nxt = self._next_syllable(box.index)
        if box.tone:
            if text in TONES:
                box.setText(text)
                if nxt is not None:
                    self._go(nxt)
                self.edited.emit()
                return True
            if text.isdigit():
                return True  # no tone
            if text in NEXT:
                if nxt is not None:
                    self._go(nxt)
                return True
            letters = self.syllables[box.index]
            if (self.erhua and text.lower() == "r" and box.index == len(self.syllables) - 1
                    and box.index not in self.given and not letters.text().strip().lower().endswith("r")):
                letters.end(False)
                letters.insert(text)  # na3r; the cursor stays, so that the meaning goes on into its box
                self.edited.emit()
                return True
            # letters go on into the next syllable's box, after the last into the word's meaning box,
            # and with neither back into this syllable's box, unless its letters are given, where
            # they are not taken
            target = self._next_letters(box.index) or self.after or (None if box.index in self.given else letters)
            if target is None:
                return True
            self._go(target)
            QApplication.sendEvent(target, event)  # typed there
            return True
        if text.isdigit():
            if self.tones and text in TONES:
                self.tones[box.index].setText(text)
                last = self._spread(box.index)
                after = self._next_syllable(last)
                self._go(after if after is not None else self.tones[last])
                self.edited.emit()
            elif nxt is not None:
                self._go(nxt)
            return True
        if text in NEXT:
            last = self._spread(box.index) if box.text().strip() else box.index
            after = self._next_syllable(last)
            if after is not None:
                self._go(after)
            return True
        return False


def _mark(box: QLineEdit, unfinished: bool) -> None:
    _set(box, "unfinished", unfinished)


def _set(box: QLineEdit, name: str, value: bool) -> None:
    """Set a property the theme's styles look at, and restyle the box."""
    box.setProperty(name, value)
    box.style().unpolish(box)
    box.style().polish(box)
