"""Word details, etymology, new-word intro, word list, and single-word page for LessonWindow."""

from __future__ import annotations

import html
import math
import re
import unicodedata

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

from . import glyphs
from . import meaning as mn
from . import pinyin as py
from . import theme as t
from . import tones
from .markup import (
    LIST_ORDERS,
    WIDE,
    hanzi_html,
    image_html,
    numbered_html,
    pinyin_html,
    plural,
    pos_text,
    range_text,
    when,
)
from .memory import THRESHOLD, Memory
from .session import Session, Step
from .store import CharInfo, Word
from .strokes import Character, part_strokes
from .theme import ADDED, INK, MUTED, label
from .widgets import SingleLineEdit, StrokeAnimation, column_heading, list_row, pill_button

LIST_FILTERS = (
    ("all", "All"),
    ("due", "Due"),
    ("leech", "Weak / Leeches"),
    ("hsk1", "HSK 1"),
    ("hsk2", "HSK 2"),
    ("hsk3", "HSK 3+"),
    ("poly", "Polyphones"),
    ("queued", "Queued"),
)

# Concise everyday collocations for high-frequency function and measure words.
COLLOCATIONS: dict[str, tuple[str, ...]] = {
    "着": ("看着 kànzhe · looking", "坐着 zuòzhe · sitting", "拿着 názhe · holding"),
    "过": ("去过 qùguo · have been to", "吃过 chīguo · have eaten", "看过 kànguo · have seen"),
    "就": ("就是 jiùshì · precisely", "就来 jiù lái · coming right away", "就好了 jiù hǎo le · then it's fine"),
    "个": ("一个人 yī gè rén · one person", "这个 zhège · this one", "三个小时 sān gè xiǎoshí · 3 hours"),
    "间": ("一间教室 yī jiān jiàoshì · a classroom", "房间 fángjiān · room", "时间 shíjiān · time"),
    "次": ("一次 yī cì · once", "下次 xià cì · next time", "第一次 dì-yī cì · first time"),
}


