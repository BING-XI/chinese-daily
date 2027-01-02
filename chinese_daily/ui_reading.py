"""Sentence test/result/async grading, glossed Chinese news reading, and poem views for LessonWindow."""

from __future__ import annotations

import html
import math
import threading
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout

from . import meaning as mn
from . import news
from . import theme as t
from . import translation
from .markup import SentenceTry, hanzi_html, meaning_mark, pinyin_html
from .session import Step
from .theme import ACCENT, INK, MUTED, label
from .widgets import ClickRow, GlossedSentence, pill_button


class ReadingMixin:
    """Sentence translation tests (with async grading), glossed news reader, and poem views."""

    # ------------------------------------------------------------ sentence
    def _sentence_glossed_tokens(self, sent) -> list[news.NewsToken]:
        """Convert a Tatoeba Sentence's pre-segmented tokens directly into news.NewsToken objects."""
        known_ids = {m.word_id for m in self.store.all_memory()}
        out: list[news.NewsToken] = []
        for text, word_id, reading, gloss in sent.tokens:
            is_known = word_id in known_ids if word_id else True
            short = gloss or ""
            if not short and word_id:
                w = self.store.word(word_id)
                short = (w.meanings[0] if w and w.meanings else "")
            if short:
                short = short.split(";")[0].split(",")[0].strip()
            out.append(news.NewsToken(text=text, pinyin=reading or "", gloss=short, known=is_known, word_id=word_id))
        return out

    def _toggle_listen_first(self) -> None:
        self.listen_first = not self.listen_first
        self._sentence_peeked = False
        if self.news_item is not None and not self.revealed:
            typed = self.sentence_box.text() if self.sentence_box is not None else ""
            self._render_news_item(self.news_item, standalone=self.news_standalone, keep_typed=typed)
        elif self.sentence is not None and not self.revealed:
            typed = self.sentence_box.text() if self.sentence_box is not None else ""
            self._render_sentence_card(self.sentence, keep_typed=typed)

    def _peek_sentence_text(self) -> None:
        self._sentence_peeked = True
        if self.news_item is not None and not self.revealed:
            typed = self.sentence_box.text() if self.sentence_box is not None else ""
            self._render_news_item(self.news_item, standalone=self.news_standalone, keep_typed=typed, autoplay=False)
        elif self.sentence is not None and not self.revealed:
            typed = self.sentence_box.text() if self.sentence_box is not None else ""
            self._render_sentence_card(self.sentence, keep_typed=typed, autoplay=False)

    def _inspect_glossed_token(self, tok) -> None:
        """Open Word Detail for a known course word, or a compact lookup popover with 'Learn next'
        for an unbegun word."""
        wid = getattr(tok, "word_id", None)
        if not wid and getattr(tok, "text", ""):
            row = self.store.db.execute(
                "SELECT id FROM c.words WHERE hanzi=? AND source='hsk' ORDER BY level, ord LIMIT 1",
                (tok.text,),
            ).fetchone()
            wid = row[0] if row else None
        if wid and self.store.memory(wid) is not None and self.revealed:
            back_fn = (
                (lambda: self._show_news(play=False)) if self.news_item is not None
                else (lambda: self._show_sentence(play=False)) if self.sentence is not None
                else self.render_home
            )
            self.render_word(wid, back=back_fn, from_round=(self.page == "lesson"))
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(getattr(tok, "text", "Word"))
        dlg.setMinimumWidth(360)
        t.apply(dlg)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(8)
        w = self.store.word(wid) if wid else None
        text = w.hanzi if w else getattr(tok, "text", "")
        reading = w.pinyin if w else getattr(tok, "pinyin", "")
        gloss = "; ".join(w.meanings[:3]) if (w and w.meanings) else getattr(tok, "gloss", "")
        lay.addWidget(label(html.escape(text), 38, family=self.hanzi_font, align=Qt.AlignCenter))
        if reading:
            lay.addWidget(label(pinyin_html(reading), 14, align=Qt.AlignCenter))
        if gloss:
            lay.addWidget(label(html.escape(gloss), 12.5, MUTED, align=Qt.AlignCenter))
        if wid:
            self._centred(lay, self._audio_button("word", wid, shortcut=False))
            QShortcut(QKeySequence("R"), dlg, activated=lambda wid=wid: self._play_audio("word", wid))
        # Show brief component breakdown for characters
        chars = [c for c in dict.fromkeys(text) if self.store.char(c)]
        if chars:
            lay.addSpacing(4)
            box, bl = t.frame("tint", margins=(14, 10, 14, 10), spacing=6)
            for ch in chars[:4]:
                info = self.store.char(ch)
                parts_line, hint_line = self._parts_html(info)
                line = f"<span style='font-family:\"{self.hanzi_font}\";font-size:16pt'>{html.escape(ch)}</span>"
                if parts_line:
                    line += f"&nbsp;&nbsp;= {parts_line}"
                elif hint_line:
                    line += f"&nbsp;&nbsp;{hint_line}"
                bl.addWidget(label(line, 10.5))
            lay.addWidget(box)
        row = QHBoxLayout()
        row.addStretch(1)
        if wid and self.store.memory(wid) is None:
            queued = self.store.is_queued(wid)
            qbtn = QPushButton("Queued for next new words  ✓" if queued else "Learn next")
            qbtn.setFont(t.font(10.5, bold=not queued))
            qbtn.setAutoDefault(False)
            if not queued:
                qbtn.setObjectName("primary")

            def toggle_queue():
                if self.store.is_queued(wid):
                    self.store.unqueue_word(wid)
                    qbtn.setText("Learn next")
                    qbtn.setObjectName("primary")
                    qbtn.setFont(t.font(10.5, bold=True))
                else:
                    self.store.queue_word(wid)
                    qbtn.setText("Queued for next new words  ✓")
                    qbtn.setObjectName("")
                    qbtn.setFont(t.font(10.5, bold=False))
                qbtn.style().unpolish(qbtn)
                qbtn.style().polish(qbtn)

            qbtn.clicked.connect(toggle_queue)
            row.addWidget(qbtn)
        close_btn = QPushButton("Close")
        close_btn.setFont(t.font(10.5))
        close_btn.setDefault(True)
        close_btn.clicked.connect(dlg.accept)
        row.addWidget(close_btn)
        lay.addLayout(row)
        dlg.exec()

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
        self._sentence_peeked = False
        self._render_sentence_card(sent)

    def _render_sentence_card(self, sent, *, keep_typed: str = "", autoplay: bool = True) -> None:
        self.revealed = False
        lay = self._page()
        self._centred(
            lay,
            pill_button("Listen first: ON" if self.listen_first else "Listen first", self._toggle_listen_first),
        )
        lay.addStretch(2)
        tokens = self._sentence_glossed_tokens(sent)
        has_unknown = any(not tok.known for tok in tokens)
        key_hint = "Ctrl+R" if self.settings.test_meaning else "R"
        if self.listen_first and not self._sentence_peeked:
            veil = ClickRow()
            veil.setObjectName("tint")
            vl = QVBoxLayout(veil)
            vl.setContentsMargins(24, 22, 24, 22)
            vl.setSpacing(6)
            vl.addWidget(label("Listen first", 16, INK, bold=True, align=Qt.AlignCenter))
            vl.addWidget(label(
                f"Press {key_hint} to hear the sentence, then type what you understood — or click here to show Chinese.",
                11, MUTED, align=Qt.AlignCenter,
            ))
            veil.clicked.connect(self._peek_sentence_text)
            lay.addWidget(veil)
        elif has_unknown:
            lay.addWidget(GlossedSentence(
                tokens, self.hanzi_font, show_glosses=True, show_pinyin=False, hanzi_pt=28,
                on_token_click=self._inspect_glossed_token,
            ))
        else:
            lay.addWidget(label(html.escape(sent.zh), 32, family=self.hanzi_font, align=Qt.AlignCenter, selectable=True))
        lay.addSpacing(10)
        self._centred(lay, self._audio_button("sentence", sent.id, shortcut=key_hint))
        self.audio_refs = [("sentence", sent.id)]
        if autoplay and self.listen_first and not self._sentence_peeked and not self.quiet:
            self.speech.play("sentence", sent.id)
        if not self.settings.test_meaning:
            lay.addStretch(3)
            self.primary = self._show_sentence
            self._set_footer([self._button("Show meaning  ⏎", self._show_sentence, primary=True)])
            return
        lay.addSpacing(22)
        self.sentence_box = self._answer_box("English", 640)
        if keep_typed:
            self.sentence_box.setText(keep_typed)
        self._centred(lay, self.sentence_box)
        lay.addStretch(3)
        self.shown_at = time.monotonic()
        self.primary = self._check_sentence
        self._set_footer([self._check_button(self._check_sentence, track=False)])
        self.sentence_box.setFocus()

    def _marking(self) -> bool:
        return self.marker is not None and self.marker.available()

    def _ask_marker(self, zh: str, en: str, typed: str, *, glosses: dict[str, str] | None = None,
                    meanings: dict[str, str] | None = None) -> int:
        if isinstance(self.marker, translation.Marker):
            return self.marker.ask(zh, en, typed, glosses=glosses, meanings=meanings)
        try:
            return self.marker.ask(zh, en, typed, glosses=glosses, meanings=meanings)
        except TypeError:
            return self.marker.ask(zh, en, typed)

    def _sentence_grade_context(self, sent) -> tuple[dict[str, str], dict[str, str]]:
        """Return (shown_glosses, taught_meanings) for `sent` so the grader never penalises glosses
        displayed on screen or valid course meanings of ambiguous words."""
        tokens = self._sentence_glossed_tokens(sent)
        show_text = not (self.listen_first and not self._sentence_peeked)
        has_unknown = any(not tok.known for tok in tokens)
        glosses: dict[str, str] = {}
        if show_text and has_unknown:
            for tok in tokens:
                if not tok.known and tok.gloss and tok.text not in glosses:
                    glosses[tok.text] = tok.gloss
        meanings: dict[str, str] = {}
        for text, word_id, _reading, _gloss in sent.tokens:
            if not word_id or text in glosses or text in meanings:
                continue
            w = self.store.word(word_id)
            listed = list(dict.fromkeys([*w.meanings[:4], *w.added]))
            if listed:
                meanings[text] = "; ".join(listed)
        return glosses, meanings

    def _news_grade_context(self) -> tuple[dict[str, str], dict[str, str]]:
        """Return (shown_glosses, taught_meanings) for the active news sentence."""
        show_text = not (self.listen_first and not self._sentence_peeked)
        glosses: dict[str, str] = {}
        meanings: dict[str, str] = {}
        for tok in self.news_tokens:
            if not news.has_han(tok.text):
                continue
            if not tok.known:
                if show_text and tok.gloss and tok.text not in glosses:
                    glosses[tok.text] = tok.gloss
            elif tok.word_id and tok.text not in meanings:
                w = self.store.word(tok.word_id)
                listed = list(dict.fromkeys([*w.meanings[:4], *w.added]))
                if listed:
                    meanings[tok.text] = "; ".join(listed)
        return glosses, meanings

    def _check_sentence(self) -> None:
        if (
            self.sentence is None or self.sentence_try is not None or self.sentence_box is None
            or self._check_paused()
        ):
            return
        typed = self.sentence_box.text().strip()
        if typed and self._marking():
            glosses, meanings = self._sentence_grade_context(self.sentence)
            req = self._ask_marker(self.sentence.zh, self.sentence.en, typed, glosses=glosses, meanings=meanings)
            self.sentence_try = SentenceTry(typed, 0.0, asked=req)
        else:
            grade = translation.word_grade(self.sentence.en, typed)
            self.sentence_try = SentenceTry(typed, grade.mark, score=grade.score, grader=grade.grader)
        self._show_sentence()

    def _sentence_graded(self, n: int, grade: translation.Grade) -> None:
        """Apply an incoming async sentence or news grade without hijacking other pages or look-back views."""
        st = self.sentence_try
        if st is None or st.asked != n or (self.sentence is None and self.news_item is None):
            return
        st.asked, st.mark, st.score, st.grader, st.mistakes = None, grade.mark, grade.score, grade.grader, grade.mistakes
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

    @staticmethod
    def _grader_badge(grader: str) -> str:
        if grader == "self":
            return ""
        if grader == translation.NLI_MODEL:
            return "DeBERTa NLI fallback"
        if grader == translation.WORDS:
            return "Word check"
        return f"LLM · {grader}"

    @classmethod
    def _translation_feedback_rows(cls, st: SentenceTry) -> list[tuple[str, float | None, str]]:
        typed = html.escape(st.typed) if st.typed else "—"
        if st.asked is not None:
            mark = "<b>⋯</b>"
            note = ""
        elif st.grader == "self":
            mark = "<b>Self-check</b>"
            note = ""
        else:
            symbol = "✓" if st.mark >= 1 else "≈" if st.mark else "✗"
            mark = f"<b>{symbol}&nbsp;{math.floor(100 * st.score + 1e-9)}%</b>"
            badge = cls._grader_badge(st.grader)
            note = f"<br><span style='font-size:9pt;color:{MUTED}'>{html.escape(badge)}</span>" if badge else ""
        rows: list[tuple[str, float | None, str]] = [("Your English", None, f"{mark}&nbsp;&nbsp;{typed}{note}")]
        if st.asked is None and st.mistakes:
            bullets = "<br>".join(
                f"<span style='color:{ACCENT if w == 'serious' else MUTED}'>•</span> "
                f"{html.escape(text)}"
                f"<span style='color:{MUTED}'> ({html.escape(w)})</span>"
                for w, text in st.mistakes
            )
            rows.append(("Feedback", None, bullets))
        return rows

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
            lay.addWidget(self._marks_box(self._translation_feedback_rows(st), None))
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
            tok = news.NewsToken(text=text, pinyin=reading or "", gloss=meaning,
                                 known=bool(word_id and self.store.memory(word_id) is not None), word_id=word_id)
            word_btn = self._link(text, lambda _=False, tok=tok: self._inspect_glossed_token(tok))
            word_btn.setFont(t.font(18, family=self.hanzi_font))
            cells = [
                word_btn,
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
        scroll_y = self.scroll.verticalScrollBar().value()
        st.mark, st.accepted = 1.0, True
        self._show_sentence(play=False)
        self.scroll.verticalScrollBar().setValue(scroll_y)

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
            if self.news_standalone and self.news_item is not None:
                return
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
        self._sentence_peeked = False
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
        self._sentence_peeked = False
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

    def _render_news_item(self, item: news.NewsSentence, *, standalone: bool, keep_typed: str = "",
                          autoplay: bool = True) -> None:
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
        self._news_fetch_btn = None
        self._news_status_label = None
        if standalone:
            fetch_btn = pill_button("Fetching…" if self._news_fetching else "Fetch news", self._fetch_news)
            self._news_fetch_btn = fetch_btn
            controls = [
                fetch_btn,
                pill_button("Paste text", self._paste_news_dialog),
                pill_button("Hide pinyin" if self.news_show_pinyin else "Show pinyin", self._toggle_news_pinyin),
                pill_button("Listen first: ON" if self.listen_first else "Listen first", self._toggle_listen_first),
            ]
            if self._news_fetching:
                fetch_btn.setEnabled(False)
            self._centred(lay, *controls, spacing=8)
            status_lab = label(html.escape(self._news_status), 9.5, MUTED, align=Qt.AlignCenter)
            status_lab.setVisible(bool(self._news_status))
            self._news_status_label = status_lab
            lay.addSpacing(4)
            lay.addWidget(status_lab)
        else:
            self._centred(
                lay,
                pill_button("Hide pinyin" if self.news_show_pinyin else "Show pinyin", self._toggle_news_pinyin),
                pill_button("Listen first: ON" if self.listen_first else "Listen first", self._toggle_listen_first),
                spacing=8,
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
        self._news_glossed_holder = QVBoxLayout()
        self._news_glossed_holder.setContentsMargins(0, 0, 0, 0)
        key_hint = "Ctrl+R" if self.settings.test_meaning else "R"
        if self.listen_first and not self._sentence_peeked:
            veil = ClickRow()
            veil.setObjectName("tint")
            vl = QVBoxLayout(veil)
            vl.setContentsMargins(24, 20, 24, 20)
            vl.setSpacing(6)
            vl.addWidget(label("Listen first", 16, INK, bold=True, align=Qt.AlignCenter))
            vl.addWidget(label(
                f"Press {key_hint} to hear the sentence — or click here to reveal the glossed Chinese.",
                11, MUTED, align=Qt.AlignCenter,
            ))
            veil.clicked.connect(self._peek_sentence_text)
            self._news_glossed_holder.addWidget(veil)
        else:
            self._news_glossed_holder.addWidget(GlossedSentence(
                self.news_tokens, self.hanzi_font,
                show_glosses=True, show_pinyin=self.news_show_pinyin, hanzi_pt=26,
                on_token_click=self._inspect_glossed_token,
            ))
        lay.addLayout(self._news_glossed_holder)
        lay.addSpacing(10)
        self._centred(lay, self._audio_button("news", item.id, shortcut=key_hint))
        self.audio_refs = [("news", item.id)]
        if autoplay and self.listen_first and not self._sentence_peeked and not self.quiet:
            self.speech.play("news", item.id)
        lay.addSpacing(16)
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
        if self.news_item is None or self.revealed:
            return
        typed = self.sentence_box.text() if self.sentence_box is not None else ""
        self._render_news_item(self.news_item, standalone=self.news_standalone, keep_typed=typed, autoplay=False)

    def _start_news_enrich(self, nid: int, zh: str, unknown_words: list[str]) -> None:
        if nid in self._news_enriching:
            return
        self._news_enriching.add(nid)
        if self._marking() and self.marker.enrich(nid, zh, unknown_words):
            return
        server, model = self.settings.grading_server, self.settings.grading_model

        def run():
            res = news.enrich_with_llm(zh, unknown_words, server, model)
            en, glosses = res if res is not None else ("", {})
            try:
                self._news_enriched.emit(nid, en, glosses)
            except RuntimeError:
                pass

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
            # Update glosses in-place without rebuilding sentence_box or resetting shown_at/cursor.
            learned_words, learned_chars, word_ids = self.store.learned_word_map()
            self.news_tokens = news.annotate(
                updated.zh, learned_words, learned_chars, word_ids, llm_glosses=updated.glosses,
            )
            if self.listen_first and not self._sentence_peeked:
                return
            holder = getattr(self, "_news_glossed_holder", None)
            if holder is not None:
                try:
                    while holder.count():
                        it = holder.takeAt(0)
                        if it.widget():
                            it.widget().hide()
                            it.widget().deleteLater()
                    holder.addWidget(GlossedSentence(
                        self.news_tokens, self.hanzi_font,
                        show_glosses=True, show_pinyin=self.news_show_pinyin, hanzi_pt=26,
                        on_token_click=self._inspect_glossed_token,
                    ))
                    return
                except RuntimeError:
                    self._news_glossed_holder = None
            typed = self.sentence_box.text() if self.sentence_box is not None else ""
            self._render_news_item(updated, standalone=self.news_standalone, keep_typed=typed, autoplay=False)

    def _update_news_chrome(self) -> None:
        """Update the standalone news status line, unread counter, and fetch button in-place."""
        btn = getattr(self, "_news_fetch_btn", None)
        if btn is not None:
            try:
                btn.setText("Fetching…" if self._news_fetching else "Fetch news")
                btn.setEnabled(not self._news_fetching)
            except RuntimeError:
                self._news_fetch_btn = None
        lab = getattr(self, "_news_status_label", None)
        if lab is not None:
            try:
                lab.setText(html.escape(self._news_status))
                lab.setVisible(bool(self._news_status))
            except RuntimeError:
                self._news_status_label = None
        if self.page == "news" and self.news_standalone:
            unseen, _total = self.store.news_counts()
            self._top("News", f"{unseen} unread", progress=0)
            self._schedule_sidebar_refresh()

    def _fetch_news(self, *, quiet: bool = False) -> None:
        if self._news_fetching:
            return
        self._news_fetching = True
        if not quiet:
            self._news_status = "Fetching mainland AI & tech feeds…"
            if self.news_item is None and self.page == "news":
                self._render_news_empty()
            else:
                btn = getattr(self, "_news_fetch_btn", None)
                if btn is not None:
                    try:
                        btn.setText("Fetching…")
                        btn.setEnabled(False)
                    except RuntimeError:
                        self._news_fetch_btn = None
        feeds = list(self.settings.news_feeds)

        def run():
            items, errors = news.fetch_feeds(feeds)
            try:
                self._news_fetched.emit(items, errors)
            except RuntimeError:
                pass

        threading.Thread(target=run, daemon=True).start()

    def _maybe_auto_fetch_news(self) -> None:
        """Quietly pull fresh RSS feeds once per study day when news_in_rounds is enabled and unread stock is low."""
        if not news.AUTO_FETCH or self.quiet or not self.settings.news_in_rounds or self._news_fetching:
            return
        day = self.store.study_day()
        if getattr(self, "_news_auto_fetched_day", None) == day:
            return
        unseen, _total = self.store.news_counts()
        if unseen >= max(5, self.settings.sentences_per_day):
            return
        self._news_auto_fetched_day = day
        self._fetch_news(quiet=True)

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
            else:
                self._update_news_chrome()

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
        add_btn = QPushButton("Add sentences  ·  Ctrl+⏎")
        add_btn.setObjectName("primary")
        add_btn.setFont(t.font(10.5, bold=True))
        add_btn.clicked.connect(dlg.accept)
        for key in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(key), dlg, activated=dlg.accept)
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
            else:
                self._update_news_chrome()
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
            glosses, meanings = self._news_grade_context()
            req = self._ask_marker(item.zh, item.en, typed, glosses=glosses, meanings=meanings)
            self.sentence_try = SentenceTry(typed, 0.0, asked=req)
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
            on_token_click=self._inspect_glossed_token,
        ))
        if item.en:
            lay.addWidget(label(html.escape(item.en), 14, MUTED, align=Qt.AlignCenter))
        self._centred(lay, self._audio_button("news", item.id))
        if st is not None:
            lay.addSpacing(6)
            lay.addWidget(self._marks_box(self._translation_feedback_rows(st), None))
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
            word_btn = self._link(tok.text, lambda _=False, tok=tok: self._inspect_glossed_token(tok))
            word_btn.setFont(t.font(18, family=self.hanzi_font))
            cells = [
                word_btn,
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
        scroll_y = self.scroll.verticalScrollBar().value()
        st.mark, st.accepted = 1.0, True
        self._show_news(play=False)
        self.scroll.verticalScrollBar().setValue(scroll_y)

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
    def render_poem(self, step: Step, *, revisit: bool = False) -> None:
        poem = self.store._poem(step.ref)
        self._poem = poem
        self._poem_revisit = revisit
        self._top("Poem")
        self.speech.request("poem", poem.id, urgent=True)
        lay = self._page(margins=(44, 40, 44, 32))
        lay.addStretch(1)
        lay.addWidget(label(html.escape(poem.title), 30, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addWidget(label(f"{html.escape(poem.author)}  ·  {html.escape(poem.dynasty)}", 10.5, MUTED,
                            align=Qt.AlignCenter))
        lay.addSpacing(8)
        self._centred(lay, self._audio_button("poem", poem.id))
        self.audio_refs = [("poem", poem.id)]
        lay.addSpacing(14)
        for line in poem.lines:
            lay.addWidget(label(html.escape(line), 28, family=self.hanzi_font, align=Qt.AlignCenter))
        if poem.glossed:
            lay.addSpacing(14)
            hints = "&nbsp;&nbsp;·&nbsp;&nbsp;".join(
                f"<span style='font-family:\"{self.hanzi_font}\";font-size:13pt'>{html.escape(c)}</span>"
                f"&nbsp;<span style='color:{MUTED}'>{html.escape(m.split(';')[0])}</span>"
                for c, _p, m in poem.glossed[:10]
            )
            lay.addWidget(label(hints, 10, MUTED, align=Qt.AlignCenter))
        lay.addStretch(2)
        self.primary = self._show_poem
        back_fn = (
            (lambda _=False: self._go_from_subpage(getattr(self, "_poem_back", "done")))
            if revisit else None
        )
        buttons = [self._button("Back", back_fn)] if revisit else []
        buttons.append(self._button("Show pinyin and translation  ⏎", self._show_poem, primary=True))
        self._set_footer(buttons)

    def _revisit_poem(self, poem_id: str, back: str = "done") -> None:
        self._poem_back = back
        self._enter_page("poem")
        self.render_poem(Step("poem", poem_id), revisit=True)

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
        if getattr(self, "_poem_revisit", False):
            go_back = lambda _=False: self._go_from_subpage(getattr(self, "_poem_back", "done"))
            self.primary = go_back
            self._set_footer([self._button("Back  ⏎", go_back, primary=True)])
        else:
            self.primary = self._finish_poem
            self._set_footer([self._button("Next  ⏎", self._finish_poem, primary=True)])
        if play:
            self._autoplay("play_sentences", "poem", poem.id)

    def _finish_poem(self) -> None:
        self._poem = None
        self._poem_revisit = False
        self.session.finish_poem()
        self.render()
