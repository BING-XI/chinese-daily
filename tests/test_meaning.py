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


def test_a_meaning_splits_at_its_semicolons_outside_brackets():
    assert m.split_meaning("to like; to be fond of;  to take pleasure in;") == [
        "to like", "to be fond of", "to take pleasure in"]
    within = 'to begin (with ...) (as in 从 + {noun} + 入手: "to begin with {noun}; to take {noun} as one\'s start")'
    assert m.split_meaning(within) == [within]  # 入手's
    assert m.split_meaning("") == []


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


JIU = ["old", "opposite: new 新", "former", "worn (with age)"]  # 旧


def test_a_note_naming_the_opposite_is_neither_shown_nor_taken():
    assert m.plain(JIU) == ["old", "former", "worn (with age)"]
    assert m.grade(JIU, "old") == 1 and m.grade(JIU, "new") == 0


WAN, YI, MAO, JIN = ["ten thousand", "a great number"], ["100 million"], ["hair", "ten cents"], \
    ["weight equal to 500 g", "catty"]  # 万, 亿, 毛 (with the answer content/plain_meanings.toml adds), 斤


def test_a_number_is_the_numbers_typed_and_never_half_of_a_meaning():
    for wrong in ("ten", "thousand", "10", "1000"):
        assert m.grade(WAN, wrong) == 0, wrong  # until 2026-12-05 "ten" and "thousand" were right
    for right in ("ten thousand", "10 thousand", "10000", "10,000"):
        assert m.grade(WAN, right) == 1, right
    assert m.grade(YI, "million") == 0 and m.grade(YI, "100") == 0
    assert m.grade(YI, "hundred million") == 1 and m.grade(YI, "a hundred million") == 1
    assert m.grade(MAO, "ten") == 0 and m.grade(MAO, "cents") == m.NEARLY
    assert m.grade(MAO, "ten cents") == 1 and m.grade(MAO, "10 cents") == 1
    assert m.grade(JIN, "500 g") == 1 and m.grade(JIN, "500 grams") == m.NEARLY and m.grade(JIN, "500") == 0
    assert m.grade(["two", "both"], "2") == 1 and m.grade(["as one wishes"], "wishes") == 1  # "one" is a word


KUAI = ["lump; chunk; piece", "classifier for pieces of cloth, cake, soap etc",
        "(coll.) classifier for money and currency units"]  # 块
LIANG = ["classifier for vehicles"]  # 辆
BEI = ["cup", "trophy cup", "classifier for certain containers of liquids: glass, cup"]  # 杯
BA = ["to hold; to grasp", "classifier: handful, bundle, bunch"]  # 把
MEI = ["classifier for small objects: coins, badges, rings"]  # 枚
KOU = ["mouth", "classifier for things with mouths (people, domestic animals, cannons, wells etc)"]  # 口


def test_what_a_measure_word_counts_is_a_meaning_only_with_the_measure_word_named():
    for right in ("for counting cake", "measure word for cake", "classifier for cake", "for cake", "MW for cake", "piece"):
        assert m.grade(KUAI, right) == 1, right
    for nearly in ("cake", "soap", "money"):  # until 2026-12-05 "cake" and "soap" were right
        assert m.grade(KUAI, nearly) == m.NEARLY, nearly
    assert m.grade(LIANG, "measure word for vehicles") == 1 and m.grade(LIANG, "polite measure word for vehicles") == 1
    assert m.grade(LIANG, "vehicles") == m.NEARLY and m.grade(LIANG, "measure words") == 0
    assert m.grade(["book"], "measure word for books") < 1  # 书 is no measure word
    assert m.grade(BEI, "glass") == 1 and m.grade(BA, "handful") == 1  # English words for it, after a colon
    assert m.grade(MEI, "coins") == m.NEARLY and m.grade(MEI, "for coins") == 1  # plurals: things counted


def test_a_measure_words_gloss_is_shown_as_what_it_counts():
    assert m.plain(KUAI) == ["lump; chunk; piece", "for counting pieces of cloth, cake, soap etc",
                             "for counting money and currency units"]  # until 2026-12-05: "cake, soap etc"
    assert m.plain(KOU)[1] == "for counting things with mouths (people, domestic animals, cannons, wells etc)"
    assert m.plain(BEI)[-1] == "glass, cup" and m.plain(BA)[-1] == "handful, bundle, bunch"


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
    from chinese_daily.store import MIN_USES, USES_AT, Store

    if not CONTENT_DB.exists():
        pytest.skip("run tools/build_content.py first")
    store = Store(progress_path=tmp_path / "p.sqlite")
    kan = store.word("L1-0192")  # 看: to look at, to read, to visit (content/plain_meanings.toml)
    assert len(kan.uses) == 3 and MIN_USES == 1 and store.uses_required(kan) == 1  # stepped from 1 -> 2 -> 3
    for days, want in ((USES_AT[0] - 1, 1), (USES_AT[0], 2), (USES_AT[1] - 1, 2), (USES_AT[1], 3), (USES_AT[1] + 5, 3)):
        store.learn(kan.id, store.study_day() - timedelta(days=1), days=days)
        assert store.uses_required(kan) == want, days
    wo = store.word("L1-0380")  # 我 has one use
    store.learn(wo.id, store.study_day(), days=10)
    assert store.uses_required(wo) == 1


