"""Pure HTML/text/image formatting helpers, UI constants, and page-state dataclasses."""

from __future__ import annotations

import base64
import html
import math
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from PySide6.QtCore import QBuffer, QIODevice, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import course as crs
from . import hearing as hr
from . import pinyin as py
from . import sounds as snd
from . import speaking
from . import translation
from .drawing import DrawingResult
from .grading import reading_score, writing_score
from .memory import missed, percent, right
from .session import Step
from .store import MIXUP_PREFIX, SOUND_PREFIX, Example, SimilarGroup, Word
from .theme import INK, LINE, MUTED, NEUTRAL_AFTER, TONE_COLOURS, TONE_NAMES, TONE_SHAPES, pair_shapes

LATIN = re.compile(r"[A-Za-zÀ-ɏ]+|[^A-Za-zÀ-ɏ]+")
LATIN_STOPS = str.maketrans({"，": ",", "。": ".", "？": "?", "！": "!", "：": ":", "；": ";", "、": ","})

# Page widths and timing/UI constants.
NARROW = 920
READING_GROUP = 1040  # width of a group reading test: each word with two boxes beside it
SYLLABLE_ROOM = 125  # room a syllable and its tone box get in a group's pinyin boxes
WIDE = 1800  # width of a multi-column page
CARD_WIDTH = 360  # narrowest card of a group's results: four fit side by side on a wide page
RESULTS_WIDE = 2000  # width of a group's result page
TEST_PAUSE = 1.0  # seconds after a test appears before Enter or Check can check it
BACK_PAGES = 10  # pages of a round that Back can go back through
AGAIN, NOT_AGAIN = "Again in this round", "Not again in this round"
NOT_COUNTED = "Not counted"
MIXUP_LEAST = 0.5  # minimum reader probability for treating a whole-drawn character as another
LIST_ORDERS = (("new", "Newest"), ("score", "Lowest score"))
PRONUNCIATION = (
    ("course", "Pronunciation", "C"),
    ("hearing", "Tone drills", "T"),
    ("sounds", "Sounds guide", "V"),
    ("tones", "Tone mistakes", "M"),
)
CHECK, CHECK_ANYWAY = "Check  ⏎", "Check anyway  ⏎"
GIVE_UNTIL = 2  # days of unaided writing before a character stops starting with given strokes
WHOLE_FROM = 3  # days of unaided writing before a character is drawn whole (leaves a blank-box autocorrect bridge day)
MEANING_BOXES = ("meaning", "another meaning", "a third meaning")
UNSURE = 0.75  # speaking results name the least-sure part below this confidence

# Settings fields that alter round composition and therefore require rebuilding the session.
ROUND_SETTINGS = (
    "drawing",
    "pen_display",
    "speech",
    "test_pinyin",
    "test_tones",
    "test_meaning",
    "words_per_day",
    "new_per_day",
    "sentences_per_day",
    "news_in_rounds",
    "day_starts_hour",
)

POS = {
    "N": "noun", "V": "verb", "Adj": "adjective", "Adv": "adverb", "M": "measure word",
    "Conj": "conjunction", "Pron": "pronoun", "Prep": "preposition", "Aux": "particle",
    "Num": "number", "Suffix": "suffix", "Prefix": "prefix", "Intj": "interjection",
    "Phonetic": "sound word",
}

UNDO, REDO = QKeySequence("Ctrl+Z"), QKeySequence("Ctrl+Shift+Z")


def _pressed(event, keys: QKeySequence) -> bool:
    """Whether a key event matches `keys`."""
    return QKeySequence(event.keyCombination()) == keys


def score_mark(score: float, lower: bool = False) -> str:
    """The mark for a try's score: ✓ right, ✗ a miss, ≈ between (memory.right, missed)."""
    return "✓" if right(score, lower) else "✗" if missed(score) else "≈"


def tick(ok: bool) -> str:
    """✓ or ✗, bold (HTML)."""
    return f"<b>{'✓' if ok else '✗'}</b>"


def mark_html(name: str, score: float, text: str, writing: bool = False) -> str:
    """A mark (score_mark) and its percentage, then its text."""
    symbol = score_mark(score, writing and name in ("Writing", "Score"))
    mark = f"<b>{symbol}&nbsp;{math.floor(100 * score + 1e-9)}%</b>"
    return f"{mark}&nbsp;&nbsp;{text}" if text else mark


def meaning_mark(mark: float) -> str:
    """A meaning box's mark: ✓ right, ≈ nearly right, ✗ wrong."""
    return f"<b>{'✓' if mark >= 1 else '≈' if mark else '✗'}</b>"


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


def pinyin_html(pinyin: str) -> str:
    """Pinyin as HTML, each syllable in its tone's colour, with Latin punctuation."""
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
    """Display name of a character-comparison group."""
    if group.id.startswith(MIXUP_PREFIX):
        return "mixed-up characters"
    return "sound-alike characters" if group.id.startswith(SOUND_PREFIX) else "look-alike characters"


def pos_text(pos: str) -> str:
    """Parts of speech spelt out: "verb, noun" for "V/N"."""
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


