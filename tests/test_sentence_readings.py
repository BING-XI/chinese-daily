"""The pinyin of the sentences in data/content.sqlite, as tools/build_content.py reads them."""

import json
import sqlite3

import pytest

from chinese_daily.paths import CONTENT_DB

pytestmark = pytest.mark.skipif(not CONTENT_DB.exists(), reason="run tools/build_content.py first")


@pytest.fixture(scope="module")
def db():
    con = sqlite3.connect(f"file:{CONTENT_DB}?mode=ro", uri=True)
    yield con
    con.close()


def reading(db, sentence, word):
    """The pinyin the sentence gives the word, its pieces put together."""
    (tokens,) = db.execute("SELECT tokens FROM sentences WHERE zh=?", (sentence,)).fetchone()
    tokens = json.loads(tokens)
    for i in range(len(tokens)):
        for j in range(i + 1, len(tokens) + 1):
            if "".join(t[0] for t in tokens[i:j]) == word:
                return " ".join(t[2] for t in tokens[i:j])
    raise AssertionError(f"{word} is not made of whole words of {sentence}")


@pytest.mark.parametrize("sentence, word, pinyin", [
    ("要经历三段感情才能遇到真命天子。", "天子", "tiān zǐ"),  # 子 alone is the course's zi
    ("我今天有空。", "有空", "yǒu kòng"),  # CC-CEDICT's reading of the whole word
    ("我把他的书还给了他。", "还给", "huán gěi"),
    ("我喜欢弹钢琴。", "弹钢琴", "tán gāngqín"),  # not in CC-CEDICT: pypinyin's reading of the whole word
    ("书桌下有一只猫。", "一只", "yī zhī"),  # and 一 keeps its own tone
    ("他伸长了手臂为了能拿到书。", "伸长", "shēn cháng"),
])
def test_a_word_split_into_course_words_is_read_as_a_whole_word(db, sentence, word, pinyin):
    assert reading(db, sentence, word) == pinyin


@pytest.mark.parametrize("word, pinyin", [
    ("这个", "zhè gè"),  # CC-CEDICT: zhè ge, but the course teaches no toneless 个
    ("变得", "biàn de"),  # the course teaches 得 de
    ("脱衣服", "tuō yīfu"),  # 衣服 keeps the course's reading
])
def test_a_tone_is_dropped_only_as_the_course_teaches_it(db, word, pinyin):
    (sentence,) = db.execute("SELECT zh FROM sentences WHERE zh LIKE ? ORDER BY id LIMIT 1", (f"%{word}%",)).fetchone()
    assert reading(db, sentence, word) == pinyin


@pytest.mark.parametrize("sentence, word, pinyin", [
    ("所有的花都是纸做的。", "花都", "huā dōu"),  # two words, not the dictionary's 花都 huā dū
    ("我去不了，也不想去。", "不了", "bù liǎo"),
    ("“还要咖啡吗？”“不了，谢谢。”", "不了", "bù le"),  # at the start of a clause
    ("在这种天气下，我最好是待在家里而不要出去。", "待在家里", "dāi zài jiāli"),
])
def test_words_the_rule_would_read_wrongly_have_readings_of_their_own(db, sentence, word, pinyin):
    assert reading(db, sentence, word) == pinyin


def test_of_course_words_written_alike_a_sentence_reads_the_one_taught_first(db):
    assert reading(db, "这没有结果。", "结果") == "jiéguǒ"  # the course also has jiēguǒ, to bear fruit
    (wid,) = db.execute("SELECT id FROM words WHERE hanzi='结果' AND pinyin='jiéguǒ'").fetchone()
    (tokens,) = db.execute("SELECT tokens FROM sentences WHERE zh='这没有结果。'").fetchone()
    assert [t[1] for t in json.loads(tokens) if t[0] == "结果"] == [wid]


def test_a_piece_read_as_its_word_needs_the_course_word_read_so(db):
    (wid,) = db.execute("SELECT id FROM words WHERE hanzi='还' AND pinyin='huán'").fetchone()
    (sid, tokens) = db.execute("SELECT id, tokens FROM sentences WHERE zh='我把他的书还给了他。'").fetchone()
    assert [t[1] for t in json.loads(tokens) if t[0] == "还"] == [wid]
    assert db.execute("SELECT 1 FROM sentence_need WHERE sentence_id=? AND word_id=?", (sid, wid)).fetchone()
