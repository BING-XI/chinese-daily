"""Typed English meanings against real dictionary glosses."""

from chinese_daily import meaning as m

DE = ["of; ~'s (possessive particle)", "(used after an attribute when it modifies a noun)",
      "(used at the end of a declarative sentence for emphasis)"]
LE = ["(completed action marker)", "(modal particle indicating change of state, situation now)",
      "(modal particle intensifying preceding clause)"]
WO = ["I; me; my"]
NI = ["you (informal, as opposed to courteous 您 (nín))"]
SHI = ["to be (followed by substantives only)", "correct; right; true",
       "(respectful acknowledgement of a command) very well", "(adverb for emphatic assertion)"]
ZAI = ["to exist; to be alive", "(of sb or sth) to be (located) at",
       "(used before a verb to indicate an action in progress)"]
HAO = ["good", "appropriate; proper", "all right!", "(before a verb) easy to"]
CHI = ["to eat; to consume", "to eat at (a cafeteria etc)", "to eradicate; to destroy", "to absorb"]
XUESHENG = ["student", "schoolchild"]
ZHONGGUO = ["China"]
YOU = ["to have; there is", "(bound form) having; with; -ful; -ed; -al (as in 有意 (yǒu yì) intentional)"]


def ok(meanings, *answers):
    for a in answers:
        assert m.check(meanings, a), a


def wrong(meanings, *answers):
    for a in answers:
        assert not m.check(meanings, a), a


def test_single_word_glosses():
    ok(WO, "I", "me", "my", "Me!", " my ")
    wrong(WO, "you", "", "mine")
    ok(NI, "you", "You")
    wrong(NI, "I", "courteous", "informal")
    ok(ZHONGGUO, "China", "china", "Chnia")
    wrong(ZHONGGUO, "Chinese", "Japan")


def test_glosses_in_brackets():
    ok(DE, "of", "possessive", "possessive particle")
    wrong(DE, "particle", "noun", "end")
    ok(LE, "completed action", "completed", "change of state")
    wrong(LE, "particle", "now", "past")


def test_verbs_and_forms():
    ok(SHI, "to be", "be", "is", "are", "right", "correct", "very well")
    wrong(SHI, "to", "yes", "wrong")
    ok(CHI, "eat", "to eat", "eating", "eats", "eat food", "consume", "destroy")
    wrong(CHI, "drink", "not eat", "food")
    ok(ZAI, "exist", "at", "located", "to be located at", "alive")
    ok(YOU, "to have", "have", "has", "there is")
    wrong(YOU, "ful", "ed")


def test_typos_and_plurals():
    ok(XUESHENG, "student", "students", "studnet", "schoolchild")
    wrong(XUESHENG, "teacher", "school")
    ok(HAO, "good", "proper", "easy", "all right", "appropriate", "apropriate")
    wrong(HAO, "bad", "well")


def test_senses():
    assert "possessive particle" in m.senses(DE)
    assert "be located at" in m.senses(ZAI) and "be at" in m.senses(ZAI)
    assert m.senses(NI) == ["you"]


def test_plain_meanings_drop_grammar_jargon():
    assert m.plain(LE) == []
    assert m.plain(DE) == ["of; 's"]
    assert m.plain(SHI)[:2] == ["to be", "correct; right; true"]
    assert m.plain(YOU) == ["to have; there is", "having; with"]
    assert m.plain(NI) == ["you"]
    assert m.plain(["road 条 (tiáo))", "line (bus etc)"]) == ["road", "line (bus etc)"]
    assert m.plain(["(specifier) that; the; those (colloquial pr. [nei4])"]) == ["that; the; those"]
    assert m.plain(["to know", "also pr. [zhi1dao5]"]) == ["to know"]
    assert m.plain(["-ly"]) == ["-ly"]
    assert m.plain(["you, second person pronoun"]) == ["you"]
    assert m.plain(["plural marker for pronouns, and nouns referring to individuals"]) == []


HAIYOU = ["there still remain(s); there is (or are) still", "in addition"]
YOUDE = ["(there are) some (who are...)", "some (exist)"]


def test_part_of_a_sense_or_a_characters_meaning_is_nearly_right():
    assert m.grade(HAIYOU, "still") == 1  # half of "there is still"
    assert m.grade(HAIYOU, "remain") == m.NEARLY == m.grade(HAIYOU, "still exist")
    assert m.grade(HAIYOU, "not remain") == 0 and m.grade(HAIYOU, "have") == 0
    assert m.grade(YOUDE, "some people") == 1
    assert m.grade(YOUDE, "to have") == 0 and m.grade(YOUDE, "to have", [YOU]) == m.NEARLY  # 有
    assert m.grade(YOUDE, "", [YOU]) == 0


