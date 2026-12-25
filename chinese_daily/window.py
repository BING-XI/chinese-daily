"""The lesson window: core shell, explicit page lifecycle, shortcuts, pad plumbing, home/done/setup/settings."""

from __future__ import annotations

import html
import logging
from datetime import date, timedelta

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import glyphs, icons
from . import meaning as mn
from . import microphone
from . import theme as t
from . import translation
from .audio import Speech
from .drawing import LABEL_PT as PAD_LABEL_PT, PART_PT as PAD_PART_PT, PIECE_GAP, READING_PT as PAD_READING_PT
from .drawing import DrawingPad, DrawingResult, pen_display
from .guide import Guide
from .markup import (
    AGAIN,
    BACK_PAGES,
    CARD_WIDTH,
    CHECK,
    CHECK_ANYWAY,
    GIVE_UNTIL,
    LATIN,
    LATIN_STOPS,
    LIST_ORDERS,
    MEANING_BOXES,
    MIXUP_LEAST,
    NARROW,
    NOT_AGAIN,
    NOT_COUNTED,
    POS,
    PRONUNCIATION,
    READING_GROUP,
    REDO,
    RESULTS_WIDE,
    ROUND_SETTINGS,
    SYLLABLE_ROOM,
    TEST_PAUSE,
    UNDO,
    UNSURE,
    WHOLE_FROM,
    WIDE,
    Answer,
    BoxMark,
    CourseAsk,
    CourseRun,
    Gap,
    HearingRun,
    KeptPage,
    SentenceTry,
    ToneAsk,
    _pressed,
    clip_pitch,
    fmt_interval,
    hanzi_html,
    heard_as,
    image_html,
    mark_html,
    mean_mark,
    meaning_mark,
    numbered_html,
    pinyin_html,
    pitch_image,
    plural,
    pos_text,
    range_text,
    record_html,
    score_mark,
    shapes_name,
    stage_html,
    tick,
    tone_spans,
    typed_meanings,
    when,
)
from .paths import APP_NAME
from .pinyin_boxes import PinyinBoxes
from .pinyin_help import PinyinHelp
from .session import Session
from .settings import Settings
from .settings_page import READING, TESTED, SettingsForm
from .store import Store, Word
from .strokes import Character, strokes_to_give
from .theme import ACCENT, INK, MUTED, label
from .ui_history import HistoryMixin
from .ui_pronunciation import PronunciationMixin
from .ui_reading import ReadingMixin
from .ui_reading_writing import ReadingWritingMixin
from .ui_similar import SimilarMixin
from .ui_speaking import SpeakingMixin
from .ui_words import WordsMixin
from .widgets import AnswerBox, ClickRow, FittedButton, InfoDialog, pill_button

log = logging.getLogger(__name__)

# All 17 page states of `LessonWindow.page`:
#   home | setup | done | settings | lesson | news | words | word | sounds | sound |
#   hearing | hearing-run | tones | course | unit | course-hear | course-say
PAGES = (
    "home", "setup", "done", "settings", "lesson", "news", "words", "word", "sounds",
    "sound", "hearing", "hearing-run", "tones", "course", "unit", "course-hear", "course-say",
)


