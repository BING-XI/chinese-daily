"""Scoring functions for reading and writing attempts.

Computes syllable-level pinyin scores (initial, final, and tone penalties) and combines them with
meaning or drawing scores. See docs/reading.md and docs/writing.md for the scoring rules."""

from __future__ import annotations

from . import pinyin as py

INITIAL_COST = 0.3
FINAL_COST = 0.3
TONE_COST = 0.5
MEANING_COST = 0.6
PINYIN_COST = 0.85
INITIALS = py.INITIALS
split = py.split_initial  # a toneless syllable as (initial, final)


def syllable_score(sc: py.SyllableCheck, tones: bool = True) -> float:
    if sc.typed is None or not sc.expected.base:
        return 0.0
    want, got = split(sc.expected.base), split(sc.typed.base)
    score = 1.0
    if got[0] != want[0]:
        score -= INITIAL_COST
    if got[1] != want[1]:
        score -= FINAL_COST + (TONE_COST if tones else 0.0)
    elif tones and not sc.tone_ok:
        score -= TONE_COST
    return max(0.0, score)


def pinyin_score(check: py.CheckResult | None) -> float:
    """The share of the pinyin typed right, from 0 to 1."""
    if check is None or not check.readable or not check.syllables:
        return 0.0
    return sum(syllable_score(sc, check.tones_tested) for sc in check.syllables) / len(check.syllables)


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
