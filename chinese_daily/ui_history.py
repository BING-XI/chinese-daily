"""Back/Forward page history (`KeptPage`) and snapshot restoration for LessonWindow."""

from __future__ import annotations

import json
from dataclasses import replace

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from .markup import BACK_PAGES, RESULTS_WIDE, WIDE, Answer, KeptPage
from .memory import right
from .widgets import ClickRow, StrokeAnimation


class HistoryMixin:
    """Look-back stack (Back / Next) and live-page snapshot save/restore."""

    def _unless_looking_back(self, fn):
        """A key's action, which waits while a page is looked back at or a popup menu is open."""
        return lambda: None if (self.ahead or QApplication.activePopupWidget() is not None) else fn()

    def _can_go_back(self) -> bool:
        return bool(self.kept) and self._backable() and not self._grading()

    def _grading(self) -> bool:
        """Whether the English typed for the sentence on the page waits for its grade."""
        return self.sentence_try is not None and self.sentence_try.asked is not None

    def _backable(self) -> bool:
        if self.page in ("home", "done"):
            return True
        if self.session is None:
            return False
        return self.page == "lesson" or (self.course_step and self.page == "unit")

    def _keep_page_left(self) -> None:
        if self.ahead:
            self._end_looking_back()
        elif (self._backable() and self.keepable and self.scroll.widget() is not None
              and not self._same_step(self.page_step)):
            scroll = self.scroll.verticalScrollBar().value()
            title, count, progress = self.page_header
            self._keep(KeptPage(
                self.scroll.takeWidget(), title, count, progress, scroll, self.page_audio,
                audio_human_only=bool(getattr(self, "_audio_human_only", False)),
                results=self.page_results, outcomes=self.page_outcomes,
            ))
        self.keepable = False

    def _step_shown(self):
        queue = self.session.queue if self.session is not None else []
        return queue[0] if queue else None

    def _same_step(self, step) -> bool:
        return step is not None and step is self._step_shown()

    def _keep(self, page: KeptPage) -> None:
        self._inert(page)
        self.kept.append(page)
        while len(self.kept) > BACK_PAGES:
            self.kept.pop(0).widget.deleteLater()

    def _inert(self, page: KeptPage) -> None:
        for b in page.widget.findChildren(QPushButton):
            answer = b.property("answer")
            if b.objectName() != "pill" and not (
                answer is not None and page.results
                and self._acceptable_kept(page.results[answer], b.property("adds"))
            ):
                b.setEnabled(False)
        for w in page.widget.findChildren(ClickRow):
            w.setEnabled(False)
        for w in page.widget.findChildren(StrokeAnimation):
            w.setEnabled(False)

    def _acceptable_kept(self, r: Answer, add: bool = False) -> bool:
        return (
            r.attempt_id is not None and r.step is not None and not r.mixed
            and (self._can_add(r) if add else self._can_accept(r))
        )

    def _accept_kept(self, r: Answer | None, add: bool) -> None:
        """Accept or add meaning/writing/pronunciation on a result page looked back at."""
        page = self.looked_at
        results = page.results if page is not None else None
        if not results:
            return
        if r is None:
            found = [a for a in results if self._acceptable_kept(a, add)]
            if len(found) != 1:
                return
            r, = found
        if not any(a is r for a in results) or not self._acceptable_kept(r, add):
            return
        self._count_as_right(r, add)
        n = next(i for i, a in enumerate(results) if a is r)
        if r.direction == "write" and r.drawing is not None:
            self._undo_kept_writing_miss(r)
        page.outcomes[n] = self.session.regrade(
            r.step, r.attempt_id, r.direction, r.score, r.meaning_ok, r.accepted
        )
        single = len(results) == 1
        widget, lay = self._card_page(max_width=WIDE if single else RESULTS_WIDE, bare=not single)
        self._fill_result(lay, results, page.outcomes)
        scroll = self.scroll.verticalScrollBar().value()
        self.scroll.takeWidget().deleteLater()
        page.widget, page.audio, page.scroll = widget, list(self.audio_refs), scroll
        self._inert(page)
        self._show_kept(page)

    def _undo_kept_writing_miss(self, r: Answer) -> None:
        """Undo `record_whole_miss`, refresh stored char scores, and drop accepted chars from pending Copy."""
        d = r.drawing
        if d is None:
            return
        with self.store.transaction():
            for ch, score in d.char_scores:
                if ch in r.whole_missed and right(score, True):
                    prev = r.whole_missed.pop(ch)
                    if prev is None:
                        self.store.db.execute(
                            "DELETE FROM whole_misses WHERE ch=? AND day=?",
                            (ch, self.session.day.isoformat()),
                        )
                    else:
                        self.store.db.execute(
                            "INSERT OR REPLACE INTO whole_misses(ch, day) VALUES (?,?)",
                            (ch, prev),
                        )
            if r.attempt_id is not None and d.char_scores:
                chars_json = json.dumps([[ch, score] for ch, score in d.char_scores], ensure_ascii=False)
                self.store.db.execute("UPDATE attempts SET chars=? WHERE id=?", (chars_json, r.attempt_id))
        if self.copying and self.copy_items:
            accepted_chars = {ch for ch, score in d.char_scores if right(score, True)}
            updated: list[tuple] = []
            changed = False
            for w, chars in self.copy_items:
                if w.id == r.word.id:
                    left = [ch for ch in chars if ch not in accepted_chars]
                    if len(left) != len(chars):
                        changed = True
                    if left:
                        updated.append((w, left))
                else:
                    updated.append((w, chars))
            if changed:
                self.copy_items = updated
                self._copy_changed = True

    def _snapshot_live_page(self) -> KeptPage:
        """Take the currently displayed live page widget and footer out cleanly so it can be restored."""
        scroll = self.scroll.verticalScrollBar().value()
        focus, widget = QApplication.focusWidget(), self.scroll.takeWidget()
        listening = self.mic is not None and (self.mic.listening or self._resume_mic_after_audio)
        was_drill = self.drill_on
        pad_visible = self.pad is not None and self.pad.isVisible()
        human_only = bool(getattr(self, "_audio_human_only", False))
        self.speech.stop()
        self._stop_listening()
        self._hide_pad()
        return KeptPage(
            widget=widget,
            title=self.title.text(),
            count=self.count.text(),
            progress=self.progress.value(),
            scroll=scroll,
            audio=list(self.audio_refs),
            audio_human_only=human_only,
            footer=self._take_footer(),
            primary=self.primary,
            list_link=self.list_link.isVisibleTo(self),
            keep=self.keepable,
            step=self.page_step,
            focus=focus if (focus is not None and widget is not None and widget.isAncestorOf(focus)) else None,
            listening=listening,
            results=self.page_results,
            outcomes=self.page_outcomes,
            pad_visible=pad_visible,
            was_drill=was_drill,
            page_name=self.page,
        )

    def _restore_snapshot(self, page: KeptPage) -> None:
        """Restore a snapshotted live page (used by `_go_forward` and cancelling Settings)."""
        if page.page_name:
            self.page = page.page_name
        self._show_page(page)
        self.primary = page.primary
        self._fill_footer(page.footer)
        self.list_link.setVisible(page.list_link and not self.sidebar.isVisible())
        self.keepable = page.keep
        self.page_header = (page.title, page.count, page.progress)
        self.page_audio = list(page.audio)
        self.page_step = page.step
        self.page_results, self.page_outcomes = page.results, page.outcomes
        if page.pad_visible and self.pad is not None and not self.quiet:
            screen = self._pen_display()
            if screen is not None:
                self.pad.show_on(screen)
        if page.listening and self.mic is not None and not self.quiet:
            if page.was_drill:
                self.drill_on = True
            started = self._start_mic()
            if not started:
                self.drill_on = False
            self._speak_heard_speaking = False
            self._speak_missed_hint = ""
            self._refresh_speaking_mic_bar(listening=started)
        if page.focus is not None:
            try:
                page.focus.setFocus()
            except RuntimeError:
                pass
        self._sync_sidebar_visibility()
        self._refresh_sidebar()

    def _go_back(self) -> None:
        """Show the previous kept page of the round without destroying the active page."""
        if QApplication.activePopupWidget() is not None or not self.kept:
            return
        scroll = self.scroll.verticalScrollBar().value()
        if self.ahead:
            self.looked_at.scroll = scroll
            self.scroll.takeWidget()
            self.ahead.insert(0, self.looked_at)
        elif self._can_go_back():
            self.ahead = [self._snapshot_live_page()]
        else:
            return
        self._show_kept(self.kept.pop())

    def _go_forward(self) -> None:
        """Advance toward and back onto the live page Back was pressed from."""
        if QApplication.activePopupWidget() is not None or not self.ahead:
            return
        self.looked_at.scroll = self.scroll.verticalScrollBar().value()
        self.scroll.takeWidget()
        self.kept.append(self.looked_at)
        page = self.ahead.pop(0)
        if self.ahead:
            self._show_kept(page)
            return
        self._restore_live(page)

    def _go_current(self) -> None:
        """Jump directly back to the live page without re-rendering intermediate pages."""
        if not self.ahead:
            return
        self.looked_at.scroll = self.scroll.verticalScrollBar().value()
        self.scroll.takeWidget()
        page = self.ahead.pop()
        self.kept.extend([self.looked_at, *self.ahead])
        self.ahead = []
        self._restore_live(page)

    def _restore_live(self, page: KeptPage) -> None:
        """Restore the snapshotted live page after leaving look-back mode."""
        self.looked_at = None
        if self.copying and self._copy_changed:
            self._copy_changed = False
            self.keepable = False
            if page.widget is not None:
                page.widget.deleteLater()
            for b in page.footer:
                b.deleteLater()
            if self.copy_items:
                self.render_copy(self.copy_items)
            else:
                self.copying = False
                self._hide_pad()
                self.render()
            return
        self._restore_snapshot(page)
        if self._sentence_needs_redraw:
            if self.page in ("lesson", "news") and self.news_item is not None:
                self._sentence_needs_redraw = False
                self._show_news(play=False)
            elif self.page == "lesson" and self.sentence is not None:
                self._sentence_needs_redraw = False
                self._show_sentence(play=False)

    def _show_kept(self, page: KeptPage) -> None:
        self.looked_at = page
        self._show_page(page)
        self.primary = self._go_forward
        buttons = [self._button("Back", self._go_back)] if self.kept else []
        if page.results and len(page.results) == 1 and self._acceptable_kept(page.results[0]):
            r = page.results[0]
            accept = self._button(f"{self._accept_label(r)}  ·  A", lambda: self.accept_meaning())
            buttons.append(
                self._joined(accept, self._button("Add my meaning  ·  ⇧A", lambda: self.add_meaning()))
                if self._acceptable_kept(r, add=True) else accept
            )
        if len(self.ahead) >= 2:
            buttons.append(self._button("Current", self._go_current))
        self._fill_footer(buttons + [self._button("Next  ⏎", self._go_forward, primary=True)])
        self.list_link.setVisible(False)
        self._refresh_sidebar()

    def _show_page(self, page: KeptPage) -> None:
        self.title.setText(page.title)
        self.count.setText(page.count)
        self.progress.setValue(page.progress)
        self.scroll.setWidget(page.widget)
        self.audio_refs = page.audio
        self._audio_human_only = page.audio_human_only

        def settle():
            self._open_folds()
            self.scroll.verticalScrollBar().setValue(page.scroll)

        QTimer.singleShot(0, settle)

    def _take_footer(self) -> list[QWidget]:
        out = []
        while self.footer_layout.count():
            item = self.footer_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                out.append(item.widget())
        return out

    def _end_looking_back(self) -> None:
        page = self.ahead.pop()
        self.looked_at.scroll = self.scroll.verticalScrollBar().value()
        self.scroll.takeWidget()
        self.kept += [self.looked_at, *self.ahead]
        self.ahead, self.looked_at = [], None
        for b in page.footer:
            b.deleteLater()
        if page.keep and self._backable() and not self._same_step(page.step):
            self._keep(replace(page, footer=[], primary=None))
        elif page.widget is not None:
            page.widget.deleteLater()

    def _clear_history(self) -> None:
        """Discard all kept and look-back pages (on study-day rollover or round reset)."""
        if self.looked_at is not None:
            self.scroll.takeWidget()
        pages = [*self.kept, *self.ahead]
        if self.looked_at is not None and self.looked_at not in pages:
            pages.append(self.looked_at)
        self.kept.clear()
        self.ahead.clear()
        self.looked_at = None
        self.keepable = False
        for p in pages:
            for b in p.footer:
                b.deleteLater()
            if p.widget is not None:
                p.widget.deleteLater()