class LessonWindow(
    HistoryMixin,
    WordsMixin,
    ReadingWritingMixin,
    SpeakingMixin,
    SimilarMixin,
    ReadingMixin,
    PronunciationMixin,
    QMainWindow,
):
    status_changed = Signal()
    _news_fetched = Signal(list, list)
    _news_enriched = Signal(int, str, dict)

    # Re-exposed static helpers used by existing callers and tests.
    _mark_html = staticmethod(mark_html)
    _meaning_mark = staticmethod(meaning_mark)
    _image_html = staticmethod(image_html)
    _pitch_image = staticmethod(pitch_image)
    _clip_pitch = staticmethod(clip_pitch)
    _record_html = staticmethod(record_html)
    _heard_as = staticmethod(heard_as)
    _stage_html = staticmethod(stage_html)

    def __init__(self, store: Store, settings: Settings, speech: Speech,
                 mic: microphone.Microphone | None = None, hearing: microphone.Hearing | None = None,
                 marker: translation.Marker | None = None):
        super().__init__()
        self.store = store
        self.settings = settings
        self.speech = speech
        self.mic = mic
        self.hearing = hearing
        self.marker = marker
        self.deaf = False
        self.spoken: list = []
        self.utterances: list = []
        self.asking: int | None = None
        self.matching: dict[int, int] = {}
        self.matched: dict[int, object] = {}
        self.say_views: list = []
        self.resay = None
        self.drill: Word | None = None
        self.drill_on = False
        self.drill_answer: Answer | None = None
        self.drill_lay: QVBoxLayout | None = None
        self.drill_meter: QProgressBar | None = None
        self.drill_focus: tuple[str, str] | None = None
        self.sounds_back = "home"
        self.sound_list = self.render_sounds_list
        self.hearing_back = "home"
        self.hear_run: HearingRun | None = None
        self.pair_picked: tuple[int, int] | None = None
        self.pair_cells: dict[tuple[int, int], QFrame] = {}
        self.pair_word: QHBoxLayout | None = None
        self.voice_turn = -1
        self.tone_pitch: QLabel | None = None
        self.course_pitch: QLabel | None = None
        self._course_examples: dict[tuple[str, str], list[str]] = {}
        self.course_back = "home"
        self.course_step = False
        self.copying = False
        self.copy_items: list[tuple[Word, list[str]]] = []
        self._copy_changed = False
        self.copy_button: QPushButton | None = None
        self.round_page = None
        self.kept: list[KeptPage] = []
        self.ahead: list[KeptPage] = []
        self.looked_at: KeptPage | None = None
        self._history_day: date | None = None
        self.keepable = False
        self.page_header: tuple[str, str, int] = ("", "", 0)
        self.page_audio: list = []
        self.page_step = None
        self.page_results, self.page_outcomes = None, None
        self.sentence = None
        self.sentence_try: SentenceTry | None = None
        self.sentence_box: QLineEdit | None = None
        self._sentence_needs_redraw = False
        self.news_item = None
        self.news_tokens: list = []
        self.news_standalone = False
        self.news_back = "home"
        self.news_show_pinyin = False
        self._news_fetching = False
        self._news_status = ""
        self._news_enriching: set[int] = set()
        self._news_fetched.connect(self._on_news_fetched)
        self._news_enriched.connect(self._on_news_enriched)
        self._poem = None
        self.course_dosed = False
        self.course_unit = None
        self.course_run: CourseRun | None = None
        self.course_ask: CourseAsk | None = None
        self.course_new: list = []
        self._settings_saved: KeptPage | None = None
        app = QApplication.instance()
        if app is not None:
            for signal in (app.screenAdded, app.screenRemoved):
                signal.connect(lambda _screen: QTimer.singleShot(0, self._screens_changed))
        if mic is not None and hearing is not None:
            mic.utterance.connect(self._on_utterance)
            mic.level.connect(self._on_level)
            hearing.heard.connect(self._on_heard)
            hearing.failed.connect(self._on_failed)
        if marker is not None:
            marker.graded.connect(self._sentence_graded)
        self.session: Session | None = None
        self.revealed = False
        self.shown_at = 0.0
        self.primary = None
        self.results: list[Answer] | None = None
        self.tested: list[Word] = []
        self.shown_words: list[Word] = []
        self.box_order: list[QLineEdit] = []
        self.inputs: list = []
        self.page_syllables: dict = {}
        self.warned = False
        self.check_button: QPushButton | None = None
        self._pause_button: QPushButton | None = None
        self.page = "home"  # one of PAGES
        self.settings_back: str | None = None
        self.list_back = "home"
        self.list_order = "new"
        self.list_search = ""
        self.list_found: list[str] = []
        self.list_holder: QVBoxLayout | None = None
        self.list_search_box: QLineEdit | None = None
        self.tones_back = "home"
        self.list_scroll = 0
        self.audio_refs: list[tuple[str, str]] = []
        self.started = False
        self.opened = False
        self.quiet = False
        self.pad: DrawingPad | None = None
        self.direction = "read"
        self.prompt = "both"
        self.explainers: list = []
        self.gaps: list[Gap] = []
        self.choices: list[Word] = []
        self.gap_views: list = []
        self.gaps_checked = False
        self.gaps_written = False
        self.gap_ms = 0
        self.tone: ToneAsk | None = None
        self._to_split: list[str] = []

        self.setWindowTitle(APP_NAME)
        self.resize(880, 900)
        self.setMinimumSize(560, 560)
        t.apply(self)

        central = QWidget()
        central.setObjectName("page")
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        top = QWidget()
        top_lay = QVBoxLayout(top)
        top_lay.setContentsMargins(30, 16, 30, 10)
        top_lay.setSpacing(8)
        row = QHBoxLayout()
        self.title = label("", 10, MUTED, bold=True, wrap=False, align=Qt.AlignLeft | Qt.AlignVCenter)
        self.count = label("", 10, MUTED, align=Qt.AlignRight | Qt.AlignVCenter, wrap=False)
        self.list_link = self._link("Word list  ·  W", self.show_word_list)
        keep = self.list_link.sizePolicy()
        keep.setRetainSizeWhenHidden(True)
        self.list_link.setSizePolicy(keep)
        self.list_link.hide()
        row.addWidget(self.title, 1)
        row.addWidget(self.list_link)
        row.addSpacing(18)
        row.addWidget(self.count)
        top_lay.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setObjectName("progress")
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setRange(0, 1000)
        top_lay.addWidget(self.progress)
        outer.addWidget(top)

        self.fold_timer = QTimer(self, singleShot=True, interval=60, timeout=self._open_folds)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(self.scroll, 1)
        self.footer = QWidget()
        self.footer_layout = QHBoxLayout(self.footer)
        self.footer_layout.setContentsMargins(24, 12, 24, 20)
        self.footer_layout.setSpacing(10)
        outer.addWidget(self.footer)
        self.setCentralWidget(central)

        for key in ("Return", "Enter"):
            QShortcut(QKeySequence(key), self, activated=self._enter, autoRepeat=False)
        QShortcut(QKeySequence("Space"), self, activated=self._space, autoRepeat=False)
        QShortcut(QKeySequence("R"), self, activated=self.replay)
        QShortcut(QKeySequence("Escape"), self, activated=self.hide)
        QShortcut(QKeySequence("A"), self, activated=lambda: self.accept_meaning())
        QShortcut(QKeySequence("Shift+A"), self, activated=lambda: self.add_meaning())
        QShortcut(QKeySequence("P"), self, activated=self.play_mine)
        QShortcut(QKeySequence("Alt+Left"), self, activated=self._go_back)
        QShortcut(QKeySequence("Alt+Right"), self, activated=self._go_forward)
        for n in range(0, 10):
            QShortcut(QKeySequence(str(n)), self, activated=lambda n=n: self._pick_key(n))
        live = self._unless_looking_back
        QShortcut(QKeySequence("W"), self, activated=live(self.show_word_list))
        QShortcut(QKeySequence("N"), self, activated=live(self.show_news_reader))
        QShortcut(QKeySequence("M"), self, activated=live(self.show_tone_mistakes))
        QShortcut(QKeySequence("V"), self, activated=live(self.show_sounds))
        QShortcut(QKeySequence("T"), self, activated=live(self.show_tones_page))
        QShortcut(QKeySequence("H"), self, activated=live(self._key_h))
        QShortcut(QKeySequence("C"), self, activated=live(self.show_course))
        QShortcut(QKeySequence("K"), self, activated=live(self.keep_going))
        QShortcut(QKeySequence("S"), self, activated=live(self.open_settings))
        QShortcut(QKeySequence("G"), self, activated=live(self.show_guide))
        QShortcut(QKeySequence("Ctrl+F"), self, activated=live(self._find_in_list))
        QShortcut(QKeySequence("Backspace"), self, activated=live(self._backspace))
        QShortcut(UNDO, self, activated=live(self._undo))
        QShortcut(REDO, self, activated=live(self._redo))
        for key in ("F1", "?"):
            QShortcut(QKeySequence(key), self, activated=live(self.show_pinyin_help))

    # ------------------------------------------------------------ explicit page lifecycle
    def _leave_page(self, *, keep_audio: bool = False, keep_listening: bool = False,
                    keep_pad: bool = False) -> None:
        """Deterministically stop speech/mic/pad and clear audio_refs before a page change."""
        if not keep_audio:
            self.speech.stop()
            self.audio_refs = []
        if not keep_listening:
            self._stop_listening()
        if not keep_pad:
            self._hide_pad()

    def _enter_page(self, page: str, *, keep_audio: bool = False, keep_listening: bool = False,
                    keep_pad: bool = False) -> None:
        """Transition to `page`, cleaning up hardware/audio and cross-page drill/tone state."""
        self._leave_page(keep_audio=keep_audio, keep_listening=keep_listening, keep_pad=keep_pad)
        if page != "settings":
            self._discard_settings_saved()
        self.page = page
        if page not in ("lesson", "sound", "course-say"):
            self.drill = self.drill_answer = self.drill_lay = self.drill_meter = self.drill_focus = None
        if page not in ("lesson", "hearing-run"):
            self.tone = None
            self.hear_run = None

    def _start_mic(self) -> bool:
        """Configure and start the microphone; returns False if unavailable or failed to open."""
        if self.quiet or self.mic is None:
            return False
        self.mic.configure(self.settings.microphone)
        return self.mic.start() is not False

    def _discard_settings_saved(self) -> None:
        saved = self._settings_saved
        if saved is None:
            return
        self._settings_saved = None
        for b in saved.footer:
            b.deleteLater()
        if saved.widget is not None:
            saved.widget.deleteLater()

    # ------------------------------------------------------------ window events
    def closeEvent(self, event):
        event.ignore()
        self.speech.stop()
        self.hide()

    def hideEvent(self, event):
        self._hide_pad()
        was_drill = self.drill_on
        self._stop_listening()
        if was_drill:
            self._show_drill()
        super().hideEvent(event)

    # ------------------------------------------------------------ writing pad & audio
    def _pen_display(self):
        return pen_display()

    def _strokes_to_give(self, char: Character) -> set[int]:
        return strokes_to_give(char)

    def _pad(self) -> DrawingPad | None:
        if not self.writing_possible():
            self._hide_pad()
            return None
        if self.pad is None:
            self.pad = DrawingPad(keys_to=self)
            self.pad.finished.connect(self._drawing_finished)
            self.pad.stroke_done.connect(self._after_stroke)
        return self.pad

    def writing_possible(self) -> bool:
        return self.settings.drawing and self._pen_display() is not None

    def speaking_possible(self) -> bool:
        return self.settings.speech and self.can_listen()

    def can_listen(self) -> bool:
        return (
            self.mic is not None and self.hearing is not None and not self.deaf
            and microphone.connected() and self.hearing.available()
        )

    def _show_pad(self, words: list[Word], given: list[set[int]] | None = None,
                  filled: list[bool] | None = None) -> bool:
        pad = self._pad()
        chars = [self.store.strokes(c) for w in words for c in w.hanzi]
        if pad is None or not any(chars):
            self._hide_pad()
            return False
        pad.start(
            chars, [len(w.hanzi) for w in words], given or [set() for _ in chars], font=self.pad_font,
            labels=[self._pad_label(w) for w in words], explain=self.prompt == "both",
            whole=[self._drawn_whole(c) for w in words for c in w.hanzi],
            short_labels=[self._pad_label(w, short=True) for w in words], filled=filled,
        )
        if not self.quiet:
            pad.show_on(self._pen_display())
        return True

    def _drawn_whole(self, ch: str) -> bool:
        return bool(self.store.strokes(ch)) and self.store.written_reliably(ch, WHOLE_FROM)

    def _pad_label(self, w: Word, short: bool = False) -> str:
        if short and self.prompt == "pinyin":
            return ""
        pieces = []
        if self.prompt != "meaning":
            size = PAD_READING_PT if self.prompt == "both" else PAD_LABEL_PT
            pieces.append(f"<span style='font-size:{size}pt'>{pinyin_html(w.pinyin)}</span>")
        if self.prompt == "meaning":
            shown = "; ".join(w.meanings[:3])
            if short:
                cut = mn.split_meaning(shown)
                shown = next(
                    ("; ".join(cut[:n]) for n in range(1, len(cut))
                     if self.store.clear_from(w.id, "meaning", ["; ".join(cut[:n])])),
                    "",
                )
                if not shown:
                    return ""
            pieces.append(f"<span style='font-size:{PAD_LABEL_PT}pt'>{html.escape(shown)}</span>")
        elif self.prompt == "both":
            shown = "; ".join(mn.split_meaning(w.meanings[0])[:1] if short and w.meanings else w.meanings[:2])
            pieces.append(f"<span style='font-size:{PAD_LABEL_PT}pt'>{html.escape(shown)}</span>")
        return PIECE_GAP.join(pieces)

    @staticmethod
    def _copy_label(reading: str, meanings: list[str], short: bool = False) -> str:
        pieces = [f"<span style='font-size:{PAD_READING_PT}pt'>{pinyin_html(reading)}</span>"]
        if shown := meanings[:1 if short else 2]:
            pieces.append(f"<span style='font-size:{PAD_LABEL_PT}pt'>{html.escape('; '.join(shown))}</span>")
        return PIECE_GAP.join(pieces)

    def _helped(self, ch: str) -> bool:
        return self.store.written_days(ch) < GIVE_UNTIL

    def _given_strokes(self, char: Character | None) -> set[int]:
        if char is None or not self._helped(char.ch):
            return set()
        return self._strokes_to_give(char)

    def _autoplay(self, setting: str, kind: str, ref) -> None:
        if not self.quiet and getattr(self.settings, setting):
            self.speech.play(kind, ref)

    def _autoplay_tested(self, setting: str) -> None:
        if not self.quiet and getattr(self.settings, setting):
            self.speech.play_all([("word", w.id) for w in self.tested])

    def _hide_pad(self) -> None:
        if getattr(self, "pad", None) is not None and self.pad.isVisible():
            self.pad.hide()

    def _after_stroke(self) -> None:
        if self.ahead:
            return
        self._show_drawn_parts()
        self._unwarn()
        self._unlock_check()
        if QApplication.activeWindow() is not self:
            self.activateWindow()

    def _show_drawn_parts(self) -> None:
        if self.page != "lesson" or self.direction != "write" or self.results is not None or self.pad is None:
            return
        notes = []
        for explainer, boxes, size in self.explainers:
            written = [b for b in (self.pad.boxes[i] for i in boxes if i < len(self.pad.boxes)) if b.char]
            explainer.setText("&nbsp;&nbsp;&nbsp;&nbsp;".join(
                h for b in written for h in self._explained_parts(b.char, size, b.drawn)
            ))
            notes.append(PIECE_GAP.join(
                h for b in written for h in self._explained_parts(b.char, PAD_PART_PT, b.drawn)
            ))
        if self.explainers:
            self.pad.set_notes(notes)

    def _drawing_finished(self) -> None:
        if self.ahead:
            return
        if self.copying:
            self._copy_judged()
            return
        if self.page == "lesson" and self.direction == "similar":
            if self.gaps_written:
                self._check()
            return
        if (
            self.page == "lesson" and self.results is None and self.direction == "write"
            and all(f.text().strip() for f in self._fields())
        ):
            if not self.warned and self._unfinished():
                self._warn()
                return
            self._check()

    # ------------------------------------------------------------ keyboard handling
    def _writing(self) -> bool:
        if self.page != "lesson" or self.pad is None:
            return False
        if self.direction == "similar":
            return self.gaps_written and not self.gaps_checked
        return self.direction in ("write", "copy") and self.results is None

    def _backspace(self) -> None:
        if self.page == "unit":
            self.course_saying()
        elif self.tone is not None:
            self._tone_back()
        elif self._writing():
            self.pad.undo()
        elif self.drill is not None:
            self._drill_start()
        else:
            self._say_again()

    def _undo(self) -> None:
        if self._writing():
            self.pad.undo()
        elif self.tone is not None:
            self._tone_back()

    def _redo(self) -> None:
        if self._writing():
            self.pad.redo()
        elif self.tone is not None:
            self._tone_redo()

    def _pick_key(self, n: int) -> None:
        """Number key: looked-back group accept (1–9), course choice, tone, group accept (1–9), or gap pick."""
        if self.ahead:
            if (
                1 <= n <= 9 and self.looked_at is not None and self.looked_at.results
                and len(self.looked_at.results) > 1 and n <= len(self.looked_at.results)
            ):
                self._accept_kept(self.looked_at.results[n - 1], add=False)
            return
        if self.page == "course-hear":
            self._course_key(n)
            return
        if n == 0:
            return
        if self.tone is not None and self.page in ("lesson", "hearing-run"):
            self._tone_key(n)
            return
        if self.page == "lesson" and self.results is not None and len(self.results) > 1:
            if 1 <= n <= min(9, len(self.results)):
                self.accept_meaning(self.results[n - 1])
            return
        self._pick_gap_key(n)

    def pad_key(self, event) -> None:
        """Handle a key event forwarded from the writing pad."""
        key = event.key()
        mods = event.modifiers()
        if key in (Qt.Key_Return, Qt.Key_Enter):
            if not event.isAutoRepeat():
                self._enter()
            return
        if key == Qt.Key_Escape:
            self.hide()
            return
        if key == Qt.Key_F1:
            if not self.ahead:
                self.show_pinyin_help()
            return
        if _pressed(event, UNDO):
            if not self.ahead:
                self._undo()
            return
        if _pressed(event, REDO):
            if not self.ahead:
                self._redo()
            return
        if mods == Qt.AltModifier and key in (Qt.Key_Left, Qt.Key_Right):
            self._go_back() if key == Qt.Key_Left else self._go_forward()
            return
        if not self.ahead and isinstance(self.focusWidget(), QLineEdit):
            QApplication.sendEvent(self.focusWidget(), event)
            return
        if key == Qt.Key_Space and mods in (Qt.NoModifier, Qt.KeypadModifier):
            if not event.isAutoRepeat():
                self._space()
            return
        if key == Qt.Key_A and mods == Qt.ShiftModifier:
            self.add_meaning()
            return
        if mods not in (Qt.NoModifier, Qt.KeypadModifier):
            return
        if Qt.Key_0 <= key <= Qt.Key_9:
            self._pick_key(key - Qt.Key_0)
            return
        if key == Qt.Key_R:
            self.replay()
        elif key == Qt.Key_A:
            self.accept_meaning()
        elif key == Qt.Key_P:
            self.play_mine()
        elif not self.ahead:
            {
                Qt.Key_W: self.show_word_list,
                Qt.Key_N: self.show_news_reader,
                Qt.Key_M: self.show_tone_mistakes,
                Qt.Key_V: self.show_sounds,
                Qt.Key_K: self.keep_going,
                Qt.Key_T: self.show_tones_page,
                Qt.Key_H: self._key_h,
                Qt.Key_C: self.show_course,
                Qt.Key_Backspace: self._backspace,
                Qt.Key_S: self.open_settings,
                Qt.Key_G: self.show_guide,
            }.get(key, lambda: None)()

    def eventFilter(self, watched, event) -> bool:
        if (
            event.type() == QEvent.ShortcutOverride
            and (_pressed(event, UNDO) or _pressed(event, REDO))
            and self._writing()
        ):
            return True
        if (
            event.type() == QEvent.KeyPress and event.key() == Qt.Key_Backspace
            and not event.modifiers() and self._back_a_box(watched)
        ):
            return True
        return super().eventFilter(watched, event)

    def _back_a_box(self, box) -> bool:
        order = getattr(self, "box_order", [])
        k = next((i for i, b in enumerate(order) if b is box), None)
        if not k or not isinstance(box, QLineEdit) or box.text():
            return False
        owner = getattr(box, "owner", None)
        if isinstance(owner, PinyinBoxes) and owner._before(box) is not None:
            return False
        before = order[k - 1]
        before.setFocus()
        before.end(False)
        return True

    # ------------------------------------------------------------ session & open
    def prepare(self) -> None:
        self._ensure_session()
        if self.started:
            self.render()
        else:
            self.render_home()

    def _ensure_session(self) -> None:
        day = self.store.study_day()
        if self._history_day is not None and self._history_day != day:
            self._clear_history()
            self.deaf = False
        self._history_day = day
        writing, speaks = self.writing_possible(), self.speaking_possible()
        if (
            self.session is None or self.session.day != day or self.session.writing != writing
            or self.session.speaking != speaks
        ):
            if self.settings.drawing and not writing:
                log.info(
                    "no writing tests: no pen display among the screens (%s)",
                    ", ".join(f"{s.manufacturer()} {s.model()} {s.name()}".strip() for s in QApplication.screens()),
                )
            self.session = Session(self.store, self.settings, writing=writing, speaking=speaks)
            self.started = False
            self._prefetch()
        elif not self.session.queue and self.store.round_back(day) is not None and not self.store.is_done(day):
            self.session.build()
            self.started = False
            self._prefetch()
        elif not self.session.queue and self.session.queue_follow_ups():
            self.started = False
            self._prefetch()

    def _reset_session(self) -> None:
        """Clear session, in-flight page state, and look-back history cleanly."""
        self.session = None
        self.started = False
        self.deaf = False
        self.list_back = "home"
        self.round_page = None
        self.results = None
        self.sentence = None
        self.sentence_try = None
        self.sentence_box = None
        self._sentence_needs_redraw = False
        self._poem = None
        self.copying = False
        self.copy_items = []
        self._copy_changed = False
        self.course_step = False
        self.gaps = []
        self.gaps_checked = False
        self.gaps_written = False
        self.tone = None
        self.hear_run = None
        self._clear_history()
        self._discard_settings_saved()

    def _needs_prepare(self) -> bool:
        """Whether reopening the window should rebuild/redraw via `prepare()` rather than keeping current state."""
        day = self.store.study_day()
        if self.session is None or self.session.day != day:
            return True
        if self.ahead or self.page not in ("home", "done"):
            return False
        if self.session.writing != self.writing_possible() or self.session.speaking != self.speaking_possible():
            return True
        if not self.session.queue:
            if (self.store.round_back(day) is not None and not self.store.is_done(day)) or self.store.follow_ups_due(day):
                return True
        return False

    def open(self) -> None:
        """Show the window without wiping in-progress pages; rebuild only when needed."""
        if self._needs_prepare():
            self.prepare()
        elif not self.ahead and not self.quiet:
            if self._writing() and self.pad is not None and not self.pad.isVisible():
                screen = self._pen_display()
                if screen is not None:
                    self.pad.show_on(screen)
            if self._listening() and self.mic is not None and not self.mic.listening:
                self._start_mic()
        if self.opened:
            self.show()
        else:
            self.opened = True
            self.showMaximized()
        self.raise_()
        self.activateWindow()

    def save_picture(self, path: str) -> bool:
        if not self.isVisible():
            self.quiet = True
            try:
                if self._needs_prepare():
                    self.prepare()
            finally:
                self.quiet = False
        for _ in range(6):
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
            QCoreApplication.processEvents()
        if self.pad is not None and self.pad.isVisible():
            stem, dot, ext = path.rpartition(".")
            self.pad.grab().save(f"{stem}-pad.{ext}" if dot else f"{path}-pad")
        return self.grab().save(path)

    def _prefetch(self) -> None:
        steps = [st for st in self.session.queue if st.kind in ("test", "intro") and st.direction != "similar"]
        self.speech.prefetch([("word", st.ref) for st in steps])
        if self.session.speaking and not self.quiet:
            self.hearing.warm()
        if self.settings.drawing and self.pad_font:
            words = (self.store.word(st.ref) for st in steps if st.kind == "test")
            self._to_split = list(dict.fromkeys(c for w in words if w for c in w.hanzi))
            QTimer.singleShot(0, self._split_next)

    def _split_next(self) -> None:
        if not self._to_split:
            return
        char = self.store.strokes(self._to_split.pop(0))
        if char is not None and self.pad_font:
            glyphs.in_font(char, self.pad_font)
        QTimer.singleShot(0, self._split_next)

    def pinyin_help_dialog(self) -> PinyinHelp:
        return PinyinHelp(self.speech, self)

    def show_pinyin_help(self) -> None:
        self.speech.stop()
        self.pinyin_help_dialog().exec()

    def guide_dialog(self) -> Guide:
        return Guide(self.settings, self)

    def show_guide(self) -> None:
        if self.page in ("home", "done", "setup"):
            self.speech.stop()
            self.guide_dialog().exec()

    # ------------------------------------------------------------ page plumbing
    @property
    def hanzi_font(self) -> str:
        return self.settings.hanzi_font

    @property
    def pad_font(self) -> str | None:
        return None if self.settings.pad_style == "brush" else self.hanzi_font

    def _top(self, title: str, right: str = "", progress: float | None = None) -> None:
        self.title.setText(html.escape(title))
        self.count.setText(html.escape(right))
        if progress is None and self.session is not None:
            progress = self.session.progress
        self.progress.setValue(int((progress or 0) * 1000))

    def _open_folds(self) -> None:
        page = self.scroll.widget()
        folds = [f for f in page.findChildren(t.Fold) if f.auto and not f.clicked] if page is not None else []
        if not folds:
            return
        for f in folds:
            f.set_folded(True)
        room = max(self._page_height(), self.scroll.viewport().height())
        for f in folds:
            f.set_folded(False)
            if self._page_height() > room:
                f.set_folded(True)
        self._page_height()

    def _page_height(self) -> int:
        page = self.scroll.widget()
        page.ensurePolished()
        last = None
        h = 0
        for _ in range(6):
            for w in [page, *page.findChildren(QWidget)]:
                w.updateGeometry()
                if w.layout() is not None:
                    w.layout().invalidate()
            QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
            page.layout().activate()
            h = page.layout().totalHeightForWidth(page.width())
            if h == last:
                break
            last = h
        return h

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fold_timer.start()

    def _page(self, margins=(44, 32, 44, 32), max_width: int = NARROW, bare: bool = False) -> QVBoxLayout:
        self._pause_button = None
        page, lay = self._card_page(margins, max_width, bare)
        self._keep_page_left()
        self.scroll.setWidget(page)
        self.scroll.verticalScrollBar().setValue(0)
        return lay

    @staticmethod
    def _card_page(margins=(44, 32, 44, 32), max_width: int = NARROW, bare: bool = False) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        page.setObjectName("page")
        row = QHBoxLayout(page)
        row.setContentsMargins(22, 2, 22, 6)
        card = QFrame()
        card.setObjectName("bare" if bare else "card")
        card.setMaximumWidth(max_width)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(*margins)
        lay.setSpacing(10)
        row.addStretch(1)
        row.addWidget(card, 100)
        row.addStretch(1)
        return page, lay

    def _set_footer(self, buttons: list[QWidget]) -> None:
        self.page_results = self.page_outcomes = None
        if self.ahead:
            self._go_current()
        if self._can_go_back():
            buttons = [self._button("Back", self._go_back), *buttons]
        self._fill_footer(buttons)
        self.list_link.setVisible(self._round_redraw() is not None)
        self.keepable = (
            (self.page == "lesson" and self._round_redraw() is not None)
            or (self.page == "unit" and self.course_step)
        )
        self.page_header = (self.title.text(), self.count.text(), self.progress.value())
        self.page_audio = list(self.audio_refs)
        self.page_step = self._step_shown()

    def _fill_footer(self, buttons: list[QWidget]) -> None:
        while self.footer_layout.count():
            item = self.footer_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        self.footer_layout.addStretch(1)
        for b in buttons:
            self.footer_layout.addWidget(b)
            b.show()
        self.footer_layout.addStretch(1)

    def _button(self, text: str, fn, primary: bool = False, kind: type[QPushButton] = QPushButton) -> QPushButton:
        b = kind(text)
        b.setMinimumHeight(42)
        b.setMinimumWidth(150 if primary else 120)
        b.setFocusPolicy(Qt.NoFocus)
        b.setCursor(Qt.PointingHandCursor)
        b.setFont(t.font(11, bold=primary))
        if primary:
            b.setObjectName("primary")
        b.clicked.connect(fn)
        return b

    def _fitted(self, text: str, fn) -> QPushButton:
        b = self._button(text, fn, kind=FittedButton)
        b.setStyleSheet(f"padding: 8px {FittedButton.PADDING}px;")
        return b

    def _link(self, text: str, fn) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("link")
        b.setFocusPolicy(Qt.NoFocus)
        b.setCursor(Qt.PointingHandCursor)
        b.setFont(t.font(10))
        b.clicked.connect(fn)
        return b

    def _centred(self, lay: QVBoxLayout, *widgets: QWidget, spacing: int = 8) -> None:
        row = QHBoxLayout()
        row.setSpacing(spacing)
        row.addStretch(1)
        for w in widgets:
            row.addWidget(w)
        row.addStretch(1)
        lay.addLayout(row)

    def _page_links(self, lay: QVBoxLayout, explainer: bool = False) -> None:
        first = [
            self._link("Word list  ·  W", self.show_word_list),
            self._link("News  ·  N", self.show_news_reader),
            self._link("Pronunciation  ·  C", self.show_course),
            self._link("Settings  ·  S", self.open_settings),
        ]
        guide = self._link("Guide  ·  G", self.show_guide)
        if explainer:
            self._centred(lay, *first, spacing=24)
            self._centred(lay, guide, self._link("Pinyin explainer  ·  F1", self.show_pinyin_help), spacing=24)
        else:
            self._centred(lay, *first, guide, spacing=24)

    def _pronunciation_from(self) -> str | None:
        if self.page in ("home", "done"):
            return self.page
        return {
            "course": self.course_back,
            "hearing": self.hearing_back,
            "sounds": self.sounds_back,
            "tones": self.tones_back,
        }.get(self.page)

    def _pronunciation_tabs(self, lay: QVBoxLayout, current: str, back: str) -> None:
        opens = {
            "course": self.render_course,
            "hearing": self.render_tones_page,
            "sounds": self.render_sounds_list,
            "tones": self.render_tone_mistakes,
        }
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        for page, name, key in PRONUNCIATION:
            b = t.toggle(f"{name}  ·  {key}", page == current)
            if page == current:
                b.clicked.connect(lambda _checked=False, b=b: b.setChecked(True))
            else:
                b.clicked.connect(lambda _checked=False, page=page: opens[page](back=back))
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addSpacing(8)

    def _enter(self) -> None:
        if QApplication.activePopupWidget() is not None:
            return
        if self.primary:
            self.primary()

    def _space(self) -> None:
        if QApplication.activePopupWidget() is not None:
            return
        if self.page == "words" and not self.ahead:
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.value() + max(1, bar.pageStep()))
            return
        self._enter()

    def replay(self) -> None:
        if QApplication.activePopupWidget() is not None:
            return
        if len(self.audio_refs) == 1:
            self.speech.play(*self.audio_refs[0])
        elif self.audio_refs:
            self.speech.play_all(self.audio_refs)

    def _audio_button(self, kind: str, ref, shortcut: bool = True) -> QPushButton:
        if shortcut:
            self.audio_refs = [(kind, str(ref))]
        return pill_button(
            "▶   Listen  ·  R" if shortcut else "▶   Listen",
            self.replay if shortcut else (lambda kind=kind, ref=ref: self.speech.play(kind, ref)),
        )

    def _listen_all(self, refs: list[tuple[str, str]]) -> QPushButton:
        return pill_button("▶   Listen", lambda refs=list(refs): self.speech.play_all(refs))

    def _tile(self, big: str, small: str, big_size: float = 22, family: str | None = None) -> QFrame:
        tile, lay = t.frame("tile", margins=(14, 12, 14, 12), spacing=2)
        lay.addWidget(label(big, big_size, INK, bold=True, family=family, align=Qt.AlignCenter))
        lay.addWidget(label(small, 9.5, MUTED, align=Qt.AlignCenter))
        tile.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        return tile

    def _tile_grid(self, stats: list[tuple[str, str]]) -> QGridLayout:
        grid = QGridLayout()
        grid.setSpacing(10)
        across = 3 if len(stats) <= 6 else 4
        rows = (len(stats) + across - 1) // across
        last = len(stats) - (rows - 1) * across
        for i, (big, small) in enumerate(stats):
            row, col = divmod(i, across)
            shift = across - last if row == rows - 1 else 0
            grid.addWidget(self._tile(big, small), row, 2 * col + shift, 1, 2)
        for col in range(2 * across):
            grid.setColumnStretch(col, 1)
        return grid

    def _seal(self, size: int = 76) -> QLabel:
        dpr = self.devicePixelRatio()
        pm = icons.draw(int(size * dpr), dot=False)
        pm.setDevicePixelRatio(dpr)
        lab = QLabel()
        lab.setPixmap(pm)
        lab.setAlignment(Qt.AlignCenter)
        self.seal, self.seal_size = lab, size
        return lab

    def refresh_seal(self) -> None:
        lab = getattr(self, "seal", None)
        if lab is None:
            return
        try:
            dpr = self.devicePixelRatio()
            pm = icons.draw(int(self.seal_size * dpr), dot=False)
            pm.setDevicePixelRatio(dpr)
            lab.setPixmap(pm)
        except RuntimeError:
            self.seal = None

    # ------------------------------------------------------------ home, setup, done, settings
    def render_home(self) -> None:
        s = self.session
        status = self.store.status(
            self.settings.new_per_day, self.writing_possible(), self.speaking_possible(),
            goal=self.settings.words_per_day,
        )
        self._top(f"{status.day:%A} {status.day.day} {status.day:%B}", f"streak {plural(status.streak, 'day')}", progress=0)
        if status.done and not s.queue:
            self.render_done()
            return
        if not self.settings.set_up and not self.store.known_count():
            self.render_setup()
            return
        self._enter_page("home")
        lay = self._page(margins=(44, 40, 44, 28))
        lay.addStretch(1)
        lay.addWidget(self._seal(150))
        lay.addSpacing(6)
        lay.addWidget(label("今天这一轮", 34, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addWidget(label("Today's round", 12, MUTED, align=Qt.AlignCenter))
        lay.addSpacing(18)

        tests = len({st.ref for st in s.queue if st.kind == "test" and st.direction != "similar"})
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        if tests:
            tiles.addWidget(self._tile(str(tests), "word" + "s" * (tests != 1) + " to test"))
        if s.new_left:
            tiles.addWidget(self._tile(str(s.new_left), "new word" + "s" * (s.new_left != 1)))
        if s.similar_left:
            tiles.addWidget(self._tile(str(s.similar_left), "comparison" + "s" * (s.similar_left != 1)
                                       + " of similar words"))
        available_sentences = len(self.store.readable_sentence_ids())
        if self.settings.news_in_rounds:
            available_sentences += self.store.news_counts()[0]
        sentences = min(
            max(0, self.settings.sentences_per_day - self.store.sentences_done(s.day)),
            available_sentences,
        )
        if sentences:
            tiles.addWidget(self._tile(str(sentences), "sentence" + "s" * (sentences != 1) + " to read"))
        if tiles.count():
            lay.addLayout(tiles)
        if s.catch_up:
            lay.addSpacing(6)
            lay.addWidget(label("Catch-up day: tests only", 10.5, ACCENT, align=Qt.AlignCenter))
        lay.addSpacing(30)
        lay.addLayout(self._test_toggles())
        lay.addSpacing(10)
        self._page_links(lay, explainer=True)
        lay.addStretch(1)
        self.primary = self.start
        self._set_footer([self._button("Start  ⏎", self.start, primary=True)])

    def render_setup(self) -> None:
        self._enter_page("setup")
        self._top("Setup", progress=0)
        have = {"drawing": self._pen_display() is not None, "speech": microphone.connected()}
        lay = self._page(margins=(44, 40, 44, 28))
        lay.addStretch(1)
        lay.addWidget(self._seal(150))
        lay.addSpacing(6)
        lay.addWidget(label("你好", 34, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addWidget(label("Hello", 12, MUTED, align=Qt.AlignCenter))
        lay.addSpacing(22)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        row.addWidget(t.section("You have"), 0, Qt.AlignVCenter)
        row.addSpacing(4)
        for key, name in (("drawing", "A pen display"), ("speech", "A microphone")):
            row.addWidget(t.toggle(name, have[key], lambda on, key=key: have.__setitem__(key, on)))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(2)

        def start():
            self.settings.drawing, self.settings.speech = have["drawing"], have["speech"]
            self.settings.set_up = True
            self._settings_changed(rebuild=True)
            self.show_guide()
            self.prepare()
            self.status_changed.emit()

        self.primary = start
        self._set_footer([self._button("Start  ⏎", start, primary=True)])

    def start(self) -> None:
        if self.deaf:
            self.deaf = False
            if self.session is not None and self.session.speaking != self.speaking_possible():
                self._ensure_session()
        self.started = True
        self.render()

    def render_done(self) -> None:
        self._enter_page("done")
        self.primary = self.hide
        status = self.store.status(
            self.settings.new_per_day, self.writing_possible(), self.speaking_possible(),
            goal=self.settings.words_per_day,
        )
        totals = self.store.totals()
        first_right, tested = self.store.first_tries(status.day)
        tomorrow = len(self.store.due_ids(
            status.day + timedelta(days=1), self.writing_possible(), self.speaking_possible()
        ))
        self._top(f"{status.day:%A} {status.day.day} {status.day:%B}", f"streak {plural(status.streak, 'day')}", progress=1)
        lay = self._page(margins=(44, 40, 44, 28))
        lay.addStretch(1)
        lay.addWidget(self._seal(150))
        lay.addSpacing(6)
        again = self.store.follow_ups(status.day)
        back = self.store.round_back(status.day)
        still = (
            self.store.due_ids(status.day, self.writing_possible(), self.speaking_possible())
            if back is not None and back < self.store.day_end(status.day) else []
        )
        lay.addWidget(label("完成了！", 34, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addWidget(label("Done for now" if again or still else "Done for today", 12, MUTED, align=Qt.AlignCenter))
        lay.addSpacing(18)
        stats = [
            (str(status.streak), "day streak" if status.streak == 1 else "days streak"),
            (str(totals["words"]), "words learned"),
            (str(totals["chars"]), "characters you can read"),
            (str(totals["sentences"]), "sentences read"),
            (f"{first_right}/{tested}", "right first time today"),
            (str(tomorrow), f"words due tomorrow<br>rounds of {self.settings.words_per_day}"),
        ]
        if again:
            at = max(again[0][1], self.store.now()).astimezone().strftime("%H:%M")
            stats.insert(5, (str(len(again)), f"{'word' if len(again) == 1 else 'words'} to read again from {at}"))
        if still:
            at = max(back, self.store.now()).astimezone().strftime("%H:%M")
            stats.insert(len(stats) - 1, (
                str(len(still)),
                f"{'word' if len(still) == 1 else 'words'} still due today<br>next round at {at}",
            ))
        lay.addLayout(self._tile_grid(stats))
        poems = self.store.unlocked_poems()
        if poems:
            lay.addSpacing(8)
            names = "  ·  ".join(html.escape(p.title) for p in poems)
            lay.addWidget(label(f"Poems you can read: {names}", 12, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addSpacing(30)
        lay.addLayout(self._test_toggles())
        lay.addSpacing(10)
        self._page_links(lay)
        lay.addStretch(1)
        n = self.settings.new_per_day or 1
        buttons = [self._button(f"Learn {plural(n, 'more word')}", lambda: self._learn_more(n))]
        if any(m.learned for m in self.store.all_memory()):
            buttons.append(self._button("Keep going  ·  K", self.keep_going))
        buttons.append(self._button("Close  ⏎", self.hide, primary=True))
        self._set_footer(buttons)
        self.status_changed.emit()

    def _test_toggles(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        row.addWidget(t.section("Tests"), 0, Qt.AlignVCenter)
        row.addSpacing(4)
        reading = [key for key in READING if getattr(self.settings, key)]
        pen = self._pen_display() is not None
        for key, name in TESTED:
            usable = key != "drawing" or pen
            b = t.toggle(name, getattr(self.settings, key) and usable, lambda on, key=key: self._switch_test(key, on))
            b.setEnabled(reading != [key] and usable)
            row.addWidget(b)
            if not usable and self.settings.drawing:
                row.addWidget(label("No pen display found", 10, ACCENT, bold=True, wrap=False), 0, Qt.AlignVCenter)
        row.addStretch(1)
        return row

    def _screens_changed(self, _screen=None) -> None:
        if self.page in ("home", "done") and self.isVisible() and not self.ahead:
            self.prepare()

    def _switch_test(self, key: str, on: bool) -> None:
        setattr(self.settings, key, on)
        if key == "speech":
            self.deaf = False
        self._settings_changed(rebuild=True)
        self.prepare()
        self.status_changed.emit()

    def _settings_changed(self, *, rebuild: bool = True) -> None:
        self.settings.save()
        self.store.day_start_hour = self.settings.day_starts_hour
        self._restore_sound()
        if self.mic is not None:
            self.mic.configure(self.settings.microphone)
        self.deaf = False
        if rebuild:
            self._reset_session()

    def _restore_sound(self) -> None:
        self.speech.stop()
        self.speech.set_voice(self.settings.voice)
        self.speech.configure(self.settings.volume, self.settings.audio_output)

    def _preview_sound(self, voice: str, output: str, volume: int) -> None:
        self.speech.set_voice(voice)
        self.speech.configure(volume, output)
        self.speech.play("word", "L1-0271")

    def open_settings(self) -> None:
        """Open Settings from Home, Done, or a Word list not opened mid-round."""
        if self.page in ("home", "done") or (self.page == "words" and self.list_back != "round"):
            self.render_settings(back=self.page)

    def render_settings(self, back: str | None = None) -> None:
        """Open Settings, snapshotting the current page so Cancel returns without losing work."""
        if self.page == "settings":
            return
        if self.ahead:
            self._go_current()
        self._discard_settings_saved()
        if self.scroll.widget() is not None:
            self._settings_saved = self._snapshot_live_page()
        self.settings_back = back if back is not None else self.page
        self._enter_page("settings")
        self._top("Settings", progress=0)
        lay = self._page(max_width=NARROW)
        form = SettingsForm(self.settings, self._preview_sound)
        lay.addWidget(form)
        lay.addStretch(1)

        def save():
            if self.focusWidget() is form.server:
                form._server_changed()
                return
            if not form.valid():
                return
            before_round = tuple(getattr(self.settings, k) for k in ROUND_SETTINGS)
            before_display = (self.settings.hanzi_font, self.settings.pad_style)
            form.apply(self.settings)
            round_changed = tuple(getattr(self.settings, k) for k in ROUND_SETTINGS) != before_round
            display_changed = (self.settings.hanzi_font, self.settings.pad_style) != before_display
            self._settings_changed(rebuild=round_changed)
            self._leave_settings(saved=True, round_changed=round_changed, display_changed=display_changed)
            self.status_changed.emit()

        self.primary = save
        self._set_footer([
            self._button("Cancel", lambda: self._leave_settings(saved=False)),
            self._button("Save  ⏎", save, primary=True),
        ])

    def _leave_settings(self, *, saved: bool = False, round_changed: bool = False,
                        display_changed: bool = False) -> None:
        self._restore_sound()
        if round_changed:
            self._discard_settings_saved()
            if self.settings_back == "words" and self.list_back != "round":
                self._ensure_session()
                self.render_word_list()
            else:
                self.prepare()
            return
        if saved and display_changed and self.settings_back in ("home", "done", "words"):
            self._discard_settings_saved()
            if self.settings_back == "words":
                self.render_word_list()
            elif self.settings_back == "done":
                self.render_done()
            else:
                self.render_home()
            return
        if self._settings_saved is not None:
            saved_page = self._settings_saved
            self._settings_saved = None
            self._restore_snapshot(saved_page)
            if self._sentence_needs_redraw and self.page == "lesson" and self.sentence is not None:
                self._sentence_needs_redraw = False
                self._show_sentence(play=False)
            return
        if self.settings_back == "words":
            self._ensure_session()
            self.render_word_list()
        else:
            self.prepare()

    def keep_going(self) -> None:
        if self.page == "done":
            self.deaf = False
            if self.session.speaking != self.speaking_possible():
                self.session.speaking = self.speaking_possible()
            if self.session.next_round():
                self.started = True
                self.render()

    def _learn_more(self, n: int) -> None:
        self.deaf = False
        self.session.learn_more(n)
        self.started = True
        self._prefetch()
        self.status_changed.emit()
        self.render()

    # ------------------------------------------------------------ step dispatch
    def render(self) -> None:
        self.revealed = False
        self.results = None
        self.gaps = []
        self.gaps_checked = False
        self.gaps_written = False
        self.tone = None
        self.hear_run = None
        self.resay = self.drill = self.drill_answer = self.drill_lay = self.drill_meter = self.drill_focus = None
        self.course_step = self.copying = False
        self.copy_items = []
        self._copy_changed = False
        self.sentence = self.sentence_try = self.sentence_box = None
        self._sentence_needs_redraw = False
        self.news_item = None
        self.news_tokens = []
        self.news_standalone = False
        self._poem = None
        step = self.session.current()
        self._enter_page("lesson", keep_pad=(step.kind == "test"))
        self.status_changed.emit()
        if step.kind == "done":
            self.render_done()
        elif step.kind == "intro":
            self.render_intro(step)
        elif step.kind == "similar":
            self.render_similar(step)
        elif step.kind == "test" and step.direction == "similar":
            self.render_similar_test(self.session.group()[0])
        elif step.kind == "test":
            self.render_test(self.session.group())
        elif step.kind == "sentence":
            self.render_sentence(step)
        elif step.kind == "news":
            self.render_news(step)
        elif step.kind == "poem":
            self.render_poem(step)
        elif step.kind == "explain":
            self.render_explainer(step)
        elif step.kind == "sound":
            self.render_sounds(step)
        elif step.kind == "tone":
            self.render_tone_question(step)
        elif step.kind == "course":
            self.render_course_step()

    def _card_top(self, what: str) -> None:
        s = self.session
        parts = [plural(s.words_left, "word")] if s.words_left or not s.similar_left else []
        if s.similar_left:
            parts.append(plural(s.similar_left, "comparison"))
        self._top(what, f"{' and '.join(parts)} left")
