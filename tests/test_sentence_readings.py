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
    ("这个", "zhè gè"),  # CC-CEDICT: zhè ge, but the course teaches no toneless 个 (the pinyin line has zhège)
    ("变得", "biàn de"),  # the course teaches 得 de
    ("脱衣服", "tuō yīfu"),  # 衣服 keeps the course's reading
])
def test_a_tone_is_dropped_only_as_the_course_teaches_it(db, word, pinyin):
    (sentence,) = db.execute("SELECT zh FROM sentences WHERE zh LIKE ? ORDER BY id LIMIT 1", (f"%{word}%",)).fetchone()
    assert reading(db, sentence, word) == pinyin


@pytest.mark.parametrize("sentence, pinyin", [
    ("我能看看那个吗？", "wǒ néng kànkan nàge ma？"),
    ("让我想一想。", "ràng wǒ xiǎng yi xiǎng。"),
    ("我只是去散散步。", "wǒ zhǐshì qù sànsan bù。"),  # the second 散 starts 散步
    ("一盏电灯不亮了，你帮我来看看好吗？", "yī zhǎn diàn dēng bù liàng le， nǐ bāng wǒ lái kànkan hǎo ma？"),
    ("我喜欢画画。", "wǒ xǐhuan huà huà。"),  # to draw pictures
    ("把你的名字用大写写下来。", "bǎ nǐ de míngzi yòng dà xiě xiě xiàlái。"),  # 大写, capitals
    ("谁这么说说得不对。", "shéi zhème shuō shuō de bùduì。"),  # 说 说得不对
    ("听众中有学生、老师还有职员，等等。", "tīngzhòng zhōng yǒu xuéshēng、 lǎoshī hái yǒu zhíyuán， děng děng。"),
])
def test_the_pinyin_line_says_a_doubled_verb_and_ge_without_their_tone(db, sentence, pinyin):
    (line,) = db.execute("SELECT pinyin FROM sentences WHERE zh=?", (sentence,)).fetchone()
    assert line == pinyin


@pytest.mark.parametrize("sentence, word, pinyin", [
    ("所有的花都是纸做的。", "花都", "huā dōu"),  # two words, not the dictionary's 花都 huā dū
    ("我去不了，也不想去。", "不了", "bù liǎo"),
    ("“还要咖啡吗？”“不了，谢谢。”", "不了", "bù le"),  # at the start of a clause
    ("在这种天气下，我最好是待在家里而不要出去。", "待在家里", "dāi zài jiā li"),
    ("我把他的书还给了他。", "还给", "huán gěi"),
    ("他竟然还给我装傻。", "还给", "hái gěi"),  # between these two words it is 还 (still) and 给
    ("除了一些建议之外，我还给了他一台自行车。", "还给", "hái gěi"),  # 除了…还…: gave as well
    ("我最近忙得晕头转向。", "晕头转向", "yūn tóu zhuànxiàng"),  # 转向 alone is the course's zhuǎnxiàng
])
def test_words_the_rule_would_read_wrongly_have_readings_of_their_own(db, sentence, word, pinyin):
    assert reading(db, sentence, word) == pinyin


@pytest.mark.parametrize("sentence, word, pinyin", [
    ("谁教你法语？", "教", "jiāo"),  # the course's one reading; pypinyin's commonest is jiào
    ("他说得很大声。", "得", "de"),  # after a verb
    ("我得走了。", "得", "děi"),  # before a verb
    ("我希望得满分。", "得", "dé"),  # before what is got
    ("你听过这首曲子吗？", "过", "guo"),  # after a verb
    ("她过了马路。", "过", "guò"),
    ("这只鸟不能飞。", "只", "zhī"),  # a measure word after 这
    ("我只想抱你。", "只", "zhǐ"),
    ("他在慢慢地赶上去。", "地", "de"),
    ("他摔倒在地。", "地", "dì"),
    ("把钱包还我。", "还", "huán"),
    ("我还在读书。", "还", "hái"),
    ("汤姆把伞落在了巴士上。", "落", "là"),  # left behind
    ("叶子落了。", "落", "luò"),
    ("她不得不待在这儿。", "待", "dāi"),  # on its own 待 is to stay
    ("你把我当傻子吗?", "当", "dàng"),
    ("我想当医生。", "当", "dāng"),
    ("水果以苹果为最佳。", "为", "wéi"),
    ("为人民服务。", "为", "wèi"),
    ("铅笔长吗？", "长", "cháng"),
    ("我甚至不能记起来汤姆长什么样。", "长", "zhǎng"),
    ("我很期待哦。", "哦", "o"),  # at the end of a clause
    ("我只是想要你把我前些日子借给你的书还回来。", "还", "huán"),
    ("如果我中了彩票，我会买辆新车。", "中", "zhòng"),
    ("那只会在电影里发生。", "只", "zhǐ"),  # 那 and 只会, not that animal
])
def test_a_character_on_its_own_is_read_by_the_words_around_it(db, sentence, word, pinyin):
    assert reading(db, sentence, word) == pinyin