class WordsMixin:
    """Word breakdown panes, etymology helpers, intro step, word list, and word detail view."""

    # ------------------------------------------------------------ etymology & parts
    def _explained_parts(self, char: Character, size: float, drawn: set[int] | None = None) -> list[str]:
        info = self.store.char(char.ch)
        note = self.store.part_note(char.ch)
        if info is None or (note and note.whole):
            return []
        unnamed = {k for k, p in enumerate(char.parts) if p is None}
        out = []
        for k, part in enumerate(char.components):
            if part == "？":
                if note and note.part and unnamed and (drawn is None or unnamed <= drawn):
                    out.append(self._unnamed_html(char, unnamed, note.part, size))
                    unnamed = set()
                continue
            strokes = part_strokes(char, k)
            if len(part) == 1 and strokes and (drawn is None or strokes <= drawn) and self._part_meaning(info, part):
                out.append(self._part_html(info, part, size))
        return out

    def _unnamed_html(self, char: Character, strokes: set[int], text: str, size: float) -> str:
        return f"{self._strokes_image(char.ch, strokes, size)} {html.escape(text)}"

    def _strokes_image(self, ch: str, strokes: set[int], size: float) -> str:
        _, outlines = glyphs.in_font(self.store.strokes(ch), self.hanzi_font)
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        for k in sorted(strokes):
            if k < len(outlines):
                path.addPath(outlines[k])
        box = path.boundingRect()
        height = size * self.logicalDpiY() / 72
        scale = height / glyphs.EM
        width = math.ceil(box.width() * scale) + 2
        sharp = 2
        img = QImage(width * sharp, math.ceil(height) * sharp, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(sharp * scale, sharp * scale)
        p.translate(1 / scale - box.left(), 0)
        p.fillPath(path, QColor(INK))
        p.end()
        return image_html(img, width, math.ceil(height), " align='middle'")

    def _word_details(self, lay: QVBoxLayout, w: Word, show_example: bool = True, shortcut: bool = True) -> None:
        lay.addWidget(label(hanzi_html(w.hanzi, w.pinyin), 72, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addWidget(label(pinyin_html(w.pinyin), 24, align=Qt.AlignCenter))
        numbered = numbered_html(w.pinyin)
        if numbered:
            lay.addWidget(label(numbered, 12.5, align=Qt.AlignCenter))
        self._centred(lay, self._audio_button("word", w.id, shortcut), *self._chips(w))
        lay.addSpacing(8)
        lay.addWidget(t.Columns(self._word_panes(w, show_example, family=True), min_width=420, most=2, spacing=(36, 18)))

    def _chips(self, w: Word, after: tuple[str, Memory | None] | None = None) -> list:
        chips = [t.chip(self._level_text(w))]
        if w.pos:
            chips.append(t.chip(html.escape(pos_text(w.pos))))
        day = self.store.study_day()

        def score(direction: str) -> tuple[Memory | None, str]:
            mem, days = self.store.memory(w.id, direction), self.store.tested_days(w.id, direction)
            if after is not None and after[0] == direction and after[1] is not None:
                mem = after[1]
                days += 0 if self.store.tries(w.id, day, direction) else 1
            return mem, range_text(*mem.bounds(day, days)) if mem is not None else ""

        mem, text = score("read")
        if mem and mem.learned:
            chips.append(t.chip(f"reading {text}"))
            for direction, name in (("write", "writing"), ("speak", "speaking")):
                mem, text = score(direction)
                if mem and mem.learned:
                    chips.append(t.chip(f"{name} {text}"))
        return chips

    def _word_panes(self, w: Word, show_example: bool = True, fold: bool = False,
                    family: bool = False, extra_right: tuple[str, QWidget] | None = None) -> list[QWidget]:
        left, ll = t.pane()
        ll.addWidget(t.section("Meaning"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        core_idx = 0
        for i, m in enumerate(w.meanings):
            is_opt = i < len(w.optional) and w.optional[i]
            if is_opt:
                marker = "+"
            else:
                core_idx += 1
                marker = str(core_idx)
            num = label(marker, 11, MUTED, align=Qt.AlignRight | Qt.AlignTop, wrap=False)
            num.setFixedWidth(18)
            grid.addWidget(num, i, 0, Qt.AlignTop)
            text = html.escape(m)
            if is_opt:
                text = f"<span style='color:{MUTED};font-size:9.5pt'>also</span>&nbsp;&nbsp;{text}"
            example = w.examples[i] if i < len(w.examples) else None
            if example:
                zh, en = example
                text += (
                    f"&nbsp;&nbsp;&nbsp;<span style='font-family:\"{self.hanzi_font}\"'>{html.escape(zh)}</span>"
                    f"&nbsp; <span style='color:{MUTED}'>{html.escape(en)}</span>"
                )
            grid.addWidget(label(text, 12.5), i, 1)
        for offset, m in enumerate(w.added):
            row_idx = len(w.meanings) + offset
            core_idx += 1
            num = label(str(core_idx), 11, ADDED, align=Qt.AlignRight | Qt.AlignTop, wrap=False)
            num.setFixedWidth(18)
            grid.addWidget(num, row_idx, 0, Qt.AlignTop)
            if self.page == "word":
                m_row = QHBoxLayout()
                m_row.setContentsMargins(0, 0, 0, 0)
                m_row.setSpacing(8)
                m_row.addWidget(label(html.escape(m), 12.5, ADDED), 1)
                rm = self._link("×", lambda _=False, wid=w.id, txt=m: self._remove_added_meaning(wid, txt))
                rm.setToolTip("Remove added meaning")
                m_row.addWidget(rm, 0, Qt.AlignTop)
                holder = QWidget()
                holder.setLayout(m_row)
                grid.addWidget(holder, row_idx, 1)
            else:
                grid.addWidget(label(html.escape(m), 12.5, ADDED), row_idx, 1)
        grid.setColumnStretch(1, 1)
        ll.addLayout(grid)
        alike = [self.store.word(o) for o in self.store.same_written(w.id)] if family else []
        if alike:
            ll.addSpacing(8)
            ll.addWidget(t.section("Written the same way"))
            for o in alike:
                told = " · ".join(html.escape(x) for x in (pos_text(o.pos), o.meanings[0] if o.meanings else "") if x)
                if self.page == "word":
                    row_w = QHBoxLayout()
                    row_w.setSpacing(10)
                    lnk = self._link(o.hanzi, lambda _=False, oid=o.id: self.render_word(oid, _jump=True))
                    lnk.setFont(t.font(15, family=self.hanzi_font))
                    row_w.addWidget(lnk, 0, Qt.AlignVCenter)
                    row_w.addWidget(label(f"<span style='color:{MUTED}'>{pinyin_html(o.pinyin)}&nbsp;{told}</span>", 11.5), 1)
                    ll.addLayout(row_w)
                else:
                    ll.addWidget(label(
                        f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt'>{hanzi_html(o.hanzi, o.pinyin)}</span>"
                        f"&nbsp;&nbsp;<span style='color:{MUTED}'>{pinyin_html(o.pinyin)}&nbsp;{told}</span>", 11.5
                    ))
        fams = self.store.families(w) if family else []
        if fams:
            ll.addSpacing(8)
            ll.addWidget(t.section("Its characters in your words"))
            rows = QGridLayout()
            rows.setHorizontalSpacing(14)
            rows.setVerticalSpacing(6)
            for i, (ch, words) in enumerate(fams):
                if self.page == "word":
                    flow_holder = QWidget()
                    fl = t.Flow(10)
                    flow_holder.setLayout(fl)
                    for o in words:
                        btn = pill_button(
                            f"{o.hanzi}  {o.pinyin}",
                            lambda oid=o.id: self.render_word(oid, _jump=True),
                            hanzi_font=self.hanzi_font,
                        )
                        btn.setToolTip(o.meanings[0] if o.meanings else "")
                        fl.addWidget(btn)
                    rows.addWidget(label(html.escape(ch), 22, family=self.hanzi_font, wrap=False), i, 0, Qt.AlignTop)
                    rows.addWidget(flow_holder, i, 1)
                else:
                    shown = "&nbsp;&nbsp;&nbsp; ".join(
                        f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt'>{hanzi_html(o.hanzi, o.pinyin)}</span>"
                        f"&nbsp;&nbsp;<span style='color:{MUTED}'>{pinyin_html(o.pinyin)}&nbsp;{html.escape(o.meanings[0] if o.meanings else '')}</span>"
                        for o in words
                    )
                    big, line = t.on_baseline([label(html.escape(ch), 22, family=self.hanzi_font, wrap=False),
                                               label(shown, 11.5)])
                    rows.addWidget(big, i, 0, Qt.AlignTop)
                    rows.addWidget(line, i, 1)
            rows.setColumnStretch(1, 1)
            ll.addLayout(rows)
        for group, ids in self.store.similar_to(w.id):
            ll.addSpacing(8)
            if fold:
                ll.addWidget(t.Fold(f"Similar words: {group.shared}", self._uses_box(group, ids), auto=True))
            else:
                ll.addWidget(t.section(f"Similar words: {group.shared}"))
                ll.addWidget(self._uses_box(group, ids))
        if w.hanzi in COLLOCATIONS:
            ll.addSpacing(8)
            ll.addWidget(t.section("Common phrases"))
            cbox, cbl = t.frame("tint", margins=(16, 10, 16, 10), spacing=4)
            cbl.addWidget(label(
                "&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;".join(
                    f"<span style='font-family:\"{self.hanzi_font}\";font-size:14pt'>{html.escape(c.split(' ')[0])}</span>"
                    f"&nbsp;<span style='color:{MUTED}'>{html.escape(' '.join(c.split(' ')[1:]))}</span>"
                    for c in COLLOCATIONS[w.hanzi]
                ), 11,
            ))
            ll.addWidget(cbox)
        if show_example:
            ex = self.store.example_sentence(w.id)
            if ex:
                ll.addSpacing(8)
                ll.addWidget(t.section("Example"))
                box, bl = t.frame("tint", margins=(18, 12, 18, 14), spacing=3)
                ex_head = QHBoxLayout()
                ex_head.setSpacing(10)
                ex_head.addWidget(label(html.escape(ex.zh), 19, family=self.hanzi_font, selectable=True), 1)
                ex_head.addWidget(self._audio_button("sentence", ex.id, shortcut=False), 0, Qt.AlignVCenter)
                bl.addLayout(ex_head)
                bl.addWidget(label(pinyin_html(ex.pinyin), 11))
                bl.addWidget(label(html.escape(ex.en), 11.5, MUTED))
                ll.addWidget(box)
                self.speech.request("sentence", ex.id)
        panes: list[QWidget] = [left]

        chars = list(dict.fromkeys(w.hanzi))
        slang = self.store.slang(w.id)
        if chars or slang:
            right_pane, rl = t.pane()
            title = "Etymology and slang" if slang else "Etymology"
            if not fold:
                rl.addWidget(t.section(title))
            panel, pl = t.frame("tint", margins=(16, 12, 18, 14), spacing=10)
            notes = self.store.tone_notes(w)
            said = self._said(w)
            for i, ch in enumerate(chars):
                if i:
                    pl.addWidget(t.rule())
                pl.addLayout(self._char_row(ch, [n for c, n in notes if c == ch], said.get(ch), w.id))
            if slang:
                pl.addWidget(t.rule())
                for item in slang:
                    pl.addWidget(label(self._slang_html(item), 11.5))
            rl.addWidget(t.Fold(title, panel, auto=True) if fold else panel)
            if extra_right is not None:
                extra_title, extra_box = extra_right
                rl.addSpacing(8)
                rl.addWidget(t.section(extra_title))
                rl.addWidget(extra_box)
            if not fold:
                mem_box = self._memory_schedule_box(w)
                if mem_box is not None:
                    rl.addSpacing(8)
                    rl.addWidget(t.section("Memory & schedule"))
                    rl.addWidget(mem_box)
            panes.append(right_pane)
        elif extra_right is not None:
            right_pane, rl = t.pane()
            extra_title, extra_box = extra_right
            rl.addWidget(t.section(extra_title))
            rl.addWidget(extra_box)
            panes.append(right_pane)
        return panes

    def _memory_schedule_box(self, w: Word) -> QWidget | None:
        """Compact desktop summary of Reading, Writing, and Speaking memory state for `w`."""
        day = self.store.study_day()
        rows = []
        for direction, name in (("read", "Reading"), ("write", "Writing"), ("speak", "Speaking")):
            mem = self.store.memory(w.id, direction)
            if mem is None or not mem.learned:
                continue
            days = self.store.tested_days(w.id, direction)
            lo, hi = mem.bounds(day, days)
            strength = range_text(lo, hi)
            hl = f"{mem.half_life:.1f}d" if mem.half_life < 10 else f"{round(mem.half_life)}d"
            nxt = mem.next_test()
            due_str = when(nxt, day) if nxt is not None else "—"
            days_str = f"{mem.days:.1f}" if mem.days % 1 else f"{int(mem.days)}"
            rows.append((name, strength, f"half-life {hl} · {days_str}d passed · next {due_str}"))
        if not rows:
            return None
        box, bl = t.frame("tint", margins=(16, 10, 16, 10), spacing=4)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)
        for i, (name, strength, meta) in enumerate(rows):
            grid.addWidget(label(name, 10, MUTED, bold=True, wrap=False), i, 0, Qt.AlignVCenter)
            grid.addWidget(label(f"<b>{html.escape(strength)}</b>", 10.5, INK, wrap=False), i, 1, Qt.AlignVCenter)
            grid.addWidget(label(html.escape(meta), 9.5, MUTED), i, 2, Qt.AlignVCenter)
        grid.setColumnStretch(2, 1)
        bl.addLayout(grid)
        return box

    def _level_text(self, w: Word) -> str:
        if not w.level:
            return "Character"
        return f"HSK {w.level if w.level < 7 else '7–9'}"

    def _slang_html(self, s) -> str:
        colour = INK if s.register == "rude" else MUTED
        return (
            f"<span style='font-family:\"{self.hanzi_font}\";font-size:16pt'>{html.escape(s.expr)}</span>"
            f"&nbsp;&nbsp;{pinyin_html(s.pinyin)}&nbsp;&nbsp;"
            f"<span style='color:{colour};font-size:9pt'><b>{html.escape(s.register.upper())}</b></span>"
            f"<br>{html.escape(s.meaning)}"
        )

    def _said(self, w: Word) -> dict[str, str]:
        out: dict[str, str] = {}
        for ch, s in zip(w.hanzi, tones.syllables(w.hanzi, w.pinyin) or []):
            out.setdefault(ch, s.marked())
        return out

    def _char_row(self, ch: str, notes: list[str] = (), reading: str | None = None,
                  word: str | None = None) -> QHBoxLayout:
        info = self.store.char(ch)
        row = QHBoxLayout()
        row.setSpacing(16)
        char_strokes = self.store.strokes(ch)
        if char_strokes is not None:
            left_col = QVBoxLayout()
            left_col.setSpacing(4)
            anim = StrokeAnimation(char_strokes, size=72)
            left_col.addWidget(anim, 0, Qt.AlignHCenter)
            replay_btn = self._link("▶ Strokes", anim.replay)
            left_col.addWidget(replay_btn, 0, Qt.AlignHCenter)
            row.addLayout(left_col)
        else:
            big = label(html.escape(ch), 34, family=self.hanzi_font, wrap=False, align=Qt.AlignCenter)
            big.setFixedWidth(58)
            row.addWidget(big, 0, Qt.AlignTop)
        if info is None:
            row.addWidget(label("—", 10.5, MUTED), 1)
            return row
        readings = sorted(((r, gl) for r, gl in self.store.char_meanings(ch, first=word).items() if gl),
                          key=lambda rg: rg[0] != reading)
        if readings:
            parts = [f"<b>{pinyin_html(r)}</b>&nbsp;&nbsp;{html.escape('; '.join(gl))}" for r, gl in readings]
        else:
            definition = "; ".join(mn.plain([info.definition])) if info.definition else ""
            parts = [f"<b>{pinyin_html(self.store.char_pinyin(ch))}</b>&nbsp;&nbsp;{html.escape(definition)}"]
        comps, hint = self._parts_html(info)
        if comps:
            parts.append("= " + comps)
        if hint:
            parts.append(hint)
        text = "<br>".join(parts) + "".join(
            f"<p style='margin:6px 0 0 0'>{html.escape(n)}</p>" for n in dict.fromkeys(notes)
        )
        row.addWidget(label(text, 11), 1)
        return row

    def _char_brief_html(self, ch: str, *, muted: bool = False) -> str:
        """Render a character alongside its primary pinyin and first short meaning, if known."""
        char_html = (
            f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt;color:{MUTED if muted else INK}'>"
            f"{html.escape(ch)}</span>"
        )
        meanings = self.store.char_meanings(ch)
        pinyin = next((r for r, gl in meanings.items() if gl), "") or self.store.char_pinyin(ch)
        gloss = next((gl[0] for gl in meanings.values() if gl), "")
        if not gloss:
            info = self.store.char(ch)
            if info and info.definition:
                plain = mn.plain([info.definition])
                gloss = plain[0].split(";")[0].split(",")[0] if plain else ""
        extra = []
        if pinyin:
            extra.append(pinyin_html(pinyin))
        if gloss:
            extra.append(f"<span style='color:{MUTED}'>{html.escape(gloss)}</span>")
        return char_html + (f"&nbsp;&nbsp;{'&nbsp;'.join(extra)}" if extra else "")

    def _learned_words_with_char(self, ch: str, exclude_id: str = "", most: int = 4) -> list[Word]:
        """Up to `most` begun course words containing `ch`, excluding `exclude_id`."""
        rows = self.store.db.execute(
            "SELECT w.id, w.hanzi FROM memory m JOIN c.words w ON w.id = m.word_id "
            "WHERE w.id != ? ORDER BY w.ord",
            (exclude_id,),
        ).fetchall()
        ids = [wid for wid, hz in rows if ch in hz][:most]
        return [self.store.word(wid) for wid in ids]

    def _gloss(self, ch: str) -> str:
        ci = self.store.char(ch)
        plain = mn.plain([ci.definition]) if ci and ci.definition else []
        return plain[0].split(";")[0].split(",")[0] if plain else ""

    def _part_meaning(self, info: CharInfo, part: str) -> str:
        note = self.store.part_note(info.ch)
        return (note.meanings.get(part) if note else None) or self._gloss(part)

    def _part_html(self, info: CharInfo, part: str, size: float | None = None) -> str:
        big = f";font-size:{size}pt" if size else ""
        role = ""
        note = self.store.part_note(info.ch)
        phonetic = note.sound if note and note.sound is not None else info.phonetic
        if info.semantic and part == info.semantic:
            role = " <b>meaning</b>"
        elif phonetic and part == phonetic:
            reading = self.store.char_pinyin(part)
            sound = f" {pinyin_html(reading)}" if reading else ""
            role = f" <b>sound</b>{sound}"
        return (
            f"<span style='font-family:\"{self.hanzi_font}\"{big}'>{html.escape(part)}</span> "
            f"{html.escape(self._part_meaning(info, part))}{role}"
        )

    def _parts_html(self, info: CharInfo, hide: str = "", size: float | None = None) -> tuple[str, str]:
        note = self.store.part_note(info.ch)
        char = self.store.strokes(info.ch)
        comps = []
        if not (note and note.whole):
            unnamed = {k for k, p in enumerate(char.parts) if p is None} if char else set()
            for c in (c for c in info.decomposition if not 0x2FF0 <= ord(c) <= 0x2FFB):
                if c != "？":
                    comps.append(self._part_html(info, c, size))
                elif note and note.part and unnamed:
                    comps.append(self._unnamed_html(char, unnamed, note.part, size or 11))
                    unnamed = set()
        split = comps and (len(comps) > 1 or info.components()[:1] != [info.ch])
        hint = ""
        if note and note.origin:
            text = "".join("□" if c in hide else c for c in note.origin)
            hint = f"<span style='color:{MUTED}'><i>{html.escape(text)}</i></span>"
        elif info.etym_hint:
            kind = {"pictographic": "Picture", "ideographic": "Idea", "pictophonetic": "Meaning + sound"}.get(
                info.etym_type or "", ""
            )
            text = "".join("□" if c in hide else c for c in info.etym_hint)
            hint = f"<span style='color:{MUTED}'><i>{kind + ': ' if kind else ''}{html.escape(text)}</i></span>"
        return ("&nbsp;&nbsp;+&nbsp;&nbsp;".join(comps) if split else ""), hint

    # ------------------------------------------------------------ new word
    def render_intro(self, step: Step) -> None:
        w = self.store.word(step.ref)
        self._card_top("New word")
        lay = self._page(max_width=WIDE)
        self._word_details(lay, w)
        lay.addStretch(1)
        self.primary = self._finish_intro
        self._set_footer([self._button("Got it  ⏎", self._finish_intro, primary=True)])
        self._autoplay("play_new_words", "word", w.id)

    def _finish_intro(self) -> None:
        self.session.finish_intro()
        self.render()

    # ------------------------------------------------------------ word list
    def show_word_list(self) -> None:
        if self.page in ("home", "done"):
            self.list_scroll, self.list_search, self.list_filter = 0, "", "all"
            self.render_word_list(back=self.page)
        elif (redraw := self._round_redraw()) is not None:
            self.list_scroll, self.list_search, self.list_filter = 0, "", "all"
            self.round_page = (redraw, self.title.text(), self.count.text(), self.progress.value())
            self.render_word_list(back="round")
        elif self.page != "words" and (back := self._pronunciation_from()) is not None:
            self.list_scroll, self.list_search, self.list_filter = 0, "", "all"
            self.render_word_list(back=back)

    def _round_redraw(self):
        if self.page != "lesson" or self.session is None or self.copying or self._grading():
            return None
        if self.results is not None:
            return self._render_result
        kind = self.session.current().kind
        if kind == "test" and self.direction == "similar" and self.gaps_checked:
            return self._render_gap_results
        if kind == "tone" and self.tone is not None and self.tone.checked:
            return lambda: self._show_tone_result(play=False)
        if kind == "sentence":
            if self.revealed:
                return lambda: self._show_sentence(play=False)
            return None if self.settings.test_meaning else self.render
        if kind == "news":
            if self.revealed:
                return lambda: self._show_news(play=False)
            return None if self.settings.test_meaning else self.render
        if kind == "poem":
            if self.revealed:
                return lambda: self._show_poem(play=False)
            return self.render
        return self.render if kind in ("intro", "similar", "explain", "sound") else None

    def _back_to_round(self) -> None:
        if self.round_page is None:
            self.prepare()
            return
        redraw, title, count, progress = self.round_page
        self.round_page = None
        self.page = "lesson"
        self.title.setText(title)
        self.count.setText(count)
        self.progress.setValue(progress)
        redraw()

    def render_word_list(self, back: str | None = None) -> None:
        if back:
            self.list_back = back
        self._enter_page("words")
        self._top("Word list", "", progress=None if self.list_back == "round" else 0)
        lay = self._page(margins=(26, 20, 26, 20), max_width=WIDE)
        lay.setSpacing(2)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        search = SingleLineEdit(self.list_search)
        search.setObjectName("field")
        search.setFont(t.font(11))
        search.setPlaceholderText("Search  ·  Ctrl+F")
        search.setClearButtonEnabled(True)
        search.setFixedWidth(280)
        controls.addWidget(search)
        controls.addStretch(1)
        controls.addWidget(t.section("Order"), 0, Qt.AlignVCenter)
        controls.addSpacing(4)
        orders = {}
        for key, name in LIST_ORDERS:
            orders[key] = t.toggle(name, self.list_order == key)
            controls.addWidget(orders[key])
        lay.addLayout(controls)
        if not hasattr(self, "list_filter"):
            self.list_filter = "all"
        filter_row = t.Flow(6)
        filters: dict[str, QPushButton] = {}

        def set_filter(key: str) -> None:
            self.list_filter = key
            for k, btn in filters.items():
                btn.setChecked(k == key)
            self._fill_word_list()

        for key, name in LIST_FILTERS:
            btn = t.toggle(name, self.list_filter == key)
            btn.clicked.connect(lambda _checked=False, key=key: set_filter(key))
            filters[key] = btn
            filter_row.addWidget(btn)
        self._practice_list_btn = pill_button("Practice these", self._practice_filtered_words)
        if self.list_back == "round":
            self._practice_list_btn.hide()
        filter_row.addWidget(self._practice_list_btn)
        lay.addSpacing(4)
        lay.addLayout(filter_row)
        lay.addSpacing(6)
        holder = QWidget()
        self.list_holder = QVBoxLayout(holder)
        self.list_holder.setContentsMargins(0, 0, 0, 0)
        self.list_holder.setSpacing(2)
        lay.addWidget(holder)
        lay.addStretch(1)
        self.list_search_box = search

        def reorder(key: str) -> None:
            self.list_order = key
            for k, b in orders.items():
                b.setChecked(k == key)
            self._fill_word_list()

        for key, b in orders.items():
            b.clicked.connect(lambda _checked=False, key=key: reorder(key))
        typed = QTimer(search)
        typed.setSingleShot(True)
        typed.setInterval(150)
        typed.timeout.connect(self._fill_word_list)

        def searched(text: str) -> None:
            self.list_search = text
            typed.start()

        search.textChanged.connect(searched)

        def go_back():
            if self.list_back == "round":
                self._back_to_round()
            else:
                self.render_done() if self.list_back == "done" else self.render_home()

        def enter():
            if self.focusWidget() is search:
                if search.text().strip():
                    typed.stop()
                    self._fill_word_list()
                    if self.list_found:
                        self.render_word(self.list_found[0])
                else:
                    search.clearFocus()
            else:
                go_back()

        self.primary = enter
        self._set_footer([self._button("Back  ⏎", go_back, primary=True)])
        self._fill_word_list()
        if self.list_scroll:
            scroll = self.list_scroll
            QTimer.singleShot(50, lambda: self.scroll.verticalScrollBar().setValue(scroll))

    @staticmethod
    def _norm_search(text: str) -> str:
        """NFD-normalise Latin/pinyin text so ü/u/v and tone marks match cleanly."""
        s = unicodedata.normalize("NFD", text.lower())
        s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
        return s.replace("v", "u").replace(" ", "")

    def _list_words(self) -> list[Memory]:
        day = self.store.study_day()
        mems = self.store.all_memory()
        filt = getattr(self, "list_filter", "all")
        if filt == "due":
            due_ids = set(self.store.due_ids(day, self.writing_possible(), self.speaking_possible()))
            mems = [m for m in mems if m.word_id in due_ids]
        elif filt == "leech":
            leeches = self.store.leech_ids(day)
            mems = [m for m in mems if m.word_id in leeches or (m.learned and m.days < 1.2)]
        elif filt == "hsk1":
            mems = [m for m in mems if self.store.word(m.word_id).level == 1]
        elif filt == "hsk2":
            mems = [m for m in mems if self.store.word(m.word_id).level == 2]
        elif filt == "hsk3":
            mems = [m for m in mems if self.store.word(m.word_id).level >= 3]
        elif filt == "poly":
            mems = [m for m in mems if self.store.word(m.word_id).same_hanzi]
        query = self.list_search.strip().lower()
        if query:
            q_raw = query.replace(" ", "")
            q_norm = self._norm_search(query)

            def has(m) -> bool:
                w = self.store.word(m.word_id)
                numbered = py.to_numbered(w.pinyin).lower()
                plain = re.sub(r"[\d\s']", "", numbered)
                texts = [w.hanzi, w.pinyin.lower(), numbered.replace(" ", ""), plain,
                         *(x.lower() for x in w.meanings + w.added)]
                if any(q_raw in text.replace(" ", "") for text in texts):
                    return True
                return bool(q_norm) and any(q_norm in self._norm_search(text) for text in texts)

            mems = [m for m in mems if has(m)]
        if self.list_order == "score":
            written = {m.word_id: m for m in self.store.all_memory("write")}
            spoken = {m.word_id: m for m in self.store.all_memory("speak")} if self.speaking_possible() else {}

            def lowest(m) -> float:
                scores = [m.score(day) if m.learned else 0.0]
                if self.store.writing_counts(m) and m.word_id in written and written[m.word_id].learned:
                    scores.append(written[m.word_id].score(day))
                if m.word_id in spoken and self.store.speaking_counts(m) and spoken[m.word_id].learned:
                    scores.append(spoken[m.word_id].score(day))
                return min(scores)

            return sorted(mems, key=lowest)
        return sorted(reversed(mems), key=lambda m: m.introduced_on, reverse=True)

    def _fill_word_list(self) -> None:
        if self.page != "words" or self.list_holder is None:
            return
        try:
            while self.list_holder.count():
                item = self.list_holder.takeAt(0)
                if item.widget():
                    item.widget().hide()
                    item.widget().deleteLater()
        except RuntimeError:
            return
        day = self.store.study_day()
        writes = self.writing_possible()
        written = {m.word_id: m for m in self.store.all_memory("write")} if writes else {}
        speaks = self.speaking_possible()
        spoken = {m.word_id: m for m in self.store.all_memory("speak")} if speaks else {}
        filt = getattr(self, "list_filter", "all")

        def play(word_id: str) -> QPushButton:
            b = QPushButton("▶")
            b.setObjectName("play")
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.setFont(t.font(7.5))
            b.clicked.connect(lambda _checked=False, wid=word_id: self.speech.play("word", wid))
            return b

        if filt == "queued":
            pending = self.store.pending_words()
            query = self.list_search.strip().lower()
            if query:
                q_raw = query.replace(" ", "")
                q_norm = self._norm_search(query)

                def _match_q(wid: str) -> bool:
                    w = self.store.word(wid)
                    numbered = py.to_numbered(w.pinyin).lower()
                    plain = re.sub(r"[\d\s']", "", numbered)
                    texts = [w.hanzi, w.pinyin.lower(), numbered.replace(" ", ""), plain,
                             *(x.lower() for x in w.meanings + w.added)]
                    return (
                        any(q_raw in text.replace(" ", "") for text in texts)
                        or (bool(q_norm) and any(q_norm in self._norm_search(text) for text in texts))
                    )

                pending = [wid for wid in pending if _match_q(wid)]
            self.list_found = list(pending)
            self.count.setText(f"{len(pending)} queued")
            if getattr(self, "_practice_list_btn", None) is not None:
                self._practice_list_btn.setEnabled(False)
            if not pending:
                self.list_holder.addSpacing(24)
                self.list_holder.addWidget(label(
                    "No words queued for next new words. Click any unlearned word in News or Sentences and choose Learn next.",
                    11.5, MUTED, align=Qt.AlignCenter,
                ))
                return
            q_widths = (84, 104, t.PLAY, None, 86)
            q_rows = []
            for wid in pending:
                w = self.store.word(wid)
                gloss = "; ".join(w.meanings[:2])
                rm_btn = pill_button("Remove", lambda wid=wid: (self.store.unqueue_word(wid), self._fill_word_list()))
                cells = [
                    label(hanzi_html(w.hanzi, w.pinyin), 20, family=self.hanzi_font, wrap=False),
                    label(pinyin_html(w.pinyin), 12, wrap=False),
                    play(wid),
                    label(html.escape(gloss), 11, MUTED),
                    rm_btn,
                ]
                q_rows.append(list_row(
                    cells, q_widths, lambda wid=wid: self.render_word(wid),
                    align=Qt.AlignVCenter, skip_transparent=(2, 4),
                ))
            self.list_holder.addWidget(t.Columns(q_rows, min_width=560, most=2, spacing=(28, 2)))
            return

        mems = self._list_words()
        self.list_found = [m.word_id for m in mems]
        if getattr(self, "_practice_list_btn", None) is not None:
            self._practice_list_btn.setEnabled(bool(self.list_found) and self.list_back != "round")
        total = self.store.known_count()
        self.count.setText(plural(total, "word") if len(mems) == total else f"{len(mems)} of {plural(total, 'word')}")
        widths = (
            (84, 104, t.PLAY, None, 60, 64)
            + ((60, 64) if writes else ())
            + ((60, 64) if speaks else ())
        )
        col_names = (
            ("", "", "", "", "Reading", "")
            + (("Writing", "") if writes else ())
            + (("Speaking", "") if speaks else ())
        )

        def heading() -> QWidget:
            return column_heading(widths, col_names)

        def meter(mem, direction: str) -> tuple[QWidget, str]:
            holder = QWidget()
            hl = QVBoxLayout(holder)
            hl.setContentsMargins(0, 8, 0, 0)
            low, high = self.store.score_range(mem, direction, day)
            hl.addWidget(t.RangeMeter(low, mem.score(day), high, THRESHOLD))
            hl.addStretch(1)
            return holder, range_text(low, high)

        def blank() -> QWidget:
            return QWidget()

        rows = []
        for m in mems:
            w = self.store.word(m.word_id)
            gloss = "; ".join(w.meanings[:2])
            read_bar, read_text = meter(m, "read") if m.learned else (blank(), "new")
            cells = [
                label(hanzi_html(w.hanzi, w.pinyin), 20, family=self.hanzi_font, wrap=False),
                label(pinyin_html(w.pinyin), 12, wrap=False),
                play(m.word_id),
                label(html.escape(gloss), 11, MUTED),
                read_bar,
                label(read_text, 10.5, wrap=False),
            ]
            if writes:
                if not self.store.writing_counts(m):
                    write_bar, written_text = blank(), "—"
                elif written[m.word_id].learned:
                    write_bar, written_text = meter(written[m.word_id], "write")
                else:
                    write_bar, written_text = blank(), "new"
                cells += [write_bar, label(written_text, 10.5, wrap=False)]
            if speaks:
                if not self.store.speaking_counts(m):
                    cells += [blank(), label("—", 10.5, wrap=False)]
                elif spoken[m.word_id].learned:
                    bar, text = meter(spoken[m.word_id], "speak")
                    cells += [bar, label(text, 10.5, wrap=False)]
                else:
                    cells += [blank(), label("new", 10.5, wrap=False)]
            for cell in cells[:2] + cells[3:]:
                cell.setAttribute(Qt.WA_TransparentForMouseEvents)
            cells = t.on_baseline(cells)
            rows.append(list_row(
                cells, widths, lambda wid=m.word_id: self.render_word(wid),
                align=Qt.AlignTop, skip_transparent=(2,),
            ))
        if rows:
            extra_cols = int(writes) + int(speaks)
            self.list_holder.addWidget(
                t.Columns(rows, min_width=468 + t.PLAY + 14 + 152 * extra_cols, most=2, spacing=(28, 2), head=heading)
            )
        else:
            self.list_holder.addSpacing(24)
            msg = "No words match your search or filter." if total else "No learned words yet."
            self.list_holder.addWidget(label(msg, 11.5, MUTED, align=Qt.AlignCenter))

    def _find_in_list(self) -> None:
        if self.page == "words" and self.list_search_box is not None:
            try:
                self.list_search_box.setFocus()
                self.list_search_box.selectAll()
            except RuntimeError:
                self.list_search_box = None

    def _remove_added_meaning(self, word_id: str, text: str) -> None:
        scroll_y = self.scroll.verticalScrollBar().value()
        self.store.remove_meaning(word_id, text)
        self.render_word(word_id, _jump=True)
        self.scroll.verticalScrollBar().setValue(scroll_y)

    def _practice_words(self, word_ids: list[str]) -> None:
        """Start an isolated ad-hoc practice session on up to 15 words without wiping or
        completing today's real round."""
        ids = [wid for wid in word_ids if self.store.memory(wid) is not None][:15]
        if not ids:
            return
        self._ensure_session()
        if self.session is not None and not getattr(self.session, "ad_hoc", False):
            self._saved_session = self.session
        self._practice_return = (
            self.render_word_list if self.page == "words"
            else (getattr(self, "_word_back_fn", None) or self.render_word_list)
        )
        self.session = Session.ad_hoc_practice(
            self.store, self.settings, ids,
            writing=self.writing_possible(), speaking=self.speaking_possible(),
        )
        self.started = True
        self.render()

    def _practice_filtered_words(self) -> None:
        if self.list_back == "round" or getattr(self, "list_filter", "all") == "queued":
            return
        self._practice_words(list(self.list_found))

    def render_word(self, word_id: str, back=None, *, title: str | None = None,
                    count: str | None = None, from_round: bool | None = None,
                    _jump: bool = False) -> None:
        """A single word's page, from the word list or another list (`back`)."""
        origin = getattr(self, "_word_origin", None) if _jump else None
        if origin is not None:
            back_fn, back_label, in_round, hdr_title, hdr_count, origin_tab, back_page = origin
        else:
            if back is None:
                self.list_scroll = self.scroll.verticalScrollBar().value()
            in_round = (self.list_back == "round") if from_round is None else from_round
            if back is not None and from_round is None:
                in_round = False
            back_fn = back or self.render_word_list
            if back is None:
                back_label = "Back to the list  ⏎"
                origin_tab = "words"
                back_page = self.list_back
            elif back == self.render_tone_mistakes:
                back_label = "Back to tone mistakes  ⏎"
                origin_tab = "tones"
                back_page = self.tones_back
            elif back == self.render_home:
                back_label = "Back to Home  ⏎"
                origin_tab = "round"
                back_page = "home"
            else:
                back_label = "Back  ⏎"
                origin_tab = "round" if in_round else "words"
                back_page = "round" if in_round else "home"
            hdr_title = title if title is not None else ("Word list" if back is None else "Word")
            hdr_count = count if count is not None else (plural(self.store.known_count(), "word") if back is None else "")
        self._word_back_fn = back_fn
        self._word_origin = (back_fn, back_label, in_round, hdr_title, hdr_count, origin_tab, back_page)
        self._enter_page("word")
        w = self.store.word(word_id)
        self._top(hdr_title, hdr_count, progress=None if in_round else 0)
        lay = self._page(max_width=WIDE)
        self._word_details(lay, w, show_example=True)
        lay.addStretch(1)
        self.primary = back_fn
        buttons = []
        if self.store.memory(word_id) is not None and not in_round:
            buttons.append(self._button("Practice word", lambda _=False, wid=word_id: self._practice_words([wid])))
        buttons.append(self._button(back_label, back_fn, primary=True))
        self._set_footer(buttons)