# ---------------------------------------------------------------- several uses
KAN_USES = [["to look at; to watch", "see", "view", "look"], ["to read", "read a book"], ["to visit; to call on"]]
KAN = [a for use in KAN_USES for a in use]
ZHENDE_USES = [["really; truly", "indeed", "honestly"], ["true; real", "genuine"]]
ZHENDE = [a for use in ZHENDE_USES for a in use]
ZHONG_USES = [["middle; centre", "center", "central"], ["in; among; during", "within"]]
ZHONG = [a for use in ZHONG_USES for a in use] + ["OK; all right"]  # a dictionary sense left out of the uses


def test_each_meaning_box_of_a_word_with_several_uses_must_name_a_different_one():
    assert m.grade_boxes(KAN, ["look", "read"], KAN_USES) == ([1, 1], set())
    assert m.grade_boxes(KAN, ["read", "watch"], KAN_USES) == ([1, 1], set())  # in any order
    assert m.grade_boxes(KAN, ["look", "read", "visit"], KAN_USES) == ([1, 1, 1], set())
    assert m.grade_boxes(KAN, ["watch", ""], KAN_USES) == ([1, 0], set())  # a box left empty
    assert m.grade_boxes(KAN, ["", "watch"], KAN_USES) == ([0, 1], set())
    assert m.grade_boxes(KAN, ["look", "see"], KAN_USES) == ([1, 0], {1})  # two words for one use
    assert m.grade_boxes(KAN, ["look", "eat"], KAN_USES) == ([1, 0], set())
    assert m.grade_boxes(KAN, ["eat", "drink"], KAN_USES) == ([0, 0], set())


def test_a_box_is_marked_as_a_meaning_test_of_one_box_would_be():
    assert m.grade_boxes(KAN, ["look"], KAN_USES) == ([1], set())
    assert m.grade_boxes(HAO, ["good"]) == ([1], set())
    assert m.grade_boxes(CHI, ["consume"]) == ([m.grade(CHI, "consume")], set())
    assert m.grade_boxes(HAIYOU, ["remain", "still"]) == ([m.NEARLY, 1], set())  # nearly right keeps its half


def test_a_wrong_guess_in_a_box_takes_a_use_away():
    """One box may hold several meanings, with semicolons or commas between them."""
    assert m.grade_box(KAN, "look; read", KAN_USES) == 1
    assert m.grade_box(KAN, "watch, see", KAN_USES) == 1
    assert m.grade_box(KAN, "look; read; eat", KAN_USES) == 1
    assert m.grade_box(KAN, "look; eat", KAN_USES) == m.NEARLY
    assert m.grade_box(KAN, "eat; drink", KAN_USES) == 0
    assert m.grade_boxes(KAN, ["look; eat", "read"], KAN_USES) == ([m.NEARLY, 1], set())


def test_a_meaning_a_use_lists_word_for_word_belongs_to_that_use():
    """The loose matching of word forms takes "really" for "real"; "really" is the first use's."""
    assert m.grade_boxes(ZHENDE, ["really", "truly"], ZHENDE_USES) == ([1, 0], {1})
    assert m.grade_boxes(ZHENDE, ["really", "true"], ZHENDE_USES) == ([1, 1], set())


def test_a_right_meaning_outside_the_uses_counts_as_one_more_once():
    assert m.grade_boxes(ZHONG, ["middle", "all right"], ZHONG_USES) == ([1, 1], set())
    assert m.grade_boxes(ZHONG, ["ok", "all right"], ZHONG_USES) == ([1, 0], {1})


def test_more_uses_are_asked_for_as_a_word_is_learned(tmp_path):
    from datetime import timedelta

    import pytest

    from chinese_daily.paths import CONTENT_DB
    from chinese_daily.store import USES_AT, Store

    if not CONTENT_DB.exists():
        pytest.skip("run tools/build_content.py first")
    store = Store(progress_path=tmp_path / "p.sqlite")
    kan = store.word("L1-0192")  # 看: to look at, to read, to visit (content/plain_meanings.toml)
    assert len(kan.uses) == 3 and store.uses_required(kan) == 1
    for days, want in ((USES_AT[0] - 1, 1), (USES_AT[0], 2), (USES_AT[1], 3), (USES_AT[1] + 5, 3)):
        store.learn(kan.id, store.study_day() - timedelta(days=1), days=days)
        assert store.uses_required(kan) == want, days
    wo = store.word("L1-0380")  # 我 has one use
    store.learn(wo.id, store.study_day(), days=10)
    assert store.uses_required(wo) == 1
