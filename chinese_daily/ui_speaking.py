"""Speaking test, live microphone listening, speech drills, and recording playback for LessonWindow."""

from __future__ import annotations

import html
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from . import microphone
from . import speaking
from . import theme as t
from .markup import NARROW, WIDE, Answer, hanzi_html, pinyin_html, pos_text
from .store import Word
from .theme import ACCENT, INK, MUTED, label
from .widgets import pill_button


class SpeakingMixin:
    """Speaking tests, utterance dispatch, speech drills, and recording playback."""

    def _stop_listening(self) -> None:
        if self.mic is not None and self.mic.listening:
            self.mic.stop()
        self.utterances, self.asking, self.drill_on = [], None, False
        self.matching, self.matched = {}, {}

    def _can_speak(self, words: list[Word]) -> bool:
        if not self.speaking_possible():
            return False
        for w in words:
            mem = self.store.memory(w.id)
            if mem is None or not mem.learned or not self.store.speakable(w.id):
                return False
        return True

    def _render_speaking_test(self, words: list[Word], what: str, shown: list[Word] | tuple = ()) -> None:
        self._card_top(f"{what}  ·  speaking")
        single = len(words) == 1
        alone = single and not shown
        lay = self._page(margins=(44, 36, 44, 36), max_width=NARROW if alone else WIDE)
        lay.addStretch(2)
        self.spoken = [None] * len(words)
        self.utterances, self.asking, self.say_views = [], None, []
        self.matching, self.matched = {}, {}
        self._speak_mic_label: QLabel | None = None
        row = QHBoxLayout()
        row.setSpacing(40)
        row.addStretch(1)
        for w in words:
            cell = QVBoxLayout()
            cell.setSpacing(4)
            hanzi = label(html.escape(w.hanzi), 96 if alone else 60, family=self.hanzi_font,
                          align=Qt.AlignCenter, wrap=False)
            cell.addWidget(hanzi)
            if w.same_hanzi and w.pos:
                cell.addWidget(label(html.escape(pos_text(w.pos)), 10.5, MUTED, align=Qt.AlignCenter))
            if self.prompt == "pinyin":
                cell.addWidget(label(pinyin_html(w.pinyin), 28 if alone else 20, align=Qt.AlignCenter, wrap=False))
            mark = self._link("✓   Again", lambda _=False, i=len(self.say_views): self._forget_word(i))
            mark.setFixedHeight(24)
            policy = mark.sizePolicy()
            policy.setRetainSizeWhenHidden(True)
            mark.setSizePolicy(policy)
            self._centred(cell, mark)
            meter = self._level_meter()
            policy = meter.sizePolicy()
            policy.setRetainSizeWhenHidden(True)
            meter.setSizePolicy(policy)
            self._centred(cell, meter)
            cell.addStretch(1)
            self.say_views.append((hanzi, mark, meter))
            row.addLayout(cell)
        for w in shown:
            cell = QVBoxLayout()
            cell.setSpacing(4)
            cell.addWidget(label(html.escape(w.hanzi), 60, MUTED, family=self.hanzi_font,
                                 align=Qt.AlignCenter, wrap=False))
            if w.pos:
                cell.addWidget(label(html.escape(pos_text(w.pos)), 10.5, MUTED, align=Qt.AlignCenter))
            cell.addWidget(label(pinyin_html(w.pinyin), 20, align=Qt.AlignCenter, wrap=False))
            cell.addStretch(1)
            row.addLayout(cell)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addSpacing(18)
        mic_bar = QFrame()
        mic_bar.setObjectName("micbar")
        ml = QHBoxLayout(mic_bar)
        ml.setContentsMargins(16, 8, 14, 8)
        ml.setSpacing(14)
        self._speak_mic_label = label("", 10, INK, wrap=False)
        ml.addWidget(self._speak_mic_label, 0, Qt.AlignVCenter)
        ml.addWidget(pill_button("Switch mic  ·  S", self.open_settings), 0, Qt.AlignVCenter)
        self._centred(lay, mic_bar)
        mic_notice = label("", 10.5, ACCENT, align=Qt.AlignCenter)
        mic_notice.hide()
        lay.addWidget(mic_notice)
        lay.addStretch(3)
        self.primary = self._enter_on_speaking
        again = [self._button("Again  ·  ⌫", self._say_again)] if not single else []
        self._set_footer(again + [self._check_button()])
        self._show_said()
        started_ok = True
        if not self.quiet and not self._start_mic():
            started_ok = False
            for _hanzi, _mark, meter in self.say_views:
                meter.setVisible(False)
            mic_notice.setText("Microphone unavailable — click Switch mic above or press Check to continue.")
            mic_notice.show()
        self._refresh_speaking_mic_bar(listening=started_ok and not self.quiet)

    def _refresh_speaking_mic_bar(self, listening: bool | None = None) -> None:
        lab = getattr(self, "_speak_mic_label", None)
        if lab is None:
            return
        try:
            desc, ok = microphone.active_description(self.settings.microphone)
            active = (self.mic is not None and self.mic.listening) if listening is None else listening
            status = "Listening" if active else ("Ready" if ok else "Unavailable")
            colour = "#2c9a4a" if active else (MUTED if ok else ACCENT)
            lab.setText(
                f"<span style='color:{colour}'>●</span>&nbsp;<b>Mic:</b>&nbsp;{html.escape(desc)}"
                f"&nbsp;<span style='color:{MUTED}'>({status})</span>"
            )
        except RuntimeError:
            self._speak_mic_label = None

    @staticmethod
    def _level_meter() -> QProgressBar:
        meter = QProgressBar()
        meter.setObjectName("progress")
        meter.setTextVisible(False)
        meter.setFixedSize(120, 6)
        meter.setRange(0, 100)
        return meter

    def _listening(self) -> bool:
        return (
            self.page == "lesson" and self.direction == "speak" and self.results is None
            and len(self.say_views) == len(self.spoken) > 0
        )

    def _saying(self) -> int | None:
        return next((i for i, heard in enumerate(self.spoken) if heard is None), None)

    def _show_said(self) -> None:
        now = self._saying()
        try:
            for i, (hanzi, mark, meter) in enumerate(self.say_views):
                hanzi.setStyleSheet(f"color:{INK if i == now or self.spoken[i] is not None else MUTED}")
                mark.setVisible(self.spoken[i] is not None)
                meter.setVisible(i == now)
                meter.setValue(0)
        except RuntimeError:
            self.say_views = []

    def _on_level(self, level: float, _speaking: bool) -> None:
        if self.ahead:
            return
        if getattr(self, "sidebar", None) is not None:
            self.sidebar.set_mic_level(level)
        try:
            if self.drill_on and self.drill_meter is not None:
                self.drill_meter.setValue(int(level * 100))
            elif self._listening() and self._saying() is not None:
                self.say_views[self._saying()][2].setValue(int(level * 100))
        except RuntimeError:
            self.say_views, self.drill_meter = [], None

    def _on_utterance(self, samples) -> None:
        if self.ahead:
            return
        if self._listening() or self.drill_on:
            self.utterances.append(samples)
            self._unwarn()
            self._unlock_check()
            self._judge_next()

    def _word_to_say(self) -> Word | None:
        if self.drill_on:
            return self.drill
        now = self._saying() if self._listening() else None
        return self.tested[now] if now is not None else None

    def _judge_next(self) -> None:
        w = self._word_to_say()
        if self.asking is None and w is not None and self.utterances:
            samples = self.utterances.pop(0)
            alike = self._alike_unsaid() if not self.drill_on else []
            if len(alike) < 2:
                self.asking = self.hearing.ask(samples, w.pinyin, w.id, hanzi=w.hanzi)
                return
            self.matching, self.matched = {}, {}
            for i in alike:
                first = next(iter(self.matching), None)
                self.matching[self.hearing.ask(
                    samples, self.tested[i].pinyin, self.tested[i].id,
                    same_as=first, log=False, hanzi=self.tested[i].hanzi,
                )] = i
            self.asking = next(iter(self.matching))

    def _alike_unsaid(self) -> list[int]:
        now = self._saying()
        if now is None:
            return []
        return [now] + [
            i for i, heard in enumerate(self.spoken)
            if heard is None and i != now and self.tested[i].hanzi == self.tested[now].hanzi
        ]

    def _take_match(self) -> tuple[int, speaking.Heard, int]:
        tones = self.settings.test_tones
        order = list(self.matching)
        best = max(
            order,
            key=lambda k: (
                self.matched[k].found,
                self.matched[k].score(tones),
                self.matched[k].sureness(tones),
                -order.index(k),
            ),
        )
        place, heard = self.matching[best], self.matched[best]
        self.hearing.log_answer(best, [k for k in order if k != best])
        self.matching, self.matched = {}, {}
        return best, heard, place

    def _on_heard(self, n: int, heard: speaking.Heard) -> None:
        if self.ahead:
            return
        place = None
        if n in self.matching:
            self.matched[n] = heard
            if len(self.matched) < len(self.matching):
                return
            n, heard, place = self._take_match()
        elif n != self.asking:
            return
        self.asking = None
        if self.drill_on:
            if heard.found:
                word = self.drill
                self._stop_listening()
                self.drill_answer = self._grade_said(word, (heard, self.hearing.files.get(n, "")), 0)
                if self.page == "course-say":
                    self._course_said()
                else:
                    self._show_drill()
            else:
                self._judge_next()
            return
        now = self._saying() if self._listening() else None
        if now is None:
            return
        if heard.found:
            self.spoken[now if place is None else place] = (heard, self.hearing.files.get(n, ""))
            self._show_said()
        if self._saying() is None:
            self._check()
        else:
            self._judge_next()

    def _on_failed(self, n: int, _message: str) -> None:
        """Handle speech-recognition failure without permanently bricking speech or hijacking course pages."""
        if n != self.asking and n not in self.matching:
            return
        self._stop_listening()
        if self.ahead:
            return
        if self.page == "course-say":
            run = self.course_run
            msg = "Speech recognition failed — try again"
            if run is not None and run.unit is not None:
                self.render_unit(run.unit, ran=msg)
            else:
                self.render_course(ran=msg)
            return
        if self.page == "sound":
            self._show_drill_message("Speech recognition failed — try again.")
            return
        self.deaf = True
        if self.isVisible():
            started = self.started
            self.prepare()
            if started and not self.started and self.session is not None and self.session.queue:
                self.started = True
                self.render()

    def _grade_said(self, w: Word, heard: tuple[speaking.Heard, str] | None, ms: int) -> Answer:
        said, recording = heard or (None, "")
        tones = self.settings.test_tones
        res = said.check(tones) if said else None
        return Answer(
            word=w, pinyin=said.numbered() if said else "", check=res,
            pinyin_ok=bool(res and res.all_ok), pinyin_half=bool(res and res.sounds_ok and not res.all_ok),
            meaning_asked=False, meaning="", meaning_ok=1.0, ms=ms, direction="speak",
            prompt=self.prompt, said=said, tones=tones, recording=recording,
        )

    def _enter_on_speaking(self) -> None:
        if self.mic is not None and self.mic.cutter.speaking:
            self.mic.flush()
        elif self.asking is None and not self.utterances:
            self._check_by_hand()

    def _forget_word(self, i: int) -> None:
        if self._listening() and 0 <= i < len(self.spoken) and self.spoken[i] is not None:
            self.spoken[i] = None
            self.utterances, self.asking = [], None
            self.matching, self.matched = {}, {}
            self._unwarn()
            self._show_said()

    def _say_word_again(self, i: int) -> None:
        results = self.results
        if (
            results is None or self.page != "lesson" or not 0 <= i < len(results)
            or results[i].direction != "speak" or not self.speaking_possible()
        ):
            return
        self.speech.stop()
        self.resay = (i, results, self.tested)
        self.results, self.tested, self.inputs = None, [results[i].word], []
        self.shown_at, self.warned = time.monotonic(), False
        self.audio_refs = []
        self._render_speaking_test(self.tested, "Again")

    # ------------------------------------------------------------ drill (explainer / sound / course-say)
    def _drill_box(self, lay: QVBoxLayout, w: Word) -> list[QPushButton]:
        if not self._can_speak([w]):
            return []
        self.drill, self.drill_answer, self.drill_on = w, None, False
        holder = QWidget()
        self.drill_lay = QVBoxLayout(holder)
        self.drill_lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(holder)
        return [self._button("Say it  ·  ⌫", self._drill_start)]

    def _drill_start(self) -> None:
        if self.drill is None or self.drill_on or self.page not in ("lesson", "sound", "course-say"):
            return
        self.speech.stop()
        self._stop_listening()
        self.drill_answer, self.drill_on = None, True
        if not self.quiet and not self._start_mic():
            self.drill_on = False
            self._show_drill_message("Microphone unavailable.")
            return
        self._show_drill()

    def _show_drill_message(self, message: str) -> None:
        lay = self.drill_lay
        if lay is None:
            return
        try:
            while lay.count():
                item = lay.takeAt(0)
                if item.widget():
                    item.widget().hide()
                    item.widget().deleteLater()
            self.drill_meter = None
            box, bl = t.frame("tint", margins=(20, 12, 20, 12), spacing=4)
            bl.addWidget(label(html.escape(message), 11, MUTED))
            lay.addWidget(box)
        except RuntimeError:
            self.drill_lay = None

    def _show_drill(self) -> None:
        lay = self.drill_lay
        if lay is None:
            return
        try:
            while lay.count():
                item = lay.takeAt(0)
                if item.widget():
                    item.widget().hide()
                    item.widget().deleteLater()
            self.drill_meter = None
            if self.drill_on:
                self.drill_meter = self._level_meter()
                box, bl = t.frame("tint", margins=(20, 14, 20, 14), spacing=6)
                bl.addWidget(self.drill_meter)
                lay.addWidget(box)
            elif self.drill_answer is not None:
                r = self.drill_answer
                if self.page == "course-say":
                    rows = self._course_rows(r)
                else:
                    rows = self._mark_rows(r)
                    focus = self._focus_row(r)
                    if focus is not None:
                        rows.insert(1, focus)
                if self.page == "sound":
                    rows.insert(0, (
                        "Said", None,
                        f"<span style='font-family:\"{self.hanzi_font}\"'>{hanzi_html(r.word.hanzi, r.word.pinyin)}</span>"
                        f"&nbsp;&nbsp;{pinyin_html(r.word.pinyin)}",
                    ))
                lay.addWidget(self._marks_box(rows, None, self._mine_buttons(r, shortcut=True), True))
        except RuntimeError:
            self.drill_lay = None

    # ------------------------------------------------------------ recordings
    def _mine_buttons(self, r: Answer, shortcut: bool = False) -> list[QPushButton]:
        if r.said is None or not r.recording:
            return []
        out = [pill_button(
            "▶   My recording  ·  P" if shortcut else "▶   My recording",
            lambda rec=r.recording: self.speech.play_files([rec]),
        )]
        hanzi = r.word.hanzi
        if len(hanzi) > 1 and len(hanzi) == len(r.said.syllables):
            for ch, s in zip(hanzi, r.said.syllables):
                out.append(pill_button(
                    f"▶   {ch}",
                    lambda rec=r.recording, s=s: self._play_part(rec, s.start, s.end),
                    hanzi_font=self.hanzi_font,
                ))
        return out

    def _play_part(self, recording: str, start: float, end: float) -> None:
        cut = microphone.part(recording, start, end)
        if cut:
            self.speech.play_files([cut])

    def _say_again(self) -> None:
        if self.page != "lesson" or self.direction != "speak" or self.session.current().kind != "test":
            return
        if self.results is not None:
            if any(r.direction == "speak" for r in self.results):
                self.results = None
                self.render()
        elif self._listening():
            self.spoken = [None] * len(self.spoken)
            self.utterances, self.asking = [], None
            self.matching, self.matched = {}, {}
            self.mic.cutter.reset()
            self._unwarn()
            self._show_said()

    def play_mine(self) -> None:
        """P: play recordings from the current page (or looked-back speaking result)."""
        if self.ahead:
            answers = self.looked_at.results if (self.looked_at is not None and self.looked_at.results) else []
        elif self.page in ("sound", "course-say"):
            answers = [self.drill_answer] if self.drill_answer is not None else []
        elif self.page == "lesson":
            answers = [self.drill_answer] if self.drill_answer is not None else (self.results or [])
        else:
            return
        files = [r.recording for r in answers if r.recording]
        if files:
            self.speech.play_files(files)