def record_html(entry) -> str:
    """A sound's record: how often it was heard right of how often it was tried."""
    if entry is None or not entry.tries:
        return f"<span style='color:{MUTED}'>—</span>"
    return f"<b>{entry.right} of {entry.tries}</b>"


def heard_as(kind: str, entry, most: int = 2) -> str:
    """What a sound was heard as in place of itself, most frequent first: "x ×6"."""
    if entry is None:
        return ""
    notes = snd.notes()

    def name(label: str) -> str:
        if kind == "tone":
            return f"<span style='color:{TONE_COLOURS.get(int(label), MUTED)}'>{TONE_NAMES.get(int(label), label)}</span>"
        other = notes.sound(kind, label)
        return html.escape(other.name if other else label)

    return "&nbsp;&nbsp; ".join(
        f"{name(label)}&nbsp;<span style='color:{MUTED}'>×{n}</span>"
        for label, n in entry.heard.most_common(most)
    )


def stage_html(marks: list[bool], last: int, passed: bool) -> str:
    """A part of a course unit: a tick once passed, else how many of its last answers were right."""
    if passed:
        return tick(True)
    tail = marks[-last:]
    if not tail:
        return f"<span style='color:{MUTED}'>—</span>"
    return f"<b>{sum(tail)}</b><span style='color:{MUTED}'> of {len(tail)}</span>"


def image_html(img: QImage, width: int, height: int, more: str = "") -> str:
    """A drawn QImage as an inline PNG HTML `<img>` tag."""
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    data = base64.b64encode(bytes(buf.data())).decode()
    return f"<img src='data:image/png;base64,{data}' width={width} height={height}{more}>"


_SANDHI_DATES = frozenset("月号")
_SANDHI_NUMERALS = frozenset("零〇一二三四五六七八九十两第")


def spoken_pitch_shapes(hanzi: str, pinyin: str) -> list[list[tuple[float, float]] | None]:
    """Target pitch shapes for each syllable as spoken, applying Mandarin tone sandhi and
    natural coarticulation (matching `theme.pair_shapes`)."""
    try:
        sylls = py.split_marked(pinyin)
    except ValueError:
        return []
    if not sylls:
        return []
    n = len(sylls)
    raw = [s.tone or py.NEUTRAL for s in sylls]
    chars = "".join(c for c in hanzi if "\u3400" <= c <= "\u9fff") if hanzi else ""
    aligned = bool(chars) and (len(chars) == n or (len(chars) == n + 1 and chars.endswith("儿")))

    spoken = list(raw)
    for i in range(n - 2, -1, -1):
        s = sylls[i]
        cur, nxt_raw, nxt_spoken = raw[i], raw[i + 1], spoken[i + 1]
        ch = chars[i] if aligned else ""
        prev_ch = chars[i - 1] if aligned and i > 0 else ""
        next_ch = chars[i + 1] if aligned and i + 1 < len(chars) else ""
        if cur == 3 and nxt_raw == 3:
            spoken[i] = 2
        elif s.plain == "bu" and cur == 4 and nxt_spoken == 4 and (not aligned or ch == "不"):
            spoken[i] = 2
        elif s.plain == "yi" and cur == 1:
            blocked = aligned and (
                ch != "一"
                or prev_ch in _SANDHI_NUMERALS
                or next_ch in _SANDHI_DATES
                or next_ch in _SANDHI_NUMERALS
            )
            if not blocked:
                if nxt_raw == 4 or (nxt_raw == py.NEUTRAL and aligned and next_ch == "个"):
                    spoken[i] = 2
                elif nxt_raw in (1, 2, 3):
                    spoken[i] = 4

    if n == 1:
        return [TONE_SHAPES.get(spoken[0])]
    if n == 2:
        a, b = spoken
        if a in (1, 2, 3, 4) and b in (1, 2, 3, 4, 5):
            return pair_shapes(a, b)
        return [TONE_SHAPES.get(a), TONE_SHAPES.get(b)]

    shapes: list[list[tuple[float, float]] | None] = []
    for i, tone in enumerate(spoken):
        if tone == py.NEUTRAL:
            prev = spoken[i - 1] if i > 0 else None
            if prev in NEUTRAL_AFTER:
                level = NEUTRAL_AFTER[prev]
                shapes.append([(0, level), (0.45, max(1.0, level - 0.4))])
            else:
                shapes.append(None)
        elif i < n - 1 and tone == 3:
            shapes.append([(0, 2), (1, 1)])
        elif i < n - 1 and tone == 4 and spoken[i + 1] == 4:
            shapes.append([(0, 5), (1, 3)])
        elif i == n - 1 and tone == 1 and spoken[i - 1] == 4:
            shapes.append([(0, 3), (1, 3)])
        else:
            shapes.append(TONE_SHAPES.get(tone))
    return shapes


