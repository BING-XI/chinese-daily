"""A short guide to pinyin, the four tones, and typing tones as numbers."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import theme as t
from .tts import TONE_EXAMPLES


def _tone(text: str, tone: int) -> str:
    return f"<span style='color:{t.TONE_COLOURS[tone]}'>{text}</span>"


INTRO = (
    "Chinese is written in characters, and a character says nothing about how the word is "
    "pronounced. Pinyin supplies what the characters leave out: the sounds written in Latin "
    "letters, a system the government of the People's Republic adopted in 1958 and one now standard "
    f"everywhere. A character answers to a single syllable, so 你好 is said {_tone('nǐ', 3)} "
    f"{_tone('hǎo', 3)}. New words come with their pinyin, so that you need not guess at the sound; "
    "but it is the characters, not the letters beneath them, that you are learning to read."
)

TONES_TEXT = (
    "Each syllable is said in a tone, a shape of pitch. The tone is part of the word, not a "
    "decoration on it: say the same syllable in another tone and you have said another word. The "
    "mark over the vowel tells you which tone is wanted. The four are set out below; click one, or "
    "press its number, to hear it."
)

HOW = {
    1: "high, and level",
    2: "rising, as in a question: 'huh?'",
    3: "low; it dips and then rises, though in speech it often stays low",
    4: "falling, like a flat refusal: 'No!'",
}

NEUTRAL = (
    "To these four add a fifth, the neutral tone, which has neither length nor mark of its own: "
    f"吗 {_tone('ma', 5)}, 的 {_tone('de', 5)} and 了 {_tone('le', 5)}. This app colours each tone, so "
    f"that the {_tone('first', 1)}, the {_tone('second', 2)}, the {_tone('third', 3)}, the "
    f"{_tone('fourth', 4)} and the {_tone('neutral', 5)} may be told apart at a glance."
)


IN_COMPANY = (
    "Tones are seldom heard alone, and in company each yields something to its neighbour. A third "
    "tone before any tone but another third sinks and does not rise again: keep it low, and save the "
    "full dip and climb for the end of a phrase, or for a word said with emphasis. Before another "
    "third tone it rises into a second. Of two fourth tones in succession, the first falls only half "
    "way, leaving the second room to fall in full. The neutral tone has no pitch of its own and "
    "borrows one from the syllable before: it is a little below the middle after a first tone, in "
    "the middle after a second, rather high after a third, and lowest of all after a fourth."
)

PAIRS_TEXT = (
    "Two syllables make twenty pairs of tones, since the first is never neutral, and each pair has a "
    "tune of its own that the ear may learn to know in words it has never met. The tones page "
    "(<b>T</b>) draws the twenty as they are said and plays a word of each; its questions use words "
    "you have not yet begun, so that memory cannot help you."
)

# pairs drawn beside IN_COMPANY, each with what it shows
COMPANY_PAIRS = [((3, 4), "third, then fourth"), ((3, 3), "third, then third"), ((4, 4), "fourth, then fourth"),
                 ((3, 5), "third, then neutral")]


def _numbers_table() -> str:
    rows = "".join(
        f"<tr><td style='padding:3px 18px 3px 0'>{_tone(written, tone)}</td>"
        f"<td style='padding:3px 18px 3px 0'><b>{typed}</b></td>"
        f"<td style='padding:3px 0; color:{t.MUTED}'>{name}</td></tr>"
        for written, typed, tone, name in [
            ("mā", "ma1", 1, "first tone"),
            ("má", "ma2", 2, "second tone"),
            ("mǎ", "ma3", 3, "third tone"),
            ("mà", "ma4", 4, "fourth tone"),
            ("ma", "ma5", 5, "neutral tone"),
        ]
    )
    return f"<table cellspacing='0'>{rows}</table>"


NUMBERS_RULES = (
    "<p>The number goes at the <b>end of the syllable</b>, after any n or ng, and not beside the "
    f"vowel that carries the mark: {_tone('hǎo', 3)} → <b>hao3</b>, {_tone('zhōng', 1)} → <b>zhong1</b>, "
    f"{_tone('nǐ', 3)}{_tone('hǎo', 3)} → <b>ni3hao3</b>. Spaces between syllables are a matter of taste.</p>"
    "<p>The letter ü is not on the keyboard, so <b>v</b> stands in for it: "
    f"{_tone('nǚ', 3)} → <b>nv3</b>, {_tone('lǜ', 4)} → <b>lv4</b>.</p>"
)

IN_THE_APP = (
    "<p>A reading test asks for the pinyin and the meaning of the characters shown, unless one or "
    "the other has been excused by the buttons under Tests on the home page. For 我 you type "
    "<b>wo3</b> and press Enter, then <b>I</b> and press Enter again. Pinyin without its numbers "
    "will not pass; but with Tones switched off the tones may be left out with impunity.</p>"
    "<p>A syllable written without a number is read as the neutral tone. The app, however, suspects "
    "a forgotten number rather than a neutral tone, and on the first Enter it outlines the box in "
    "ink and turns Check into Check anyway; a second Enter obliges it to judge the answer as it "
    "stands. Type a <b>5</b> for the neutral tone, and the second Enter is saved. Characters left "
    "unwritten on the pad are treated with the same suspicion, and outlined in the same way.</p>"
    "<p>Speech does not always keep the tones that pinyin writes. Of two third tones in succession "
    f"the first becomes a second ({_tone('nǐ', 3)} {_tone('hǎo', 3)} is said {_tone('ní', 2)} "
    f"{_tone('hǎo', 3)}), and 不 {_tone('bù', 4)} and 一 {_tone('yī', 1)} change before certain "
    "tones. Pinyin keeps the original, as the written law outlives the custom that departs from it, "
    "and the app accepts either.</p>"
    "<p>The Chinese themselves have no use for these numbers. They type <b>nihao</b> and choose 你好 "
    "from a list. The numbers are a learner's device, by which the tones may be written on any "
    "keyboard.</p>"
)


class PinyinHelp(QDialog):
    def __init__(self, speech=None, parent=None):
        super().__init__(parent)
        self.speech = speech
        self.setWindowTitle("Pinyin and tones")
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

        lay.addWidget(t.label("拼音", 30, family=t.SERIF_CJK))
        lay.addWidget(t.label("Pinyin, and the tones it marks", 18, bold=True))
        lay.addWidget(t.Prose(INTRO, 12.5))

        lay.addSpacing(6)
        lay.addWidget(t.section("The four tones"))
        lay.addWidget(t.Prose(TONES_TEXT, 12.5))
        tones = QHBoxLayout()
        tones.setSpacing(10)
        for tone in (1, 2, 3, 4):
            hanzi, syllable, meaning = TONE_EXAMPLES[str(tone)]
            cardw = t.ToneCard(tone, syllable, hanzi, meaning, HOW[tone])
            cardw.clicked.connect(self.play)
            tones.addWidget(cardw)
        lay.addLayout(tones)
        lay.addWidget(t.Prose(NEUTRAL, 12.5))

        lay.addSpacing(6)
        lay.addWidget(t.section("Tones in company"))
        lay.addWidget(t.Prose(IN_COMPANY, 12.5))
        pairs = QHBoxLayout()
        pairs.setSpacing(10)
        for (a, b), name in COMPANY_PAIRS:
            tile, tile_lay = t.frame("tile", margins=(10, 8, 10, 8), spacing=2)
            tile_lay.addWidget(t.PairLine(a, b, height=44))
            tile_lay.addWidget(t.label(name, 9.5, t.MUTED, align=Qt.AlignCenter))
            pairs.addWidget(tile)
        lay.addLayout(pairs)
        lay.addWidget(t.Prose(PAIRS_TEXT, 12.5))

        lay.addSpacing(6)
        lay.addWidget(t.section("Typing the tones as numbers"))
        box, box_lay = t.frame("tint", margins=(20, 14, 20, 14))
        box_lay.addWidget(t.label(_numbers_table(), 13))
        lay.addWidget(box)
        lay.addWidget(t.Prose(NUMBERS_RULES, 12.5))

        lay.addSpacing(6)
        lay.addWidget(t.section("How this app takes them"))
        lay.addWidget(t.Prose(IN_THE_APP, 12.5))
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
        for n in "1234":
            QShortcut(QKeySequence(n), self, activated=lambda tone=int(n): self.play(tone))
        if speech is not None:
            speech.prefetch([("tone", str(n)) for n in (1, 2, 3, 4, 5)])

    def play(self, tone: int) -> None:
        if self.speech is not None:
            self.speech.play("tone", str(tone))
