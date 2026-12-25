"""Scoring tests (grading.py)."""

import pytest

from chinese_daily import pinyin as py
from chinese_daily.grading import pinyin_score, reading_score, split, writing_score
from chinese_daily.memory import missed, right


def score(expected: str, typed: str, meaning_ok: bool = True) -> float:
    return reading_score(py.check(expected, typed) if typed else None, meaning_ok)


@pytest.mark.parametrize("plain, parts", [("zhong", ("zh", "ong")), ("an", ("", "an")), ("er", ("", "er")),
                                          ("n", ("", "n")), ("wo", ("w", "o")), ("si", ("s", "i"))])
def test_a_syllable_splits_into_its_initial_and_final(plain, parts):
    assert split(plain) == parts


@pytest.mark.parametrize("expected, typed, meaning_ok, want", [
    ("wǒ", "wo3", True, 1.0),
    ("wǒ", "wo4", True, 0.575),  # the tone wrong
    ("wǒ", "wo", True, 0.575),  # no tone given
    ("zhī", "zi1", True, 0.745),  # the initial wrong
    ("wǒ", "wa3", True, 0.32),  # the final wrong, so the tone doesn't count either
    ("nǐ hǎo", "ni3 hao4", True, 0.7875),  # one tone of two
    ("nǐ hǎo", "ni3 hao3", False, 0.4),  # the meaning wrong
    ("wǒ", "", True, 0.15),  # no pinyin
    ("wǒ", "ni4", False, 0.0),
])
def test_each_part_of_the_answer_counts(expected, typed, meaning_ok, want):
    assert score(expected, typed, meaning_ok) == pytest.approx(want)


def test_a_syllable_too_many_counts_as_one_wrong():
    assert pinyin_score(py.check("nǐ hǎo", "ni3 hao3 ma")) == pytest.approx(2 / 3)


def test_tone_sandhi_is_right():
    assert score("nǐ hǎo", "ni2 hao3") == 1 and score("bù shì", "bu2 shi4") == 1


def test_a_wrong_tone_is_never_right_in_a_word_of_up_to_four_syllables():
    assert not right(score("yī lù píng ān", "yi1 lu4 ping2 an4"))
    assert score("yī lù píng ān", "yi1 lu4 ping2 an4") == pytest.approx(1 - 0.85 * 0.5 / 4)


def test_a_wrong_meaning_is_a_miss_and_a_wrong_tone_is_not():
    assert missed(score("wǒ", "wo3", meaning_ok=False))
    assert not missed(score("wǒ", "wo4")) and not right(score("wǒ", "wo4"))


def test_a_nearly_right_meaning_is_neither_right_nor_a_miss():
    nearly = score("yǒude", "you3de5", meaning_ok=0.5)
    assert nearly == pytest.approx(0.7) and not right(nearly) and not missed(nearly)
    assert writing_score(1, meaning_ok=0.5) == pytest.approx(0.7)


def test_a_writing_try_loses_what_a_reading_try_would_for_the_part_typed():
    assert writing_score(0.95) == 0.95  # pinyin and meanings shown
    assert writing_score(1, meaning_ok=False) == pytest.approx(0.4)  # from the pinyin, meaning wrong
    tone_wrong = writing_score(1, py.check("wǒ", "wo4"), pinyin_asked=True)  # from the meaning
    assert tone_wrong == pytest.approx(1 - 0.85 * 0.5) and not right(tone_wrong)
    assert writing_score(0.5, py.check("wǒ", "wo3"), pinyin_asked=True) == 0.5


def test_with_tones_not_tested_a_tone_typed_wrong_or_left_out_costs_nothing():
    for typed in ("ni4 hao", "ni hao", "ni3 hao3"):
        res = py.check("nǐ hǎo", typed, tones=False)
        assert res.all_ok and reading_score(res, 1) == 1
    assert score("nǐ hǎo", "ni4 hao3") < 1  # with tones tested
    res = py.check("nǐ hǎo", "li3 hao3", tones=False)  # a wrong sound still costs as before
    assert not res.all_ok and reading_score(res, 1) == score("nǐ hǎo", "li3 hao3")


def test_a_test_of_the_meaning_alone_scores_by_the_meaning():
    assert [reading_score(None, m, pinyin_asked=False) for m in (1, 0.5, 0)] == [1, 0.5, 0]


def test_wrong_final_does_not_charge_tone_cost_when_tones_are_off():
    with_tones = pinyin_score(py.check("wǒ", "wa3", tones=True))
    without_tones = pinyin_score(py.check("wǒ", "wa3", tones=False))
    assert with_tones == pytest.approx(0.2)  # FINAL_COST + TONE_COST
    assert without_tones == pytest.approx(0.7)  # FINAL_COST only
    assert pinyin_score(py.check("nǐ hǎo", "ni3r hao3r")) < 1.0
