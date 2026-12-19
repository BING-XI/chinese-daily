"""The lesson window: one step at a time, driven by the keyboard (Enter, R, A, W, F1) and, in
speaking tests, the microphone."""

from __future__ import annotations

import base64
import html
import itertools
import logging
import math
import re
import time
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QBuffer, QCoreApplication, QEvent, QIODevice, QSize, Qt, QTimer, Signal
from PySide6.QtCore import QPointF
from PySide6.QtGui import (QColor, QFont, QFontInfo, QFontMetrics, QImage, QKeySequence, QPainter, QPainterPath,
                           QPen, QShortcut)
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
    QStyle,
    QStyleOptionButton,
    QStylePainter,
    QVBoxLayout,
    QWidget,
)

from . import course as crs
from . import families
from . import glyphs, icons
from . import hearing as hr
from . import meaning as mn
from . import microphone
from . import phones as ph
from . import pinyin as py
from . import sounds as snd
from . import speaking
from . import theme as t
from . import tones
from . import translation
from .audio import Speech
from .drawing import LABEL_PT as PAD_LABEL_PT, PART_PT as PAD_PART_PT, PIECE_GAP, READING_PT as PAD_READING_PT
from .drawing import DrawingPad, DrawingResult, pen_display
from .grading import pinyin_score, reading_score, writing_score
from .paths import APP_NAME
from .pinyin_boxes import GAP as PINYIN_GAP, PinyinBoxes
from .guide import Guide
from .pinyin_help import PinyinHelp
from .memory import THRESHOLD, Memory, lower_mark, missed, percent, right
from .session import Attempt, Session, Step, heard
from .settings import Settings
from .settings_page import READING, TESTED, SettingsForm
from .store import MIXUP_PREFIX, SOUND_PREFIX, TONE_MISTAKE_DAYS, CharInfo, Example, SimilarGroup, Store, Word, join_pinyin
from .strokes import Character, part_strokes, strokes_to_give
from .tts import TONE_EXAMPLES
from .theme import ACCENT, ADDED, INK, LINE, MUTED, TONE_COLOURS, TONE_NAMES, TONE_SHAPES, UNTIDY, label

LATIN = re.compile(r"[A-Za-zÀ-ɏ]+|[^A-Za-zÀ-ɏ]+")
# Examples for the typing hint; one that shares a character with the card would give it away.
log = logging.getLogger(__name__)

# the width of a page with little on it (home, tests, sentences, poems), and of a page of reading
# (a course lesson, a sound's page, a tone change, a tone explainer): until 5 December 2026 those
# were WIDE, and a line of the course ran to about 200 characters in a maximised window
NARROW = 760
READING_GROUP = 880  # the width of a reading test of a group: each word with two boxes beside it
SYLLABLE_ROOM = 125  # the room a syllable and its tone box have in a group's pinyin boxes, as in a word of two
WIDE = 1680  # the width of a page with a lot on it, which falls into columns where they fit
CARD_WIDTH = 360  # the narrowest card of a group's results: four fit side by side on a wide page
RESULTS_WIDE = 2000  # the width of a group's result page
TEST_PAUSE = 1.0  # seconds after a test appears before Enter or the Check button can check it
BACK_PAGES = 10  # the pages of a round that Back can go back through
AGAIN, NOT_AGAIN = "Again in this round", "Not again in this round"  # a result's line for a word not passed
NOT_COUNTED = "Not counted"  # a result's line for a word with a character written as another (_mixed_up)
MIXUP_LEAST = 0.5  # a drawing read as another character at least this likely may be that character (_mixed_up)
LIST_ORDERS = (("new", "Newest"), ("score", "Lowest score"))  # the word list's orders: (key, name)
# the four pronunciation pages, which share a row of tabs: (page, name, key)
PRONUNCIATION = (("course", "Course", "C"), ("hearing", "Tones", "T"), ("sounds", "Sounds", "V"),
                 ("tones", "Tone mistakes", "M"))
CHECK, CHECK_ANYWAY = "Check  ⏎", "Check anyway  ⏎"  # the second once something looks unfinished
GIVE_UNTIL = 2  # a character starts with strokes drawn until it is written without a stroke shown on this many days
WHOLE_FROM = 2  # a word is drawn whole once each of its characters is written without a stroke shown on this many days
MEANING_BOXES = ("meaning", "another meaning", "a third meaning")  # what a word's meaning boxes say when empty
UNSURE = 0.75  # a speaking result names the part the judge was least sure of, if it was less sure than this
# Right, nearly right and wrong are told by a mark in ink (✓ ≈ ✗), not by a colour: red, orange,
# green and blue are the tones'. Until 2026-12-04 they also meant wrong, nearly right and right,
# so that an orange dāo in a result read either way, and a hearing result showed a wrong first
# tone as a red 1 and a right one as a green 1.


def score_mark(score: float, lower: bool = False) -> str:
    """The mark for a try's score: ✓ right, ✗ a miss, ≈ between (memory.right, missed)."""
    return "✓" if right(score, lower) else "✗" if missed(score) else "≈"


def tick(ok: bool) -> str:
    """✓ or ✗, bold (HTML)."""
    return f"<b>{'✓' if ok else '✗'}</b>"


# ---------------------------------------------------------------- rich text helpers
def tone_spans(pinyin: str) -> list[tuple[str, int | None]]:
    """Pieces of the original pinyin string with the tone of each syllable."""
    out: list[tuple[str, int | None]] = []
    for run in LATIN.findall(pinyin):
        if not run[0].isalpha():
            out.append((run, None))
            continue
        try:
            sylls = py.split_marked(run)
        except ValueError:
            out.append((run, None))
            continue
        pos = 0
        for s in sylls:
            out.append((run[pos : pos + len(s.base)], s.tone))
            pos += len(s.base)
        if pos < len(run):
            out.append((run[pos:], None))
    return out


LATIN_STOPS = str.maketrans({"，": ",", "。": ".", "？": "?", "！": "!", "：": ":", "；": ";", "、": ","})


def pinyin_html(pinyin: str) -> str:
    """Pinyin as HTML, each syllable in its tone's colour, with Latin punctuation: a sentence's
    Chinese stops (？，) stood apart from the word before them, as though after a space, until
    5 December 2026 ("shénme ？")."""
    return "".join(
        html.escape(text) if tone is None else f'<span style="color:{TONE_COLOURS[tone]}">{html.escape(text)}</span>'
        for text, tone in tone_spans(pinyin.translate(LATIN_STOPS))
    )


def numbered_html(pinyin: str) -> str:
    """Pinyin as typed with tone numbers ("hao3"), coloured by tone; empty if it isn't pinyin."""
    try:
        spans = py.numbered_spans(pinyin)
    except ValueError:
        return ""
    return "".join(
        html.escape(text) if tone is None else f'<span style="color:{TONE_COLOURS[tone]}">{html.escape(text)}</span>'
        for text, tone in spans
    )


def hanzi_html(hanzi: str, pinyin: str) -> str:
    """Characters coloured by tone, when the syllables line up; neutral-tone ones stay ink."""
    try:
        sylls = py.split_marked(pinyin)
    except ValueError:
        return html.escape(hanzi)
    chars = list(hanzi)
    if len(sylls) == len(chars) - 1 and hanzi.endswith("儿"):
        sylls = sylls + [py.Syllable("er", 5)]
    if len(sylls) != len(chars):
        return html.escape(hanzi)
    return "".join(
        f'<span style="color:{TONE_COLOURS[s.tone] if s.tone in (1, 2, 3, 4) else INK}">{html.escape(c)}</span>'
        for c, s in zip(chars, sylls)
    )


def shapes_name(group: SimilarGroup) -> str:
    """What a group of look-alike characters is called on its pages: "mixed-up characters" for a
    pair mixed up in a writing test (Store.mixup_group), "sound-alike characters" for characters
    read alike (Store._sound_groups), else "look-alike characters"."""
    if group.id.startswith(MIXUP_PREFIX):
        return "mixed-up characters"
    return "sound-alike characters" if group.id.startswith(SOUND_PREFIX) else "look-alike characters"


# the word list's parts of speech (HSK 3.0), spelt out
POS = {"N": "noun", "V": "verb", "Adj": "adjective", "Adv": "adverb", "M": "measure word", "Conj": "conjunction",
       "Pron": "pronoun", "Prep": "preposition", "Aux": "particle", "Num": "number", "Suffix": "suffix",
       "Prefix": "prefix", "Intj": "interjection", "Phonetic": "sound word"}  # Aux: 助词 (的, 了, 吗)


def pos_text(pos: str) -> str:
    """A word's parts of speech in words: "verb, noun" for "V/N". Until 2026-12-04 the codes were
    shown as they are, and on a page with two words written the same way (还 hái and 还 huán) only
    "Adv" and "V" told them apart."""
    return ", ".join(POS.get(piece.strip(), piece.strip()) for piece in pos.split("/") if piece.strip())


def range_text(low: float, high: float) -> str:
    """A score's range as whole percentages ("40–75%"), or one percentage where they meet."""
    a, b = percent(low), percent(high)
    return f"{a}%" if a == b else f"{a}–{b}%"


def fmt_interval(d: timedelta) -> str:
    s = d.total_seconds()
    if s < 60:
        return "<1 min"
    if s < 3600:
        return f"{round(s / 60)} min"
    if s < 86400:
        return f"{round(s / 3600)} h"
    days = s / 86400
    if days < 30:
        n = round(days)
        return f"{n} day{'s' * (n != 1)}"
    if days < 365:
        return f"{days / 30:.1f} mo".replace(".0 mo", " mo")
    return f"{days / 365:.1f} yr"


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' * (n != 1)}"


def when(day: date | None, today: date) -> str:
    if day is None or day <= today:
        return "today"
    n = (day - today).days
    return "tomorrow" if n == 1 else f"in {n} days"


@dataclass
class BoxMark:
    """What one meaning box held, and its mark."""

    text: str
    mark: float  # 1 right, ½ nearly right, 0 wrong
    again: bool = False  # a right meaning, but one another box gave already
    accepted: bool = False  # counted as right by hand
    added: bool = False  # and added to the word's meanings (Add my meaning)


def mean_mark(boxes: list[BoxMark], none: float) -> float:
    """The meaning's mark: the mean of its boxes' marks, or `none` with no meaning asked for."""
    return sum(box.mark for box in boxes) / len(boxes) if boxes else none


def typed_meanings(boxes: list[BoxMark]) -> str:
    return "; ".join(box.text for box in boxes if box.text)


@dataclass
class Answer:
    word: Word
    pinyin: str
    check: py.CheckResult | None
    pinyin_ok: bool
    pinyin_half: bool  # the sounds are right but a tone is wrong or missing
    meaning_asked: bool
    meaning: str  # what the meaning boxes held, with semicolons between them
    meaning_ok: float  # 1 right, ½ nearly right, 0 wrong; with several boxes, the mean of their marks
    ms: int
    drawing: DrawingResult | None = None  # the writing test's result
    direction: str = "read"  # read: the character was shown; write: it had to be written
    swapped: bool = False  # the pinyin was typed in the meaning box and the meaning in the pinyin box
    accepted: bool = False
    prompt: str = "both"  # what a writing test showed: the pinyin and meanings, "pinyin" or "meaning"
    read_pinyin: bool = True  # whether a reading test asked for the pinyin (settings.test_pinyin)
    said: speaking.Heard | None = None  # what a speaking test heard (None: nothing was said)
    tones: bool = True  # whether a speaking test counted the tones (settings.test_tones)
    recording: str = ""  # the file a speaking test's utterance was saved to
    # one for each meaning box: a word with several uses is asked for as many as Store.uses_required
    boxes: list[BoxMark] = field(default_factory=list)
    # a writing test's characters written as others you know, (asked for, written) each (_mixed_up)
    mixed: tuple[tuple[str, str], ...] = ()
    step: object = None  # the round's step tested, and the try on record once Next has counted it,
    attempt_id: int | None = None  # so that its result looked back at can still accept a meaning

    @property
    def pinyin_asked(self) -> bool:
        if self.direction == "speak":
            return False
        return self.read_pinyin if self.direction == "read" else self.prompt == "meaning"

    @property
    def score(self) -> float:
        """From 0 to 1: reading by the meaning and each syllable's initial, final and tone; writing
        by the strokes written from memory (DrawingResult.score) and the pinyin or meaning asked
        besides (grading.py); speaking by each syllable's initial, final and tone as heard
        (speaking.py)."""
        if self.direction == "speak":  # a word heard wrong may be accepted as said right
            return self.said.score(self.tones, self.accepted) if self.said else 0.0
        if self.direction == "write":
            return writing_score(self.drawing.score if self.drawing else 0.0, self.check, self.pinyin_asked,
                                 self.meaning_ok if self.meaning_asked else 1.0)
        return reading_score(self.check, self.meaning_ok, self.pinyin_asked)


UNDO, REDO = QKeySequence("Ctrl+Z"), QKeySequence("Ctrl+Shift+Z")  # the user's G5 and G4 keys send these


def _pressed(event, keys: QKeySequence) -> bool:
    """Whether a key event is the keys."""
    return QKeySequence(event.keyCombination()) == keys


@dataclass
class ToneAsk:
    """A tone question on the page: the word played, its syllables, and the tones given so far."""

    step: Step
    word: Word
    syllables: list[py.Syllable]
    given: list[int]
    audio: tuple[str, str]  # the clip played, as Speech.play takes it
    checked: bool = False
    choices: tuple[int, ...] = (1, 2, 3, 4, 5)  # the tones offered: two in the first stage (hearing.py)
    taken: list[int] = field(default_factory=list)  # tones taken back (Undo), which Ctrl+Shift+Z puts back

    @property
    def wanted(self) -> int:
        """How many tones the question asks for: one for each syllable."""
        return len(self.syllables)

    def marks(self) -> list[bool]:
        """Whether each tone given is right."""
        return [py.tone_accepted(self.syllables, i, tone) for i, tone in enumerate(self.given)]


@dataclass
class HearingRun:
    """Questions on hearing asked in a row from the tones page (LessonWindow.practise_hearing)."""

    pair: tuple[int, int] | None  # the tone pair asked about, or None for pairs drawn by their misses
    contrast: tuple[int, int] | None = None  # the two tones offered, asked about alone (hearing.CONTRASTS)
    asked: list[str] = field(default_factory=list)  # the words asked so far
    right: int = 0

    def next(self, store) -> tuple[hr.Clip, tuple[int, int] | None] | None:
        """The run's next clip and the two tones it offers (None: all five), or None if it has
        asked hr.RUN questions or no word is left: on its pair with five tones, on its contrast,
        or as a lesson's question is chosen (hearing.question)."""
        if len(self.asked) >= hr.RUN:
            return None
        day, avoid = store.study_day(), set(self.asked)
        if self.pair:
            clip = hr.pick(store, day, avoid=avoid, pair=self.pair)
            return (clip, None) if clip else None
        if self.contrast:
            clip = hr.pick(store, day, avoid=avoid, contrast=self.contrast)
            return (clip, self.contrast) if clip else None
        return hr.question(store, day, avoid=avoid)


@dataclass
class CourseRun:
    """Questions asked, or words said, in a row in the course (course.py)."""

    unit: crs.Unit | None  # None: the check of sounds not yet said
    part: str  # hear | say
    total: int
    asked: list[str] = field(default_factory=list)  # the words so far
    right: int = 0


@dataclass
class CourseAsk:
    """A question of the course on the page, and the key of the answer given, once given."""

    question: crs.Question
    given: str | None = None
    voice: int = -1  # the other voice played last


@dataclass
class SentenceTry:
    """The English typed for the sentence on the page, once checked."""

    typed: str
    mark: float  # 1 right, ½ nearly right, 0 wrong (translation.py)
    accepted: bool = False  # counted as right with Accept my answer
    score: float = 0.0  # from 0 to 1, shown as a percentage (their request of 2026-12-15)
    grader: str = translation.WORDS  # what gave the score (translation.Grade)
    asked: int | None = None  # the grading process's request for it, until its grade comes in (translation.Marker)


@dataclass
class KeptPage:
    """A page of a round kept for Back (LessonWindow._go_back): the page as it was left, with its
    header and the clips its Listen buttons play; and for the page Back was pressed on, which comes
    back as it stands, its footer, what Enter did there, and whether it is kept in its turn."""

    widget: QWidget
    title: str
    count: str
    progress: int
    scroll: int
    audio: list
    footer: list = field(default_factory=list)
    primary: object = None
    list_link: bool = False
    keep: bool = False
    step: object = None
    focus: object = None  # the box the cursor was in, which has it again on the way back
    listening: bool = False  # whether the microphone was listening, as it is again on the way back
    results: list | None = None  # a result page's answers, which can still be accepted (_accept_kept)
    outcomes: list | None = None  # and what became of each


@dataclass
class Gap:
    """One sentence of a test of similar words: the words that fill its gap and the one picked; in a
    test written on the pad, the one written right, if it was."""

    example: Example
    fits: list[str]  # word ids
    picked: str | None = None
    drawing: DrawingResult | None = None  # written on the pad: how its character was written
    read_as: str = ""  # written on the pad: the character the writing reads as, where that is another

    @property
    def right(self) -> bool:
        return self.picked in self.fits


class AnswerBox(QLineEdit):
    """A box to type an answer in: `width` wide where there is room, and down to `least` where
    there isn't, so that boxes side by side never overlap."""

    def __init__(self, width: int, least: int):
        super().__init__()
        self.wanted = width
        self.setMinimumWidth(least)
        self.setMaximumWidth(width)

    def sizeHint(self) -> QSize:
        return QSize(self.wanted, super().sizeHint().height())


class ClickRow(QFrame):
    """A row of the word list; clicking it opens the word."""

    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("row")
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()


# ---------------------------------------------------------------- window
class FittedButton(QPushButton):
    """A button that draws its words smaller where they would not fit its width (their request,
    2026-12-06: the two buttons of a group's result card were cut off at both ends). Only the
    drawing changes: the button's own font and size hint stay those of the full-sized words, since
    changing the font on a resize made the layout and the font chase each other (it flickered)."""

    FULL, LEAST, PADDING = 11.0, 8.0, 8  # sizes in points; the room each side of the words, in place of the usual 20

    def _sized(self, size: float) -> QFont:
        f = QFont(self.font())
        f.setPointSizeF(size)
        return f

    def _fits(self) -> float:
        """The largest size at which this button's words fit its width."""
        size = self.FULL
        while (size > self.LEAST and QFontMetrics(self._sized(size)).horizontalAdvance(self.text())
               > self.width() - 2 * self.PADDING - 2):
            size -= 0.5
        return size

    def shown_size(self) -> float:
        """The size its words are drawn at: buttons joined as one share the smallest that fits."""
        row = [b for b in self.parent().children() if isinstance(b, FittedButton)] if self.parent() else [self]
        return min(b._fits() for b in row)

    def paintEvent(self, event) -> None:
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        painter = QStylePainter(self)
        painter.drawControl(QStyle.CE_PushButton, option)
        painter.setFont(self._sized(self.shown_size()))
        painter.setPen(QColor(t.INK))
        painter.drawText(self.rect(), Qt.AlignCenter, self.text())


