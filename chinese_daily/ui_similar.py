"""Similar-word and look-alike character introduction and gap-fill comparison tests for LessonWindow."""

from __future__ import annotations

import html
import math
import re
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QWidget

from . import meaning as mn
from . import theme as t
from .drawing import LABEL_PT as PAD_LABEL_PT, PIECE_GAP, READING_PT as PAD_READING_PT
from .markup import (
    AGAIN,
    NOT_AGAIN,
    WIDE,
    Gap,
    hanzi_html,
    numbered_html,
    pinyin_html,
    score_mark,
    shapes_name,
    when,
)
from .memory import right
from .session import Attempt, Step
from .store import Example, SimilarGroup, Word, join_pinyin
from .theme import ACCENT, INK, MUTED, label
from .widgets import mixed_font


class SimilarMixin:
    """Similar-word and look-alike intros, gap-fill comparison tests, and results."""

    def _sentence_html(self, ex: Example, fill: str | None, colour: str) -> tuple[str, str]:
        before, fits, after = ex.parts()
        p_before, p_fits, p_after = ex.pinyin_parts()
        if fill is None:
            gap = f"<span style='color:{colour}'>＿＿</span>"
            return html.escape(before) + gap + html.escape(after), pinyin_html(p_before) + gap + pinyin_html(p_after)
        w = self.store.word(fill)
        reading = p_fits[fits.index(w.hanzi)] if w.hanzi in fits and len(p_fits) == len(fits) else w.pinyin
        zh = f"<span style='color:{colour}'><b><u>{html.escape(w.hanzi)}</u></b></span>"
        pin = f"<b><u>{pinyin_html(reading)}</u></b>"
        p_before = join_pinyin(p_before, reading)[: -len(reading) or None]
        return html.escape(before) + zh + html.escape(after), pinyin_html(p_before) + pin + pinyin_html(p_after)

    def _clip(self, gap: Gap, word_id: str) -> tuple[str, str]:
        if gap.example.word:
            return "word", gap.example.word
        return "example", gap.example.clip(self.store.word(word_id).hanzi)

    def _uses_box(self, group: SimilarGroup, ids: list[str]) -> QFrame:
        box, bl = t.frame("tint", margins=(16, 12, 16, 14), spacing=8)
        for wid in ids:
            w = self.store.word(wid)
            bl.addWidget(label(
                f"<span style='font-family:\"{self.hanzi_font}\";font-size:17pt'>{hanzi_html(w.hanzi, w.pinyin)}</span>"
                f"&nbsp;&nbsp;<b>{pinyin_html(w.pinyin)}</b>&nbsp;&nbsp;{html.escape(group.uses[wid])}", 11.5,
            ))
        return box

    def render_similar(self, step: Step) -> None:
        group = self.store.similar_group(step.ref)
        if group.kind == "shape":
            self.render_lookalikes(group)
            return
        taught = self.store.taught(group.id)
        words = [self.store.word(wid) for wid in self.store.similar_words(group.id)]
        self._card_top("Similar words")
        lay = self._page(max_width=WIDE, bare=True)
        lay.addWidget(label("&nbsp;&nbsp;·&nbsp;&nbsp;".join(hanzi_html(w.hanzi, w.pinyin) for w in words), 44,
                            family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addWidget(label(html.escape(group.shared), 13, MUTED, align=Qt.AlignCenter))
        lay.addSpacing(10)
        notes = [note for w in words for note in self.store.tone_notes(w)]
        said = {ch: r for w in words for ch, r in self._said(w).items()}
        shared = (
            [ch for ch in dict.fromkeys(words[0].hanzi) if all(ch in w.hanzi for w in words)]
            if len(words) > 1 else []
        )
        if shared:
            lay.addWidget(
                self._chars_box(shared, notes, "Shared character" if len(shared) == 1 else "Shared characters", said),
                0, Qt.AlignHCenter,
            )
            lay.addSpacing(6)
        cards = []
        for w in words:
            card, cl = t.frame("card", margins=(22, 18, 22, 20), spacing=8)
            head = QHBoxLayout()
            head.setSpacing(16)
            head.addWidget(label(hanzi_html(w.hanzi, w.pinyin), 40, family=self.hanzi_font, wrap=False), 0, Qt.AlignTop)
            head.addWidget(label(
                f"<b>{pinyin_html(w.pinyin)}</b>&nbsp;&nbsp;{numbered_html(w.pinyin)}<br>"
                f"{html.escape('; '.join(w.meanings[:2]))}", 14
            ), 1, Qt.AlignVCenter)
            cl.addLayout(head)
            chips = QHBoxLayout()
            chips.setSpacing(8)
            chips.addWidget(self._audio_button("word", w.id, shortcut=False))
            if taught and w.id not in taught:
                chips.addWidget(t.chip("new"))
            chips.addStretch(1)
            cl.addLayout(chips)
            cl.addWidget(label(html.escape(group.uses[w.id]), 12.5))
            example = next((ex for ex in group.examples if w.hanzi in ex.parts()[1]), None)
            if example:
                box, bl = t.frame("tint", margins=(16, 12, 16, 14), spacing=2)
                zh, pin = self._sentence_html(example, w.id, INK)
                bl.addWidget(label(zh, 18, family=self.hanzi_font))
                bl.addWidget(label(pin, 11))
                bl.addWidget(label(html.escape(example.en), 11.5, MUTED))
                cl.addWidget(box)
            own = [ch for ch in dict.fromkeys(w.hanzi) if ch not in shared]
            if own:
                cl.addSpacing(4)
                title = ("Other character" if shared else "Character") + ("s" if len(own) > 1 else "")
                cl.addWidget(self._chars_box(own, notes, title, self._said(w), tint=False))
            cl.addStretch(1)
            cards.append(card)
        lay.addWidget(t.Columns(cards, min_width=340, most=3, spacing=(16, 16)))
        lay.addStretch(1)
        self.audio_refs = [("word", w.id) for w in words]
        self.primary = self._finish_similar
        self._set_footer([self._button("Got it  ⏎", self._finish_similar, primary=True)])

    def _chars_box(self, chars: list[str], notes: list[tuple[str, str]], title: str, said: dict[str, str],
                   tint: bool = True) -> QWidget:
        box, bl = t.frame("tint", margins=(18, 12, 18, 14), spacing=10) if tint else t.pane(spacing=10)
        bl.addWidget(t.section(title))
        for i, ch in enumerate(chars):
            if i:
                bl.addWidget(t.rule())
            bl.addLayout(self._char_row(ch, [n for c, n in notes if c == ch], said.get(ch)))
        if tint:
            box.setMaximumWidth(720)
        return box

    def _finish_similar(self) -> None:
        self.session.finish_similar()
        self.render()

    def _marked_in(self, hanzi: str, ch: str, colour: str = INK) -> str:
        return "".join(
            f"<span style='color:{colour}'><b><u>{html.escape(c)}</u></b></span>" if c == ch else html.escape(c)
            for c in hanzi
        )

    def _shape_words(self, c: Word, most: int = 4) -> list[Word]:
        learned = [self.store.word(m.word_id) for m in self.store.all_memory() if m.learned]
        return sorted((w for w in learned if self.store.has_char(w, c.id)), key=lambda w: w.id)[:most]

    def render_lookalikes(self, group: SimilarGroup) -> None:
        taught = self.store.taught(group.id)
        chars = [self.store.word(wid) for wid in self.store.similar_words(group.id)]
        self._card_top(shapes_name(group).capitalize())
        lay = self._page(max_width=WIDE, bare=True)
        lay.addWidget(label("&nbsp;&nbsp;&nbsp;".join(html.escape(c.hanzi) for c in chars), 72,
                            family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addSpacing(10)
        cards = []
        said: list[tuple[str, str]] = []
        for c in chars:
            card, cl = t.frame("card", margins=(22, 18, 22, 20), spacing=8)
            head = QHBoxLayout()
            head.setSpacing(16)
            head.addWidget(label(html.escape(c.hanzi), 56, family=self.hanzi_font, wrap=False), 0, Qt.AlignTop)
            head.addWidget(label(f"<b>{pinyin_html(c.pinyin)}</b><br>{html.escape('; '.join(c.meanings))}", 14),
                           1, Qt.AlignVCenter)
            cl.addLayout(head)
            words = self._shape_words(c)
            new = bool(taught) and c.id not in taught
            if words or new:
                chips = QHBoxLayout()
                chips.setSpacing(8)
                if words:
                    chips.addWidget(self._listen_all([("word", w.id) for w in words]))
                    said += [("word", w.id) for w in words]
                if new:
                    chips.addWidget(t.chip("new"))
                chips.addStretch(1)
                cl.addLayout(chips)
            if group.uses.get(c.id):
                cl.addWidget(label(self._note_html(group.uses[c.id]), 12.5))
            info = self.store.char(c.hanzi)
            if info:
                parts_line, hint_line = self._parts_html(info)
                if parts_line:
                    cl.addWidget(label(f"<span style='color:{MUTED}'>= </span>{parts_line}", 11.5))
                if hint_line:
                    cl.addWidget(label(hint_line, 11))
            for w in words:
                cl.addWidget(label(
                    f"<span style='font-family:\"{self.hanzi_font}\";font-size:20pt'>"
                    f"{self._marked_in(w.hanzi, c.hanzi)}</span>&nbsp;&nbsp;{pinyin_html(w.pinyin)}"
                    f"&nbsp;&nbsp;<span style='color:{MUTED}'>{html.escape(w.meanings[0] if w.meanings else '')}</span>",
                    12,
                ))
            cl.addStretch(1)
            cards.append(card)
        lay.addWidget(t.Columns(cards, min_width=300, most=4, spacing=(16, 16)))
        lay.addStretch(1)
        self.audio_refs = list(dict.fromkeys(said))
        if not self.quiet:
            self.speech.prefetch(self.audio_refs)
        self.primary = self._finish_similar
        self._set_footer([self._button("Got it  ⏎", self._finish_similar, primary=True)])

    def _shapes_box(self, chars: list[Word], uses: dict[str, str] | None = None) -> QFrame:
        box, bl = t.frame("tint", margins=(16, 12, 16, 14), spacing=8)
        for c in chars:
            bl.addWidget(label(
                f"<span style='font-family:\"{self.hanzi_font}\";font-size:22pt'>{html.escape(c.hanzi)}</span>"
                f"&nbsp;&nbsp;{pinyin_html(c.pinyin)}&nbsp;&nbsp;"
                f"<span style='color:{MUTED}'>{html.escape('; '.join(c.meanings))}</span>", 12,
            ))
            if uses and uses.get(c.id):
                bl.addWidget(label(self._note_html(uses[c.id]), 11.5))
        return box

    def _note_html(self, text: str) -> str:
        return re.sub(
            r"([\u3400-\u9fff]+)",
            lambda m: f"<span style='font-family:\"{self.hanzi_font}\"'>{m.group(1)}</span>",
            html.escape(text),
        )

    def render_similar_test(self, step: Step) -> None:
        self.direction = "similar"
        self.tested = []
        self.inputs = []
        self.shown_at = time.monotonic()
        self.warned = False
        self.choices = [self.store.word(wid) for wid in self.store.similar_words(step.ref)]
        self.gaps = [Gap(ex, fits) for ex, fits in self.session.gaps(step.ref)]
        group = self.store.similar_group(step.ref)
        shapes = group.kind == "shape"
        self.gaps_written = self.store.mixed_up(group) and self._show_gap_pad()
        if not self.gaps_written:
            self._hide_pad()
        if not self.quiet:
            self.speech.prefetch([self._clip(gap, wid) for gap in self.gaps for wid in gap.fits])
        self._card_top(
            ("First comparison" if step.first_test else "Comparison")
            + (f"  ·  {shapes_name(group)}" if shapes else "")
        )
        lay = self._page(margins=(44, 32, 44, 32))
        lay.addStretch(1)
        self.gap_views = []
        for i, gap in enumerate(self.gaps):
            box, bl = t.frame("tint", margins=(20, 14, 20, 16), spacing=4)
            bl.addWidget(label(html.escape(gap.example.en), 12, MUTED))
            zh = label("", 22, family=self.hanzi_font)
            pin = label("", 11.5)
            bl.addWidget(zh)
            bl.addWidget(pin)
            buttons = []
            if self.gaps_written:
                lay.addWidget(box)
                self.gap_views.append((zh, pin, buttons))
                continue
            bl.addSpacing(4)
            row = QHBoxLayout()
            row.setSpacing(8)
            for n, w in enumerate(self.choices, 1):
                b = QPushButton(f"{n}   {w.hanzi}" if shapes else f"{n}   {w.hanzi}  {w.pinyin}")
                b.setObjectName("choice")
                b.setCheckable(True)
                b.setFocusPolicy(Qt.NoFocus)
                b.setCursor(Qt.PointingHandCursor)
                b.setFont(mixed_font(13, self.hanzi_font))
                b.clicked.connect(lambda _checked=False, i=i, wid=w.id: self._pick(i, wid))
                row.addWidget(b)
                buttons.append(b)
            row.addStretch(1)
            bl.addLayout(row)
            lay.addWidget(box)
            self.gap_views.append((zh, pin, buttons))
        lay.addStretch(2)
        self._show_gaps()
        self.primary = self._enter_on_gaps
        self._set_footer([self._check_button()])

    def _show_gaps(self) -> None:
        current = None if self.gaps_written else next((i for i, g in enumerate(self.gaps) if g.picked is None), None)
        for i, (gap, (zh, pin, buttons)) in enumerate(zip(self.gaps, self.gap_views)):
            colour = ACCENT if i == current else INK if gap.picked else MUTED
            text, reading = self._sentence_html(gap.example, gap.picked, colour)
            zh.setText(text)
            pin.setText(reading)
            for w, b in zip(self.choices, buttons):
                b.setChecked(w.id == gap.picked)

    def _pick(self, i: int, word_id: str) -> None:
        if not self.gaps_checked and not self.gaps_written and i < len(self.gaps):
            self.gaps[i].picked = word_id
            self._unwarn()
            self._unlock_check()
            self._show_gaps()

    def _undo_gap(self) -> None:
        """Undo the last picked gap on a choice-based comparison test (Backspace / Ctrl+Z)."""
        if self.gaps_checked or self.gaps_written:
            return
        last = next((i for i in range(len(self.gaps) - 1, -1, -1) if self.gaps[i].picked is not None), None)
        if last is not None:
            self.gaps[last].picked = None
            self._unwarn()
            self._show_gaps()

    def _pick_gap_key(self, n: int) -> None:
        """Number key on a similar-word comparison test: fill the next empty gap."""
        if (
            self.page != "lesson" or self.direction != "similar" or self.gaps_checked or self.gaps_written
            or n < 1 or n > len(self.choices)
        ):
            return
        empty = next((i for i, g in enumerate(self.gaps) if g.picked is None), None)
        if empty is not None:
            self._pick(empty, self.choices[n - 1].id)

    def _show_gap_pad(self) -> bool:
        pad = self._pad()
        hanzi = [self.store.word(gap.fits[0]).hanzi for gap in self.gaps]
        chars = [self.store.strokes(h) if len(h) == 1 else None for h in hanzi]
        if pad is None or not chars or not all(chars):
            return False
        pad.start(
            chars, [1] * len(chars), font=self.pad_font,
            labels=[self._gap_label(g) for g in self.gaps],
            short_labels=[self._gap_label(g, short=True) for g in self.gaps],
            whole=[self._drawn_whole(c.ch) for c in chars],
        )
        if not self.quiet:
            pad.show_on(self._pen_display())
        return True

    def _gap_label(self, gap: Gap, short: bool = False) -> str:
        before, _fits, after = gap.example.parts()
        pieces = [
            f"<span style='font-family:\"{self.hanzi_font}\";font-size:{PAD_READING_PT}pt'>"
            f"{html.escape(before)}＿＿{html.escape(after)}</span>"
        ]
        meaning = "; ".join(mn.split_meaning(gap.example.en)[:1]) if short else gap.example.en
        if meaning:
            pieces.append(f"<span style='font-size:{PAD_LABEL_PT}pt'>{html.escape(meaning)}</span>")
        return PIECE_GAP.join(pieces)

    def _judge_gaps(self) -> None:
        for gap, d, box in zip(self.gaps, self.pad.results(), self.pad.boxes):
            gap.drawing = d
            gap.read_as = box.reading.read_as if box.reading is not None and box.reading.misread else ""
            gap.picked = gap.fits[0] if right(d.score, True) else None
        self.pad.show_answer()

    def _enter_on_gaps(self) -> None:
        self._check_by_hand()

    def _gaps_score(self) -> float:
        return sum(g.right for g in self.gaps) / len(self.gaps) if self.gaps else 0.0

    def _check_gaps(self) -> None:
        self.gaps_checked = True
        self.gap_ms = int((time.monotonic() - self.shown_at) * 1000)
        if self.gaps_written and self.pad is not None:
            self._judge_gaps()
        clips = self._render_gap_results()
        if not self.quiet and self.settings.play_answers:
            self.speech.play_all(clips)

    def _accept_gap_writing(self) -> None:
        """Accept failed pad-written gaps on a comparison result page (shortcut A)."""
        if not (self.gaps_checked and self.gaps_written and any(not g.right for g in self.gaps)):
            return
        for g in self.gaps:
            if not g.right:
                g.accepted = True
                g.picked = g.fits[0]
        self._render_gap_results()

    def _render_gap_results(self) -> list[tuple[str, str]]:
        step = self.session.group()[0]
        group = self.store.similar_group(step.ref)
        score = self._gaps_score()
        outcome = self.session.preview(step, score)
        lay = self._page(margins=(44, 32, 44, 32))
        clips = []
        for gap in self.gaps:
            box, bl = t.frame("tint", margins=(20, 14, 20, 16), spacing=3)
            shown = gap.picked if gap.right else gap.fits[0]
            zh, pin = self._sentence_html(gap.example, shown, INK)
            clips.append(self._clip(gap, shown))
            row = QHBoxLayout()
            row.setSpacing(12)
            row.addWidget(label("✓" if gap.right else "✗", 16, INK, bold=True, wrap=False), 0, Qt.AlignVCenter)
            row.addWidget(label(zh, 20, family=self.hanzi_font), 1)
            row.addWidget(self._audio_button(*clips[-1], shortcut=False), 0, Qt.AlignVCenter)
            bl.addLayout(row)
            bl.addWidget(label(pin, 11))
            bl.addWidget(label(html.escape(gap.example.en), 11.5, MUTED))
            if gap.accepted:
                bl.addWidget(label(f"<span style='color:{MUTED}'>Writing accepted</span>", 11))
            elif not gap.right and gap.drawing is not None:
                d = gap.drawing
                name, answer = (
                    ("Read as", self._char_brief_html(gap.read_as))
                    if gap.read_as else
                    ("Writing", f"{score_mark(d.score, True)}&nbsp;{math.floor(100 * d.score + 1e-9)}%")
                )
                bl.addWidget(label(f"<span style='color:{MUTED}'>{name}</span>&nbsp;&nbsp;{answer}", 11.5))
            elif not gap.right:
                picked = self.store.word(gap.picked) if gap.picked else None
                answer = (
                    f"<span style='font-family:\"{self.hanzi_font}\"'>{html.escape(picked.hanzi)}</span> "
                    f"{pinyin_html(picked.pinyin)}" if picked else "—"
                )
                bl.addWidget(label(f"<span style='color:{MUTED}'>Your answer</span>&nbsp;&nbsp;{answer}", 11.5))
            lay.addWidget(box)
        lay.addSpacing(4)
        lay.addWidget(label(
            f"<span style='color:{MUTED}'>Score</span>&nbsp;&nbsp;"
            f"<b>{score_mark(score)}&nbsp;{math.floor(100 * score + 1e-9)}%</b>", 12.5,
        ))
        nxt = f"Next comparison: {when(outcome.next_test, self.session.day)}" if outcome.passed else (
            AGAIN if outcome.returns else NOT_AGAIN
        )
        lay.addWidget(label(html.escape(nxt), 10.5, INK if outcome.passed else MUTED))
        lay.addSpacing(8)
        if group.kind == "shape":
            lay.addWidget(t.section(f"{shapes_name(group).capitalize()}: {' '.join(c.hanzi for c in self.choices)}"))
            lay.addWidget(self._shapes_box(self.choices, group.uses))
        else:
            lay.addWidget(t.section(f"Similar words: {group.shared}"))
            lay.addWidget(self._uses_box(group, [w.id for w in self.choices]))
        lay.addStretch(1)
        self.audio_refs = clips
        self.primary = self._next_gaps
        buttons = []
        if self.gaps_written and any(not g.right for g in self.gaps):
            buttons.append(self._button("Accept my writing  ·  A", self._accept_gap_writing))
        buttons.append(self._button("Next  ⏎", self._next_gaps, primary=True))
        self._set_footer(buttons)
        return clips

    def _next_gaps(self) -> None:
        if not self.gaps_checked:
            return
        picks = " ".join(self.store.word(g.picked).hanzi if g.picked else g.read_as or "—" for g in self.gaps)
        score = self._gaps_score()
        self.session.answer_group([Attempt(score, meaning=picks, meaning_ok=right(score),
                                           duration_ms=self.gap_ms, direction="similar")])
        self.render()
