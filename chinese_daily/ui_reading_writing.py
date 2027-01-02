"""Reading, writing, grading, result, accept/add, and Copy views for LessonWindow."""

from __future__ import annotations

import html
import itertools
import math
import re
import time
from dataclasses import replace

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import families
from . import meaning as mn
from . import microphone
from . import pinyin as py
from . import sounds as snd
from . import theme as t
from .drawing import DrawingResult
from .grading import pinyin_score, reading_score
from .markup import (
    AGAIN,
    CARD_WIDTH,
    CHECK,
    CHECK_ANYWAY,
    MEANING_BOXES,
    MIXUP_LEAST,
    NARROW,
    NOT_AGAIN,
    NOT_COUNTED,
    READING_GROUP,
    RESULTS_WIDE,
    SYLLABLE_ROOM,
    TEST_PAUSE,
    UNSURE,
    WIDE,
    Answer,
    BoxMark,
    fmt_interval,
    hanzi_html,
    mark_html,
    mean_mark,
    meaning_mark,
    numbered_html,
    pinyin_html,
    pitch_image,
    plural,
    pos_text,
    score_mark,
    typed_meanings,
    when,
)
from .memory import lower_mark, right
from .pinyin_boxes import GAP as PINYIN_GAP, PinyinBoxes, _mark as _mark_box
from .session import Attempt, Step
from .store import Word
from .theme import INK, MUTED, TONE_COLOURS, UNTIDY, label
from .widgets import AnswerBox, StrokeAnimation