class LessonWindow(QMainWindow):
    status_changed = Signal()

    def __init__(self, store: Store, settings: Settings, speech: Speech,
                 mic: microphone.Microphone | None = None, hearing: microphone.Hearing | None = None,
                 marker: translation.Marker | None = None):
        super().__init__()
        self.store = store
        self.settings = settings
        self.speech = speech
        self.mic = mic  # with `hearing`, what speaking tests need; without them there are none
        self.hearing = hearing
        self.marker = marker  # grades the English typed for a sentence; without it the word check does
        self.deaf = False  # the listening process failed: no more speaking tests in this run
        self.spoken: list[tuple[speaking.Heard, str] | None] = []  # a speaking test: what was heard of each word, and its recording
        self.utterances: list = []  # utterances not yet judged
        self.asking: int | None = None  # the request being judged
        # an utterance judged as each word written the same way not yet heard (_judge_next): each
        # request's word (its place on the page), and the answers in so far
        self.matching: dict[int, int] = {}
        self.matched: dict[int, speaking.Heard] = {}
        self.say_views: list[tuple[QLabel, QPushButton, QProgressBar]] = []  # each word, its mark and level meter
        # one word of a checked speaking test being said again: its place, the page's results and words
        self.resay: tuple[int, list[Answer], list[Word]] | None = None
        self.drill: Word | None = None  # the word an explainer page lets you say again
        self.drill_on = False  # whether it is being listened for
        self.drill_answer: Answer | None = None  # what was heard of it last
        self.drill_lay: QVBoxLayout | None = None  # where the page shows that
        self.drill_meter: QProgressBar | None = None
        self.drill_focus: tuple[str, str] | None = None  # on a sound's page: the sound a word is said for
        self.sounds_back = "home"  # the page the sounds list returns to
        self.sound_list = self.render_sounds_list  # the list a tone's or sound's page returns to
        self.hearing_back = "home"  # the page the tones page returns to
        self.hear_run: HearingRun | None = None  # questions on hearing asked in a row from the tones page
        self.pair_picked: tuple[int, int] | None = None  # the tone pair last clicked on the tones page
        self.pair_cells: dict[tuple[int, int], QFrame] = {}  # the tones page's pairs
        self.pair_word: QHBoxLayout | None = None  # where the tones page shows the word a pair played
        self.voice_turn = -1  # the other voice a question on hearing played last
        self.tone_pitch: QLabel | None = None  # on the result of a question on hearing: the pitch of the clip played
        self.course_pitch: QLabel | None = None  # the same on the result of a question of the course
        self._course_examples: dict[tuple[str, str], list[str]] = {}  # course words with each sound
        self.course_back = "home"  # the page the course returns to
        self.course_step = False  # the unit's page is the last page of the day's round (Step "course")
        self.copying = False  # the copy page is up (render_copy)
        self.copy_button: QPushButton | None = None  # its Done or Next button
        self.round_page = None  # the page of a round the word list was opened from (_back_to_round)
        # Back (since 2026-12-05, at their request): the round's pages left, oldest first; while one is
        # looked back at, the pages after it, the last being the page Back was pressed on
        self.kept: list[KeptPage] = []
        self.ahead: list[KeptPage] = []
        self.looked_at: KeptPage | None = None  # the page looked back at
        self.keepable = False  # the page shown is kept when the next page of the round replaces it
        self.page_header: tuple[str, str, int] = ("", "", 0)  # its header, clips and step once drawn
        self.page_audio: list = []
        self.page_step = None
        self.page_results, self.page_outcomes = None, None  # the result page shown, kept with it
        self.sentence = None  # the sentence on the page (render_sentence), and the English typed for it once checked
        self.sentence_try: SentenceTry | None = None
        self.sentence_box: QLineEdit | None = None
        self.course_dosed = False  # a run of that lesson is over, so Enter goes on
        self.course_unit: crs.Unit | None = None  # the course unit whose page is open
        self.course_run: CourseRun | None = None
        self.course_ask: CourseAsk | None = None
        self.course_new: list[crs.Unit] = []  # in the check of sounds not yet said: the word's new sounds
        app = QApplication.instance()
        if app is not None:  # the pen display plugged in or out (the screen list changes after the signal)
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
        self.primary = None  # callable for Enter
        self.results: list[Answer] | None = None  # one per word on the test page, once checked
        self.tested: list[Word] = []  # the words on the test page
        self.shown_words: list[Word] = []  # those shown filled in beside them (Session.shown_with)
        self.box_order: list[QLineEdit] = []  # the test's boxes in the order typed into (_chain_tabs)
        self.inputs: list[tuple[QLineEdit | None, list[QLineEdit]]] = []  # each word's pinyin box and meaning boxes
        # the syllables typed on this page, by character and reading: (character, base, tone) -> (boxes, place)
        self.page_syllables: dict[tuple[str, str, int | None], tuple[PinyinBoxes, int]] = {}
        self.warned = False  # the test page has marked what looks unfinished, so the next check goes ahead
        self.check_button: QPushButton | None = None
        self.page = "home"  # home | done | words | word | tones | settings | lesson
        self.settings_back: str | None = None  # the page the settings page returns to; None: the lesson
        self.list_back = "home"  # the page the word list returns to
        self.list_order = "new"  # the word list's order (LIST_ORDERS)
        self.list_search = ""  # what its search box holds
        self.list_found: list[str] = []  # the words it shows, in order
        self.list_holder: QVBoxLayout | None = None  # where its rows go (_fill_word_list)
        self.list_search_box: QLineEdit | None = None
        self.tones_back = "home"  # the page the tone mistakes return to
        self.list_scroll = 0
        self.audio_refs: list[tuple[str, str]] = []  # the clips R plays
        self.started = False
        self.opened = False  # shown once: the first time, it opens maximised
        self.quiet = False  # drawing the window for a picture: no sound, nothing on the pen display
        self.pad: DrawingPad | None = None
        self.direction = "read"  # this test: read (character shown), write (pinyin and meaning shown) or speak
        # what a writing test shows: the pinyin and meanings, "pinyin" or "meaning"; what a speaking
        # test shows: the characters and pinyin ("pinyin") or the characters alone ("hanzi")
        self.prompt = "both"
        self.explainers: list = []  # a writing test's parts explainers (see _show_drawn_parts)
        self.gaps: list[Gap] = []  # a test of similar words: its sentences
        self.choices: list[Word] = []  # the words that may fill them
        self.gap_views: list[tuple[QLabel, QLabel, list[QPushButton]]] = []  # each sentence's text, pinyin and buttons
        self.gaps_checked = False
        self.gaps_written = False  # the test of similar words is written on the pad (render_similar_test)
        self.gap_ms = 0  # how long the test of similar words took
        self.tone: ToneAsk | None = None  # a tone question on the page
        self._to_split: list[str] = []  # characters still to split into the hanzi font's strokes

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
        # centred like the count across from it: top-aligned, it stood 4 px above the count on every
        # page once the row kept the Word list link's room (5 December 2026)
        self.title = label("", 10, MUTED, bold=True, wrap=False, align=Qt.AlignLeft | Qt.AlignVCenter)
        self.count = label("", 10, MUTED, align=Qt.AlignRight | Qt.AlignVCenter, wrap=False)
        # the word list from a page of a round (_round_redraw): until 2026-12-04 it opened only from
        # the home and done pages, and Esc, which hides the window, was a round's only way out
        self.list_link = self._link("Word list  ·  W", self.show_word_list)
        # hidden, it keeps its room, so that the header is as tall on every page: until 5 December 2026
        # the header grew 8 px with the link, and each page moved down between a test and its result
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

        self.fold_timer = QTimer(self, singleShot=True, interval=60, timeout=self._open_folds)  # after a resize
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

        for key in ("Return", "Enter", "Space"):  # a held key presses once, not over and over
            QShortcut(QKeySequence(key), self, activated=self._enter, autoRepeat=False)
        QShortcut(QKeySequence("R"), self, activated=self.replay)
        QShortcut(QKeySequence("Escape"), self, activated=self.hide)
        # the other keys act on the page Back was pressed on, so they wait while one is looked back at
        live = self._unless_looking_back
        QShortcut(QKeySequence("A"), self, activated=lambda: self.accept_meaning())  # on a page looked back
        QShortcut(QKeySequence("Shift+A"), self, activated=lambda: self.add_meaning())  # at, that page's
        QShortcut(QKeySequence("W"), self, activated=live(self.show_word_list))
        QShortcut(QKeySequence("M"), self, activated=live(self.show_tone_mistakes))
        QShortcut(QKeySequence("V"), self, activated=live(self.show_sounds))
        QShortcut(QKeySequence("T"), self, activated=live(self.show_tones_page))
        QShortcut(QKeySequence("H"), self, activated=live(self._key_h))
        QShortcut(QKeySequence("C"), self, activated=live(self.show_course))
        QShortcut(QKeySequence("K"), self, activated=live(self.keep_going))
        QShortcut(QKeySequence("S"), self, activated=live(self.open_settings))
        QShortcut(QKeySequence("G"), self, activated=live(self.show_guide))
        QShortcut(QKeySequence("Ctrl+F"), self, activated=live(self._find_in_list))
        QShortcut(QKeySequence("P"), self, activated=live(self.play_mine))
        for n in range(0, 10):  # a word to fill a gap with, or a tone (typed into a box, a digit stays there)
            QShortcut(QKeySequence(str(n)), self, activated=live(lambda n=n: self._pick_key(n)))
        QShortcut(QKeySequence("Backspace"), self, activated=live(self._backspace))
        QShortcut(UNDO, self, activated=live(self._undo))
        QShortcut(REDO, self, activated=live(self._redo))
        for key in ("F1", "?"):
            QShortcut(QKeySequence(key), self, activated=live(self.show_pinyin_help))

    # ------------------------------------------------------------ lifecycle
    def closeEvent(self, event):  # closing hides the window; the tray icon keeps running
        event.ignore()
        self.speech.stop()
        self.hide()

    def hideEvent(self, event):
        self._hide_pad()
        self._stop_listening()
        super().hideEvent(event)

    # ------------------------------------------------------------ writing pad
    def _pad(self) -> DrawingPad | None:
        """The writing pad on the pen display, when there is one and drawing is switched on."""
        if not self.writing_possible():
            self._hide_pad()
            return None
        if self.pad is None:
            self.pad = DrawingPad(keys_to=self)
            self.pad.finished.connect(self._drawing_finished)
            self.pad.stroke_done.connect(self._after_stroke)
        return self.pad

    def writing_possible(self) -> bool:
        """Whether writing tests can be given: drawing is switched on and a pen display is connected."""
        return self.settings.drawing and pen_display() is not None

    def _show_pad(self, words: list[Word], given: list[set[int]] | None = None,
                  filled: list[bool] | None = None) -> bool:
        """Boxes on the pad for writing words, each with its given strokes drawn and labelled with
        what this window shows of the word (_pad_label), and the characters `filled` in on a
        re-test given whole (_fill_in_right); False if there is no pad or no stroke data. Where
        this window explains the parts, the pad shows them too (_show_drawn_parts)."""
        pad = self._pad()
        chars = [self.store.strokes(c) for w in words for c in w.hanzi]
        if pad is None or not any(chars):
            self._hide_pad()
            return False
        pad.start(chars, [len(w.hanzi) for w in words], given or [set() for _ in chars], font=self.pad_font,
                  labels=[self._pad_label(w) for w in words], explain=self.prompt == "both",
                  whole=[self._drawn_whole(c) for w in words for c in w.hanzi],
                  short_labels=[self._pad_label(w, short=True) for w in words], filled=filled)
        if not self.quiet:
            pad.show_on(pen_display())
        return True

    def _drawn_whole(self, ch: str) -> bool:
        """Whether the character is drawn whole on the pad and judged at the end (drawing.py), so
        that it is written from memory with no stroke checked, shown or given along the way: once it
        has been written in full with no stroke shown on WHOLE_FROM days, whatever the other
        characters of its word (their choice of 2026-12-04; until then a word was drawn whole only
        once each of its characters was, and until 2026-12-03 only once the word's own writing had
        four right days, which no word had by the time it was next tested). A character drawn whole
        and not written right (_next) is written stroke by stroke again, until it is written with no
        stroke shown on a later day (Store.written_reliably)."""
        return bool(self.store.strokes(ch)) and self.store.written_reliably(ch, WHOLE_FROM)

    def _pad_label(self, w: Word, short: bool = False) -> str:
        """A word's label on the pad (HTML, one line): its pinyin and first two meanings, or for a
        word written from one of them (Session._prompt), that one alone (up to three meanings). With
        `short`, the label the pad shows where this one is too long for its word's boxes, before
        shrinking it (drawing.py): its pinyin and its first meaning up to the first semicolon, or for
        a word written from its meanings, as few of their pieces between semicolons as no other word
        begun fits (Store.clear_from); none for a word written from its pinyin, nor where every piece
        is needed. Until their request of 2026-12-18 it had the whole first meaning (爱好's "to like; to
        be fond of; to take pleasure in; to be keen on"), and a word written from its meanings had
        none. The meanings are in PAD_LABEL_PT and in ink, and the pinyin beside them in
        PAD_READING_PT, larger still, as a copy's label has them (_copy_label; their request of
        2026-12-06); pinyin alone is in PAD_LABEL_PT. Until then the pinyin was in PAD_LABEL_PT and
        the meanings in 15 pt, grey beside the pinyin."""
        if short and self.prompt == "pinyin":
            return ""
        pieces = []
        if self.prompt != "meaning":
            size = PAD_READING_PT if self.prompt == "both" else PAD_LABEL_PT
            pieces.append(f"<span style='font-size:{size}pt'>{pinyin_html(w.pinyin)}</span>")
        if self.prompt == "meaning":  # the meanings are what the word is written from
            shown = "; ".join(w.meanings[:3])
            if short:
                cut = mn.split_meaning(shown)
                shown = next(("; ".join(cut[:n]) for n in range(1, len(cut))
                              if self.store.clear_from(w.id, "meaning", ["; ".join(cut[:n])])), "")
                if not shown:
                    return ""
            pieces.append(f"<span style='font-size:{PAD_LABEL_PT}pt'>{html.escape(shown)}</span>")
        elif self.prompt == "both":
            shown = "; ".join(mn.split_meaning(w.meanings[0])[:1] if short and w.meanings else w.meanings[:2])
            pieces.append(f"<span style='font-size:{PAD_LABEL_PT}pt'>{html.escape(shown)}</span>")
        return PIECE_GAP.join(pieces)

    @staticmethod
    def _copy_label(reading: str, meanings: list[str], short: bool = False) -> str:
        """A copied character's label on the pad (HTML, one line): its reading in its word and that
        reading's first two meanings (Store.reading_in); with `short`, its first meaning. The reading
        is in PAD_READING_PT, larger than the meanings, which are in PAD_LABEL_PT and in ink, since
        they are what tells apart two characters read alike (在 and 再, both zài). Until 2026-12-06
        the reading was in PAD_LABEL_PT and the meanings in 15 pt grey, as a writing test's label had
        them, which they did not read on the tablet at its angle, and 在 was drawn for 再."""
        pieces = [f"<span style='font-size:{PAD_READING_PT}pt'>{pinyin_html(reading)}</span>"]
        if shown := meanings[:1 if short else 2]:
            pieces.append(f"<span style='font-size:{PAD_LABEL_PT}pt'>{html.escape('; '.join(shown))}</span>")
        return PIECE_GAP.join(pieces)

    def _helped(self, ch: str) -> bool:
        """Whether a writing test still helps with the character (strokes drawn for you):
        until it has been written in full without a stroke shown on GIVE_UNTIL separate days."""
        return self.store.written_days(ch) < GIVE_UNTIL

    def _given_strokes(self, char: Character | None) -> set[int]:
        """The strokes drawn for you in a writing test (strokes_to_give), while the character is helped with."""
        if char is None or not self._helped(char.ch):
            return set()
        return strokes_to_give(char)

    def _autoplay(self, setting: str, kind: str, ref) -> None:
        """Play a clip if the setting for this kind of page is on."""
        if not self.quiet and getattr(self.settings, setting):
            self.speech.play(kind, ref)

    def _autoplay_tested(self, setting: str) -> None:
        """Play the tested words one after another if the setting for this kind of page is on."""
        if not self.quiet and getattr(self.settings, setting):
            self.speech.play_all([("word", w.id) for w in self.tested])

    def _hide_pad(self) -> None:
        if getattr(self, "pad", None) is not None and self.pad.isVisible():
            self.pad.hide()

    def _after_stroke(self) -> None:
        """Explain the parts written so far. Touching the pen display can take focus from this
        window; take it back for typing."""
        self._show_drawn_parts()
        self._unwarn()
        if QApplication.activeWindow() is not self:
            self.activateWindow()

    def _show_drawn_parts(self) -> None:
        """Under each word of a writing test, here and on the pad, the parts of its characters that
        are on the pad in full (in strokes given or written), with their meanings."""
        if self.page != "lesson" or self.direction != "write" or self.results is not None or self.pad is None:
            return
        notes = []
        for explainer, boxes, size in self.explainers:
            written = [b for b in (self.pad.boxes[i] for i in boxes if i < len(self.pad.boxes)) if b.char]
            explainer.setText("&nbsp;&nbsp;&nbsp;&nbsp;".join(
                h for b in written for h in self._explained_parts(b.char, size, b.drawn)))
            notes.append(PIECE_GAP.join(
                h for b in written for h in self._explained_parts(b.char, PAD_PART_PT, b.drawn)))
        if self.explainers:
            self.pad.set_notes(notes)

    def _explained_parts(self, char: Character, size: float, drawn: set[int] | None = None) -> list[str]:
        """The character's parts that mean something of their own, each with its meaning (see
        _part_html), and a part Make Me a Hanzi leaves unnamed where a note names it (see
        _unnamed_html): those whose strokes are all in `drawn`, or all of them."""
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
                    unnamed = set()  # one note for all of them (非 has two)
                continue
            strokes = part_strokes(char, k)
            if len(part) == 1 and strokes and (drawn is None or strokes <= drawn) and self._part_meaning(info, part):
                out.append(self._part_html(info, part, size))
        return out

    def _unnamed_html(self, char: Character, strokes: set[int], text: str, size: float) -> str:
        """A part with no character of its own: its strokes, drawn as they are in the hanzi font,
        and what it is."""
        return f"{self._strokes_image(char.ch, strokes, size)} {html.escape(text)}"

    def _strokes_image(self, ch: str, strokes: set[int], size: float) -> str:
        """Some of a character's strokes as a picture (HTML), as tall as a character of `size`
        points in the hanzi font."""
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
        sharp = 2  # drawn at twice the size, for high-density screens
        img = QImage(width * sharp, math.ceil(height) * sharp, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(sharp * scale, sharp * scale)
        p.translate(1 / scale - box.left(), 0)
        p.fillPath(path, QColor(INK))
        p.end()
        return self._image_html(img, width, math.ceil(height), " align='middle'")

    def _drawing_finished(self) -> None:
        """The last stroke of a writing test: check it, once every box is filled in too, unless
        the pinyin typed has a syllable without a tone number (_unfinished). On the copy page, a copy
        drawn whole has been judged (Done on the pad); in a comparison written on the pad, every
        gap's character has (render_similar_test)."""
        if self.copying:
            self._copy_judged()
            return
        if self.page == "lesson" and self.direction == "similar":
            if self.gaps_written:
                self._check()
            return
        if (self.page == "lesson" and self.results is None and self.direction == "write"
                and all(f.text().strip() for f in self._fields())):
            if not self.warned and self._unfinished():  # a tone number missing from the pinyin typed
                self._warn()
                return
            self._check()

    def pad_key(self, event) -> None:
        """A key pressed while the pad had focus."""
        key = event.key()
        if key in (Qt.Key_Return, Qt.Key_Enter):
            if not event.isAutoRepeat():
                self._enter()
        elif key == Qt.Key_Escape:
            self.hide()
        elif key == Qt.Key_F1:
            self.show_pinyin_help()
        elif _pressed(event, UNDO):
            self._undo()
        elif _pressed(event, REDO):
            self._redo()
        elif isinstance(self.focusWidget(), QLineEdit):
            QApplication.sendEvent(self.focusWidget(), event)
        elif key == Qt.Key_A and event.modifiers() & Qt.ShiftModifier:
            self.add_meaning()
        else:
            {Qt.Key_R: self.replay, Qt.Key_A: self.accept_meaning, Qt.Key_W: self.show_word_list,
             Qt.Key_M: self.show_tone_mistakes, Qt.Key_V: self.show_sounds, Qt.Key_K: self.keep_going,
             Qt.Key_P: self.play_mine, Qt.Key_T: self.show_tones_page, Qt.Key_H: self._key_h,
             Qt.Key_C: self.show_course, Qt.Key_Backspace: self._backspace,
             Qt.Key_S: self.open_settings, Qt.Key_G: self.show_guide}.get(key, lambda: None)()

    def prepare(self) -> None:
        """Build today's session if needed and draw the current page."""
        self._ensure_session()
        if self.started:
            self.render()
        else:
            self.render_home()

    def _ensure_session(self) -> None:
        """Build today's session, unless the one there is still today's and gives the same kinds of test."""
        day = self.store.study_day()
        writing, speaks = self.writing_possible(), self.speaking_possible()
        if (self.session is None or self.session.day != day or self.session.writing != writing
                or self.session.speaking != speaks):
            if self.settings.drawing and not writing:
                log.info("no writing tests: no pen display among the screens (%s)",
                         ", ".join(f"{s.manufacturer()} {s.model()} {s.name()}".strip() for s in QApplication.screens()))
            self.session = Session(self.store, self.settings, writing=writing, speaking=speaks)
            self.started = False
            self._prefetch()
        elif not self.session.queue and self.store.round_back(day) is not None and not self.store.is_done(day):
            self.session.build()  # the day's round has come back (Store.round_back)
            self.started = False
            self._prefetch()
        elif not self.session.queue and self.session.queue_follow_ups():
            self.started = False  # words have come due to be read again: the home page counts them
            self._prefetch()

    def open(self) -> None:
        """Show the window: maximised the first time after the app starts, then as it was left."""
        self.prepare()
        if self.opened:
            self.show()
        else:
            self.opened = True
            self.showMaximized()
        self.raise_()
        self.activateWindow()

    def save_picture(self, path: str) -> bool:
        """Save this window, as it is or would be shown, to a PNG file (no screen capture).
        When the writing pad is on the pen display, it is saved next to it as NAME-pad.png."""
        if not self.isVisible():
            self.quiet = True  # no sound, and nothing on the pen display
            try:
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
        if self.session.speaking and not self.quiet:  # load the speech model before the first word is said
            self.hearing.warm()
        if self.settings.drawing and self.pad_font:  # split the characters that may be written into the font's strokes
            words = (self.store.word(st.ref) for st in steps if st.kind == "test")
            self._to_split = list(dict.fromkeys(c for w in words if w for c in w.hanzi))
            QTimer.singleShot(0, self._split_next)

    def _split_next(self) -> None:
        """Split one character, then come back once the window has handled any input."""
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
        """The guide (guide.py), from the home and done pages (G) and after a first run's setup."""
        if self.page in ("home", "done", "setup"):
            self.speech.stop()
            self.guide_dialog().exec()

    # ------------------------------------------------------------ page plumbing
    @property
    def hanzi_font(self) -> str:
        return self.settings.hanzi_font

    @property
    def pad_font(self) -> str | None:
        """The font the writing pad draws its printed characters in: the hanzi font, or None for
        Make Me a Hanzi's own outlines, in a brush style (Settings.pad_style)."""
        return None if self.settings.pad_style == "brush" else self.hanzi_font

    def _top(self, title: str, right: str = "", progress: float | None = None) -> None:
        """The header: the page's title, the text across from it, and the bar under them, filled to
        `progress`, or as far as the round has gone if that is None. A page outside a round gives 0:
        until 5 December 2026 the word list, the sounds pages and the tone mistakes showed the round's
        bar, full and red after a round."""
        self.title.setText(html.escape(title))
        self.count.setText(html.escape(right))
        if progress is None and self.session is not None:
            progress = self.session.progress
        self.progress.setValue(int((progress or 0) * 1000))

    def _open_folds(self) -> None:
        """Open each fold on the page that may open by itself (theme.Fold.auto) where that leaves
        the page no taller than it is with them shut, or than the window when it fits in it, and
        shut the rest: a fold saves no space beside something taller, such as the etymology beside
        a card's longer column or a card beside a longer card."""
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
        self._page_height()  # laid out as the folds are left

    def _page_height(self) -> int:
        """The page's height as laid out now. Laying it out can rearrange its columns
        (theme.Columns), which changes heights again, so it is laid out until two passes agree."""
        page = self.scroll.widget()
        page.ensurePolished()
        last = None
        for _ in range(6):
            for w in [page, *page.findChildren(QWidget)]:
                w.updateGeometry()  # its parent layout's cached sizes of it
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
        """The page's card, to fill. A `bare` one, for a page of cards of its own, has no background
        or border, and its cards stand on the paper: until 5 December 2026 they stood in it, two
        frames one inside the other."""
        page, lay = self._card_page(margins, max_width, bare)
        self._keep_page_left()
        self.scroll.setWidget(page)
        self.scroll.verticalScrollBar().setValue(0)
        return lay

    @staticmethod
    def _card_page(margins=(44, 32, 44, 32), max_width: int = NARROW, bare: bool = False) -> tuple[QWidget, QVBoxLayout]:
        """A page's widget and its card's layout (_page, which shows it)."""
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
        """The page's buttons, with Back before them where it can go back (`_can_go_back`)."""
        self.page_results = self.page_outcomes = None
        if self.ahead:  # the page Back was pressed on changes: it is shown again first
            while self.ahead:
                self._go_forward()
        if self._can_go_back():
            buttons = [self._button("Back", self._go_back), *buttons]
        self._fill_footer(buttons)
        # a page is drawn in full by now
        self.list_link.setVisible(self._round_redraw() is not None)
        self.keepable = ((self.page == "lesson" and self._round_redraw() is not None)
                         or (self.page == "unit" and self.course_step))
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

    # ------------------------------------------------------------ Back
    def _unless_looking_back(self, fn):
        """A key's action, which waits while a page is looked back at: it would act on the page Back
        was pressed on, which is not shown."""
        return lambda: None if self.ahead else fn()

    def _can_go_back(self) -> bool:
        """Whether Back can leave the page shown for the page of the round before it: wherever there is
        one and the page has Back (_backable). Since 2026-12-07, at their request, a test waiting for
        its answer has Back too, though the page before may show the answer; until then it had none,
        nor had the home and done pages or the course's lesson in a round. A sentence's result has
        none while its grade is still to come (_sentence_graded)."""
        return bool(self.kept) and self._backable() and not self._grading()

    def _grading(self) -> bool:
        """Whether the English typed for the sentence on the page waits for its grade."""
        return self.sentence_try is not None and self.sentence_try.asked is not None

    def _backable(self) -> bool:
        """Whether the page shown has Back, and takes the pages kept along: a page of a round, the
        course's lesson and its questions as the round's last page, and the home and done pages."""
        if self.page in ("home", "done"):
            return True
        if self.session is None:
            return False
        return self.page == "lesson" or (self.course_step and self.page in ("unit", "course-hear", "course-say"))

    def _keep_page_left(self) -> None:
        """Before a new page is shown (_page): the page left is kept for Back if it can be shown again
        as it stands (`keepable`: a page of the round other than a test waiting for its answer or the
        copy page, or the course's lesson as its last page) and the new page has Back too
        (_backable). A page looked back at, and the pages after it, go back among the kept pages.
        Until 2026-12-07 the home and done pages forgot them all."""
        if self.ahead:
            self._end_looking_back()
        elif (self._backable() and self.keepable and self.scroll.widget() is not None
              and not self._same_step(self.page_step)):
            scroll = self.scroll.verticalScrollBar().value()
            title, count, progress = self.page_header
            self._keep(KeptPage(self.scroll.takeWidget(), title, count, progress, scroll, self.page_audio,
                                results=self.page_results, outcomes=self.page_outcomes))
        self.keepable = False

    def _step_shown(self):
        """The step of the round at the head of its queue, which the page drawn belongs to."""
        queue = self.session.queue if self.session is not None else []
        return queue[0] if queue else None

    def _same_step(self, step) -> bool:
        """Whether the page drawn is of the step `step` a page left was of: the same page drawn again
        (a result after A, a sentence revealed), which is not kept as a page before it."""
        return step is not None and step is self._step_shown()

    def _keep(self, page: KeptPage) -> None:
        """Keep a page for Back, its buttons but Listen made inert: they acted on the page as it was
        then (a link to another page), and would act on the page shown now. Accept and Add my meaning
        in a group's card still act on its word's try (_accept_kept)."""
        self._inert(page)
        self.kept.append(page)
        while len(self.kept) > BACK_PAGES:
            self.kept.pop(0).widget.deleteLater()

    def _inert(self, page: KeptPage) -> None:
        for b in page.widget.findChildren(QPushButton):
            answer = b.property("answer")
            if b.objectName() != "pill" and not (answer is not None and page.results
                                                   and self._acceptable_kept(page.results[answer], b.property("adds"))):
                b.setEnabled(False)

    def _acceptable_kept(self, r: Answer, add: bool = False) -> bool:
        """Whether a try on a result page looked back at can still be accepted (Accept my meaning), or
        its meaning added (Add my meaning): it is on record (a character written as another is not)."""
        return (r.attempt_id is not None and r.step is not None and not r.mixed
                and (self._can_add(r) if add else self._can_accept(r)))

    def _accept_kept(self, r: Answer | None, add: bool) -> None:
        """Accept my meaning, or Add my meaning, on a result page looked back at (since 2026-12-08, at
        their request): the answer `r`, or the only one on the page that can be. The try on record is
        counted again (Session.regrade), and the page is drawn again with it."""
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
        page.outcomes[n] = self.session.regrade(r.step, r.attempt_id, r.direction, r.score, r.meaning_ok, r.accepted)
        single = len(results) == 1
        widget, lay = self._card_page(max_width=WIDE if single else RESULTS_WIDE, bare=not single)
        self._fill_result(lay, results, page.outcomes)
        scroll = self.scroll.verticalScrollBar().value()
        self.scroll.takeWidget().deleteLater()
        page.widget, page.audio, page.scroll = widget, list(self.audio_refs), scroll
        self._inert(page)
        self._show_kept(page)

    def _go_back(self) -> None:
        """Back: the page of the round before the one shown, as it was left. Next there shows the page
        after it, and in the end the page Back was first pressed on, as it was: its answers typed, its
        strokes drawn and its buttons (since 2026-12-05, at their request)."""
        if not self.kept:
            return
        scroll = self.scroll.verticalScrollBar().value()
        if self.ahead:
            self.looked_at.scroll = scroll
            self.scroll.takeWidget()
            self.ahead.insert(0, self.looked_at)
        elif self._can_go_back():
            self.speech.stop()
            focus, widget = QApplication.focusWidget(), self.scroll.takeWidget()
            listening = self.mic is not None and self.mic.listening
            if listening:  # nothing said while the page before is shown is taken as an answer
                self.mic.stop()
            self.ahead = [KeptPage(widget, self.title.text(), self.count.text(),
                                   self.progress.value(), scroll, list(self.audio_refs), self._take_footer(),
                                   self.primary, self.list_link.isVisibleTo(self), self.keepable, self.page_step,
                                   focus if focus is not None and widget.isAncestorOf(focus) else None,
                                   listening, self.page_results, self.page_outcomes)]
        else:
            return
        self._show_kept(self.kept.pop())

    def _go_forward(self) -> None:
        """Next on a page looked back at: the page after it."""
        if not self.ahead:
            return
        self.looked_at.scroll = self.scroll.verticalScrollBar().value()
        self.scroll.takeWidget()
        self.kept.append(self.looked_at)
        page = self.ahead.pop(0)
        if self.ahead:
            self._show_kept(page)
            return
        self.looked_at = None  # the page Back was pressed on
        self._show_page(page)
        self.primary = page.primary
        self._fill_footer(page.footer)
        self.list_link.setVisible(page.list_link)
        self.keepable = page.keep
        if page.listening and self.mic is not None and not self.quiet:
            self.mic.configure(self.settings.microphone)
            self.mic.start()
        if page.focus is not None:
            try:
                page.focus.setFocus()
            except RuntimeError:  # the box went since
                pass

    def _show_kept(self, page: KeptPage) -> None:
        """A kept page looked back at, with Back where there is a page before it and Next."""
        self.looked_at = page
        self._show_page(page)
        self.primary = self._go_forward
        buttons = [self._button("Back", self._go_back)] if self.kept else []
        if page.results and len(page.results) == 1 and self._acceptable_kept(page.results[0]):
            r = page.results[0]
            accept = self._button(f"{self._accept_label(r)}  ·  A", lambda: self.accept_meaning())
            buttons.append(self._joined(accept, self._button("Add my meaning  ·  ⇧A", lambda: self.add_meaning()))
                           if self._acceptable_kept(r, add=True) else accept)
        self._fill_footer(buttons + [self._button("Next  ⏎", self._go_forward, primary=True)])
        self.list_link.setVisible(False)

    def _show_page(self, page: KeptPage) -> None:
        self.title.setText(page.title)
        self.count.setText(page.count)
        self.progress.setValue(page.progress)
        self.scroll.setWidget(page.widget)
        self.audio_refs = page.audio

        def settle():  # laid out as a page drawn is (_render_result), then scrolled as it was
            self._open_folds()
            self.scroll.verticalScrollBar().setValue(page.scroll)
        QTimer.singleShot(0, settle)

    def _take_footer(self) -> list[QWidget]:
        """The footer's buttons, taken out and hidden, to be put back as they are (_fill_footer)."""
        out = []
        while self.footer_layout.count():
            item = self.footer_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                out.append(item.widget())
        return out

    def _end_looking_back(self) -> None:
        """A new page while a page is looked back at (one opened from it, or the window opened again):
        the pages looked back at go back among the kept pages, and the page Back was pressed on is
        left as a page shown would be (`_keep_page_left`)."""
        page = self.ahead.pop()
        self.looked_at.scroll = self.scroll.verticalScrollBar().value()
        self.scroll.takeWidget()
        self.kept += [self.looked_at, *self.ahead]
        self.ahead, self.looked_at = [], None
        for b in page.footer:
            b.deleteLater()
        if page.keep and self._backable() and not self._same_step(page.step):
            self._keep(replace(page, footer=[], primary=None))
        else:
            page.widget.deleteLater()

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
        """A button whose words shrink to fit it where its card is narrow."""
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
        """The home or done page's links. Pronunciation opens the course, the first of four pages
        that share a row of tabs (_pronunciation_tabs); until 2026-12-04 each of the four had a link
        here, five of the page's seven links."""
        first = [self._link("Word list  ·  W", self.show_word_list), self._link("Pronunciation  ·  C", self.show_course),
                 self._link("Settings  ·  S", self.open_settings)]
        guide = self._link("Guide  ·  G", self.show_guide)
        if explainer:  # five links are wider than a narrow page: two rows
            self._centred(lay, *first, spacing=24)
            self._centred(lay, guide, self._link("Pinyin explainer  ·  F1", self.show_pinyin_help), spacing=24)
        else:
            self._centred(lay, *first, guide, spacing=24)

    def _pronunciation_from(self) -> str | None:
        """Where a pronunciation page opened now goes back to: the home or done page it is opened
        from, or, from another of the four, where that one goes back; None from any other page."""
        if self.page in ("home", "done"):
            return self.page
        return {"course": self.course_back, "hearing": self.hearing_back, "sounds": self.sounds_back,
                "tones": self.tones_back}.get(self.page)

    def _pronunciation_tabs(self, lay: QVBoxLayout, current: str, back: str) -> None:
        """The row of tabs at the top of the four pronunciation pages (PRONUNCIATION), the page
        shown switched on; a tab, or its key, opens its page, which goes back where this one does."""
        opens = {"course": self.render_course, "hearing": self.render_tones_page, "sounds": self.render_sounds_list,
                 "tones": self.render_tone_mistakes}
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
        if self.primary:
            self.primary()

    def replay(self) -> None:
        if len(self.audio_refs) == 1:
            self.speech.play(*self.audio_refs[0])
        elif self.audio_refs:
            self.speech.play_all(self.audio_refs)

    def _audio_button(self, kind: str, ref, shortcut: bool = True) -> QPushButton:
        """A Listen button; with `shortcut`, R plays the same clip."""
        if shortcut:
            self.audio_refs = [(kind, str(ref))]
        b = QPushButton("▶   Listen  ·  R" if shortcut else "▶   Listen")
        b.setObjectName("pill")
        b.setFocusPolicy(Qt.NoFocus)
        b.setCursor(Qt.PointingHandCursor)
        b.setFont(t.font(9.5, bold=True))
        b.clicked.connect(self.replay if shortcut else lambda: self.speech.play(kind, ref))
        return b

    def _listen_all(self, refs: list[tuple[str, str]]) -> QPushButton:
        """A Listen button that plays the clips one after another."""
        b = self._audio_button(*refs[0], shortcut=False)
        b.clicked.disconnect()
        b.clicked.connect(lambda _checked=False: self.speech.play_all(refs))
        return b

    def _tile(self, big: str, small: str, big_size: float = 22, family: str | None = None) -> QFrame:
        # sides of 14 px: at 16, "words due tomorrow" (128.2 px) broke in a done page's tile of 160
        tile, lay = t.frame("tile", margins=(14, 12, 14, 12), spacing=2)
        lay.addWidget(label(big, big_size, INK, bold=True, family=family, align=Qt.AlignCenter))
        lay.addWidget(label(small, 9.5, MUTED, align=Qt.AlignCenter))
        tile.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        return tile

    def _tile_grid(self, stats: list[tuple[str, str]]) -> QGridLayout:
        """Tiles in rows of three, or of four when there are seven or more, two columns of the grid to
        a tile, so that a last row of fewer stands centred under the rest: until 5 December 2026
        seven tiles left a hole at the end of the second row."""
        grid = QGridLayout()
        grid.setSpacing(10)
        across = 3 if len(stats) <= 6 else 4
        rows = (len(stats) + across - 1) // across
        last = len(stats) - (rows - 1) * across  # tiles in the last row
        for i, (big, small) in enumerate(stats):
            row, col = divmod(i, across)
            shift = across - last if row == rows - 1 else 0
            grid.addWidget(self._tile(big, small), row, 2 * col + shift, 1, 2)
        for col in range(2 * across):
            grid.setColumnStretch(col, 1)
        return grid

    def _seal(self, size: int = 76) -> QLabel:
        dpr = self.devicePixelRatio()
        pm = icons.draw(int(size * dpr), dot=False)  # the Hare of the hour
        pm.setDevicePixelRatio(dpr)
        lab = QLabel()
        lab.setPixmap(pm)
        lab.setAlignment(Qt.AlignCenter)
        self.seal, self.seal_size = lab, size
        return lab

    def refresh_seal(self) -> None:
        """The seal shows the Hare of the hour: called whenever it changes."""
        lab = getattr(self, "seal", None)
        if lab is None:
            return
        try:
            dpr = self.devicePixelRatio()
            pm = icons.draw(int(self.seal_size * dpr), dot=False)
            pm.setDevicePixelRatio(dpr)
            lab.setPixmap(pm)
        except RuntimeError:  # its page was rebuilt and its seal deleted since
            self.seal = None

    # ------------------------------------------------------------ home and done
    def render_home(self) -> None:
        s = self.session
        status = self.store.status(self.settings.new_per_day, goal=self.settings.words_per_day)
        self._top(f"{status.day:%A} {status.day.day} {status.day:%B}", f"streak {plural(status.streak, 'day')}", progress=0)
        if status.done and not s.queue:
            self.render_done()
            return
        if not self.settings.set_up and not self.store.known_count():
            self.render_setup()
            return
        self.page = "home"
        self.tone, self.hear_run = None, None
        self._hide_pad()
        lay = self._page(margins=(44, 40, 44, 28))
        lay.addStretch(1)
        lay.addWidget(self._seal(150))
        lay.addSpacing(6)
        # "round" names the unit throughout (until 2026-12-04 this was 今天的课, Today's lesson, beside
        # "Again in this round" and "Words a day"); 轮 lún is a round, as of a game or of talks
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
        # no more than there are to read: a first lesson, of one word, has no sentence made of words met
        # (until 2026-12-04 it promised the day's three all the same)
        sentences = min(max(0, self.settings.sentences_per_day - self.store.sentences_done(s.day)),
                        len(self.store.readable_sentence_ids()))
        if sentences:
            tiles.addWidget(self._tile(str(sentences), "sentence" + "s" * (sentences != 1) + " to read"))
        if tiles.count():
            lay.addLayout(tiles)
        if s.catch_up:
            lay.addSpacing(6)
            lay.addWidget(label("Catch-up day: tests only", 10.5, ACCENT, align=Qt.AlignCenter))
        # the tests and links 40 px under the tiles (30 and the layout's spacing), the whole centred:
        # until 5 December 2026 a stretch twice the one above put them at the foot of the card, 360 px
        # under the tiles when maximised. No more: the done page has to fit a window of 820 x 860, and
        # a scroll area measures a page by the height it would like, so a gap can't give way.
        lay.addSpacing(30)
        lay.addLayout(self._test_toggles())
        lay.addSpacing(10)
        self._page_links(lay, explainer=True)
        lay.addStretch(1)
        self.primary = self.start
        self._set_footer([self._button("Start  ⏎", self.start, primary=True)])

    def render_setup(self) -> None:
        """A first run's page, before the home page: what there is to test with, a pen display and
        a microphone, each switched on if one is found. Start keeps the answers as the Characters
        and Speech settings, opens the guide once, and goes on to the home page. (Until 2026-12-04
        a first run began on the home page with "No pen display found" in bold red, whether or not
        there was to be one.)"""
        self.page = "setup"
        self.tone, self.hear_run = None, None
        self._hide_pad()
        self._top("Setup", progress=0)
        have = {"drawing": pen_display() is not None, "speech": microphone.connected()}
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
            self._settings_changed()
            self.show_guide()
            self.prepare()
            self.status_changed.emit()

        self.primary = start
        self._set_footer([self._button("Start  ⏎", start, primary=True)])

    def start(self) -> None:
        self.started = True
        self.render()

    def render_done(self) -> None:
        self.page = "done"
        self.tone, self.hear_run = None, None
        self._hide_pad()
        self.primary = self.hide
        self.audio_refs = []
        status = self.store.status(self.settings.new_per_day, goal=self.settings.words_per_day)
        totals = self.store.totals()
        first_right, tested = self.store.first_tries(status.day)
        tomorrow = len(self.store.due_ids(status.day + timedelta(days=1), self.writing_possible(),
                                          self.speaking_possible()))
        self._top(f"{status.day:%A} {status.day.day} {status.day:%B}", f"streak {plural(status.streak, 'day')}", progress=1)
        lay = self._page(margins=(44, 40, 44, 28))
        lay.addStretch(1)
        lay.addWidget(self._seal(150))
        lay.addSpacing(6)
        again = self.store.follow_ups(status.day)  # words learned today, still to be read again
        back = self.store.round_back(status.day)  # when the day's round comes back, with the words still due
        still = (self.store.due_ids(status.day, self.writing_possible(), self.speaking_possible())
                 if back is not None and back < self.store.day_end(status.day) else [])
        lay.addWidget(label("完成了！", 34, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addWidget(label("Done for now" if again or still else "Done for today", 12, MUTED, align=Qt.AlignCenter))
        lay.addSpacing(18)
        stats = [
            (str(status.streak), "day streak" if status.streak == 1 else "days streak"),
            (str(totals["words"]), "words learned"),
            (str(totals["chars"]), "characters you can read"),
            (str(totals["sentences"]), "sentences read"),
            (f"{first_right}/{tested}", "right first time today"),
            # with the size of a round, since a round tests that many and the rest wait (116 due against 20)
            (str(tomorrow), f"words due tomorrow<br>rounds of {self.settings.words_per_day}"),
        ]
        if again:
            at = max(again[0][1], self.store.now()).astimezone().strftime("%H:%M")
            stats.insert(5, (str(len(again)), f"{'word' if len(again) == 1 else 'words'} to read again from {at}"))
        if still:
            at = max(back, self.store.now()).astimezone().strftime("%H:%M")
            stats.insert(len(stats) - 1, (str(len(still)), f"{'word' if len(still) == 1 else 'words'} still due "
                                                           f"today<br>next round at {at}"))
        lay.addLayout(self._tile_grid(stats))
        poems = self.store.unlocked_poems()
        if poems:
            lay.addSpacing(8)
            names = "  ·  ".join(html.escape(p.title) for p in poems)
            lay.addWidget(label(f"Poems you can read: {names}", 12, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addSpacing(30)  # as on the home page: one group, centred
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
        """A button for each kind of test (TESTED), on while those tests are given. Of Meaning and
        Pinyin, the only one on can't be switched off, because a reading test asks for one of them.
        Without a pen display, Characters is off and can't be switched on; the setting itself is
        kept, so writing tests come back once the pen display is found, and while it is on and no
        pen display is found, a warning stands beside it (none for someone who has said, at a first
        run or here, that there is none)."""
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        row.addWidget(t.section("Tests"), 0, Qt.AlignVCenter)
        row.addSpacing(4)
        reading = [key for key in READING if getattr(self.settings, key)]
        pen = pen_display() is not None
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
        """A screen came or went: the home and done pages show again whether writing tests can be
        given, and the lesson is built again if that changed (_ensure_session)."""
        if self.page in ("home", "done") and self.isVisible():
            self.prepare()

    def _switch_test(self, key: str, on: bool) -> None:
        """Give the tests of one kind (TESTED) or stop giving them, from the home or done page."""
        setattr(self.settings, key, on)
        self._settings_changed()
        self.prepare()
        self.status_changed.emit()

    def _settings_changed(self) -> None:
        """Save the settings and put them to use; the lesson is built again with them."""
        self.settings.save()
        self.store.day_start_hour = self.settings.day_starts_hour
        self._restore_sound()
        if self.mic is not None:
            self.mic.configure(self.settings.microphone)
        self.session = None

    def _restore_sound(self) -> None:
        """The voice and sound output of the settings, after a test of others on the settings page."""
        self.speech.stop()
        self.speech.set_voice(self.settings.voice)
        self.speech.configure(self.settings.volume, self.settings.audio_output)

    def _preview_sound(self, voice: str, output: str, volume: int) -> None:
        self.speech.set_voice(voice)
        self.speech.configure(volume, output)
        self.speech.play("word", "L1-0271")  # 你

    def open_settings(self) -> None:
        """The settings page, from the home, done and word-list pages."""
        if self.page in ("home", "done", "words"):
            self.render_settings(back=self.page)

    def render_settings(self, back: str | None = None) -> None:
        """The settings page, from the home, done or word-list page (`back`), or from the tray menu
        with no `back`: then Cancel returns to the lesson as it was."""
        self.settings_back = back
        self.page = "settings"
        self.audio_refs = []
        self.speech.stop()
        self._hide_pad()
        self._stop_listening()
        self._top("Settings", progress=0)
        lay = self._page(max_width=NARROW)
        form = SettingsForm(self.settings, self._preview_sound)
        lay.addWidget(form)
        lay.addStretch(1)

        def save():
            form.apply(self.settings)
            self._settings_changed()
            self._leave_settings()
            self.status_changed.emit()

        self.primary = save
        self._set_footer([self._button("Cancel", self._leave_settings), self._button("Save  ⏎", save, primary=True)])

    def _leave_settings(self) -> None:
        """Back from the settings page to where it was opened."""
        self._restore_sound()
        if self.settings_back == "words":
            self._ensure_session()
            self.render_word_list()
        else:
            self.prepare()

    def keep_going(self) -> None:
        """Another round of the day's number of words, from the done page."""
        if self.page == "done" and self.session.next_round():
            self.started = True
            self.render()

    def _learn_more(self, n: int) -> None:
        self.session.learn_more(n)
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
        self.page = "lesson"
        self.audio_refs = []
        self.speech.stop()
        self._stop_listening()
        self.resay, self.drill, self.drill_answer, self.drill_lay, self.drill_meter = None, None, None, None, None
        self.drill_focus = None
        step = self.session.current()
        self.course_step, self.copying = False, False
        self.sentence, self.sentence_try = None, None
        self.status_changed.emit()
        if step.kind != "test":
            self._hide_pad()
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

    # ------------------------------------------------------------ word details
    def _word_details(self, lay: QVBoxLayout, w: Word, show_example: bool = True, shortcut: bool = True) -> None:
        lay.addWidget(label(hanzi_html(w.hanzi, w.pinyin), 72, family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addWidget(label(pinyin_html(w.pinyin), 24, align=Qt.AlignCenter))
        numbered = numbered_html(w.pinyin)
        if numbered:
            lay.addWidget(label(numbered, 12.5, align=Qt.AlignCenter))
        self._centred(lay, self._audio_button("word", w.id, shortcut), *self._chips(w))
        lay.addSpacing(8)
        # The meanings and an example on the left, the characters' etymology on the right; one
        # under the other where they don't fit side by side.
        lay.addWidget(t.Columns(self._word_panes(w, show_example, family=True), min_width=420, most=2,
                                spacing=(36, 18)))

    def _chips(self, w: Word, after: tuple[str, Memory | None] | None = None) -> list[QLabel]:
        """The word's HSK level, part of speech, and memory scores. `after` is a direction and the
        word's memory that way as the try on a result page leaves it (Outcome.memory): that score is
        shown as it now stands, since the page comes before its try is on record. (Until 2026-12-04
        a result showed the scores from before the try: 点 read right showed "reading 35–66%".)"""
        chips = [t.chip(self._level_text(w))]
        if w.pos:
            chips.append(t.chip(html.escape(pos_text(w.pos))))
        day = self.store.study_day()

        def score(direction: str) -> tuple[Memory, str]:
            mem, days = self.store.memory(w.id, direction), self.store.tested_days(w.id, direction)
            if after is not None and after[0] == direction and after[1] is not None:
                mem = after[1]
                days += 0 if self.store.tries(w.id, day, direction) else 1  # today, with this try
            return mem, range_text(*mem.bounds(day, days)) if mem is not None else ""

        mem, text = score("read")
        if mem and mem.learned:
            chips.append(t.chip(f"reading {text}"))
            for direction, name in (("write", "writing"), ("speak", "speaking")):
                mem, text = score(direction)
                if mem.learned:
                    chips.append(t.chip(f"{name} {text}"))
        return chips

    def _word_panes(self, w: Word, show_example: bool = True, fold: bool = False,
                    family: bool = False) -> list[QWidget]:
        """The word's meanings and an example in one pane, and the characters' etymology and the
        word's slang, if any, in another; with `fold`, the similar words and the etymology are
        folded away under their headings, except where they fit beside something taller
        (_open_folds). With `family`, under the meanings, the other words begun that are written
        the same way (Store.same_written: 下 below, on the page of 下 a stroke), and those that
        share each of its characters (Store.families)."""
        left, ll = t.pane()
        ll.addWidget(t.section("Meaning"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        for i, m in enumerate(w.meanings):
            num = label(str(i + 1), 11, MUTED, align=Qt.AlignRight | Qt.AlignTop, wrap=False)
            num.setFixedWidth(18)
            grid.addWidget(num, i, 0, Qt.AlignTop)
            text = html.escape(m)
            example = w.examples[i] if i < len(w.examples) else None
            if example:
                zh, en = example
                text += (f"&nbsp;&nbsp;&nbsp;<span style='font-family:\"{self.hanzi_font}\"'>{html.escape(zh)}</span>"
                         f"&nbsp; <span style='color:{MUTED}'>{html.escape(en)}</span>")
            grid.addWidget(label(text, 12.5), i, 1)
        for i, m in enumerate(w.added, len(w.meanings)):  # meanings you added, to be revised if wrong
            num = label(str(i + 1), 11, ADDED, align=Qt.AlignRight | Qt.AlignTop, wrap=False)
            num.setFixedWidth(18)
            grid.addWidget(num, i, 0, Qt.AlignTop)
            grid.addWidget(label(html.escape(m), 12.5, ADDED), i, 1)
        grid.setColumnStretch(1, 1)
        ll.addLayout(grid)
        alike = [self.store.word(o) for o in self.store.same_written(w.id)] if family else []
        if alike:
            ll.addSpacing(8)
            ll.addWidget(t.section("Written the same way"))
            for o in alike:
                told = " · ".join(html.escape(x) for x in (pos_text(o.pos), o.meanings[0] if o.meanings else "") if x)
                ll.addWidget(label(
                    f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt'>{hanzi_html(o.hanzi, o.pinyin)}</span>"
                    f"&nbsp;&nbsp;<span style='color:{MUTED}'>{pinyin_html(o.pinyin)}&nbsp;{told}</span>", 11.5))
        families = self.store.families(w) if family else []
        if families:
            ll.addSpacing(8)
            ll.addWidget(t.section("Its characters in your words"))
            rows = QGridLayout()
            rows.setHorizontalSpacing(14)
            rows.setVerticalSpacing(6)
            for i, (ch, words) in enumerate(families):
                shown = "&nbsp;&nbsp;&nbsp; ".join(
                    f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt'>{hanzi_html(o.hanzi, o.pinyin)}</span>"
                    # two spaces after the word: its characters fill their width, and with one the pinyin
                    # stood against them ("我们wǒmen", until 5 December 2026)
                    f"&nbsp;&nbsp;<span style='color:{MUTED}'>{pinyin_html(o.pinyin)}&nbsp;{html.escape(o.meanings[0] if o.meanings else '')}</span>"
                    for o in words)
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
        if show_example:
            ex = self.store.example_sentence(w.id)
            if ex:
                ll.addSpacing(8)
                ll.addWidget(t.section("Example"))
                box, bl = t.frame("tint", margins=(18, 12, 18, 14), spacing=3)
                bl.addWidget(label(html.escape(ex.zh), 19, family=self.hanzi_font, selectable=True))
                bl.addWidget(label(pinyin_html(ex.pinyin), 11))
                bl.addWidget(label(html.escape(ex.en), 11.5, MUTED))
                ll.addWidget(box)
                self.speech.request("sentence", ex.id)
        panes: list[QWidget] = [left]

        chars = list(dict.fromkeys(w.hanzi))
        slang = self.store.slang(w.id)
        if chars or slang:
            right, rl = t.pane()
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
            panes.append(right)
        return panes

    def _level_text(self, w: Word) -> str:
        """The word's HSK level, or "Character" for a character the HSK list has as no word (level 0:
        欢, Store.characters_of)."""
        if not w.level:
            return "Character"
        return f"HSK {w.level if w.level < 7 else '7–9'}"

    def _slang_html(self, s) -> str:
        colour = INK if s.register == "rude" else MUTED
        return (f"<span style='font-family:\"{self.hanzi_font}\";font-size:16pt'>{html.escape(s.expr)}</span>"
                f"&nbsp;&nbsp;{pinyin_html(s.pinyin)}&nbsp;&nbsp;"
                f"<span style='color:{colour};font-size:9pt'><b>{html.escape(s.register.upper())}</b></span>"
                f"<br>{html.escape(s.meaning)}")

    def _said(self, w: Word) -> dict[str, str]:
        """The reading the word gives each of its characters (tone-marked), where they line up."""
        out: dict[str, str] = {}
        for ch, s in zip(w.hanzi, tones.syllables(w.hanzi, w.pinyin) or []):
            out.setdefault(ch, s.marked())
        return out

    def _char_row(self, ch: str, notes: list[str] = (), reading: str | None = None,
                  word: str | None = None) -> QHBoxLayout:
        """A character's readings, each with its own meanings (Store.char_meanings: the course's
        for a reading the course has as a word, so that what is shown is what the tests take), the
        word's `reading` first, and for the `word` that is this character, its own meanings first;
        its parts; and the notes on how the word says it (tones.py). Until
        2026-12-04 it showed Make Me a Hanzi's reading beside its definition, which for 地 were de and
        "earth, ground, soil", meanings of dì."""
        info = self.store.char(ch)
        row = QHBoxLayout()
        row.setSpacing(16)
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
        text = "<br>".join(parts) + "".join(f"<p style='margin:6px 0 0 0'>{html.escape(n)}</p>"
                                            for n in dict.fromkeys(notes))
        row.addWidget(label(text, 11), 1)
        return row

    def _gloss(self, ch: str) -> str:
        """A character's first plain meaning ("" if it has none)."""
        ci = self.store.char(ch)
        plain = mn.plain([ci.definition]) if ci and ci.definition else []
        return plain[0].split(";")[0].split(",")[0] if plain else ""

    def _part_meaning(self, info: CharInfo, part: str) -> str:
        """What a part means in this character: a note's meaning, or the part's own."""
        note = self.store.part_note(info.ch)
        return (note.meanings.get(part) if note else None) or self._gloss(part)

    def _part_html(self, info: CharInfo, part: str, size: float | None = None) -> str:
        """One component of a character, with its meaning and whether it gives the character's
        meaning or sound, as HTML; `size` sets the component's size."""
        big = f";font-size:{size}pt" if size else ""
        role = ""
        note = self.store.part_note(info.ch)
        phonetic = note.sound if note and note.sound is not None else info.phonetic
        if info.semantic and part == info.semantic:
            role = " <b>meaning</b>"  # in ink: green and blue are the third and fourth tones'
        elif phonetic and part == phonetic:
            reading = self.store.char_pinyin(part)
            sound = f" {pinyin_html(reading)}" if reading else ""
            role = f" <b>sound</b>{sound}"
        return (f"<span style='font-family:\"{self.hanzi_font}\"{big}'>{html.escape(part)}</span> "
                f"{html.escape(self._part_meaning(info, part))}{role}")

    def _parts_html(self, info: CharInfo, hide: str = "", size: float | None = None) -> tuple[str, str]:
        """A character's components (see _part_html, _unnamed_html) and how it came about, as HTML;
        empty when it has none. The characters in `hide` are left out of the hint; `size` sets the
        components' size."""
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
                info.etym_type or "", "")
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

    # ------------------------------------------------------------ test card
    def render_test(self, steps: list[Step]) -> None:
        """A reading test (the characters: type each word's pinyin and meaning) or a writing test
        (the pinyin and meanings: write the characters on the pen display), for the group of words
        the session puts on this page, in the direction the session gives them. A word is written
        only once it has been passed by reading, so a new word is read until it is learned."""
        words = [self.store.word(st.ref) for st in steps]
        self.inputs = []
        self.page_syllables = {}
        self.shown_at = time.monotonic()
        self.warned = False
        self.direction = ("write" if steps[0].direction == "write" and self._can_write(words) else
                          "speak" if steps[0].direction == "speak" and self._can_speak(words) else "read")
        self.prompt = steps[0].prompt if self.direction != "read" else "both"
        if self.direction == "read" and steps[0].direction != "read" and steps == self.session.group():
            steps = self.session.read_instead()  # the tests of the words written the same way come too
            words = [self.store.word(st.ref) for st in steps]
        self.tested = words
        # the words written as one tested here and not tested themselves: shown filled in
        self.shown_words = ([] if self.direction == "write" else
                            [self.store.word(wid) for wid in self.session.shown_with(steps, self.direction)])
        shown = self.shown_words
        what = "First test" if all(st.first_test for st in steps) else "Test"
        if steps[0].family and (f := families.find(self.store, steps[0].family)):
            what = f.name  # a family test: what its words share
        if self.direction == "write":
            self._render_writing_test(words, what)
            return
        if self.direction == "speak":
            self._hide_pad()
            self._render_speaking_test(words, what, shown)
            return
        self._hide_pad()
        self._card_top(what)
        alone = len(words) + len(shown) == 1
        # the pinyin boxes of the page are all as wide as its longest word needs: 没什么 has room
        # for three syllables as 中间 has for two
        longest = max(self._syllables(w) for w in words + shown)
        pinyin_width = max(260, longest * SYLLABLE_ROOM + (longest - 1) * PINYIN_GAP)
        lay = self._page(margins=(44, 36, 44, 36),
                         max_width=NARROW if alone else READING_GROUP + pinyin_width - 260)
        lay.addStretch(2)
        if alone:
            w = words[0]
            lay.addWidget(label(html.escape(w.hanzi), 96, family=self.hanzi_font, align=Qt.AlignCenter))
            if w.same_hanzi and w.pos:
                lay.addWidget(label(html.escape(pos_text(w.pos)), 10.5, MUTED, align=Qt.AlignCenter))
            lay.addSpacing(22)
            pinyin, meanings = self._answer_boxes(w, 400)
            self._fill_in_right(w, pinyin, meanings)
            for box in (pinyin, *meanings):
                if box is not None:
                    self._centred(lay, box)
        else:
            grid = QGridLayout()
            grid.setHorizontalSpacing(16)
            grid.setVerticalSpacing(14)
            for i, w in enumerate(words + shown):
                cell = QVBoxLayout()
                cell.setSpacing(0)
                cell.addStretch(1)  # beside several meaning boxes, the word stays in one piece
                cell.addWidget(label(html.escape(w.hanzi), 52, family=self.hanzi_font, align=Qt.AlignCenter,
                                     wrap=False))
                if w.same_hanzi and w.pos:
                    cell.addWidget(label(html.escape(pos_text(w.pos)), 9.5, MUTED, align=Qt.AlignCenter))
                cell.addStretch(1)
                grid.addLayout(cell, i, 0)
                boxes = self._answer_boxes if i < len(words) else self._filled_boxes
                pinyin, meanings = boxes(w, 260, least=160, pinyin_width=pinyin_width)
                # a re-test fills in what its last try got right, unless another word tested on
                # the page has one of its characters, which what is filled in might give away
                if i < len(words) and not any(set(w.hanzi) & set(o.hanzi) for j, o in enumerate(words) if j != i):
                    self._fill_in_right(w, pinyin, meanings)
                if pinyin is not None:  # level with the first meaning box
                    grid.addWidget(pinyin, i, 1, Qt.AlignTop if len(meanings) > 1 else Qt.Alignment())
                if len(meanings) == 1:
                    grid.addWidget(meanings[0], i, 2)
                elif meanings:
                    stack = QVBoxLayout()
                    stack.setSpacing(8)
                    for box in meanings:
                        stack.addWidget(box)
                    grid.addLayout(stack, i, 2, Qt.AlignTop)
            row = QHBoxLayout()
            row.addStretch(1)
            row.addLayout(grid)
            row.addStretch(1)
            lay.addLayout(row)
            lay.addSpacing(6)
        fields = self._fields()
        self._chain_tabs(fields)
        if any(pinyin is not None for pinyin, _ in self.inputs):
            self._centred(lay, self._link("Tone numbers explainer  ·  F1", self.show_pinyin_help))
        lay.addStretch(3)
        self.primary = self._enter_on_test
        self._set_footer([self._check_button()])
        self._first_to_type(fields).setFocus()

    def _can_write(self, words: list[Word]) -> bool:
        """Whether a writing test is possible: a pen display, stroke data, and every word passed before."""
        if self._pad() is None:
            return False
        for w in words:
            mem = self.store.memory(w.id)
            if mem is None or not mem.learned or not all(self.store.strokes(c) for c in w.hanzi):
                return False
        return True

    def _render_writing_test(self, words: list[Word], what: str) -> None:
        """Write the words' characters on the pad from their pinyin and meanings; or, for words
        well learned (Session._prompt), from the pinyin alone, typing the meaning too, or from the
        meanings alone, typing the pinyin too. Only with both shown are the parts explained as they
        appear on the pad, and with the meanings alone there is no sound, since either would give
        away part of the answer. A re-test fills in what its last try got right, characters written
        right among it (_fill_in_right), unless another word on the page has one of its characters."""
        prompt = self.prompt
        self._card_top(f"{what}  ·  " + {"both": "writing", "pinyin": "writing from the pinyin",
                                         "meaning": "writing from the meaning"}[prompt])
        single = len(words) == 1
        lay = self._page(margins=(44, 36, 44, 36), max_width=NARROW if single else WIDE)
        lay.addStretch(2)
        given: list[set[int]] = []
        filled: list[bool] = []  # each character filled in on a re-test
        self.explainers = []  # (label, the word's boxes on the pad, size of its parts)
        size = 26 if single else 20
        tall = QFont(self.hanzi_font)
        tall.setPointSizeF(size)
        cells = []  # each word in a box of its own, side by side where they fit
        for w in words:
            if single:
                wl = lay
            else:
                cell, wl = t.frame("tint", margins=(18, 14, 18, 14), spacing=6)
                cells.append(cell)
            if prompt != "meaning":
                wl.addWidget(label(pinyin_html(w.pinyin), 40 if single else 28, align=Qt.AlignCenter))
                numbered = numbered_html(w.pinyin)
                if numbered:
                    wl.addWidget(label(numbered, 14 if single else 12.5, align=Qt.AlignCenter))
                if single:
                    self._centred(wl, self._audio_button("word", w.id))
                    wl.addSpacing(16)
            if prompt != "pinyin":
                for k, m in enumerate(w.meanings):
                    wl.addWidget(label(f"<span style='color:{MUTED}'>{k + 1}</span>&nbsp;&nbsp;{html.escape(m)}",
                                       15 if single else 13, align=Qt.AlignCenter))
            pinyin, meanings = None, []
            if prompt != "both":
                wl.addSpacing(10 if single else 4)
                if prompt == "pinyin":
                    boxes = meanings = self._meaning_boxes(w, 400 if single else 300)
                    self.inputs.append((None, boxes))
                else:
                    boxes = [pinyin := self._pinyin_boxes(w, 400 if single else 300)]
                    self.inputs.append((boxes[0], []))
                for box in boxes:
                    self._centred(wl, box)
            # what was filled in for a word that shares a character with another on the page might
            # give away part of that word's answer
            alone = not any(set(w.hanzi) & set(o.hanzi) for o in words if o is not w)
            kept = self._fill_in_right(w, pinyin, meanings, "write") if alone else set()
            wl.addSpacing(14 if single else 8)
            if prompt == "both":
                explainer = label("", 13 if single else 11.5, align=Qt.AlignCenter)
                explainer.setMinimumHeight(QFontMetrics(tall).height())  # so nothing moves as parts appear
                wl.addWidget(explainer)
                self.explainers.append((explainer, range(len(given), len(given) + len(w.hanzi)), size))
            if not single:
                wl.addStretch(1)
            for c in w.hanzi:  # the strokes drawn for you in each character still helped with, unless drawn whole
                given.append(set() if self._drawn_whole(c) or c in kept else self._given_strokes(self.store.strokes(c)))
                filled.append(c in kept)
        if cells:
            lay.addWidget(t.Columns(cells, min_width=400, most=3, spacing=(14, 14), even=True))
        if not single and prompt != "meaning":
            lay.addSpacing(16)
            self._centred(lay, self._audio_button("word", words[0].id))
            self.audio_refs = [("word", w.id) for w in words]
        lay.addStretch(3)
        fields = self._fields()
        self._chain_tabs(fields)
        for f in fields:  # Ctrl+Z takes back a stroke, not what was typed (eventFilter)
            for box in [f, *f.findChildren(QLineEdit)]:
                box.installEventFilter(self)
        self.primary = self._enter_on_writing
        self._set_footer([self._check_button()])
        self._show_pad(words, given, filled)
        self._show_drawn_parts()
        if prompt != "meaning":
            self._autoplay_tested("play_writing_tests")
        if fields:
            self._first_to_type(fields).setFocus()

    # ------------------------------------------------------------ speaking test
    def speaking_possible(self) -> bool:
        """Whether speaking tests can be given: Speech is switched on, a microphone is connected and
        the speech model is on this machine."""
        return self.settings.speech and self.can_listen()

    def can_listen(self) -> bool:
        """Whether something said can be judged: a microphone is connected and the speech model is
        on this machine. The course listens whether Speech (a lesson's speaking tests) is on or not."""
        return (self.mic is not None and self.hearing is not None and not self.deaf and microphone.connected()
                and self.hearing.available())

    def _can_speak(self, words: list[Word]) -> bool:
        """Whether a speaking test is possible: a microphone, the speech model, and every word passed
        by reading before (a new word is read until it is learned)."""
        if not self.speaking_possible():
            return False
        for w in words:
            mem = self.store.memory(w.id)
            if mem is None or not mem.learned or not self.store.speakable(w.id):
                return False
        return True

    def _render_speaking_test(self, words: list[Word], what: str, shown: list[Word] | tuple = ()) -> None:
        """Say each word into the microphone, one after another: its characters, with its pinyin
        while saying the word is new (Session._spoken_from). The word to say now is in ink with the
        sound level under it, the words still to come are grey, and a word heard has a mark. The
        last word heard checks the test. Backspace (Again) forgets what has been heard of the page.
        `shown` are the words written as one said here and not said themselves
        (Session.shown_with): each stands after them in grey, with its pinyin."""
        self._card_top(f"{what}  ·  speaking")
        single = len(words) == 1
        alone = single and not shown
        lay = self._page(margins=(44, 36, 44, 36), max_width=NARROW if alone else WIDE)
        lay.addStretch(2)
        self.spoken = [None] * len(words)
        self.utterances, self.asking, self.say_views = [], None, []
        self.matching, self.matched = {}, {}
        row = QHBoxLayout()
        row.setSpacing(40)
        row.addStretch(1)
        for w in words:
            cell = QVBoxLayout()
            cell.setSpacing(4)
            hanzi = label(html.escape(w.hanzi), 96 if alone else 60, family=self.hanzi_font, align=Qt.AlignCenter,
                          wrap=False)
            cell.addWidget(hanzi)
            if w.same_hanzi and w.pos:
                cell.addWidget(label(html.escape(pos_text(w.pos)), 10.5, MUTED, align=Qt.AlignCenter))
            if self.prompt == "pinyin":
                cell.addWidget(label(pinyin_html(w.pinyin), 28 if alone else 20, align=Qt.AlignCenter, wrap=False))
            # once the word is heard: a tick, which says it again when clicked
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
        for w in shown:  # written as a word said here and not said again: grey, with its pinyin
            cell = QVBoxLayout()
            cell.setSpacing(4)
            cell.addWidget(label(html.escape(w.hanzi), 60, MUTED, family=self.hanzi_font, align=Qt.AlignCenter,
                                 wrap=False))
            if w.pos:
                cell.addWidget(label(html.escape(pos_text(w.pos)), 10.5, MUTED, align=Qt.AlignCenter))
            cell.addWidget(label(pinyin_html(w.pinyin), 20, align=Qt.AlignCenter, wrap=False))
            cell.addStretch(1)
            row.addLayout(cell)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(3)
        self.primary = self._enter_on_speaking
        again = [self._button("Again  ·  ⌫", self._say_again)] if not single else []
        self._set_footer(again + [self._check_button()])
        self._show_said()
        if not self.quiet:
            self.mic.configure(self.settings.microphone)
            self.mic.start()

    @staticmethod
    def _level_meter() -> QProgressBar:
        """A bar for the microphone's sound level."""
        meter = QProgressBar()
        meter.setObjectName("progress")
        meter.setTextVisible(False)
        meter.setFixedSize(120, 6)
        meter.setRange(0, 100)
        return meter

    def _listening(self) -> bool:
        """Whether a speaking test is on the page and not yet checked."""
        return (self.page == "lesson" and self.direction == "speak" and self.results is None
                and len(self.say_views) == len(self.spoken) > 0)

    def _saying(self) -> int | None:
        """The word to say now: the first not yet heard."""
        return next((i for i, heard in enumerate(self.spoken) if heard is None), None)

    def _show_said(self) -> None:
        """Mark the words heard, and show the word to say now in ink with its level meter."""
        now = self._saying()
        try:
            for i, (hanzi, mark, meter) in enumerate(self.say_views):
                hanzi.setStyleSheet(f"color:{INK if i == now or self.spoken[i] is not None else MUTED}")
                mark.setVisible(self.spoken[i] is not None)
                meter.setVisible(i == now)
                meter.setValue(0)
        except RuntimeError:  # the page went since
            self.say_views = []

    def _stop_listening(self) -> None:
        if self.mic is not None and self.mic.listening:
            self.mic.stop()
        self.utterances, self.asking, self.drill_on = [], None, False
        self.matching, self.matched = {}, {}

    def _on_level(self, level: float, _speaking: bool) -> None:
        try:
            if self.drill_on and self.drill_meter is not None:
                self.drill_meter.setValue(int(level * 100))
            elif self._listening() and self._saying() is not None:
                self.say_views[self._saying()][2].setValue(int(level * 100))
        except RuntimeError:  # the page went since
            self.say_views, self.drill_meter = [], None

    def _on_utterance(self, samples) -> None:
        """Something was said: have it judged as the word to say now, after any still waiting."""
        if self._listening() or self.drill_on:
            self.utterances.append(samples)
            self._unwarn()
            self._judge_next()

    def _word_to_say(self) -> Word | None:
        """The word the microphone is listening for: the one an explainer page has said again, or
        the next one of a speaking test."""
        if self.drill_on:
            return self.drill
        now = self._saying() if self._listening() else None
        return self.tested[now] if now is not None else None

    def _judge_next(self) -> None:
        """Send the next utterance to be judged as the word to say now. They go one at a time,
        since an utterance in which nothing is heard (a cough, a key) is dropped and the word waits
        for the next one. On a page with words written the same way (倒 dǎo and 倒 dào, which the
        session puts on one page), the utterance is judged as each of them not yet heard, and is
        taken as the one it fits best (_take_match), since the characters don't say which is which
        (their request of 2026-12-04)."""
        w = self._word_to_say()
        if self.asking is None and w is not None and self.utterances:
            samples = self.utterances.pop(0)
            alike = self._alike_unsaid() if not self.drill_on else []
            if len(alike) < 2:
                self.asking = self.hearing.ask(samples, w.pinyin, w.id)
                return
            self.matching, self.matched = {}, {}
            for i in alike:
                first = next(iter(self.matching), None)
                self.matching[self.hearing.ask(samples, self.tested[i].pinyin, self.tested[i].id,
                                               same_as=first, log=False)] = i
            self.asking = next(iter(self.matching))

    def _alike_unsaid(self) -> list[int]:
        """The places of the words not yet heard that are written as the word to say now, that word first."""
        now = self._saying()
        if now is None:
            return []
        return [now] + [i for i, heard in enumerate(self.spoken) if heard is None and i != now
                        and self.tested[i].hanzi == self.tested[now].hanzi]

    def _take_match(self) -> tuple[int, speaking.Heard, int]:
        """Of an utterance judged as each word written the same way, the judgement it fits best (the
        highest score, then the surest; the word to say now among equals): its request, what was
        heard, and that word's place. Only that judgement is logged (Hearing.log_answer)."""
        tones = self.settings.test_tones
        order = list(self.matching)
        best = max(order, key=lambda k: (self.matched[k].found, self.matched[k].score(tones),
                                         self.matched[k].sureness(tones), -order.index(k)))
        place, heard = self.matching[best], self.matched[best]
        self.hearing.log_answer(best, [k for k in order if k != best])
        self.matching, self.matched = {}, {}
        return best, heard, place

    def _on_heard(self, n: int, heard: speaking.Heard) -> None:
        place = None  # where an utterance judged as several words written the same way is taken
        if n in self.matching:
            self.matched[n] = heard
            if len(self.matched) < len(self.matching):
                return
            n, heard, place = self._take_match()
        elif n != self.asking:  # the answer for a page left since
            return
        self.asking = None
        if self.drill_on:  # a word said again on an explainer page: shown there, and recorded nowhere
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
        """The listening process failed: there are no more speaking tests in this run, and the
        lesson goes on without them."""
        if n != self.asking and n not in self.matching:
            return
        self.matching, self.matched = {}, {}
        self.deaf = True
        self._stop_listening()
        if self.isVisible():
            started = self.started
            self.prepare()
            if started and not self.started:
                self.start()

    def _enter_on_speaking(self) -> None:
        """Enter takes what is being said as said, without waiting for the pause after it. With
        nothing being said or judged, it checks the test (the Check button checks regardless)."""
        if self.mic is not None and self.mic.cutter.speaking:
            self.mic.flush()
        elif self.asking is None and not self.utterances:
            self._check_by_hand()

    def _backspace(self) -> None:
        """Backspace: on a tone question, take the last tone back; in a writing test, the last
        stroke of a word drawn whole; on a course unit's page, start saying its words; on an
        explainer page or in the course's saying, say its word (again); in a speaking test, say
        the page again."""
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

    def _writing(self) -> bool:
        """Whether a writing test not yet checked, a copy, or a comparison written on the pad and not
        yet checked is on the pad."""
        if self.page != "lesson" or self.pad is None:
            return False
        if self.direction == "similar":
            return self.gaps_written and not self.gaps_checked
        return self.direction in ("write", "copy") and self.results is None

    def _undo(self) -> None:
        """Ctrl+Z, as the Undo buttons: in a writing test, take back the last stroke of a character
        drawn whole; on a tone question, the last tone."""
        if self._writing():
            self.pad.undo()
        elif self.tone is not None:
            self._tone_back()

    def _redo(self) -> None:
        """Ctrl+Shift+Z: put back what Ctrl+Z or Undo last took back, a stroke or a tone."""
        if self._writing():
            self.pad.redo()
        elif self.tone is not None:
            self._tone_redo()

    def eventFilter(self, watched, event) -> bool:
        """In a writing test, a box for typing the pinyin or meaning lets Ctrl+Z and Ctrl+Shift+Z
        through to the window's shortcuts (_undo, _redo), which take back or put back a stroke,
        instead of undoing or redoing what was typed."""
        if (event.type() == QEvent.ShortcutOverride and (_pressed(event, UNDO) or _pressed(event, REDO))
                and self._writing()):
            return True
        if (event.type() == QEvent.KeyPress and event.key() == Qt.Key_Backspace and not event.modifiers()
                and self._back_a_box(watched)):
            return True
        return super().eventFilter(watched, event)

    def _back_a_box(self, box) -> bool:
        """Backspace in an empty box: the cursor goes to the end of the box before it, a meaning box's
        word's pinyin or the word before's last box (their request of 2026-12-09). Within one word's
        pinyin, its boxes do as before: back into the box before, taking its last character
        (pinyin_boxes.py). Whether it moved."""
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

    def _forget_word(self, i: int) -> None:
        """Forget what was heard of one word of a speaking test not yet checked, so that it is said
        again: it is the next word listened for."""
        if self._listening() and 0 <= i < len(self.spoken) and self.spoken[i] is not None:
            self.spoken[i] = None
            self.utterances, self.asking = [], None
            self.matching, self.matched = {}, {}
            self._unwarn()
            self._show_said()

    def _say_word_again(self, i: int) -> None:
        """Say one word of a checked speaking test again: the test comes back with that word alone,
        and what is heard of it takes the place of its result. If nothing is said, the result stays."""
        results = self.results
        if (results is None or self.page != "lesson" or not 0 <= i < len(results) or results[i].direction != "speak"
                or not self.speaking_possible()):
            return
        self.speech.stop()
        self.resay = (i, results, self.tested)
        self.results, self.tested, self.inputs = None, [results[i].word], []
        self.shown_at, self.warned = time.monotonic(), False
        self.audio_refs = []
        self._render_speaking_test(self.tested, "Again")

    # ------------------------------------------------------------ saying a word again on an explainer page
    def _drill_box(self, lay: QVBoxLayout, w: Word) -> list[QPushButton]:
        """Let an explainer page's word be said again, if speaking tests can be given: a place on
        the page for what is heard of it, and the button that listens (Backspace). What is said
        here is shown and not recorded as a try."""
        if not self._can_speak([w]):
            return []
        self.drill, self.drill_answer, self.drill_on = w, None, False
        holder = QWidget()
        self.drill_lay = QVBoxLayout(holder)
        self.drill_lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(holder)
        return [self._button("Say it  ·  ⌫", self._drill_start)]

    def _drill_start(self) -> None:
        """Listen for the explainer page's word."""
        if self.drill is None or self.drill_on or self.page not in ("lesson", "sound", "course-say"):
            return
        self.speech.stop()
        self._stop_listening()
        self.drill_answer, self.drill_on = None, True
        self._show_drill()
        if not self.quiet:
            self.mic.configure(self.settings.microphone)
            self.mic.start()

    def _show_drill(self) -> None:
        """While the word is listened for, the sound level; once it is heard, its marks and recording."""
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
                    focus = self._focus_row(r)  # on a sound's page: how that sound fared
                    if focus is not None:
                        rows.insert(1, focus)
                if self.page == "sound":  # there the word said is one of several: name it
                    rows.insert(0, ("Said", None, f"<span style='font-family:\"{self.hanzi_font}\"'>"
                                                  f"{hanzi_html(r.word.hanzi, r.word.pinyin)}</span>&nbsp;&nbsp;"
                                                  f"{pinyin_html(r.word.pinyin)}"))
                lay.addWidget(self._marks_box(rows, None, self._mine_buttons(r, shortcut=True), True))
        except RuntimeError:  # the page went since
            self.drill_lay = None

    # ------------------------------------------------------------ recordings
    def _mine_buttons(self, r: Answer, shortcut: bool = False) -> list[QPushButton]:
        """Buttons that play the recording of a word said: all of it, and for a word of two or more
        characters each character's part of it. With `shortcut`, P plays it too."""
        if r.said is None or not r.recording:
            return []

        def pill(text: str, fn) -> QPushButton:
            b = QPushButton(text)
            b.setObjectName("pill")
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.setFont(t.font(9.5, bold=True))
            b.clicked.connect(fn)
            return b

        out = [pill("▶   My recording  ·  P" if shortcut else "▶   My recording",
                    lambda: self.speech.play_files([r.recording]))]
        hanzi = r.word.hanzi
        if len(hanzi) > 1 and len(hanzi) == len(r.said.syllables):
            for ch, s in zip(hanzi, r.said.syllables):
                out.append(pill(f"▶   {ch}", lambda _=False, s=s: self._play_part(r.recording, s.start, s.end)))
        return out

    def _play_part(self, recording: str, start: float, end: float) -> None:
        cut = microphone.part(recording, start, end)
        if cut:
            self.speech.play_files([cut])

    def _say_again(self) -> None:
        """Say a speaking test's words again. Before the test is checked, what has been heard of
        the page so far is forgotten (something else was taken for a word); after it, the test
        comes back in place of its result, which then counts for nothing."""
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
        """P: play the recording of the word said again on an explainer page, or of the test just
        checked (the page's only word, or each word in turn; each has a button of its own)."""
        answers = [self.drill_answer] if self.drill_answer is not None else self.results or []
        files = [r.recording for r in answers if r.recording]
        if files:
            self.speech.play_files(files)

    def _pitch_image(self, r: Answer) -> str:
        """The pitch of each syllable as it was said (HTML): a line in the colour of the tone heard,
        drawn on five lines from the bottom of the voice to its top, over the shape of the tone the
        syllable has in the word, in grey."""
        said = r.said
        if said is None or not any(s.pitch for s in said.syllables):
            return ""
        try:
            wanted = [s.tone for s in py.split_marked(r.word.pinyin)]
        except ValueError:
            return ""
        cell, height, gap, sharp = 74, 52, 14, 2
        width = len(said.syllables) * cell + (len(said.syllables) - 1) * gap
        img = QImage(width * sharp, height * sharp, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(sharp, sharp)
        top, bottom = 5.0, height - 5.0
        low, high = said.low, said.high

        def y(level: float) -> float:
            return bottom - (min(5.6, max(0.4, level)) - 1) / 4 * (bottom - top)

        for i, (s, tone) in enumerate(zip(said.syllables, wanted)):
            x0 = i * (cell + gap)
            p.setPen(QPen(QColor(LINE), 1))
            for level in range(1, 6):
                p.drawLine(QPointF(x0, y(level)), QPointF(x0 + cell, y(level)))
            shape = TONE_SHAPES.get(tone)
            if shape:
                path = QPainterPath(QPointF(x0 + 6 + shape[0][0] * (cell - 12), y(shape[0][1])))
                for px, level in shape[1:]:
                    path.lineTo(QPointF(x0 + 6 + px * (cell - 12), y(level)))
                p.setPen(QPen(QColor("#cfc6b6"), 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawPath(path)
            if len(s.pitch) >= 2 and high > low:
                levels = [1 + 4 * (v - low) / (high - low) for v in s.pitch]
                step = (cell - 12) / (len(levels) - 1)
                path = QPainterPath(QPointF(x0 + 6, y(levels[0])))
                for k, level in enumerate(levels[1:], 1):
                    path.lineTo(QPointF(x0 + 6 + k * step, y(level)))
                p.setPen(QPen(QColor(TONE_COLOURS[s.tone]), 2.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawPath(path)
        p.end()
        return self._image_html(img, width, height)

    @staticmethod
    def _image_html(img: QImage, width: int, height: int, more: str = "") -> str:
        """A drawn image as HTML, shown at this size (`more`: further attributes of the tag)."""
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        data = base64.b64encode(bytes(buf.data())).decode()
        return f"<img src='data:image/png;base64,{data}' width={width} height={height}{more}>"

    def _clip_pitch(self, clip: hr.Clip | None, cell: int = 160, height: int = 116) -> str:
        """The pitch of each syllable of a clip as measured in it (HTML): a line in the colour of
        the syllable's tone, on five lines that run from hr.PITCH_LOW to hr.PITCH_HIGH semitones
        about the middle of the voice. The syllables share that scale, so the picture shows how each
        moves within itself and how high it lies beside the other: a first tone after a fourth is
        level at the middle of the voice, as the tones page draws that pair too (theme.pair_shapes).
        "" for no clip, or one with no pitch listed."""
        if clip is None or not clip.pitch or not any(clip.pitch):
            return ""
        try:
            written = [s.tone or py.NEUTRAL for s in py.split_marked(clip.pinyin)]
        except ValueError:
            return ""
        gap, sharp = 22, 2
        width = len(clip.pitch) * cell + (len(clip.pitch) - 1) * gap
        img = QImage(width * sharp, height * sharp, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(sharp, sharp)
        top, bottom = 8.0, height - 8.0

        def y(above: float) -> float:  # a pitch beyond the lines is drawn just outside them
            share = (above - hr.PITCH_LOW) / (hr.PITCH_HIGH - hr.PITCH_LOW)
            return bottom - min(1.1, max(-0.1, share)) * (bottom - top)

        for i, (contour, tone) in enumerate(zip(clip.pitch, written)):
            x0 = i * (cell + gap)
            p.setPen(QPen(QColor(LINE), 1))
            for line in range(5):
                at = bottom - line / 4 * (bottom - top)
                p.drawLine(QPointF(x0, at), QPointF(x0 + cell, at))
            if len(contour) >= 2:
                step = (cell - 16) / (len(contour) - 1)
                path = QPainterPath(QPointF(x0 + 8, y(contour[0])))
                for k, above in enumerate(contour[1:], 1):
                    path.lineTo(QPointF(x0 + 8 + k * step, y(above)))
                p.setPen(QPen(QColor(TONE_COLOURS[tone]), 3.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawPath(path)
        p.end()
        return self._image_html(img, width, height)

    @staticmethod
    def _syllables(w: Word) -> int:
        """How many syllables a word's pinyin boxes have."""
        try:
            return len(py.split_marked(w.pinyin)) or len(w.hanzi)
        except ValueError:
            return len(w.hanzi)

    def _answer_boxes(self, w: Word, width: int, least: int | None = None,
                      pinyin_width: int | None = None) -> tuple[QLineEdit | None, list[QLineEdit]]:
        """A pinyin box if pinyin is tested, and the word's meaning boxes if meanings are tested and
        the word has an English gloss to check against (a pinyin box if that leaves neither), each
        `width` wide, or down to `least` where there isn't room; the pinyin `pinyin_width` wide
        if that is given."""
        meanings = []
        if self.settings.test_meaning and mn.senses(w.answers()):
            meanings = self._meaning_boxes(w, width, least)
        pinyin = None
        if self.settings.test_pinyin or not meanings:
            pinyin = self._pinyin_boxes(w, pinyin_width or width)
        self.inputs.append((pinyin, meanings))
        return pinyin, meanings

    def _filled_boxes(self, w: Word, width: int, least: int | None = None,
                      pinyin_width: int | None = None) -> tuple[QLineEdit | None, list[QLineEdit]]:
        """The boxes of a word that a page of reading tests shows and does not test
        (Session.shown_with: 地 de beside a repeat test of 地 dì), as _answer_boxes gives a tested
        word's, with the word's pinyin and meanings in them. They take no typing or focus and are
        no part of self.inputs, so nothing is checked or recorded for the word."""
        meanings = []
        if self.settings.test_meaning and mn.senses(w.answers()):
            for k in range(self.store.uses_required(w)):
                box = self._answer_box("", width, least)
                self._show_filled(box, w.meanings[k] if k < len(w.meanings) else "")
                meanings.append(box)
        pinyin = None
        if self.settings.test_pinyin or not meanings:
            pinyin = PinyinBoxes(self._syllables(w), self.settings.test_tones, pinyin_width or width)
            pinyin.fill(py.to_numbered(w.pinyin))
        return pinyin, meanings

    @staticmethod
    def _show_filled(box: QLineEdit, text: str) -> None:
        """Show text in a meaning box, greyed, that from then on takes no typing or focus."""
        box.setText(text)
        box.setCursorPosition(0)
        box.setReadOnly(True)
        box.setFocusPolicy(Qt.NoFocus)
        box.setProperty("linked", True)
        box.style().unpolish(box)
        box.style().polish(box)

    @staticmethod
    def _first_to_type(fields: list[QWidget]) -> QWidget:
        """The first of a test's fields with a box to type in (none of what a re-test fills in:
        _fill_in_right), or the first field if none has."""
        return next((f for f in fields if (f.entries() if isinstance(f, PinyinBoxes) else not f.isReadOnly())),
                    fields[0])

    def _fill_in_right(self, w: Word, pinyin: PinyinBoxes | None, meanings: list[QLineEdit],
                       direction: str = "read") -> set[str]:
        """On a re-test of a word (a test after a try at it today in the same direction that was not
        right), fill in what that try got right, so that only what it got wrong is typed or written
        again: each syllable typed with its letters right, with its tone number if that was right
        too, each meaning box whose meaning was right, and in a writing test each character written
        right, which the pad fills in (returned; DrawingPad.start). Nothing is filled in where that
        would leave nothing to type or write. Their request of 2026-12-11: they kept getting the
        tone of 小 xiǎo wrong, and on each re-test typed its meaning first and took the test as
        passed; writing re-tests followed the same day. What is filled in counts as typed, and a
        character filled in counts nothing in the writing's score, as strokes given never have."""
        last = self.store.last_typed(w.id, self.session.day, direction)
        if last is None or last.right:
            return set()
        given: list[tuple[int, str, str | None]] = []  # syllables: (place, letters, tone number if right too)
        if isinstance(pinyin, PinyinBoxes) and last.pinyin:
            res = py.check(w.pinyin, last.pinyin, self.settings.test_tones)
            try:
                spans = [text for text, tone in py.numbered_spans(w.pinyin) if tone is not None]
            except ValueError:
                spans = []
            if res.readable and len(spans) == len(pinyin.syllables):
                for i, sc in enumerate(res.syllables[:len(spans)]):
                    if sc.sound_ok and i not in pinyin.linked:
                        letters, tone = re.sub(r"\d", "", spans[i]), re.sub(r"\D", "", spans[i])
                        given.append((i, letters, tone if sc.tone_ok else None))
        shown: list[tuple[QLineEdit, str]] = []  # meaning boxes: (box, meaning)
        if meanings and last.meaning:
            # the meanings typed, one to a box as recorded (Answer.meaning), boxes left empty left out
            typed = [last.meaning] if len(meanings) == 1 else last.meaning.split("; ")
            if len(typed) <= len(meanings):
                marks = ([1.0] * len(typed) if last.meaning_ok >= 1 and len(typed) == len(meanings)
                         else [b.mark for b in self._grade_meanings(w, typed)])
                shown = [(box, text) for box, text, mark in zip(meanings, typed, marks) if mark >= 1]
        chars = {ch for ch, score in last.chars.items() if right(score, True)} if direction == "write" else set()
        if isinstance(pinyin, PinyinBoxes):  # the syllables left to type, or their tone numbers
            typing = len(pinyin.entries()) - sum(tone is not None or not pinyin.tones for _, _, tone in given)
        else:
            typing = int(pinyin is not None)
        writing = sum(1 for ch in w.hanzi if ch not in chars and self.store.strokes(ch)) if direction == "write" else 0
        if not typing and len(shown) == len(meanings) and not writing:
            return set()  # every part was right: asked in full
        for i, letters, tone in given:
            pinyin.give(i, letters, tone)
        for box, text in shown:
            self._show_filled(box, text)
        return chars

    def _pinyin_boxes(self, w: Word, width: int) -> PinyinBoxes:
        """The boxes for a word's pinyin: one for each syllable, each with a box for its tone number
        if tones are tested (pinyin_boxes.py). The syllable of a character that a word before it on
        the page has in the same reading is not typed again: it shows what is typed there (their
        request of 2026-12-04, after 最后 and 最 on one page each asked for zuì)."""
        try:
            sylls = py.split_marked(w.pinyin)
        except ValueError:
            sylls = []
        box = PinyinBoxes(len(sylls) or len(w.hanzi), self.settings.test_tones, width,
                          erhua=bool(sylls) and sylls[-1].base != sylls[-1].plain)
        if len(sylls) == len(w.hanzi):  # a syllable for each character
            keys = [(ch, s.base, s.tone) for ch, s in zip(w.hanzi, sylls)]
            for i, key in enumerate(keys):
                if key in self.page_syllables:
                    box.link(i, *self.page_syllables[key])
            for i, key in enumerate(keys):
                self.page_syllables.setdefault(key, (box, i))
        box.edited.connect(lambda b=box: self._unwarn(b))
        return box

    @staticmethod
    def _blank(field: QWidget) -> bool:
        """Whether a box (or a word's pinyin boxes) is still to be typed in."""
        return field.blank() if isinstance(field, PinyinBoxes) else not field.text().strip()

    def _chain_tabs(self, fields: list[QWidget]) -> None:
        """Tab goes through the boxes typed into in order, a word's pinyin boxes one by one (none
        filled in on a re-test: _fill_in_right); Backspace in an empty box goes back to the end of
        the box before (eventFilter); letters typed after a word's last tone number go on into its
        first meaning box typed into (PinyinBoxes.after)."""
        boxes = [b for f in fields for b in (f.boxes() if isinstance(f, PinyinBoxes) else [f] if not f.isReadOnly() else [])]
        for a, b in zip(boxes, boxes[1:]):
            QWidget.setTabOrder(a, b)
        self.box_order = boxes
        for b in boxes:
            b.installEventFilter(self)
        for pinyin, meanings in self.inputs:
            if isinstance(pinyin, PinyinBoxes):
                pinyin.after = next((m for m in meanings if not m.isReadOnly()), None)

    def _meaning_boxes(self, w: Word, width: int, least: int | None = None) -> list[QLineEdit]:
        """A box for each meaning the word's test asks for (Store.uses_required), in any order."""
        return [self._answer_box(MEANING_BOXES[min(k, len(MEANING_BOXES) - 1)], width, least)
                for k in range(self.store.uses_required(w))]

    def _answer_box(self, placeholder: str, width: int = 400, least: int | None = None) -> QLineEdit:
        box = AnswerBox(width, least or width)
        box.setObjectName("answer")
        box.setPlaceholderText(placeholder)
        # Left-aligned, because Qt hides a centred box's placeholder while the box has focus.
        box.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        box.setFont(t.font(16))
        box.setMinimumHeight(52)
        box.textEdited.connect(lambda _text, b=box: self._unwarn(b))
        return box

    def _fields(self) -> list[QLineEdit]:
        return [box for pinyin, meanings in self.inputs for box in (pinyin, *meanings) if box is not None]

    def _enter_on_test(self) -> None:
        """Enter moves on to the next empty box; with none after this one, it checks."""
        fields = self._fields()
        focus = self.focusWidget()
        here = next((k for k, f in enumerate(fields) if focus is not None and (f is focus or f.isAncestorOf(focus))), None)
        after = fields[here + 1:] if here is not None else fields
        empty = next((f for f in after if self._blank(f)), None)
        if empty is not None:
            empty.setFocus()
        else:
            self._check_by_hand()

    def _enter_on_writing(self) -> None:
        """Enter in a writing test moves on to the next empty box; with none, it checks, unless
        there is still something to write on the pad after typing (the Check button checks
        regardless)."""
        fields = self._fields()
        empty = next((f for f in fields if self._blank(f)), None)
        if empty is not None:
            empty.setFocus()
        elif not fields or self.pad is None or self.pad.done:
            self._check_by_hand()
        else:
            self._unfinished()  # outline what is left to write

    def _check_button(self) -> QPushButton:
        """The Check button, greyed out for the TEST_PAUSE after the test appears."""
        b = self._button(CHECK, self._check_by_hand, primary=True)
        self.check_button = b
        b.setEnabled(False)
        timer = QTimer(b)  # deleted with the button, so it never reaches a button already gone
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: b.setEnabled(True))
        timer.start(int(TEST_PAUSE * 1000))
        return b

    def _check_by_hand(self) -> None:
        """Enter or the Check button. Neither checks a test that appeared less than TEST_PAUSE ago,
        so a second press of Enter meant for the page before cannot fail the test unanswered. If
        something looks unfinished (_unfinished), the first press marks it and the next checks."""
        if time.monotonic() - self.shown_at < TEST_PAUSE:
            return
        if not self.warned and self._unfinished():
            self._warn()
            return
        self._check()

    def _unfinished(self) -> bool:
        """Outline in ink what looks unfinished on the test page, and say whether anything does:
        each character on the pad not written in full, in a word not skipped, and each pinyin box
        with a syllable that sounds like the word's in its place but has no tone number (the
        neutral tone is typed 5). A misspelt syllable is not marked, even where it reads as two
        ("dien3" for diǎn reads as die and n3), because a tone would not make it right."""
        found = False
        for w, (box, _meaning) in zip(self.tested, self.inputs):
            if isinstance(box, PinyinBoxes) and self.settings.test_tones:
                found = box.mark_missing(w.pinyin) or found
            elif box is not None and self.settings.test_tones:
                res = py.check(w.pinyin, box.text())
                missing = res.readable and any(sc.sound_ok and sc.typed.tone is None for sc in res.syllables)
                self._mark(box, missing)
                found = found or missing
        if (self.direction == "write" or self.gaps_written) and self.pad is not None and self.pad.mark_unfinished():
            found = True
        if self.direction == "speak" and any(heard is None for heard in self.spoken):
            found = True  # a word not said yet
        return found

    @staticmethod
    def _mark(box: QLineEdit, unfinished: bool) -> None:
        box.setProperty("unfinished", unfinished)
        box.style().unpolish(box)
        box.style().polish(box)

    def _warn(self) -> None:
        """Something looks unfinished: the Check button becomes Check anyway, and the first pinyin
        box marked takes the cursor."""
        self.warned = True
        self._check_label(CHECK_ANYWAY)
        box = next((b for b, _ in self.inputs if b is not None and b.property("unfinished")), None)
        if isinstance(box, PinyinBoxes):
            box.focus_marked()
        elif box is not None:
            box.setFocus()
            box.end(False)

    def _unwarn(self, box: QLineEdit | None = None) -> None:
        """A stroke or an edit: the next check looks for anything unfinished again."""
        self.warned = False
        if isinstance(box, PinyinBoxes):
            box.unmark()
        elif box is not None and box.property("unfinished"):
            self._mark(box, False)
        self._check_label(CHECK)

    def _check_label(self, text: str) -> None:
        try:
            if self.check_button is not None:
                self.check_button.setText(text)
        except RuntimeError:  # the button went with the page before
            self.check_button = None

    def _check(self) -> None:
        if self.direction == "similar":
            if self.gaps and not self.gaps_checked and self.page == "lesson":
                self._check_gaps()
            return
        if self.results is not None or self.page != "lesson" or self.session.current().kind != "test":
            return
        ms = int((time.monotonic() - self.shown_at) * 1000 / max(1, len(self.tested)))
        if self.direction == "speak":
            self._stop_listening()
            results = [self._grade_said(w, heard, ms) for w, heard in zip(self.tested, self.spoken)]
            self.say_views = []
            if self.resay is not None:  # one word said again: it takes its place among the page's results
                i, kept, tested = self.resay
                self.resay = None
                if results[0].said is not None:
                    kept[i] = results[0]
                results, self.tested = kept, tested
            self.results = results
        elif self.direction == "write":
            drawings = self.pad.results() if self.pad is not None else [None] * len(self.tested)
            boxes = self.inputs or [(None, [])] * len(self.tested)
            self.results = [self._grade_writing(w, d, pinyin, meanings, ms)
                            for w, d, (pinyin, meanings) in zip(self.tested, drawings, boxes)]
            if self.pad is not None:  # each word's own boxes, in order
                k = 0
                for r in self.results:
                    r.mixed = self._mixed_up(r.drawing, self.pad.boxes[k:k + len(r.word.hanzi)])
                    k += len(r.word.hanzi)
            self.inputs = []
            if self.pad is not None:
                for ch in self.pad.unaided():
                    self.store.record_written(ch, self.session.day)
                self.pad.show_answer()
        else:
            if not self.inputs:
                return
            self.results = self._matched(ms)
            self.inputs = []
        self._render_result()
        self._autoplay_tested("play_answers")

    def _grade_said(self, w: Word, heard: tuple[speaking.Heard, str] | None, ms: int) -> Answer:
        """One word of a speaking test: what was heard of it and its recording, or None if it
        wasn't said."""
        said, recording = heard or (None, "")
        tones = self.settings.test_tones
        res = said.check(tones) if said else None
        return Answer(word=w, pinyin=said.numbered() if said else "", check=res,
                      pinyin_ok=bool(res and res.all_ok), pinyin_half=bool(res and res.sounds_ok and not res.all_ok),
                      meaning_asked=False, meaning="", meaning_ok=1.0, ms=ms, direction="speak",
                      prompt=self.prompt, said=said, tones=tones, recording=recording)

    def _grade_writing(self, w: Word, drawing: DrawingResult | None, pinyin_box: QLineEdit | None,
                       meaning_boxes: list[QLineEdit], ms: int) -> Answer:
        """One word of a writing test: the drawing, and the pinyin or meanings typed besides."""
        typed = pinyin_box.text().strip() if pinyin_box is not None else ""
        res = py.check(w.pinyin, typed, self.settings.test_tones) if typed else None
        boxes = self._grade_meanings(w, [box.text().strip() for box in meaning_boxes])
        return Answer(word=w, pinyin=typed, check=res, pinyin_ok=bool(res and res.all_ok),
                      pinyin_half=bool(res and res.sounds_ok and not res.all_ok),
                      meaning_asked=bool(boxes), meaning=typed_meanings(boxes), meaning_ok=mean_mark(boxes, 0.0),
                      ms=ms, drawing=drawing, direction="write", prompt=self.prompt, boxes=boxes)

    def _matched(self, ms: int) -> list[Answer]:
        """Each word's answer on a page of reading tests: what was typed beside it, except that words
        written the same way (倒 dǎo and 倒 dào, which the session puts on one page) take what was
        typed beside any of them, whichever way round scores best in all, since the characters don't
        say which is which (their request of 2026-12-04). Typed in the order of the words, the
        answers stay where they are."""
        words, inputs = self.tested, self.inputs
        source = list(range(len(words)))
        alike: dict[str, list[int]] = {}
        for i, w in enumerate(words):
            alike.setdefault(w.hanzi, []).append(i)
        for places in alike.values():
            if not 2 <= len(places) <= 5:
                continue
            best, top = tuple(places), -1.0
            for order in itertools.permutations(places):  # the order typed first, so that it wins a tie
                total = sum(self._grade(words[i], *inputs[j], ms).score for i, j in zip(places, order))
                if total > top + 1e-9:
                    best, top = order, total
            for i, j in zip(places, best):
                source[i] = j
        return [self._grade(w, *inputs[source[i]], ms) for i, w in enumerate(words)]

    def _grade_meanings(self, w: Word, typed: list[str]) -> list[BoxMark]:
        """The marks of the meanings typed into a word's boxes (meaning.grade_boxes)."""
        marks, again = mn.grade_boxes(w.answers(), typed, w.uses, self.store.part_answers(w))
        return [BoxMark(text, mark, k in again) for k, (text, mark) in enumerate(zip(typed, marks))]

    def _grade(self, w: Word, pinyin_box: QLineEdit | None, meaning_boxes: list[QLineEdit], ms: int) -> Answer:
        """Check one word's typed pinyin and meanings, as many of them as were asked for; with one
        meaning box, reading the two the other way round if they were typed into each other's boxes."""
        read_pinyin = pinyin_box is not None
        typed = pinyin_box.text().strip() if read_pinyin else ""
        glosses = [box.text().strip() for box in meaning_boxes]

        def grade(pinyin: str, glosses: list[str]):
            res = py.check(w.pinyin, pinyin, self.settings.test_tones) if pinyin else None
            ok = bool(res and res.all_ok)
            half = bool(res and res.sounds_ok and not ok)
            boxes = self._grade_meanings(w, glosses)
            return res, ok, half, boxes, reading_score(res, mean_mark(boxes, 1.0), read_pinyin)

        graded = grade(typed, glosses)
        swapped = False
        if read_pinyin and len(glosses) == 1 and typed and glosses[0]:  # typed into each other's boxes?
            other = grade(glosses[0], [typed])
            if other[4] > graded[4]:
                graded, swapped, typed = other, True, glosses[0]
        res, pinyin_ok, pinyin_half, boxes, _ = graded
        return Answer(
            word=w,
            pinyin=typed,
            check=res,
            pinyin_ok=pinyin_ok,
            pinyin_half=pinyin_half,
            meaning_asked=bool(boxes),
            meaning=typed_meanings(boxes),
            meaning_ok=mean_mark(boxes, 1.0),
            swapped=swapped,
            ms=ms,
            read_pinyin=read_pinyin,
            boxes=boxes,
        )

    def _render_result(self) -> None:
        """Each word's result together with everything about the word; for a group, each word in a
        card of its own, in as many columns as fit (four on a wide page)."""
        results = self.results
        single = len(results) == 1
        outcomes = [self.session.preview(st, r.score, r.direction, counted=not r.mixed)
                    for st, r in zip(self.session.group(), results)]
        lay = self._page(max_width=WIDE if single else RESULTS_WIDE, bare=not single)
        self._fill_result(lay, results, outcomes)
        buttons = []
        if single and self._can_accept(results[0]):
            accept = self._button(f"{self._accept_label(results[0])}  ·  A", lambda: self.accept_meaning())
            buttons.append(self._joined(accept, self._button("Add my meaning  ·  ⇧A", lambda: self.add_meaning()))
                           if self._can_add(results[0]) else accept)
        if results[0].direction == "speak":
            buttons.append(self._button("Say again  ·  ⌫" if single else "Say all again  ·  ⌫", self._say_again))
        buttons.append(self._button("Next  ⏎", self._next, primary=True))
        self._set_footer(buttons)
        self.primary = self._next
        self.page_results, self.page_outcomes = results, outcomes

    def _fill_result(self, lay: QVBoxLayout, results: list[Answer], outcomes: list) -> None:
        """The result page's words (_render_result), or a result looked back at drawn again."""
        if len(results) == 1:
            self._result_word(lay, results[0], outcomes[0], single=True)
        else:
            cards = []
            for n, (r, outcome) in enumerate(zip(results, outcomes), 1):
                card, cl = t.frame("card", margins=(22, 18, 22, 20), spacing=10)
                self._result_word(cl, r, outcome, single=False, number=n)
                cards.append(card)
            lay.addWidget(t.Columns(cards, min_width=CARD_WIDTH, most=4, spacing=(16, 16), stack=True))
            self.audio_refs = [("word", r.word.id) for r in results]
        lay.addStretch(1)
        QTimer.singleShot(0, self._open_folds)

    def _result_word(self, lay: QVBoxLayout, r: Answer, outcome, single: bool, number: int = 1) -> None:
        """One word's result: the word, the marks for the answer, and the word's meanings, an
        example and its etymology (left out for a word of a group that was fully right). The
        etymology goes beside the rest where both fit. In a group's card the try's mark goes on
        the line of the pinyin, the similar words and etymology are folded away, and a meaning
        that can be accepted gets a button under the marks, with the card's `number` as its key."""
        w = r.word
        details = single or r.score < 1
        rows = self._mark_rows(r, parts=not details)
        nxt, nxt_colour = self._next_line(r, outcome)
        head = QHBoxLayout()
        head.setSpacing(18)
        head.addWidget(label(hanzi_html(w.hanzi, w.pinyin), 52 if single else 36, family=self.hanzi_font,
                             wrap=False), 0, Qt.AlignTop)
        # In a group's card: the pinyin and the try's mark, and under them the pinyin as typed,
        # what else the mark covers (2 given) and when the word is tested next.
        text = f"<b>{pinyin_html(w.pinyin)}</b>" + (f"&nbsp;&nbsp;{numbered_html(w.pinyin)}" if single else "")
        extra = ""
        if not single:
            name = "Writing" if r.direction == "write" and r.prompt == "both" else "Score"
            top = next((row for row in rows if row[0] == name), None)
            if top is not None:  # on the same line if it fits, else whole on the next
                rows.remove(top)
                name, score, marked = top
                marked, _, extra = marked.partition(", ")  # "7 of 7 strokes" here, "2 given" under it
                text += f"&nbsp;&nbsp; {self._mark_html(name, score, marked.replace(' ', '&nbsp;'), lower_mark(r.direction))}"
        if not details:  # else the meanings follow in full
            text += f"<br>{html.escape('; '.join(w.meanings[:2]))}"
        if not single:
            under = [numbered_html(w.pinyin)]
            if extra:
                under.append(f"<span style='color:{MUTED}'>{html.escape(extra).replace(' ', '&nbsp;')}</span>")
            under.append(f"<span style='color:{nxt_colour}'>{html.escape(nxt).replace(' ', '&nbsp;')}</span>")
            text += f"<br><span style='font-size:10.5pt'>{f'<span style=\"color:{MUTED}\"> · </span>'.join(under)}</span>"
        head.addWidget(label(text, 16 if single else 14), 1, Qt.AlignVCenter)
        lay.addLayout(head)
        chips = QHBoxLayout() if single else t.Flow(8)
        if single:
            chips.setSpacing(8)
        for chip in [self._audio_button("word", w.id, shortcut=single), *self._mine_buttons(r, shortcut=single),
                     *self._chips(w, after=(r.direction, outcome.memory))]:
            chips.addWidget(chip)
        if single:
            chips.addStretch(1)
        lay.addLayout(chips)
        lay.addSpacing(4)
        actions = []  # in a group's card: accept this word's meaning or pronunciation, say this word again
        if not single and self._can_accept(r):
            accept = self._fitted(f"{self._accept_label(r)}  ·  {number}", lambda: self.accept_meaning(r))
            accept.setProperty("answer", number - 1)  # still working on the page looked back at (_inert)
            if self._can_add(r):
                add = self._fitted("Add my meaning", lambda: self.add_meaning(r))
                add.setProperty("answer", number - 1)
                add.setProperty("adds", True)
                actions.append(self._joined(accept, add))
            else:
                actions.append(accept)
        if not single and r.direction == "speak":
            actions.append(self._button("Say again", lambda: self._say_word_again(number - 1)))
        marks = (self._marks_box(rows, (nxt, nxt_colour) if single else None, actions, lower_mark(r.direction))
                 if rows or single else None)
        if not details:
            if marks is not None:
                lay.addWidget(marks)
            return
        panes = self._word_panes(w, fold=not single)
        if marks is not None:
            first = panes[0].layout()
            first.insertWidget(0, marks)
            first.insertSpacing(1, 6)
        lay.addWidget(t.Columns(panes, min_width=420, most=2, spacing=(36, 18)))

    def _mark_rows(self, r: Answer, parts: bool = True) -> list[tuple[str, float | None, str]]:
        """The marks for one word's answer, (name, score, text) each; with `parts`, after a writing
        test, the characters' parts and how they came about (not marked: score None)."""
        rows = []
        if r.direction == "speak":  # what was heard, its pitch, and the try's score
            heard = self._pinyin_feedback(r)
            if r.accepted:
                heard += f"<span style='color:{MUTED}'>  (accepted)</span>"
            rows.append(("Heard", None, heard))
            doubt = r.said.least_sure(r.tones) if r.said else None
            if doubt is not None and doubt[2] < UNSURE:  # the part the judge was least sure of
                k, part, sure = doubt
                syllable = r.check.syllables[k].expected.marked() if r.check and r.check.readable else ""
                rows.append(("Least sure", None, f"the {part} of {html.escape(syllable)}"
                                                 f"<span style='color:{MUTED}'>&nbsp;&nbsp;{math.floor(100 * sure)}%</span>"))
            picture = self._pitch_image(r)
            if picture:
                rows.append(("Pitch", None, picture))
            rows.append(("Score", r.score, ""))
            return rows
        if r.pinyin_asked:
            pinyin_text = self._pinyin_feedback(r)
            if r.swapped:
                pinyin_text += f"<span style='color:{MUTED}'>  (from the meaning box)</span>"
            rows.append(("Your pinyin", pinyin_score(r.check), pinyin_text))
        for k, box in enumerate(r.boxes):  # each meaning box with its own mark
            text = html.escape(box.text) if box.text else "—"
            note = ("added" if box.added else "accepted" if box.accepted else "same meaning again" if box.again else
                    "nearly right" if 0 < box.mark < 1 else "")
            if note:
                text += f"<span style='color:{MUTED}'>  ({note})</span>"
            name = "Meaning" if len(r.boxes) == 1 else "Meanings" if k == 0 else ""
            rows.append((name, None, f"{self._meaning_mark(box.mark)}&nbsp;&nbsp;{text}"))
        if r.direction == "read":
            rows.append(("Score", r.score, ""))
        if r.drawing:
            d = r.drawing
            text = f"{d.drawn} of {plural(d.strokes, 'stroke')}" if d.strokes or not d.filled else ""
            if d.nearly:
                text += f", {d.nearly} nearly right"
            if d.mistakes:
                text += f", {d.mistakes} wrong"
            if d.messy:  # wrong strokes of characters drawn whole that are only messy (drawing.py)
                text += f", {d.messy} messy"
            if d.hinted:
                text += f", {d.hinted} shown"
            if d.given:
                text += f", {d.given} given"
            if d.filled:  # characters filled in on a re-test (_fill_in_right)
                chars = f"<span style='font-family:\"{self.hanzi_font}\"'>{html.escape(''.join(d.filled))}</span>"
                text += f"{', ' if text else ''}{chars} filled in"
            if d.skipped:
                text += ", skipped"
            rows.append(("Writing", d.score, text))
            # a character drawn whole that reads as another (recognise.py), or that is another you
            # know written in its place (_mixed_up)
            for name, pairs in (("Written as", [p for p in d.misread if p in r.mixed]),
                                ("Read as", [p for p in d.misread if p not in r.mixed])):
                if not pairs:
                    continue
                read = "&nbsp;&nbsp;&nbsp;&nbsp;".join(
                    (f"<span style='font-family:\"{self.hanzi_font}\"'>{html.escape(ch)}</span>"
                     f"<span style='color:{MUTED}'> as </span>" if len(d.chars) > 1 else "")
                    + f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt;color:{MUTED if d.accepted else INK}'>"
                      f"{html.escape(other)}</span>" for ch, other in pairs)
                if d.accepted:
                    read += f"<span style='color:{MUTED}'>  (accepted)</span>"
                rows.append((name, None, read))
            if d.untidy:  # drawn whole, and right only with messy strokes (drawing.py _Box.untidy)
                rows.append(("Untidy", None, "&nbsp;&nbsp;&nbsp;&nbsp;".join(
                    f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt;color:{UNTIDY}'>"
                    f"{html.escape(ch)}</span>" for ch in d.untidy)))
            if len(d.chars) > 1:  # each character's own score, so that the one a word failed on shows
                each = []
                for ch, score in d.char_scores:
                    each.append(f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt'>{html.escape(ch)}</span>"
                                f"&nbsp;<b>{score_mark(score, True)}&nbsp;{math.floor(100 * score + 1e-9)}%</b>")
                rows.append(("Characters", None, "&nbsp;&nbsp;&nbsp;&nbsp;".join(each)))
        if r.direction == "write" and r.prompt != "both":
            rows.append(("Score", r.score, ""))
        if r.drawing and parts:
            # every part, and how each character came about, now that the test is over (the part
            # written last checked it, and some parts have no name: 不 is 一 and an unnamed part)
            pieces = [h for c in r.word.hanzi if (char := self.store.strokes(c))
                      for h in self._explained_parts(char, 20)]
            if pieces:
                rows.append(("Parts", None, "&nbsp;&nbsp;&nbsp;&nbsp;".join(pieces)))
            origins = []
            for c in r.word.hanzi:
                info = self.store.char(c)
                hint = self._parts_html(info)[1] if info else ""
                if hint:
                    which = (f"<span style='font-family:\"{self.hanzi_font}\"'>{html.escape(c)}</span>&nbsp;&nbsp;"
                             if len(r.word.hanzi) > 1 else "")
                    origins.append(which + hint)
            if origins:
                rows.append(("Origin", None, "<br>".join(origins)))
        return rows

    @staticmethod
    def _mark_html(name: str, score: float, text: str, writing: bool = False) -> str:
        """A mark (score_mark) and its percentage, then its text. After a writing or a speaking
        test (`writing`), the Writing and Score marks are right from the lower mark
        (memory.WRITE_RIGHT)."""
        symbol = score_mark(score, writing and name in ("Writing", "Score"))
        mark = f"<b>{symbol}&nbsp;{math.floor(100 * score + 1e-9)}%</b>"
        return f"{mark}&nbsp;&nbsp;{text}" if text else mark

    @staticmethod
    def _meaning_mark(mark: float) -> str:
        """A meaning box's mark: ✓ right, ≈ nearly right, ✗ wrong."""
        return f"<b>{'✓' if mark >= 1 else '≈' if mark else '✗'}</b>"

    def _next_line(self, r: Answer, outcome) -> tuple[str, str]:
        """When the word is tested next, and the colour to say it in. A word not passed comes again
        in this round only if the session brings it back (Outcome.returns): one missed on a family's
        page, or out of tries for the day, does not, and until 2026-12-04 the line said it did."""
        if outcome.passed and outcome.again is not None:
            return f"Next reading test: in {fmt_interval(outcome.again - self.store.now())}", INK
        if outcome.passed:
            what = {"write": "writing", "speak": "speaking"}.get(r.direction, "reading")
            return f"Next {what} test: {when(outcome.next_test, self.session.day)}", INK
        if r.mixed:  # a character written as another: the two characters' page follows instead
            return NOT_COUNTED, MUTED
        return AGAIN if outcome.returns else NOT_AGAIN, MUTED

    def _marks_box(self, rows: list[tuple[str, float | None, str | QWidget]], nxt: tuple[str, str] | None,
                   buttons: list[QPushButton] | None = None, writing: bool = False) -> QFrame:
        """The marks in a box, and under them, if given, when the word is tested next and buttons.
        A row's text may be a widget made ready, which is shown as it is."""
        box, bl = t.frame("tint", margins=(20, 12, 20, 12), spacing=6)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(4)
        for i, (name, score, text) in enumerate(rows):
            grid.addWidget(label(name, 10.5, MUTED, wrap=False), i, 0)
            shown = text if isinstance(text, QWidget) else label(
                text if score is None else self._mark_html(name, score, text, writing), 12.5)
            grid.addWidget(shown, i, 1)
        grid.setColumnStretch(1, 1)
        bl.addLayout(grid)
        if nxt is not None:
            bl.addWidget(label(nxt[0], 10.5, nxt[1]))
        if buttons:
            bl.addSpacing(4)
            row = QHBoxLayout()
            row.setSpacing(8)
            for button in buttons:
                row.addWidget(button)
            row.addStretch(1)
            bl.addLayout(row)
        return box

    def _pinyin_feedback(self, r: Answer) -> str:
        res = r.check
        if res is None:
            return "—"
        if not res.readable:
            return f"{html.escape(r.pinyin)}<span style='color:{MUTED}'>  (not pinyin)</span>"
        # Each syllable in the colour of the tone typed. One not right is struck through, with ≈ after it
        # for a wrong tone and ✗ for a wrong sound, and then the right syllable (since 2026-12-05, at their
        # request: "yǒu shí hòu ≈" for 有时候 said neither which syllable was wrong nor that it is hou).
        pieces = []
        for sc in res.syllables:
            right = (f"&nbsp;<span style='color:{TONE_COLOURS.get(sc.expected.tone or 5, MUTED)}'>"
                     f"<b>{html.escape(sc.expected.marked())}</b></span>") if sc.expected.plain else ""
            if sc.typed is None:
                pieces.append(f"…&nbsp;<b>✗</b>{right}")
                continue
            colour = TONE_COLOURS.get(sc.typed.tone or 5, MUTED)
            typed = html.escape(sc.typed.marked())
            if sc.sound_ok and sc.tone_ok:
                pieces.append(f"<span style='color:{colour}'><b>{typed}</b></span>")
                continue
            # a space before the mark ("shī≈" until 5 December 2026; Qt draws a thin space as a full one)
            mark = "≈" if sc.sound_ok else "✗"
            pieces.append(f"<span style='color:{colour}'><s><b>{typed}</b></s></span>&nbsp;<b>{mark}</b>{right}")
        text = " ".join(pieces)
        if not res.tones_given:
            text += f"<span style='color:{MUTED}'>  (no tone numbers)</span>"
        return text

    @staticmethod
    def _can_accept(r: Answer) -> bool:
        """Whether the answer's pinyin was right or half right but a meaning typed was rejected,
        found only nearly right or taken for one given already; or, after a speaking test, whether
        the word was said and heard wrong (the judge is wrong about one right syllable in ten, see
        speaking.py)."""
        if r.direction == "speak":
            return r.said is not None and not r.accepted and not right(r.score, True)
        return LessonWindow._misread(r) or LessonWindow._meaning_to_accept(r)

    @staticmethod
    def _misread(r: Answer) -> bool:
        """Whether a character drawn whole reads as another and the writing isn't accepted yet: the
        reader is wrong about some right drawings (recognise.py)."""
        return bool(r.drawing and r.drawing.misread and not r.drawing.accepted)

    def _mixed_up(self, drawing: DrawingResult | None, boxes: list) -> tuple[tuple[str, str], ...]:
        """The characters of a word drawn whole on the pad (`boxes`) that are another character you
        know written in their place, (asked for, written) each: the reader reads the drawing as that
        character, at least MIXUP_LEAST likely (recognise.py); both characters are in words passed
        by reading; the strokes don't pass as the character asked for (its own score is under the
        mark for right); and as many strokes were drawn as the other has, or nearer its number than
        the one asked for, so that a character asked for and written badly (们 with a straight 亻,
        which reads as 门) is not taken for one. Asked for on 2026-12-06: 点 drawn for 地 is not 地
        written wrong, and copying 地 and writing it again were pointless (Session._mixups_after)."""
        if drawing is None or drawing.accepted or not drawing.misread:
            return ()
        own = dict(drawing.chars)
        known = self.store.learned_chars()
        out = []
        for box in boxes:
            reading = getattr(box, "reading", None)
            if box.char is None or reading is None or not reading.misread or not reading.likeliest:
                continue
            asked, (written, likely) = box.char.ch, reading.likeliest[0]
            other = self.store.strokes(written) if written != asked else None
            if (other is None or likely < MIXUP_LEAST or not {asked, written} <= known
                    or right(own.get(asked, 0.0), True)):
                continue
            drawn = len(box.inked)
            if abs(drawn - len(other.medians)) <= abs(drawn - len(box.char.medians)):
                out.append((asked, written))
        return tuple(dict.fromkeys(out))

    @staticmethod
    def _meaning_to_accept(r: Answer) -> bool:
        return ((r.pinyin_ok or r.pinyin_half or not r.pinyin_asked)
                and any(box.text and box.mark < 1 for box in r.boxes))

    @staticmethod
    def _accept_label(r: Answer) -> str:
        if r.direction == "speak":
            return "Accept my pronunciation"
        if LessonWindow._misread(r):
            return "Accept my writing and meaning" if LessonWindow._meaning_to_accept(r) else "Accept my writing"
        return "Accept my meaning"

    @staticmethod
    def _can_add(r: Answer) -> bool:
        """Whether a meaning typed could be added to the word's meanings: one the checker didn't mark
        right, and not a right meaning given twice."""
        return (r.direction != "speak" and LessonWindow._meaning_to_accept(r)
                and any(box.text and box.mark < 1 and not box.again for box in r.boxes))

    def add_meaning(self, r: Answer | None = None) -> None:
        """Add the meanings typed that the checker didn't mark right to the word's meanings for good
        (Store.add_meaning), and count them as right: those of the answer `r`, or (Shift+A) of the
        only one on the page they can be added to. A right meaning typed twice isn't added."""
        if self.ahead:  # a page looked back at: its result's try (since 2026-12-08)
            self._accept_kept(r, add=True)
            return
        if r is None:
            addable = [a for a in self.results or [] if self._can_add(a)]
            if len(addable) != 1:
                return
            r, = addable
        if not any(a is r for a in self.results or []) or not self._can_add(r):
            return
        self._count_as_right(r, add=True)
        self._render_result()

    def _joined(self, *buttons: QPushButton) -> QWidget:
        """Buttons side by side as one, sharing their inner edges."""
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        for k, b in enumerate(buttons):
            if len(buttons) > 1:
                b.setObjectName("joinedLeft" if k == 0 else "joinedRight")
            row.addWidget(b)
        return box

    def accept_meaning(self, r: Answer | None = None) -> None:
        """Count the meanings typed that the checker didn't mark right as right (a box left empty
        stays wrong), a character drawn whole that reads as another as written right, or a word
        heard wrong as said right: those of the answer `r`, or (the A key) of the only one on the
        page that can be accepted. On a sentence's result it counts the English typed as right."""
        if self.ahead:  # a page looked back at: its result's try (since 2026-12-08)
            self._accept_kept(r, add=False)
            return
        if r is None and self.sentence_try is not None and self.page == "lesson":
            self._accept_sentence()
            return
        if r is None:
            acceptable = [a for a in self.results or [] if self._can_accept(a)]
            if len(acceptable) != 1:
                return
            r, = acceptable
        if not any(a is r for a in self.results or []) or not self._can_accept(r):
            return
        self._count_as_right(r, add=False)
        self._render_result()

    def _count_as_right(self, r: Answer, add: bool) -> None:
        """What Accept my meaning (or Add my meaning, `add`) makes of an answer: the meanings typed
        that the checker didn't mark right count as right (added to the word's meanings for good with
        `add`), a character drawn whole that reads as another as written right, a word heard wrong as
        said right."""
        if add:
            for box in r.boxes:
                if box.text and box.mark < 1 and not box.again:
                    self.store.add_meaning(r.word.id, box.text.strip())
                    box.mark, box.accepted, box.added = 1.0, True, True
            r.meaning_ok = mean_mark(r.boxes, 1.0)
            r.accepted = True
            r.word = self.store.word(r.word.id)  # with the meaning added, for its list of meanings
            return
        if self._misread(r):
            r.drawing = replace(r.drawing, accepted=True)
            r.mixed = ()  # the reader was wrong: the character asked for was written, and the try counts
        for box in r.boxes:
            if box.text and box.mark < 1:
                box.mark, box.again, box.accepted = 1.0, False, True
        if r.direction != "speak":
            r.meaning_ok = mean_mark(r.boxes, 1.0)
        r.accepted = True

    def _next(self) -> None:
        results = self.results
        if results is None:
            return
        self.results = None
        for r in results:  # a character drawn whole and not written right goes back to stroke by stroke,
            if r.drawing and r.drawing.whole:  # unless another character was written in its place
                mixed = {asked for asked, _ in r.mixed}
                for ch, score in r.drawing.char_scores:
                    if ch in r.drawing.whole and not right(score, True) and ch not in mixed:
                        self.store.record_whole_miss(ch, self.session.day)
        steps = list(self.session.group())
        self.session.answer_group([Attempt(r.score, r.pinyin or None, r.pinyin_ok, r.meaning or None, r.meaning_ok,
                                           r.accepted, r.ms, r.direction, r.drawing.char_scores if r.drawing else (),
                                           r.said.mistaken() if r.said and not r.accepted else (), mixed=r.mixed)
                                   for r in results])
        for step, r in zip(steps, results):  # for Accept on the result looked back at (_accept_kept)
            r.step = step
            r.attempt_id = None if r.mixed else self.store.last_attempt(step.ref, self.session.day, r.direction)
        copies = self._to_copy(results)
        if copies:
            self.render_copy(copies)
        else:
            self.render()

    def _to_copy(self, results: list[Answer]) -> list[tuple[Word, list[str]]]:
        """Each word of a writing test with the characters of it that were not written right (their
        own score under the mark for right, or the word skipped), where the pad is there to copy
        them on and has their strokes; not a character with another written in its place
        (_mixed_up), whose page with the other follows instead (since 2026-12-06)."""
        if self.pad is None or not self.writing_possible():
            return []
        out = []
        for r in results:
            if r.direction != "write" or r.drawing is None:
                continue
            mixed = {asked for asked, _ in r.mixed}
            chars = [ch for ch, score in r.drawing.char_scores
                     if not right(score, True) and self.store.strokes(ch) and ch not in mixed]
            if chars:
                out.append((r.word, list(dict.fromkeys(chars))))
        return out

    def render_copy(self, copies: list[tuple[Word, list[str]]]) -> None:
        """The page after the result of a writing test in which a character was not written right:
        each such character is copied on the pad, where its printed character stands in one box
        and is drawn whole (freehand) in the empty box beside it. Each character has a pair of boxes
        and a label of its own, and is named alone, here and on the pad: its reading in its word, and
        that reading's meanings (Store.reading_in). So since 2026-12-06, at their request: the label
        was its word's pinyin and meanings, and over the printed 地 and an empty box, dìdiǎn read as
        地点 with 点 still to write, and 点 was drawn; then for a few hours that day the syllable copied
        was bold and underlined, which left zài, and 现在's meanings, on the copy of 现. Every
        copy is drawn whole since the evening of 2026-12-05, at their request: that morning only a
        character drawn whole in the test was, and the rest were written stroke by stroke, each
        stroke checked as the pen lifted with the printed character beside it.
        A test alone showed the answer and moved on, and the character was next written from
        memory a few pages later: 爱 scored 54, 18, 43, 6, 48, 49, 72, 92 and 30% in nine tries on
        2026-12-04. Copying moves no memory, counts as no try and not as a day on which the
        character was written with no stroke shown, and Enter leaves it at any point. Each
        character that the course has as a word is read out as the page opens. Under each
        character are its parts and its origin (_parts_html), since 2026-12-06 at their request."""
        self.results = None
        self.page = "lesson"
        self.direction = "copy"
        self.copying = True
        self.prompt = "both"
        self.tested, self.inputs, self.explainers = [], [], []
        self.speech.stop()
        self.status_changed.emit()
        self._card_top("Copy")
        chars = [ch for _w, cs in copies for ch in cs]
        named = [self.store.reading_in(ch, w.hanzi, w.pinyin) for w, cs in copies for ch in cs]  # (reading, meanings)
        lay = self._page(margins=(44, 36, 44, 36), max_width=NARROW if len(chars) == 1 else READING_GROUP)
        lay.addStretch(2)
        row = QHBoxLayout()
        row.setSpacing(36)
        row.addStretch(1)
        for ch, (reading, meanings) in zip(chars, named):
            cell, cl = t.pane(spacing=6)
            cl.addWidget(label(hanzi_html(ch, reading), 96 if len(chars) == 1 else 64,
                               family=self.hanzi_font, align=Qt.AlignCenter))
            cl.addWidget(label(pinyin_html(reading), 18, align=Qt.AlignCenter))
            cl.addWidget(label(html.escape("; ".join(meanings[:2])), 13, MUTED, align=Qt.AlignCenter))
            # its parts and how it came about, as a writing result has them (their request, 2026-12-06)
            info = self.store.char(ch)
            parts, origin = self._parts_html(info, size=20) if info else ("", "")
            if parts or origin:
                cl.addSpacing(10)
            for line in (parts.replace("&nbsp;&nbsp;+&nbsp;&nbsp;", "<br>"), origin):  # a part a line
                if line:
                    cl.addWidget(label(line, 11.5, align=Qt.AlignCenter))
            row.addWidget(cell)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(3)
        # R says each character, where the course has it as a word read so
        self.audio_refs = [("word", wid) for ch, (reading, _m) in zip(chars, named)
                           if (wid := self.store.word_of(ch, reading))]
        # and they are read out as the page opens, where writing tests are (their request, 2026-12-06:
        # the last thing heard before the copy of 家 was the result's 家人, and 人 was drawn)
        if not self.quiet and self.settings.play_writing_tests:
            self.speech.play_all(self.audio_refs)
        copied = [self.store.strokes(ch) for ch in chars]
        boxes = [c for c in copied for _ in range(2)]  # the printed character, and the box to copy it in
        given = [set(range(len(c.medians))) if k % 2 == 0 else set() for k, c in enumerate(boxes)]
        freehand = [k % 2 == 1 for k in range(len(boxes))]
        self.pad.start(boxes, [2] * len(chars), given, font=self.pad_font,
                       labels=[self._copy_label(r, m) for r, m in named], whole=freehand, copy=True,
                       short_labels=[self._copy_label(r, m, short=True) for r, m in named])
        if not self.quiet:
            self.pad.show_on(pen_display())
        self.shown_at = time.monotonic()
        self.primary = self._leave_copy
        # "Done" while the copy waits to be judged, which Enter does first (until 5 December 2026 the
        # button said Next, and the first press judged the copy and stayed)
        self.copy_button = self._button("Done  ⏎", self._leave_copy, primary=True)
        self._set_footer([self.copy_button])

    def _leave_copy(self) -> None:
        """Enter, Done or Next on the copy page; not within TEST_PAUSE of its appearing, so that a
        second press of Enter meant for the result before it cannot pass over the copy. A copy drawn
        whole with strokes not yet judged is judged first, as Done on the pad does, and the button
        then reads Next; the next press leaves."""
        if time.monotonic() - self.shown_at < TEST_PAUSE:
            return
        if self.pad is not None and self.pad.judge(drawn_only=True):
            self._copy_judged()
            return
        self.render()

    def _copy_judged(self) -> None:
        """The copy drawn whole is judged: the copy page's button now leaves it."""
        if self.copying and self.copy_button is not None:
            self.copy_button.setText("Next  ⏎")

    # ------------------------------------------------------------ similar words
    def _sentence_html(self, ex: Example, fill: str | None, colour: str) -> tuple[str, str]:
        """An example sentence and its pinyin as HTML, with the word `fill` (an id) in the gap, in
        `colour`, or with the gap empty."""
        before, fits, after = ex.parts()
        p_before, p_fits, p_after = ex.pinyin_parts()
        if fill is None:
            gap = f"<span style='color:{colour}'>＿＿</span>"
            return html.escape(before) + gap + html.escape(after), pinyin_html(p_before) + gap + pinyin_html(p_after)
        w = self.store.word(fill)
        # a word that fits is read as the sentence has it ("Lái" at the start); another as the word list has it
        reading = p_fits[fits.index(w.hanzi)] if w.hanzi in fits and len(p_fits) == len(fits) else w.pinyin
        zh = f"<span style='color:{colour}'><b><u>{html.escape(w.hanzi)}</u></b></span>"
        pin = f"<b><u>{pinyin_html(reading)}</u></b>"
        p_before = join_pinyin(p_before, reading)[: -len(reading) or None]  # shí'èr
        return html.escape(before) + zh + html.escape(after), pinyin_html(p_before) + pin + pinyin_html(p_after)

    def _clip(self, gap: Gap, word_id: str) -> tuple[str, str]:
        """The audio clip of a comparison sentence with the word in its gap; for a look-alike
        character's example, which is a course word, that word's clip. (Until 2026-12-04 such a word
        was asked for as a sentence's clip, which there is none of, so look-alike tests were silent.)"""
        if gap.example.word:
            return "word", gap.example.word
        return "example", gap.example.clip(self.store.word(word_id).hanzi)

    def _uses_box(self, group: SimilarGroup, ids: list[str]) -> QFrame:
        """What each of the words is used for, as against the others."""
        box, bl = t.frame("tint", margins=(16, 12, 16, 14), spacing=8)
        for wid in ids:
            w = self.store.word(wid)
            bl.addWidget(label(
                f"<span style='font-family:\"{self.hanzi_font}\";font-size:17pt'>{hanzi_html(w.hanzi, w.pinyin)}</span>"
                f"&nbsp;&nbsp;<b>{pinyin_html(w.pinyin)}</b>&nbsp;&nbsp;{html.escape(group.uses[wid])}", 11.5))
        return box

    def render_similar(self, step: Step) -> None:
        """The page that teaches a group of similar words: what each learned word is used for, with
        a sentence each (the group's test then gives sentences to fill in), and its characters'
        readings, meanings and parts (_char_row; their request of 2026-12-04). A character every
        word has is described once, above the words. A word that has joined the group since it was
        last taught is marked new."""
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
        shared = [ch for ch in dict.fromkeys(words[0].hanzi) if all(ch in w.hanzi for w in words)] if len(words) > 1 else []
        if shared:
            lay.addWidget(self._chars_box(shared, notes, "Shared character" if len(shared) == 1 else "Shared characters",
                                          said), 0, Qt.AlignHCenter)
            lay.addSpacing(6)
        cards = []
        for w in words:
            card, cl = t.frame("card", margins=(22, 18, 22, 20), spacing=8)
            head = QHBoxLayout()
            head.setSpacing(16)
            head.addWidget(label(hanzi_html(w.hanzi, w.pinyin), 40, family=self.hanzi_font, wrap=False), 0, Qt.AlignTop)
            head.addWidget(label(f"<b>{pinyin_html(w.pinyin)}</b>&nbsp;&nbsp;{numbered_html(w.pinyin)}<br>"
                                 f"{html.escape('; '.join(w.meanings[:2]))}", 14), 1, Qt.AlignVCenter)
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
                zh, pin = self._sentence_html(example, w.id, INK)  # in ink: red is the first tone's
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
        """The characters' readings, meanings and parts (_char_row) under a heading, one under the
        other, with the notes on how a word says each; `said` gives the reading the words give each."""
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
        """A word's characters (HTML), with `ch` bold and underlined, in `colour`: in ink, since until
        5 December 2026 it was in the app's red, which beside the tone colours reads as the first tone."""
        return "".join(f"<span style='color:{colour}'><b><u>{html.escape(c)}</u></b></span>" if c == ch
                       else html.escape(c) for c in hanzi)

    def _shape_words(self, c: Word, most: int = 4) -> list[Word]:
        """The words learned that have a group's character `c`, in course order; for a group of
        characters read alike, those that have it in the group's reading (Store.has_char)."""
        learned = [self.store.word(m.word_id) for m in self.store.all_memory() if m.learned]
        return sorted((w for w in learned if self.store.has_char(w, c.id)), key=lambda w: w.id)[:most]

    def render_lookalikes(self, group: SimilarGroup) -> None:
        """The page that teaches a group of look-alike characters: the characters side by side, and
        for each its reading, its meaning, the group's note on its use if it has one
        (content/lookalikes.toml), and the words you have learned with it, the character bold and underlined,
        with a Listen button that says them. A character that has joined the group since it was
        last taught is marked new."""
        taught = self.store.taught(group.id)
        chars = [self.store.word(wid) for wid in self.store.similar_words(group.id)]
        self._card_top(shapes_name(group).capitalize())
        lay = self._page(max_width=WIDE, bare=True)
        lay.addWidget(label("&nbsp;&nbsp;&nbsp;".join(html.escape(c.hanzi) for c in chars), 72,
                            family=self.hanzi_font, align=Qt.AlignCenter))
        lay.addSpacing(10)
        cards = []
        said: list[tuple[str, str]] = []  # the clips of the words listed, which R plays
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
            for w in words:
                cl.addWidget(label(f"<span style='font-family:\"{self.hanzi_font}\";font-size:20pt'>"
                                   f"{self._marked_in(w.hanzi, c.hanzi)}</span>&nbsp;&nbsp;{pinyin_html(w.pinyin)}"
                                   f"&nbsp;&nbsp;<span style='color:{MUTED}'>{html.escape(w.meanings[0] if w.meanings else '')}</span>",
                                   12))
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
        """Each look-alike character, with its reading and meaning, and the group's note on its use
        if it has one (`uses`)."""
        box, bl = t.frame("tint", margins=(16, 12, 16, 14), spacing=8)
        for c in chars:
            bl.addWidget(label(f"<span style='font-family:\"{self.hanzi_font}\";font-size:22pt'>{html.escape(c.hanzi)}</span>"
                               f"&nbsp;&nbsp;{pinyin_html(c.pinyin)}&nbsp;&nbsp;"
                               f"<span style='color:{MUTED}'>{html.escape('; '.join(c.meanings))}</span>", 12))
            if uses and uses.get(c.id):
                bl.addWidget(label(self._note_html(uses[c.id]), 11.5))
        return box

    def _note_html(self, text: str) -> str:
        """A note in English with Chinese in it (HTML), the Chinese in the hanzi font."""
        return re.sub(r"([\u3400-\u9fff]+)", lambda m: f"<span style='font-family:\"{self.hanzi_font}\"'>{m.group(1)}</span>",
                      html.escape(text))

    def render_similar_test(self, step: Step) -> None:
        """A test of a group of similar words: sentences, each with its English, and a gap to fill
        with one of the group's learned words, by clicking it or typing its number (for the first
        empty gap). A group of look-alikes two of whose characters were mixed up in a writing test
        (Store.mixed_up) is tested on the pad instead, where there is one (_show_gap_pad): the
        character of each gap is written there, and judged as in a writing test (_judge_gaps). Asked
        for on 2026-12-11, after 家 was drawn for 爱: the two were mixed up only in how they look, and
        the test asked which of them each word has, by its meaning."""
        self.direction = "similar"
        self.tested = []
        self.inputs = []
        self.shown_at = time.monotonic()
        self.warned = False  # for the boxes on the pad (_unfinished)
        self.choices = [self.store.word(wid) for wid in self.store.similar_words(step.ref)]
        self.gaps = [Gap(ex, fits) for ex, fits in self.session.gaps(step.ref)]
        group = self.store.similar_group(step.ref)
        shapes = group.kind == "shape"
        self.gaps_written = self.store.mixed_up(group) and self._show_gap_pad()
        if not self.gaps_written:
            self._hide_pad()
        if not self.quiet:  # the sentences are read out once checked
            self.speech.prefetch([self._clip(gap, wid) for gap in self.gaps for wid in gap.fits])
        self._card_top(("First comparison" if step.first_test else "Comparison")
                       + (f"  ·  {shapes_name(group)}" if shapes else ""))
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
            if self.gaps_written:  # no buttons: the gap is written on the pad
                lay.addWidget(box)
                self.gap_views.append((zh, pin, buttons))
                continue
            bl.addSpacing(4)
            row = QHBoxLayout()
            row.setSpacing(8)
            for n, w in enumerate(self.choices, 1):
                # a look-alike character by its shape alone: its reading would give it away
                b = QPushButton(f"{n}   {w.hanzi}" if shapes else f"{n}   {w.hanzi}  {w.pinyin}")
                b.setObjectName("choice")
                b.setCheckable(True)
                b.setFocusPolicy(Qt.NoFocus)
                b.setCursor(Qt.PointingHandCursor)
                # the pinyin in the sans, as everywhere else, and the characters in theirs: until 5 December
                # 2026 the whole button was in the characters' font, its pinyin in the serif. (The sans by
                # its own name: led by the alias "Sans Serif", Qt drew the whole button in the second.)
                f = t.font(13)
                f.setFamilies([QFontInfo(f).family(), self.hanzi_font])
                b.setFont(f)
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
        """Each sentence with the word picked in its gap, in ink, bold and underlined; the first empty
        gap, which the number keys fill, in the accent colour, as a cursor (none in a test written
        on the pad). Until 5 December 2026 a word picked was in the accent colour too, which beside the
        tone colours reads as the first tone."""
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
            self._show_gaps()

    def _show_gap_pad(self) -> bool:
        """For a comparison written on the pad, a box there for the character of each gap, under its
        word with the gap and the word's meaning (_gap_label), drawn whole at first, with the
        Autocorrect | Freehand switch of a writing test (DrawingPad.start; their request of
        2026-12-12, the day after the boxes came with no switch); False if there is no pad, or a
        gap's character has no strokes."""
        pad = self._pad()
        hanzi = [self.store.word(gap.fits[0]).hanzi for gap in self.gaps]
        chars = [self.store.strokes(h) if len(h) == 1 else None for h in hanzi]
        if pad is None or not chars or not all(chars):
            return False
        pad.start(chars, [1] * len(chars), font=self.pad_font, labels=[self._gap_label(g) for g in self.gaps],
                  short_labels=[self._gap_label(g, short=True) for g in self.gaps], whole=[True] * len(chars))
        if not self.quiet:
            pad.show_on(pen_display())
        return True

    def _gap_label(self, gap: Gap, short: bool = False) -> str:
        """A gap's label on the pad (HTML, one line): its word with the gap, as the test's page has
        it, and the word's meaning, in the sizes of a copy's label (_copy_label). With `short`, the
        meaning up to its first semicolon, which the pad shows where the label is too long for its
        box, before shrinking it (drawing.py). Until their request of 2026-12-17 there was none, and
        爱好's label, with its meaning "to like; to be fond of; to take pleasure in; to be keen on",
        was shrunk over its one box until it could not be read."""
        before, _fits, after = gap.example.parts()
        pieces = [f"<span style='font-family:\"{self.hanzi_font}\";font-size:{PAD_READING_PT}pt'>"
                  f"{html.escape(before)}＿＿{html.escape(after)}</span>"]
        meaning = "; ".join(mn.split_meaning(gap.example.en)[:1]) if short else gap.example.en
        if meaning:
            pieces.append(f"<span style='font-size:{PAD_LABEL_PT}pt'>{html.escape(meaning)}</span>")
        return PIECE_GAP.join(pieces)

    def _judge_gaps(self) -> None:
        """A comparison written on the pad: the character of each gap judged as in a writing test,
        drawn whole or with Autocorrect (DrawingResult.score, which a character drawn whole and read
        as another fails), and the answers shown on the pad."""
        for gap, d, box in zip(self.gaps, self.pad.results(), self.pad.boxes):
            gap.drawing = d
            gap.read_as = box.reading.read_as if box.reading is not None and box.reading.misread else ""
            gap.picked = gap.fits[0] if right(d.score, True) else None
        self.pad.show_answer()

    # ------------------------------------------------------------ tones
    def _word_head(self, lay: QVBoxLayout, w: Word, audio: tuple[str, str] | None = None) -> None:
        """The word, its pinyin as written and with tone numbers, and a Listen button for the
        word's clip, or for `audio` if given."""
        head = QHBoxLayout()
        head.setSpacing(18)
        head.addWidget(label(hanzi_html(w.hanzi, w.pinyin), 52, family=self.hanzi_font, wrap=False), 0, Qt.AlignTop)
        head.addWidget(label(f"<b>{pinyin_html(w.pinyin)}</b>&nbsp;&nbsp;{numbered_html(w.pinyin)}<br>"
                             f"<span style='color:{MUTED}'>{html.escape('; '.join(w.meanings[:2]))}</span>", 16),
                       1, Qt.AlignVCenter)
        lay.addLayout(head)
        chips = QHBoxLayout()
        chips.addWidget(self._audio_button(*(audio or ("word", w.id))))
        chips.addStretch(1)
        lay.addLayout(chips)

    def render_explainer(self, step: Step) -> None:
        """A tone explainer, after a try that got wrong the tone of a syllable the word says
        otherwise than its character alone, or in the neutral tone: how the word says each such
        syllable, the rule behind it, and the learned words the rule applies to."""
        w = self.store.word(step.ref)
        changes = {ch.index: ch for ch in self.store.tone_changes(w)}
        shown = [changes[i] for i in step.at if i in changes]
        self._card_top("Tones")
        lay = self._page(max_width=NARROW)
        self._word_head(lay, w)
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
                    flow.addWidget(label(f"<span style='font-family:\"{self.hanzi_font}\";font-size:20pt'>"
                                         f"{hanzi_html(o.hanzi, o.pinyin)}</span>&nbsp;&nbsp;{pinyin_html(o.pinyin)}",
                                         13, wrap=False))
                holder = QWidget()
                holder.setLayout(flow)
                lay.addWidget(holder)
        lay.addStretch(1)
        self.primary = self._finish_explainer
        self._set_footer(say + [self._button("Got it  ⏎", self._finish_explainer, primary=True)])
        self._autoplay("play_answers", "word", w.id)

    def _finish_explainer(self) -> None:
        self.session.finish_explain()
        self.render()

    def render_sounds(self, step: Step) -> None:
        """A page on sounds heard as others in a word just said: for each, the word's sound and
        the sound heard side by side, how each is made, the learned words that have it, and how
        the two differ (content/sounds.toml)."""
        w = self.store.word(step.ref)
        notes = snd.notes()
        self._card_top("Sounds")
        lay = self._page(max_width=WIDE)
        self._word_head(lay, w)
        say = self._drill_box(lay, w)
        learned = [self.store.word(m.word_id) for m in self.store.all_memory() if m.learned]

        def card(title: str, kind: str, which: str) -> QWidget:
            sound = notes.sound(kind, which)
            box, bl = t.frame("tint", margins=(20, 14, 20, 16), spacing=6)
            bl.addWidget(t.section(title))
            bl.addWidget(label_big(sound.name if sound else which))
            if sound:
                bl.addWidget(label(html.escape(sound.made), 12.5))
            words = [o for o in learned if snd.has(o.pinyin, kind, which)][:8]
            if words:
                bl.addSpacing(4)
                bl.addWidget(t.section("In your words"))
                flow = t.Flow(22)
                for o in words:
                    flow.addWidget(label(f"<span style='font-family:\"{self.hanzi_font}\";font-size:20pt'>"
                                         f"{hanzi_html(o.hanzi, o.pinyin)}</span>&nbsp;&nbsp;{pinyin_html(o.pinyin)}",
                                         13, wrap=False))
                holder = QWidget()
                holder.setLayout(flow)
                bl.addWidget(holder)
            bl.addStretch(1)
            return box

        def label_big(text: str) -> QLabel:
            return label(html.escape(text), 22, bold=True)

        for kind, own, heard in step.sounds:
            lay.addSpacing(6)
            lay.addWidget(t.Columns([card("The word's sound", kind, own), card("The sound heard", kind, heard)],
                                    min_width=380, most=2, spacing=(16, 12), even=True))
            differ = notes.differ(own, heard)
            if differ:
                lay.addWidget(label(html.escape(differ), 12.5))
        lay.addStretch(1)
        self.primary = self._finish_sounds
        self._set_footer(say + [self._button("Got it  ⏎", self._finish_sounds, primary=True)])
        self._autoplay("play_answers", "word", w.id)

    def _finish_sounds(self) -> None:
        self.session.finish_sound()
        self.render()

    def render_tone_question(self, step: Step) -> None:
        """A tone question: the tones of a word played without being shown, one for each syllable
        (a word not begun, in one of several voices: hearing.py). A number key gives a tone,
        Backspace takes the last one back and Enter checks."""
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
            self.speech.play(*audio)

    def _show_tone(self) -> None:
        q = self.tone
        self.tone_pitch = None
        lay = self._page(margins=(44, 36, 44, 36))
        lay.addStretch(1)
        lay.addWidget(label("Which tones do you hear?", 14, align=Qt.AlignCenter))
        lay.addSpacing(6)
        self._centred(lay, self._audio_button(*q.audio))
        lay.addSpacing(10)
        slots = []
        for k in range(q.wanted):
            if k < len(q.given):
                tone = q.given[k]
                slots.append(f"<span style='color:{TONE_COLOURS[tone]}'><b>{tone}</b></span>")
            else:
                slots.append(f"<span style='color:{INK if k == len(q.given) else MUTED}'>＿</span>")
        lay.addWidget(label("&nbsp;&nbsp;".join(slots), 30, align=Qt.AlignCenter))
        lay.addSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        for n in q.choices:
            b = QPushButton(f"{n}   {TONE_NAMES[n]}")
            b.setObjectName("choice")
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.setFont(t.font(12, bold=True))
            b.setStyleSheet(f"color: {TONE_COLOURS[n]};")
            b.clicked.connect(lambda _checked=False, n=n: self._tone_key(n))
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(2)
        self.primary = self._check_tone
        undo = self._button("Undo  ·  ⌫", self._tone_back)
        undo.setEnabled(bool(q.given))
        self._set_footer([undo, self._button("Check  ⏎", self._check_tone, primary=True)])

    def _tone_key(self, n: int) -> None:
        """A tone given: the next syllable's, if it is one of the tones offered."""
        q = self.tone
        if q is None or q.checked or n not in q.choices:
            return
        if len(q.given) < q.wanted:
            q.given.append(n)
            q.taken = []
        self._show_tone()

    def _tone_back(self) -> None:
        q = self.tone
        if q is not None and not q.checked and q.given:
            q.taken.append(q.given.pop())
            self._show_tone()

    def _tone_redo(self) -> None:
        """Put back the last tone taken back (_tone_back)."""
        q = self.tone
        if q is not None and not q.checked and q.taken and len(q.given) < q.wanted:
            q.given.append(q.taken.pop())
            self._show_tone()

    def _check_tone(self) -> None:
        q = self.tone
        if q is None or q.checked or len(q.given) < q.wanted:
            return
        q.checked = True
        w = q.word
        marks = q.marks()
        lay = self._page(max_width=WIDE)
        self._word_head(lay, w, audio=q.audio)
        lay.addSpacing(4)
        given = "&nbsp;&nbsp;&nbsp;".join(  # each tone given in its own colour, with its mark
            f"<span style='color:{TONE_COLOURS.get(tone, MUTED)}'><b>{tone}</b></span>"
            f"&nbsp;{tick(ok)}" for tone, ok in zip(q.given, marks))
        clip = hr.find(q.step.clip) if q.step.clip else None
        rows: list = [("Your tones", None, given)]
        drawn = self._clip_pitch(clip)
        if drawn:  # the pitch of the clip played; Another voice puts that voice's in its place
            self.tone_pitch = label(drawn, 12.5)
            rows.append(("Pitch", None, self.tone_pitch))
        box = self._marks_box(rows, None)
        for ch in self.store.tone_changes(w):
            box.layout().addWidget(label(html.escape(ch.note), 12.5))
        lay.addWidget(box)
        lay.addStretch(1)
        self.primary = self._next_tone
        buttons = []
        if clip is not None and hr.voices_of(clip):
            buttons.append(self._button("Another voice", self._another_voice))
        run = self.hear_run
        if run is not None:
            run_right = run.right + all(marks)
            self._top("Tones", f"{len(run.asked)} of {hr.RUN}  ·  {run_right} right", progress=len(run.asked) / hr.RUN)
        last = run is not None and run.next(self.store) is None
        buttons.append(self._button("Back to the tones  ⏎" if last else "Next  ⏎", self._next_tone, primary=True))
        self._set_footer(buttons)
        if not self.quiet:
            self.speech.play(*q.audio)

    def _another_voice(self) -> None:
        """Play the word of a question on hearing in its next other voice."""
        q = self.tone
        clip = hr.find(q.step.clip) if q is not None and q.checked and q.step.clip else None
        others = hr.voices_of(clip) if clip else []
        if others:
            self.voice_turn = (self.voice_turn + 1) % len(others)
            self.audio_refs = [("file", str(others[self.voice_turn].path))]
            if self.tone_pitch is not None:
                self.tone_pitch.setText(self._clip_pitch(others[self.voice_turn]))
            self.speech.play(*self.audio_refs[0])

    def _next_tone(self) -> None:
        q = self.tone
        if q is None or not q.checked:
            return
        typed, right = "".join(map(str, q.given)), all(q.marks())
        if self.hear_run is not None:
            step = q.step
            self.store.record_tone(step.ref, self.store.study_day(), "hear", None, typed, right,
                                   voice=Path(step.clip).parent.name if step.clip else None,
                                   choices="".join(map(str, step.tones)) or None)
            self.hear_run.right += right
            self._next_hearing()
            return
        self.session.answer_tone(typed, right)
        self.render()

    def _pick_key(self, n: int) -> None:
        """A number key: on a tone question, a tone; on a question of the course, an answer; on a
        group's result page, accept the nth word's meaning; in a test of similar words, put the nth
        word in the first empty gap."""
        if self.page == "course-hear":
            self._course_key(n)
            return
        if n == 0:
            return
        if self.tone is not None:
            self._tone_key(n)
            return
        if self.results is not None and len(self.results) > 1:
            if n <= len(self.results):
                self.accept_meaning(self.results[n - 1])
            return
        if (self.page != "lesson" or self.direction != "similar" or self.gaps_checked or self.gaps_written
                or n > len(self.choices)):
            return
        empty = next((i for i, g in enumerate(self.gaps) if g.picked is None), None)
        if empty is not None:
            self._pick(empty, self.choices[n - 1].id)

    def _enter_on_gaps(self) -> None:
        """Enter checks once every gap is filled (the Check button checks regardless); in a test
        written on the pad, as in a writing test (_check_by_hand)."""
        if self.gaps_written or all(g.picked for g in self.gaps):
            self._check_by_hand()

    def _gaps_score(self) -> float:
        return sum(g.right for g in self.gaps) / len(self.gaps) if self.gaps else 0.0

    def _check_gaps(self) -> None:
        self.gaps_checked = True
        self.gap_ms = int((time.monotonic() - self.shown_at) * 1000)
        if self.gaps_written and self.pad is not None:
            self._judge_gaps()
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
            row.addWidget(label("✓" if gap.right else "✗", 16, INK, bold=True, wrap=False),
                          0, Qt.AlignVCenter)
            row.addWidget(label(zh, 20, family=self.hanzi_font), 1)
            row.addWidget(self._audio_button(*clips[-1], shortcut=False), 0, Qt.AlignVCenter)
            bl.addLayout(row)
            bl.addWidget(label(pin, 11))
            bl.addWidget(label(html.escape(gap.example.en), 11.5, MUTED))
            if not gap.right and gap.drawing is not None:  # written: what it reads as, or else its score
                d = gap.drawing
                name, answer = (("Read as", f"<span style='font-family:\"{self.hanzi_font}\"'>{html.escape(gap.read_as)}</span>")
                                if gap.read_as else
                                ("Writing", f"{score_mark(d.score, True)}&nbsp;{math.floor(100 * d.score + 1e-9)}%"))
                bl.addWidget(label(f"<span style='color:{MUTED}'>{name}</span>&nbsp;&nbsp;{answer}", 11.5))
            elif not gap.right:
                picked = self.store.word(gap.picked) if gap.picked else None
                answer = (f"<span style='font-family:\"{self.hanzi_font}\"'>{html.escape(picked.hanzi)}</span> "
                          f"{pinyin_html(picked.pinyin)}" if picked else "—")
                bl.addWidget(label(f"<span style='color:{MUTED}'>Your answer</span>&nbsp;&nbsp;"
                                   f"{answer}", 11.5))
            lay.addWidget(box)
        lay.addSpacing(4)
        lay.addWidget(label(f"<span style='color:{MUTED}'>Score</span>&nbsp;&nbsp;"
                            f"<b>{score_mark(score)}&nbsp;{math.floor(100 * score + 1e-9)}%</b>", 12.5))
        if outcome.passed:
            nxt = f"Next comparison: {when(outcome.next_test, self.session.day)}"
        else:
            nxt = AGAIN if outcome.returns else NOT_AGAIN
        lay.addWidget(label(nxt, 10.5, INK if outcome.passed else MUTED))
        lay.addSpacing(8)
        if group.kind == "shape":
            lay.addWidget(t.section(f"{shapes_name(group).capitalize()}: {' '.join(c.hanzi for c in self.choices)}"))
            lay.addWidget(self._shapes_box(self.choices, group.uses))
        else:
            lay.addWidget(t.section(f"Similar words: {group.shared}"))
            lay.addWidget(self._uses_box(group, [w.id for w in self.choices]))
        lay.addStretch(1)
        self.audio_refs = clips
        if not self.quiet and self.settings.play_answers:
            self.speech.play_all(clips)
        self.primary = self._next_gaps
        self._set_footer([self._button("Next  ⏎", self._next_gaps, primary=True)])

    def _next_gaps(self) -> None:
        if not self.gaps_checked:
            return
        picks = " ".join(self.store.word(g.picked).hanzi if g.picked else g.read_as or "—" for g in self.gaps)
        score = self._gaps_score()
        self.session.answer_group([Attempt(score, meaning=picks, meaning_ok=right(score), duration_ms=self.gap_ms,
                                           direction="similar")])
        self.render()

    # ------------------------------------------------------------ sentence
    def render_sentence(self, step: Step) -> None:
        """A sentence made of words you have met. With meanings tested it asks for its English, in
        one box (since 2026-12-04; until then a sentence was only shown, so nothing recorded
        whether it was understood); Enter or Check marks it and shows the sentence in full
        (_show_sentence). With meanings not tested, Enter shows it."""
        sent = self.store._sentence(step.ref)
        done = self.store.sentences_done(self.session.day)
        self._top("Sentence", f"{done + 1} of {self.settings.sentences_per_day}")
        self.speech.request("sentence", sent.id, urgent=True)
        if self.settings.test_meaning and self._marking():
            self.marker.prepare(sent.zh, sent.en)
        self.sentence, self.sentence_try, self.sentence_box = sent, None, None
        lay = self._page()
        lay.addStretch(2)
        lay.addWidget(label(html.escape(sent.zh), 32, family=self.hanzi_font, align=Qt.AlignCenter,
                            selectable=True))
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
        self._set_footer([self._button(CHECK, self._check_sentence, primary=True)])
        self.sentence_box.setFocus()

    def _marking(self) -> bool:
        """Whether the English typed for a sentence goes to the grading process (translation.py)."""
        return self.marker is not None and self.marker.available()

    def _check_sentence(self) -> None:
        """Enter or Check on a sentence's test: send the English typed to be graded (translation.py),
        and show the sentence in full while the grade is to come; an empty box is wrong. Without the
        grading process the word check grades it at once. Not within TEST_PAUSE of the page
        appearing, so that a second press of Enter meant for the page before cannot answer it empty."""
        if (self.sentence is None or self.sentence_try is not None or self.sentence_box is None
                or time.monotonic() - self.shown_at < TEST_PAUSE):
            return
        typed = self.sentence_box.text().strip()
        if typed and self._marking():
            self.sentence_try = SentenceTry(typed, 0.0, asked=self.marker.ask(self.sentence.zh, self.sentence.en, typed))
        else:
            grade = translation.word_grade(self.sentence.en, typed)
            self.sentence_try = SentenceTry(typed, grade.mark, score=grade.score, grader=grade.grader)
        self._show_sentence()

    def _sentence_graded(self, n: int, grade: translation.Grade) -> None:
        """A grade come in from the grading process: shown, if it is for the English typed for the
        sentence on the page."""
        st = self.sentence_try
        if st is None or st.asked != n or self.sentence is None:
            return
        st.asked, st.mark, st.score, st.grader = None, grade.mark, grade.score, grade.grader
        self._show_sentence(play=False)

    def _sentence_credit(self) -> list[str]:
        """The sentence's words that its English, typed right, counts for: those whose meaning the
        answer has in it (meaning.shows). None for an answer not right."""
        sent, st = self.sentence, self.sentence_try
        if sent is None or st is None or st.mark < 1:
            return []
        ids = [word_id for _text, word_id, _reading, _gloss in sent.tokens if word_id]
        return [wid for wid in dict.fromkeys(ids) if mn.shows(self.store.word(wid).answers(), st.typed)]

    def _show_sentence(self, play: bool = True) -> None:
        """The sentence in full: its pinyin, its English and its words. After its test, the English
        typed with its mark above them, a tick by each word the answer counts for
        (Session.finish_sentence), and Accept my answer (A) for an answer not marked right, since a
        sentence can be put into English in many ways. The mark has the answer's score as a
        percentage (translation.py; their request of 2026-12-15), which accepting the answer leaves
        as it was. Until the grade comes in, the mark is ⋯ and Next waits."""
        sent, st = self.sentence, self.sentence_try
        if sent is None:
            return
        self.revealed = True
        lay = self._page()
        lay.addSpacing(8)
        lay.addWidget(label(html.escape(sent.zh), 30, family=self.hanzi_font, align=Qt.AlignCenter,
                            selectable=True))
        lay.addWidget(label(pinyin_html(sent.pinyin), 15, align=Qt.AlignCenter))
        lay.addWidget(label(html.escape(sent.en), 14, MUTED, align=Qt.AlignCenter))  # serif until 5 December 2026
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
            cells = [label(html.escape(text), 18, family=self.hanzi_font, wrap=False),
                     label(pinyin_html(reading), 12, wrap=False), label(html.escape(meaning), 11.5, MUTED)]
            if word_id in credit:
                cells.append(label(self._meaning_mark(1.0), 12, wrap=False))
            for column, cell in enumerate(t.on_baseline(cells)):
                grid.addWidget(cell, r, column)
            r += 1
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)
        lay.addStretch(1)
        buttons = []
        if st is not None and st.typed and st.asked is None and st.mark < 1:
            buttons.append(self._button("Accept my answer  ·  A", self._accept_sentence))
        buttons.append(self._button("Next  ⏎", self._next_sentence, primary=True))
        buttons[-1].setEnabled(not self._grading())
        self.primary = self._next_sentence
        self._set_footer(buttons)
        if play:
            self._autoplay("play_sentences", "sentence", sent.id)

    def _accept_sentence(self) -> None:
        """Count the English typed for the sentence as right (the A key)."""
        st = self.sentence_try
        if self.sentence is None or st is None or not st.typed or st.asked is not None or st.mark >= 1:
            return
        st.mark, st.accepted = 1.0, True
        self._show_sentence(play=False)

    def _next_sentence(self) -> None:
        st = self.sentence_try
        if st is None:
            self.session.finish_sentence()
        elif st.asked is not None:  # its grade is still to come
            return
        else:
            self.session.finish_sentence(st.typed, st.mark, st.accepted, tuple(self._sentence_credit()),
                                         st.score, st.grader)
        self.sentence, self.sentence_try = None, None
        self.render()

    # ------------------------------------------------------------ poem
    def render_poem(self, step: Step) -> None:
        poem = self.store._poem(step.ref)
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

        def reveal():
            self.revealed = True
            lay2 = self._page(margins=(44, 32, 44, 28))
            lay2.addWidget(label(html.escape(poem.title), 26, family=self.hanzi_font, align=Qt.AlignCenter))
            lay2.addWidget(label(pinyin_html(poem.title_pinyin), 12, align=Qt.AlignCenter))
            lay2.addWidget(label(f"<i>{html.escape(poem.title_en)}</i>  ·  {html.escape(poem.author)}, "
                                 f"{html.escape(poem.dynasty)}", 10.5, MUTED, align=Qt.AlignCenter))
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
                    cell = label(f"<span style='font-family:\"{self.hanzi_font}\";font-size:15pt'>"
                                 f"{html.escape(c)}</span>&nbsp; {pinyin_html(p)}&nbsp; "
                                 f"<span style='color:{MUTED}'>{html.escape(m.split(';')[0])}</span>", 10.5)
                    grid.addWidget(cell, i // cols, i % cols)
                bl.addLayout(grid)
                lay2.addWidget(box)
            lay2.addSpacing(4)
            lay2.addWidget(label(html.escape(poem.note), 10.5, MUTED, align=Qt.AlignCenter))
            lay2.addStretch(1)
            self.primary = next_
            self._set_footer([self._button("Next  ⏎", next_, primary=True)])
            self._autoplay("play_sentences", "poem", poem.id)

        def next_():
            self.session.finish_poem()
            self.render()

        self.primary = reveal
        self._set_footer([self._button("Show pinyin and translation  ⏎", reveal, primary=True)])

    # ------------------------------------------------------------ word list
    def show_word_list(self) -> None:
        """The word list, from the home and done pages and from a page of a round that can be
        drawn again afterwards (_round_redraw)."""
        if self.page in ("home", "done"):
            self.list_scroll, self.list_search = 0, ""
            self.render_word_list(back=self.page)
        elif (redraw := self._round_redraw()) is not None:
            self.list_scroll, self.list_search = 0, ""
            self.round_page = (redraw, self.title.text(), self.count.text(), self.progress.value())
            self.speech.stop()
            self.render_word_list(back="round")

    def _round_redraw(self):
        """What draws the round's page again after a look at the word list, or None where the list
        can't be opened: on a test not yet answered, which the list would answer, and on a page
        that would not come back as it stands (a comparison's result, the copy page, the course)."""
        if self.page != "lesson" or self.session is None or self.copying:
            return None
        if self.results is not None:
            return self._render_result
        kind = self.session.current().kind
        if kind == "sentence":
            if self.revealed:
                return lambda: self._show_sentence(play=False)
            return None if self.settings.test_meaning else self.render
        return self.render if kind in ("intro", "similar", "explain", "sound", "poem") else None

    def _back_to_round(self) -> None:
        """Back from the word list to the page of the round it was opened from."""
        redraw, title, count, progress = self.round_page
        self.page = "lesson"
        self.title.setText(title)
        self.count.setText(count)
        self.progress.setValue(progress)
        redraw()

    def render_word_list(self, back: str | None = None) -> None:
        """Every word begun so far, with its reading and writing scores, and its speaking score
        when speaking tests can be given, along each row and then down; a row opens the word's
        page, and the play button after its pinyin says the word (since their request of
        2026-12-15). Writing and speaking have no score until the word has been passed by reading.

        Above the words (since 2026-12-04; until then the list came in one order, with no way to
        find a word in it): a search box, which keeps the words whose characters, pinyin (with or
        without tones) or meanings have what is typed, and the order, the most recently begun first
        (Newest) or the lowest score first (Lowest score: the lowest of a word's scores that
        count). Enter in the search box opens the first word found."""
        if back:
            self.list_back = back
        self.page = "words"
        self.audio_refs = []
        self._hide_pad()
        self._top("Word list", "", progress=None if self.list_back == "round" else 0)
        lay = self._page(margins=(26, 20, 26, 20), max_width=WIDE)
        lay.setSpacing(2)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        search = QLineEdit(self.list_search)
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
        lay.addSpacing(8)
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
        typed = QTimer(search)  # the list is drawn again a moment after the last key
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
            if self.focusWidget() is search and search.text().strip():
                typed.stop()
                self._fill_word_list()
                if self.list_found:
                    self.render_word(self.list_found[0])
            else:
                go_back()

        self.primary = enter
        self._set_footer([self._button("Back  ⏎", go_back, primary=True)])
        self._fill_word_list()
        if self.list_scroll:
            scroll = self.list_scroll
            QTimer.singleShot(50, lambda: self.scroll.verticalScrollBar().setValue(scroll))

    def _list_words(self) -> list[Memory]:
        """The word list's words: those the search keeps (all with nothing typed), in its order."""
        day = self.store.study_day()
        mems = self.store.all_memory()
        query = self.list_search.strip().lower()
        if query:
            def has(m) -> bool:
                w = self.store.word(m.word_id)
                numbered = py.to_numbered(w.pinyin).lower()
                plain = re.sub(r"[\d\s']", "", numbered)
                texts = [w.hanzi, w.pinyin.lower(), numbered.replace(" ", ""), plain, *(x.lower() for x in w.meanings + w.added)]
                return any(query.replace(" ", "") in text.replace(" ", "") for text in texts)

            mems = [m for m in mems if has(m)]
        if self.list_order == "score":
            written = {m.word_id: m for m in self.store.all_memory("write")}
            spoken = {m.word_id: m for m in self.store.all_memory("speak")} if self.speaking_possible() else {}

            def lowest(m) -> float:
                """The lowest of the word's scores shown as bars; 0 for a word not yet passed by reading."""
                scores = [m.score(day) if m.learned else 0.0]
                if self.store.writing_counts(m) and m.word_id in written and written[m.word_id].learned:
                    scores.append(written[m.word_id].score(day))
                if m.word_id in spoken and self.store.speaking_counts(m) and spoken[m.word_id].learned:
                    scores.append(spoken[m.word_id].score(day))
                return min(scores)

            return sorted(mems, key=lowest)
        # newest first: by the day begun, and within a day the last begun first
        return sorted(reversed(mems), key=lambda m: m.introduced_on, reverse=True)

    def _fill_word_list(self) -> None:
        """Draw the word list's rows (render_word_list) for the search and order as they stand."""
        if self.page != "words" or self.list_holder is None:
            return
        try:
            while self.list_holder.count():
                item = self.list_holder.takeAt(0)
                if item.widget():
                    item.widget().hide()
                    item.widget().deleteLater()
        except RuntimeError:  # the page went while a key was waiting to be searched for
            return
        day = self.store.study_day()
        written = {m.word_id: m for m in self.store.all_memory("write")}
        speaks = self.speaking_possible()
        spoken = {m.word_id: m for m in self.store.all_memory("speak")} if speaks else {}
        mems = self._list_words()
        self.list_found = [m.word_id for m in mems]
        total = self.store.known_count()
        self.count.setText(plural(total, "word") if len(mems) == total else f"{len(mems)} of {plural(total, 'word')}")
        widths = (84, 104, t.PLAY, None, 60, 64, 60, 64) + ((60, 64) if speaks else ())

        def heading() -> QWidget:
            """The column names, over each column of words."""
            head = QWidget()
            hl = QHBoxLayout(head)
            hl.setContentsMargins(12, 0, 12, 4)
            hl.setSpacing(14)
            for width, name in zip(widths, ("", "", "", "", "Reading", "", "Writing", "", "Speaking", "")):
                lab = label(name.upper(), 8.5, MUTED, bold=True, wrap=False)
                if width:
                    lab.setFixedWidth(width)
                hl.addWidget(lab, 0 if width else 1)
            return head

        def meter(mem, direction: str) -> tuple[QWidget, str]:
            """The score's range as a bar, and as text."""
            holder = QWidget()
            hl = QVBoxLayout(holder)
            hl.setContentsMargins(0, 8, 0, 0)  # level with the first line of text
            low, high = self.store.score_range(mem, direction, day)
            hl.addWidget(t.RangeMeter(low, mem.score(day), high, THRESHOLD))
            hl.addStretch(1)
            return holder, range_text(low, high)

        def blank() -> QWidget:
            return QWidget()

        def play(word_id: str) -> QPushButton:
            """A small round button that says the word; a click elsewhere on the row opens the word's page."""
            b = QPushButton("▶")
            b.setObjectName("play")
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.setFont(t.font(7.5))
            b.clicked.connect(lambda _checked=False: self.speech.play("word", word_id))
            return b

        rows = []
        for m in mems:
            w = self.store.word(m.word_id)
            gloss = "; ".join(w.meanings[:2])
            read_bar, read_text = meter(m, "read") if m.learned else (blank(), "new")
            if not self.store.writing_counts(m):
                write_bar, written_text = blank(), "—"
            elif written[m.word_id].learned:
                write_bar, written_text = meter(written[m.word_id], "write")
            else:
                write_bar, written_text = blank(), "new"
            cells = [
                label(hanzi_html(w.hanzi, w.pinyin), 20, family=self.hanzi_font, wrap=False),
                label(pinyin_html(w.pinyin), 12, wrap=False),
                play(m.word_id),
                label(html.escape(gloss), 11, MUTED),
                read_bar,
                label(read_text, 10.5, wrap=False),
                write_bar,
                label(written_text, 10.5, wrap=False),
            ]
            if speaks:
                if not self.store.speaking_counts(m):
                    cells += [blank(), label("—", 10.5, wrap=False)]
                elif spoken[m.word_id].learned:
                    bar, text = meter(spoken[m.word_id], "speak")
                    cells += [bar, label(text, 10.5, wrap=False)]
                else:
                    cells += [blank(), label("new", 10.5, wrap=False)]
            for cell in cells[:2] + cells[3:]:  # the play button takes its own clicks
                cell.setAttribute(Qt.WA_TransparentForMouseEvents)
            cells = t.on_baseline(cells)  # the characters' baseline: they hung below the rest until 5 December 2026
            row = ClickRow()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 6, 12, 6)
            rl.setSpacing(14)
            for i, (width, cell) in enumerate(zip(widths, cells)):
                if i != 2:
                    cell.setAttribute(Qt.WA_TransparentForMouseEvents)
                if width:
                    cell.setFixedWidth(width)
                rl.addWidget(cell, 0 if width else 1, Qt.AlignTop)
            row.clicked.connect(lambda wid=m.word_id: self.render_word(wid))
            rows.append(row)
        if rows:
            self.list_holder.addWidget(t.Columns(rows, min_width=620 + t.PLAY + 14 + 152 * speaks, most=2, spacing=(28, 2),
                                                 head=heading))

    def _find_in_list(self) -> None:
        """Ctrl+F on the word list: the cursor goes to its search box."""
        if self.page == "words" and self.list_search_box is not None:
            try:
                self.list_search_box.setFocus()
                self.list_search_box.selectAll()
            except RuntimeError:
                self.list_search_box = None

    def render_word(self, word_id: str, back=None) -> None:
        """The word's page, from the word list or (`back`) another list to go back to."""
        if back is None:
            self.list_scroll = self.scroll.verticalScrollBar().value()
        back = back or self.render_word_list
        self.page = "word"
        w = self.store.word(word_id)
        self._top("Word list", plural(self.store.known_count(), "word"), progress=None if self.list_back == "round" else 0)
        lay = self._page(max_width=WIDE)
        self._word_details(lay, w, show_example=True)
        lay.addStretch(1)
        self._hide_pad()
        self.primary = back
        self._set_footer([self._button("Back to the list  ⏎", back, primary=True)])


    # ------------------------------------------------------------ the sounds list
    def show_sounds(self) -> None:
        if back := self._pronunciation_from():
            self.render_sounds_list(back=back)

    def _sound_record(self) -> dict:
        """How each sound and tone fared in what was said in the last snd.DAYS days."""
        return snd.tally(microphone.SPEECH_LOG, self.store.study_day() - timedelta(days=snd.DAYS - 1))

    @staticmethod
    def _record_html(entry) -> str:
        """A sound's record: how often it was heard right of how often it was said."""
        if entry is None or not entry.tries:
            return f"<span style='color:{MUTED}'>—</span>"
        return f"<b>{entry.right} of {entry.tries}</b>"

    @staticmethod
    def _heard_as(kind: str, entry, most: int = 2) -> str:
        """What a sound was heard as in place of itself, the most often first: "x ×6"."""
        if entry is None:
            return ""
        notes = snd.notes()

        def name(label: str) -> str:
            if kind == "tone":
                return f"<span style='color:{TONE_COLOURS.get(int(label), MUTED)}'>{TONE_NAMES.get(int(label), label)}</span>"
            other = notes.sound(kind, label)
            return html.escape(other.name if other else label)

        return "&nbsp;&nbsp; ".join(f"{name(label)}&nbsp;<span style='color:{MUTED}'>×{n}</span>"
                                    for label, n in entry.heard.most_common(most))

    def render_sounds_list(self, back: str | None = None) -> None:
        """Every tone, tone change, initial and final: how often each was heard right of how often
        it was said in the last snd.DAYS days, and what it was heard as. A row opens the page of
        the sound, where it is explained and can be said."""
        if back:
            self.sounds_back = back
        self.page = "sounds"
        self.sound_list = self.render_sounds_list
        self.audio_refs = []
        self._hide_pad()
        self._stop_listening()
        self.speech.stop()
        self.drill, self.drill_answer, self.drill_lay, self.drill_meter, self.drill_focus = None, None, None, None, None
        notes, record = snd.notes(), self._sound_record()
        self._top("Pronunciation  ·  Sounds", f"last {snd.DAYS} days", progress=0)
        lay = self._page(margins=(26, 20, 26, 20), max_width=WIDE)
        lay.setSpacing(2)
        self._pronunciation_tabs(lay, "sounds", self.sounds_back)
        widths = (190, 76, None)

        def row(name: str, said: str, heard: str, open_) -> ClickRow:
            cells = [label(name, 15, bold=True, wrap=False), label(said, 11, wrap=False), label(heard, 11, wrap=False)]
            r = ClickRow()
            rl = QHBoxLayout(r)
            rl.setContentsMargins(12, 6, 12, 6)
            rl.setSpacing(14)
            # a tone change has no record: its name takes the whole row
            for width, cell in zip(widths if said else (None,), cells):
                cell.setAttribute(Qt.WA_TransparentForMouseEvents)
                if width:
                    cell.setFixedWidth(width)
                rl.addWidget(cell, 0 if width else 1, Qt.AlignVCenter)
            r.clicked.connect(open_)
            return r

        def heading() -> QWidget:
            head = QWidget()
            hl = QHBoxLayout(head)
            hl.setContentsMargins(12, 0, 12, 4)
            hl.setSpacing(14)
            for width, name in zip(widths, ("", "Heard right", "Heard as")):
                lab = label(name.upper(), 8.5, MUTED, bold=True, wrap=False)
                if width:
                    lab.setFixedWidth(width)
                hl.addWidget(lab, 0 if width else 1)
            return head

        for kind, title in (("tone", "Tones"), ("initial", "Initials"), ("final", "Finals")):
            rows = []
            for which in snd.ORDER[kind]:
                sound, entry = notes.sound(kind, which), record.get((kind, which))
                name = html.escape(sound.name)
                if kind == "tone":
                    name = f"<span style='color:{TONE_COLOURS[int(which)]}'>{name}</span>"
                rows.append(row(name, self._record_html(entry), self._heard_as(kind, entry),
                                lambda kind=kind, which=which: self.render_sound(kind, which)))
            lay.addSpacing(10)
            lay.addWidget(t.section(title))
            lay.addWidget(t.Columns(rows, min_width=430, most=3, spacing=(28, 2), head=heading))
            if kind == "tone":  # the tones that words change
                changes = [row(html.escape(tones.RULES[rule][0]), "", "", lambda rule=rule: self.render_tone_rule(rule))
                           for rule in tones.RULES]
                lay.addSpacing(10)
                lay.addWidget(t.section("Tone changes"))
                lay.addWidget(t.Columns(changes, min_width=430, most=3, spacing=(28, 2)))
        lay.addStretch(1)

        def go_back():
            self.render_done() if self.sounds_back == "done" else self.render_home()

        self.primary = go_back
        self._set_footer([self._button("Back  ⏎", go_back, primary=True)])

    def _sound_examples(self, kind: str, which: str, most: int = 6) -> list[Word]:
        """Words to hear and say a sound or tone in: the learned words that have it, the shortest
        first, and if they are fewer than `most`, the first words of the course that do."""
        learned = [self.store.word(m.word_id) for m in self.store.all_memory() if m.learned]
        out = sorted((w for w in learned if snd.has(w.pinyin, kind, which) and self.store.speakable(w.id)),
                     key=lambda w: len(w.hanzi))[:most]
        if len(out) < most:
            if (kind, which) not in self._course_examples:
                known = {w.id for w in learned}
                found = []
                for wid, pinyin in self.store.db.execute(
                        "SELECT id, pinyin FROM c.words WHERE source='hsk' AND length(hanzi) <= 2 ORDER BY ord LIMIT 4000"):
                    if wid not in known and snd.has(pinyin, kind, which):
                        found.append(wid)
                        if len(found) == most:
                            break
                self._course_examples[(kind, which)] = found
            out += [self.store.word(wid) for wid in self._course_examples[(kind, which)][: most - len(out)]]
        return out

    def _example_rows(self, lay: QVBoxLayout, words: list[Word]) -> None:
        """Each word with its pinyin and meaning, a button to hear it and, if spoken words can be
        judged, one to say it."""
        can_say = self.speaking_possible()
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        for i, w in enumerate(words):
            cells = t.on_baseline([label(hanzi_html(w.hanzi, w.pinyin), 24, family=self.hanzi_font, wrap=False),
                                   label(pinyin_html(w.pinyin), 14, wrap=False),
                                   label(html.escape("; ".join(w.meanings[:2])), 12, MUTED)])
            for column, cell in enumerate(cells):
                grid.addWidget(cell, i, column)
            grid.addWidget(self._audio_button("word", w.id, shortcut=False), i, 3)
            if can_say and self.store.speakable(w.id):
                say = QPushButton("Say it")
                say.setObjectName("pill")
                say.setFocusPolicy(Qt.NoFocus)
                say.setCursor(Qt.PointingHandCursor)
                say.setFont(t.font(9.5, bold=True))
                say.clicked.connect(lambda _=False, w=w: self._drill_word(w))
                grid.addWidget(say, i, 4)
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)

    def _drill_word(self, w: Word) -> None:
        """Say this word of a sound's page: it is the one listened for from now on."""
        self.drill = w
        self._drill_start()

    def _drill_holder(self, lay: QVBoxLayout, words: list[Word]) -> list[QPushButton]:
        """On a sound's page, the place where what is heard of a word said shows, and the button
        that listens for the page's first word (Backspace), if spoken words can be judged."""
        self.drill, self.drill_answer, self.drill_on, self.drill_lay, self.drill_meter = None, None, False, None, None
        words = [w for w in words if self.store.speakable(w.id)]
        if not words or not self.speaking_possible():
            return []
        self.drill = words[0]
        holder = QWidget()
        self.drill_lay = QVBoxLayout(holder)
        self.drill_lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(holder)
        return [self._button("Say it  ·  ⌫", self._drill_start)]

    def render_sound(self, kind: str, which: str) -> None:
        """A tone's, an initial's or a final's own page: how it is said, how it has fared when you
        said it, words to hear it and say it in (what is heard of a word said shows on the page and
        is recorded as no try), and the sounds it is often taken for, with how they differ."""
        notes = snd.notes()
        sound = notes.sound(kind, which)
        if sound is None:
            return
        self.page = "sound"
        self._hide_pad()
        self._stop_listening()
        self.speech.stop()
        self.drill_focus = (kind, which)
        entry = self._sound_record().get((kind, which))
        self._top("Sounds", {"tone": "tone", "initial": "initial", "final": "final"}[kind], progress=0)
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
            listen = QPushButton("▶   " + TONE_EXAMPLES[which][1])
            listen.setObjectName("pill")
            listen.setFocusPolicy(Qt.NoFocus)
            listen.setCursor(Qt.PointingHandCursor)
            listen.setFont(t.font(9.5, bold=True))
            listen.clicked.connect(lambda: self.speech.play("tone", which))
            head.addWidget(listen, 0, Qt.AlignVCenter)
        else:
            head.addWidget(label(html.escape(sound.name), 34, bold=True, wrap=False), 0, Qt.AlignVCenter)
        head.addStretch(1)
        if entry is not None and entry.tries:
            heard = self._heard_as(kind, entry, most=3)
            said = f"<span style='color:{MUTED}'>Heard right</span>&nbsp;&nbsp;{self._record_html(entry)}"
            if heard:
                said += f"&nbsp;&nbsp;&nbsp;&nbsp;<span style='color:{MUTED}'>Heard as</span>&nbsp;&nbsp;{heard}"
            head.addWidget(label(said, 12, wrap=False), 0, Qt.AlignVCenter)
        lay.addLayout(head)
        lay.addWidget(label(html.escape(sound.made), 13))
        words = self._sound_examples(kind, which)
        say = self._drill_holder(lay, words)
        if words:
            lay.addSpacing(8)
            lay.addWidget(t.section("Words with it"))
            self._example_rows(lay, words)
            self.audio_refs = [("word", words[0].id)]
        others = notes.taken_for(kind, which)
        if others:
            lay.addSpacing(10)
            lay.addWidget(t.section("Often taken for"))
            # the names' column as wide as the widest: at 190 px it left about 200 px between a sound
            # such as j and how the two differ (until 5 December 2026)
            wide = max(QFontMetrics(t.font(15, bold=True)).horizontalAdvance(o.name) for o, _ in others) + 8
            for other, differ in others:
                r = ClickRow()
                rl = QHBoxLayout(r)
                rl.setContentsMargins(12, 6, 12, 6)
                rl.setSpacing(18)
                name = html.escape(other.name)
                if kind == "tone":
                    name = f"<span style='color:{TONE_COLOURS[int(other.label)]}'>{name}</span>"
                cells = [label(name, 15, bold=True, wrap=False), label(html.escape(differ), 12.5)]
                cells[0].setFixedWidth(wide)
                for cell in cells:
                    cell.setAttribute(Qt.WA_TransparentForMouseEvents)
                rl.addWidget(cells[0], 0, Qt.AlignTop)
                rl.addWidget(cells[1], 1)
                r.clicked.connect(lambda kind=kind, other=other.label: self.render_sound(kind, other))
                lay.addWidget(r)
        lay.addStretch(1)
        self.primary = self.sound_list
        self._set_footer(say + [self._button("Back to the list  ⏎", self.sound_list, primary=True)])

    def render_tone_rule(self, rule: str) -> None:
        """A tone change's own page: the rule, and the learned words it applies to, to hear and say."""
        title, text = tones.RULES[rule]
        self.page = "sound"
        self._hide_pad()
        self._stop_listening()
        self.speech.stop()
        self.drill_focus = None
        self._top("Sounds", "tone change", progress=0)
        lay = self._page(max_width=NARROW)
        lay.addWidget(label(html.escape(title), 26, bold=True))
        lay.addWidget(label(tones.rule_html(text), 13))
        learned = [self.store.word(m.word_id) for m in self.store.all_memory() if m.learned]
        words = [w for w in learned if any(ch.rule == rule for ch in self.store.tone_changes(w))][:8]
        say = self._drill_holder(lay, words)
        if words:
            lay.addSpacing(8)
            lay.addWidget(t.section("In your words"))
            self._example_rows(lay, words)
            self.audio_refs = [("word", words[0].id)]
        lay.addStretch(1)
        self.primary = self.sound_list
        self._set_footer(say + [self._button("Back to the list  ⏎", self.sound_list, primary=True)])

    def _focus_row(self, r: Answer) -> tuple[str, None, str] | None:
        """For a word said on a sound's page: how the page's own sound or tone fared in it."""
        if self.drill_focus is None or r.said is None:
            return None
        kind, which = self.drill_focus
        mark = self._sound_mark(r, kind, which)
        return None if mark is None else ("This tone" if kind == "tone" else "This sound", None, mark)

    def _sound_mark(self, r: Answer, kind: str, which: str) -> str | None:
        """How a sound or tone fared in a word said (HTML): a tick, or a cross and what was heard
        instead, and how likely the judge found it; None if the word hasn't it."""
        if r.said is None:
            return None
        own = ph.word_sounds(r.word.pinyin) or []
        notes = snd.notes()
        for sounds, said in zip(own, r.said.syllables):
            if kind == "initial" and sounds.initial == which:
                ok, sure, heard = said.initial_ok, said.initial_p, said.initial
            elif kind == "final" and which in sounds.finals:
                ok, sure, heard = said.final_ok, said.final_p, said.final
            elif kind == "tone" and str(sounds.tone) == which and said.final_ok:
                ok, sure, heard = said.tone_ok, said.tone_p, str(said.tone)
            else:
                continue
            percent = f"<span style='color:{MUTED}'>&nbsp;&nbsp;{math.floor(100 * (sure or 0))}%</span>"
            if ok:
                return f"{tick(True)}{percent}"
            other = notes.sound(kind, heard or "")
            name = html.escape(other.name if other else (heard or ""))
            return f"{tick(False)}&nbsp;&nbsp;heard as {name}{percent}"
        return None

    # ------------------------------------------------------------ tones page
    def show_tones_page(self) -> None:
        if back := self._pronunciation_from():
            self.render_tones_page(back=back)

    def render_tones_page(self, back: str | None = None, ran: str = "") -> None:
        """How the tones were heard in questions on words not begun (hearing.py) over the last
        hr.DAYS study days: each tone, how often a syllable said in it was given its tone and what
        was given in its place, a row opening the tone's page; each tone pair drawn as it is said,
        with how many questions on it were answered right, a pair playing a word of it when
        clicked; and the tone changes, each opening its rule's page. Practise (H) asks hr.RUN
        questions in a row on pairs drawn by their misses; Practise this pair, on the pair clicked.
        `ran`: how the run just ended went."""
        if back:
            self.hearing_back = back
            self.pair_picked = None
        self.page = "hearing"
        self.sound_list = self.render_tones_page
        self.tone, self.hear_run = None, None
        self.audio_refs = []
        self._hide_pad()
        self._stop_listening()
        self.speech.stop()
        self.drill, self.drill_answer, self.drill_lay, self.drill_meter, self.drill_focus = None, None, None, None, None
        pairs, by_tone = hr.tallies(self.store, self.store.study_day())
        self._top("Pronunciation  ·  Tones", "  ·  ".join(x for x in (ran, f"hearing, last {hr.DAYS} days") if x),
                  progress=0)
        lay = self._page(margins=(26, 20, 26, 20), max_width=WIDE)
        lay.setSpacing(2)
        self._pronunciation_tabs(lay, "hearing", self.hearing_back)
        notes = snd.notes()
        widths = (56, 150, 76, None)

        def heading() -> QWidget:
            head = QWidget()
            hl = QHBoxLayout(head)
            hl.setContentsMargins(12, 0, 12, 4)
            hl.setSpacing(14)
            for width, name in zip(widths, ("", "", "Heard right", "Heard as")):
                lab = label(name.upper(), 8.5, MUTED, bold=True, wrap=False)
                if width:
                    lab.setFixedWidth(width)
                hl.addWidget(lab, 0 if width else 1)
            return head

        rows = []
        for tone in (1, 2, 3, 4, 5):
            which = str(tone)
            if tone in TONE_SHAPES:
                line = t.ToneLine(tone, height=30)
            else:
                line = QWidget()
            name = notes.sound("tone", which).name
            cells = [line, label(f"<span style='color:{TONE_COLOURS[tone]}'>{html.escape(name)}</span>", 15,
                                 bold=True, wrap=False),
                     label(self._record_html(by_tone.get(tone)), 11, wrap=False),
                     label(self._heard_as("tone", by_tone.get(tone)), 11, wrap=False)]
            rows.append(self._list_row(cells, widths, lambda which=which: self.render_sound("tone", which)))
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
                # 112 wide where there is room, down to 84 in a narrow window (until 5 December 2026 the
                # grid took 112 a cell regardless, and ran off the page below about 1000 px wide)
                line = t.PairLine(a, b, height=40, wanted=112)
                line.setMinimumWidth(84)
                record = label(self._record_html(pairs.get((a, b))), 10.5, wrap=False, align=Qt.AlignCenter)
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

        changes = [self._list_row([label(html.escape(tones.RULES[rule][0]), 15, bold=True)], (None,),
                                  lambda rule=rule: self.render_tone_rule(rule)) for rule in tones.RULES]
        lay.addSpacing(14)
        lay.addWidget(t.section("Tone changes"))
        lay.addWidget(t.Columns(changes, min_width=430, most=3, spacing=(28, 2)))
        lay.addSpacing(14)
        self._centred(lay, self._link("Pinyin explainer  ·  F1", self.show_pinyin_help))
        lay.addStretch(1)
        self._tones_footer()

    def _contrast_row(self) -> t.Flow:
        """The first stage of questions on hearing (hearing.py): each contrast of two tones, with how
        many of its last hr.PASS_LAST syllables were heard right and a tick once it is passed; one
        not yet open is grey. A contrast asks hr.RUN questions on its two tones when clicked. They
        wrap onto a second row in a narrow window (until 5 December 2026 they ran off the page)."""
        record = hr.contrast_record(self.store)
        opened = hr.open_contrasts(record) or list(hr.CONTRASTS)
        row = t.Flow(8)
        for c in hr.CONTRASTS:
            heard = record.get(c, [])[-hr.PASS_LAST:]
            a, b = c
            if c in opened:
                name = (f"<span style='color:{TONE_COLOURS[a]}'>{TONE_NAMES[a]}</span> or "
                        f"<span style='color:{TONE_COLOURS[b]}'>{TONE_NAMES[b]}</span>")
                done = "&nbsp;✓" if hr.passed(record.get(c, [])) else ""
                tally = self._record_html(snd.Tally(tries=len(heard), right=sum(heard))) + done
            else:
                name = f"<span style='color:{MUTED}'>{TONE_NAMES[a]} or {TONE_NAMES[b]}</span>"
                tally = f"<span style='color:{MUTED}'>—</span>"
            cell = ClickRow()
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(12, 8, 12, 8)
            cl.setSpacing(2)
            for w in (label(name, 12, bold=True, wrap=False, align=Qt.AlignCenter),
                      label(tally, 10.5, wrap=False, align=Qt.AlignCenter)):
                w.setAttribute(Qt.WA_TransparentForMouseEvents)
                cl.addWidget(w)
            cell.clicked.connect(lambda c=c: self.practise_hearing(contrast=c))
            row.addWidget(cell)
        return row

    def _tones_footer(self) -> None:
        def go_back():
            self.render_done() if self.hearing_back == "done" else self.render_home()

        buttons = []
        if self.pair_picked:
            buttons.append(self._button("Practise this pair", lambda: self.practise_hearing(self.pair_picked)))
        buttons += [self._button("Practise  ·  H", self.practise_hearing),
                    self._button("Back  ⏎", go_back, primary=True)]
        self.primary = go_back
        self._set_footer(buttons)

    def _list_row(self, cells: list[QWidget], widths: tuple, open_) -> ClickRow:
        """A row of a list page: its cells at these widths (None: the rest), opening a page when clicked."""
        r = ClickRow()
        rl = QHBoxLayout(r)
        rl.setContentsMargins(12, 6, 12, 6)
        rl.setSpacing(14)
        for width, cell in zip(widths, cells):
            cell.setAttribute(Qt.WA_TransparentForMouseEvents)
            if width:
                cell.setFixedWidth(width)
            rl.addWidget(cell, 0 if width else 1, Qt.AlignVCenter)
        r.clicked.connect(open_)
        return r

    def _mark_pair(self) -> None:
        """Tint the pair last clicked."""
        for pair, cell in self.pair_cells.items():
            cell.setStyleSheet(f"QFrame#row {{ background: {t.TINT}; }}" if pair == self.pair_picked else "")

    def _play_pair(self, pair: tuple[int, int]) -> None:
        """Play a word of a tone pair and show it under the pairs; the pair is then the one
        Practise this pair asks about."""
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
        for cell in t.on_baseline([label(hanzi_html(w.hanzi, w.pinyin), 24, family=self.hanzi_font, wrap=False),
                                   label(pinyin_html(w.pinyin), 14, wrap=False),
                                   label(html.escape("; ".join(w.meanings[:2])), 12, MUTED)]):
            self.pair_word.addWidget(cell)
        self.pair_word.addWidget(self._audio_button(*audio))
        self.pair_word.addStretch(1)
        if not self.quiet:
            self.speech.play(*audio)

    def practise_hearing(self, pair: tuple[int, int] | None = None, contrast: tuple[int, int] | None = None) -> None:
        """From the tones page, ask hr.RUN questions on hearing in a row: on `pair` with all five
        tones offered, on the two tones of `contrast`, or as a lesson's questions are chosen
        (hearing.question). Each is recorded as a question in a lesson is."""
        if self.page != "hearing":
            return
        self.hear_run = HearingRun(pair, contrast)
        self._next_hearing()

    def _next_hearing(self) -> None:
        """The run's next question, or once it has asked hr.RUN (or no word is left), the tones page."""
        run = self.hear_run
        found = run.next(self.store)
        if found is None:
            self.render_tones_page(ran=f"{run.right} of {len(run.asked)} right just now" if run.asked else "")
            return
        clip, contrast = found
        run.asked.append(clip.word_id)
        self.page = "hearing-run"
        self.audio_refs = []
        self.speech.stop()
        self.render_tone_question(Step("tone", clip.word_id, direction="hear", clip=clip.file, tones=contrast or ()))

    # ------------------------------------------------------------ course (course.py)
    def show_course(self) -> None:
        if back := self._pronunciation_from():
            self.render_course(back=back)

    def _key_h(self) -> None:
        """H: on a course unit's page, its questions on hearing; on the tones page, practice."""
        if self.page == "unit":
            self.course_hearing()
        else:
            self.practise_hearing()

    @staticmethod
    def _course_record() -> dict:
        """How each sound and tone fared in everything said (sounds.tally), which the course's
        sound units and its check go by."""
        return snd.tally(microphone.SPEECH_LOG)

    def _unit_name_html(self, unit: crs.Unit, size_colour: bool = True) -> str:
        name = html.escape(unit.name)
        return f"<span style='color:{TONE_COLOURS[unit.tone]}'>{name}</span>" if unit.tone and size_colour else name

    @staticmethod
    def _stage_html(marks: list[bool], last: int, passed: bool) -> str:
        """A part of a unit: a tick once passed, else how many of its last answers were right."""
        if passed:
            return tick(True)
        tail = marks[-last:]
        if not tail:
            return f"<span style='color:{MUTED}'>—</span>"
        return f"<b>{sum(tail)}</b><span style='color:{MUTED}'> of {len(tail)}</span>"

    def render_course(self, back: str | None = None, ran: str = "") -> None:
        """The course's units: the tones one after another, the sounds failed, and the check of
        sounds not yet said; each with how its hearing and its saying stand. A unit opens its page
        when clicked; a tone unit not yet open is grey. Enter opens the first unit not yet passed."""
        if back:
            self.course_back = back
        self.page = "course"
        self.course_step = False
        self._hide_pad()
        self._stop_listening()
        self.speech.stop()
        self.audio_refs, self.course_run, self.course_ask, self.drill = [], None, None, None
        self.tone, self.hear_run = None, None
        record = self._course_record()
        units = crs.tone_units() + crs.sound_units(self.store, record)
        state = {u: crs.progress(self.store, u) for u in units}
        done = sum(p.passed for p in state.values())
        self._top("Pronunciation  ·  Course", ran or f"{done} of {plural(len(units), 'lesson')} passed",
                  progress=done / len(units))
        lay = self._page(margins=(26, 20, 26, 20), max_width=NARROW)
        lay.setSpacing(2)
        self._pronunciation_tabs(lay, "course", self.course_back)
        widths = (70, None, 90, 90, 24)

        def heading() -> QWidget:
            head = QWidget()
            hl = QHBoxLayout(head)
            hl.setContentsMargins(12, 0, 12, 4)
            hl.setSpacing(14)
            for width, text in zip(widths, ("", "", "HEARING", "SAYING", "")):
                cell = label(text, 8.5, MUTED, bold=True, wrap=False)
                if width:
                    cell.setFixedWidth(width)
                hl.addWidget(cell, 0 if width else 1)
            return head

        for title, group in (("Tones", units[: len(crs.TONES)]), ("Sounds", units[len(crs.TONES):])):
            if not group:
                continue
            lay.addSpacing(10)
            lay.addWidget(t.section(title))
            lay.addWidget(heading())
            for u in group:
                p, opened = state[u], crs.is_open(self.store, u)
                if u.tone in TONE_SHAPES:
                    shape = t.ToneLine(u.tone, height=26)
                else:
                    shape = label("", wrap=False)
                name = self._unit_name_html(u) if opened else f"<span style='color:{MUTED}'>{html.escape(u.name)}</span>"
                cells = [shape, label(name, 14, bold=True, wrap=False),
                         label(self._stage_html(p.heard, crs.HEAR_LAST, p.hearing_passed) if opened else "", 11, wrap=False),
                         label(self._stage_html(p.said, crs.SAY_LAST, p.saying_passed) if opened else "", 11, wrap=False),
                         label(tick(True) if p.passed else "", 13, wrap=False)]
                row = self._list_row(cells, widths, (lambda u=u: self.render_unit(u)) if opened else (lambda: None))
                if not opened:
                    row.setCursor(Qt.ArrowCursor)
                lay.addWidget(row)
        left = crs.untried(record)
        lay.addSpacing(10)
        lay.addWidget(t.section("Sounds not yet said"))
        if left:
            names = ", ".join(html.escape(u.name) for u in left[:12]) + (", …" if len(left) > 12 else "")
            cells = [label(f"<b>{len(left)}</b>", 14, wrap=False), label(names, 11.5, MUTED)]
            lay.addWidget(self._list_row(cells, (70, None), self.course_check))
        else:
            lay.addWidget(label(tick(True), 13))
        lay.addStretch(1)

        def go_back():
            self.render_done() if self.course_back == "done" else self.render_home()

        nxt = next((u for u in units if not state[u].passed and crs.is_open(self.store, u)), None)
        buttons = [self._button("Back", go_back)]
        if nxt is not None:
            self.primary = lambda: self.render_unit(nxt)
            buttons.append(self._button(f"{nxt.name}  ⏎", self.primary, primary=True))
        elif left and self.can_listen():
            self.primary = self.course_check
            buttons.append(self._button("Sounds not yet said  ⏎", self.course_check, primary=True))
        else:
            self.primary = go_back
            buttons[0] = self._button("Back  ⏎", go_back, primary=True)
        self._set_footer(buttons)

    def render_course_step(self) -> None:
        """The last page of the day's round: the page of the course's current lesson
        (Session.course_lesson), where one run of its questions on hearing, or of its words to
        say, is the day's practice of the tones; after the run Enter goes on, and Skip passes it
        by. With no such lesson left, the round goes on at once."""
        unit = self.session.course_lesson()
        if unit is None:
            self.session.finish_course()
            self.render()
            return
        self.course_step, self.course_dosed = True, False
        self.render_unit(unit)

    def _finish_course_step(self) -> None:
        self.course_step = False
        self.session.finish_course()
        self.render()

    def render_unit(self, unit: crs.Unit, ran: str = "") -> None:
        """A unit's page, its explainer: for the first tone, what a tone is; how the tone or sound
        is said; for a tone, what to listen for, and for a sound, the sounds said in its place and
        how they differ; examples to hear; and how its hearing and saying stand. H asks its
        questions on hearing, Backspace has you say its words; Enter goes on to the part not yet
        passed."""
        if not crs.is_open(self.store, unit):
            return
        self.page = "unit"
        self.course_unit, self.course_run, self.course_ask, self.drill = unit, None, None, None
        self.tone, self.hear_run = None, None
        self._hide_pad()
        self._stop_listening()
        self.speech.stop()
        p = crs.progress(self.store, unit)
        notes = snd.notes()
        sound = notes.sound(unit.kind, unit.label)
        # where the lesson stands in the course (until 5 December 2026 its kind alone: "tone")
        units = crs.tone_units() + crs.sound_units(self.store, self._course_record())
        place = f"Lesson {units.index(unit) + 1} of {len(units)}" if unit in units else ""
        self._top("Course", ran or "  ·  ".join(x for x in (place, "passed" if p.passed else "") if x),
                  progress=None if self.course_step else 0)  # the round's bar only as the round's last page
        lay = self._page(max_width=NARROW)
        head = QHBoxLayout()
        head.setSpacing(22)
        if unit.tone in TONE_SHAPES:
            line = t.ToneLine(unit.tone, height=64)
            line.setFixedWidth(130)
            head.addWidget(line, 0, Qt.AlignVCenter)
        head.addWidget(label(self._unit_name_html(unit), 30 if unit.kind == "tone" else 34, bold=True, wrap=False),
                       0, Qt.AlignVCenter)
        head.addStretch(1)
        stand = (f"<span style='color:{MUTED}'>Hearing</span>&nbsp;&nbsp;"
                 f"{self._stage_html(p.heard, crs.HEAR_LAST, p.hearing_passed)}"
                 f"<span style='color:{MUTED}'>&nbsp;&nbsp;&nbsp;&nbsp;Saying</span>&nbsp;&nbsp;"
                 f"{self._stage_html(p.said, crs.SAY_LAST, p.saying_passed)}")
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
            for n in ("1", "2", "3", "4"):
                hz, pin, _ = TONE_EXAMPLES[n]
                b = QPushButton(f"▶   {hz} {pin}")
                b.setObjectName("pill")
                b.setFocusPolicy(Qt.NoFocus)
                b.setCursor(Qt.PointingHandCursor)
                b.setFont(t.font(9.5, bold=True))
                b.setStyleSheet(f"color: {TONE_COLOURS[int(n)]};")
                b.clicked.connect(lambda _=False, n=n: self.speech.play("tone", n))
                row.addWidget(b)
            row.addStretch(1)
            lay.addLayout(row)
        if unit.tone == crs.TONES[0]:
            lay.addSpacing(6)
            lay.addWidget(t.section("The first tone"))
            lay.addWidget(label(html.escape(text.listen.get(unit.label, "")), 13))
        if unit.tone != crs.TONES[0] and sound is not None:
            lay.addSpacing(6)
            lay.addWidget(t.section("How it is said"))
            lay.addWidget(label(html.escape(sound.made), 13))
        if unit.kind == "tone" and unit.tone != crs.TONES[0]:
            lay.addSpacing(6)
            lay.addWidget(t.section("What to listen for"))
            lay.addWidget(label(html.escape(text.listen.get(unit.label, "")), 13))
        elif unit.kind != "tone":
            others = crs.instead(unit, self._course_record())
            if others:
                lay.addSpacing(6)
                lay.addWidget(t.section("Said in its place"))
                names = [notes.sound(unit.kind, other).name for other in others]
                wide = max(QFontMetrics(t.font(15, bold=True)).horizontalAdvance(n) for n in names) + 8  # as on a sound's page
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
                cells = t.on_baseline([label(hanzi_html(clip.hanzi, clip.pinyin), 24, family=self.hanzi_font,
                                             wrap=False), label(pinyin_html(clip.pinyin), 14, wrap=False)])
                for column, cell in enumerate(cells):
                    grid.addWidget(cell, i, column)
                grid.addWidget(self._audio_button("file", str(clip.path), shortcut=False), i, 2)
            grid.setColumnStretch(3, 1)
            lay.addLayout(grid)
            self.audio_refs = [("file", str(c.path)) for c in clips]
        lay.addStretch(1)
        can_say = self.can_listen()
        hear_next = not p.hearing_passed
        say_next = p.hearing_passed and not p.saying_passed and can_say
        if self.course_step and self.course_dosed:  # in a round, after the day's run: Enter goes on
            hear_next = say_next = False
        hear = self._button("Hearing  ⏎" if hear_next else "Hearing  ·  H", self.course_hearing, primary=hear_next)
        say = self._button("Saying  ⏎" if say_next else "Saying  ·  ⌫", self.course_saying, primary=say_next)
        say.setEnabled(can_say)
        leave = self._finish_course_step if self.course_step else self.render_course
        name = ("Next" if self.course_dosed else "Skip") if self.course_step else "Back to the course"
        back = self._button(name + ("" if hear_next or say_next else "  ⏎"), leave, primary=not (hear_next or say_next))
        self.primary = self.course_hearing if hear_next else self.course_saying if say_next else leave
        main = hear if hear_next else say if say_next else back  # last, as on every page (until 5 December
        self._set_footer([b for b in (back, hear, say) if b is not main] + [main])  # 2026 it could be in the middle)

    # ------------------------------------------------------------ the course's questions on hearing
    def course_hearing(self) -> None:
        """Ask crs.RUN questions on hearing for the unit whose page is open."""
        if self.page != "unit" or self.course_unit is None:
            return
        self.course_run = CourseRun(self.course_unit, "hear", crs.RUN)
        self._course_next_question()

    def _course_next_question(self) -> None:
        """The run's next question, or after the last (or if none is left), the unit's page."""
        run = self.course_run
        q = None
        if run is not None and len(run.asked) < run.total:
            q = crs.question(self.store, run.unit, self._course_record(), avoid=set(run.asked))
        if q is None:
            if run is not None:
                self.course_dosed = True
                self.render_unit(run.unit, ran=f"{run.right} of {len(run.asked)} right just now" if run.asked else "")
            return
        run.asked.append(q.clip.word_id)
        self.course_ask = CourseAsk(q)
        self.page = "course-hear"
        self.speech.stop()
        self.audio_refs = [("file", str(q.clip.path))]
        self._show_course_question()
        if not self.quiet:
            self.speech.play(*self.audio_refs[0])

    def _choice_key(self, q: crs.Question, i: int) -> str:
        """The key that gives a question's choice: a tone's number (0 for another tone), or for a
        sound its place."""
        return q.choices[i].key if q.unit.kind == "tone" else str(i + 1)

    def _show_course_question(self) -> None:
        a, run = self.course_ask, self.course_run
        q = a.question
        n = len(run.asked)
        done = a.given is not None
        self._top(f"Course  ·  {q.unit.name}", f"{n} of {run.total}  ·  {run.right} right" if done or n > 1 else
                  f"{n} of {run.total}", progress=(n - (0 if done else 1)) / run.total)
        lay = self._page(margins=(44, 36, 44, 36))
        lay.addStretch(1)
        ask = ("Which tone is the second syllable in?" if q.unit.tone == 5 else
               "Which tone do you hear?" if q.unit.kind == "tone" else "Which sound do you hear?")
        lay.addWidget(label(ask, 14, align=Qt.AlignCenter))
        lay.addSpacing(6)
        self._centred(lay, self._audio_button(*self.audio_refs[0]))
        lay.addSpacing(10)
        if done:
            clip = q.clip
            lay.addWidget(label(hanzi_html(clip.hanzi, clip.pinyin), 60, family=self.hanzi_font, align=Qt.AlignCenter,
                                wrap=False))
            lay.addWidget(label(pinyin_html(clip.pinyin), 24, align=Qt.AlignCenter, wrap=False))
            drawn = self._clip_pitch(clip) if q.unit.kind == "tone" else ""
            self.course_pitch = label(drawn, 12.5, align=Qt.AlignCenter) if drawn else None
            if self.course_pitch is not None:
                lay.addSpacing(6)
                lay.addWidget(self.course_pitch)
        else:
            self.course_pitch = None
            lay.addSpacing(40)
        lay.addSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        for i, choice in enumerate(q.choices):
            b = QPushButton(f"{self._choice_key(q, i)}   {choice.name}")
            b.setObjectName("choice")
            b.setFocusPolicy(Qt.NoFocus)
            b.setFont(t.font(12, bold=True))
            colour = TONE_COLOURS[int(choice.key)] if q.unit.kind == "tone" and choice.key != crs.OTHER else INK
            if done and choice.key == q.answer:  # the answer: ✓ and a solid border; a wrong one given: ✗, dashed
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
        row.addStretch(1)
        lay.addLayout(row)
        if done and a.given != q.answer:  # what the answer given sounds like, to hear the difference
            other = crs.example(q.unit, a.given, q.clip.voice)
            if other is not None:
                lay.addSpacing(8)
                name = next(c.name for c in q.choices if c.key == a.given)
                b = QPushButton(f"▶   {name}:  {other.hanzi} {other.pinyin}")
                b.setObjectName("pill")
                b.setFocusPolicy(Qt.NoFocus)
                b.setCursor(Qt.PointingHandCursor)
                b.setFont(t.font(9.5, bold=True))
                b.clicked.connect(lambda _=False, f=str(other.path): self.speech.play("file", f))
                self._centred(lay, b)
        lay.addStretch(2)
        stop = self._button("Stop", lambda: self.render_unit(q.unit))
        if not done:
            self.primary = None
            self._set_footer([stop])
            return
        buttons = [stop]
        if hr.voices_of(q.clip):
            buttons.append(self._button("Another voice", self._course_another_voice))
        last = len(run.asked) >= run.total
        self.primary = self._course_next_question
        buttons.append(self._button("Done  ⏎" if last else "Next  ⏎", self._course_next_question, primary=True))
        self._set_footer(buttons)

    def _course_key(self, n: int) -> None:
        """A number key on a question of the course: the choice it gives, if there is one."""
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
        right = key == a.question.answer
        self.store.record_course(a.question.unit.id, "hear", a.question.clip.file, key, right)
        self.course_run.right += right
        self._show_course_question()
        if not self.quiet:
            self.speech.play(*self.audio_refs[0])

    def _course_another_voice(self) -> None:
        a = self.course_ask
        others = hr.voices_of(a.question.clip) if a is not None and a.given is not None else []
        if others:
            a.voice = (a.voice + 1) % len(others)
            if self.course_pitch is not None:
                self.course_pitch.setText(self._clip_pitch(others[a.voice]))
            self.speech.play("file", str(others[a.voice].path))

    # ------------------------------------------------------------ the course's words to say
    def course_saying(self) -> None:
        """Have you say crs.SAY_RUN words of the unit whose page is open."""
        if self.page != "unit" or self.course_unit is None or not self.can_listen():
            return
        self.course_run = CourseRun(self.course_unit, "say", crs.SAY_RUN)
        self._course_next_word()

    def course_check(self) -> None:
        """Have you say words with the sounds not yet said (course.check_next)."""
        if self.page != "course" or not self.can_listen():
            return
        self.course_run = CourseRun(None, "say", crs.SAY_RUN)
        self._course_next_word()

    def _course_next_word(self) -> None:
        """The run's next word to say, or after the last (or if none is left), the unit's page or,
        after the check, the course."""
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
            ran = f"{run.right} of {len(run.asked)} right just now" if run.asked else ""
            if run.unit is None:
                self.render_course(ran=ran)
            else:
                self.course_dosed = True
                self.render_unit(run.unit, ran=ran)
            return
        run.asked.append(clip.word_id)
        self.page = "course-say"
        self._stop_listening()
        self.speech.stop()
        self.drill, self.drill_answer, self.drill_on = self.store.word(clip.word_id), None, False
        unit = run.unit
        self.drill_focus = (unit.kind, unit.label) if unit is not None and unit.kind != "tone" else None
        self.audio_refs = [("file", str(clip.path))]
        self._show_course_word()

    def _show_course_word(self) -> None:
        """The word to say: its characters in its tones' colours, its pinyin and meaning, a Listen
        button (R), and once it was said, what was heard and how it counts."""
        run, w = self.course_run, self.drill
        title = run.unit.name if run.unit else "Sounds not yet said"
        n = len(run.asked)
        said = self.drill_answer is not None
        self._top(f"Course  ·  {title}", f"{n} of {run.total}  ·  {run.right} right",
                  progress=(n - (0 if said else 1)) / run.total)
        lay = self._page(margins=(44, 36, 44, 36), max_width=WIDE)
        lay.addStretch(1)
        lay.addWidget(label(hanzi_html(w.hanzi, w.pinyin), 72, family=self.hanzi_font, align=Qt.AlignCenter, wrap=False))
        lay.addWidget(label(pinyin_html(w.pinyin), 28, align=Qt.AlignCenter, wrap=False))
        lay.addWidget(label(html.escape("; ".join(w.meanings[:2])), 12, MUTED, align=Qt.AlignCenter))
        lay.addSpacing(6)
        self._centred(lay, self._audio_button(*self.audio_refs[0]))
        lay.addSpacing(10)
        holder = QWidget()
        self.drill_lay = QVBoxLayout(holder)
        self.drill_lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(holder)
        lay.addStretch(2)
        back = (lambda: self.render_unit(run.unit)) if run.unit else self.render_course
        buttons = [self._button("Stop", back), self._button("Say it again  ·  ⌫" if said else "Say it  ·  ⌫",
                                                             self._drill_start, primary=not said)]
        if said:
            last = len(run.asked) >= run.total
            buttons.append(self._button("Done  ⏎" if last else "Next  ⏎", self._course_next_word, primary=True))
        self.primary = self._course_next_word if said else self._drill_start
        self._set_footer(buttons)
        self._show_drill()

    def _course_said(self) -> None:
        """A word of the course was heard: record whether it counts as right, and show it."""
        run, r = self.course_run, self.drill_answer
        if run is None or r is None or r.said is None:
            return
        if run.unit is None:
            right, unit = r.said.right(tones=False), crs.CHECK
        else:
            right, unit = crs.say_right(run.unit, r.said), run.unit.id
        self.store.record_course(unit, "say", r.word.id, r.pinyin, right)
        run.right += right
        self._show_course_word()

    def _course_rows(self, r: Answer) -> list[tuple[str, None, str]]:
        """What a word said in the course is marked with: how the unit's tone or sound fared in it
        (in the check, each new sound), what was heard, and its pitch."""
        rows = [row for row in self._mark_rows(r) if row[0] in ("Heard", "Pitch")]
        unit = self.course_run.unit if self.course_run else None
        if unit is not None and unit.kind == "tone":
            marks = []
            for sounds, said in zip(ph.word_sounds(r.word.pinyin) or [], r.said.syllables if r.said else []):
                if sounds.tone == unit.tone and len(said.tones) == 5:
                    likely = said.tones[unit.tone - 1]
                    ok = likely >= crs.SAY_SURE
                    marks.append(f"{tick(ok)}"
                                 f"<span style='color:{MUTED}'>&nbsp;&nbsp;{math.floor(100 * likely)}%</span>")
            rows.insert(0, ("This tone", None, "&nbsp;&nbsp;&nbsp;&nbsp;".join(marks)))
        elif unit is not None:
            focus = self._focus_row(r)
            if focus is not None:
                rows.insert(0, focus)
        else:
            marks = [f"<b>{html.escape(u.name)}</b>&nbsp;&nbsp;{mark}" for u in self.course_new
                     if (mark := self._sound_mark(r, u.kind, u.label))]
            if marks:
                rows.insert(0, ("New sounds", None, "&nbsp;&nbsp;&nbsp;&nbsp;".join(marks)))
        return rows

    # ------------------------------------------------------------ tone mistakes
    def show_tone_mistakes(self) -> None:
        if back := self._pronunciation_from():
            self.render_tone_mistakes(back=back)

    def render_tone_mistakes(self, back: str | None = None) -> None:
        """Each syllable whose tone was typed wrong in the last TONE_MISTAKE_DAYS days (Store.tone_mistakes):
        the word with that syllable's character in its tone's colour, the syllable, the tones typed
        instead, how many of the word's tests got it wrong, and how many have got it right since; a
        row opens the word's page."""
        if back:
            self.tones_back = back
        self.page = "tones"
        self.audio_refs = []
        self._hide_pad()
        mistakes = self.store.tone_mistakes(self.store.study_day())
        self._top("Pronunciation  ·  Tone mistakes", f"last {TONE_MISTAKE_DAYS} days", progress=0)
        lay = self._page(margins=(26, 20, 26, 20), max_width=NARROW)
        lay.setSpacing(2)
        self._pronunciation_tabs(lay, "tones", self.tones_back)
        widths = (96, 64, None, 72, 84)
        if mistakes:
            head = QWidget()
            hl = QHBoxLayout(head)
            hl.setContentsMargins(12, 0, 12, 4)
            hl.setSpacing(14)
            for width, name in zip(widths, ("", "Tone", "Typed instead", "Wrong", "Right since")):
                lab = label(name.upper(), 8.5, MUTED, bold=True, wrap=False)
                if width:
                    lab.setFixedWidth(width)
                hl.addWidget(lab, 0 if width else 1)
            lay.addWidget(head)
        else:
            lay.addSpacing(24)
            lay.addWidget(label(f"No tone mistakes in the last {TONE_MISTAKE_DAYS} days", 12, MUTED,
                                align=Qt.AlignCenter))
        for m in mistakes:
            w = self.store.word(m.word_id)
            word = "".join(f"<span style='color:{TONE_COLOURS.get(m.expected.tone or 5) if i == m.index else MUTED}'>"
                           f"{html.escape(c)}</span>" for i, c in enumerate(w.hanzi))
            typed = "&nbsp;&nbsp; ".join(
                f"<span style='color:{TONE_COLOURS[tone]}'>{html.escape(py.mark(m.expected.base, tone))}</span>"
                f"&nbsp;<span style='color:{MUTED}'>×{n}</span>"
                for tone, n in sorted(m.typed.items(), key=lambda item: -item[1]))
            cells = [
                label(word, 20, family=self.hanzi_font, wrap=False),
                label(f"<span style='color:{TONE_COLOURS.get(m.expected.tone or 5)}'>"
                      f"{html.escape(m.expected.marked())}</span>", 13, wrap=False),
                label(typed, 13),
                label(f"{m.wrong} of {m.tries}", 10.5, wrap=False),
                label(str(m.right_since), 10.5, wrap=False),
            ]
            row = ClickRow()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 6, 12, 6)
            rl.setSpacing(14)
            for width, cell in zip(widths, cells):
                cell.setAttribute(Qt.WA_TransparentForMouseEvents)
                if width:
                    cell.setFixedWidth(width)
                rl.addWidget(cell, 0 if width else 1, Qt.AlignVCenter)
            row.clicked.connect(lambda wid=m.word_id: self.render_word(wid, back=self.render_tone_mistakes))
            lay.addWidget(row)
        lay.addStretch(1)

        def go_back():
            self.render_done() if self.tones_back == "done" else self.render_home()

        self.primary = go_back
        self._set_footer([self._button("Back  ⏎", go_back, primary=True)])