def test_a_character_read_by_its_neighbours_needs_the_course_word_read_so(db):
    (wid,) = db.execute("SELECT id FROM words WHERE hanzi='得' AND pinyin='děi'").fetchone()
    (tokens,) = db.execute("SELECT tokens FROM sentences WHERE zh='我得走了。'").fetchone()
    assert [t[1] for t in json.loads(tokens) if t[0] == "得"] == [wid]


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


@pytest.mark.parametrize("sentence, word, pinyin", [
    ("夜晚很长，不是吗？", "很长", "hěn cháng"),  # pypinyin reads 很长 as zhǎng
    ("你为什么长不大呢？", "长", "zhǎng"),
    ("你咖啡喝得太多了。", "喝得", "hē de"),
    ("六除以二得三。", "得", "dé"),
    ("我有一只狗和两只猫。", "两只", "liǎng zhī"),
    ("她整晚不停地哭。", "不停地", "bù tíng de"),  # pypinyin's phrase has dì
    ("别走进泥地。", "泥地", "ní dì"),
    ("她教我如何游泳。", "教", "jiāo"),
    ("他被选为市长。", "选为", "xuǎn wéi"),
    ("我睡不着。", "睡不着", "shuì bù zháo"),
    ("这孩子能数到20。", "数", "shǔ"),
    ("我已经看过这部电影了。", "过", "guo"),
    ("猫喜欢鱼多过肉。", "过", "guò"),  # more than, not the 过 of having done
    ("你来得了吗？", "来得了", "lái de liǎo"),
])
def test_a_character_of_a_word_no_dictionary_has_is_read_as_one_on_its_own(db, sentence, word, pinyin):
    assert reading(db, sentence, word) == pinyin


@pytest.mark.parametrize("sentence, word, pinyin", [
    ("他有个随地吐痰的习惯。", "随地吐痰", "suí dì tǔ tán"),  # CC-CEDICT has 随地 and 吐痰
    ("今天我们有一场数学考试。", "数学", "shù xué"),
    ("大道之行也，天下为公。", "为", "wéi"),  # pypinyin's phrase
])
def test_a_dictionary_word_inside_such_a_word_keeps_its_reading(db, sentence, word, pinyin):
    assert reading(db, sentence, word) == pinyin


@pytest.mark.parametrize("sentence, word, pinyin", [
    ("谁都会犯错。", "都会", "dōu huì"),  # not the course's 都会 dūhuì, a big city
    ("她穿着红裙子。", "穿着", "chuān zhe"),
    ("他穿着上很不讲究。", "穿着", "chuānzhuó"),  # the noun
    ("他们等得了。", "得了", "de liǎo"),
    ("我得了金牌。", "得了", "déle"),
    ("我爸爸参加了料理竞赛并得了第一名。", "得了", "déle"),
    ("法语好学吗？", "好学", "hǎo xué"),
    ("我干这一行已经很久了。", "一行", "yī háng"),
    ("学生去学校，肩上背着书包。", "背着", "bēi zhe"),
    ("我不会背着你干什么的。", "背着", "bèizhe"),
])
def test_a_course_word_that_is_two_words_in_the_sentence_is_read_as_two(db, sentence, word, pinyin):
    assert reading(db, sentence, word) == pinyin