class ReadingWritingMixin:
    """Reading and writing test cards, grading, result rendering, accept/add, and Copy page."""

    # ------------------------------------------------------------ test card
    def render_test(self, steps: list[Step]) -> None:
        words = [self.store.word(st.ref) for st in steps]
        self.inputs = []
        self.page_syllables = {}
        self.shown_at = time.monotonic()
        self.warned = False
        self.direction = (
            "write" if steps[0].direction == "write" and self._can_write(words)
            else "speak" if steps[0].direction == "speak" and self._can_speak(words)
            else "read"
        )
        self.prompt = steps[0].prompt if self.direction != "read" else (
            "audio" if steps[0].prompt == "audio" and self.settings.volume > 0 else "both"
        )
        if self.direction == "read" and steps[0].direction != "read" and steps == self.session.group():
            steps = self.session.read_instead()
            words = [self.store.word(st.ref) for st in steps]
        self.tested = words
        self.shown_words = (
            [] if self.direction == "write"
            else [self.store.word(wid) for wid in self.session.shown_with(steps, self.direction)]
        )
        shown = self.shown_words
        what = "First test" if all(st.first_test for st in steps) else "Test"
        if steps[0].family and (f := families.find(self.store, steps[0].family)):
            what = f.name
        if self.direction == "write":
            self._render_writing_test(words, what)
            return
        if self.direction == "speak":
            self._hide_pad()
            self._render_speaking_test(words, what, shown)
            return
        self._hide_pad()
        audio_only = self.prompt == "audio"
        self._card_top(f"{what}  ·  listening" if audio_only else what)
        alone = len(words) + len(shown) == 1
        longest = max(self._syllables(w) for w in words + shown)
        pinyin_width = max(260, longest * SYLLABLE_ROOM + (longest - 1) * PINYIN_GAP)
        lay = self._page(
            margins=(44, 36, 44, 36),
            max_width=NARROW if alone else READING_GROUP + pinyin_width - 260,
        )
        lay.addStretch(2)
        if alone:
            w = words[0]
            if audio_only:
                self._centred(lay, self._audio_button("word", w.id, shortcut="Ctrl+R"))
                self.audio_refs = [("word", w.id)]
                peek = label(html.escape(w.hanzi), 72, family=self.hanzi_font, align=Qt.AlignCenter)
                peek.hide()
                lay.addWidget(peek)
                toggle_btn = self._link("Show characters", lambda: None)

                def _toggle_peek(_=False, p=peek, b=toggle_btn):
                    shown_now = not p.isVisible()
                    p.setVisible(shown_now)
                    b.setText("Hide characters" if shown_now else "Show characters")

                toggle_btn.clicked.disconnect()
                toggle_btn.clicked.connect(_toggle_peek)
                self._centred(lay, toggle_btn)
            else:
                lay.addWidget(label(html.escape(w.hanzi), 96, family=self.hanzi_font, align=Qt.AlignCenter))
                if w.same_hanzi and w.pos:
                    lay.addWidget(label(html.escape(pos_text(w.pos)), 10.5, MUTED, align=Qt.AlignCenter))
            lay.addSpacing(22)
            pinyin, meanings = self._answer_boxes(w, 400)
            self._fill_in_right(w, pinyin, meanings)
            for box in (pinyin, *meanings):
                if box is not None:
                    self._centred(lay, box)
        else:
            grid = QGridLayout()
            grid.setHorizontalSpacing(16)
            grid.setVerticalSpacing(14)
            for i, w in enumerate(words + shown):
                cell = QVBoxLayout()
                cell.setSpacing(0)
                cell.addStretch(1)
                if audio_only and i < len(words):
                    self._centred(cell, self._audio_button("word", w.id, shortcut=False))
                    peek = label(html.escape(w.hanzi), 40, family=self.hanzi_font, align=Qt.AlignCenter, wrap=False)
                    peek.hide()
                    cell.addWidget(peek)
                    tbtn = self._link("Show", lambda: None)

                    def _toggle_cell(_=False, p=peek, b=tbtn):
                        shown_now = not p.isVisible()
                        p.setVisible(shown_now)
                        b.setText("Hide" if shown_now else "Show")

                    tbtn.clicked.disconnect()
                    tbtn.clicked.connect(_toggle_cell)
                    self._centred(cell, tbtn)
                else:
                    cell.addWidget(label(html.escape(w.hanzi), 52, family=self.hanzi_font, align=Qt.AlignCenter, wrap=False))
                    if w.same_hanzi and w.pos:
                        cell.addWidget(label(html.escape(pos_text(w.pos)), 9.5, MUTED, align=Qt.AlignCenter))
                cell.addStretch(1)
                grid.addLayout(cell, i, 0)
                boxes = self._answer_boxes if i < len(words) else self._filled_boxes
                pinyin, meanings = boxes(w, 260, least=160, pinyin_width=pinyin_width)
                if i < len(words) and not any(set(w.hanzi) & set(o.hanzi) for j, o in enumerate(words) if j != i):
                    self._fill_in_right(w, pinyin, meanings)
                if pinyin is not None:
                    grid.addWidget(pinyin, i, 1, Qt.AlignTop if len(meanings) > 1 else Qt.Alignment())
                if len(meanings) == 1:
                    grid.addWidget(meanings[0], i, 2)
                elif meanings:
                    stack = QVBoxLayout()
                    stack.setSpacing(8)
                    for box in meanings:
                        stack.addWidget(box)
                    grid.addLayout(stack, i, 2, Qt.AlignTop)
            if audio_only:
                self.audio_refs = [("word", w.id) for w in words]
                self._centred(lay, pill_button("▶   Listen all  ·  Ctrl+R", self.replay))
            row = QHBoxLayout()
            row.addStretch(1)
            row.addLayout(grid)
            row.addStretch(1)
            lay.addLayout(row)
            lay.addSpacing(6)
        if audio_only and not self.quiet and words:
            self.speech.play("word", words[0].id)
        fields = self._fields()
        self._chain_tabs(fields)
        if any(pinyin is not None for pinyin, _ in self.inputs):
            self._centred(lay, self._link("Tone numbers explainer  ·  F1", self.show_pinyin_help))
        lay.addStretch(3)
        self.primary = self._enter_on_test
        self._set_footer([self._check_button()])
        first = self._first_to_type(fields)
        first.show()
        first.setFocus()

    def _can_write(self, words: list[Word]) -> bool:
        if self._pad() is None:
            return False
        for w in words:
            mem = self.store.memory(w.id)
            if mem is None or not mem.learned or not all(self.store.strokes(c) for c in w.hanzi):
                return False
        return True

    def _render_writing_test(self, words: list[Word], what: str) -> None:
        prompt = self.prompt
        self._card_top(
            f"{what}  ·  " + {
                "both": "writing",
                "pinyin": "writing from the pinyin",
                "meaning": "writing from the meaning",
            }[prompt]
        )
        single = len(words) == 1
        lay = self._page(margins=(44, 36, 44, 36), max_width=NARROW if single else WIDE)
        lay.addStretch(2)
        given: list[set[int]] = []
        filled: list[bool] = []
        self.explainers = []
        size = 26 if single else 20
        tall = QFont(self.hanzi_font)
        tall.setPointSizeF(size)
        cells = []
        for w in words:
            if single:
                wl = lay
            else:
                cell, wl = t.frame("tint", margins=(18, 14, 18, 14), spacing=6)
                cells.append(cell)
            if prompt != "meaning":
                wl.addWidget(label(pinyin_html(w.pinyin), 40 if single else 28, align=Qt.AlignCenter))
                numbered = numbered_html(w.pinyin)
                if numbered:
                    wl.addWidget(label(numbered, 14 if single else 12.5, align=Qt.AlignCenter))
                if single:
                    self._centred(wl, self._audio_button("word", w.id, shortcut="Ctrl+R" if prompt != "both" else True))
                    wl.addSpacing(16)
            if prompt != "pinyin":
                for k, m in enumerate(w.meanings):
                    wl.addWidget(label(
                        f"<span style='color:{MUTED}'>{k + 1}</span>&nbsp;&nbsp;{html.escape(m)}",
                        15 if single else 13, align=Qt.AlignCenter,
                    ))
            pinyin, meanings = None, []
            if prompt != "both":
                wl.addSpacing(10 if single else 4)
                if prompt == "pinyin":
                    boxes = meanings = self._meaning_boxes(w, 400 if single else 300)
                    self.inputs.append((None, boxes))
                else:
                    boxes = [pinyin := self._pinyin_boxes(w, 400 if single else 300)]
                    self.inputs.append((boxes[0], []))
                for box in boxes:
                    self._centred(wl, box)
            alone = not any(set(w.hanzi) & set(o.hanzi) for o in words if o is not w)
            kept = self._fill_in_right(w, pinyin, meanings, "write") if alone else set()
            wl.addSpacing(14 if single else 8)
            if prompt == "both":
                explainer = label("", 13 if single else 11.5, align=Qt.AlignCenter)
                explainer.setMinimumHeight(QFontMetrics(tall).height())
                wl.addWidget(explainer)
                self.explainers.append((explainer, range(len(given), len(given) + len(w.hanzi)), size))
            if not single:
                wl.addStretch(1)
            for c in w.hanzi:
                given.append(set() if self._drawn_whole(c) or c in kept else self._given_strokes(self.store.strokes(c)))
                filled.append(c in kept)
        if cells:
            lay.addWidget(t.Columns(cells, min_width=400, most=3, spacing=(14, 14), even=True))
        if not single and prompt != "meaning":
            lay.addSpacing(16)
            self._centred(lay, self._audio_button("word", words[0].id, shortcut="Ctrl+R" if prompt != "both" else True))
            self.audio_refs = [("word", w.id) for w in words]
        lay.addStretch(3)
        fields = self._fields()
        self._chain_tabs(fields)
        self.primary = self._enter_on_writing
        self._set_footer([self._check_button()])
        self._show_pad(words, given, filled)
        self._show_drawn_parts()
        if prompt != "meaning":
            self._autoplay_tested("play_writing_tests")
        if fields:
            first = self._first_to_type(fields)
            first.show()
            first.setFocus()

    # ------------------------------------------------------------ answer boxes & navigation
    @staticmethod
    def _syllables(w: Word) -> int:
        try:
            return len(py.split_marked(w.pinyin)) or len(w.hanzi)
        except ValueError:
            return len(w.hanzi)

    def _answer_boxes(self, w: Word, width: int, least: int | None = None,
                      pinyin_width: int | None = None) -> tuple[PinyinBoxes | None, list[QLineEdit]]:
        meanings = []
        if self.settings.test_meaning and mn.senses(w.answers()):
            meanings = self._meaning_boxes(w, width, least)
        pinyin = None
        if self.settings.test_pinyin or not meanings:
            pinyin = self._pinyin_boxes(w, pinyin_width or width)
        self.inputs.append((pinyin, meanings))
        return pinyin, meanings

    def _filled_boxes(self, w: Word, width: int, least: int | None = None,
                      pinyin_width: int | None = None) -> tuple[PinyinBoxes | None, list[QLineEdit]]:
        meanings = []
        if self.settings.test_meaning and mn.senses(w.answers()):
            for k in range(self.store.uses_required(w)):
                box = self._answer_box("", width, least)
                self._show_filled(box, w.meanings[k] if k < len(w.meanings) else "")
                meanings.append(box)
        pinyin = None
        if self.settings.test_pinyin or not meanings:
            pinyin = PinyinBoxes(self._syllables(w), self.settings.test_tones, pinyin_width or width)
            pinyin.fill(py.to_numbered(w.pinyin))
        return pinyin, meanings

    @staticmethod
    def _show_filled(box: QLineEdit, text: str) -> None:
        box.setText(text)
        box.setCursorPosition(0)
        box.setReadOnly(True)
        box.setFocusPolicy(Qt.NoFocus)
        box.setProperty("linked", True)
        box.style().unpolish(box)
        box.style().polish(box)

    @staticmethod
    def _first_to_type(fields: list[QWidget]) -> QWidget:
        return next(
            (f for f in fields if (f.entries() if isinstance(f, PinyinBoxes) else not f.isReadOnly())),
            fields[0],
        )

    def _fill_in_right(self, w: Word, pinyin: PinyinBoxes | None, meanings: list[QLineEdit],
                       direction: str = "read") -> set[str]:
        last = self.store.last_typed(w.id, self.session.day, direction)
        if last is None or last.right:
            return set()
        given: list[tuple[int, str, str | None]] = []
        if pinyin is not None and last.pinyin:
            res = py.check(w.pinyin, last.pinyin, self.settings.test_tones, hanzi=w.hanzi)
            try:
                spans = [text for text, tone in py.numbered_spans(w.pinyin) if tone is not None]
            except ValueError:
                spans = []
            if res.readable and len(spans) == len(pinyin.syllables):
                for i, sc in enumerate(res.syllables[:len(spans)]):
                    if sc.sound_ok and i not in pinyin.linked:
                        letters, tone = re.sub(r"\d", "", spans[i]), re.sub(r"\D", "", spans[i])
                        given.append((i, letters, tone if sc.tone_ok else None))
        shown: list[tuple[QLineEdit, str]] = []
        if meanings and last.meaning:
            typed = [last.meaning] if len(meanings) == 1 else last.meaning.split("; ")
            if len(typed) <= len(meanings):
                marks = (
                    [1.0] * len(typed) if last.meaning_ok >= 1 and len(typed) == len(meanings)
                    else [b.mark for b in self._grade_meanings(w, typed)]
                )
                shown = [(box, text) for box, text, mark in zip(meanings, typed, marks) if mark >= 1]
        chars = {ch for ch, score in last.chars.items() if right(score, True)} if direction == "write" else set()
        typing = (
            len(pinyin.entries()) - sum(tone is not None or not pinyin.tones for _, _, tone in given)
            if pinyin is not None else 0
        )
        writing = sum(1 for ch in w.hanzi if ch not in chars and self.store.strokes(ch)) if direction == "write" else 0
        if not typing and len(shown) == len(meanings) and not writing:
            return set()
        for i, letters, tone in given:
            pinyin.give(i, letters, tone)
        for box, text in shown:
            self._show_filled(box, text)
        return chars

    def _pinyin_boxes(self, w: Word, width: int) -> PinyinBoxes:
        try:
            sylls = py.split_marked(w.pinyin)
        except ValueError:
            sylls = []
        box = PinyinBoxes(
            len(sylls) or len(w.hanzi), self.settings.test_tones, width,
            erhua=bool(sylls) and sylls[-1].base != sylls[-1].plain,
        )
        if len(sylls) == len(w.hanzi):
            keys = [(ch, s.base, s.tone) for ch, s in zip(w.hanzi, sylls)]
            for i, key in enumerate(keys):
                if key in self.page_syllables:
                    box.link(i, *self.page_syllables[key])
            for i, key in enumerate(keys):
                self.page_syllables.setdefault(key, (box, i))
        box.edited.connect(lambda b=box: self._on_input(b))
        for child in box.syllables + box.tones:
            child.textChanged.connect(lambda _text: self._maybe_unlock())
        return box

    @staticmethod
    def _blank(field: QWidget) -> bool:
        return field.blank() if isinstance(field, PinyinBoxes) else not field.text().strip()

    def _chain_tabs(self, fields: list[QWidget]) -> None:
        boxes = [
            b for f in fields
            for b in (f.boxes() if isinstance(f, PinyinBoxes) else [f] if not f.isReadOnly() else [])
        ]
        for a, b in zip(boxes, boxes[1:]):
            QWidget.setTabOrder(a, b)
        self.box_order = boxes
        for b in boxes:
            b.installEventFilter(self)
        for pinyin, meanings in self.inputs:
            if isinstance(pinyin, PinyinBoxes):
                pinyin.after = next((m for m in meanings if not m.isReadOnly()), None)

    def _meaning_boxes(self, w: Word, width: int, least: int | None = None) -> list[QLineEdit]:
        n = self.store.uses_required(w)
        pos_parts = [p.strip() for p in pos_text(w.pos).split(",") if p.strip()] if (n >= 2 and w.pos) else []
        out = []
        for k in range(n):
            hint = MEANING_BOXES[min(k, len(MEANING_BOXES) - 1)]
            if len(pos_parts) >= n and k < len(pos_parts):
                hint = f"{hint} ({pos_parts[k]})"
            out.append(self._answer_box(hint, width, least))
        return out

    def _answer_box(self, placeholder: str, width: int = 400, least: int | None = None) -> QLineEdit:
        box = AnswerBox(width, least or width)
        box.setObjectName("answer")
        box.setPlaceholderText(placeholder)
        box.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        box.setFont(t.font(16))
        box.setMinimumHeight(52)
        box.textEdited.connect(lambda _text, b=box: self._on_input(b))
        box.textChanged.connect(lambda _text: self._maybe_unlock())
        return box

    def _fields(self) -> list[QWidget]:
        return [box for pinyin, meanings in self.inputs for box in (pinyin, *meanings) if box is not None]

    def _enter_on_test(self) -> None:
        fields = self._fields()
        focus = self.focusWidget()
        here = next((k for k, f in enumerate(fields) if focus is not None and (f is focus or f.isAncestorOf(focus))), None)
        if here is not None:
            after = fields[here + 1:]
            if not self._blank(fields[here]):
                after = after + fields[:here]
        else:
            after = fields
        empty = next((f for f in after if self._blank(f)), None)
        if empty is not None:
            empty.setFocus()
        else:
            self._check_by_hand()

    def _enter_on_writing(self) -> None:
        self._enter_on_test()

    def _check_button(self, fn=None, text: str = CHECK, track: bool = True, primary: bool = True) -> QPushButton:
        """Primary check/done button disabled for `TEST_PAUSE` while untouched."""
        b = self._button(text, fn or self._check_by_hand, primary=primary)
        self.check_button = b if track else None
        self._pause_button = b
        b.setEnabled(False)
        timer = QTimer(b)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: b.setEnabled(True))
        timer.start(int(TEST_PAUSE * 1000))
        return b

    def _pad_has_input(self) -> bool:
        if self.pad is None:
            return False
        if getattr(self.pad, "skipped", None):
            return True
        for b in getattr(self.pad, "boxes", ()):
            if (
                getattr(b, "inked", None)
                or getattr(b, "wrong", 0)
                or len(getattr(b, "drawn", ())) > len(getattr(b, "given", ()))
            ):
                return True
        return False

    def _has_input(self) -> bool:
        """Whether the learner has entered any answer on the current test or Copy page."""
        if (self.sentence is not None or self.news_item is not None) and self.sentence_box is not None:
            return bool(self.sentence_box.text().strip())
        if self.copying:
            return self._pad_has_input()
        if self.direction == "similar":
            if self.gaps_written:
                return self._pad_has_input()
            return any(g.picked is not None for g in self.gaps)
        if self.direction == "speak":
            return any(h is not None for h in self.spoken) or bool(self.utterances)
        for pinyin, meanings in self.inputs:
            if isinstance(pinyin, PinyinBoxes) and any(b.text().strip() for b in pinyin.boxes()):
                return True
            if any(not m.isReadOnly() and m.text().strip() for m in meanings):
                return True
        if self.direction == "write":
            return self._pad_has_input()
        return False

    def _check_paused(self) -> bool:
        """Whether `TEST_PAUSE` still guards an untouched page against accidental Enter/Check."""
        return time.monotonic() - self.shown_at < TEST_PAUSE and not self._has_input()

    def _unlock_check(self) -> None:
        """Enable the Check/Done button immediately once the learner has entered input."""
        try:
            if self._pause_button is not None and not self._pause_button.isEnabled():
                self._pause_button.setEnabled(True)
        except RuntimeError:
            self._pause_button = None

    def _maybe_unlock(self) -> None:
        if self._pause_button is not None and self._has_input():
            self._unlock_check()

    def _on_input(self, box: QWidget | None = None) -> None:
        self._unwarn(box)
        self._maybe_unlock()

    def _check_by_hand(self) -> None:
        if self._check_paused():
            return
        if not self.warned and self._unfinished():
            self._warn()
            return
        self._check()

    def _single_neutral_ok(self, w: Word, box: PinyinBoxes) -> bool:
        """True when a single-syllable neutral word (such as 的) was typed unmarked and passes `py.check`."""
        try:
            expected = py.split_marked(w.pinyin)
        except ValueError:
            return False
        if len(expected) != 1 or expected[0].tone != py.NEUTRAL:
            return False
        typed = box.text().strip()
        return bool(typed) and py.check(w.pinyin, typed, self.settings.test_tones, hanzi=w.hanzi).all_ok

    def _unfinished(self) -> bool:
        found = False
        for w, (box, meanings) in zip(self.tested, self.inputs):
            if isinstance(box, PinyinBoxes):
                if self.direction == "write" and box.blank():
                    box.setProperty("unfinished", True)
                    for b in box.entries():
                        _mark_box(b, True)
                    found = True
                elif self.settings.test_tones:
                    if self._single_neutral_ok(w, box):
                        box.unmark()
                    else:
                        found = box.mark_missing(w.pinyin) or found
            if self.direction == "write":
                for m in meanings:
                    blank = not m.isReadOnly() and not m.text().strip()
                    _mark_box(m, blank)
                    found = found or blank
        if (self.direction == "write" or self.gaps_written) and self.pad is not None and self.pad.mark_unfinished():
            found = True
        if self.direction == "speak" and any(heard is None for heard in self.spoken):
            found = True
        if self.direction == "similar" and not self.gaps_written and any(g.picked is None for g in self.gaps):
            found = True
        return found

    def _warn(self) -> None:
        self.warned = True
        self._check_label(CHECK_ANYWAY)
        for box, meanings in self.inputs:
            if isinstance(box, PinyinBoxes) and box.property("unfinished"):
                if box.blank():
                    box.setFocus()
                else:
                    box.focus_marked()
                return
            blank_m = next((m for m in meanings if m.property("unfinished")), None)
            if blank_m is not None:
                blank_m.setFocus()
                return

    def _unwarn(self, box: QWidget | None = None) -> None:
        was_warned = self.warned
        self.warned = False
        if was_warned or box is None:
            for pb, meanings in self.inputs:
                if isinstance(pb, PinyinBoxes):
                    pb.unmark()
                    for b in pb.syllables:
                        _mark_box(b, False)
                for m in meanings:
                    _mark_box(m, False)
        elif isinstance(box, PinyinBoxes):
            box.unmark()
            for b in box.syllables:
                _mark_box(b, False)
        elif isinstance(box, QLineEdit):
            _mark_box(box, False)
        self._check_label(CHECK)

    def _check_label(self, text: str) -> None:
        try:
            if self.check_button is not None:
                self.check_button.setText(text)
        except RuntimeError:
            self.check_button = None

    # ------------------------------------------------------------ grading & results
    def _check(self) -> None:
        if self.direction == "similar":
            if self.gaps and not self.gaps_checked and self.page == "lesson":
                self._check_gaps()
            return
        if self.results is not None or self.page != "lesson" or self.session.current().kind != "test":
            return
        ms = int((time.monotonic() - self.shown_at) * 1000 / max(1, len(self.tested)))
        if self.direction == "speak":
            self._stop_listening()
            results = [self._grade_said(w, heard, ms) for w, heard in zip(self.tested, self.spoken)]
            self.say_views = []
            if self.resay is not None:
                i, kept, tested = self.resay
                self.resay = None
                if results[0].said is not None:
                    kept[i] = results[0]
                results, self.tested = kept, tested
            self.results = results
        elif self.direction == "write":
            drawings = self.pad.results() if self.pad is not None else [None] * len(self.tested)
            boxes = self.inputs or [(None, [])] * len(self.tested)
            self.results = [
                self._grade_writing(w, d, pinyin, meanings, ms)
                for w, d, (pinyin, meanings) in zip(self.tested, drawings, boxes)
            ]
            if self.pad is not None:
                pad_chars = {b.char.ch for b in self.pad.boxes if b.char is not None}
                k = 0
                for r in self.results:
                    r.mixed = self._mixed_up(r.drawing, self.pad.boxes[k:k + len(r.word.hanzi)], pad_chars=pad_chars)
                    k += len(r.word.hanzi)
            self.inputs = []
            if self.pad is not None:
                for ch in self.pad.unaided():
                    self.store.record_written(ch, self.session.day)
                self.pad.show_answer()
        else:
            if not self.inputs:
                return
            self.results = self._matched(ms)
            self._detect_reading_lookalikes(self.results)
            self.inputs = []
        self._render_result()
        self._autoplay_tested("play_answers", human_only=(self.direction == "speak"))

    def _grade_writing(self, w: Word, drawing: DrawingResult | None, pinyin_box: QWidget | None,
                       meaning_boxes: list[QLineEdit], ms: int) -> Answer:
        typed = pinyin_box.text().strip() if pinyin_box is not None else ""
        res = py.check(w.pinyin, typed, self.settings.test_tones, hanzi=w.hanzi) if typed else None
        raw_meanings = [box.text().strip() for box in meaning_boxes]
        boxes = self._grade_meanings(w, raw_meanings)
        for box, edit in zip(boxes, meaning_boxes):
            if edit.isReadOnly() and box.text and box.mark < 1:
                box.mark, box.again, box.accepted = 1.0, False, True
        swapped = False
        # Swapped-input guard: flag if the user typed the word's pinyin into a meaning-only box.
        if self.prompt == "pinyin" and boxes and mean_mark(boxes, 0.0) == 0.0:
            if any(t_m and py.check(w.pinyin, t_m, False, hanzi=w.hanzi).sounds_ok for t_m in raw_meanings):
                swapped = True
        return Answer(
            word=w, pinyin=typed, check=res, pinyin_ok=bool(res and res.all_ok),
            pinyin_half=bool(res and res.sounds_ok and not res.all_ok),
            meaning_asked=bool(boxes), meaning=typed_meanings(boxes), meaning_ok=mean_mark(boxes, 0.0),
            ms=ms, drawing=drawing, direction="write", swapped=swapped, prompt=self.prompt, boxes=boxes,
        )

    def _matched(self, ms: int) -> list[Answer]:
        words, inputs = self.tested, self.inputs
        source = list(range(len(words)))
        alike: dict[str, list[int]] = {}
        for i, w in enumerate(words):
            alike.setdefault(w.hanzi, []).append(i)
        for places in alike.values():
            if not 2 <= len(places) <= 5:
                continue
            best, top = tuple(places), -1.0
            for order in itertools.permutations(places):
                total = sum(self._grade(words[i], *inputs[j], ms).score for i, j in zip(places, order))
                if total > top + 1e-9:
                    best, top = order, total
            for i, j in zip(places, best):
                source[i] = j
        return [self._grade(w, *inputs[source[i]], ms) for i, w in enumerate(words)]

    def _grade_meanings(self, w: Word, typed: list[str]) -> list[BoxMark]:
        marks, again = mn.grade_boxes(w.answers(), typed, w.uses, self.store.part_answers(w))
        return [BoxMark(text, mark, k in again) for k, (text, mark) in enumerate(zip(typed, marks))]

    def _grade(self, w: Word, pinyin_box: QWidget | None, meaning_boxes: list[QLineEdit], ms: int) -> Answer:
        read_pinyin = pinyin_box is not None
        typed = pinyin_box.text().strip() if read_pinyin else ""
        glosses = [box.text().strip() for box in meaning_boxes]
        locked = [box.isReadOnly() for box in meaning_boxes]

        def grade(pinyin: str, glosses: list[str], locked_boxes: list[bool]):
            res = py.check(w.pinyin, pinyin, self.settings.test_tones, hanzi=w.hanzi) if pinyin else None
            ok = bool(res and res.all_ok)
            half = bool(res and res.sounds_ok and not ok)
            boxes = self._grade_meanings(w, glosses)
            for box, is_locked in zip(boxes, locked_boxes):
                if is_locked and box.text and box.mark < 1:
                    box.mark, box.again, box.accepted = 1.0, False, True
            return res, ok, half, boxes, reading_score(res, mean_mark(boxes, 1.0), read_pinyin)

        graded = grade(typed, glosses, locked)
        swapped = False
        if read_pinyin and len(glosses) == 1 and typed and glosses[0] and not locked[0]:
            other = grade(glosses[0], [typed], [False])
            if other[4] > graded[4]:
                graded, swapped, typed = other, True, glosses[0]
        res, pinyin_ok, pinyin_half, boxes, _ = graded
        return Answer(
            word=w, pinyin=typed, check=res, pinyin_ok=pinyin_ok, pinyin_half=pinyin_half,
            meaning_asked=bool(boxes), meaning=typed_meanings(boxes), meaning_ok=mean_mark(boxes, 1.0),
            swapped=swapped, ms=ms, read_pinyin=read_pinyin, boxes=boxes,
        )

    def _render_result(self) -> None:
        results = self.results
        single = len(results) == 1
        self._enter_page("lesson", keep_pad=(results[0].direction == "write"))
        outcomes = [
            self.session.preview(st, r.score, r.direction, counted=not r.mixed)
            for st, r in zip(self.session.group(), results)
        ]
        lay = self._page(max_width=WIDE if single else RESULTS_WIDE, bare=not single)
        self._fill_result(lay, results, outcomes)
        buttons = []
        if single and self._can_accept(results[0]):
            accept = self._button(f"{self._accept_label(results[0])}  ·  A", lambda: self.accept_meaning())
            buttons.append(
                self._joined(accept, self._button("Add my meaning  ·  ⇧A", lambda: self.add_meaning()))
                if self._can_add(results[0]) else accept
            )
        if results[0].direction == "speak":
            buttons.append(self._button("Say again  ·  ⌫" if single else "Say all again  ·  ⌫", self._say_again))
        buttons.append(self._button("Next  ⏎", self._next, primary=True))
        self._set_footer(buttons)
        self.primary = self._next
        self.page_results, self.page_outcomes = results, outcomes

    def _fill_result(self, lay: QVBoxLayout, results: list[Answer], outcomes: list) -> None:
        if len(results) == 1:
            self._result_word(lay, results[0], outcomes[0], single=True)
        else:
            cards = []
            for n, (r, outcome) in enumerate(zip(results, outcomes), 1):
                card, cl = t.frame("card", margins=(22, 18, 22, 20), spacing=10)
                self._result_word(cl, r, outcome, single=False, number=n)
                cards.append(card)
            lay.addWidget(t.Columns(cards, min_width=CARD_WIDTH, most=4, spacing=(16, 16), stack=True))
            self.audio_refs = [("word", r.word.id) for r in results]
            self._audio_human_only = all(r.direction == "speak" for r in results)
        lay.addStretch(1)
        QTimer.singleShot(0, self._open_folds)

    def _result_word(self, lay: QVBoxLayout, r: Answer, outcome, single: bool, number: int = 1) -> None:
        w = r.word
        details = single or r.score < 1
        rows = self._mark_rows(r, parts=not details)
        nxt, nxt_colour = self._next_line(r, outcome)
        head = QHBoxLayout()
        head.setSpacing(18)
        head.addWidget(label(hanzi_html(w.hanzi, w.pinyin), 52 if single else 36,
                             family=self.hanzi_font, wrap=False), 0, Qt.AlignTop)
        text = f"<b>{pinyin_html(w.pinyin)}</b>" + (f"&nbsp;&nbsp;{numbered_html(w.pinyin)}" if single else "")
        extra = ""
        if not single:
            name = "Writing" if r.direction == "write" and r.prompt == "both" else "Score"
            top = next((row for row in rows if row[0] == name), None)
            if top is not None:
                rows.remove(top)
                name, score, marked = top
                marked, _, extra = marked.partition(", ")
                text += f"&nbsp;&nbsp; {mark_html(name, score, marked.replace(' ', '&nbsp;'), lower_mark(r.direction))}"
        if not details:
            text += f"<br>{html.escape('; '.join(w.meanings[:2]))}"
        if not single:
            under = [numbered_html(w.pinyin)]
            if extra:
                under.append(f"<span style='color:{MUTED}'>{html.escape(extra).replace(' ', '&nbsp;')}</span>")
            under.append(f"<span style='color:{nxt_colour}'>{html.escape(nxt).replace(' ', '&nbsp;')}</span>")
            text += f"<br><span style='font-size:10.5pt'>{f'<span style=\"color:{MUTED}\"> · </span>'.join(under)}</span>"
        head.addWidget(label(text, 16 if single else 14), 1, Qt.AlignVCenter)
        lay.addLayout(head)
        chips = QHBoxLayout() if single else t.Flow(8)
        if single:
            chips.setSpacing(8)
        human_only = r.direction == "speak"
        if human_only:
            listen_chips = (
                [self._audio_button("word", w.id, shortcut=single, human_only=True)]
                if self._has_human_audio("word", w.id) else []
            )
        else:
            listen_chips = [self._audio_button("word", w.id, shortcut=single)]
        for chip in [
            *listen_chips,
            *self._mine_buttons(r, shortcut=single),
            *self._chips(w, after=(r.direction, outcome.memory)),
        ]:
            chips.addWidget(chip)
        if single:
            chips.addStretch(1)
        lay.addLayout(chips)
        lay.addSpacing(4)
        actions = []
        if not single and self._can_accept(r):
            btn_text = f"{self._accept_label(r)}  ·  {number}" if number <= 9 else self._accept_label(r)
            accept = self._fitted(btn_text, lambda: self.accept_meaning(r))
            accept.setProperty("answer", number - 1)
            if self._can_add(r):
                add = self._fitted("Add my meaning", lambda: self.add_meaning(r))
                add.setProperty("answer", number - 1)
                add.setProperty("adds", True)
                actions.append(self._joined(accept, add))
            else:
                actions.append(accept)
        if not single and r.direction == "speak":
            actions.append(self._button("Say again", lambda: self._say_word_again(number - 1)))
        marks = (
            self._marks_box(rows, (nxt, nxt_colour) if single else None, actions, lower_mark(r.direction))
            if rows or single else None
        )
        if not details:
            if marks is not None:
                lay.addWidget(marks)
            return
        panes = self._word_panes(w, fold=not single, family=single, extra_right=self._wrong_chars_section(r))
        if marks is not None:
            first = panes[0].layout()
            first.insertWidget(0, marks)
            first.insertSpacing(1, 6)
        lay.addWidget(t.Columns(panes, min_width=420, most=2, spacing=(36, 18)))

    def _wrong_chars_section(self, r: Answer) -> tuple[str, QWidget] | None:
        """Full breakdown card (strokes, pinyin, meaning, etymology, learned words) for any
        wrong character written or read in `r.drawing`."""
        d = r.drawing
        if d is None or d.accepted or not d.misread:
            return None
        mixed_set = set(r.mixed)
        entries: list[tuple[str, str, bool]] = []
        seen_other: set[str] = set()
        for ch, other in d.misread:
            if not other or other == ch or other in seen_other:
                continue
            if self.store.char(other) is None and self.store.strokes(other) is None:
                continue
            seen_other.add(other)
            entries.append((ch, other, (ch, other) in mixed_set))
        if not entries:
            return None
        if all(is_mixed for _, _, is_mixed in entries):
            title = "Written as"
        elif not any(is_mixed for _, _, is_mixed in entries):
            title = "Read as"
        else:
            title = "Written and read as"
        panel, pl = t.frame("tint", margins=(16, 12, 18, 14), spacing=10)
        multi = len(r.word.hanzi) > 1
        for i, (ch, other, is_mixed) in enumerate(entries):
            if i:
                pl.addWidget(t.rule())
            if multi:
                verb = "written as" if is_mixed else "read as"
                pl.addWidget(label(
                    f"<span style='font-family:\"{self.hanzi_font}\";font-size:13pt'>{html.escape(ch)}</span>"
                    f"&nbsp;<span style='color:{MUTED}'>{verb}</span>&nbsp;"
                    f"<span style='font-family:\"{self.hanzi_font}\";font-size:13pt'>{html.escape(other)}</span>",
                    10.5,
                ))
            pl.addLayout(self._char_row(other))
            words = self._learned_words_with_char(other, exclude_id=r.word.id)
            if words:
                shown = "&nbsp;&nbsp;&nbsp; ".join(
                    f"<span style='font-family:\"{self.hanzi_font}\";font-size:14pt'>"
                    f"{hanzi_html(o.hanzi, o.pinyin)}</span>"
                    f"&nbsp;&nbsp;<span style='color:{MUTED}'>{pinyin_html(o.pinyin)}"
                    f"&nbsp;{html.escape(o.meanings[0] if o.meanings else '')}</span>"
                    for o in words
                )
                pl.addWidget(label(f"<span style='color:{MUTED}'>In your words:</span>&nbsp;&nbsp;{shown}", 11))
        return title, panel

    def _mark_rows(self, r: Answer, parts: bool = True) -> list[tuple[str, float | None, str]]:
        rows = []
        if r.direction == "speak":
            heard_html = self._pinyin_feedback(r)
            if r.accepted:
                heard_html += f"<span style='color:{MUTED}'>  (accepted)</span>"
            rows.append(("Heard", None, heard_html))
            doubt = r.said.least_sure(r.tones) if r.said else None
            if doubt is not None and doubt[2] < UNSURE:
                k, part, sure = doubt
                syllable = r.check.syllables[k].expected.marked() if r.check and r.check.readable else ""
                rows.append((
                    "Least sure", None,
                    f"the {part} of {html.escape(syllable)}"
                    f"<span style='color:{MUTED}'>&nbsp;&nbsp;{math.floor(100 * sure)}%</span>",
                ))
            picture = pitch_image(r)
            if picture:
                rows.append(("Pitch", None, picture))
            if r.said is not None:
                tips = self._speaking_sound_tips(r)
                if tips:
                    body = "".join(
                        f"<p style='margin:0 0 {5 if i < len(tips) - 1 else 0}px 0'>{tip}</p>"
                        for i, tip in enumerate(tips)
                    )
                    rows.append(("How to say", None, label(body, 10.5, INK)))
            rows.append(("Score", r.score, ""))
            return rows
        if r.pinyin_asked:
            pinyin_text = self._pinyin_feedback(r)
            if r.swapped:
                pinyin_text += f"<span style='color:{MUTED}'>  (from the meaning box)</span>"
            rows.append(("Your pinyin", pinyin_score(r.check), pinyin_text))
        for k, box in enumerate(r.boxes):
            text = html.escape(box.text) if box.text else "—"
            note = (
                "added" if box.added else "accepted" if box.accepted
                else "same meaning again" if box.again else "nearly right" if 0 < box.mark < 1 else ""
            )
            if note:
                text += f"<span style='color:{MUTED}'>  ({note})</span>"
            name = "Meaning" if len(r.boxes) == 1 else "Meanings" if k == 0 else ""
            rows.append((name, None, f"{meaning_mark(box.mark)}&nbsp;&nbsp;{text}"))
        if r.direction == "read":
            rows.append(("Score", r.score, ""))
        if r.drawing:
            d = r.drawing
            text = f"{d.drawn} of {plural(d.strokes, 'stroke')}" if d.strokes or not d.filled else ""
            if d.nearly:
                text += f", {d.nearly} nearly right"
            if d.mistakes:
                text += f", {d.mistakes} wrong"
            if d.messy:
                text += f", {d.messy} messy"
            if d.hinted:
                text += f", {d.hinted} shown"
            if d.given:
                text += f", {d.given} given"
            if d.filled:
                chars = f"<span style='font-family:\"{self.hanzi_font}\"'>{html.escape(''.join(d.filled))}</span>"
                text += f"{', ' if text else ''}{chars} filled in"
            if d.skipped:
                text += ", skipped"
            rows.append(("Writing", d.score, text))
            for name, pairs in (
                ("Written as", [p for p in d.misread if p in r.mixed]),
                ("Read as", [p for p in d.misread if p not in r.mixed]),
            ):
                if not pairs:
                    continue
                read = "&nbsp;&nbsp;&nbsp;&nbsp;".join(
                    (f"<span style='font-family:\"{self.hanzi_font}\"'>{html.escape(ch)}</span>"
                     f"<span style='color:{MUTED}'> as </span>" if len(d.chars) > 1 else "")
                    + self._char_brief_html(other, muted=d.accepted)
                    for ch, other in pairs
                )
                if d.accepted:
                    read += f"<span style='color:{MUTED}'>  (accepted)</span>"
                rows.append((name, None, read))
            if d.untidy:
                rows.append(("Untidy", None, "&nbsp;&nbsp;&nbsp;&nbsp;".join(
                    f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt;color:{UNTIDY}'>"
                    f"{html.escape(ch)}</span>" for ch in d.untidy
                )))
            if len(d.chars) > 1:
                each = [
                    f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt'>{html.escape(ch)}</span>"
                    f"&nbsp;<b>{score_mark(score, True)}&nbsp;{math.floor(100 * score + 1e-9)}%</b>"
                    for ch, score in d.char_scores
                ]
                rows.append(("Characters", None, "&nbsp;&nbsp;&nbsp;&nbsp;".join(each)))
        if r.looked_like:
            lh, lp = r.looked_like
            rows.append((
                "Looked like", None,
                f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt'>{html.escape(lh)}</span>"
                f"&nbsp;&nbsp;{pinyin_html(lp)}",
            ))
        if r.direction == "write" and r.prompt != "both":
            rows.append(("Score", r.score, ""))
        if r.drawing and parts:
            pieces = [
                h for c in r.word.hanzi if (char := self.store.strokes(c))
                for h in self._explained_parts(char, 20)
            ]
            if pieces:
                rows.append(("Parts", None, "&nbsp;&nbsp;&nbsp;&nbsp;".join(pieces)))
            origins = []
            for c in r.word.hanzi:
                info = self.store.char(c)
                hint = self._parts_html(info)[1] if info else ""
                if hint:
                    which = (f"<span style='font-family:\"{self.hanzi_font}\"'>{html.escape(c)}</span>&nbsp;&nbsp;"
                             if len(r.word.hanzi) > 1 else "")
                    origins.append(which + hint)
            if origins:
                rows.append(("Origin", None, "<br>".join(origins)))
        return rows

    @staticmethod
    def _speaking_sound_tips(r: Answer) -> list[str]:
        """Short mouth-position tips from sounds.toml for any missed initial, final, or tone."""
        if r.said is None or not r.said.found:
            return []
        notes = snd.notes()
        misses: list[tuple[str, str, str]] = list(r.said.mistaken())
        if r.tones:
            try:
                expected_syls = py.split_marked(r.word.pinyin)
            except ValueError:
                expected_syls = py.parse_typed(r.said.pinyin) or []
            for said, own in zip(r.said.syllables, expected_syls):
                if not said.tone_ok and own.tone and said.tone:
                    misses.append(("tone", str(own.tone), str(said.tone)))
        tips: list[str] = []
        seen: set[tuple[str, str]] = set()
        for kind, expected, heard_lbl in misses:
            if (kind, expected) in seen or len(tips) >= 2:
                continue
            seen.add((kind, expected))
            sound = notes.sound(kind, expected)
            differ = notes.differ(expected, heard_lbl)
            if sound is None and not differ:
                continue
            if differ:
                heard_sound = notes.sound(kind, heard_lbl)
                exp_name = sound.name if sound is not None else expected
                heard_name = heard_sound.name if heard_sound is not None else heard_lbl
                tips.append(
                    f"<b>{html.escape(exp_name)}</b> "
                    f"<span style='color:{MUTED}'>(heard as {html.escape(heard_name)})</span>: "
                    f"{html.escape(differ)}"
                )
            elif sound is not None:
                tips.append(f"<b>{html.escape(sound.name)}</b>: {html.escape(sound.made)}")
        return tips

    def _next_line(self, r: Answer, outcome) -> tuple[str, str]:
        if outcome.passed and outcome.again is not None:
            return f"Next reading test: in {fmt_interval(outcome.again - self.store.now())}", INK
        if outcome.passed:
            what = {"write": "writing", "speak": "speaking"}.get(r.direction, "reading")
            return f"Next {what} test: {when(outcome.next_test, self.session.day)}", INK
        if r.mixed:
            return NOT_COUNTED, MUTED
        return AGAIN if outcome.returns else NOT_AGAIN, MUTED

    def _marks_box(self, rows: list[tuple[str, float | None, str | QWidget]], nxt: tuple[str, str] | None,
                   buttons: list[QPushButton] | None = None, writing: bool = False) -> QFrame:
        box, bl = t.frame("tint", margins=(20, 12, 20, 12), spacing=6)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(4)
        for i, (name, score, text) in enumerate(rows):
            grid.addWidget(label(name, 10.5, MUTED, wrap=False), i, 0)
            shown = text if isinstance(text, QWidget) else label(
                text if score is None else mark_html(name, score, text, writing), 12.5
            )
            grid.addWidget(shown, i, 1)
        grid.setColumnStretch(1, 1)
        bl.addLayout(grid)
        if nxt is not None:
            bl.addWidget(label(html.escape(nxt[0]), 10.5, nxt[1]))
        if buttons:
            bl.addSpacing(4)
            row = QHBoxLayout()
            row.setSpacing(8)
            for button in buttons:
                row.addWidget(button)
            row.addStretch(1)
            bl.addLayout(row)
        return box

    def _pinyin_feedback(self, r: Answer) -> str:
        res = r.check
        if res is None:
            return "—"
        if not res.readable:
            return f"{html.escape(r.pinyin)}<span style='color:{MUTED}'>  (not pinyin)</span>"
        pieces = []
        for sc in res.syllables:
            expected_html = (
                f"&nbsp;<span style='color:{TONE_COLOURS.get(sc.expected.tone or 5, MUTED)}'>"
                f"<b>{html.escape(sc.expected.marked())}</b></span>"
            ) if sc.expected.plain else ""
            if sc.typed is None:
                pieces.append(f"…&nbsp;<b>✗</b>{expected_html}")
                continue
            colour = TONE_COLOURS.get(sc.typed.tone or 5, MUTED)
            typed = html.escape(sc.typed.marked())
            if sc.sound_ok and sc.tone_ok:
                pieces.append(f"<span style='color:{colour}'><b>{typed}</b></span>")
                continue
            mark = "≈" if sc.sound_ok else "✗"
            pieces.append(f"<span style='color:{colour}'><s><b>{typed}</b></s></span>&nbsp;<b>{mark}</b>{expected_html}")
        text = " ".join(pieces)
        if not res.tones_given:
            text += f"<span style='color:{MUTED}'>  (no tone numbers)</span>"
        return text

    @staticmethod
    def _can_accept(r: Answer) -> bool:
        if r.direction == "speak":
            return r.said is not None and not r.accepted and not right(r.score, True)
        return ReadingWritingMixin._misread(r) or ReadingWritingMixin._meaning_to_accept(r)

    @staticmethod
    def _misread(r: Answer) -> bool:
        return bool(r.drawing and r.drawing.misread and not r.drawing.accepted)

    def _detect_reading_lookalikes(self, results: list[Answer]) -> None:
        """Detect when a failed single-character reading test unambiguously matches a look-alike
        character in content/lookalikes.toml (both pinyin and meaning match the other character)."""
        learned_ids = self.store._learned()
        groups = [g for g in self.store.similar_groups() if g.kind == "shape" and g.id.startswith("shape-")]
        for r in results:
            if (r.pinyin_ok or r.meaning_ok > 0 or len(r.word.hanzi) != 1
                    or not r.pinyin or not any(b.text for b in r.boxes)):
                continue
            ch = r.word.hanzi
            peers = {o for g in groups if ch in g.chars for o in g.chars if o != ch}
            if not peers:
                continue
            typed_m = [b.text for b in r.boxes if b.text]
            for other in sorted(peers):
                matched = False
                for wid in self.store.alone(other):
                    if wid not in learned_ids:
                        continue
                    ow = self.store.word(wid)
                    if (py.check(ow.pinyin, r.pinyin, self.settings.test_tones, hanzi=ow.hanzi).all_ok
                            and any(mn.grade_box(ow.answers(), t_m, ow.uses) >= 1 for t_m in typed_m)):
                        r.looked_like = (ow.hanzi, ow.pinyin)
                        self.store.mixup_group(ch, ow.hanzi, self.session.day)
                        matched = True
                        break
                if matched:
                    break

    def _mixed_up(self, drawing: DrawingResult | None, boxes: list,
                  pad_chars: set[str] | None = None) -> tuple[tuple[str, str], ...]:
        """Detect whole-drawn characters that were written as another learned character, matching by
        index. Excludes characters belonging to another box on the current pad so same-word box
        slips (e.g. 大道 or 在现) do not create bogus mix-ups."""
        if drawing is None or drawing.accepted or not drawing.misread:
            return ()
        known = self.store.learned_chars()
        scored = [b for b in boxes if b.char is not None and not b.filled]
        out = []
        for box, (_ch, own_score) in zip(scored, drawing.chars):
            reading = getattr(box, "reading", None)
            if reading is None or not reading.misread or not reading.likeliest:
                continue
            asked, (written, likely) = box.char.ch, reading.likeliest[0]
            if pad_chars is not None and written != asked and written in pad_chars:
                continue
            other = self.store.strokes(written) if written != asked else None
            if (other is None or likely < MIXUP_LEAST or not {asked, written} <= known
                    or right(own_score, True)):
                continue
            drawn = len(box.inked)
            if abs(drawn - len(other.medians)) <= abs(drawn - len(box.char.medians)):
                out.append((asked, written))
        return tuple(dict.fromkeys(out))

    @staticmethod
    def _meaning_to_accept(r: Answer) -> bool:
        return any(box.text and box.mark < 1 for box in r.boxes)

    @staticmethod
    def _accept_label(r: Answer) -> str:
        if r.direction == "speak":
            return "Accept my pronunciation"
        if ReadingWritingMixin._misread(r):
            return "Accept my writing and meaning" if ReadingWritingMixin._meaning_to_accept(r) else "Accept my writing"
        return "Accept my meaning"

    @staticmethod
    def _can_add(r: Answer) -> bool:
        return (
            r.direction != "speak" and ReadingWritingMixin._meaning_to_accept(r)
            and any(box.text and box.mark < 1 and not box.again for box in r.boxes)
        )

    def add_meaning(self, r: Answer | None = None) -> None:
        if QApplication.activePopupWidget() is not None:
            return
        if self.ahead:
            self._accept_kept(r, add=True)
            return
        if self.page != "lesson":
            return
        if r is None:
            addable = [a for a in self.results or [] if self._can_add(a)]
            if len(addable) != 1:
                return
            r, = addable
        if not any(a is r for a in self.results or []) or not self._can_add(r):
            return
        scroll_y = self.scroll.verticalScrollBar().value()
        self._count_as_right(r, add=True)
        self._render_result()
        self.scroll.verticalScrollBar().setValue(scroll_y)

    def _joined(self, *buttons: QPushButton) -> QWidget:
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        for k, b in enumerate(buttons):
            if len(buttons) > 1:
                b.setObjectName("joinedLeft" if k == 0 else "joinedRight")
            row.addWidget(b)
        return box

    def accept_meaning(self, r: Answer | None = None) -> None:
        if QApplication.activePopupWidget() is not None:
            return
        if self.ahead:
            self._accept_kept(r, add=False)
            return
        if self.page not in ("lesson", "news"):
            return
        if r is None and self.direction == "similar" and self.gaps_checked and self.gaps_written:
            self._accept_gap_writing()
            return
        if r is None and self.sentence_try is not None:
            if self.news_item is not None:
                self._accept_news()
            else:
                self._accept_sentence()
            return
        if r is None:
            acceptable = [a for a in self.results or [] if self._can_accept(a)]
            if len(acceptable) != 1:
                return
            r, = acceptable
        if not any(a is r for a in self.results or []) or not self._can_accept(r):
            return
        scroll_y = self.scroll.verticalScrollBar().value()
        self._count_as_right(r, add=False)
        self._render_result()
        self.scroll.verticalScrollBar().setValue(scroll_y)

    def _count_as_right(self, r: Answer, add: bool) -> None:
        if add:
            for box in r.boxes:
                if box.text and box.mark < 1 and not box.again:
                    self.store.add_meaning(r.word.id, box.text.strip())
                    box.mark, box.accepted, box.added = 1.0, True, True
            r.meaning_ok = mean_mark(r.boxes, 1.0)
            r.accepted = True
            r.word = self.store.word(r.word.id)
            return
        if self._misread(r):
            r.drawing = replace(r.drawing, accepted=True)
            r.mixed = ()
        for box in r.boxes:
            if box.text and box.mark < 1:
                box.mark, box.again, box.accepted = 1.0, False, True
        if r.direction != "speak":
            r.meaning_ok = mean_mark(r.boxes, 1.0)
        r.accepted = True

    def _next(self) -> None:
        results = self.results
        if results is None:
            return
        if isinstance(self.hearing, microphone.Hearing):
            for r in results:
                if r.direction == "speak" and r.hear_id is not None:
                    self.hearing.log_answer(r.hear_id, accepted=r.accepted)
        self.results = None
        for r in results:
            if r.drawing and r.drawing.whole:
                mixed = {asked for asked, _ in r.mixed}
                whole_idx = set(r.drawing.whole_indices) if r.drawing.whole_indices is not None else None
                for idx, (ch, score) in enumerate(r.drawing.char_scores):
                    is_whole = (idx in whole_idx) if whole_idx is not None else (ch in r.drawing.whole)
                    if is_whole and not right(score, True) and ch not in mixed:
                        if ch not in r.whole_missed:
                            row = self.store.db.execute("SELECT day FROM whole_misses WHERE ch=?", (ch,)).fetchone()
                            r.whole_missed[ch] = row[0] if row else None
                        self.store.record_whole_miss(ch, self.session.day)
        steps = list(self.session.group())
        self.session.answer_group([
            Attempt(
                r.score, r.pinyin or None, r.pinyin_ok, r.meaning or None, r.meaning_ok,
                r.accepted, r.ms, r.direction, r.drawing.char_scores if r.drawing else (),
                r.said.mistaken() if r.said and not r.accepted else (), mixed=r.mixed,
            )
            for r in results
        ])
        for step, r in zip(steps, results):
            r.step = step
            r.attempt_id = None if r.mixed else self.store.last_attempt(step.ref, self.session.day, r.direction)
        copies = self._to_copy(results)
        if copies:
            self.render_copy(copies)
        else:
            self.render()

    # ------------------------------------------------------------ copy page
    def _to_copy(self, results: list[Answer]) -> list[tuple[Word, list[str]]]:
        if self.pad is None or not self.writing_possible():
            return []
        out = []
        for r in results:
            if r.direction != "write" or r.drawing is None:
                continue
            mixed = {asked for asked, _ in r.mixed}
            chars = [
                ch for ch, score in r.drawing.char_scores
                if not right(score, True) and self.store.strokes(ch) and ch not in mixed
            ]
            if chars:
                out.append((r.word, list(dict.fromkeys(chars))))
        return out

    def render_copy(self, copies: list[tuple[Word, list[str]]]) -> None:
        self.results = None
        self._enter_page("lesson", keep_pad=True)
        self.direction = "copy"
        self.copying = True
        self.copy_items = [(w, list(cs)) for w, cs in copies]
        self._copy_changed = False
        self.prompt = "both"
        self.tested, self.inputs, self.explainers = [], [], []
        self.status_changed.emit()
        self._card_top("Copy")
        chars = [ch for _w, cs in copies for ch in cs]
        named = [self.store.reading_in(ch, w.hanzi, w.pinyin) for w, cs in copies for ch in cs]
        lay = self._page(margins=(44, 36, 44, 36), max_width=NARROW if len(chars) == 1 else READING_GROUP)
        lay.addStretch(2)
        row = QHBoxLayout()
        row.setSpacing(36)
        row.addStretch(1)
        for ch, (reading, meanings) in zip(chars, named):
            cell, cl = t.pane(spacing=6)
            cl.addWidget(label(hanzi_html(ch, reading), 96 if len(chars) == 1 else 64,
                               family=self.hanzi_font, align=Qt.AlignCenter))
            cl.addWidget(label(pinyin_html(reading), 18, align=Qt.AlignCenter))
            cl.addWidget(label(html.escape("; ".join(meanings[:2])), 13, MUTED, align=Qt.AlignCenter))
            ch_strokes = self.store.strokes(ch)
            if ch_strokes is not None:
                anim = StrokeAnimation(ch_strokes, size=88 if len(chars) == 1 else 72)
                self._centred(cl, anim)
                self._centred(cl, self._link("▶ Strokes", anim.replay))
            info = self.store.char(ch)
            parts, origin = self._parts_html(info, size=20) if info else ("", "")
            if parts or origin:
                cl.addSpacing(10)
            for line in (parts.replace("&nbsp;&nbsp;+&nbsp;&nbsp;", "<br>"), origin):
                if line:
                    cl.addWidget(label(line, 11.5, align=Qt.AlignCenter))
            row.addWidget(cell)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(3)
        self.audio_refs = [
            ("word", wid) for ch, (reading, _m) in zip(chars, named)
            if (wid := self.store.word_of(ch, reading))
        ]
        if not self.quiet and self.settings.play_writing_tests:
            self.speech.play_all(self.audio_refs)
        copied = [self.store.strokes(ch) for ch in chars]
        boxes = [c for c in copied for _ in range(2)]
        given = [set(range(len(c.medians))) if k % 2 == 0 else set() for k, c in enumerate(boxes)]
        freehand = [k % 2 == 1 for k in range(len(boxes))]
        self.pad.start(
            boxes, [2] * len(chars), given, font=self.pad_font,
            labels=[self._copy_label(r, m) for r, m in named], whole=freehand, copy=True,
            short_labels=[self._copy_label(r, m, short=True) for r, m in named],
        )
        if not self.quiet:
            self.pad.show_on(self._pen_display())
        self.shown_at = time.monotonic()
        self.primary = self._leave_copy
        self.copy_button = self._check_button(self._leave_copy, text="Done  ⏎", track=False)
        self._set_footer([self.copy_button])

    def _leave_copy(self) -> None:
        if self._check_paused():
            return
        if self.pad is not None and self.pad.judge(drawn_only=True):
            self._copy_judged()
            return
        self.render()

    def _copy_judged(self) -> None:
        if self.copying and self.copy_button is not None:
            self.copy_button.setText("Next  ⏎")
            self._unlock_check()
