"""Notes on syllables a word says differently from its characters' own readings.

The etymology panel gives each character's own reading, so a word that says a character another
way gets a note under that character:

- a syllable in the neutral tone, which a character takes when it is unstressed ("bu" in 是不是,
  where 不 on its own is bù);
- another reading of the character (cháng in 长城, where 长 is listed as zhǎng);
- a tone change that speech makes and pinyin doesn't write: 不 is said bú before a fourth tone,
  一 is said yí before a fourth tone and yì before the others, and a third tone before another
  third tone is said as a second tone.

Each of these is a `Change` under one of the RULES, which the lesson's tone explainers and tone
questions teach (session.py). A syllable in the neutral tone that is the character's own reading
(们 in 我们) is a change under the neutral-tone rule too, whose note the etymology panel leaves
out.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from . import pinyin as py

NUMERALS = set("零〇一二三四五六七八九十百千万亿两第")
DATES = set("月号")  # 一月, 一号: 一 keeps its tone in dates


def syllables(hanzi: str, pinyin: str) -> list[py.Syllable] | None:
    """The word's syllables, one for each character, or None if they don't line up. A final 儿
    said as an r gets the syllable er with no tone."""
    try:
        sylls = py.split_marked(pinyin)
    except ValueError:
        return None
    if len(sylls) == len(hanzi) - 1 and hanzi.endswith("儿"):
        sylls = sylls + [py.Syllable("er", None)]
    return sylls if len(sylls) == len(hanzi) else None


def _readings(listed: str) -> list[py.Syllable]:
    out = []
    for r in listed.split(","):
        try:
            sylls = py.split_marked(r.strip())
        except ValueError:
            continue
        if len(sylls) == 1:
            out.append(sylls[0])
    return out


SKIP_GLOSS = re.compile(
    r"(CL:|surname|(old |archaic |unofficial |erhua |Japanese |Korean )?variant of|see |used in|also written|"
    r"also pr\.|abbr\.|Taiwan pr|\((Tw|dialect|literary|archaic|old|onom\.)\))"
)


KINDS = ("measure word", "particle", "suffix")
FRAGMENT = re.compile(r'["\[\]()]|[\u3400-\u9fff]')  # quotes, brackets or characters: not a gloss  # glosses that say what a word is, not what it means


def short_gloss(d: str) -> str:
    """A dictionary definition cut to its first meaning, or "" if it isn't one fit to show."""
    if SKIP_GLOSS.match(d):
        return ""
    if d.startswith("classifier for"):
        return "measure word"
    if "particle" in d or "marker" in d:
        return "particle"
    if re.match(r"\(?(noun |verb |diminutive )?suffix", d):
        return "suffix"
    d = re.split(r"[;:]", re.sub(r"\s*\([^)]*\)\s*", " ", d))[0].strip(" ~")
    if FRAGMENT.search(d):  # a piece of a longer note (的: '" or 新的[xin1 de5] "new one")')
        return ""
    return d if 0 < len(d) <= 30 else ""


def glosses(defs: list[str], most: int = 3) -> list[str]:
    """The first few short meanings among a word's or a reading's definitions."""
    out: list[str] = []
    for d in defs:
        g = short_gloss(d)
        if g and g not in out:
            out.append(g)
    return out[:most]


def _when(gloss: str) -> str:
    if gloss in KINDS:
        return f"when it is a {gloss}"
    return f"when it means ‘{gloss}’"