def test_a_word_whose_first_glosses_miss_the_use_taught_shows_that_use_first(tmp_path):
    """Until 2026-12-06 一下儿 showed "erhua form of", 被 "quilt" and 码 the verb "agate; number;
    code", and 成 lacked "to become" and 并 "(not) at all" (content/plain_meanings.toml)."""
    import pytest

    from chinese_daily.paths import CONTENT_DB
    from chinese_daily.store import Store

    if not CONTENT_DB.exists():
        pytest.skip("run tools/build_content.py first")
    store = Store(progress_path=tmp_path / "p.sqlite")
    for wid, first in (("L1-0434", "a bit"), ("L2-0063", "to become"), ("L3-0032", "by"), ("L3-0052", "at all"),
                       ("L7-2773", "to stack")):
        w = store.word(wid)
        assert m.check(w.meanings[:1], first), (wid, w.meanings)
        assert m.grade_box(w.answers(), first, w.uses) == 1, (wid, first)
    bing = store.word("L3-0052")  # 并 shows "(not) at all", whose brackets the check reads as a note
    assert m.grade_box(bing.answers(), "not at all", bing.uses) == 1


def test_an_affix_or_a_short_word_before_a_note_is_a_meaning():
    """Both were dropped until 2026-12-04, though the meanings list showed them."""
    ok(["at; in; on", "-ing, right now"], "-ing", "ing", "right now")  # 在
    ok(["most; -est"], "-est")  # 最
    ok(["home; family", "my (sister, uncle etc)"], "my")  # 家
    ok(["I or me", "we (including both the speaker and the person spoken to)"], "we")  # 咱
    ok(["as (in the capacity of)"], "as")  # 为 wéi
    ok(["(completed action marker)"], "completed action")  # the meaning in the brackets still counts


def test_a_sentences_english_is_marked_by_its_content_words():
    from chinese_daily.meaning import sentence_grade, sentence_share

    ref = "I fell in love with her."
    assert sentence_grade(ref, "I fell in love with her") == 1.0
    assert sentence_grade(ref, "i love her") == 1.0  # three of its four content words
    assert sentence_grade(ref, "I like her") == 0.5  # two of four: nearly right
    assert sentence_grade(ref, "the weather is good") == 0.0 and sentence_grade(ref, "") == 0.0
    assert sentence_share("He's eating apples.", "he is eating an apple") == 1.0  # forms, and 's written out
    assert sentence_grade("I have no time.", "I don't have time") == 1.0  # no and not are one answer
    assert sentence_grade("I have time.", "I don't have time") == 0.5  # but a no that isn't there is not right
    assert sentence_grade("I have three books.", "I have 3 books") == 1.0


def test_a_word_is_shown_by_a_sentences_english_that_has_one_of_its_meanings():
    from chinese_daily.meaning import shows

    assert shows(["time"], "I have no time") and not shows(["time"], "I am busy")
    assert shows(["to walk; to leave"], "he left yesterday") is False  # left is no form the checker knows
    assert shows(["to walk; to leave"], "he is leaving") and shows(["family member"], "my family members came")
    assert not shows(["family member"], "my family came")  # every content word of a sense


def test_thousands_commas_question_mark_and_percentages():
    assert m.grade_box(["1,000"], "1,000") == 1
    assert m.grade_box(["10,000"], "10,000") == 1
    assert m.grade_box(["100,000,000"], "100,000,000") == 1
    assert m.grade_box(["two; three"], "2, 3") == 1
    assert m.grade_box(["question; ? (yes or no)", "question mark", "?"], "?") == 1
    assert m.check(["10%"], "10%") and not m.check(["10%"], "10")
    assert not m.same_word("1000000", "2000000")


def test_compound_one_numbers_and_adjacent_digits():
    assert m.check(["100"], "one hundred")
    assert m.check(["21"], "twenty one")
    assert m.check(["1,000"], "one thousand")
    assert not m.check(["50100"], "50 100")
    assert not m.check(["1"], "someone")


def test_expanded_negations_are_not_accepted_for_positive_glosses():
    for neg in ("didn't eat", "won't eat", "haven't eaten", "couldn't eat", "doesn't eat",
                "isn't eating", "nothing", "nobody", "none"):
        assert not m.check(["to eat"], neg), neg


def test_morphology_fixes_and_false_positive_guards():
    assert m.check(["movie"], "movies") and m.check(["cookie"], "cookies")
    for gloss, wrong in (("on", "only"), ("ear", "early"), ("new", "news"), ("see", "seed"),
                         ("us", "used"), ("car", "cares"), ("not", "notes"), ("the", "thing")):
        assert not m.same_word(gloss, wrong), (gloss, wrong)


