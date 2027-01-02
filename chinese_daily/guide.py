"""Built-in learner guide covering daily lessons, test rules, scoring, and shortcuts.

Opened from the home and done pages (G) or once after initial setup. See docs/interface.md."""

from __future__ import annotations

from . import theme as t
from .memory import RIGHT, SPEAK_RIGHT, THRESHOLD, WRITE_RIGHT, consolidation, percent
from .session import RETRIES
from .settings import Settings
from .store import POEM_UNLOCK_SHARE, ROUND_GAP
from .widgets import InfoDialog


def _pct(x: float) -> str:
    return f"{percent(x)}%"


def _hour(h: int) -> str:
    return f"{h:02d}:00"


def _hours(gap) -> str:
    """A length of time in whole hours: "3 hours"."""
    n = round(gap.total_seconds() / 3600)
    return f"{n} hour" if n == 1 else f"{n} hours"


def day_text(s: Settings) -> str:
    n = s.new_per_day or 1
    more = "1 more word" if n == 1 else f"{n} more words"
    brings = "the next word" if n == 1 else f"the next {n} words"
    own = ("New words come only when you ask for them." if not s.new_per_day else
           f"The day's round brings {s.new_per_day} new {'word' if s.new_per_day == 1 else 'words'} on its own.")
    sentences = ("" if not s.sentences_per_day else
                 f"{s.sentences_per_day} {'sentence' if s.sentences_per_day == 1 else 'sentences'} made of words "
                 "you have met, ")
    return (
        f"<p>The study day runs from {_hour(s.day_starts_hour)} to {_hour(s.day_starts_hour)}, and its work "
        f"comes in rounds. A round tests up to {s.words_per_day} words, starting with the weakest due words. "
        f"{own}</p>"
        "<p>Finishing the day's first round keeps your streak, and it ends with "
        f"{sentences}a poem once you know {_pct(POEM_UNLOCK_SHARE)} of its characters, and your current tone "
        f"course lesson. Another round becomes available {_hours(ROUND_GAP)} later if any due words remain "
        "for the day.</p>"
        f"<p>The done page offers two extra options. <b>Learn {more}</b> brings {brings} of the "
        "course. <b>Keep going</b> (K) starts another round of any due words left, filled out with other "
        "learned words, with weaker words chosen more often.</p>"
    )


TESTS = (
    "<p>Each new word starts with an introduction showing its characters, pinyin, meanings, and character "
    "breakdown. After that, the round tests words one mode at a time.</p>"
    "<p><b>Reading</b> shows the characters. You type the pinyin with a tone number for each syllable, plus "
    f"the meaning; {_pct(RIGHT)} is right. <b>Writing</b> shows the pinyin and meaning, and you write the "
    f"characters on the pen display; {_pct(WRITE_RIGHT)} of the strokes written from memory is right. Any "
    "character that falls short is copied afterwards beside its printed form. <b>Speaking</b> shows the "
    f"characters and listens through the microphone; {_pct(SPEAK_RIGHT)} is right.</p>"
    "<p>A new word is read before it is written or said; later reviews test writing first. A word answered "
    "right on its first try of the day is passed for the day. "
    + ("One that is missed returns later in the round until it is passed.</p>" if RETRIES is None else
       f"One that is missed returns {'once' if RETRIES == 1 else f'{RETRIES} times'} more in the round; "
       "if it is still not passed, it stays due for a later round.</p>")
    + "<p>Some characters belong to more than one course word with different readings, such as 地 (de, which "
    "forms an adverb, and dì, the earth). Because the characters alone do not show which reading is meant, "
    "both words appear together on the same reading page. Both are tested the first time either comes up that "
    "day; if one returns later, the other appears beside it already filled in and is not tested again.</p>"
    "<p>A sentence test asks for an English translation. Your answer is graded for meaning by the grading "
    "model chosen in Settings (falling back to a word check if no model is available), and each word whose "
    "meaning your right answer shows counts as read.</p>"
    "<p>If the checker rejects a good answer, press <b>A</b> to accept it, or <b>Shift+A</b> to add your "
    "meaning to the word permanently.</p>"
)

SCORES = (
    "<p>Each word has separate scores for reading, writing, and speaking. Each score multiplies two parts. "
    "The first is consolidation, which rises with every day you get the word right: "
    f"{_pct(consolidation(1))} after one such day, {_pct(consolidation(2))} after two, and "
    f"{_pct(consolidation(4))} after four. The second is recall: 100% on the day a word is passed, then "
    "halving over a span of days that roughly doubles each time you pass the word.</p>"
    f"<p>A word becomes <b>due</b> whenever its score drops under {_pct(THRESHOLD)}. A word learned today is "
    "due tomorrow, and one you keep getting right returns after 1, 2, 3, 7, 15, 31, and 63 days.</p>"
    "<p>Because the span is an estimate, scores appear as a range such as 40–75% showing the lowest and "
    "highest likely values. Both ends meet on the day of a test and drift apart over the following days, "
    "narrowing as the word is tested on more days.</p>"
)

KEYS = [
    ("Enter, Space", "the main button of the page (Space and Shift+Space scroll on long pages)"),
    ("Up, Down", "move cursor to the start or end of a text box, or scroll on other pages"),
    ("R", "play the audio again (Ctrl+R while typing in a text box)"),
    ("A", "accept your answer"),
    ("Shift+A", "add your meaning to the word"),
    ("1–9", "accept a card on a group result"),
    ("1 to 5", "choose a tone (0 also enters neutral tone), or pick a word in a comparison"),
    ("Alt+Left, Alt+Right", "move back and forward through recent pages"),
    ("Backspace", "undo a freehand stroke, remove a tone or comparison pick, or say a word again"),
    ("Ctrl+Z, Ctrl+Shift+Z", "undo or redo text, a freehand stroke, or a tone choice (Ctrl+Y also redoes)"),
    ("P", "play your recording"),
    ("W", "open the word list, including between tests in a round"),
    ("N", "open the glossed Chinese news reader"),
    ("C, T, V, M", "pronunciation pages: Pronunciation, Tone drills, Sounds guide, Tone mistakes"),
    ("H", "start hearing practice on Tone drills, Pronunciation, or a lesson's notes page"),
    ("S", "open Settings"),
    ("K", "keep going with another round from the done page"),
    ("G", "open this guide"),
    ("F1, ?", "open the pinyin explainer"),
    ("Ctrl+F", "jump to search in the word list"),
    ("Esc", "go back from subpages, stop a drill, cancel Settings, or hide the window"),
]


def _keys_table() -> str:
    rows = "".join(
        f"<tr><td style='padding:3px 22px 3px 0'><b>{key}</b></td>"
        f"<td style='padding:3px 0; color:{t.MUTED}'>{what}</td></tr>"
        for key, what in KEYS
    )
    return f"<table cellspacing='0'>{rows}</table>"


class Guide(InfoDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__("Guide", parent)
        lay = self.body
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
