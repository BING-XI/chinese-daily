"""A short guide to pinyin, the tones, and typing tones as numbers."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout

from . import theme as t
from .tts import TONE_EXAMPLES
from .widgets import InfoDialog


def _tone(text: str, tone: int) -> str:
    return f"<span style='color:{t.TONE_COLOURS[tone]}'>{text}</span>"


INTRO = (
    "Chinese is written in characters, which do not spell out their pronunciation directly, even when a "
    "sound component gives a hint. Pinyin writes those sounds in Latin letters using the standard system "
    "adopted in China in 1958. Each character corresponds to a single syllable, so 你好 is pronounced "
    f"{_tone('nǐ', 3)} {_tone('hǎo', 3)}. New words are introduced with their pinyin so you do not have to "
    "guess how they sound, while tests train you to recognise the characters themselves."
)

TONES_TEXT = (
    "Each syllable is spoken with a tone, which is a distinct pitch contour. The tone is part of the word "
    "itself: saying the same syllable with a different tone produces a different word. The mark over the "
    "vowel shows which tone to use. The four main tones are shown below; click any card, or press 1 to 4, "
    "to hear it."
)

HOW = {
    1: "high and level",
    2: "rising, like a puzzled \"huh?\"",
    3: "low; it dips and rises in isolation, though in speech it usually stays low",
    4: "falling sharply, like a firm \"No!\"",
}

NEUTRAL = (
    "There is also a fifth, neutral tone, which is short, unstressed, and written without a tone mark: "
    f"吗 {_tone('ma', 5)}, 的 {_tone('de', 5)}, and 了 {_tone('le', 5)}. This app colours each tone so you "
    f"can tell the {_tone('first', 1)}, {_tone('second', 2)}, {_tone('third', 3)}, {_tone('fourth', 4)}, "
    f"and {_tone('neutral', 5)} tones apart at a glance."
)

IN_COMPANY = (
    "Tones are rarely heard in isolation, and neighbouring tones affect each other. A third tone before any "
    "tone except another third drops low and stays low; the full dip and rise happens mainly at the end of a "
    "phrase or under emphasis. Before another third tone, the first rises like a second tone. When two "
    "fourth tones follow each other, the first falls only halfway so the second has room to fall fully. The "
    "neutral tone has no fixed pitch of its own and takes its height from the syllable before it: slightly "
    "below the middle after a first tone, near the middle after a second, high after a third, and low after "
    "a fourth."
)

PAIRS_TEXT = (
    "Because a first syllable is never neutral, two-syllable words form twenty tone pairs, each with its own "
    "melody that you can learn to recognise even in unfamiliar words. The Tones page (<b>T</b>) draws all "
    "twenty pairs as they are spoken and lets you hear and practise them on words you have not learned yet, "
    "so your ear does the work rather than your memory."
)

COMPANY_PAIRS = [
    ((3, 4), "third, then fourth"),
    ((3, 3), "third, then third"),
    ((4, 4), "fourth, then fourth"),
    ((3, 5), "third, then neutral"),
]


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
            ("ma", "ma5 (or ma0)", 5, "neutral tone"),
        ]
    )
    return f"<table cellspacing='0'>{rows}</table>"


NUMBERS_RULES = (
    "<p>Type the tone number at the <b>end of each syllable</b>, after any n or ng, rather than next to the "
    f"marked vowel: {_tone('hǎo', 3)} → <b>hao3</b>, {_tone('zhōng', 1)} → <b>zhong1</b>, "
    f"{_tone('nǐ', 3)}{_tone('hǎo', 3)} → <b>ni3hao3</b>.</p>"
    "<p>Because ü is not on most keyboards, type <b>v</b> in its place: "
    f"{_tone('nǚ', 3)} → <b>nv3</b>, {_tone('lǜ', 4)} → <b>lv4</b>.</p>"
)

IN_THE_APP = (
    "<p>In a reading test, each syllable has its own box with a tone box beside it. Typing a tone number "
    "(<b>1</b> to <b>4</b>, or <b>0</b> or <b>5</b> for the neutral tone) fills the tone box and moves on to "
    "the next syllable. Pressing <b>Space</b> or an apostrophe advances to the next syllable box without a "
    "tone, and letters typed after the last tone number flow straight into the meaning box. For 我, you can "
    "type <b>wo3</b>, press Enter (or keep typing), enter <b>I</b>, and press Enter again. With Tones switched "
    "off on the home page, the tone boxes are hidden and tone digits simply advance to the next syllable.</p>"
    "<p>An empty tone box counts as the neutral tone when checked. If a syllable matches a toned word but "
    "its tone box is empty, the first Enter outlines the box in ink and changes Check to Check anyway so "
    "you do not submit a forgotten tone by mistake; a second Enter checks the answer as it stands. Neutral "
    "syllables such as 的 or 吗 do not trigger that prompt, though you can still type <b>0</b> or <b>5</b>. "
    "Unwritten characters on the writing pad are flagged in the same way.</p>"
    "<p>Spoken Chinese sometimes shifts tones away from their dictionary form: the first of two third tones "
    f"becomes a second ({_tone('nǐ', 3)} {_tone('hǎo', 3)} is spoken {_tone('ní', 2)} {_tone('hǎo', 3)}), "
    f"and 不 {_tone('bù', 4)} and 一 {_tone('yī', 1)} shift before certain tones. Pinyin writes the base "
    "tone rather than the spoken change, and the app accepts either.</p>"
    "<p>Native speakers do not type tone numbers: they type <b>nihao</b> and choose 你好 from a candidate "
    "list. Tone numbers are simply a convenient way for learners to enter tones on any keyboard.</p>"
)


class PinyinHelp(InfoDialog):
    def __init__(self, speech=None, parent=None):
        super().__init__("Pinyin and tones", parent)
        self.speech = speech
        lay = self.body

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

        for n in "1234":
            QShortcut(QKeySequence(n), self, activated=lambda tone=int(n): self.play(tone))

    def play(self, tone: int) -> None:
        if self.speech is None:
            return
        try:
            self.speech.play("tone", str(tone), human_only=True)
        except TypeError:
            self.speech.play("tone", str(tone))