def test_multibox_deduplication_and_overlapping_matching():
    # Three synonyms of one use in Box 0 + another synonym of the same use in Box 1 -> duplicate!
    assert m.grade_boxes(KAN, ["look, watch, see", "view"], KAN_USES) == ([1, 0], {1})
    # Overlapping multi-fit boxes ({0,1} and {1,2}) find a valid distinct assignment
    uses = [["alpha", "amber"], ["amber", "cobalt"], ["cobalt", "gamma"]]
    answers = ["alpha", "amber", "cobalt", "gamma"]
    assert m.grade_boxes(answers, ["amber", "cobalt"], uses) == ([1, 1], set())


def test_classifier_counting_lead_and_generic_things_guard():
    assert m.check(["for counting books"], "counting books")
    assert m.check(["for counting things"], "for counting things")
    assert not m.check(["for counting things with handles"], "for counting things")


def test_shows_ignores_stop_words_and_classifiers_and_matches_numbers():
    from chinese_daily.meaning import shows

    assert not shows(["a", "of", "in", "is"], "a book of stories is in the bag")
    assert not shows(["for counting books"], "I bought three books")
    assert shows(["three"], "I have 3 cats") and shows(["3"], "I have three cats")


def test_uk_us_spelling_and_safe_irregular_forms():
    for gloss, typed in (
        ("storey", "story"), ("storeys", "stories"), ("metre", "meter"), ("metres", "meters"),
        ("centre", "center"), ("colour", "color"), ("colours", "colors"),
        ("to economise", "economize"), ("to economise", "economizing"), ("criticised", "criticize"),
        ("labourer", "laborer"), ("towards", "toward"), ("amongst", "among"), ("travelling", "traveling"),
        ("to eat", "ate"), ("to eat", "eaten"), ("to speak", "spoken"), ("to write", "wrote"),
        ("child", "children"), ("knife", "knives"),
    ):
        assert m.check([gloss], typed), (gloss, typed)
    # Homograph irregulars must NOT cross-match unrelated headwords (左 left, 见 see, 建立 found)
    for gloss, wrong_word in (("left", "leave"), ("saw", "see"), ("found", "find"), ("better", "good")):
        assert not m.same_word(gloss, wrong_word), (gloss, wrong_word)


def test_grading_glosses_filters_obsolete_and_excluded_and_example_tails():
    raw = ["family member", "(old) servant", "(dialect) dad", "to die (euph.)"]
    assert m.grading_glosses(raw) == ["family member"]
    # Pure literary word retains its gloss when keep_all_if_empty=True
    assert m.grading_glosses(["(classical) of"]) == ["(classical) of"]
    assert m.grading_glosses(["(classical) of"], keep_all_if_empty=False) == []
    # Explicit per-piece exclusion
    assert m.grading_glosses(["tree trunk; main part of sth", "to manage; to do"], ["tree trunk", "main part"]) == [
        "to manage; to do"
    ]
    # Inline example clauses and pinyin parentheticals do not leak into senses
    senses = m.senses(['noun suffix, as in 椅子 (yǐ zi) "chair"'])
    assert not any("chair" in s for s in senses), senses
    da_senses = m.senses(['to hit; to strike', '(in many expressions) verb, e.g. 打伞 (dǎ sǎn) "to hold an umbrella"'])
    assert not any("umbrella" in s for s in da_senses), da_senses


def test_contractions_negation_parity_and_light_word_guards():
    # Contractions expand in words() so "don't have" and "do not" match cleanly
    assert m.check(["to not have"], "don't have")
    assert m.check(["don't"], "do not")
    assert m.check(["don't"], "don';t")
    assert m.grade_box(["don't"], "don';t") == 1
    # Negation parity: affirmative must not match negated sense; bare "not" must not swallow extra words
    assert not m.check(["to not have"], "have")
    assert not m.check(["not"], "not havce")
    assert not m.check(["isn't it"], "not")
    assert m.check(["isn't it"], "isn't it")
    # Bare light words must not match 2-word senses via half-content rule (prevents false "again")
    assert not m.check(["-ing, right now"], "...right?")
    assert m.check(["-ing, right now"], "now")
    assert not m.check(["in what way"], "what")
    # Multi-box 没: "haven't" + "to not havce" should NOT be marked as duplicate Use 0
    mei_uses = [["didn't; haven't", "not", "did not", "have not", "never"],
                ["to not have; no", "don't have", "doesn't have", "haven't got", "not have"]]
    mei_all = [x for u in mei_uses for x in u]
    marks, again = m.grade_boxes(mei_all, ["haven't", "to not havce"], mei_uses)
    assert again == set() and marks[0] == 1.0 and marks[1] == m.NEARLY
    marks2, again2 = m.grade_boxes(mei_all, ["haven't", "don't have"], mei_uses)
    assert marks2 == [1.0, 1.0] and again2 == set()
