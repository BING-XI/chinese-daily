"""Notes on syllables a word says differently from its characters' own readings (tones.py)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from chinese_daily import tones  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402
from chinese_daily.store import Store  # noqa: E402

LISTED = {"是": "shì", "不": "bù", "谢": "xiè", "喜": "xǐ", "欢": "huān", "长": "zhǎng", "城": "chéng",
          "谁": "shuí", "头": "tóu", "发": "fā", "暖": "nuǎn", "和": "hé", "客": "kè", "气": "qì",
          "一": "yī", "起": "qǐ", "样": "yàng", "第": "dì", "月": "yuè", "你": "nǐ", "好": "hǎo",
          "展": "zhǎn", "览": "lǎn", "馆": "guǎn", "点": "diǎn", "儿": "ér", "有": "yǒu", "空": "kōng"}
READINGS = {"长": {"cháng": ["long"], "zhǎng": ["chief", "to grow"]},
            "谁": {"shéi": ["who"], "shuí": ["who"]},
            "发": {"fā": ["to send out"], "fà": ["hair"]},
            "和": {"hé": ["and"], "huó": ["to mix"], "huò": ["to mix into a paste"]},
            "空": {"kōng": ["empty"], "kòng": ["free time"]}}


def notes(hanzi, pinyin):
    return tones.notes(hanzi, pinyin, LISTED, READINGS)


def test_a_neutral_tone_is_explained_where_the_character_has_a_tone():
    [(c, note)] = notes("是不是", "shì bu shì")
    assert c == "不" and "yes-or-no question" in note and "so it is said bu, in the neutral tone instead of bù" in note
    [(c, note)] = notes("谢谢", "xièxie")
    assert "the second 谢 is unstressed" in note and "instead of xiè" in note
    [(c, note)] = notes("喜欢", "xǐhuan")
    assert note == "In 喜欢, 欢 is unstressed and is said huan, in the neutral tone instead of huān."


def test_the_toned_form_is_named_only_when_there_is_one():
    [(_c, note)] = notes("头发", "tóufa")  # 发 is fā or fà: no "instead of"
    assert note == "In 头发, 发 is unstressed and is said fa, in the neutral tone."
    [(_c, note)] = notes("暖和", "nuǎnhuo")  # 和 is hé, but huo is another sound
    assert note == "In 暖和, 和 is unstressed and is said huo, in the neutral tone."


def test_another_reading_is_explained_with_both_meanings():
    [(c, note)] = notes("长城", "Chángchéng")
    assert note == "长 is read cháng when it means ‘long’, and zhǎng when it means ‘chief’; 长城 uses cháng."
    [(c, note)] = notes("谁", "shéi")
    assert note == "谁 may be read shéi or shuí, with no change of meaning; this word uses shéi."
    [(c, note)] = notes("有空儿", "yǒukòngr")  # the erhua r is left out of the reading
    assert c == "空" and "空 is read kòng when it means ‘free time’" in note


def test_tone_changes_speech_makes_are_explained():
    [(c, note)] = notes("不客气", "bù kèqì")
    assert c == "不" and "said bú" in note and "written bù" in note
    assert "said yì" in notes("一起", "yīqǐ")[0][1]
    assert "said yí" in notes("一样", "yīyàng")[0][1]
    [(c, note)] = notes("你好", "nǐ hǎo")
    assert c == "你" and "你 is said ní, though it is written nǐ" in note
    assert "yì" in notes("一点儿", "yīdiǎnr")[0][1]


def test_no_note_where_the_word_says_what_the_character_says():
    assert notes("第一", "dì yī") == []  # 一 keeps its tone after 第, at the end and in dates
    assert notes("一月", "yī yuè") == []
    assert notes("好", "hǎo") == []
    assert notes("展览馆", "zhǎnlǎnguǎn") == []  # three third tones: the change depends on the phrase


def changes(hanzi, pinyin, listed=LISTED, readings=READINGS):
    return [(c.index, c.rule, c.said) for c in tones.changes(hanzi, pinyin, listed, readings)]


def test_each_change_has_its_rule_and_the_tone_it_is_said_with():
    assert changes("不客气", "bù kèqì") == [(0, "bu", 2)]
    assert changes("一起", "yīqǐ") == [(0, "yi", 4)]
    assert changes("一样", "yīyàng") == [(0, "yi", 2)]
    assert changes("你好", "nǐ hǎo") == [(0, "third", 2)]
    assert changes("喜欢", "xǐhuan") == [(1, "neutral", 5)]
    assert changes("长城", "Chángchéng") == [(0, "reading", 2)]
    assert changes("好", "hǎo") == []


def test_a_neutral_tone_of_the_characters_own_is_a_change_the_etymology_panel_leaves_out():
    listed = {"我": "wǒ", "们": "men", "有": "yǒu", "的": "de", "什": "shén", "么": "me"}
    readings = {"们": {"men": ["particle"]}, "的": {"de": ["particle"], "dí": ["really and truly"]},
                "么": {"me": [], "ma": ["particle"], "má": ["particle"]}}
    [c] = tones.changes("我们", "wǒmen", listed, readings)
    assert (c.index, c.rule, c.said, c.own) == (1, "neutral", 5, True)
    assert c.note == "们 has no tone of its own; in 我们 it is said men, in the neutral tone."
    assert tones.notes("我们", "wǒmen", listed, readings) == []
    [c] = tones.changes("有的", "yǒude", listed, readings)
    assert c.note == "In 有的, 的 is a particle, and a particle is usually said in the neutral tone: here it is said de."
    [c] = tones.changes("什么", "shénme", listed, readings)
    assert c.note == "In 什么, 么 is said me, in the neutral tone, which is its usual reading."
    assert tones.changes("们", "men", listed, readings) == []  # a word of one syllable


def test_short_glosses():
    assert tones.short_gloss("classifier for birds and certain animals") == "measure word"
    assert tones.short_gloss("(modal particle indicating suggestion or surmise)") == "particle"
    assert tones.short_gloss("suffix for nouns") == "suffix"
    assert tones.short_gloss("(bound form) to teach; to instruct") == "to teach"
    assert tones.short_gloss("variant of 隻|只[zhi1]") == ""


# ---------------------------------------------------------------- with the course
needs_content = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")


@needs_content
def test_the_course_gives_readings_their_meanings(store):
    assert store.char_readings("只")["zhī"][0] == "measure word"  # from the course's 只 zhī, before the dictionary's
    assert store.char_pinyin("绩") == "jì"  # Make Me a Hanzi has only jī, which the dictionary doesn't
    assert store.char_pinyin("长") == "zhǎng"
    [(c, note)] = store.tone_notes(store.word("L1-0338"))  # 是不是
    assert c == "不" and "yes-or-no question" in note


@needs_content
def test_the_etymology_panel_shows_the_notes(store):
    from PySide6.QtWidgets import QApplication

    from chinese_daily import window as window_module

    class SilentSpeech:
        voice = "zf_001"

        def __getattr__(self, name):
            return lambda *a, **k: False

    app = QApplication.instance() or QApplication([])
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False),
                                     SilentSpeech())
    win.resize(1100, 860)
    win.open()
    win.render_word("L1-0338")
    app.processEvents()
    text = " ".join(w.text() for w in win.scroll.widget().findChildren(type(win.title)))
    assert "so it is said bu, in the neutral tone instead of bù" in text


def test_the_etymology_panel_gives_each_reading_its_own_meanings_the_words_first(store):
    """Until 2026-12-04 the panel put Make Me a Hanzi's reading of 地, de, beside its definition,
    "earth, ground, soil", which are meanings of dì."""
    import re

    from PySide6.QtWidgets import QApplication

    from chinese_daily import window as window_module

    class SilentSpeech:
        voice = "zf_001"

        def __getattr__(self, name):
            return lambda *a, **k: False

    app = QApplication.instance() or QApplication([])
    win = window_module.LessonWindow(store, Settings(new_per_day=0, sentences_per_day=0, drawing=False),
                                     SilentSpeech())
    win.resize(1100, 860)
    win.open()

    def readings(wid):
        win.render_word(wid)
        app.processEvents()
        text = " ".join(re.sub(r"<[^>]+>", "", w.text()).replace("&nbsp;", " ")
                        for w in win.scroll.widget().findChildren(type(win.title)))
        return [m.group(1) for m in re.finditer(r"(de  -ly|dì  earth; ground; field)", text)]

    assert readings("L1-0066") == ["de  -ly", "dì  earth; ground; field"]  # 地 de, the particle
    assert readings("L1-0069") == ["dì  earth; ground; field", "de  -ly"]  # 地 dì, earth


def test_neutral_note_uses_matching_toned_reading_not_unrelated_own():
    listed = {"暖": "nuǎn", "和": "hé"}
    readings = {"和": {"hé": ["and"], "huò": ["to mix into a paste"]}}
    [(c, note)] = tones.notes("暖和", "nuǎnhuo", listed, readings)
    assert c == "和" and "instead of huò" in note and "hé" not in note


def test_yi_sandhi_before_multipliers_and_neutral_ge():
    listed = {"一": "yī", "百": "bǎi", "千": "qiān", "万": "wàn", "亿": "yì", "个": "gè", "劲": "jìn", "儿": "ér"}
    assert [(c.index, c.rule, c.said) for c in tones.changes("一百", "yībǎi", listed, {})] == [(0, "yi", 4)]
    assert [(c.index, c.rule, c.said) for c in tones.changes("一千", "yīqiān", listed, {})] == [(0, "yi", 4)]
    assert [(c.index, c.rule, c.said) for c in tones.changes("一万", "yīwàn", listed, {})] == [(0, "yi", 2)]
    assert [(c.index, c.rule, c.said) for c in tones.changes("一亿", "yīyì", listed, {})] == [(0, "yi", 2)]
    yi_changes = [c for c in tones.changes("一个劲儿", "yīge jìnr", listed, {}) if c.index == 0]
    assert len(yi_changes) == 1 and yi_changes[0].rule == "yi" and yi_changes[0].said == 2


@needs_content
def test_store_tone_notes_omits_inherent_neutral_suffixes(store):
    assert store.tone_notes(store.word("L1-0381")) == []  # 我们: 们 has no tone of its own