def pitch_image(r: "Answer") -> str:
    """The pitch of each syllable as it was said (HTML) over the sandhi-aware target tone shape."""
    said = r.said
    if said is None or not any(s.pitch for s in said.syllables):
        return ""
    shapes = spoken_pitch_shapes(r.word.hanzi, r.word.pinyin)
    if not shapes:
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

    for i, (s, shape) in enumerate(zip(said.syllables, shapes)):
        x0 = i * (cell + gap)
        p.setPen(QPen(QColor(LINE), 1))
        for level in range(1, 6):
            p.drawLine(QPointF(x0, y(level)), QPointF(x0 + cell, y(level)))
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
    return image_html(img, width, height)


def clip_pitch(clip: hr.Clip | None, cell: int = 160, height: int = 116) -> str:
    """The measured pitch of each syllable of a hearing clip (HTML), or "" if unmeasured."""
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

    def y(above: float) -> float:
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
    return image_html(img, width, height)


# ---------------------------------------------------------------- page-state dataclasses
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
    drawing: DrawingResult | None = None
    direction: str = "read"  # read | write | speak
    swapped: bool = False
    accepted: bool = False
    prompt: str = "both"
    read_pinyin: bool = True
    said: speaking.Heard | None = None
    tones: bool = True
    recording: str = ""
    boxes: list[BoxMark] = field(default_factory=list)
    mixed: tuple[tuple[str, str], ...] = ()
    step: object = None
    attempt_id: int | None = None
    hear_id: int | None = None
    whole_missed: dict[str, str | None] = field(default_factory=dict)
    looked_like: tuple[str, str] | None = None  # (hanzi, pinyin) if a reading miss matched a look-alike character

    @property
    def pinyin_asked(self) -> bool:
        if self.direction == "speak":
            return False
        return self.read_pinyin if self.direction == "read" else self.prompt == "meaning"

    @property
    def score(self) -> float:
        if self.direction == "speak":
            return self.said.score(self.tones, self.accepted) if self.said else 0.0
        if self.direction == "write":
            return writing_score(
                self.drawing.score if self.drawing else 0.0,
                self.check,
                self.pinyin_asked,
                self.meaning_ok if self.meaning_asked else 1.0,
            )
        return reading_score(self.check, self.meaning_ok, self.pinyin_asked)


@dataclass
class ToneAsk:
    """A tone question on the page: the word played, its syllables, and the tones given so far."""

    step: Step
    word: Word
    syllables: list[py.Syllable]
    given: list[int]
    audio: tuple[str, str]
    checked: bool = False
    choices: tuple[int, ...] = (1, 2, 3, 4, 5)
    taken: list[int] = field(default_factory=list)

    @property
    def wanted(self) -> int:
        return len(self.syllables)

    def marks(self) -> list[bool]:
        return [py.tone_accepted(self.syllables, i, tone, hanzi=self.word.hanzi) for i, tone in enumerate(self.given)]


@dataclass
class HearingRun:
    """Questions on hearing asked in a row from the tones page."""

    pair: tuple[int, int] | None
    contrast: tuple[int, int] | None = None
    asked: list[str] = field(default_factory=list)
    right: int = 0
    _peeked: object = None

    def _pick(self, store) -> tuple[hr.Clip, tuple[int, int] | None] | None:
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

    def has_next(self, store) -> bool:
        """Whether another question exists, caching the picked clip for `next()`."""
        if self._peeked is None:
            self._peeked = self._pick(store) or False
        return self._peeked is not False

    def next(self, store) -> tuple[hr.Clip, tuple[int, int] | None] | None:
        if self._peeked is not None:
            found = None if self._peeked is False else self._peeked
            self._peeked = None
            return found
        return self._pick(store)


@dataclass
class CourseRun:
    """Questions asked, or words said, in a row in the course."""

    unit: crs.Unit | None  # None: the check of sounds not yet said
    part: str  # hear | say
    total: int
    asked: list[str] = field(default_factory=list)
    right: int = 0
    current_right: bool | None = None  # outcome of the current word, so re-saying replaces instead of double-counting


@dataclass
class CourseAsk:
    """A question of the course on the page, and the key of the answer given, once given."""

    question: crs.Question
    given: str | None = None
    voice: int = -1


@dataclass
class SentenceTry:
    """The English typed for the sentence on the page, once checked."""

    typed: str
    mark: float
    accepted: bool = False
    score: float = 0.0
    grader: str = translation.WORDS
    asked: int | None = None
    mistakes: tuple[tuple[str, str], ...] = ()


@dataclass
class KeptPage:
    """A page snapshot kept for Back/Forward navigation or returning from Settings."""

    widget: QWidget
    title: str
    count: str
    progress: int
    scroll: int
    audio: list
    audio_human_only: bool = False
    footer: list = field(default_factory=list)
    primary: object = None
    list_link: bool = False
    keep: bool = False
    step: object = None
    focus: object = None
    listening: bool = False
    results: list | None = None
    outcomes: list | None = None
    pad_visible: bool = False
    was_drill: bool = False
    page_name: str = ""


@dataclass
class Gap:
    """One sentence of a test of similar words."""

    example: Example
    fits: list[str]
    picked: str | None = None
    drawing: DrawingResult | None = None
    read_as: str = ""
    accepted: bool = False

    @property
    def right(self) -> bool:
        return self.accepted or self.picked in self.fits
