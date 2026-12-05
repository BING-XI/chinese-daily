"""
Scoring a test: the pinyin and meaning typed for a word shown in characters, and the characters written
for a word shown in pinyin, in meanings, or in both.

Each syllable of the pinyin is worth 1: a wrong initial takes off INITIAL_COST, a wrong final
FINAL_COST, and a wrong or missing tone TONE_COST. A tone counts as right only when the final is right
too, since it sits on the final's vowel. A syllable left out is worth nothing, and each syllable too
many counts as one worth nothing. The syllables typed are set against the word's by the alignment
that matches them best (pinyin.align), not one by one in order, so that "hao3" for zuìhǎo is its hǎo
with zuì left out (50%), not a wrong zuì with hǎo left out (0%). The pinyin's score is the mean over
the syllables. A misspelt
syllable typed with a tone of its own ("gon1" for gōng, pinyin.parse_typed) is scored the same way
against the word's syllable: there, the initial g right and the final on wrong.

The try's score is 1, less MEANING_COST for a wrong meaning and PINYIN_COST times the share of the
pinyin that was wrong, and at least 0. With the meaning right, a word of one syllable scores 57.5% with
the tone wrong or left out, 74.5% with the initial wrong (zi for zhi) and 32% with the final wrong; a
word of two syllables with one tone wrong scores 78.75%. Perfect pinyin with the meaning wrong scores
40%, a miss. A wrong tone keeps a word of up to four syllables under RIGHT. A nearly right meaning
(meaning.py) costs half of MEANING_COST: with perfect pinyin, 70%. A test that asks only for the pinyin
(of a word with no English gloss to check, or with the meanings not tested) scores as if the meaning
were right; one that asks only for the meaning (with the pinyin not tested) scores 1 for a right
meaning, ½ for a nearly right one and 0 for a wrong one.

A writing try scores its drawing's score (drawing.py), times what a reading try would keep for the
pinyin or meaning typed besides when the test showed only the other: written rightly from the pinyin
with the meaning wrong, it scores 40%.
"""

from __future__ import annotations

from . import pinyin as py

INITIAL_COST = 0.3
FINAL_COST = 0.3
TONE_COST = 0.5
MEANING_COST = 0.6
PINYIN_COST = 0.85
INITIALS = py.INITIALS
split = py.split_initial  # a toneless syllable as (initial, final)


def syllable_score(sc: py.SyllableCheck) -> float:
    if sc.typed is None or not sc.expected.base:
        return 0.0
    want, got = split(sc.expected.plain), split(sc.typed.plain)
    score = 1.0
    if got[0] != want[0]:
        score -= INITIAL_COST
    if got[1] != want[1]:
        score -= FINAL_COST + TONE_COST
    elif not sc.tone_ok:
        score -= TONE_COST
    return max(0.0, score)


def pinyin_score(check: py.CheckResult | None) -> float:
    """The share of the pinyin typed right, from 0 to 1."""
    if check is None or not check.readable or not check.syllables:
        return 0.0
    return sum(syllable_score(sc) for sc in check.syllables) / len(check.syllables)


def reading_score(check: py.CheckResult | None, meaning_ok: float, pinyin_asked: bool = True) -> float:
    """The score of a reading try, from 0 to 1; `meaning_ok` is 1 for a right meaning, ½ for a
    nearly right one and 0 for a wrong one (1 when the meaning wasn't asked for)."""
    if not pinyin_asked:
        return meaning_ok
    if check is not None and check.all_ok and meaning_ok >= 1:
        return 1.0
    wrong = MEANING_COST * (1 - meaning_ok) + PINYIN_COST * (1 - pinyin_score(check))
    return max(0.0, 1 - wrong)


def writing_score(drawing: float, check: py.CheckResult | None = None, pinyin_asked: bool = False,
                  meaning_ok: float = 1.0) -> float:
    """The score of a writing try, from 0 to 1: the drawing's score, times what is left after the
    costs of the pinyin (when it was asked) and of a meaning not right."""
    wrong = MEANING_COST * (1 - meaning_ok) + (PINYIN_COST * (1 - pinyin_score(check)) if pinyin_asked else 0)
    return drawing * max(0.0, 1 - wrong)
