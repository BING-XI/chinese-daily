"""The guide: how a day's study runs, what each test asks and what counts as right, how the scores
work, and the keys. Linked from the home and done pages (G), and opened once after a first run's
setup (LessonWindow.render_setup). Its prose follows docs/style.md; its figures come from the
modules that use them, so that a change there changes it here.

Written on 2026-12-04: until then the labels on the pages were all the app said of itself, and
docs/ explained the rest to whoever kept the code.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import theme as t
from .memory import RIGHT, THRESHOLD, WRITE_RIGHT, consolidation
from .session import RETRIES
from .settings import Settings
from .store import POEM_UNLOCK_SHARE, ROUND_GAP


def _pct(x: float) -> str:
    return f"{round(100 * x)}%"


def _hour(h: int) -> str:
    return f"{h:02d}:00"


def _hours(gap) -> str:
    """A length of time in whole hours: "3 hours"."""
    n = round(gap.total_seconds() / 3600)
    return f"{n} hour" if n == 1 else f"{n} hours"


def day_text(s: Settings) -> str:
    n = s.new_per_day or 1
    more = "1 more word" if n == 1 else f"{n} more words"  # as the button says (LessonWindow.render_done)
    brings = "the next word" if n == 1 else f"the next {n} words"
    own = ("New words come only when you ask for them." if not s.new_per_day else
           f"The day's round brings {s.new_per_day} new {'word' if s.new_per_day == 1 else 'words'} of its own.")
    sentences = ("" if not s.sentences_per_day else
                 f"{s.sentences_per_day} {'sentence' if s.sentences_per_day == 1 else 'sentences'} made of words "
                 "you have met, ")
    return (
        f"<p>The study day runs from {_hour(s.day_starts_hour)} to {_hour(s.day_starts_hour)}, and its work "
        f"comes in rounds. A round tests up to {s.words_per_day} words: those that are due, the weakest "
        f"first. {own}</p>"
        "<p>The day's first round keeps the streak, and it ends with "
        f"{sentences}a poem once you know {_pct(POEM_UNLOCK_SHARE)} of its characters, and the course's "
        f"lesson on the tones. The day's round comes back {_hours(ROUND_GAP)} after it is finished, with "
        "the words still due that day, if any are left.</p>"
        f"<p>The page that follows offers two things more. <b>Learn {more}</b> brings {brings} of the "
        "course. <b>Keep going</b> (K) starts another round: the words still due, and after them words "
        "not due, each drawn the oftener the weaker it is.</p>"
    )


TESTS = (
    "<p>A new word has a page of its own: its characters, its pinyin, its meanings, and where its "
    "characters came from. After that it is tested, and a test is of one kind.</p>"
    "<p><b>Reading</b> shows the characters. You type the pinyin, with a number for each tone, and the "
    f"meaning; {_pct(RIGHT)} is right. <b>Writing</b> shows the pinyin and the meaning, and you write "
    f"the characters on the pen display; {_pct(WRITE_RIGHT)} of the strokes, written from memory, is "
    "right. A character that falls short is copied afterwards beside its printed form. <b>Speaking</b> "
    f"shows the characters, and you say the word; {_pct(WRITE_RIGHT)} is right there too.</p>"
    "<p>A word is read before it is written or said. One that is right at its first try of the day is "
    "passed for the day. "
    + ("One that is missed comes back later in the round until it is passed.</p>" if RETRIES is None else
       f"One that is missed comes back {'once' if RETRIES == 1 else f'{RETRIES} times'} more in the round; "
       "if it is not passed then, it stays due and waits for a later round.</p>")
    + "<p>Some characters are two words of the course, each with its own reading: 地 is de, which makes "
    "an adverb, and dì, the earth. The characters do not say which is meant, so a page that reads one "
    "of them has the other on it as well. Both are tested at the day's first test of either. When one "
    "comes back, the other stands beside it with its boxes filled in, and is not tested again.</p>"
    "<p>A sentence asks for its English. The check is loose, since a sentence can be put in many ways, "
    "and each word whose meaning a right answer shows is counted as read.</p>"
    "<p>The checker is sometimes wrong. <b>A</b> accepts an answer it rejected, and <b>Shift+A</b> adds "
    "your meaning to the word, so that it is taken from then on.</p>"
)

SCORES = (
    "<p>A word has a score for reading, another for writing and a third for speaking. Each is the "
    "product of two figures. The first is how far the word has been proved: it rises with every day "
    f"the word is got right, to {_pct(consolidation(1))} after one such day, {_pct(consolidation(2))} "
    f"after two and {_pct(consolidation(4))} after four. The second is how much of it you would "
    "remember now: the whole on the day it is passed, and half after a span of days that about doubles "
    "each time the word is right.</p>"
    f"<p>A word is <b>due</b> on any day its score is under {_pct(THRESHOLD)}. A word learned today is "
    "therefore due tomorrow, and one that is always right comes back after 1, 1, 1, 3, 7, 14, 31 and "
    "64 days.</p>"
    "<p>The span is an estimate, so a score is given as a range, such as 40–75%: the lowest and the "
    "highest it may be. The two meet on the day of a test and part with each day after it, and they "
    "part less the more days the word has been tested.</p>"
)

KEYS = [
    ("Enter, Space", "the main button of the page"),
    ("R", "hear it again"),
    ("A", "accept my answer"),
    ("Shift+A", "add my meaning to the word"),
    ("1 to 5", "a tone; a choice in a comparison"),
    ("Backspace", "take back a stroke drawn freehand; say a word again"),
    ("P", "play my recording"),
    ("W", "the word list, also between the tests of a round"),
    ("C, T, V, M", "pronunciation: the course, the tones, the sounds, the tone mistakes"),
    ("H", "practise hearing, on the tones page or a lesson of the course"),
    ("S", "settings"),
    ("K", "keep going, after the day's round"),
    ("G", "this guide"),
    ("F1", "the pinyin explainer"),
    ("Esc", "hide the window; the round waits"),
]


def _keys_table() -> str:
    rows = "".join(f"<tr><td style='padding:3px 22px 3px 0'><b>{key}</b></td>"
                   f"<td style='padding:3px 0; color:{t.MUTED}'>{what}</td></tr>" for key, what in KEYS)
    return f"<table cellspacing='0'>{rows}</table>"


class Guide(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Guide")
        self.resize(780, 820)
        t.apply(self)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll, 1)

        page = QWidget()
        page.setObjectName("page")
        row = QHBoxLayout(page)
        row.setContentsMargins(20, 20, 20, 20)
        card, lay = t.frame("card", margins=(36, 28, 36, 28), spacing=10)
        card.setMaximumWidth(760)
        row.addStretch(1)
        row.addWidget(card, 100)
        row.addStretch(1)
        scroll.setWidget(page)

        lay.addWidget(t.label("指南", 30, family=t.SERIF_CJK))
        lay.addWidget(t.label("Guide", 18, bold=True))
        for title, text in (("A day and its rounds", day_text(settings)), ("The tests", TESTS), ("Scores", SCORES)):
            lay.addSpacing(6)
            lay.addWidget(t.section(title))
            lay.addWidget(t.Prose(text, 12.5))
        lay.addSpacing(6)
        lay.addWidget(t.section("Keys"))
        box, box_lay = t.frame("tint", margins=(20, 14, 20, 14))
        box_lay.addWidget(t.label(_keys_table(), 12.5))
        lay.addWidget(box)
        lay.addStretch(1)

        footer = QHBoxLayout()
        footer.setContentsMargins(20, 6, 20, 16)
        footer.addStretch(1)
        close = QPushButton("Close  ⏎")
        close.setObjectName("primary")
        close.setMinimumSize(150, 42)  # as the lesson window's main buttons (smaller until 5 December 2026)
        close.setFont(t.font(11, bold=True))
        close.setFocusPolicy(Qt.NoFocus)
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        footer.addStretch(1)
        outer.addLayout(footer)
        for key in ("Return", "Enter", "Escape"):
            QShortcut(QKeySequence(key), self, activated=self.accept)
