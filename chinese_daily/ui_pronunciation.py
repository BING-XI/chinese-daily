"""Pronunciation pages: Course, Tones, Sounds, Tone mistakes, tone questions, and explainers."""

from __future__ import annotations

import html
import math
from datetime import timedelta
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from . import course as crs
from . import hearing as hr
from . import microphone
from . import phones as ph
from . import pinyin as py
from . import sounds as snd
from . import theme as t
from . import tones
from .markup import (
    NARROW,
    WIDE,
    Answer,
    CourseAsk,
    CourseRun,
    HearingRun,
    ToneAsk,
    clip_pitch,
    hanzi_html,
    heard_as,
    numbered_html,
    pinyin_html,
    plural,
    record_html,
    stage_html,
    tick,
)
from .session import Step, heard
from .store import TONE_MISTAKE_DAYS, Word
from .theme import INK, MUTED, TONE_COLOURS, TONE_NAMES, TONE_SHAPES, label
from .tts import TONE_EXAMPLES
from .widgets import ClickRow, column_heading, list_row, pill_button


class PronunciationMixin:
    """Course, Tones tab, tone questions, Sounds list/detail, Tone rules, Tone mistakes, explainers."""

    # ------------------------------------------------------------ explainers & tone questions
    def _word_head(self, lay: QVBoxLayout, w: Word, audio: tuple[str, str] | None = None, *,
                   human_only: bool = False) -> None:
        head = QHBoxLayout()
        head.setSpacing(18)
        head.addWidget(label(hanzi_html(w.hanzi, w.pinyin), 52, family=self.hanzi_font, wrap=False), 0, Qt.AlignTop)
        head.addWidget(label(
            f"<b>{pinyin_html(w.pinyin)}</b>&nbsp;&nbsp;{numbered_html(w.pinyin)}<br>"
            f"<span style='color:{MUTED}'>{html.escape('; '.join(w.meanings[:2]))}</span>", 16,
        ), 1, Qt.AlignVCenter)
        lay.addLayout(head)
        ref = audio or ("word", w.id)
        if not human_only or self._has_human_audio(*ref):
            chips = QHBoxLayout()
            chips.addWidget(self._audio_button(*ref, human_only=human_only))
            chips.addStretch(1)
            lay.addLayout(chips)

    def render_explainer(self, step: Step) -> None:
        w = self.store.word(step.ref)
        changes = {ch.index: ch for ch in self.store.tone_changes(w)}
        shown = [changes[i] for i in step.at if i in changes]
        self._card_top("Tones")
        lay = self._page(max_width=NARROW)
        self._word_head(lay, w, human_only=True)
        say = self._drill_box(lay, w)
        lay.addSpacing(6)
        box, bl = t.frame("tint", margins=(20, 14, 20, 14), spacing=6)
        for ch in shown:
            bl.addWidget(label(html.escape(ch.note), 13))
        lay.addWidget(box)
        learned = [self.store.word(m.word_id) for m in self.store.all_memory() if m.learned and m.word_id != w.id]
        for rule in dict.fromkeys(ch.rule for ch in shown):
            title, text = tones.RULES[rule]
            lay.addSpacing(8)
            lay.addWidget(t.section(title))
            lay.addWidget(label(tones.rule_html(text), 12.5))
            others = [o for o in learned if any(ch.rule == rule for ch in self.store.tone_changes(o))][:8]
            if others:
                lay.addSpacing(4)
                lay.addWidget(t.section("In your words"))
                flow = t.Flow(22)
                for o in others:
                    flow.addWidget(label(
                        f"<span style='font-family:\"{self.hanzi_font}\";font-size:20pt'>"
                        f"{hanzi_html(o.hanzi, o.pinyin)}</span>&nbsp;&nbsp;{pinyin_html(o.pinyin)}",
                        13, wrap=False,
                    ))
                holder = QWidget()
                holder.setLayout(flow)
                lay.addWidget(holder)
        lay.addStretch(1)
        self.primary = self._finish_explainer
        self._set_footer(say + [self._button("Got it  ⏎", self._finish_explainer, primary=True)])
        self._autoplay("play_answers", "word", w.id, human_only=True)

    def _finish_explainer(self) -> None:
        self.session.finish_explain()
        self.render()

    def render_sounds(self, step: Step) -> None:
        w = self.store.word(step.ref)
        notes = snd.notes()
        self._card_top("Sounds")
        lay = self._page(max_width=WIDE)
        self._word_head(lay, w, human_only=True)
        say = self._drill_box(lay, w)
        learned = [self.store.word(m.word_id) for m in self.store.all_memory() if m.learned]

        def card(title: str, kind: str, which: str) -> QWidget:
            sound = notes.sound(kind, which)
            box, bl = t.frame("tint", margins=(20, 14, 20, 16), spacing=6)
            bl.addWidget(t.section(title))
            bl.addWidget(label(html.escape(sound.name if sound else which), 22, bold=True))
            if sound:
                bl.addWidget(label(html.escape(sound.made), 12.5))
            words = [o for o in learned if snd.has(o.pinyin, kind, which)][:8]
            if words:
                bl.addSpacing(4)
                bl.addWidget(t.section("In your words"))
                flow = t.Flow(22)
                for o in words:
                    flow.addWidget(label(
                        f"<span style='font-family:\"{self.hanzi_font}\";font-size:20pt'>"
                        f"{hanzi_html(o.hanzi, o.pinyin)}</span>&nbsp;&nbsp;{pinyin_html(o.pinyin)}",
                        13, wrap=False,
                    ))
                holder = QWidget()
                holder.setLayout(flow)
                bl.addWidget(holder)
            bl.addStretch(1)
            return box

        for kind, own, heard_snd in step.sounds:
            lay.addSpacing(6)
            lay.addWidget(t.Columns(
                [card("The word's sound", kind, own), card("The sound heard", kind, heard_snd)],
                min_width=380, most=2, spacing=(16, 12), even=True,
            ))
            differ = notes.differ(own, heard_snd)
            if differ:
                lay.addWidget(label(html.escape(differ), 12.5))
        lay.addStretch(1)
        self.primary = self._finish_sounds
        self._set_footer(say + [self._button("Got it  ⏎", self._finish_sounds, primary=True)])
        self._autoplay("play_answers", "word", w.id, human_only=True)

    def _finish_sounds(self) -> None:
        self.session.finish_sound()
        self.render()

    def render_tone_question(self, step: Step) -> None:
        w = self.store.word(step.ref)
        audio = ("file", str(hr.FOLDER / step.clip)) if step.clip else ("word", w.id)
        self.tone = ToneAsk(step, w, heard(w.pinyin), [], audio, choices=step.tones or (1, 2, 3, 4, 5))
        self.voice_turn = -1
        if self.hear_run is not None:
            n = len(self.hear_run.asked)
            self._top("Tones", f"{n} of {hr.RUN}", progress=(n - 1) / hr.RUN)
        else:
            self._card_top("Tone question")
        self._show_tone()
        if not self.quiet:
            self._speech_play(*audio, human_only=True)

    def _tone_slots_html(self, q: ToneAsk) -> str:
        slots = []
        for k in range(q.wanted):
            if k < len(q.given):
                tone = q.given[k]
                slots.append(f"<span style='color:{TONE_COLOURS[tone]}'><b>{tone}</b></span>")
            else:
                slots.append(f"<span style='color:{INK if k == len(q.given) else MUTED}'>＿</span>")
        return "&nbsp;&nbsp;".join(slots)

    def _update_tone_slots(self) -> None:
        """Update tone slots and Undo/Check buttons in-place without tearing down the page."""
        q = self.tone
        slot_lab = getattr(self, "_tone_slot_label", None)
        if q is None or slot_lab is None:
            self._show_tone()
            return
        try:
            slot_lab.setText(self._tone_slots_html(q))
            if getattr(self, "_tone_undo_btn", None) is not None:
                self._tone_undo_btn.setEnabled(bool(q.given))
            if getattr(self, "_tone_check_btn", None) is not None:
                self._tone_check_btn.setEnabled(len(q.given) >= q.wanted)
        except RuntimeError:
            self._tone_slot_label = None
            self._show_tone()

    def _show_tone(self) -> None:
        q = self.tone
        self.tone_pitch = None
        lay = self._page(margins=(44, 36, 44, 36), max_width=980)
        lay.addStretch(1)
        lay.addWidget(label("Which tones do you hear?", 14, align=Qt.AlignCenter))
        lay.addSpacing(6)
        self._centred(lay, self._audio_button(*q.audio, human_only=True))
        lay.addSpacing(10)
        self._tone_slot_label = label(self._tone_slots_html(q), 30, align=Qt.AlignCenter)
        lay.addWidget(self._tone_slot_label)
        lay.addSpacing(10)
        row = t.Flow(8, centre=True)
        for n in q.choices:
            b = QPushButton(f"{n}   {TONE_NAMES[n]}")
            b.setObjectName("choice")
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.setFont(t.font(12, bold=True))
            b.setStyleSheet(f"color: {TONE_COLOURS[n]};")
            b.clicked.connect(lambda _checked=False, n=n: self._tone_key(n))
            row.addWidget(b)
        lay.addLayout(row)
        lay.addStretch(2)
        self.primary = self._check_tone
        buttons = []
        if self.hear_run is not None:
            buttons.append(self._button("Stop", self._stop_hearing))
        undo = self._button("Undo  ·  ⌫", self._tone_back)
        undo.setEnabled(bool(q.given))
        check = self._button("Check  ⏎", self._check_tone, primary=True)
        check.setEnabled(len(q.given) >= q.wanted)
        self._tone_undo_btn = undo
        self._tone_check_btn = check
        buttons += [undo, check]
        self._set_footer(buttons)

    def _tone_key(self, n: int) -> None:
        q = self.tone
        if q is None or q.checked or n not in q.choices:
            return
        if len(q.given) < q.wanted:
            q.given.append(n)
            q.taken = []
        self._update_tone_slots()

    def _tone_back(self) -> None:
        q = self.tone
        if q is not None and not q.checked and q.given:
            q.taken.append(q.given.pop())
            self._update_tone_slots()

    def _tone_redo(self) -> None:
        q = self.tone
        if q is not None and not q.checked and q.taken and len(q.given) < q.wanted:
            q.given.append(q.taken.pop())
            self._update_tone_slots()

    def _check_tone(self) -> None:
        q = self.tone
        if q is None or q.checked or len(q.given) < q.wanted:
            return
        q.checked = True
        self._show_tone_result(play=True)

    def _show_tone_result(self, play: bool = True) -> None:
        q = self.tone
        if q is None or not q.checked:
            return
        w = q.word
        marks = q.marks()
        lay = self._page(max_width=WIDE)
        self._word_head(lay, w, audio=q.audio, human_only=True)
        lay.addSpacing(4)
        given = "&nbsp;&nbsp;&nbsp;".join(
            f"<span style='color:{TONE_COLOURS.get(tone, MUTED)}'><b>{tone}</b></span>"
            f"&nbsp;{tick(ok)}" for tone, ok in zip(q.given, marks)
        )
        clip = hr.find(q.step.clip) if q.step.clip else None
        rows: list = [("Your tones", None, given)]
        drawn = clip_pitch(clip)
        if drawn:
            self.tone_pitch = label(drawn, 12.5)
            rows.append(("Pitch", None, self.tone_pitch))
        box = self._marks_box(rows, None)
        for ch in self.store.tone_changes(w):
            box.layout().addWidget(label(html.escape(ch.note), 12.5))
        lay.addWidget(box)
        lay.addStretch(1)
        self.primary = self._next_tone
        buttons = []
        run = self.hear_run
        if run is not None:
            buttons.append(self._button("Stop", self._stop_hearing))
        if clip is not None and hr.voices_of(clip):
            buttons.append(self._button("Another voice", self._another_voice))
        if run is not None:
            run_right = run.right + all(marks)
            self._top("Tones", f"{len(run.asked)} of {hr.RUN}  ·  {run_right} right", progress=len(run.asked) / hr.RUN)
        last = run is not None and not run.has_next(self.store)
        buttons.append(self._button("Back to the tones  ⏎" if last else "Next  ⏎", self._next_tone, primary=True))
        self._set_footer(buttons)
        if play and not self.quiet:
            self._speech_play(*q.audio, human_only=True)

    def _another_voice(self) -> None:
        q = self.tone
        clip = hr.find(q.step.clip) if q is not None and q.checked and q.step.clip else None
        others = hr.voices_of(clip) if clip else []
        if others:
            self.voice_turn = (self.voice_turn + 1) % len(others)
            self.audio_refs = [("file", str(others[self.voice_turn].path))]
            if self.tone_pitch is not None:
                drawn = clip_pitch(others[self.voice_turn])
                if drawn:
                    self.tone_pitch.setText(drawn)
            self.speech.play(*self.audio_refs[0])

    def _record_hearing_answer(self, q: ToneAsk) -> None:
        typed, is_right = "".join(map(str, q.given)), all(q.marks())
        step = q.step
        self.store.record_tone(
            step.ref, self.store.study_day(), "hear", None, typed, is_right,
            voice=Path(step.clip).parent.name if step.clip else None,
            choices="".join(map(str, step.tones)) or None,
        )
        if self.hear_run is not None:
            self.hear_run.right += is_right

    def _stop_hearing(self) -> None:
        """Stop an in-progress Tones practice run and return to the Tones tab."""
        run, q = self.hear_run, self.tone
        if run is None:
            self.render_tones_page()
            return
        if q is not None and q.checked:
            self._record_hearing_answer(q)
            answered = len(run.asked)
        else:
            answered = max(0, len(run.asked) - 1)
        self.render_tones_page(ran=f"{run.right} of {answered} right just now" if answered else "")

    def _next_tone(self) -> None:
        q = self.tone
        if q is None or not q.checked:
            return
        if self.hear_run is not None:
            self._record_hearing_answer(q)
            self._next_hearing()
            return
        typed, is_right = "".join(map(str, q.given)), all(q.marks())
        self.session.answer_tone(typed, is_right)
        self.render()

    # ------------------------------------------------------------ the sounds list & detail
    def show_sounds(self) -> None:
        if back := self._pronunciation_from():
            self.render_sounds_list(back=back)

    def _sound_record(self) -> dict:
        return snd.tally(
            microphone.SPEECH_LOG,
            self.store.study_day() - timedelta(days=snd.DAYS - 1),
            day_start_hour=self.store.day_start_hour,
        )

    def render_sounds_list(self, back: str | None = None) -> None:
        if back:
            self.sounds_back = back
        self._enter_page("sounds")
        self.sound_list = self.render_sounds_list
        notes, record = snd.notes(), self._sound_record()
        self._top("Pronunciation  ·  Sounds", f"last {snd.DAYS} days", progress=0)
        lay = self._page(margins=(26, 20, 26, 20), max_width=WIDE)
        lay.setSpacing(2)
        self._pronunciation_tabs(lay, "sounds", self.sounds_back)
        widths = (190, 76, None)

        def row(name: str, said: str, heard_str: str, open_) -> ClickRow:
            cells = [label(name, 15, bold=True, wrap=False)]
            if said:
                cells += [label(said, 11, wrap=False), label(heard_str, 11, wrap=False)]
                return list_row(cells, widths, open_)
            return list_row(cells, (None,), open_)

        def heading() -> QWidget:
            return column_heading(widths, ("", "Spoken right", "Heard as"))

        for kind, title in (("tone", "Tones"), ("initial", "Initials"), ("final", "Finals")):
            rows = []
            for which in snd.ORDER[kind]:
                sound, entry = notes.sound(kind, which), record.get((kind, which))
                name = html.escape(sound.name)
                if kind == "tone":
                    name = f"<span style='color:{TONE_COLOURS[int(which)]}'>{name}</span>"
                rows.append(row(name, record_html(entry), heard_as(kind, entry),
                                lambda kind=kind, which=which: self.render_sound(kind, which)))
            lay.addSpacing(10)
            lay.addWidget(t.section(title))
            lay.addWidget(t.Columns(rows, min_width=430, most=3, spacing=(28, 2), head=heading))
            if kind == "tone":
                changes = [row(html.escape(tones.RULES[rule][0]), "", "", lambda rule=rule: self.render_tone_rule(rule))
                           for rule in tones.RULES]
                lay.addSpacing(10)
                lay.addWidget(t.section("Tone changes"))
                lay.addWidget(t.Columns(changes, min_width=430, most=3, spacing=(28, 2)))
        lay.addStretch(1)

        def go_back():
            self._go_from_subpage(self.sounds_back)

        self.primary = go_back
        self._set_footer([self._button("Back  ⏎", go_back, primary=True)])

    def _sound_examples(self, kind: str, which: str, most: int = 6) -> list[Word]:
        learned = [self.store.word(m.word_id) for m in self.store.all_memory() if m.learned]
        out = sorted(
            (w for w in learned if snd.has(w.pinyin, kind, which) and self.store.speakable(w.id)),
            key=lambda w: len(w.hanzi),
        )[:most]
        if len(out) < most:
            if (kind, which) not in self._course_examples:
                known = {w.id for w in learned}
                found_human, found_other = [], []
                for wid, pinyin in self.store.db.execute(
                    "SELECT id, pinyin FROM c.words WHERE source='hsk' AND length(hanzi) <= 2 ORDER BY ord LIMIT 4000"
                ):
                    if wid not in known and snd.has(pinyin, kind, which) and self.store.speakable(wid):
                        if self._has_human_audio("word", wid):
                            found_human.append(wid)
                            if len(found_human) == most:
                                break
                        elif len(found_other) < most:
                            found_other.append(wid)
                self._course_examples[(kind, which)] = (found_human + found_other)[:most]
            out += [self.store.word(wid) for wid in self._course_examples[(kind, which)][: most - len(out)]]
        return out

    def _example_rows(self, lay: QVBoxLayout, words: list[Word], *, human_only: bool = True) -> None:
        can_say = self.speaking_possible()
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        for i, w in enumerate(words):
            cells = t.on_baseline([
                label(hanzi_html(w.hanzi, w.pinyin), 24, family=self.hanzi_font, wrap=False),
                label(pinyin_html(w.pinyin), 14, wrap=False),
                label(html.escape("; ".join(w.meanings[:2])), 12, MUTED),
            ])
            for column, cell in enumerate(cells):
                grid.addWidget(cell, i, column)
            if not human_only or self._has_human_audio("word", w.id):
                grid.addWidget(self._audio_button("word", w.id, shortcut=False, human_only=human_only), i, 3)
            if can_say and self.store.speakable(w.id):
                grid.addWidget(pill_button("Say it", lambda w=w: self._drill_word(w)), i, 4)
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)

    def _drill_word(self, w: Word) -> None:
        """Say this word of a sound's page, cancelling any active listening for a previous word first."""
        if self.drill_on:
            self._stop_listening()
        self.drill = w
        if self._has_human_audio("word", w.id):
            self.audio_refs = [("word", w.id)]
            self._audio_human_only = True
        self._drill_start()

    def _drill_holder(self, lay: QVBoxLayout, words: list[Word]) -> list[QPushButton]:
        self.drill, self.drill_answer, self.drill_on, self.drill_lay, self.drill_meter = None, None, False, None, None
        words = [w for w in words if self.store.speakable(w.id)]
        if not words or not self.speaking_possible():
            return []
        self.drill = words[0]
        holder = QWidget()
        self.drill_lay = QVBoxLayout(holder)
        self.drill_lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(holder)
        return [self._button("Say it", self._drill_start)]

    def render_sound(self, kind: str, which: str) -> None:
        notes = snd.notes()
        sound = notes.sound(kind, which)
        if sound is None:
            return
        self._enter_page("sound")
        self.drill_focus = (kind, which)
        from_tones = self.sound_list == self.render_tones_page
        entry = self._sound_record().get((kind, which))
        hear_entry = hr.tallies(self.store, self.store.study_day())[1].get(int(which)) if kind == "tone" else None
        top_title = "Pronunciation  ·  Tones" if from_tones else "Pronunciation  ·  Sounds"
        self._top(top_title, {"tone": "tone", "initial": "initial", "final": "final"}[kind], progress=0)
        lay = self._page(max_width=NARROW)
        head = QHBoxLayout()
        head.setSpacing(22)
        if kind == "tone":
            tone = int(which)
            if tone in TONE_SHAPES:
                line = t.ToneLine(tone, height=64)
                line.setFixedWidth(130)
                head.addWidget(line, 0, Qt.AlignVCenter)
            head.addWidget(label(f"<span style='color:{TONE_COLOURS[tone]}'>{html.escape(sound.name)}</span>", 30,
                                 bold=True, wrap=False), 0, Qt.AlignVCenter)
            if self._has_human_audio("tone", which):
                head.addWidget(
                    pill_button(
                        "▶   " + TONE_EXAMPLES[which][1],
                        lambda which=which: self._speech_play("tone", which, human_only=True),
                    ),
                    0, Qt.AlignVCenter,
                )
        else:
            head.addWidget(label(html.escape(sound.name), 34, bold=True, wrap=False), 0, Qt.AlignVCenter)
        head.addStretch(1)
        stat_lines = []
        if hear_entry is not None and hear_entry.tries:
            h_as = heard_as("tone", hear_entry, most=3)
            line_html = f"<span style='color:{MUTED}'>Heard right</span>&nbsp;&nbsp;{record_html(hear_entry)}"
            if h_as:
                line_html += f"&nbsp;&nbsp;&nbsp;&nbsp;<span style='color:{MUTED}'>Heard as</span>&nbsp;&nbsp;{h_as}"
            stat_lines.append(line_html)
        if entry is not None and entry.tries:
            s_as = heard_as(kind, entry, most=3)
            line_html = f"<span style='color:{MUTED}'>Spoken right</span>&nbsp;&nbsp;{record_html(entry)}"
            if s_as:
                line_html += f"&nbsp;&nbsp;&nbsp;&nbsp;<span style='color:{MUTED}'>Heard as (speaking)</span>&nbsp;&nbsp;{s_as}"
            stat_lines.append(line_html)
        if stat_lines:
            head.addWidget(label("<br>".join(stat_lines), 12, wrap=False), 0, Qt.AlignVCenter)
        lay.addLayout(head)
        lay.addWidget(label(html.escape(sound.made), 13))
        words = self._sound_examples(kind, which)
        say = self._drill_holder(lay, words)
        if words:
            lay.addSpacing(8)
            lay.addWidget(t.section("Words with it"))
            self._example_rows(lay, words, human_only=True)
            first_audio = next((w for w in words if self._has_human_audio("word", w.id)), None)
            if first_audio is not None:
                self.audio_refs = [("word", first_audio.id)]
                self._audio_human_only = True
        others = notes.taken_for(kind, which)
        if others:
            lay.addSpacing(10)
            lay.addWidget(t.section("Often taken for"))
            wide = max(QFontMetrics(t.font(15, bold=True)).horizontalAdvance(o.name) for o, _ in others) + 8
            for other, differ in others:
                name = html.escape(other.name)
                if kind == "tone":
                    name = f"<span style='color:{TONE_COLOURS[int(other.label)]}'>{name}</span>"
                cells = [label(name, 15, bold=True, wrap=False), label(html.escape(differ), 12.5)]
                lay.addWidget(list_row(
                    cells, (wide, None), lambda kind=kind, other=other.label: self.render_sound(kind, other),
                    align=Qt.AlignTop,
                ))
        lay.addStretch(1)
        back_list = lambda _=False: self.sound_list()
        self.primary = self.sound_list
        self._set_footer(say + [self._button("Back to the list  ⏎", back_list, primary=True)])

    def render_tone_rule(self, rule: str) -> None:
        title, text = tones.RULES[rule]
        self._enter_page("sound")
        self.drill_focus = None
        from_tones = self.sound_list == self.render_tones_page
        self._top("Pronunciation  ·  Tones" if from_tones else "Pronunciation  ·  Sounds", "tone change", progress=0)
        lay = self._page(max_width=NARROW)
        lay.addWidget(label(html.escape(title), 26, bold=True))
        lay.addWidget(label(tones.rule_html(text), 13))
        learned = [self.store.word(m.word_id) for m in self.store.all_memory() if m.learned]
        words = [w for w in learned if any(ch.rule == rule for ch in self.store.tone_changes(w))][:8]
        say = self._drill_holder(lay, words)
        if words:
            lay.addSpacing(8)
            lay.addWidget(t.section("In your words"))
            self._example_rows(lay, words, human_only=True)
            first_audio = next((w for w in words if self._has_human_audio("word", w.id)), None)
            if first_audio is not None:
                self.audio_refs = [("word", first_audio.id)]
                self._audio_human_only = True
        lay.addStretch(1)
        back_list = lambda _=False: self.sound_list()
        self.primary = self.sound_list
        self._set_footer(say + [self._button("Back to the list  ⏎", back_list, primary=True)])

    def _focus_row(self, r: Answer) -> tuple[str, None, str] | None:
        if self.drill_focus is None or r.said is None:
            return None
        kind, which = self.drill_focus
        mark = self._sound_mark(r, kind, which)
        return None if mark is None else ("This tone" if kind == "tone" else "This sound", None, mark)

    def _sound_mark(self, r: Answer, kind: str, which: str) -> str | None:
        if r.said is None:
            return None
        own = ph.word_sounds(r.word.pinyin) or []
        notes = snd.notes()
        for sounds, said in zip(own, r.said.syllables):
            if kind == "initial" and sounds.initial == which:
                ok, sure, heard_label = said.initial_ok, said.initial_p, said.initial
            elif kind == "final" and which in sounds.finals:
                ok, sure, heard_label = said.final_ok, said.final_p, said.final
            elif kind == "tone" and str(sounds.tone) == which and said.final_ok:
                ok, sure, heard_label = said.tone_ok, said.tone_p, str(said.tone)
            else:
                continue
            pct = f"<span style='color:{MUTED}'>&nbsp;&nbsp;{math.floor(100 * (sure or 0))}%</span>"
            if ok:
                return f"{tick(True)}{pct}"
            other = notes.sound(kind, heard_label or "")
            name = html.escape(other.name if other else (heard_label or ""))
            return f"{tick(False)}&nbsp;&nbsp;heard as {name}{pct}"
        return None

    # ------------------------------------------------------------ tones page
    def show_tones_page(self) -> None:
        if back := self._pronunciation_from():
            self.render_tones_page(back=back)

    def render_tones_page(self, back: str | None = None, ran: str = "") -> None:
        if back:
            self.hearing_back = back
            self.pair_picked = None
        self._enter_page("hearing")
        self.sound_list = self.render_tones_page
        pairs, by_tone = hr.tallies(self.store, self.store.study_day())
        self._top(
            "Pronunciation  ·  Tones",
            "  ·  ".join(x for x in (ran, f"hearing, last {hr.DAYS} days") if x),
            progress=0,
        )
        lay = self._page(margins=(26, 20, 26, 20), max_width=WIDE)
        lay.setSpacing(2)
        self._pronunciation_tabs(lay, "hearing", self.hearing_back)
        notes = snd.notes()
        widths = (56, 150, 76, None)

        def heading() -> QWidget:
            return column_heading(widths, ("", "", "Heard right", "Heard as"))

        rows = []
        for tone in (1, 2, 3, 4, 5):
            which = str(tone)
            line = t.ToneLine(tone, height=30) if tone in TONE_SHAPES else QWidget()
            name = notes.sound("tone", which).name
            cells = [
                line,
                label(f"<span style='color:{TONE_COLOURS[tone]}'>{html.escape(name)}</span>", 15, bold=True, wrap=False),
                label(record_html(by_tone.get(tone)), 11, wrap=False),
                label(heard_as("tone", by_tone.get(tone)), 11, wrap=False),
            ]
            rows.append(list_row(cells, widths, lambda which=which: self.render_sound("tone", which)))
        lay.addSpacing(10)
        lay.addWidget(t.section("Tones"))
        lay.addWidget(t.Columns(rows, min_width=430, most=3, spacing=(28, 2), head=heading))

        lay.addSpacing(14)
        lay.addWidget(t.section("Tone contrasts"))
        lay.addLayout(self._contrast_row())

        lay.addSpacing(14)
        lay.addWidget(t.section("Tone pairs"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        grid.addWidget(label("SECOND SYLLABLE", 8.5, MUTED, bold=True, align=Qt.AlignCenter), 0, 1, 1, 5)
        grid.addWidget(label("FIRST SYLLABLE", 8.5, MUTED, bold=True, wrap=False), 1, 0, Qt.AlignBottom)
        for b in range(1, 6):
            grid.addWidget(label(f"<span style='color:{TONE_COLOURS[b]}'>{TONE_NAMES[b]}</span>", 11, bold=True,
                                 align=Qt.AlignCenter), 1, b)
        self.pair_cells = {}
        for a in range(1, 5):
            grid.addWidget(label(f"<span style='color:{TONE_COLOURS[a]}'>{TONE_NAMES[a]}</span>", 11, bold=True,
                                 wrap=False), a + 1, 0, Qt.AlignVCenter)
            for b in range(1, 6):
                cell = ClickRow()
                cl = QVBoxLayout(cell)
                cl.setContentsMargins(8, 6, 8, 6)
                cl.setSpacing(0)
                line = t.PairLine(a, b, height=40, wanted=112)
                line.setMinimumWidth(84)
                record = label(record_html(pairs.get((a, b))), 10.5, wrap=False, align=Qt.AlignCenter)
                for w in (line, record):
                    w.setAttribute(Qt.WA_TransparentForMouseEvents)
                    cl.addWidget(w)
                cell.clicked.connect(lambda pair=(a, b): self._play_pair(pair))
                self.pair_cells[(a, b)] = cell
                grid.addWidget(cell, a + 1, b)
        row = QHBoxLayout()
        row.addLayout(grid)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addSpacing(6)
        self.pair_word = QHBoxLayout()
        self.pair_word.setSpacing(18)
        lay.addLayout(self.pair_word)
        self._mark_pair()
        if self.pair_picked is not None:
            self._play_pair(self.pair_picked, play=False)

        changes = [
            list_row([label(html.escape(tones.RULES[rule][0]), 15, bold=True)], (None,),
                     lambda rule=rule: self.render_tone_rule(rule))
            for rule in tones.RULES
        ]
        lay.addSpacing(14)
        lay.addWidget(t.section("Tone changes"))
        lay.addWidget(t.Columns(changes, min_width=430, most=3, spacing=(28, 2)))
        lay.addSpacing(14)
        self._centred(lay, self._link("Pinyin explainer  ·  F1", self.show_pinyin_help))
        lay.addStretch(1)
        self._tones_footer()

    def _contrast_row(self) -> t.Flow:
        """All six two-tone contrasts, open as optional two-syllable drills."""
        record = hr.contrast_record(self.store)
        row = t.Flow(8)
        for c in hr.CONTRASTS:
            heard_list = record.get(c, [])[-hr.PASS_LAST:]
            a, b = c
            name = (
                f"<span style='color:{TONE_COLOURS[a]}'>{TONE_NAMES[a]}</span> or "
                f"<span style='color:{TONE_COLOURS[b]}'>{TONE_NAMES[b]}</span>"
            )
            done = "&nbsp;✓" if hr.passed(record.get(c, [])) else ""
            tally = record_html(snd.Tally(tries=len(heard_list), right=sum(heard_list))) + done
            cell = ClickRow()
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(12, 8, 12, 8)
            cl.setSpacing(2)
            for w in (
                label(name, 12, bold=True, wrap=False, align=Qt.AlignCenter),
                label(tally, 10.5, wrap=False, align=Qt.AlignCenter),
            ):
                w.setAttribute(Qt.WA_TransparentForMouseEvents)
                cl.addWidget(w)
            cell.clicked.connect(lambda c=c: self.practise_hearing(contrast=c))
            row.addWidget(cell)
        return row

    def _tones_footer(self) -> None:
        def go_back(_=False):
            self._go_from_subpage(self.hearing_back)

        buttons = []
        if self.pair_picked:
            buttons.append(self._button(
                "Practise this pair", lambda _=False: self.practise_hearing(self.pair_picked),
            ))
        buttons += [
            self._button("Practise  ·  H", lambda _=False: self.practise_hearing()),
            self._button("Back  ⏎", go_back, primary=True),
        ]
        self.primary = go_back
        self._set_footer(buttons)

    def _mark_pair(self) -> None:
        for pair, cell in self.pair_cells.items():
            cell.setStyleSheet(f"QFrame#row {{ background: {t.TINT}; }}" if pair == self.pair_picked else "")

    def _play_pair(self, pair: tuple[int, int], *, play: bool = True) -> None:
        self.pair_picked = pair
        self._mark_pair()
        self._tones_footer()
        clip = hr.example(pair, self.store)
        while self.pair_word is not None and self.pair_word.count():
            item = self.pair_word.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if clip is None:
            return
        w = self.store.word(clip.word_id)
        audio = ("file", str(clip.path))
        self.audio_refs = [audio]
        self.pair_word.addSpacing(12)
        for cell in t.on_baseline([
            label(hanzi_html(w.hanzi, w.pinyin), 24, family=self.hanzi_font, wrap=False),
            label(pinyin_html(w.pinyin), 14, wrap=False),
            label(html.escape("; ".join(w.meanings[:2])), 12, MUTED),
        ]):
            self.pair_word.addWidget(cell)
        self.pair_word.addWidget(self._audio_button(*audio))
        self.pair_word.addStretch(1)
        if play and not self.quiet:
            self.speech.play(*audio)

    def practise_hearing(self, pair: tuple[int, int] | None = None, contrast: tuple[int, int] | None = None) -> None:
        if self.page != "hearing":
            return
        self.hear_run = HearingRun(pair, contrast)
        self._next_hearing()

    def _next_hearing(self) -> None:
        run = self.hear_run
        found = run.next(self.store)
        if found is None:
            self.render_tones_page(ran=f"{run.right} of {len(run.asked)} right just now" if run.asked else "")
            return
        clip, contrast = found
        run.asked.append(clip.word_id)
        self._enter_page("hearing-run")
        self.render_tone_question(Step("tone", clip.word_id, direction="hear", clip=clip.file, tones=contrast or ()))

    # ------------------------------------------------------------ course
    def show_course(self) -> None:
        if back := self._pronunciation_from():
            self.render_course(back=back)

    def _key_h(self) -> None:
        if self.page == "unit":
            self.course_hearing()
        elif self.page == "hearing":
            self.practise_hearing(self.pair_picked)
        elif self.page == "course":
            nxt = crs.current(self.store, can_say=self.speaking_possible(), record=self._course_record())
            if nxt is not None:
                self._course_return_to = "course"
                self.course_hearing(nxt)

    def _course_record(self) -> dict:
        return snd.tally(microphone.SPEECH_LOG, day_start_hour=self.store.day_start_hour)

    @staticmethod
    def _unit_name_html(unit: crs.Unit) -> str:
        name = html.escape(unit.name)
        return f"<span style='color:{TONE_COLOURS[unit.tone]}'>{name}</span>" if unit.tone else name

    def _unit_notes_fold(self, unit: crs.Unit, *, expanded: bool = False) -> t.Fold | None:
        """Compact collapsible lesson note shown inside a course drill so learners can launch
        straight into hearing or saying without an intermediate hub page."""
        notes = snd.notes()
        sound = notes.sound(unit.kind, unit.label)
        text = crs.content()
        parts: list[tuple[str, str]] = []
        if sound is not None and sound.made:
            parts.append(("How it is said", html.escape(sound.made)))
        if unit.kind == "tone":
            tip = text.listen.get(unit.label, "")
            if tip:
                parts.append(("What to listen for", html.escape(tip)))
        else:
            others = crs.instead(unit, self._course_record())
            for other in others:
                other_s = notes.sound(unit.kind, other)
                differ = notes.differ(unit.label, other)
                if other_s and differ:
                    parts.append((f"vs. {other_s.name}", html.escape(differ)))
        if not parts:
            return None
        box, bl = t.frame("tint", margins=(18, 10, 18, 12), spacing=5)
        box.setMinimumWidth(440)
        box.setMaximumWidth(680)
        for heading, body_html in parts:
            bl.addWidget(label(
                f"<b>{html.escape(heading)}:</b>&nbsp;&nbsp;{body_html}",
                10.5,
            ))
        fold = t.Fold(f"About {unit.name}", box, folded=not expanded, auto=False)
        fold.setMaximumWidth(680)
        return fold

    def _start_unit_drill(self, unit: crs.Unit, *, return_to: str = "course") -> None:
        """Launch straight into a unit's active drill stage (Hearing first, then Saying once
        Hearing is passed) instead of stopping on a Hearing-vs-Saying choice hub."""
        open_can_say = self.speaking_possible()
        mic_can_say = self.speaking_possible() if self.course_step else self.can_listen()
        if not crs.is_open(self.store, unit, can_say=open_can_say):
            if self.course_step:
                self._finish_course_step()
            return
        self.course_unit = unit
        self._course_return_to = return_to
        p = crs.progress(self.store, unit)
        if not p.hearing_passed:
            self.course_hearing(unit)
        elif mic_can_say and not p.saying_passed:
            self.course_saying(unit)
        elif self.course_step:
            self._finish_course_step()
        else:
            self.render_unit(unit)

    def _stop_course_run(self, ran: str = "") -> None:
        """Stop an active course hearing or saying run and return cleanly."""
        run = self.course_run
        if self.course_step:
            self._finish_course_step()
            return
        if not ran and run is not None and run.asked:
            answered = len(run.asked)
            if self.page == "course-hear" and (self.course_ask is None or self.course_ask.given is None):
                answered = max(0, answered - 1)
            elif self.page == "course-say" and self.drill_answer is None:
                answered = max(0, answered - 1)
            if answered:
                ran = f"{run.right} of {answered} right just now"
        if run is None or run.unit is None or getattr(self, "_course_return_to", "course") == "course":
            self.render_course(ran=ran)
        else:
            self.render_unit(run.unit, ran=ran)

    def render_course(self, back: str | None = None, ran: str = "") -> None:
        if back:
            self.course_back = back
        self._enter_page("course")
        self.course_step = False
        self.course_run, self.course_ask = None, None
        self._course_return_to = "course"
        record = self._course_record()
        open_can_say = self.speaking_possible()
        mic_can_say = self.can_listen()
        units = crs.tone_units() + crs.sound_units(self.store, record)
        state = {u: crs.progress(self.store, u) for u in units}
        done = sum(p.passed for p in state.values())
        self._top(
            "Pronunciation  ·  Course",
            ran or f"{done} of {plural(len(units), 'lesson')} passed",
            progress=done / len(units),
        )
        lay = self._page(margins=(26, 20, 26, 20), max_width=NARROW)
        lay.setSpacing(2)
        self._pronunciation_tabs(lay, "course", self.course_back)
        widths = (70, None, 90, 90, 74, 24)

        for title, group in (("Tones", units[: len(crs.TONES)]), ("Sounds", units[len(crs.TONES):])):
            if not group:
                continue
            lay.addSpacing(10)
            lay.addWidget(t.section(title))
            lay.addWidget(column_heading(widths, ("", "", "HEARING", "SAYING", "", "")))
            for u in group:
                p, opened = state[u], crs.is_open(self.store, u, can_say=open_can_say)
                shape = t.ToneLine(u.tone, height=26) if u.tone in TONE_SHAPES else label("", wrap=False)
                name = self._unit_name_html(u) if opened else f"<span style='color:{MUTED}'>{html.escape(u.name)}</span>"
                notes_cell: QWidget = (
                    pill_button("Notes", lambda u=u: self.render_unit(u)) if opened else label("", wrap=False)
                )
                cells = [
                    shape,
                    label(name, 14, bold=True, wrap=False),
                    label(stage_html(p.heard, crs.HEAR_LAST, p.hearing_passed) if opened else "", 11, wrap=False),
                    label(stage_html(p.said, crs.SAY_LAST, p.saying_passed) if opened else "", 11, wrap=False),
                    notes_cell,
                    label(tick(True) if p.passed else "", 13, wrap=False),
                ]
                row = list_row(
                    cells, widths,
                    (lambda u=u: self._start_unit_drill(u, return_to="course")) if opened else (lambda: None),
                    skip_transparent={4} if opened else (),
                )
                if not opened:
                    row.setObjectName("lockedRow")
                    row.setCursor(Qt.ArrowCursor)
                lay.addWidget(row)
        left = crs.untried(record)
        lay.addSpacing(10)
        lay.addWidget(t.section("Sounds not yet said"))
        if left:
            names = ", ".join(html.escape(u.name) for u in left[:12]) + (", …" if len(left) > 12 else "")
            cells = [label(f"<b>{len(left)}</b>", 14, wrap=False), label(names, 11.5, MUTED)]
            check_row = list_row(cells, (70, None), self.course_check if mic_can_say else (lambda: None))
            if not mic_can_say:
                check_row.setObjectName("lockedRow")
                check_row.setCursor(Qt.ArrowCursor)
            lay.addWidget(check_row)
        else:
            lay.addWidget(label(tick(True), 13))
        lay.addStretch(1)

        def go_back(_=False):
            self._go_from_subpage(self.course_back)

        nxt = crs.current(self.store, can_say=open_can_say, record=record)
        buttons = [self._button("Back", go_back)]
        if nxt is not None:
            p_nxt = state.get(nxt) or crs.progress(self.store, nxt)
            stage_label = "Hearing" if not p_nxt.hearing_passed else "Saying"
            self.primary = lambda nxt=nxt: self._start_unit_drill(nxt, return_to="course")
            buttons.append(self._button(f"{nxt.name} · {stage_label}  ⏎", self.primary, primary=True))
        elif left and mic_can_say:
            self.primary = self.course_check
            buttons.append(self._button("Sounds not yet said  ⏎", self.course_check, primary=True))
        else:
            self.primary = go_back
            buttons[0] = self._button("Back  ⏎", go_back, primary=True)
        self._set_footer(buttons)

    def render_course_step(self) -> None:
        unit = self.session.course_lesson()
        if unit is None:
            self.session.finish_course()
            self.render()
            return
        self.course_step, self.course_dosed = True, False
        self._start_unit_drill(unit, return_to="round")

    def _finish_course_step(self) -> None:
        self.course_step = False
        self.course_run, self.course_ask = None, None
        self.session.finish_course()
        self.render()

    def render_unit(self, unit: crs.Unit, ran: str = "") -> None:
        open_can_say = self.speaking_possible()
        mic_can_say = self.can_listen()
        if not crs.is_open(self.store, unit, can_say=open_can_say):
            return
        self._enter_page("unit")
        self.course_unit, self.course_run, self.course_ask = unit, None, None
        self._course_return_to = "unit"
        if mic_can_say and not self.quiet and self.hearing is not None:
            self.hearing.warm()
        p = crs.progress(self.store, unit)
        notes = snd.notes()
        sound = notes.sound(unit.kind, unit.label)
        units = crs.tone_units() + crs.sound_units(self.store, self._course_record())
        place = f"Lesson {units.index(unit) + 1} of {len(units)}" if unit in units else ""
        self._top(
            "Course",
            ran or "  ·  ".join(x for x in (place, "passed" if p.passed else "") if x),
            progress=None if self.course_step else 0,
        )
        lay = self._page(max_width=NARROW)
        head = QHBoxLayout()
        head.setSpacing(22)
        if unit.tone in TONE_SHAPES:
            line = t.ToneLine(unit.tone, height=64)
            line.setFixedWidth(130)
            head.addWidget(line, 0, Qt.AlignVCenter)
        head.addWidget(
            label(self._unit_name_html(unit), 30 if unit.kind == "tone" else 34, bold=True, wrap=False),
            0, Qt.AlignVCenter,
        )
        head.addStretch(1)
        stand = (
            f"<span style='color:{MUTED}'>Hearing</span>&nbsp;&nbsp;"
            f"{stage_html(p.heard, crs.HEAR_LAST, p.hearing_passed)}"
            f"<span style='color:{MUTED}'>&nbsp;&nbsp;&nbsp;&nbsp;Saying</span>&nbsp;&nbsp;"
            f"{stage_html(p.said, crs.SAY_LAST, p.saying_passed)}"
        )
        head.addWidget(label(stand, 12, wrap=False), 0, Qt.AlignVCenter)
        lay.addLayout(head)
        text = crs.content()
        if unit.tone == crs.TONES[0]:
            lay.addSpacing(6)
            lay.addWidget(t.section("The five tones"))
            for para in text.intro.split("\n\n"):
                body = "<br>".join(html.escape(line) for line in para.strip().splitlines())
                lay.addWidget(label(body, 13))
            row = QHBoxLayout()
            row.setSpacing(8)
            for n in ("1", "2", "3", "4", "5"):
                if not self._has_human_audio("tone", n):
                    continue
                hz, pin, _ = TONE_EXAMPLES[n]
                row.addWidget(pill_button(
                    f"▶   {hz} {pin}",
                    lambda n=n: self._speech_play("tone", n, human_only=True),
                    colour=TONE_COLOURS[int(n)],
                    hanzi_font=self.hanzi_font,
                ))
            row.addStretch(1)
            lay.addLayout(row)
        if sound is not None:
            lay.addSpacing(6)
            lay.addWidget(t.section("How it is said"))
            lay.addWidget(label(html.escape(sound.made), 13))
        if unit.kind == "tone":
            lay.addSpacing(6)
            lay.addWidget(t.section("The first tone" if unit.tone == crs.TONES[0] else "What to listen for"))
            lay.addWidget(label(html.escape(text.listen.get(unit.label, "")), 13))
        else:
            others = crs.instead(unit, self._course_record())
            if others:
                lay.addSpacing(6)
                lay.addWidget(t.section("Said in its place"))
                names = [notes.sound(unit.kind, other).name for other in others]
                wide = max(QFontMetrics(t.font(15, bold=True)).horizontalAdvance(n) for n in names) + 8
                for other, name in zip(others, names):
                    differ = notes.differ(unit.label, other)
                    row = QHBoxLayout()
                    row.setSpacing(18)
                    cell = label(html.escape(name), 15, bold=True, wrap=False)
                    cell.setFixedWidth(wide)
                    row.addWidget(cell, 0, Qt.AlignTop)
                    row.addWidget(label(html.escape(differ), 12.5), 1)
                    lay.addLayout(row)
        clips = crs.examples(unit)
        if clips:
            lay.addSpacing(6)
            lay.addWidget(t.section("Examples"))
            grid = QGridLayout()
            grid.setHorizontalSpacing(18)
            grid.setVerticalSpacing(6)
            for i, clip in enumerate(clips):
                cells = t.on_baseline([
                    label(hanzi_html(clip.hanzi, clip.pinyin), 24, family=self.hanzi_font, wrap=False),
                    label(pinyin_html(clip.pinyin), 14, wrap=False),
                ])
                for column, cell in enumerate(cells):
                    grid.addWidget(cell, i, column)
                grid.addWidget(self._audio_button("file", str(clip.path), shortcut=False), i, 2)
            grid.setColumnStretch(3, 1)
            lay.addLayout(grid)
            self.audio_refs = [("file", str(c.path)) for c in clips]
        lay.addStretch(1)
        hear_next = not p.hearing_passed
        say_next = p.hearing_passed and not p.saying_passed and mic_can_say
        if self.course_step and self.course_dosed:
            hear_next = say_next = False
        leave = (lambda _=False: self._finish_course_step()) if self.course_step else (lambda _=False: self.render_course())
        start_hear = lambda _=False: self.course_hearing(unit)
        start_say = lambda _=False: self.course_saying(unit)
        buttons: list[QPushButton] = []
        if hear_next:
            if not self.course_step:
                buttons.append(self._button("Back to the course", leave))
            buttons.append(self._button("Start hearing  ⏎", start_hear, primary=True))
            self.primary = start_hear
        elif say_next:
            if not self.course_step:
                buttons.append(self._button("Back to the course", leave))
            buttons.append(self._button("Practise hearing  ·  H", start_hear))
            buttons.append(self._button("Start saying  ⏎", start_say, primary=True))
            self.primary = start_say
        else:
            buttons.append(self._button("Practise hearing  ·  H", start_hear))
            if mic_can_say:
                buttons.append(self._button("Practise saying", start_say))
            back_name = "Next  ⏎" if self.course_step else "Back to the course  ⏎"
            buttons.append(self._button(back_name, leave, primary=True))
            self.primary = leave
        self._set_footer(buttons)

    # ------------------------------------------------------------ course hearing
    def course_hearing(self, unit: crs.Unit | None = None) -> None:
        target = unit or self.course_unit
        if target is None or (unit is None and self.page != "unit"):
            return
        self.course_unit = target
        self.course_run = CourseRun(target, "hear", crs.RUN)
        self._course_next_question()

    def _course_next_question(self) -> None:
        run = self.course_run
        q = None
        if run is not None and len(run.asked) < run.total:
            q = crs.question(self.store, run.unit, self._course_record(), avoid=set(run.asked))
        if q is None:
            if run is not None:
                self.course_dosed = True
                if self.course_step:
                    self._finish_course_step()
                    return
                ran = f"{run.right} of {len(run.asked)} right just now" if run.asked else ""
                if getattr(self, "_course_return_to", "course") == "course":
                    self.render_course(ran=ran)
                else:
                    self.render_unit(run.unit, ran=ran)
            return
        run.asked.append(q.clip.word_id)
        self.course_ask = CourseAsk(q)
        self._enter_page("course-hear")
        self.audio_refs = [("file", str(q.clip.path))]
        self._show_course_question()
        if not self.quiet:
            self.speech.play(*self.audio_refs[0])

    @staticmethod
    def _choice_key(q: crs.Question, i: int) -> str:
        """Key for a choice: a tone digit ("1" to "5") for tone units, or 1-based index for sound units."""
        return q.choices[i].key if q.unit.kind == "tone" else str(i + 1)

    def _show_course_question(self) -> None:
        a, run = self.course_ask, self.course_run
        q = a.question
        n = len(run.asked)
        done = a.given is not None
        self._top(
            f"Course  ·  {q.unit.name}",
            f"{n} of {run.total}  ·  {run.right} right" if done or n > 1 else f"{n} of {run.total}",
            progress=(n - (0 if done else 1)) / run.total,
        )
        lay = self._page(margins=(44, 36, 44, 36), max_width=980)
        lay.addStretch(1)
        ask = (
            "Which tone is the second syllable in?" if q.unit.tone == 5
            else "Which tone do you hear?" if q.unit.kind == "tone"
            else "Which sound do you hear?"
        )
        lay.addWidget(label(ask, 14, align=Qt.AlignCenter))
        lay.addSpacing(6)
        self._centred(lay, self._audio_button(*self.audio_refs[0]))
        lay.addSpacing(10)
        if done:
            clip = q.clip
            lay.addWidget(label(hanzi_html(clip.hanzi, clip.pinyin), 60, family=self.hanzi_font,
                                align=Qt.AlignCenter, wrap=False))
            lay.addWidget(label(pinyin_html(clip.pinyin), 24, align=Qt.AlignCenter, wrap=False))
            drawn = clip_pitch(clip) if q.unit.kind == "tone" else ""
            self.course_pitch = label(drawn, 12.5, align=Qt.AlignCenter) if drawn else None
            if self.course_pitch is not None:
                lay.addSpacing(6)
                lay.addWidget(self.course_pitch)
        else:
            self.course_pitch = None
            lay.addSpacing(40)
        lay.addSpacing(10)
        row = t.Flow(8, centre=True)
        for i, choice in enumerate(q.choices):
            b = QPushButton(f"{self._choice_key(q, i)}   {choice.name}")
            b.setObjectName("choice")
            b.setFocusPolicy(Qt.NoFocus)
            b.setFont(t.font(12, bold=True))
            colour = TONE_COLOURS[int(choice.key)] if q.unit.kind == "tone" else INK
            if done and choice.key == q.answer:
                b.setText(f"{b.text()}   ✓")
                b.setStyleSheet(f"color: {colour}; border: 2px solid {INK};")
            elif done and choice.key == a.given:
                b.setText(f"{b.text()}   ✗")
                b.setStyleSheet(f"color: {colour}; border: 2px dashed {MUTED};")
            else:
                b.setStyleSheet(f"color: {colour};")
            if not done:
                b.setCursor(Qt.PointingHandCursor)
                b.clicked.connect(lambda _=False, key=choice.key: self._course_answer(key))
            row.addWidget(b)
        lay.addLayout(row)
        if done and a.given != q.answer:
            other = crs.example(q.unit, a.given, q.clip.voice)
            if other is not None:
                lay.addSpacing(8)
                name = next(c.name for c in q.choices if c.key == a.given)
                b = pill_button(
                    f"▶   {name}:  {other.hanzi} {other.pinyin}",
                    lambda f=str(other.path): self.speech.play("file", f),
                    hanzi_font=self.hanzi_font,
                )
                self._centred(lay, b)
        p_now = crs.progress(self.store, q.unit)
        first_ever = (n == 1 and not done and not p_now.heard and not p_now.said)
        notes_fold = self._unit_notes_fold(q.unit, expanded=first_ever)
        if notes_fold is not None:
            lay.addSpacing(12)
            self._centred(lay, notes_fold)
        lay.addStretch(2)
        stop = self._button("Skip" if self.course_step else "Stop", lambda _=False: self._stop_course_run())
        if not done:
            self.primary = None
            self._set_footer([stop])
            return
        buttons = [stop]
        if crs.voices_of(q.clip, q.unit):
            buttons.append(self._button("Another voice", self._course_another_voice))
        last = len(run.asked) >= run.total
        self.primary = self._course_next_question
        buttons.append(self._button("Done  ⏎" if last else "Next  ⏎", self._course_next_question, primary=True))
        self._set_footer(buttons)

    def _course_key(self, n: int) -> None:
        a = self.course_ask
        if a is None or a.given is not None:
            return
        q = a.question
        for i, choice in enumerate(q.choices):
            if self._choice_key(q, i) == str(n):
                self._course_answer(choice.key)
                return

    def _course_answer(self, key: str) -> None:
        a = self.course_ask
        if a is None or a.given is not None or self.page != "course-hear":
            return
        a.given = key
        is_right = key == a.question.answer
        self.store.record_course(a.question.unit.id, "hear", a.question.clip.file, key, is_right)
        self.course_run.right += is_right
        self._show_course_question()
        if not self.quiet:
            self.speech.play(*self.audio_refs[0])

    def _course_another_voice(self) -> None:
        a = self.course_ask
        others = crs.voices_of(a.question.clip, a.question.unit) if a is not None and a.given is not None else []
        if others:
            a.voice = (a.voice + 1) % len(others)
            self.audio_refs = [("file", str(others[a.voice].path))]
            if self.course_pitch is not None:
                drawn = clip_pitch(others[a.voice])
                if drawn:
                    self.course_pitch.setText(drawn)
            self.speech.play(*self.audio_refs[0])

    # ------------------------------------------------------------ course saying
    def course_saying(self, unit: crs.Unit | None = None) -> None:
        target = unit or self.course_unit
        if target is None or (unit is None and self.page != "unit") or not self.can_listen():
            return
        self.course_unit = target
        if not self.quiet and self.hearing is not None:
            self.hearing.warm()
        self.course_run = CourseRun(target, "say", crs.SAY_RUN)
        self._course_next_word()

    def course_check(self) -> None:
        if self.page != "course" or not self.can_listen():
            return
        if not self.quiet and self.hearing is not None:
            self.hearing.warm()
        self._course_return_to = "course"
        self.course_run = CourseRun(None, "say", crs.SAY_RUN)
        self._course_next_word()

    def _course_next_word(self) -> None:
        run = self.course_run
        if run is None:
            return
        clip, self.course_new = None, []
        if len(run.asked) < run.total:
            if run.unit is None:
                found = crs.check_next(self.store, self._course_record(), avoid=set(run.asked))
                if found:
                    clip, self.course_new = found
            else:
                clip = crs.say_next(self.store, run.unit, avoid=set(run.asked))
        if clip is None:
            if self.course_step:
                self.course_dosed = True
                self._finish_course_step()
                return
            ran = f"{run.right} of {len(run.asked)} right just now" if run.asked else ""
            if run.unit is None or getattr(self, "_course_return_to", "course") == "course":
                self.render_course(ran=ran)
            else:
                self.course_dosed = True
                self.render_unit(run.unit, ran=ran)
            return
        run.asked.append(clip.word_id)
        run.current_right = None
        self._enter_page("course-say")
        self.drill, self.drill_answer, self.drill_on = self.store.word(clip.word_id), None, False
        unit = run.unit
        self.drill_focus = (unit.kind, unit.label) if unit is not None and unit.kind != "tone" else None
        self.audio_refs = [("file", str(clip.path))]
        if not self.quiet and self._start_mic():
            self.drill_on = True
        self._show_course_word()

    def _enter_on_course_say(self) -> None:
        if self._resume_mic_after_audio:
            self.speech.stop()
            self._resume_mic_from_audio()
            return
        if self.drill_on and self.mic is not None and self.mic.cutter.speaking:
            self.mic.flush()

    def _show_course_word(self) -> None:
        run, w = self.course_run, self.drill
        title = run.unit.name if run.unit else "Sounds not yet said"
        n = len(run.asked)
        said = self.drill_answer is not None
        self._speak_mic_label = None
        self._speak_mic_state = None
        self._top(f"Course  ·  {title}", f"{n} of {run.total}  ·  {run.right} right",
                  progress=(n - (0 if said else 1)) / run.total)
        lay = self._page(margins=(44, 36, 44, 36), max_width=WIDE)
        lay.addStretch(1)
        lay.addWidget(label(hanzi_html(w.hanzi, w.pinyin), 72, family=self.hanzi_font, align=Qt.AlignCenter, wrap=False))
        lay.addWidget(label(pinyin_html(w.pinyin), 28, align=Qt.AlignCenter, wrap=False))
        lay.addWidget(label(html.escape("; ".join(w.meanings[:2])), 12, MUTED, align=Qt.AlignCenter))
        lay.addSpacing(6)
        self._centred(lay, self._audio_button(*self.audio_refs[0]))
        if not said:
            lay.addSpacing(10)
            mic_bar = QFrame()
            mic_bar.setObjectName("micbar")
            ml = QHBoxLayout(mic_bar)
            ml.setContentsMargins(16, 8, 14, 8)
            ml.setSpacing(14)
            self._speak_mic_label = label("", 10, INK, wrap=False)
            ml.addWidget(self._speak_mic_label, 0, Qt.AlignVCenter)
            ml.addWidget(pill_button("Switch mic  ·  S", self.open_settings), 0, Qt.AlignVCenter)
            self._centred(lay, mic_bar)
        guide = self._sound_guide_widget([w.pinyin], folded=False)
        if guide is not None:
            lay.addSpacing(10)
            self._centred(lay, guide)
        lay.addSpacing(10)
        holder = QWidget()
        self.drill_lay = QVBoxLayout(holder)
        self.drill_lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(holder)
        if run.unit is not None:
            p_now = crs.progress(self.store, run.unit)
            notes_fold = self._unit_notes_fold(run.unit, expanded=(n == 1 and not said and not p_now.said))
            if notes_fold is not None:
                lay.addSpacing(10)
                self._centred(lay, notes_fold)
        lay.addStretch(2)
        buttons = [self._button("Skip" if self.course_step else "Stop", lambda _=False: self._stop_course_run())]
        if said:
            buttons.append(self._button("Say again  ·  ⌫", self._drill_start))
            last = len(run.asked) >= run.total
            buttons.append(self._button("Done  ⏎" if last else "Next  ⏎", self._course_next_word, primary=True))
            self.primary = self._course_next_word
        elif self.drill_on:
            buttons.append(self._button("Skip word", self._course_next_word))
            self.primary = self._enter_on_course_say
        else:
            buttons.append(self._button("Skip word", self._course_next_word))
            buttons.append(self._button("Say it  ⏎", self._drill_start, primary=True))
            self.primary = self._drill_start
        self._set_footer(buttons)
        self._show_drill()
        if not said:
            self._refresh_speaking_mic_bar(listening=self.drill_on and not self.quiet, paused=self._resume_mic_after_audio)

    def _course_said(self) -> None:
        """Record a course word attempt and update `run.right` without double-counting retries."""
        run, r = self.course_run, self.drill_answer
        if run is None or r is None or r.said is None:
            return
        if run.unit is None:
            is_right, unit = r.said.right(tones=False), crs.CHECK
        else:
            is_right, unit = crs.say_right(run.unit, r.said), run.unit.id
        self.store.record_course(unit, "say", r.word.id, r.pinyin, is_right)
        if run.current_right is None:
            run.right += int(is_right)
        elif run.current_right != is_right:
            run.right += 1 if is_right else -1
        run.current_right = is_right
        self._show_course_word()

    def _course_rows(self, r: Answer) -> list[tuple[str, None, str]]:
        rows = [row for row in self._mark_rows(r) if row[0] in ("Heard", "Pitch")]
        unit = self.course_run.unit if self.course_run else None
        if unit is not None and unit.kind == "tone":
            marks = []
            for sounds, said in zip(ph.word_sounds(r.word.pinyin) or [], r.said.syllables if r.said else []):
                if sounds.tone == unit.tone and len(said.tones) == 5:
                    ok, likely = crs.say_tone_eval(unit.tone, said)
                    marks.append(f"{tick(ok)}<span style='color:{MUTED}'>&nbsp;&nbsp;{math.floor(100 * likely)}%</span>")
            rows.insert(0, ("This tone", None, "&nbsp;&nbsp;&nbsp;&nbsp;".join(marks)))
        elif unit is not None:
            focus = self._focus_row(r)
            if focus is not None:
                rows.insert(0, focus)
        else:
            marks = [
                f"<b>{html.escape(u.name)}</b>&nbsp;&nbsp;{mark}"
                for u in self.course_new if (mark := self._sound_mark(r, u.kind, u.label))
            ]
            if marks:
                rows.insert(0, ("New sounds", None, "&nbsp;&nbsp;&nbsp;&nbsp;".join(marks)))
        return rows

    # ------------------------------------------------------------ tone mistakes
    def show_tone_mistakes(self) -> None:
        if back := self._pronunciation_from():
            self.render_tone_mistakes(back=back)

    def render_tone_mistakes(self, back: str | None = None) -> None:
        if back:
            self.tones_back = back
        self._enter_page("tones")
        mistakes = self.store.tone_mistakes(self.store.study_day())
        self._top("Pronunciation  ·  Tone mistakes", f"last {TONE_MISTAKE_DAYS} days", progress=0)
        lay = self._page(margins=(26, 20, 26, 20), max_width=NARROW)
        lay.setSpacing(2)
        self._pronunciation_tabs(lay, "tones", self.tones_back)
        widths = (34, 96, 64, None, 72, 84)
        if mistakes:
            lay.addWidget(column_heading(widths, ("", "", "Tone", "Given / heard", "Wrong", "Right since")))
        else:
            lay.addSpacing(24)
            lay.addWidget(label(f"No tone mistakes in the last {TONE_MISTAKE_DAYS} days", 12, MUTED,
                                align=Qt.AlignCenter))
        for m in mistakes:
            w = self.store.word(m.word_id)
            play = QPushButton("▶")
            play.setObjectName("play")
            play.setFont(t.font(9))
            play.setFocusPolicy(Qt.NoFocus)
            play.setCursor(Qt.PointingHandCursor)
            play.clicked.connect(lambda _=False, wid=m.word_id: self._play_audio("word", wid))
            word = "".join(
                f"<span style='color:{TONE_COLOURS.get(m.expected.tone or 5) if i == m.index else MUTED}'>"
                f"{html.escape(c)}</span>" for i, c in enumerate(w.hanzi)
            )
            typed = "&nbsp;&nbsp; ".join(
                f"<span style='color:{TONE_COLOURS[tone]}'>{html.escape(py.mark(m.expected.base, tone))}</span>"
                f"&nbsp;<span style='color:{MUTED}'>×{n}</span>"
                for tone, n in sorted(m.typed.items(), key=lambda item: -item[1])
            )
            cells = [
                play,
                label(word, 20, family=self.hanzi_font, wrap=False),
                label(f"<span style='color:{TONE_COLOURS.get(m.expected.tone or 5)}'>"
                      f"{html.escape(m.expected.marked())}</span>", 13, wrap=False),
                label(typed, 13),
                label(f"{m.wrong} of {m.tries}", 10.5, wrap=False),
                label(str(m.right_since), 10.5, wrap=False),
            ]
            lay.addWidget(list_row(
                cells, widths,
                lambda wid=m.word_id: self.render_word(
                    wid, back=self.render_tone_mistakes,
                    title="Pronunciation  ·  Tone mistakes", count="", from_round=False,
                ),
                skip_transparent={0},
            ))
        lay.addStretch(1)

        def go_back():
            self._go_from_subpage(self.tones_back)

        self.primary = go_back
        self._set_footer([self._button("Back  ⏎", go_back, primary=True)])
