"""Speaking test, live microphone listening, speech drills, and recording playback for LessonWindow."""

from __future__ import annotations

import html
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from . import microphone
from . import sounds as snd
from . import speaking
from . import theme as t
from .markup import NARROW, WIDE, Answer, hanzi_html, pinyin_html, pos_text
from .session import WELL_LEARNED
from .store import Word
from .theme import ACCENT, INK, MUTED, label
from .widgets import pill_button

# Speaking consolidation below which speaking tests offer a Listen button (90%, four right days).
SPEAK_LISTEN_UNTIL = WELL_LEARNED
MIC_RESUME_TAIL_MS = 150  # brief post-playback pause so speaker echo settles before reopening the mic


class SpeakingMixin:
    """Speaking tests, utterance dispatch, speech drills, and recording playback."""

    def _cancel_mic_resume(self) -> None:
        self._resume_mic_after_audio = False
        for name in ("_mic_resume_timer", "_mic_fallback_timer"):
            timer = getattr(self, name, None)
            if timer is not None:
                timer.stop()

    def _stop_listening(self) -> None:
        self._cancel_mic_resume()
        if self.mic is not None and self.mic.listening:
            self.mic.stop()
        self.utterances, self.asking, self.drill_on = [], None, False
        self.matching, self.matched = {}, {}
        self._speak_heard_speaking = False
        self._speak_missed_hint = False

    def _speaking_has_listen(self, w: Word) -> bool:
        """Whether a speaking test of `w` offers a Listen button (human recording required; never TTS)."""
        return (
            self.store.memory(w.id, "speak").consolidation < SPEAK_LISTEN_UNTIL
            and self._has_human_audio("word", w.id)
        )

    def _sound_guide_widget(self, pinyins: list[str], *, folded: bool = False) -> QWidget | None:
        """Compact articulation card for unfamiliar Mandarin consonants/finals in `pinyins`."""
        tips = snd.alien_tips(pinyins)
        if not tips:
            return None
        box, bl = t.frame("tint", margins=(18, 10, 18, 12), spacing=4)
        box.setMinimumWidth(440)
        box.setMaximumWidth(640)
        if not folded:
            bl.addWidget(t.section("Sound guide"))
        for name, tip in tips:
            bl.addWidget(label(
                f"<b>{html.escape(name)}</b>&nbsp;&nbsp;<span style='color:{INK}'>{html.escape(tip)}</span>",
                10,
            ))
        if folded:
            fold = t.Fold("Sound guide", box, folded=True, auto=False)
            fold.setMaximumWidth(640)
            return fold
        return box

    def _pause_mic_for_audio(self) -> bool:
        """Pause an active speaking/course-say microphone while reference audio plays so speaker echo
        does not trigger recording, arming auto-resume after playback finishes."""
        was_active = self.mic is not None and (self.mic.listening or self._resume_mic_after_audio)
        if was_active:
            self.mic.stop()
            self._resume_mic_after_audio = True
            self._mic_resume_timer.stop()
            self._mic_fallback_timer.start()
            self._refresh_speaking_mic_bar(listening=False, paused=True)
        return was_active

    def _listen_in_speaking(self, word_id: str) -> None:
        """Play a word's reference audio during a speaking test, pausing the mic to prevent speaker echo."""
        if not self._listening():
            return
        guide_fold = getattr(self, "_speak_guide_fold", None)
        if guide_fold is not None:
            try:
                guide_fold.set_folded(False)
            except RuntimeError:
                self._speak_guide_fold = None
        was_active = self._pause_mic_for_audio()
        self._speech_play("word", word_id, human_only=True)
        if was_active and not getattr(self, "_speech_has_finished", False):
            self._resume_mic_from_audio()

    def _audio_resumes_mic(self) -> bool:
        return self._listening() or (self.page == "course-say" and self.drill_on)

    def _on_speech_finished(self) -> None:
        if self._resume_mic_after_audio and self._audio_resumes_mic():
            self._mic_fallback_timer.stop()
            self._mic_resume_timer.start(MIC_RESUME_TAIL_MS)

    def _resume_mic_from_audio(self) -> None:
        self._cancel_mic_resume()
        if not self._audio_resumes_mic():
            return
        started = self._start_mic()
        self._refresh_speaking_mic_bar(listening=started)

    def _can_speak(self, words: list[Word]) -> bool:
        if not self.speaking_possible():
            return False
        for w in words:
            mem = self.store.memory(w.id)
            if mem is None or not mem.learned or not self.store.speakable(w.id):
                return False
        return True

    def _render_speaking_test(self, words: list[Word], what: str, shown: list[Word] | tuple = ()) -> None:
        self._card_top(
            f"{what}  ·  speaking from the meaning" if self.prompt == "meaning" else f"{what}  ·  speaking"
        )
        single = len(words) == 1
        alone = single and not shown
        lay = self._page(margins=(44, 28, 44, 28), max_width=NARROW if alone else WIDE)
        lay.addStretch(1)
        self.spoken = [None] * len(words)
        self.utterances, self.asking, self.say_views = [], None, []
        self.matching, self.matched = {}, {}
        self._speak_mic_label: QLabel | None = None
        self._speak_mic_state: tuple | None = None
        self._speak_heard_speaking = False
        self._speak_missed_hint = False
        self._speak_guide_fold: t.Fold | None = None
        row = QHBoxLayout()
        row.setSpacing(40)
        row.addStretch(1)
        any_listen = any(self._speaking_has_listen(w) for w in words)
        listen_btns: list[tuple[QPushButton, bool]] = []
        for w in words:
            cell = QVBoxLayout()
            cell.setSpacing(4)
            if self.prompt == "meaning":
                meaning_text = "; ".join(w.meanings[:2])
                hanzi = label(html.escape(meaning_text), 26 if alone else 18, INK, bold=True, align=Qt.AlignCenter)
                cell.addWidget(hanzi)
                if w.pos:
                    cell.addWidget(label(html.escape(pos_text(w.pos)), 10.5, MUTED, align=Qt.AlignCenter))
                peek_lab = label(html.escape(w.hanzi), 40 if alone else 28, MUTED, family=self.hanzi_font,
                                 align=Qt.AlignCenter, wrap=False)
                peek_lab.hide()
                cell.addWidget(peek_lab)
                peek_btn = self._link("Show characters", lambda: None)

                def _toggle_speak_peek(_=False, pl=peek_lab, pb=peek_btn):
                    shown_now = not pl.isVisible()
                    pl.setVisible(shown_now)
                    pb.setText("Hide characters" if shown_now else "Show characters")

                peek_btn.clicked.disconnect()
                peek_btn.clicked.connect(_toggle_speak_peek)
                self._centred(cell, peek_btn)
            else:
                hanzi = label(html.escape(w.hanzi), 96 if alone else 60, family=self.hanzi_font,
                              align=Qt.AlignCenter, wrap=False)
                cell.addWidget(hanzi)
                if w.same_hanzi and w.pos:
                    cell.addWidget(label(html.escape(pos_text(w.pos)), 10.5, MUTED, align=Qt.AlignCenter))
                if self.prompt == "pinyin":
                    cell.addWidget(label(pinyin_html(w.pinyin), 28 if alone else 20, align=Qt.AlignCenter, wrap=False))
            if any_listen and self.prompt != "meaning":
                can_listen = self._speaking_has_listen(w)
                if can_listen:
                    self._speech_request("word", w.id, human_only=True)
                btn = pill_button(
                    "▶   Listen  ·  R" if single else "▶   Listen",
                    lambda wid=w.id: self._listen_in_speaking(wid),
                )
                policy = btn.sizePolicy()
                policy.setRetainSizeWhenHidden(True)
                btn.setSizePolicy(policy)
                self._centred(cell, btn)
                listen_btns.append((btn, can_listen))
            mark = self._link("Recorded · Again", lambda _=False, i=len(self.say_views): self._forget_word(i))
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
        for btn, can_listen in listen_btns:
            btn.setVisible(can_listen)
        self._speak_listen_btns = listen_btns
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
        eligible_pinyins = (
            [] if self.prompt == "meaning"
            else [w.pinyin for w in words if self.store.memory(w.id, "speak").consolidation < SPEAK_LISTEN_UNTIL]
        )
        guide = self._sound_guide_widget(eligible_pinyins, folded=(self.prompt != "pinyin")) if eligible_pinyins else None
        if guide is not None:
            lay.addSpacing(10)
            if isinstance(guide, t.Fold):
                self._centred(lay, guide)
                self._speak_guide_fold = guide
            else:
                self._centred(lay, guide)
        lay.addStretch(2)
        self.primary = self._enter_on_speaking
        self._speak_undo_btn = None
        again = []
        if not single:
            undo_btn = self._button("Undo last  ·  ⌫", self._say_again)
            undo_btn.setEnabled(False)
            self._speak_undo_btn = undo_btn
            again = [undo_btn]
        self._set_footer(again + [self._check_button(primary=False)])
        self._show_said()
        started_ok = True
        if not self.quiet and not self._start_mic():
            started_ok = False
            for _hanzi, _mark, meter in self.say_views:
                meter.setVisible(False)
            mic_notice.setText("Microphone unavailable — click Switch mic above or press Check to continue.")
            mic_notice.show()
        self._refresh_speaking_mic_bar(listening=started_ok and not self.quiet)

    def _refresh_speaking_mic_bar(self, listening: bool | None = None, paused: bool = False,
                                  *, force: bool = True) -> None:
        lab = getattr(self, "_speak_mic_label", None)
        if lab is None:
            return
        try:
            active = (self.mic is not None and self.mic.listening) if listening is None else listening
            speaking_now = bool(active and getattr(self, "_speak_heard_speaking", False))
            checking = self.asking is not None
            warming = checking and not getattr(self.hearing, "is_ready", True)
            missed = getattr(self, "_speak_missed_hint", "")
            key = (self.settings.microphone, active, paused, speaking_now, checking, warming, missed)
            if not force and getattr(self, "_speak_mic_state", None) == key:
                return
            self._speak_mic_state = key
            desc, ok = microphone.active_description(self.settings.microphone)
            if paused:
                status, colour = "Paused while playing", MUTED
            elif warming:
                status, colour = "Loading speech model…", "#b07d2b"
            elif checking:
                status, colour = "Checking…", "#b07d2b"
            elif speaking_now:
                status, colour = "Hearing you…", "#2c9a4a"
            elif missed:
                status, colour = missed, ACCENT
            elif active:
                status, colour = "Listening", "#2c9a4a"
            elif ok:
                status, colour = "Ready", MUTED
            else:
                status, colour = "Unavailable", ACCENT
            status_colour = colour if (speaking_now or missed or checking) else MUTED
            lab.setText(
                f"<span style='color:{colour}'>●</span>&nbsp;<b>Mic:</b>&nbsp;{html.escape(desc)}"
                f"&nbsp;<span style='color:{status_colour}'>({status})</span>"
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
            btns = getattr(self, "_speak_listen_btns", ())
            if len(btns) > 1:
                for i, (btn, can_listen) in enumerate(btns):
                    if can_listen:
                        btn.setText("▶   Listen  ·  R" if i == now else "▶   Listen")
            undo_btn = getattr(self, "_speak_undo_btn", None)
            if undo_btn is not None:
                undo_btn.setEnabled(any(h is not None for h in self.spoken))
        except RuntimeError:
            self.say_views = []
            self._speak_undo_btn = None

    def _on_level(self, level: float, speaking: bool) -> None:
        if self.ahead:
            return
        if getattr(self, "sidebar", None) is not None:
            self.sidebar.set_mic_level(level)
        try:
            if self.drill_on and self.drill_meter is not None:
                self.drill_meter.setValue(int(level * 100))
                if speaking:
                    self._speak_missed_hint = ""
                if speaking != getattr(self, "_speak_heard_speaking", False):
                    self._speak_heard_speaking = speaking
                    self._refresh_speaking_mic_bar(force=False)
            elif self._listening() and self._saying() is not None:
                self.say_views[self._saying()][2].setValue(int(level * 100))
                if speaking:
                    self._speak_missed_hint = ""
                if speaking != getattr(self, "_speak_heard_speaking", False):
                    self._speak_heard_speaking = speaking
                    self._refresh_speaking_mic_bar(force=False)
        except RuntimeError:
            self.say_views, self.drill_meter = [], None

    def _on_utterance(self, samples) -> None:
        if self.ahead:
            return
        if self._listening() or self.drill_on:
            self._speak_heard_speaking = False
            self._speak_missed_hint = ""
            self.utterances.append(samples)
            self._unwarn()
            self._unlock_check()
            self._judge_next()

    def _word_to_say(self) -> Word | None:
        if self.drill_on:
            return self.drill
        now = self._saying() if self._listening() else None
        return self.tested[now] if now is not None else None

    def _hear_ask(self, samples, w: Word, *, same_as: int | None = None, log: bool = True,
                  source: str = "test") -> int:
        if isinstance(self.hearing, microphone.Hearing):
            return self.hearing.ask(samples, w.pinyin, w.id, same_as=same_as, log=log, hanzi=w.hanzi, source=source)
        if same_as is not None or not log:
            try:
                return self.hearing.ask(samples, w.pinyin, w.id, same_as=same_as, log=log, hanzi=w.hanzi)
            except TypeError:
                pass
        return self.hearing.ask(samples, w.pinyin, w.id, hanzi=w.hanzi)

    def _hear_log(self, n: int | None, others: list[int] = (), *, accepted: bool = False) -> None:
        if n is None or self.hearing is None or not hasattr(self.hearing, "log_answer"):
            return
        if isinstance(self.hearing, microphone.Hearing):
            self.hearing.log_answer(n, others, accepted=accepted)
        else:
            self.hearing.log_answer(n, others)

    def _judge_next(self) -> None:
        w = self._word_to_say()
        if self.asking is None and w is not None and self.utterances:
            samples = self.utterances.pop(0)
            alike = self._alike_unsaid() if not self.drill_on else []
            if self.drill_on:
                source = "course" if self.page == "course-say" else "drill"
                defer_log = False
            elif self.resay is not None:
                source = "resay"
                defer_log = True
            else:
                source = "test"
                defer_log = isinstance(self.hearing, microphone.Hearing)
            if len(alike) < 2:
                self.asking = self._hear_ask(samples, w, log=not defer_log, source=source)
                if self._listening() or self.drill_on:
                    self._refresh_speaking_mic_bar(force=False)
                return
            self.matching, self.matched = {}, {}
            for i in alike:
                first = next(iter(self.matching), None)
                self.matching[self._hear_ask(
                    samples, self.tested[i], same_as=first, log=False, source=source,
                )] = i
            self.asking = next(iter(self.matching))
            if self._listening():
                self._refresh_speaking_mic_bar(force=False)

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
        if isinstance(self.hearing, microphone.Hearing):
            for k in order:
                if k != best:
                    self.hearing.unlogged.pop(k, None)
        else:
            self._hear_log(best, [k for k in order if k != best])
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
                self._drill_missed_hint = ""
                word = self.drill
                self._stop_listening()
                self.drill_answer = self._grade_said(word, (heard, self.hearing.files.get(n, ""), n), 0)
                if self.page == "course-say":
                    self._course_said()
                else:
                    self._show_drill()
            else:
                reason = f" ({heard.reason})" if getattr(heard, "reason", "") else ""
                self._drill_missed_hint = f"Didn't catch a word{reason} — try again"
                self._speak_missed_hint = self._drill_missed_hint
                self._show_drill()
                self._refresh_speaking_mic_bar(force=False)
                QTimer.singleShot(3000, self._clear_drill_missed_hint)
                self._judge_next()
            return
        now = self._saying() if self._listening() else None
        if now is None:
            return
        if heard.found:
            self._speak_missed_hint = ""
            self.spoken[now if place is None else place] = (heard, self.hearing.files.get(n, ""), n)
            self._show_said()
        else:
            reason = f" ({heard.reason})" if getattr(heard, "reason", "") else ""
            self._speak_missed_hint = f"Didn't catch a word{reason} — try again"
            QTimer.singleShot(3000, self._clear_missed_hint)
        if self._saying() is None:
            self._check()
        else:
            self._judge_next()
            if self._listening():
                self._refresh_speaking_mic_bar(force=False)

    def _clear_missed_hint(self) -> None:
        if getattr(self, "_speak_missed_hint", ""):
            self._speak_missed_hint = ""
            if self._listening():
                self._refresh_speaking_mic_bar(force=False)

    def _clear_drill_missed_hint(self) -> None:
        if getattr(self, "_drill_missed_hint", ""):
            self._drill_missed_hint = ""
            self._speak_missed_hint = ""
            if self.drill_on:
                self._show_drill()
                self._refresh_speaking_mic_bar(force=False)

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
            if self.course_step:
                self._finish_course_step()
            elif run is not None and run.unit is not None:
                self.render_unit(run.unit, ran=msg)
            else:
                self.render_course(ran=msg)
            return
        if self.page == "sound":
            self._show_drill_message("Speech recognition failed — try again.")
            return
        self.deaf = True
        self._deaf_reason = (_message or "Speech recognition paused due to an error").strip()
        self._refresh_sidebar()
        if self.isVisible():
            started = self.started
            self.prepare()
            if started and not self.started and self.session is not None and self.session.queue:
                self.started = True
                self.render()

    def _grade_said(self, w: Word, heard: tuple | None, ms: int) -> Answer:
        if heard is None:
            said, recording, hear_id = None, "", None
        elif len(heard) == 3:
            said, recording, hear_id = heard
        else:
            said, recording = heard
            hear_id = None
        tones = self.settings.test_tones
        res = said.check(tones) if said else None
        return Answer(
            word=w, pinyin=said.numbered() if said else "", check=res,
            pinyin_ok=bool(res and res.all_ok), pinyin_half=bool(res and res.sounds_ok and not res.all_ok),
            meaning_asked=False, meaning="", meaning_ok=1.0, ms=ms, direction="speak",
            prompt=self.prompt, said=said, tones=tones, recording=recording, hear_id=hear_id,
        )

    def _enter_on_speaking(self) -> None:
        if self._resume_mic_after_audio:
            self.speech.stop()
            self._resume_mic_from_audio()
            return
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
        if not (self.speaking_possible() and self.store.speakable(w.id)):
            return []
        self.drill, self.drill_answer, self.drill_on = w, None, False
        holder = QWidget()
        self.drill_lay = QVBoxLayout(holder)
        self.drill_lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(holder)
        return [self._button("Say it", self._drill_start)]

    def _drill_start(self) -> None:
        if self.drill is None or self.drill_on or self.page not in ("lesson", "sound", "course-say"):
            return
        self.speech.stop()
        self._stop_listening()
        self.drill_answer, self.drill_on = None, True
        if not self.quiet and not self._start_mic():
            self.drill_on = False
            if self.page == "course-say":
                self._show_course_word()
            self._show_drill_message("Microphone unavailable.")
            return
        if self.page == "course-say":
            self._show_course_word()
        else:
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
                if self.page != "course-say" and self.drill is not None:
                    w = self.drill
                    bl.addWidget(label(
                        f"<span style='color:{MUTED}'>Listening for</span>&nbsp;&nbsp;"
                        f"<span style='font-family:\"{self.hanzi_font}\";font-size:18pt'>"
                        f"{hanzi_html(w.hanzi, w.pinyin)}</span>&nbsp;&nbsp;{pinyin_html(w.pinyin)}",
                        12,
                    ))
                bl.addWidget(self.drill_meter)
                if self.page != "course-say" and getattr(self, "_drill_missed_hint", ""):
                    bl.addWidget(label(html.escape(str(self._drill_missed_hint)), 9.5, MUTED))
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
            last = next((i for i in range(len(self.spoken) - 1, -1, -1) if self.spoken[i] is not None), None)
            if last is not None:
                self.spoken[last] = None
            self.utterances, self.asking = [], None
            self.matching, self.matched = {}, {}
            self.mic.cutter.reset()
            self._unwarn()
            self._show_said()

    def play_mine(self) -> None:
        """P: play recordings from the current page (or looked-back speaking result)."""
        if QApplication.activePopupWidget() is not None:
            return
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
