"""The lesson window: core shell, explicit page lifecycle, shortcuts, pad plumbing, home/done/setup/settings."""

from __future__ import annotations

import html
import logging
from datetime import date, timedelta

from PySide6.QtCore import QCoreApplication, QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QPainter, QShortcut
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

from . import audio, course as crs, glyphs, icons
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
from .widgets import AnswerBox, ClickRow, DesktopSidebar, FittedButton, InfoDialog, pill_button

log = logging.getLogger(__name__)

# All 18 page states of `LessonWindow.page`:
#   home | setup | done | settings | lesson | news | words | word | sounds | sound |
#   hearing | hearing-run | tones | course | unit | course-hear | course-say | poem
PAGES = (
    "home", "setup", "done", "settings", "lesson", "news", "words", "word", "sounds",
    "sound", "hearing", "hearing-run", "tones", "course", "unit", "course-hear", "course-say", "poem",
)


class _Seal(QWidget):
    """HiDPI-safe Hare seal painted directly at the widget's live device pixel ratio."""

    def __init__(self, size: int, parent: QWidget | None = None):
        super().__init__(parent)
        self._size = size
        self.setMinimumSize(size, size)
        self.setFixedHeight(size)
        self.setAttribute(Qt.WA_TranslucentBackground)

    def sizeHint(self) -> QSize:
        return QSize(self._size, self._size)

    def pixmap(self):
        dpr = max(1.0, float(self.devicePixelRatioF()))
        pm = icons.draw(max(1, round(self._size * dpr)), dot=False)
        pm.setDevicePixelRatio(dpr)
        return pm

    def paintEvent(self, _event) -> None:
        pm = self.pixmap()
        x = (self.width() - self._size) // 2
        y = (self.height() - self._size) // 2
        p = QPainter(self)
        p.drawPixmap(x, y, pm)
        p.end()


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
        self._deaf_reason = ""
        self._news_auto_fetched_day: date | None = None
        self._news_fetch_btn: QPushButton | None = None
        self._news_glossed_holder: QVBoxLayout | None = None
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
        self.listen_first = False
        self._sentence_peeked = False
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
        self._poem_revisit = False
        self._home_links: QWidget | None = None
        self._pron_tabs: QWidget | None = None
        self._sidebar_timer = QTimer(self)
        self._sidebar_timer.setSingleShot(True)
        self._sidebar_timer.setInterval(0)
        self._sidebar_timer.timeout.connect(self._refresh_sidebar)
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
        self._resume_mic_after_audio = False
        self._mic_resume_timer = QTimer(self, singleShot=True, timeout=self._resume_mic_from_audio)
        self._mic_fallback_timer = QTimer(self, singleShot=True, interval=5000, timeout=self._resume_mic_from_audio)
        finished = getattr(speech, "finished", None)
        self._speech_has_finished = hasattr(finished, "connect")
        if self._speech_has_finished:
            finished.connect(self._on_speech_finished)
        if marker is not None:
            marker.graded.connect(self._sentence_graded)
            if hasattr(marker, "enriched"):
                marker.enriched.connect(self._on_news_enriched)
        self.session: Session | None = None
        self._saved_session: Session | None = None
        self._practice_return = None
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
        self._audio_human_only: bool = False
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
        self.resize(1320, 880)
        self.setMinimumSize(560, 560)
        t.apply(self)

        central = QWidget()
        central.setObjectName("page")
        shell = QHBoxLayout(central)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        self._sidebar_user: bool | None = None
        self.sidebar = DesktopSidebar({
            "round": self._nav_to_round,
            "news": lambda: self._nav_from_sidebar(self.show_news_reader),
            "words": lambda: self._nav_from_sidebar(self.show_word_list),
            "course": lambda: self._nav_from_sidebar(self.show_course),
            "sounds": lambda: self._nav_from_sidebar(self.show_sounds),
            "hearing": lambda: self._nav_from_sidebar(self.show_tones_page),
            "tones": lambda: self._nav_from_sidebar(self.show_tone_mistakes),
            "pinyin": self.show_pinyin_help,
            "guide": self.show_guide,
            "settings": self.open_settings,
        })
        shell.addWidget(self.sidebar)

        main_wrap = QWidget()
        main_wrap.setObjectName("page")
        outer = QVBoxLayout(main_wrap)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        shell.addWidget(main_wrap, 1)

        top = QWidget()
        top_lay = QVBoxLayout(top)
        top_lay.setContentsMargins(24, 12, 24, 8)
        top_lay.setSpacing(7)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.sidebar_btn = QPushButton("☰")
        self.sidebar_btn.setObjectName("topbar")
        self.sidebar_btn.setFixedSize(34, 26)
        self.sidebar_btn.setFocusPolicy(Qt.NoFocus)
        self.sidebar_btn.setCursor(Qt.PointingHandCursor)
        self.sidebar_btn.setToolTip("Show or hide sidebar")
        self.sidebar_btn.clicked.connect(self._toggle_sidebar)
        self.title = label("", 10, MUTED, bold=True, wrap=False, align=Qt.AlignLeft | Qt.AlignVCenter)
        self.count = label("", 10, MUTED, align=Qt.AlignRight | Qt.AlignVCenter, wrap=False)
        self.list_link = self._link("Word list  ·  W", self.show_word_list)
        keep = self.list_link.sizePolicy()
        keep.setRetainSizeWhenHidden(True)
        self.list_link.setSizePolicy(keep)
        self.list_link.hide()
        self.settings_btn = QPushButton("Settings  ·  S")
        self.settings_btn.setObjectName("topbar")
        self.settings_btn.setFixedHeight(26)
        self.settings_btn.setFocusPolicy(Qt.NoFocus)
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setToolTip("Open settings (microphone, audio, pen display, grader)")
        self.settings_btn.clicked.connect(self.open_settings)
        keep_s = self.settings_btn.sizePolicy()
        keep_s.setRetainSizeWhenHidden(True)
        self.settings_btn.setSizePolicy(keep_s)
        row.addWidget(self.sidebar_btn)
        row.addWidget(self.title, 1)
        row.addWidget(self.list_link)
        row.addSpacing(8)
        row.addWidget(self.settings_btn)
        row.addSpacing(10)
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
        self.scroll.setFocusPolicy(Qt.NoFocus)
        outer.addWidget(self.scroll, 1)
        self.footer = QWidget()
        self.footer_layout = QHBoxLayout(self.footer)
        self.footer_layout.setContentsMargins(24, 12, 24, 20)
        self.footer_layout.setSpacing(10)
        outer.addWidget(self.footer)
        self.setCentralWidget(central)
        self._sync_sidebar_visibility()

        for key in ("Return", "Enter"):
            QShortcut(QKeySequence(key), self, activated=self._enter, autoRepeat=False)
        QShortcut(QKeySequence("Space"), self, activated=self._space, autoRepeat=False)
        QShortcut(QKeySequence("Shift+Space"), self, activated=self._shift_space, autoRepeat=False)
        QShortcut(QKeySequence("R"), self, activated=self.replay)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.replay)
        QShortcut(QKeySequence("Escape"), self, activated=self._escape)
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
        QShortcut(QKeySequence("Ctrl+Y"), self, activated=live(self._redo))
        for key in ("F1", "?"):
            QShortcut(QKeySequence(key), self, activated=live(self.show_pinyin_help))

    # ------------------------------------------------------------ explicit page lifecycle
    def _leave_page(self, *, keep_audio: bool = False, keep_listening: bool = False,
                    keep_pad: bool = False) -> None:
        """Deterministically stop speech/mic/pad and clear audio_refs before a page change."""
        if not keep_audio:
            self.speech.stop()
            self.audio_refs = []
            self._audio_human_only = False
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
        if page not in ("lesson", "settings"):
            self.box_order = []
        if page not in ("lesson", "sound", "course-say", "settings"):
            self.drill = self.drill_answer = self.drill_lay = self.drill_meter = self.drill_focus = None
        if page not in ("lesson", "hearing-run", "settings"):
            self.tone = None
            self.hear_run = None
        self._sync_sidebar_visibility()
        self._refresh_sidebar()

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
        preferred = getattr(self.settings, "pen_display", "")
        if preferred:
            for sc in QApplication.screens():
                if sc.name() == preferred:
                    return sc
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
        if filled and all(filled):
            self._hide_pad()
            return True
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

    def _enforces_human_audio(self) -> bool:
        return isinstance(self.speech, Speech) or callable(getattr(type(self.speech), "has_human", None))

    def _has_human_audio(self, kind: str, ref) -> bool:
        if self._enforces_human_audio():
            return bool(self.speech.has_human(kind, ref))
        return True

    def _speech_play(self, kind: str, ref, *, human_only: bool = False) -> bool:
        if human_only and self._enforces_human_audio():
            return bool(self.speech.play(kind, ref, human_only=True))
        return bool(self.speech.play(kind, ref))

    def _speech_play_all(self, items: list[tuple[str, str]], *, human_only: bool = False) -> None:
        if human_only and self._enforces_human_audio():
            self.speech.play_all(items, human_only=True)
            return
        self.speech.play_all(items)

    def _speech_request(self, kind: str, ref, *, human_only: bool = False) -> None:
        if human_only and self._enforces_human_audio():
            self.speech.request(kind, ref, human_only=True)
            return
        self.speech.request(kind, ref)

    def _autoplay(self, setting: str, kind: str, ref, *, human_only: bool = False) -> None:
        if not self.quiet and getattr(self.settings, setting):
            self._speech_play(kind, ref, human_only=human_only)

    def _autoplay_tested(self, setting: str, *, human_only: bool = False) -> None:
        if not self.quiet and getattr(self.settings, setting):
            self._speech_play_all([("word", w.id) for w in self.tested], human_only=human_only)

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
        if self.page == "lesson" and self.results is None and self.direction == "write":
            fields = self._fields()
            first_blank = next((f for f in fields if self._blank(f)), None)
            if first_blank is not None:
                if self.pad is not None and hasattr(self.pad, "show_notice"):
                    notice = (
                        "Type meaning in lesson window" if self.prompt == "pinyin"
                        else "Type pinyin in lesson window" if self.prompt == "meaning"
                        else "Finish typing in lesson window"
                    )
                    self.pad.show_notice(notice)
                self.activateWindow()
                first_blank.setFocus()
                return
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
        if self.tone is not None and self.page in ("lesson", "hearing-run"):
            self._tone_back()
        elif self._writing():
            self.pad.undo()
        elif self.page == "lesson" and self.direction == "similar" and not self.gaps_checked and not self.gaps_written:
            self._undo_gap()
        elif self.page == "course-say" and self.drill is not None and self.drill_answer is not None:
            self._drill_start()
        else:
            self._say_again()

    def _undo(self) -> None:
        if self._writing():
            self.pad.undo()
        elif self.page == "lesson" and self.direction == "similar" and not self.gaps_checked and not self.gaps_written:
            self._undo_gap()
        elif self.tone is not None and self.page in ("lesson", "hearing-run"):
            self._tone_back()

    def _redo(self) -> None:
        if self._writing():
            self.pad.redo()
        elif self.tone is not None and self.page in ("lesson", "hearing-run"):
            self._tone_redo()

    def _pick_key(self, n: int) -> None:
        """Number key: looked-back group accept (1–9), course choice, tone, group accept (1–9), or gap pick."""
        if QApplication.activePopupWidget() is not None:
            return
        if self.ahead:
            if (
                1 <= n <= 9 and self.looked_at is not None and self.looked_at.results
                and len(self.looked_at.results) > 1 and n <= len(self.looked_at.results)
            ):
                self._accept_kept(self.looked_at.results[n - 1], add=False)
            return
        if self.page == "course-hear":
            if n == 0 and self.course_ask is not None and self.course_ask.question.unit.kind == "tone":
                self._course_key(5)
            elif n > 0:
                self._course_key(n)
            return
        if self.tone is not None and self.page in ("lesson", "hearing-run"):
            self._tone_key(5 if n == 0 else n)
            return
        if n == 0:
            return
        if self.page == "lesson" and self.results is not None and len(self.results) > 1:
            if 1 <= n <= min(9, len(self.results)):
                self.accept_meaning(self.results[n - 1])
            return
        self._pick_gap_key(n)

    def pad_key(self, event) -> None:
        """Handle a key event forwarded from the writing pad."""
        if QApplication.activePopupWidget() is not None:
            return
        key = event.key()
        mods = event.modifiers()
        if key in (Qt.Key_Return, Qt.Key_Enter) and mods in (Qt.NoModifier, Qt.KeypadModifier):
            if not event.isAutoRepeat():
                self._enter()
            return
        if key == Qt.Key_Escape:
            self._escape()
            return
        if key == Qt.Key_F1 or key == Qt.Key_Question:
            if not self.ahead:
                self.show_pinyin_help()
            return
        if key == Qt.Key_R and mods == Qt.ControlModifier:
            self.replay()
            return
        is_undo = _pressed(event, UNDO)
        is_redo = _pressed(event, REDO) or (key == Qt.Key_Y and mods == Qt.ControlModifier)
        focused = self.focusWidget()
        if is_undo or is_redo:
            if not self.ahead and isinstance(focused, QLineEdit):
                if (is_undo and focused.isUndoAvailable()) or (is_redo and focused.isRedoAvailable()):
                    QApplication.sendEvent(focused, event)
                    return
            if not self.ahead:
                self._undo() if is_undo else self._redo()
            return
        if mods == Qt.AltModifier and key in (Qt.Key_Left, Qt.Key_Right):
            self._go_back() if key == Qt.Key_Left else self._go_forward()
            return
        if not self.ahead and isinstance(focused, QLineEdit):
            QApplication.sendEvent(focused, event)
            return
        if key == Qt.Key_Space and mods in (Qt.NoModifier, Qt.KeypadModifier):
            if not event.isAutoRepeat():
                self._space()
            return
        if key == Qt.Key_Space and mods == Qt.ShiftModifier:
            if not event.isAutoRepeat():
                self._shift_space()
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

    def keyPressEvent(self, event) -> None:
        key = event.key()
        mods = event.modifiers()
        if mods == Qt.NoModifier and not isinstance(self.focusWidget(), QLineEdit):
            bar = self.scroll.verticalScrollBar()
            if key == Qt.Key_Down:
                bar.setValue(bar.value() + max(1, bar.singleStep()))
                event.accept()
                return
            if key == Qt.Key_Up:
                bar.setValue(bar.value() - max(1, bar.singleStep()))
                event.accept()
                return
            if key == Qt.Key_PageDown:
                bar.setValue(bar.value() + max(1, bar.pageStep()))
                event.accept()
                return
            if key == Qt.Key_PageUp:
                bar.setValue(bar.value() - max(1, bar.pageStep()))
                event.accept()
                return
            if key == Qt.Key_Home:
                bar.setValue(bar.minimum())
                event.accept()
                return
            if key == Qt.Key_End:
                bar.setValue(bar.maximum())
                event.accept()
                return
        super().keyPressEvent(event)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.ShortcutOverride and self._writing():
            is_undo = _pressed(event, UNDO)
            is_redo = _pressed(event, REDO) or (
                event.key() == Qt.Key_Y and event.modifiers() == Qt.ControlModifier
            )
            if is_undo or is_redo:
                if isinstance(watched, QLineEdit):
                    if (is_undo and watched.isUndoAvailable()) or (is_redo and watched.isRedoAvailable()):
                        return super().eventFilter(watched, event)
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
        self._maybe_auto_fetch_news()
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
        self._saved_session = None
        self._practice_return = None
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
            if (
                self._writing() and self.pad is not None and not self.pad.isVisible()
                and not (self.pad.boxes and all(b.filled for b in self.pad.boxes))
            ):
                screen = self._pen_display()
                if screen is not None:
                    self.pad.show_on(screen)
            if self._listening() and self.mic is not None and not self.mic.listening:
                started = self._start_mic()
                self._refresh_speaking_mic_bar(listening=started)
            elif (
                self.page == "course-say" and self.drill is not None
                and self.drill_answer is None and not self.drill_on
            ):
                self._drill_start()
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
        if self.page == "setup":
            return
        self.speech.stop()
        self.pinyin_help_dialog().exec()

    def guide_dialog(self) -> Guide:
        return Guide(self.settings, self)

    def show_guide(self) -> None:
        if self.page == "setup":
            return
        self.speech.stop()
        self.guide_dialog().exec()

    # ------------------------------------------------------------ PC sidebar & desktop shell
    def _sync_sidebar_visibility(self) -> None:
        if not hasattr(self, "sidebar"):
            return
        on_setup = self.page == "setup"
        show = False if on_setup else (
            self._sidebar_user if self._sidebar_user is not None else self.width() >= 980
        )
        self.sidebar.setVisible(show)
        self.sidebar_btn.setVisible(not on_setup)
        self.settings_btn.setVisible(self.page not in ("setup", "settings") and not show and not self.ahead)
        self.list_link.setVisible(self._round_redraw() is not None and not show and not self.ahead)
        self.progress.setVisible(
            self.page in ("lesson", "done", "course", "unit", "hearing-run", "course-hear", "course-say")
        )
        for attr in ("_home_links", "_pron_tabs"):
            w = getattr(self, attr, None)
            if w is not None:
                try:
                    w.setVisible(not show)
                except RuntimeError:
                    setattr(self, attr, None)

    def _toggle_sidebar(self) -> None:
        self._sidebar_user = not self.sidebar.isVisible()
        self._sync_sidebar_visibility()

    def _course_summary(self) -> tuple[int, int, crs.Unit | None]:
        units = crs.tone_units() + [crs.Unit.parse(u) for u in self.store.course_units()]
        passed = sum(1 for u in units if crs.progress(self.store, u).passed)
        record = self._course_record()
        nxt = crs.current(self.store, can_say=self.speaking_possible(), record=record)
        return passed, len(units), nxt

    def _course_stage_short(self) -> str:
        try:
            passed, total, _nxt = self._course_summary()
            return f"{passed}/{total}" if total else ""
        except Exception:
            return ""

    def _queue_breakdown(self) -> tuple[int, int, int]:
        if self.session is None:
            return 0, 0, 0
        seen: dict[str, set[str]] = {"read": set(), "write": set(), "speak": set()}
        for st in self.session.queue:
            if st.kind == "test" and st.direction in seen:
                seen[st.direction].add(st.ref)
        return len(seen["read"]), len(seen["write"]), len(seen["speak"])

    def _hardware_lines(self) -> dict[str, str]:
        mic_desc, mic_ok = microphone.active_description(self.settings.microphone)
        listening = self._listening() or self.drill_on
        if not self.settings.speech:
            mic_html = f"<span style='color:{MUTED}'>Off</span> · {html.escape(mic_desc)}"
        elif self.deaf:
            mic_html = f"<span style='color:#c87018'>!</span> Paused (speech error) · {html.escape(mic_desc)}"
        elif listening:
            mic_html = f"<span style='color:#2c9a4a'>●</span> {html.escape(mic_desc)}"
        elif mic_ok:
            mic_html = f"<span style='color:#2c9a4a'>○</span> {html.escape(mic_desc)}"
        else:
            mic_html = f"<span style='color:{ACCENT}'>✕</span> {html.escape(mic_desc)}"

        pen = self._pen_display()
        if pen is None:
            pen_name = ""
        elif hasattr(pen, "manufacturer") and hasattr(pen, "model") and hasattr(pen, "name"):
            pen_name = f"{pen.manufacturer()} {pen.model()}".strip() or pen.name()
        else:
            pen_name = "Connected"
        if pen_name and self.settings.drawing:
            pen_html = f"<span style='color:#2c9a4a'>●</span> {html.escape(pen_name)}"
        elif pen_name:
            pen_html = f"<span style='color:{MUTED}'>Off</span> · {html.escape(pen_name)}"
        elif self.settings.drawing:
            pen_html = f"<span style='color:{ACCENT}'>✕</span> Not connected"
        else:
            pen_html = f"<span style='color:{MUTED}'>Off</span>"

        out_desc = audio.active_output_description(self.settings.audio_output)
        audio_html = f"{html.escape(out_desc)} · {self.settings.volume}%"
        grader_html = (
            "LLM · Auto (loaded model)" if self.settings.grading_model == translation.AUTO_MODEL
            else f"LLM · {html.escape(self.settings.grading_model)}" if self.settings.grading_model
            else "Local DeBERTa NLI"
        )
        return {
            "mic": mic_html,
            "pen": pen_html,
            "audio": audio_html,
            "grader": grader_html,
            "mic_listening": listening,
        }

    def _mid_test_locked(self) -> bool:
        if self.page == "lesson":
            return self._round_redraw() is None
        if self.page in ("hearing-run", "course-hear", "course-say") or (self.page == "unit" and self.course_step):
            return True
        if self.page == "settings" and self._settings_saved is not None:
            saved = self._settings_saved
            if saved.page_name == "lesson" and not saved.list_link:
                return True
            if saved.page_name in ("hearing-run", "course-hear", "course-say"):
                return True
        return False

    def _schedule_sidebar_refresh(self) -> None:
        if hasattr(self, "_sidebar_timer"):
            self._sidebar_timer.start()

    def _refresh_sidebar(self) -> None:
        if not hasattr(self, "sidebar"):
            return
        try:
            day = self.store.study_day()
            totals = self.store.totals()
            streak = self.store.streak(day)
            first_right, tested = self.store.first_tries(day)
            unseen_news, _total_news = self.store.news_counts()
            sent_done = self.store.sentences_done(day)
            s = self.session
            # Lightweight due-tomorrow count (only reading/write/speak due_ids without full status()/similar scan).
            tomorrow = len(self.store.due_ids(
                day + timedelta(days=1), self.writing_possible(), self.speaking_possible(),
            ))
            done_now = self.store.is_done(day) and (s is None or not s.queue)

            if self.page in ("home", "done", "lesson", "poem"):
                active = "round"
            elif self.page in ("unit", "course-hear", "course-say"):
                active = "round" if self.course_step else "course"
            elif self.page == "word":
                origin = getattr(self, "_word_origin", None)
                active = origin[5] if origin is not None else "words"
            elif self.page == "words":
                active = "words"
            elif self.page == "sound":
                active = "hearing" if self.sound_list == self.render_tones_page else "sounds"
            elif self.page == "sounds":
                active = "sounds"
            elif self.page in ("hearing", "hearing-run"):
                active = "hearing"
            elif self.page in ("news", "course", "tones", "settings"):
                active = self.page
            else:
                active = "round"

            locked = self._mid_test_locked() or bool(self.ahead)
            disabled: set[str] = set()
            tooltips: dict[str, str] = {}
            if self.page == "setup":
                disabled = {"round", "news", "words", "course", "sounds", "hearing", "tones", "pinyin", "guide", "settings"}
            elif locked:
                reason = (
                    "Press Next or Esc to return to the current page" if self.ahead
                    else "Finish or check the current question first"
                )
                keys = ("news", "words", "course", "sounds", "hearing", "tones")
                if self.ahead:
                    keys = (*keys, "pinyin", "guide", "settings")
                for key in keys:
                    disabled.add(key)
                    tooltips[key] = reason

            r_n, w_n, sp_n = self._queue_breakdown()
            if s is None:
                round_badge = ""
                round_summary = "Loading session…"
                prog = 0.0
            elif done_now:
                round_badge = "Done ✓"
                round_summary = "Round complete ✓"
                prog = 1.0
            elif s.words_left:
                round_badge = f"{s.words_left} left"
                parts = []
                if r_n:
                    parts.append(f"{r_n} read")
                if w_n:
                    parts.append(f"{w_n} write")
                if sp_n:
                    parts.append(f"{sp_n} speak")
                if s.new_left:
                    parts.append(f"{s.new_left} new")
                suffix = f" · {', '.join(parts)}" if parts else ""
                round_summary = f"{s.words_left} left{suffix}"
                prog = s.progress
            elif s.queue:
                round_badge = f"{len(s.queue)} left"
                round_summary = f"{plural(len(s.queue), 'step')} left"
                prog = s.progress
            else:
                round_badge = ""
                round_summary = "Ready to start"
                prog = 0.0

            stage = self._course_stage_short()
            badges = {
                "round": round_badge,
                "news": f"{unseen_news} · N" if unseen_news else "N",
                "words": f"{totals['words']} · W" if totals["words"] else "W",
                "course": f"{stage} · C" if stage else "C",
            }
            pct = f" ({round(100 * first_right / tested)}%)" if tested else ""
            acc_text = f"First-try today: <b>{first_right}/{tested}</b>{pct}" if tested else "First-try today: —"
            hw = self._hardware_lines()
            self.sidebar.refresh({
                "day_text": f"{day:%a} {day.day} {day:%b} · {plural(streak, 'day')} streak",
                "active": active,
                "disabled": disabled,
                "badges": badges,
                "tooltips": tooltips,
                "round_summary": round_summary,
                "progress": prog,
                "accuracy": acc_text,
                "sentences": f"Sentences: <b>{sent_done}/{self.settings.sentences_per_day}</b> · News: <b>{unseen_news}</b>",
                "vocab": f"Learned: <b>{totals['words']}</b> words · <b>{totals['chars']}</b> chars",
                "tomorrow": f"Due tomorrow: <b>{tomorrow}</b>",
                **hw,
            })
        except RuntimeError:
            pass

    def _nav_from_sidebar(self, fn) -> None:
        if self.page == "settings":
            self._discard_settings_saved()
            self._restore_sound()
            self.page = self.settings_back or "home"
        fn()

    def _nav_to_round(self) -> None:
        if self.ahead:
            self._go_current()
            return
        if self.page == "settings":
            self._leave_settings(saved=False)
            return
        if self.page == "hearing-run":
            self._stop_hearing()
            self._go_from_subpage(self.hearing_back)
            return
        if self.page == "poem":
            self._go_from_subpage(getattr(self, "_poem_back", "done"))
            return
        if self.page == "word":
            origin = getattr(self, "_word_origin", None)
            self._go_from_subpage(origin[6] if origin is not None else self.list_back)
            return
        if self.page == "words":
            self._go_from_subpage(self.list_back)
            return
        if self.page == "news":
            self._go_from_subpage(self.news_back)
            return
        if self.page in ("course", "hearing", "sounds", "sound", "tones"):
            self._go_from_subpage(self._pronunciation_from() or "home")
            return
        if self.page in ("unit", "course-hear", "course-say") and not self.course_step:
            self._go_from_subpage(self.course_back)

    def _go_from_subpage(self, back: str) -> None:
        if back == "round":
            self._back_to_round()
        elif back == "done":
            self.render_done()
        else:
            self.render_home()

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
        self._sync_sidebar_visibility()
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
        self.list_link.setVisible(
            self._round_redraw() is not None and not (hasattr(self, "sidebar") and self.sidebar.isVisible())
        )
        self.keepable = (
            (self.page == "lesson" and self._round_redraw() is not None)
            or (self.page == "unit" and self.course_step)
        )
        self.page_header = (self.title.text(), self.count.text(), self.progress.value())
        self.page_audio = list(self.audio_refs)
        self.page_step = self._step_shown()
        self._schedule_sidebar_refresh()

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
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)
        first = [
            self._link("Word list  ·  W", self.show_word_list),
            self._link("News  ·  N", self.show_news_reader),
            self._link("Pronunciation  ·  C", self.show_course),
        ]
        guide = self._link("Guide  ·  G", self.show_guide)
        if explainer:
            self._centred(hl, *first, spacing=24)
            self._centred(hl, guide, self._link("Pinyin explainer  ·  F1", self.show_pinyin_help), spacing=24)
        else:
            self._centred(hl, *first, guide, spacing=24)
        self._home_links = holder
        holder.setVisible(not (hasattr(self, "sidebar") and self.sidebar.isVisible()))
        lay.addWidget(holder)

    def _pronunciation_from(self) -> str | None:
        if self.page in ("home", "done"):
            return self.page
        if self.page == "poem":
            return getattr(self, "_poem_back", "done")
        if self.page == "lesson" and (redraw := self._round_redraw()) is not None:
            self.round_page = (redraw, self.title.text(), self.count.text(), self.progress.value())
            return "round"
        if self.page == "unit" and self.course_step and self.course_unit is not None:
            u = self.course_unit
            self.round_page = (lambda u=u: self.render_unit(u), self.title.text(), self.count.text(), self.progress.value())
            return "round"
        if self.page == "sound":
            return self.hearing_back if self.sound_list == self.render_tones_page else self.sounds_back
        if self.page == "word":
            origin = getattr(self, "_word_origin", None)
            return origin[6] if origin is not None else self.list_back
        return {
            "course": self.course_back,
            "unit": self.course_back,
            "hearing": self.hearing_back,
            "sounds": self.sounds_back,
            "tones": self.tones_back,
            "news": self.news_back,
            "words": self.list_back,
        }.get(self.page)

    def _pronunciation_tabs(self, lay: QVBoxLayout, current: str, back: str) -> None:
        opens = {
            "course": self.render_course,
            "hearing": self.render_tones_page,
            "sounds": self.render_sounds_list,
            "tones": self.render_tone_mistakes,
        }
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 8)
        hl.setSpacing(0)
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
        hl.addLayout(row)
        self._pron_tabs = holder
        holder.setVisible(not (hasattr(self, "sidebar") and self.sidebar.isVisible()))
        lay.addWidget(holder)

    def _enter(self) -> None:
        if QApplication.activePopupWidget() is not None:
            return
        if self.primary:
            self.primary()

    def _escape(self) -> None:
        if QApplication.activePopupWidget() is not None:
            return
        if self.ahead:
            self._go_current()
            return
        if self.page == "settings":
            self._leave_settings(saved=False)
            return
        if self.page == "words" and self.list_search_box is not None and self.focusWidget() is self.list_search_box:
            if self.list_search_box.text():
                self.list_search_box.clear()
            else:
                self.list_search_box.clearFocus()
            return
        if self.page == "hearing-run":
            self._stop_hearing()
            return
        if self.page in ("course-hear", "course-say"):
            self._stop_course_run()
            return
        if self.page == "word":
            back_fn = getattr(self, "_word_back_fn", None)
            (back_fn or self.render_word_list)()
            return
        if self.page == "sound":
            self.sound_list()
            return
        if self.page == "unit":
            self._finish_course_step() if self.course_step else self.render_course()
            return
        if self.page == "news" and self.news_standalone:
            self._leave_news_reader()
            return
        if self.page in ("words", "course", "sounds", "hearing", "tones", "poem"):
            self._nav_to_round()
            return
        self.hide()

    def _is_scrollable_page(self) -> bool:
        if self.ahead:
            return False
        if self.page in ("words", "word", "settings", "sounds", "sound", "hearing", "tones", "course", "unit", "poem"):
            return True
        if self.page == "news" and (self.revealed or self.news_item is None):
            return True
        return False

    def _space(self) -> None:
        if QApplication.activePopupWidget() is not None:
            return
        if self._is_scrollable_page():
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.value() + max(1, bar.pageStep()))
            return
        self._enter()

    def _shift_space(self) -> None:
        if QApplication.activePopupWidget() is not None:
            return
        if self._is_scrollable_page():
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.value() - max(1, bar.pageStep()))

    def _play_audio(self, kind: str, ref, *, human_only: bool = False) -> None:
        """Play a reference clip, pausing any live drill microphone first so speakers never echo."""
        if self.drill_on:
            if self.page == "course-say":
                was_active = self._pause_mic_for_audio()
                self._speech_play(kind, ref, human_only=human_only)
                if was_active and not getattr(self, "_speech_has_finished", False):
                    self._resume_mic_from_audio()
                return
            self._stop_listening()
            self._show_drill()
        self._speech_play(kind, ref, human_only=human_only)

    def replay(self) -> None:
        if QApplication.activePopupWidget() is not None:
            return
        if self._listening():
            w = self._word_to_say()
            if w is not None and self.prompt != "meaning" and self._speaking_has_listen(w):
                self._listen_in_speaking(w.id)
            return
        human_only = bool(getattr(self, "_audio_human_only", False))
        if self.drill_on:
            if self.page == "course-say":
                was_active = self._pause_mic_for_audio()
                if len(self.audio_refs) == 1:
                    self._speech_play(*self.audio_refs[0], human_only=human_only)
                elif self.audio_refs:
                    self._speech_play_all(self.audio_refs, human_only=human_only)
                if was_active and not getattr(self, "_speech_has_finished", False):
                    self._resume_mic_from_audio()
                return
            self._stop_listening()
            self._show_drill()
        if len(self.audio_refs) == 1:
            self._speech_play(*self.audio_refs[0], human_only=human_only)
        elif self.audio_refs:
            self._speech_play_all(self.audio_refs, human_only=human_only)

    def _audio_button(self, kind: str, ref, shortcut: bool | str = True, *, human_only: bool = False) -> QPushButton:
        if shortcut:
            self.audio_refs = [(kind, str(ref))]
            self._audio_human_only = human_only
        key = shortcut if isinstance(shortcut, str) else ("R" if shortcut else "")
        return pill_button(
            f"▶   Listen  ·  {key}" if key else "▶   Listen",
            self.replay if shortcut else (lambda kind=kind, ref=ref, ho=human_only: self._play_audio(kind, ref, human_only=ho)),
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

    def _seal(self, size: int = 76) -> QWidget:
        seal = _Seal(size, self)
        self.seal, self.seal_size = seal, size
        return seal

    def refresh_seal(self) -> None:
        seal = getattr(self, "seal", None)
        if seal is None:
            return
        try:
            seal.update()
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
        lay = self._page(margins=(38, 28, 38, 24), max_width=WIDE)

        left_pane, ll = t.pane()
        head = QHBoxLayout()
        head.setSpacing(18)
        head.addWidget(self._seal(92), 0, Qt.AlignVCenter)
        head_txt = QVBoxLayout()
        head_txt.setSpacing(2)
        head_txt.addWidget(label("今天这一轮", 32, family=self.hanzi_font))
        head_txt.addWidget(label("Today's round", 12, MUTED))
        head.addLayout(head_txt, 1)
        ll.addLayout(head)
        ll.addSpacing(12)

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
        want_sent = 0 if s.tail_built else max(0, self.settings.sentences_per_day - self.store.sentences_done(s.day))
        available_sentences = self.store.count_readable_sentences(want_sent, max_unknown=1) if want_sent else 0
        if want_sent and self.settings.news_in_rounds:
            available_sentences += self.store.news_counts()[0]
        sentences = min(want_sent, available_sentences)
        if sentences:
            tiles.addWidget(self._tile(str(sentences), "sentence" + "s" * (sentences != 1) + " to read"))
        if tiles.count():
            ll.addLayout(tiles)
        if s.catch_up:
            ll.addSpacing(6)
            ll.addWidget(label("Catch-up day: tests only", 10.5, ACCENT))
        ll.addSpacing(34)
        ll.addLayout(self._test_toggles())
        ll.addSpacing(10)
        self._page_links(ll, explainer=True)
        ll.addStretch(1)

        right_pane, rl = t.pane()
        r_n, w_n, sp_n = self._queue_breakdown()
        if tests:
            bd, bdl = t.frame("tint", margins=(16, 10, 16, 10), spacing=4)
            bdl.addWidget(t.section("Queue breakdown"))
            bits = [f"<b>Reading:</b> {r_n}"]
            if self.writing_possible():
                bits.append(f"<b>Writing:</b> {w_n}")
            if self.speaking_possible():
                bits.append(f"<b>Speaking:</b> {sp_n}")
            bits.append(f"<b>Total steps:</b> {len(s.queue)}")
            bdl.addWidget(label("&nbsp;&nbsp;·&nbsp;&nbsp;".join(bits), 10, INK))
            rl.addWidget(bd)

        # Preview words queued in today's round (clickable to inspect) + weak/leech highlights
        preview_ids = list(dict.fromkeys(
            st.ref for st in s.queue if st.kind in ("test", "intro") and st.direction != "similar"
        ))[:10]
        if preview_ids:
            pv_box, pvl = t.frame("tint", margins=(16, 12, 16, 12), spacing=6)
            pvl.addWidget(t.section("Up next in this round"))
            chip_flow = t.Flow(6)
            leeches = self.store.leech_ids(status.day)
            for wid in preview_ids:
                w = self.store.word(wid)
                tag = f"{w.hanzi} ·" if wid in leeches else w.hanzi
                btn = pill_button(tag, lambda wid=wid: self.render_word(wid, back=self.render_home))
                btn.setFont(t.font(12, family=self.hanzi_font))
                btn.setToolTip(f"{w.pinyin} — {'; '.join(w.meanings[:2])}")
                chip_flow.addWidget(btn)
            pvl.addLayout(chip_flow)
            rl.addWidget(pv_box)

        # Latest unread AI news teaser (non-duplicated desktop value)
        unseen_news, _total_news = self.store.news_counts()
        news_preview = self.store.choose_news_sentences(1) if unseen_news else []
        if news_preview:
            item = news_preview[0]
            nb, nbl = t.frame("tint", margins=(16, 12, 16, 12), spacing=5)
            nhead = QHBoxLayout()
            nhead.addWidget(t.section("AI news reader"), 1, Qt.AlignVCenter)
            nhead.addWidget(pill_button(f"Open ({unseen_news} unread)  ·  N", self.show_news_reader), 0, Qt.AlignVCenter)
            nbl.addLayout(nhead)
            snippet = item.zh if len(item.zh) <= 28 else item.zh[:27] + "…"
            nbl.addWidget(label(html.escape(snippet), 13.5, INK, family=self.hanzi_font))
            if item.source:
                nbl.addWidget(label(html.escape(item.source), 9, MUTED))
            rl.addWidget(nb)

        passed_n, total_n, nxt = self._course_summary()
        crs_box, crsl = t.frame("tint", margins=(16, 12, 16, 12), spacing=5)
        crs_head = QHBoxLayout()
        crs_head.addWidget(t.section("Pronunciation course"), 1, Qt.AlignVCenter)
        crs_head.addWidget(label(f"{passed_n}/{total_n} passed", 9.5, MUTED, wrap=False), 0, Qt.AlignVCenter)
        crs_head.addSpacing(8)
        crs_head.addWidget(pill_button("Open  ·  C", self.show_course), 0, Qt.AlignVCenter)
        crsl.addLayout(crs_head)
        if nxt is not None:
            p = crs.progress(self.store, nxt)
            part = "saying" if p.hearing_passed else "hearing"
            crsl.addWidget(label(
                f"Next: <b>{html.escape(nxt.name)}</b> ({part})", 9.5, INK,
            ))
        else:
            crsl.addWidget(label("All pronunciation course units passed.", 9.5, INK))
        rl.addWidget(crs_box)

        poems = self.store.unlocked_poems()
        if poems:
            pb, pbl = t.frame("tint", margins=(16, 12, 16, 12), spacing=6)
            pbl.addWidget(t.section("Poems you can read"))
            pflow = t.Flow(6)
            for p_item in poems:
                btn = pill_button(p_item.title, lambda pid=p_item.id: self._revisit_poem(pid, back="home"))
                btn.setFont(t.font(11.5, family=self.hanzi_font))
                pflow.addWidget(btn)
            pbl.addLayout(pflow)
            rl.addWidget(pb)
        rl.addStretch(1)

        lay.addWidget(t.Columns([left_pane, right_pane], min_width=400, most=2, spacing=(32, 20)))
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
            prow = QHBoxLayout()
            prow.setSpacing(8)
            prow.addStretch(1)
            prow.addWidget(label("Poems you can read:", 10.5, MUTED, wrap=False), 0, Qt.AlignVCenter)
            for p in poems:
                btn = pill_button(p.title, lambda pid=p.id: self._revisit_poem(pid))
                btn.setFont(t.font(11.5, family=self.hanzi_font))
                prow.addWidget(btn)
            prow.addStretch(1)
            lay.addLayout(prow)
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
        if self.pad is not None and self.pad.isVisible() and self._pen_display() is None:
            self._hide_pad()
        if self.page in ("home", "done") and self.isVisible() and not self.ahead:
            self.prepare()
        else:
            self._schedule_sidebar_refresh()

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
        self.speech.set_accent(self.settings.word_accent)
        self.speech.configure(self.settings.volume, self.settings.audio_output)

    def _preview_sound(self, voice: str, output: str, volume: int) -> None:
        self.speech.set_voice(voice)
        self.speech.configure(volume, output)
        self.speech.play("word", "L1-0271", prefer_verified=False)

    def open_settings(self) -> None:
        """Open Settings from any study page, returning cleanly without losing progress."""
        if self.page not in ("setup", "settings"):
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

        hw = self._hardware_lines()
        diag, dl = t.frame("tint", margins=(16, 11, 16, 11), spacing=4)
        dl.addWidget(t.section("Active hardware & engine"))
        dg = QGridLayout()
        dg.setHorizontalSpacing(18)
        dg.setVerticalSpacing(3)
        for row_i, (k_txt, v_txt) in enumerate((
            ("Microphone", hw["mic"]),
            ("Pen display", hw["pen"]),
            ("Audio output", hw["audio"]),
            ("Grader", hw["grader"]),
        )):
            dg.addWidget(label(k_txt, 9.5, MUTED, wrap=False), row_i, 0, Qt.AlignTop)
            dg.addWidget(label(v_txt, 9.5, INK), row_i, 1, Qt.AlignTop)
        dg.setColumnStretch(1, 1)
        dl.addLayout(dg)
        if self.settings_back == "lesson":
            dl.addSpacing(2)
            dl.addWidget(label(
                "Microphone, audio, font, and grader changes apply immediately and return you to your current question.",
                9, MUTED,
            ))
        lay.addWidget(diag)
        lay.addSpacing(6)

        form = SettingsForm(self.settings, self._preview_sound)
        lay.addWidget(form)
        rebuild_warn = label(
            "Changing round settings will rebuild today's queue on Save (recorded answers are kept).",
            9.5, ACCENT,
        )
        rebuild_warn.hide()
        lay.addSpacing(4)
        lay.addWidget(rebuild_warn)
        lay.addStretch(1)

        before_round = tuple(getattr(self.settings, k) for k in ROUND_SETTINGS)
        mid_lesson = (self.settings_back == "lesson" and self.session is not None and bool(self.session.queue))

        def _would_rebuild() -> bool:
            probe = Settings(**{k: getattr(self.settings, k) for k in self.settings.__dataclass_fields__})
            probe.words_per_day = form.words.value()
            probe.new_per_day = form.new.value()
            probe.sentences_per_day = form.sentences.value()
            probe.day_starts_hour = form.day_start.value()
            probe.news_in_rounds = form.news_in_rounds.isChecked()
            probe.pen_display = form.pen_display.currentData() or ""
            return tuple(getattr(probe, k) for k in ROUND_SETTINGS) != before_round

        def save():
            if not form.valid():
                return
            before_display = (self.settings.hanzi_font, self.settings.pad_style)
            form.apply(self.settings)
            round_changed = tuple(getattr(self.settings, k) for k in ROUND_SETTINGS) != before_round
            display_changed = (self.settings.hanzi_font, self.settings.pad_style) != before_display
            self._settings_changed(rebuild=round_changed)
            self._leave_settings(saved=True, round_changed=round_changed, display_changed=display_changed)
            self.status_changed.emit()

        save_btn = self._button("Save  ⏎", save, primary=True)

        def _check_rebuild_notice(*_a) -> None:
            warn = mid_lesson and _would_rebuild()
            rebuild_warn.setVisible(warn)
            save_btn.setText("Save & rebuild round  ⏎" if warn else "Save  ⏎")

        if mid_lesson:
            for ctrl in (form.words, form.new, form.sentences, form.day_start):
                ctrl.changed.connect(_check_rebuild_notice)
            form.news_in_rounds.toggled.connect(_check_rebuild_notice)
            form.pen_display.currentIndexChanged.connect(_check_rebuild_notice)

        self.primary = save
        self._set_footer([
            self._button("Cancel", lambda: self._leave_settings(saved=False)),
            save_btn,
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
        if saved and display_changed:
            back = self.settings_back
            rerender_map = {
                "home": self.render_home,
                "done": self.render_done,
                "words": self.render_word_list,
                "course": self.render_course,
                "sounds": self.render_sounds_list,
                "hearing": self.render_tones_page,
                "tones": self.render_tone_mistakes,
            }
            if back in rerender_map:
                self._discard_settings_saved()
                rerender_map[back]()
                return
            if back == "unit" and self.course_unit is not None:
                self._discard_settings_saved()
                self.render_unit(self.course_unit)
                return
            if back == "news" and self.news_item is not None and self.revealed:
                self._discard_settings_saved()
                self.page = "news"
                self._show_news(play=False)
                return
            if back == "lesson" and self._settings_saved is not None:
                saved_page = self._settings_saved
                self._settings_saved = None
                self._restore_snapshot(saved_page)
                if (redraw := self._round_redraw()) is not None:
                    redraw()
                self._sync_sidebar_visibility()
                self._refresh_sidebar()
                return
        if self._settings_saved is not None:
            saved_page = self._settings_saved
            self._settings_saved = None
            self._restore_snapshot(saved_page)
            if self._audio_resumes_mic():
                if self.mic is not None and not self.mic.listening and not self.quiet:
                    self._start_mic()
                self._refresh_speaking_mic_bar()
            if self._sentence_needs_redraw:
                if self.page in ("lesson", "news") and self.news_item is not None:
                    self._sentence_needs_redraw = False
                    self._show_news(play=False)
                elif self.page == "lesson" and self.sentence is not None:
                    self._sentence_needs_redraw = False
                    self._show_sentence(play=False)
            self._sync_sidebar_visibility()
            self._refresh_sidebar()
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
        if step.kind == "done" and getattr(self.session, "ad_hoc", False):
            self.session = self._saved_session
            self._saved_session = None
            self.started = False
            ret = self._practice_return
            self._practice_return = None
            if ret is not None:
                ret()
            else:
                self.prepare()
            return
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