# The rules a tone explainer teaches: each one's name and what it says.
RULES = {
    "neutral": (
        "The neutral tone",
        "The neutral tone is short, light and written without a mark.\n"
        "Its pitch depends on the previous syllable: low after fourth, high after third, "
        "moderately high after second, and only slightly higher after first.\n"
        "It's used for:\n"
        "- particles and suffixes such as 们, 么 and 的\n"
        "- the second syllable of many common two-syllable words, such as 时候 and 东西\n"
        "- the second instance of a doubled syllable\n"
        "- 不 in a yes-or-no question (是不是)"),
    "bu": (
        "不 before a fourth tone",
        "不 is bù, in the fourth tone. Before another fourth tone it is said bú, in the second tone, lest "
        "two falling tones collide. It is usually written bù, and the tests accept either."),
    "yi": (
        "The tones of 一",
        "一 is yī, in the first tone, when it stands alone, when counting, in numbers such as 十一 and in "
        "dates. Before a fourth tone it is said yí, and before the other tones yì. It is usually written "
        "yī, and the tests accept either."),
    "third": (
        "Two third tones",
        "Two third tones in succession make the first a second: 你好 nǐ hǎo is said ní hǎo. It is still "
        "written with the third tone, and the tests accept either."),
    "reading": (
        "Characters with more than one reading",
        "Just as multiple characters can have the same pinyin, one character can have multiple readings, "
        "usually with a different meaning for each. For example, 长 is cháng in 很长 (‘very long’), but "
        "zhǎng in 长大 (‘to grow up’)."),
}


def rule_html(text: str) -> str:
    """A rule's text as rich text, with lines beginning "- " shown as a list."""
    out: list[str] = []
    items: list[str] = []

    def flush() -> None:
        if items:
            # the bullets in a column of their own: Qt's own list (<ul>) set each against its text, and
            # a line that ran on began under the text, not under the bullet (until 5 December 2026)
            rows = "".join(f"<tr><td width=22 valign=top>•</td><td style='padding-bottom:4px'>{html.escape(i)}</td></tr>"
                           for i in items)
            out.append(f"<table cellspacing=0 cellpadding=0 style='margin-left:6px; margin-top:4px'>{rows}</table>")
            items.clear()

    for line in text.splitlines():
        line = line.strip()
        if line.startswith("- "):
            items.append(line[2:])
            continue
        flush()
        if line:
            out.append(f"<p>{html.escape(line)}</p>")
    flush()
    return "".join(out) or html.escape(text)



@dataclass
class Change:
    """A syllable a word says otherwise than its character on its own, or in the neutral tone."""

    index: int  # the syllable's place in the word, and its character's
    rule: str  # one of RULES
    said: int  # the tone it is said with: 1 to 4, or 5 for the neutral tone
    note: str  # how the word says it and why
    own: bool = False  # a neutral tone that is the character's own reading: no note in the etymology panel


def _light(hanzi: str, c: str, written: str, readings: dict[str, list[str]]) -> str:
    """The note for a syllable in the neutral tone that is the character's own reading, from the
    character's readings in the dictionary with their short meanings."""
    if not any(gl and r != written and py.tone_of(r) != py.NEUTRAL for r, gl in readings.items()):
        return f"{c} has no tone of its own; in {hanzi} it is said {written}, in the neutral tone."
    kind = next((g for g in readings.get(written, []) if g in KINDS), "")
    if kind:
        return f"In {hanzi}, {c} is a {kind}, and a {kind} is usually said in the neutral tone: here it is said {written}."
    return f"In {hanzi}, {c} is said {written}, in the neutral tone, which is its usual reading."


def notes(hanzi: str, pinyin: str, listed: dict[str, str],
          readings: dict[str, dict[str, list[str]]]) -> list[tuple[str, str]]:
    """(character, note) for each character the word says differently from its own reading."""
    return [(hanzi[ch.index], ch.note) for ch in changes(hanzi, pinyin, listed, readings) if not ch.own]


