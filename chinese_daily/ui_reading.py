"""Sentence test/result/async grading, glossed Chinese news reading, and poem views for LessonWindow."""

from __future__ import annotations

import html
import math
import threading
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout

from . import meaning as mn
from . import news
from . import theme as t
from . import translation
from .markup import SentenceTry, hanzi_html, meaning_mark, pinyin_html
from .session import Step
from .theme import ACCENT, INK, MUTED, label
from .widgets import GlossedSentence, pill_button


class ReadingMixin:
    """Sentence translation tests (with async grading), glossed news reader, and poem views."""

    # ------------------------------------------------------------ sentence
    def render_sentence(self, step: Step) -> None:
        sent = self.store._sentence(step.ref)
        done = self.store.sentences_done(self.session.day)
        self._top("Sentence", f"{done + 1} of {self.settings.sentences_per_day}")
        self.speech.request("sentence", sent.id, urgent=True)
        if self.settings.test_meaning and self._marking():
            self.marker.prepare(sent.zh, sent.en)
        self.sentence, self.news_item, self.news_tokens = sent, None, []
        self.sentence_try, self.sentence_box = None, None
        self._sentence_needs_redraw = False
        lay = self._page()
        lay.addStretch(2)
        lay.addWidget(label(html.escape(sent.zh), 32, family=self.hanzi_font, align=Qt.AlignCenter, selectable=True))
        if not self.settings.test_meaning:
            lay.addStretch(3)
            self.primary = self._show_sentence
            self._set_footer([self._button("Show meaning  ⏎", self._show_sentence, primary=True)])
            return
        lay.addSpacing(26)
        self.sentence_box = self._answer_box("English", 640)
        self._centred(lay, self.sentence_box)
        lay.addStretch(3)
        self.shown_at = time.monotonic()
        self.primary = self._check_sentence
        self._set_footer([self._check_button(self._check_sentence, track=False)])
        self.sentence_box.setFocus()

    def _marking(self) -> bool:
        return self.marker is not None and self.marker.available()

    def _check_sentence(self) -> None:
        if (
            self.sentence is None or self.sentence_try is not None or self.sentence_box is None
            or self._check_paused()
        ):
            return
        typed = self.sentence_box.text().strip()
        if typed and self._marking():
            self.sentence_try = SentenceTry(typed, 0.0, asked=self.marker.ask(self.sentence.zh, self.sentence.en, typed))
        else:
            grade = translation.word_grade(self.sentence.en, typed)
            self.sentence_try = SentenceTry(typed, grade.mark, score=grade.score, grader=grade.grader)
        self._show_sentence()

    def _sentence_graded(self, n: int, grade: translation.Grade) -> None:
        """Apply an incoming async sentence or news grade without hijacking other pages or look-back views."""
        st = self.sentence_try
        if st is None or st.asked != n or (self.sentence is None and self.news_item is None):
            return
        st.asked, st.mark, st.score, st.grader = None, grade.mark, grade.score, grade.grader
        if self.news_item is not None:
            if self.page in ("lesson", "news") and not self.ahead:
                self._sentence_needs_redraw = False
                self._show_news(play=False)
            else:
                self._sentence_needs_redraw = True
            return
        if self.page == "lesson" and not self.ahead:
            self._sentence_needs_redraw = False
            self._show_sentence(play=False)
        else:
            self._sentence_needs_redraw = True

    def _sentence_credit(self) -> list[str]:
        sent, st = self.sentence, self.sentence_try
        if sent is None or st is None or st.mark < 1:
            return []
        ids = [word_id for _text, word_id, _reading, _gloss in sent.tokens if word_id]
        return [wid for wid in dict.fromkeys(ids) if mn.shows(self.store.word(wid).answers(), st.typed)]

    def _show_sentence(self, play: bool = True) -> None:
        sent, st = self.sentence, self.sentence_try
        if sent is None:
            return
        self.revealed = True
        self._sentence_needs_redraw = False
        lay = self._page()
        lay.addSpacing(8)
        lay.addWidget(label(html.escape(sent.zh), 30, family=self.hanzi_font, align=Qt.AlignCenter, selectable=True))
        lay.addWidget(label(pinyin_html(sent.pinyin), 15, align=Qt.AlignCenter))
        lay.addWidget(label(html.escape(sent.en), 14, MUTED, align=Qt.AlignCenter))
        self._centred(lay, self._audio_button("sentence", sent.id))
        if st is not None:
            lay.addSpacing(6)
            typed = html.escape(st.typed) if st.typed else "—"
            if st.asked is not None:
                mark = "<b>⋯</b>"
            else:
                symbol = "✓" if st.mark >= 1 else "≈" if st.mark else "✗"
                mark = f"<b>{symbol}&nbsp;{math.floor(100 * st.score + 1e-9)}%</b>"
            lay.addWidget(self._marks_box([("Your English", None, f"{mark}&nbsp;&nbsp;{typed}")], None))
        lay.addSpacing(10)
        lay.addWidget(t.section("Words"))
        credit = set(self._sentence_credit())
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        r = 0
        for text, word_id, reading, gloss in sent.tokens:
            if not word_id and not gloss:
                continue
            meaning = gloss or "; ".join(self.store.word(word_id).meanings[:2])
            cells = [
                label(html.escape(text), 18, family=self.hanzi_font, wrap=False),
                label(pinyin_html(reading), 12, wrap=False),
                label(html.escape(meaning), 11.5, MUTED),
            ]
            if word_id in credit:
                cells.append(label(meaning_mark(1.0), 12, wrap=False))
            for column, cell in enumerate(cells):
                cell.setMinimumHeight(cell.sizeHint().height() + 2)
                grid.addWidget(cell, r, column, Qt.AlignVCenter)
            r += 1
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)
        lay.addStretch(1)
        buttons = []
        if self._grading():
            buttons.append(self._button("Use quick check", self._skip_sentence_grade))
        elif st is not None and st.typed and st.asked is None and st.mark < 1:
            buttons.append(self._button("Accept my answer  ·  A", self._accept_sentence))
        buttons.append(self._button("Next  ⏎", self._next_sentence, primary=True))
        buttons[-1].setEnabled(not self._grading())
        self.primary = self._next_sentence
        self._set_footer(buttons)
        if play:
            self._autoplay("play_sentences", "sentence", sent.id)

    def _skip_sentence_grade(self) -> None:
        """Resolve an in-flight sentence grade immediately with the local word grader."""
        sent, st = self.sentence, self.sentence_try
        if sent is None or st is None or st.asked is None:
            return
        grade = translation.word_grade(sent.en, st.typed)
        st.asked, st.mark, st.score, st.grader = None, grade.mark, grade.score, grade.grader
        self._sentence_needs_redraw = False
        self._show_sentence(play=False)

    def _accept_sentence(self) -> None:
        st = self.sentence_try
        if self.sentence is None or st is None or not st.typed or st.asked is not None or st.mark >= 1:
            return
        st.mark, st.accepted = 1.0, True
        self._show_sentence(play=False)

    def _next_sentence(self) -> None:
        st = self.sentence_try
        if st is None:
            self.session.finish_sentence()
        elif st.asked is not None:
            return
        else:
            self.session.finish_sentence(
                st.typed, st.mark, st.accepted, tuple(self._sentence_credit()), st.score, st.grader
            )
        self.sentence, self.sentence_try = None, None
        self._sentence_needs_redraw = False
        self.render()

    # ------------------------------------------------------------ glossed news reading
    def show_news_reader(self) -> None:
        """Open the standalone glossed Chinese news reader from any non-answering page."""
        back = self._pronunciation_from()
        if self.page == "news":
            self.news_standalone = True
            self._open_next_standalone_news()
            return
        if back is None:
            return
        self.news_back = back
        self.news_standalone = True
        self._open_next_standalone_news()

    def _open_next_standalone_news(self, status_note: str = "") -> None:
        self._enter_page("news")
        self.revealed = False
        self.sentence = None
        self.sentence_try = None
        self.sentence_box = None
        self._sentence_needs_redraw = False
        self._news_status = status_note
        picked = self.store.choose_news_sentences(1)
        if not picked:
            self.news_item, self.news_tokens = None, []
            self._render_news_empty()
            return
        self._render_news_item(picked[0], standalone=True)

    def render_news(self, step: Step) -> None:
        """Render a glossed Chinese news sentence inside the daily round."""
        item = self.store.news_sentence(int(step.ref))
        if item is None:
            self.session.finish_news()
            self.render()
            return
        self.news_standalone = False
        self._news_status = ""
        self._render_news_item(item, standalone=False)

    def _render_news_empty(self) -> None:
        unseen, total = self.store.news_counts()
        self._top("News", f"{unseen} unread", progress=0)
        lay = self._page()
        lay.addStretch(2)
        lay.addWidget(label("中文新闻", 32, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addWidget(label(
            "Pull Chinese AI and tech news or paste any Chinese text.<br>"
            "Unlearned words show their English meaning right underneath;<br>"
            "words you have learned stay unglossed for you to translate.",
            12, MUTED, align=Qt.AlignCenter,
        ))
        if self._news_status:
            lay.addSpacing(10)
            lay.addWidget(label(html.escape(self._news_status), 10.5, ACCENT, align=Qt.AlignCenter))
        elif total:
            lay.addSpacing(8)
            lay.addWidget(label(f"You have read all {total} fetched sentences.", 10.5, MUTED, align=Qt.AlignCenter))
        lay.addSpacing(24)
        fetch_btn = self._button(
            "Fetching…" if self._news_fetching else "Fetch AI news",
            self._fetch_news, primary=True,
        )
        fetch_btn.setEnabled(not self._news_fetching)
        paste_btn = self._button("Paste Chinese text", self._paste_news_dialog)
        self._centred(lay, fetch_btn, paste_btn, spacing=12)
        lay.addStretch(3)
        self.primary = self._fetch_news if not self._news_fetching else None
        self._set_footer([self._button("Back", self._leave_news_reader)])

    def _render_news_item(self, item: news.NewsSentence, *, standalone: bool, keep_typed: str = "") -> None:
        self.news_item = item
        self.sentence = None
        self.sentence_try = None
        self.revealed = False
        self._sentence_needs_redraw = False
        learned_words, learned_chars, word_ids = self.store.learned_word_map()
        self.news_tokens = news.annotate(
            item.zh, learned_words, learned_chars, word_ids, llm_glosses=item.glosses,
        )
        known_n = sum(1 for tok in self.news_tokens if news.has_han(tok.text) and tok.known)
        glossed_n = sum(1 for tok in self.news_tokens if news.has_han(tok.text) and not tok.known)

        if standalone:
            unseen, _total = self.store.news_counts()
            self._top("News", f"{unseen} unread", progress=0)
        else:
            done = self.store.sentences_done(self.session.day)
            self._top("News sentence", f"{done + 1} of {self.settings.sentences_per_day}")

        self.speech.request("news", item.id, urgent=True)
        if self.settings.test_meaning and self._marking():
            self.marker.prepare(item.zh, item.en)
        if not item.en and self.settings.grading_model and translation.ENABLED:
            unknown_words = [tok.text for tok in self.news_tokens if not tok.known and news.has_han(tok.text)]
            self._start_news_enrich(item.id, item.zh, unknown_words)

        lay = self._page()
        if standalone:
            controls = [
                pill_button("Fetching…" if self._news_fetching else "Fetch news", self._fetch_news),
                pill_button("Paste text", self._paste_news_dialog),
                pill_button("Hide pinyin" if self.news_show_pinyin else "Show pinyin", self._toggle_news_pinyin),
            ]
            if self._news_fetching:
                controls[0].setEnabled(False)
            self._centred(lay, *controls, spacing=8)
            if self._news_status:
                lay.addSpacing(4)
                lay.addWidget(label(html.escape(self._news_status), 9.5, MUTED, align=Qt.AlignCenter))
        else:
            self._centred(
                lay,
                pill_button("Hide pinyin" if self.news_show_pinyin else "Show pinyin", self._toggle_news_pinyin),
            )

        lay.addStretch(1)
        meta_parts = []
        if item.source:
            meta_parts.append(item.source)
        meta_parts.append(f"{known_n} known · {glossed_n} glossed")
        lay.addWidget(label(html.escape("  ·  ".join(meta_parts)), 10, MUTED, align=Qt.AlignCenter))
        if item.title and item.title != item.zh:
            lay.addWidget(label(html.escape(item.title), 10, MUTED, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addSpacing(14)
        lay.addWidget(GlossedSentence(
            self.news_tokens, self.hanzi_font,
            show_glosses=True, show_pinyin=self.news_show_pinyin, hanzi_pt=26,
        ))
        lay.addSpacing(22)
        if not self.settings.test_meaning:
            lay.addStretch(2)
            self.primary = self._show_news
            buttons = []
            if standalone:
                buttons.append(self._button("Back", self._leave_news_reader))
                buttons.append(self._button("Skip", self._skip_news_item))
            buttons.append(self._button("Show breakdown  ⏎", self._show_news, primary=True))
            self._set_footer(buttons)
            return

        self.sentence_box = self._answer_box("English", 640)
        if keep_typed:
            self.sentence_box.setText(keep_typed)
        self._centred(lay, self.sentence_box)
        lay.addStretch(2)
        self.shown_at = time.monotonic()
        self.primary = self._check_news
        buttons = []
        if standalone:
            buttons.append(self._button("Back", self._leave_news_reader))
            buttons.append(self._button("Skip", self._skip_news_item))
        buttons.append(self._check_button(self._check_news, track=False))
        self._set_footer(buttons)
        self.sentence_box.setFocus()

    def _toggle_news_pinyin(self) -> None:
        self.news_show_pinyin = not self.news_show_pinyin
        if self.news_item is None:
            return
        if self.revealed:
            self._show_news(play=False)
        else:
            typed = self.sentence_box.text() if self.sentence_box is not None else ""
            self._render_news_item(self.news_item, standalone=self.news_standalone, keep_typed=typed)

    def _start_news_enrich(self, nid: int, zh: str, unknown_words: list[str]) -> None:
        if nid in self._news_enriching:
            return
        self._news_enriching.add(nid)
        server, model = self.settings.grading_server, self.settings.grading_model

        def run():
            res = news.enrich_with_llm(zh, unknown_words, server, model)
            en, glosses = res if res is not None else ("", {})
            self._news_enriched.emit(nid, en, glosses)

        threading.Thread(target=run, daemon=True).start()

    def _on_news_enriched(self, nid: int, en: str, glosses: dict) -> None:
        self._news_enriching.discard(nid)
        if not en and not glosses:
            return
        self.store.update_news_enrichment(nid, en, glosses)
        if self.news_item is None or self.news_item.id != nid:
            return
        updated = self.store.news_sentence(nid)
        if updated is None:
            return
        self.news_item = updated
        if self.page not in ("lesson", "news") or self.ahead:
            return
        if self.revealed:
            self._show_news(play=False)
        else:
            typed = self.sentence_box.text() if self.sentence_box is not None else ""
            self._render_news_item(updated, standalone=self.news_standalone, keep_typed=typed)

    def _fetch_news(self) -> None:
        if self._news_fetching:
            return
        self._news_fetching = True
        self._news_status = "Fetching mainland AI & tech feeds…"
        if self.news_item is None:
            self._render_news_empty()
        feeds = list(self.settings.news_feeds)

        def run():
            items, errors = news.fetch_feeds(feeds)
            self._news_fetched.emit(items, errors)

        threading.Thread(target=run, daemon=True).start()

    def _on_news_fetched(self, items: list, errors: list) -> None:
        self._news_fetching = False
        added = self.store.save_news_sentences(items) if items else 0
        if added:
            note = f"Added {added} new sentence{'s' * (added != 1)}."
        elif items:
            note = "Feeds are up to date (no new sentences)."
        else:
            note = "Could not fetch feeds."
        if errors:
            note += f" ({'; '.join(errors[:2])})"
        self._news_status = note
        if self.page == "news":
            if self.news_item is None and added:
                self._open_next_standalone_news(status_note=note)
            elif self.news_item is None:
                self._render_news_empty()
            elif not self.revealed:
                typed = self.sentence_box.text() if self.sentence_box is not None else ""
                self._render_news_item(self.news_item, standalone=True, keep_typed=typed)

    def _paste_news_dialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Paste Chinese text")
        dlg.resize(620, 420)
        t.apply(dlg)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(10)
        lay.addWidget(label("Paste any Chinese news article or paragraph", 13, INK, bold=True))
        lay.addWidget(label(
            "Sentences between 6 and 34 Chinese characters will be extracted and glossed automatically.",
            10, MUTED,
        ))
        box = QPlainTextEdit()
        box.setFont(t.font(13, family=self.hanzi_font))
        box.setPlaceholderText("粘贴中文新闻或文章…")
        lay.addWidget(box, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setFont(t.font(10.5))
        cancel.clicked.connect(dlg.reject)
        add_btn = QPushButton("Add sentences")
        add_btn.setObjectName("primary")
        add_btn.setFont(t.font(10.5, bold=True))
        add_btn.clicked.connect(dlg.accept)
        row.addWidget(cancel)
        row.addWidget(add_btn)
        lay.addLayout(row)
        if dlg.exec() != QDialog.Accepted:
            return
        raw = box.toPlainText().strip()
        if not raw:
            return
        sents = news.split_sentences(raw)
        if not sents:
            self._news_status = "No Chinese sentences (6–34 characters) found in pasted text."
            if self.news_item is None:
                self._render_news_empty()
            return
        added = self.store.save_news_sentences([{"zh": s, "source": "Pasted"} for s in sents])
        note = f"Added {added} sentence{'s' * (added != 1)} from pasted text."
        self._open_next_standalone_news(status_note=note)

    def _check_news(self) -> None:
        if (
            self.news_item is None or self.sentence_try is not None or self.sentence_box is None
            or self._check_paused()
        ):
            return
        typed = self.sentence_box.text().strip()
        item = self.news_item
        if typed and self._marking() and (self.settings.grading_model or item.en):
            self.sentence_try = SentenceTry(typed, 0.0, asked=self.marker.ask(item.zh, item.en, typed))
        elif typed and item.en:
            grade = translation.word_grade(item.en, typed)
            self.sentence_try = SentenceTry(typed, grade.mark, score=grade.score, grader=grade.grader)
        else:
            self.sentence_try = SentenceTry(typed, 1.0 if typed else 0.0, score=1.0 if typed else 0.0, grader="self")
        self._show_news()

    def _news_credit(self) -> list[str]:
        st = self.sentence_try
        if self.news_item is None or st is None or st.mark < 1:
            return []
        ids = [tok.word_id for tok in self.news_tokens if tok.known and tok.word_id]
        return [wid for wid in dict.fromkeys(ids) if mn.shows(self.store.word(wid).answers(), st.typed)]

    def _show_news(self, play: bool = True) -> None:
        item, st = self.news_item, self.sentence_try
        if item is None:
            return
        self.revealed = True
        self._sentence_needs_redraw = False
        learned_words, learned_chars, word_ids = self.store.learned_word_map()
        self.news_tokens = news.annotate(
            item.zh, learned_words, learned_chars, word_ids, llm_glosses=item.glosses,
        )
        lay = self._page()
        lay.addSpacing(6)
        if item.source:
            meta = f"{item.source}  ·  {item.title}" if (item.title and item.title != item.zh) else item.source
            lay.addWidget(label(html.escape(meta), 10, MUTED, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addWidget(GlossedSentence(
            self.news_tokens, self.hanzi_font,
            show_glosses=True, show_pinyin=True, hanzi_pt=22,
        ))
        if item.en:
            lay.addWidget(label(html.escape(item.en), 14, MUTED, align=Qt.AlignCenter))
        self._centred(lay, self._audio_button("news", item.id))
        if st is not None:
            lay.addSpacing(6)
            typed = html.escape(st.typed) if st.typed else "—"
            if st.asked is not None:
                mark = "<b>⋯</b>"
            elif st.grader == "self":
                mark = "<b>Self-check</b>"
            else:
                symbol = "✓" if st.mark >= 1 else "≈" if st.mark else "✗"
                mark = f"<b>{symbol}&nbsp;{math.floor(100 * st.score + 1e-9)}%</b>"
            lay.addWidget(self._marks_box([("Your English", None, f"{mark}&nbsp;&nbsp;{typed}")], None))
        lay.addSpacing(10)
        lay.addWidget(t.section("Words"))
        credit = set(self._news_credit())
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        r = 0
        for tok in self.news_tokens:
            if not news.has_han(tok.text):
                continue
            meaning = tok.gloss
            if tok.word_id and not meaning:
                meaning = "; ".join(self.store.word(tok.word_id).meanings[:2])
            tag = "known" if tok.known else "glossed"
            cells = [
                label(html.escape(tok.text), 18, family=self.hanzi_font, wrap=False),
                label(pinyin_html(tok.pinyin), 12, wrap=False),
                label(html.escape(meaning or "—"), 11.5, MUTED),
                label(meaning_mark(1.0) if tok.word_id in credit else f"<span style='color:{MUTED}'>{tag}</span>",
                      10, wrap=False),
            ]
            for column, cell in enumerate(cells):
                cell.setMinimumHeight(cell.sizeHint().height() + 2)
                grid.addWidget(cell, r, column, Qt.AlignVCenter)
            r += 1
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)
        lay.addStretch(1)
        buttons = []
        if self.news_standalone:
            buttons.append(self._button("Back", self._leave_news_reader))
        if self._grading():
            buttons.append(self._button("Use quick check", self._skip_news_grade))
        elif st is not None and st.typed and st.asked is None and st.mark < 1:
            buttons.append(self._button("Accept my answer  ·  A", self._accept_news))
        buttons.append(self._button("Next  ⏎", self._next_news, primary=True))
        buttons[-1].setEnabled(not self._grading())
        self.primary = self._next_news
        self._set_footer(buttons)
        if play:
            self._autoplay("play_sentences", "news", item.id)

    def _skip_news_grade(self) -> None:
        item, st = self.news_item, self.sentence_try
        if item is None or st is None or st.asked is None:
            return
        if item.en:
            grade = translation.word_grade(item.en, st.typed)
            st.asked, st.mark, st.score, st.grader = None, grade.mark, grade.score, grade.grader
        else:
            st.asked, st.mark, st.score, st.grader = None, 1.0 if st.typed else 0.0, 1.0 if st.typed else 0.0, "self"
        self._sentence_needs_redraw = False
        self._show_news(play=False)

    def _accept_news(self) -> None:
        st = self.sentence_try
        if self.news_item is None or st is None or not st.typed or st.asked is not None or st.mark >= 1:
            return
        st.mark, st.accepted = 1.0, True
        self._show_news(play=False)

    def _skip_news_item(self) -> None:
        if self.news_item is not None:
            self.store.mark_news_seen(self.news_item.id, self.store.study_day(), count_towards_daily=False)
        self._open_next_standalone_news()

    def _next_news(self) -> None:
        st = self.sentence_try
        if st is not None and st.asked is not None:
            return
        if self.news_standalone:
            item = self.news_item
            if item is not None:
                day = self.store.study_day()
                self.store.mark_news_seen(item.id, day, count_towards_daily=False)
                if st is not None:
                    self.store.record_news_try(item.id, day, st.typed, st.mark, st.accepted, st.score, st.grader)
            self._open_next_standalone_news()
            return
        if st is None:
            self.session.finish_news()
        else:
            self.session.finish_news(
                st.typed, st.mark, st.accepted, tuple(self._news_credit()), st.score, st.grader
            )
        self.news_item, self.news_tokens, self.sentence_try = None, [], None
        self._sentence_needs_redraw = False
        self.render()

    def _leave_news_reader(self) -> None:
        self.news_item, self.news_tokens, self.sentence_try = None, [], None
        self.news_standalone = False
        self._go_from_subpage(self.news_back)

    # ------------------------------------------------------------ poem
    def render_poem(self, step: Step) -> None:
        poem = self.store._poem(step.ref)
        self._poem = poem
        self._top("Poem")
        self.speech.request("poem", poem.id, urgent=True)
        lay = self._page(margins=(44, 40, 44, 32))
        lay.addStretch(1)
        lay.addWidget(label(html.escape(poem.title), 30, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addWidget(label(f"{html.escape(poem.author)}  ·  {html.escape(poem.dynasty)}", 10.5, MUTED,
                            align=Qt.AlignCenter))
        lay.addSpacing(18)
        for line in poem.lines:
            lay.addWidget(label(html.escape(line), 28, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addStretch(2)
        self.primary = self._show_poem
        self._set_footer([self._button("Show pinyin and translation  ⏎", self._show_poem, primary=True)])

    def _show_poem(self, play: bool = True) -> None:
        poem = self._poem
        if poem is None:
            return
        self.revealed = True
        lay2 = self._page(margins=(44, 32, 44, 28))
        lay2.addWidget(label(html.escape(poem.title), 26, family=self.hanzi_font, align=Qt.AlignCenter))
        lay2.addWidget(label(pinyin_html(poem.title_pinyin), 12, align=Qt.AlignCenter))
        lay2.addWidget(label(
            f"<i>{html.escape(poem.title_en)}</i>  ·  {html.escape(poem.author)}, {html.escape(poem.dynasty)}",
            10.5, MUTED, align=Qt.AlignCenter,
        ))
        self._centred(lay2, self._audio_button("poem", poem.id))
        lay2.addSpacing(8)
        for line, pin, tr in zip(poem.lines, poem.pinyin, poem.translation):
            lay2.addWidget(label(hanzi_html(line, pin), 24, family=self.hanzi_font, align=Qt.AlignCenter))
            lay2.addWidget(label(pinyin_html(pin), 12, align=Qt.AlignCenter))
            lay2.addWidget(label(html.escape(tr), 12, MUTED, family=t.SERIF_CJK, align=Qt.AlignCenter))
            lay2.addSpacing(8)
        if poem.glossed:
            lay2.addWidget(t.section("Characters you haven't learned yet"))
            box, bl = t.frame("tint", margins=(16, 10, 16, 10))
            grid = QGridLayout()
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(3)
            cols = 2
            for i, (c, p, m) in enumerate(poem.glossed):
                cell = label(
                    f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt'>{html.escape(c)}</span>"
                    f"&nbsp; {pinyin_html(p)}&nbsp; "
                    f"<span style='color:{MUTED}'>{html.escape(m.split(';')[0])}</span>", 10.5,
                )
                grid.addWidget(cell, i // cols, i % cols)
            bl.addLayout(grid)
            lay2.addWidget(box)
        lay2.addSpacing(4)
        lay2.addWidget(label(html.escape(poem.note), 10.5, MUTED, align=Qt.AlignCenter))
        lay2.addStretch(1)
        self.primary = self._finish_poem
        self._set_footer([self._button("Next  ⏎", self._finish_poem, primary=True)])
        if play:
            self._autoplay("play_sentences", "poem", poem.id)

    def _finish_poem(self) -> None:
        self._poem = None
        self.session.finish_poem()
        self.render()