def test_two_words_need_their_own_course_words(db):
    (sid,) = db.execute("SELECT id FROM sentences WHERE zh='谁都会犯错。'").fetchone()
    needed = {h for (h,) in db.execute(
        "SELECT w.hanzi FROM sentence_need n JOIN words w ON w.id = n.word_id WHERE n.sentence_id=?", (sid,))}
    assert {"都", "会"} <= needed and "都会" not in needed


@pytest.mark.parametrize("sentence, word, pinyin", [
    ("他还在这儿。", "这儿", "zhèr"),  # 儿 is the r, not a syllable of its own
    ("她是我女儿。", "女儿", "nǚ'ér"),
    ("我来自中国。", "中国", "Zhōngguó"),
    ("为什么？", "为什么", "wèi shénme"),
    ("罗密欧和朱丽叶正在剧场上演。", "罗密欧", "Luómì'ōu"),  # a name
])
def test_a_course_word_is_spelt_as_the_course_spells_it(db, sentence, word, pinyin):
    assert reading(db, sentence, word) == pinyin


@pytest.mark.parametrize("sentence, word, pinyin", [
    ("去年她离开了日本。", "日本", "Rìběn"),  # not 日 and 本
    ("我来自葡萄牙。", "葡萄牙", "Pútáoyá"),  # the course's 葡萄 is pútao
    ("日本东面太平洋。", "太平洋", "Tàipíng Yáng"),  # a new word at each of CC-CEDICT's capitals
    ("要是去北京的话，一定要看一下天安门广场。", "天安门广场", "Tiān'ānmén Guǎngchǎng"),
    ("我是上海人。", "上海人", "Shànghǎi rén"),  # the name a glued word starts with
    ("他是加拿大人。", "加拿大人", "Jiānádà rén"),  # it was cut 加 拿 大人
    ("我是法国人.", "法国人", "Fǎguó rén"),  # CC-CEDICT has 法国人 whole; it is cut like 中国人
    ("罗马不是一天建成的。", "罗马", "Luómǎ"),
])
def test_a_proper_noun_is_one_word_spelt_as_a_name(db, sentence, word, pinyin):
    assert reading(db, sentence, word) == pinyin


@pytest.mark.parametrize("sentence, word, pinyin", [
    ("火车因大雪被耽搁了。", "大雪", "dà xuě"),  # heavy snow, not the solar term
    ("我们尽情在湖里游泳。", "湖里", "hú lǐ"),  # in the lake, not the district of Xiamen
    ("你需要往花瓶里加更多的水。", "里加", "lǐ jiā"),  # not Riga
    ("今天是星期一。", "星期一", "xīngqī yī"),  # a day has no capital
    ("我们在中餐厅吃了北京烤鸭。", "北京烤鸭", "Běijīng kǎoyā"),  # whole course words spell it already
])
def test_a_plain_word_the_dictionary_has_only_as_a_name_is_no_name(db, sentence, word, pinyin):
    assert reading(db, sentence, word) == pinyin


def test_a_proper_noun_has_its_english_and_needs_the_words_it_is_written_with(db):
    (sid, tokens) = db.execute("SELECT id, tokens FROM sentences WHERE zh='去年她离开了日本。'").fetchone()
    assert ["日本", None, "Rìběn", "Japan"] in json.loads(tokens)
    needed = {h for (h,) in db.execute(
        "SELECT w.hanzi FROM sentence_need n JOIN words w ON w.id = n.word_id WHERE n.sentence_id=?", (sid,))}
    assert {"日", "本"} <= needed
    (tokens,) = db.execute("SELECT tokens FROM sentences WHERE zh='台风袭击了关东地区。'").fetchone()
    assert ["关东", None, "Guāndōng", "Kantō"] in json.loads(tokens)  # CC-CEDICT's first meaning is Northeast China


def test_every_reading_is_pinyin(db):
    from chinese_daily import pinyin as py

    for (tokens,) in db.execute("SELECT tokens FROM sentences"):
        for text, _word, reading_, _gloss in json.loads(tokens):
            if reading_:
                py.split_marked(reading_)  # raises on zhèér