def changes(hanzi: str, pinyin: str, listed: dict[str, str],
            readings: dict[str, dict[str, list[str]]]) -> list[Change]:
    """Each syllable the word says differently from its character's own reading, and each syllable
    of a word of two or more in the neutral tone.

    `listed` gives each character's own readings as the etymology panel shows them ("le, liǎo"),
    and `readings` each character's readings in the dictionary with their short meanings
    ({"cháng": ["long"], "zhǎng": ["chief", "to grow"]}). Two readings with the same list of
    meanings are one word said two ways."""
    sylls = syllables(hanzi, pinyin)
    if sylls is None:
        return []
    word = hanzi if len(hanzi) > 1 else "this word"
    out: list[Change] = []
    for i, (c, s) in enumerate(zip(hanzi, sylls)):
        own = _readings(listed.get(c, ""))
        if not own or s.tone is None:
            continue
        written = py.mark(s.plain, s.tone)  # without the r of erhua
        if any(r.plain == s.plain and r.tone == s.tone for r in own):
            spoken = _spoken(hanzi, sylls, i)
            if spoken:
                out.append(Change(i, *spoken))
            elif s.tone == py.NEUTRAL and len(hanzi) > 1:
                out.append(Change(i, "neutral", py.NEUTRAL, _light(hanzi, c, written, readings.get(c, {})), own=True))
            continue
        usual = next((r for r in own if r.plain == s.plain), own[0]).marked()
        if s.tone == py.NEUTRAL and len(hanzi) > 1:
            meant = ",".join(r for r, gl in readings.get(c, {}).items() if gl)  # not 上 shǎng, only in 上声
            toned = {r.tone for r in own + _readings(meant) if r.plain == s.plain and r.tone != py.NEUTRAL}
            # "instead of fā" only when the character says this sound with one tone (发 is fā and fà)
            instead = f" instead of {usual}" if len(toned) == 1 else ""
            if not toned:  # another sound too: 和 is huo in 暖和
                note = f"In {hanzi}, {c} is read {written}, in the neutral tone, where the character alone is {usual}."
            elif c in "不没" and 0 < i < len(hanzi) - 1 and hanzi[i - 1] == hanzi[i + 1]:
                a = hanzi[i - 1]
                note = (f"{hanzi} asks a yes-or-no question by putting {c} between {a} and {a}; that {c} carries "
                        f"no stress, so it is said {written}, in the neutral tone{instead}.")
            elif i > 0 and hanzi[i - 1] == c:
                note = (f"In {hanzi}, the second {c} is unstressed, as the second of a doubled syllable usually "
                        f"is, and is said {written}, in the neutral tone{instead}.")
            else:
                note = f"In {hanzi}, {c} is unstressed and is said {written}, in the neutral tone{instead}."
            out.append(Change(i, "neutral", py.NEUTRAL, note))
        else:
            meanings = readings.get(c, {})
            mine, theirs = meanings.get(written, []), meanings.get(usual, [])
            here = mine[0] if mine else ""
            there = next((g for g in theirs if g not in mine), "")
            if mine and mine == theirs:
                note = f"{c} may be read {written} or {usual}, with no change of meaning; {word} uses {written}."
            elif here and there:
                note = f"{c} is read {written} {_when(here)}, and {usual} {_when(there)}; {word} uses {written}."
            elif len(hanzi) > 1:
                note = f"In {hanzi}, {c} is read {written}, not {usual}."
            else:
                note = f"As a word on its own, {c} is read {written}, not {usual}."
            out.append(Change(i, "reading", s.tone, note))
    return out


def _spoken(hanzi: str, sylls: list[py.Syllable], i: int) -> tuple[str, int, str] | None:
    """A tone change speech makes to the i-th syllable that the pinyin doesn't write: its rule,
    the tone it is said with, and the note."""
    c, s = hanzi[i], sylls[i]
    nxt = sylls[i + 1] if i + 1 < len(sylls) else None
    if nxt is None or nxt.tone not in (1, 2, 3, 4):
        return None
    if c == "不" and s.plain == "bu" and s.tone == 4 and nxt.tone == 4:
        return "bu", 2, f"Before a fourth tone, 不 is said bú; in {hanzi} it is said bú, though it is written bù."
    if c == "一" and s.plain == "yi" and s.tone == 1:
        if (i and hanzi[i - 1] in NUMERALS) or hanzi[i + 1] in NUMERALS or hanzi[i + 1] in DATES:
            return None
        said = "yí" if nxt.tone == 4 else "yì"
        return "yi", py.tone_of(said), (f"一 is said yí before a fourth tone and yì before the rest; in "
                                       f"{hanzi} it is said {said}, though it is written yī.")
    before = sylls[i - 1].tone if i else None
    after = sylls[i + 2].tone if i + 2 < len(sylls) else None
    if s.tone == 3 and nxt.tone == 3 and before != 3 and after != 3:
        said = py.mark(s.base, 2)
        return "third", 2, (f"A third tone before another third is said as a second; in {hanzi}, {c} is "
                            f"said {said}, though it is written {s.marked()}.")
    return None
