"""Build data/content.sqlite from data/sources/ and content/.

Run with:  venv/bin/python -I tools/build_content.py
Sources (see docs/licences.md for licences): HSK 3.0 list (ivankra/hsk30), word frequencies
(drkameleon/complete-hsk-vocabulary), CC-CEDICT, Make Me a Hanzi, Tatoeba.
"""

from __future__ import annotations

import bz2
import csv
import gzip
import json
import logging
import re
import sqlite3
import sys
import time
import tomllib
import unicodedata
from collections import defaultdict
from pathlib import Path

import jieba
from pypinyin import Style, load_phrases_dict, pinyin as pypinyin_pinyin
from pypinyin.contrib.mmseg import seg as pypinyin_words
from pypinyin_dict.phrase_pinyin_data import large_pinyin

from chinese_daily import pinyin as py
from chinese_daily import tones
from chinese_daily.paths import CONTENT_DB, CONTENT_DIR, SOURCES

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_strokes import add_strokes  # noqa: E402
from build_twins import add_twins  # noqa: E402

HAN = re.compile(r"[㐀-䶿一-鿿]")
# pypinyin's phrases write 一 and 不 as they are said before another tone; the app writes each
# character's own tone and takes either in a test.
SANDHI = {"一": {"yí": "yī", "yì": "yī"}, "不": {"bú": "bù"}}
# Sentence words that build_sentences' read_split would read wrongly, each checked against the
# sentences it comes in on 2026-12-02. Most are two words the splitter took for one (花都 in
# 所有的花都死了, 半打 in 两点半打了电话), so that the dictionary's reading is another word's
# (美的 is the maker Midea, měi dí); for the rest the dictionary or pypinyin gives a reading that
# doesn't fit the sentence (差事 chà shì, poor; 查查 zhā zhā), or neither knows the one it needs
# (待 dāi, to stay, in 待在家里).
SPLIT_READINGS = {
    "美的": "měi de", "多重": "duō zhòng", "吸着": "xī zhe", "标的": "biāo de", "花都": "huā dōu",
    "中选": "zhōng xuǎn", "半打": "bàn dǎ", "懒洋洋": "lǎn yáng yáng", "狗狗": "gǒu gǒu", "好哇": "hǎo wa",
    "无处可去": "wú chù kě qù", "周内": "zhōu nèi", "查查": "chá chá", "粘着": "zhān zhe",
    "这尽够": "zhè jǐn gòu", "不了": "bù liǎo", "差事": "chāi shì", "神曲": "shén qǔ", "分子": "fèn zǐ",
    "辩护士": "biàn hù shì",
    "待在家里": "dāi zài jiā li", "再待": "zài dāi", "人待": "rén dāi", "这待": "zhè dāi", "正待": "zhèng dāi",
    "我待": "wǒ dāi", "想待": "xiǎng dāi", "上待": "shàng dāi", "砍倒": "kǎn dǎo", "树倒": "shù dǎo",
    "刮倒": "guā dǎo", "烧干": "shāo gān", "格列佛": "gé liè fó", "米勒": "mǐ lè", "滴答声": "dī dā shēng",
    "哇塞": "wā sài", "一无所长": "yī wú suǒ cháng", "晕头转向": "yūn tóu zhuàn xiàng",
}
# A word read otherwise where it starts a clause: 不了，谢谢 (no, thanks) against 去不了 (can't go).
CLAUSE_START = {"不了": "bù le"}
# A word read otherwise between two of the splitter's words, as (word before, word, word after) with
# None for any word: 还给 is to give back (huán gěi), and 还 (still) with 给 in 他竟然还给我装傻.
SPLIT_AT = {
    ("竟然", "还给", None): "hái gěi", (None, "多重", "来"): "duō chóng", ("体重", "计量", "了"): "jì liáng",
    ("还", "没干", "。"): "méi gān",
}
assert all(
    len(reading.split()) == len(word)
    for word, reading in (SPLIT_READINGS | CLAUSE_START | {at[1]: r for at, r in SPLIT_AT.items()}).items()
)
# Course words that the sentences only have as two words standing side by side: 都会 is dūhuì, a big
# city, and 都 会 in 我们都会想你的; 好学 hàoxué, keen to learn, and 好 学 in 法语好学吗; 一行 yīxíng, a
# party of travellers, and 一 行 in 一行文字. two_words in build_sentences tells more of them by the
# words either side. Checked against every sentence they come in on 2026-12-03.
TWO_WORDS = {"都会", "好学", "一行"}
# Sentence words CC-CEDICT has only as a proper noun, which are plain words in the sentences: 大雪
# is heavy snow, not the solar term Dàxuě; 大桥 a big bridge; 里加 is 里 and 加 in 往花瓶里加更多的水,
# not Riga; 好时 the start of 好时机, not Hershey's; 新山 the start of 新山一, Tan Son Nhat, not
# Johor Bahru. And the days and months, which CC-CEDICT writes with a capital and pinyin doesn't.
# NAMES_ENGLISH is the English of the proper nouns whose first meaning in CC-CEDICT is not the one
# their sentences mean (关东 is Northeast China, and Japan's Kantō in 台风袭击了关东地区). All were
# checked against every sentence, and each name's English against its sentence's, on 2026-12-03.
NOT_NAMES = {"大雪", "大桥", "里加", "好时", "新山"}
DATES = re.compile(r"(星期|周|礼拜).|.{1,2}月")
NAMES_ENGLISH = {"关东": "Kantō", "松江": "Matsue", "松山": "Matsuyama", "宝山区": "Baoshan district"}
# Course words written alike and read differently (地方 is dìfang, a place, and dìfāng, local). A
# sentence can't tell them apart, so it gets the reading of the one taught first; these it gets in
# their other reading, the one the sentences they come in mean (checked on 2026-12-02).
ALIKE = {"转动": "zhuàndòng", "地道": "dìdao", "大意": "dàyi"}
# A character that is a sentence word on its own (read_lone in build_sentences) has no word around
# it to give its reading, and pypinyin gives its commonest whatever it means there. LONE_DEFAULT is
# the reading such a character usually has on its own, where that is another (待 is dài in 等待, and
# dāi, to stay, alone). LONE_AT is its reading between two given words, as (word before, character,
# word after), with None for any word and "" for the sentence's edge. HELPING are words a verb
# follows, so that 得 and 过 after them are verbs themselves (能过考试), and DEGREE words that
# follow the 得 of 跑得很快. Every use of every such character was read in its sentence on
# 2026-12-03, but for 了, 好, 看, 打, 当 and 行, which were checked where another reading was likely.
# The same rules read a character of a word the splitter glued together and no dictionary knows
# (长 in 很长, 得 in 喝得): there the words either side are the course words around it, and the
# entries from ("我", "中", "了") on name those. They were added on 2026-12-03 from the readings the
# g2pW model gave differently, each checked in its sentences.
LONE_DEFAULT = {
    "待": "dāi", "长": "cháng", "尽": "jìn", "系": "jì", "调": "tiáo", "晃": "huàng", "吐": "tù", "地": "de", "铺": "pū",
}
LONE_AT = {
    ("印刷", "量", None): "liàng", ("早", "剥", None): "bō", ("", "切", "…"): "qiè",
    ("你", "得", "处境"): "de", ("玛丽", "得", "糖尿病"): "dé", ("我会", "得", "头奖"): "dé", ("希望", "得", "满分"): "dé",
    ("跑", "过", "。"): "guò", ("坐", "过", "站"): "guò", ("不错", "过", None): "guò", ("煎熬", "过", "了"): "guò",
    ("能活", "过", None): "guò", ("在", "地", None): "dì", ("见到", "地", "精"): "dì",
    ("有", "为", "的"): "wéi", ("走", "为", "上"): "wéi", ("皆", "为", None): "wéi", ("恐怖分子", "为", "另"): "wéi",
    ("分钟", "为", "一"): "wéi", ("时间", "为", "两个"): "wéi",
    ("还有", "待", "考虑"): "dài", ("要", "待", "他"): "dài", ("找", "着", None): "zháo", ("逮", "着", None): "zháo",
    ("没见", "着", None): "zháo", ("棒球", "着", "了"): "zháo",
    ("是", "当", "厨房用"): "dàng", ("就", "当", None): "dàng", ("你", "当", "你"): "dàng",
    ("天", "哪", None): "na", ("要紧", "哪", None): "na", ("当然", "哪", None): "na",
    ("很", "干", None): "gān", ("收集", "干", "面包"): "gān", ("弄", "干", None): "gān",
    ("有没有", "空", None): "kòng", (None, "空", "出来"): "kòng",
    (None, "倒", "在"): "dǎo", ("不", "倒", "。"): "dǎo", ("没", "倒", "过来"): "dǎo", ("屋里", "头", None): "tou",
    ("你", "转", "的"): "zhuàn", ("太阳", "转", None): "zhuàn", ("他", "转", "了"): "zhuàn", ("了", "转", "他"): "zhuàn",
    ("照样", "转", None): "zhuàn", ("不", "吐", "不快"): "tǔ", ("鱼刺", "卡", "在"): "qiǎ", ("牙齿", "卡", "了"): "qiǎ",
    ("时候", "冲", "我"): "chòng", ("丝线", "缝", "了"): "féng", (None, "长", "什么"): "zhǎng", (None, "长", "什么样"): "zhǎng",
    ("我", "中", "了"): "zhòng", ("时候", "中", "了"): "zhòng", ("说", "中", None): "zhòng", ("考", "中", None): "zhòng",
    (None, "中", "彩票"): "zhòng", (None, "数", "到"): "shǔ", (None, "数", "羊"): "shǔ",
    ("个", "假", None): "jià", ("天", "假", None): "jià", ("两", "卷", None): "juàn", ("测", "卷", None): "juàn",
    ("上", "撒", "了"): "sǎ", (None, "撒", "些"): "sǎ", ("果酱", "撒", "到"): "sǎ", ("要", "盛", "得"): "chéng",
    ("被", "扒", "了"): "pá", (None, "空", "着"): "kòng", ("没有", "空", None): "kòng", (None, "重", "考"): "chóng",
    ("古典", "乐", None): "yuè", ("自", "处", "。"): "chǔ", ("下落", "难", "的"): "nàn", ("不", "着", None): "zháo",
    ("有", "还", "，"): "huán", ("有", "还", "。"): "huán", ("不", "还", "，"): "huán", ("人生", "还", "。"): "huán",
    ("之内", "还", "上"): "huán", ("一", "行", None): "háng", (None, "背", "着"): "bēi",
    ("好", "觉", None): "jiào", ("点", "觉", None): "jiào", ("是", "干", "性"): "gān", ("之", "差", None): "chā",
    (None, "得", "标"): "dé", ("，", "和", "成"): "huó", ("事", "得", "不"): "dé", ("学", "系", None): "xì",
    ("次", "长", "胡子"): "zhǎng", (None, "数", "以"): "shù", ("没有", "长", "胡子"): "zhǎng", (None, "觉", "着"): "jué",
    ("信息", "量", None): "liàng", ("多", "过", None): "guò", ("滑", "过", None): "guò", ("转", "过", "来"): "guò",
    ("游", "过", None): "guò", ("拉", "过", None): "guò", ("逃", "过", None): "guò",
}
# Verbs that 为 follows as wéi, to be or become: 选为, 升为, 加为好友.
BECOMING = set("选升加称改变视列评译降定化")
HELPING = set("是 要 会 能 可能 希望 必须 应该 可以 想 不想 快".split())
DEGREE = set("很 比 非常 太 像 多 更 那么 这么 真 特别 要死 不得了 不敢 不能 好".split())
COUNTING = set("这那哪每几两半一二三四五六七八九十百千")
NUMBERS = set("一二两三四五六七八九十百千万")
IDS_OPERATORS = set(chr(c) for c in range(0x2FF0, 0x2FFC)) | {"？"}
MAX_SENTENCE_HAN = 24
SCHEMA = """
CREATE TABLE words(
    id TEXT PRIMARY KEY, hanzi TEXT NOT NULL, pinyin TEXT NOT NULL, meanings TEXT NOT NULL,
    pos TEXT, level INTEGER NOT NULL, source TEXT NOT NULL, freq INTEGER, ord INTEGER,
    same_hanzi INTEGER NOT NULL DEFAULT 0);
CREATE INDEX words_ord ON words(ord);
CREATE INDEX words_hanzi ON words(hanzi);
CREATE TABLE chars(
    ch TEXT PRIMARY KEY, pinyin TEXT, definition TEXT, decomposition TEXT,
    etym_type TEXT, etym_hint TEXT, semantic TEXT, phonetic TEXT, hsk_level INTEGER, readings TEXT);
CREATE TABLE sentences(
    id INTEGER PRIMARY KEY, zh TEXT, en TEXT, pinyin TEXT, tokens TEXT, nhan INTEGER);
CREATE TABLE sentence_need(sentence_id INTEGER, word_id TEXT);
CREATE INDEX sentence_need_s ON sentence_need(sentence_id);
CREATE INDEX sentence_need_w ON sentence_need(word_id);
CREATE TABLE poems(
    id TEXT PRIMARY KEY, ord INTEGER, title TEXT, title_pinyin TEXT, title_en TEXT,
    author TEXT, dynasty TEXT, lines TEXT, pinyin TEXT, translation TEXT, note TEXT,
    required_chars TEXT, glossed TEXT);
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
"""

log = logging.getLogger("build")


# ---------------------------------------------------------------- CC-CEDICT
class Cedict:
    def __init__(self, path: Path):
        self.by_simp: dict[str, list[tuple[str, str, str, list[str]]]] = defaultdict(list)
        self.by_key: dict[str, tuple[str, str, str, list[str]]] = {}
        simp_chars: set[str] = set()
        trad_chars: set[str] = set()
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                if line.startswith("#"):
                    continue
                m = re.match(r"(\S+) (\S+) \[([^\]]*)\] /(.*)/\s*$", line)
                if not m:
                    continue
                trad, simp, pnum, defs = m.groups()
                entry = (trad, simp, pnum, defs.split("/"))
                self.by_simp[simp].append(entry)
                self.by_key[f"{trad}|{simp}[{pnum}]"] = entry
                simp_chars.update(simp)
                trad_chars.update(trad)
        # Characters that only ever appear in traditional spellings.
        self.trad_only = {c for c in trad_chars - simp_chars if HAN.match(c)}

    def readings(self, word: str) -> list[list[str]]:
        """The readings CC-CEDICT lists for a word, each with one syllable to a character, with
        tone marks and in lower case; a surname's or a variant's is left out where another is
        listed."""
        entries = self.by_simp.get(word, [])
        out: list[list[str]] = []
        for _trad, _simp, pnum, defs in entries:
            if len(entries) > 1 and re.match(r"surname |(old |archaic )?variant of", defs[0]):
                continue
            sylls = py.numbered_to_marked(pnum.lower()).split()
            if len(sylls) == len(word) and sylls not in out:
                out.append(sylls)
        return out

    def proper(self, word: str) -> tuple[str, str, list[str]] | None:
        """The pinyin, the English and the syllables of a word CC-CEDICT has only as a proper noun,
        every entry with a capital: a place, a people, a festival, a firm (上海 Shànghǎi, 太平洋
        Tàipíng Yáng). The pinyin is spelt as a name, a new word at each of CC-CEDICT's capitals.
        A province entered under its full name is taken from there (广东 from 广东省); any other
        word that only points to another is left out (湖里 is a district of Xiamen, and "in the
        lake"), and so is one whose English doesn't start with a capital (中国化, to sinicize)."""
        entries = self.by_simp.get(word, [])
        if len(word) < 2 or not entries or not all(e[2][:1].isupper() for e in entries):
            return None
        pnum, defs = entries[0][2], entries[0][3]
        see = re.match(r"see (?:\S+\|)?(\S+?)\[", defs[0])
        if see:
            full = self.by_simp.get(see.group(1), [])
            if not full or not see.group(1).startswith(word) or not see.group(1).endswith(("省", "自治区")):
                return None
            defs = full[0][3]
        english = re.split(r", | \(|; | or ", defs[0].removeprefix("the "))[0].strip()
        english = re.sub(r" (municipality|Province)$", "", english)
        numbered = pnum.split()
        plain = len(numbered) == len(word) and all(re.fullmatch(r"[A-Za-z:]+[1-5]", s) for s in numbered)
        if not english[:1].isupper() or not plain:
            return None
        sylls = [py.numbered_to_marked(s.lower()) for s in numbered]
        words: list[list[str]] = []
        for s, marked in zip(numbered, sylls):
            if s[:1].isupper() or not words:
                words.append([])
            words[-1].append(marked)
        spelt = " ".join((w := joined(word_sylls))[:1].upper() + w[1:] for word_sylls in words)
        return spelt, english, sylls

    def name_gloss(self, word: str) -> str | None:
        """'Tom' for 汤姆: transliterated given names Tatoeba uses a lot."""
        for _trad, _simp, pnum, defs in self.by_simp.get(word, []):
            if pnum[:1].isupper():
                for d in defs:
                    m = re.fullmatch(r"(.+?) \((?:name|given name|personal name)\)", d)
                    if m:
                        return m.group(1)
        return None


def joined(sylls: list[str]) -> str:
    """The syllables as one word, with the apostrophe before one that starts with a, o or e."""
    out = ""
    for s in sylls:
        starts = unicodedata.normalize("NFD", s[:1])[:1].lower()
        out += "'" + s if out and starts in ("a", "o", "e") else s
    return out


def clean_defs(defs: list[str]) -> list[str]:
    out = []
    for d in defs:
        if d.startswith("CL:") or d.startswith("surname "):
            continue
        if re.match(r"(old |archaic |unofficial |erhua |Japanese |Korean )?variant of", d):
            continue
        if re.match(r"(see|used in|see also) ", d) and len(defs) > 1:
            continue
        d = re.sub(
            r"(\S+?)\|(\S+?)\[([A-Za-z:1-5 ]+)\]",
            lambda m: f"{m.group(2)} ({py.numbered_to_marked(m.group(3))})",
            d,
        )
        d = re.sub(
            r"(\S+?)\[([A-Za-z:1-5 ]+)\]",
            lambda m: f"{m.group(1)} ({py.numbered_to_marked(m.group(2))})",
            d,
        )
        d = re.sub(r"\s*\((Tw|Taiwan pr\.[^)]*)\)", "", d).strip()
        if d and d not in out:
            out.append(d)
    if not out:
        out = [d for d in defs if not d.startswith("CL:")][:1]
    return out[:4]


def char_readings(cedict: Cedict, ch: str) -> list[tuple[str, list[str]]]:
    """Each reading of a character in CC-CEDICT, tone-marked, with its first few short meanings;
    readings only names have are left out, and a reading given as "also pr." shares the meanings
    of the entry that gives it."""
    out: dict[str, list[str]] = {}
    for _trad, _simp, pnum, defs in cedict.by_simp.get(ch, []):
        if not pnum[:1].islower() or " " in pnum:
            continue
        marked = py.numbered_to_marked(pnum)
        out[marked] = tones.glosses(out.get(marked, []) + tones.glosses(defs, 6))
        for d in defs:
            m = re.fullmatch(r"also pr\. \[([a-z:]+[1-5])\]", d)
            if m:
                out.setdefault(py.numbered_to_marked(m.group(1)), out[marked])
    return list(out.items())


def toneless(p: str) -> str:
    try:
        return "".join(s.plain for s in py.split_marked(p))
    except ValueError:
        return re.sub(r"[^a-zü]", "", p.lower())


def cedict_meanings(cedict: Cedict, keys: str, hanzi: str, pinyin: str) -> list[str]:
    for key in filter(None, keys.split("/")):
        if key in cedict.by_key:
            return clean_defs(cedict.by_key[key][3])
    target = toneless(pinyin)
    candidates = cedict.by_simp.get(hanzi, [])
    for entry in candidates:
        if toneless(py.numbered_to_marked(entry[2])) == target and not entry[2][:1].isupper():
            return clean_defs(entry[3])
    return clean_defs(candidates[0][3]) if candidates else []


# ---------------------------------------------------------------- HSK words
def load_frequencies() -> dict[str, int]:
    freq: dict[str, int] = {}
    for n in range(1, 8):
        p = SOURCES / "hsk" / f"{n}.json"
        for w in json.loads(p.read_text(encoding="utf-8")):
            f = w.get("frequency")
            if isinstance(f, int):
                freq[w["simplified"]] = min(f, freq.get(w["simplified"], f))
    return freq


def load_hsk(cedict: Cedict) -> list[dict]:
    freq = load_frequencies()
    words = []
    with open(SOURCES / "hsk30" / "hsk30.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            level = 7 if r["Level"] == "7-9" else int(r["Level"])
            hanzi, pin, ced = r["Simplified"], r["Pinyin"], r["CEDICT"]
            if r["Variants"]:
                variants = json.loads(r["Variants"])
                v = next((v for v in variants if not v.get("Example")), variants[0])
                hanzi, pin, ced = v["Simplified"], v["Pinyin"], v.get("CEDICT", ced)
            hanzi = re.sub(r"[（(].*?[)）]|[…\d]", "", hanzi.split("|")[0])
            pin = pin.split("|")[0].strip()
            if not hanzi or not all(HAN.match(c) for c in hanzi):
                log.warning("skipping odd HSK entry %s %s", r["ID"], r["Simplified"])
                continue
            try:
                py.split_marked(pin)
            except ValueError:
                log.warning("unreadable pinyin %s %s %s", r["ID"], hanzi, pin)
                continue
            words.append(
                {
                    "id": r["ID"],
                    "hanzi": hanzi,
                    "pinyin": pin,
                    "pos": r["POS"],
                    "level": level,
                    "freq": freq.get(hanzi, 10**6),
                    "meanings": cedict_meanings(cedict, ced or "", hanzi, pin),
                }
            )
    # Several entries can share characters (还 hái / huán); the card front says which.
    count: dict[str, int] = defaultdict(int)
    for w in words:
        count[w["hanzi"]] += 1
    for w in words:
        w["same_hanzi"] = int(count[w["hanzi"]] > 1)
    return words


def teaching_order(words: list[dict]) -> None:
    """Level by level, most frequent first; a single-character word comes before words built on it."""
    singles: dict[str, dict] = {}
    for w in sorted(words, key=lambda w: (w["level"], w["freq"])):
        if len(w["hanzi"]) == 1:
            singles.setdefault(w["hanzi"], w)
    order = 0
    placed: set[str] = set()

    def place(w: dict) -> None:
        nonlocal order
        if w["id"] in placed:
            return
        placed.add(w["id"])
        order += 1
        w["ord"] = order

    # A second reading of the same characters (还 huán after 还 hái) goes to the end of
    # its level, so the two never arrive on the same day.
    first_id: dict[str, str] = {}
    for w in sorted(words, key=lambda w: (w["level"], w["freq"], w["id"])):
        first_id.setdefault(w["hanzi"], w["id"])

    def key(w: dict) -> tuple:
        later = 10**7 if first_id[w["hanzi"]] != w["id"] else 0
        return (w["level"], w["freq"] + later, w["id"])

    for w in sorted(words, key=key):
        if len(w["hanzi"]) > 1:
            for c in w["hanzi"]:
                s = singles.get(c)
                if s and s["level"] <= w["level"]:
                    place(s)
        place(w)


def fold_listed_twice(words: list[dict]) -> int:
    """Make each entry of content/listed_twice.toml's `twice` no word of its own: an entry the HSK
    list gives again for an earlier one, with the same characters and pinyin and a meaning the
    earlier one's page already shows (好 the adverb, so; very, beside 好 good). It gets the source
    "twice", so that it never comes as a new word, and its part of speech joins the earlier entry's
    where that has one (好: adjective, adverb). Words written alike (same_hanzi) are then counted
    among the course's own words alone, since the page of each shows its part of speech to tell
    them apart. Their request of 2026-12-06. Returns the number of entries folded."""
    data = tomllib.loads((CONTENT_DIR / "listed_twice.toml").read_text(encoding="utf-8"))
    by_id = {w["id"]: w for w in words}
    for entry in data.get("twice", []):
        w, into = by_id[entry["id"]], by_id[entry["into"]]
        if w["hanzi"] != into["hanzi"] or py.to_numbered(w["pinyin"]) != py.to_numbered(into["pinyin"]):
            raise ValueError(f"{w['id']} {w['hanzi']} {w['pinyin']} is not {into['id']} {into['hanzi']} listed again")
        w["source"] = "twice"
        if into["pos"] and w["pos"]:
            parts = into["pos"].split("/")
            into["pos"] = "/".join(parts + [p for p in w["pos"].split("/") if p not in parts])
    count: dict[str, int] = defaultdict(int)
    for w in words:
        count[w["hanzi"]] += w["source"] == "hsk"
    for w in words:
        w["same_hanzi"] = int(count[w["hanzi"]] + (w["source"] != "hsk") > 1)
    return len(data.get("twice", []))


def character_entries(words: list[dict], cedict: Cedict) -> list[dict]:
    """An entry of its own for each character of an HSK word that the HSK list has as no word (欢 and 喜
    of 喜欢, 候 of 时候), so that it can come as a new word before the first word built with it
    (Store.characters_of). It is read as the first such word in course order reads it, where CC-CEDICT
    has the character so read, or, where that word says it without its tone, with the same sound (欢
    huān for the huan of 喜欢), and takes CC-CEDICT's meanings for that reading. Its id is "C-" and the
    character, its source "char", its level 0 (no HSK level), and its place in the course (ord) that of
    the word. A character the HSK list has as a word read otherwise gets none (觉 is jiào, to sleep; jué
    in 觉得). Their request of 2026-12-11, when 喜欢 came without 欢."""
    listed = {w["hanzi"] for w in words if len(w["hanzi"]) == 1}
    out: dict[str, dict] = {}
    for w in sorted((w for w in words if w["source"] == "hsk" and len(w["hanzi"]) > 1), key=lambda w: w["ord"]):
        for ch, said in zip(w["hanzi"], tones.syllables(w["hanzi"], w["pinyin"]) or []):
            if ch in listed or ch in out or said.tone is None:  # no tone: a final 儿 said as an r
                continue
            # A name's entries (capitalised pinyin) count only for a word that is a name, and come
            # first for it: 汉 is "Chinese (language)" in 汉语 Hànyǔ, and otherwise "man".
            name = w["pinyin"] != w["pinyin"].lower()
            readings: dict[str, list[tuple[bool, list[str]]]] = defaultdict(list)  # (a name's?, senses)
            sounds: list[tuple[py.Syllable, str]] = []
            for _trad, _simp, pnum, defs in cedict.by_simp.get(ch, []):
                if " " in pnum or (pnum[:1].isupper() and not name):  # more than one syllable, or a name's
                    continue
                marked = py.numbered_to_marked(pnum.lower())
                try:
                    sounds += [] if marked in readings else [(py.split_marked(marked)[0], marked)]
                except ValueError:  # no syllable of its own (r5, the 儿 said as an r)
                    continue
                readings[marked].append((pnum[:1].isupper(), defs))
            same = [r for s, r in sounds if (s.plain, s.tone) == (said.plain, said.tone)]
            if not same and said.tone == py.NEUTRAL:
                same = [r for s, r in sounds if s.plain == said.plain]
            if same:
                entries = sorted(readings[same[0]], key=lambda e: not e[0])  # a name's first
                # not the senses of another traditional character written so in simplified, which
                # CC-CEDICT lists as a variant ("hubbub", from 讙, a variant of 歡, for 欢)
                entries = [e for e in entries if not any("variant of" in x for x in e[1])] or entries
                meanings = clean_defs([x for _name, defs in entries for x in defs])
                if not meanings:  # a name's senses alone, all surnames
                    continue
                out[ch] = {"id": f"C-{ch}", "hanzi": ch, "pinyin": same[0], "meanings": meanings,
                           "pos": None, "level": 0, "source": "char", "freq": None, "ord": w["ord"], "same_hanzi": 0}
    return list(out.values())


# ---------------------------------------------------------------- characters
# Make Me a Hanzi's dictionary.txt asks, under the GNU Lesser General Public License 3, that a changed
# copy say that it was changed and when (since 2026-12-11; build_strokes.NOTICE for graphics.txt)
CHARS_NOTICE = ("The chars table's pinyin, definition, decomposition, etym_type, etym_hint, semantic and phonetic "
                "columns are those of Make Me a Hanzi's dictionary.txt (https://github.com/skishore/makemeahanzi). "
                "tools/build_content.py converted them from its JSON lines into this table on {when}, joining the "
                "readings of each character with commas, and changed nothing else. They are under the GNU Lesser "
                "General Public License 3: licences/makemeahanzi/LGPL.")


def load_chars() -> list[dict]:
    levels: dict[str, int] = {}
    with open(SOURCES / "hsk30" / "hsk30-chars.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            lv = r["Level"]
            levels[r["Hanzi"]] = 7 if not lv.isdigit() else int(lv)
    chars = []
    with open(SOURCES / "makemeahanzi" / "dictionary.txt", encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            ety = d.get("etymology") or {}
            chars.append(
                {
                    "ch": d["character"],
                    "pinyin": ", ".join(d.get("pinyin") or []),
                    "definition": d.get("definition") or "",
                    "decomposition": d.get("decomposition") or "",
                    "etym_type": ety.get("type"),
                    "etym_hint": ety.get("hint"),
                    "semantic": ety.get("semantic"),
                    "phonetic": ety.get("phonetic"),
                    "hsk_level": levels.get(d["character"]),
                }
            )
    return chars


# ---------------------------------------------------------------- poems
def load_poems(char_def: dict[str, str]) -> list[dict]:
    data = tomllib.loads((CONTENT_DIR / "poems.toml").read_text(encoding="utf-8"))
    poems = []
    for i, p in enumerate(data["poem"], 1):
        # Every distinct character with its reading here; the app explains the ones you don't know yet.
        required, glossed = [], []
        for line, line_py in zip(p["lines"], p["pinyin"]):
            sylls = py.split_marked(line_py)
            chars = [c for c in line if HAN.match(c)]
            if len(sylls) != len(chars):
                raise SystemExit(f"poem {p['id']}: pinyin doesn't match {line}")
            for c, s in zip(chars, sylls):
                if c not in required:
                    required.append(c)
                    glossed.append([c, s.marked().lower(), char_def.get(c, "")])
        poems.append(
            {
                "id": p["id"],
                "ord": i,
                "title": p["title"],
                "title_pinyin": p["title_pinyin"],
                "title_en": p["title_en"],
                "author": p["author"],
                "dynasty": p["dynasty"],
                "lines": json.dumps(p["lines"], ensure_ascii=False),
                "pinyin": json.dumps(p["pinyin"], ensure_ascii=False),
                "translation": json.dumps(p["translation"], ensure_ascii=False),
                "note": p.get("note", ""),
                "required_chars": "".join(required),
                "glossed": json.dumps(glossed, ensure_ascii=False),
            }
        )
    return poems


# ---------------------------------------------------------------- sentences
def load_tatoeba(cedict: Cedict) -> list[tuple[int, str, str]]:
    t = SOURCES / "tatoeba"
    cmn: dict[int, str] = {}
    with bz2.open(t / "cmn_sentences.tsv.bz2", "rt", encoding="utf-8") as f:
        for line in f:
            sid, _lang, text = line.rstrip("\n").split("\t", 2)
            text = text.strip()
            nhan = len(HAN.findall(text))
            if not 2 <= nhan <= MAX_SENTENCE_HAN or re.search(r"[A-Za-z]", text):
                continue
            if any(c in cedict.trad_only for c in text):
                continue
            cmn[int(sid)] = text
    links: dict[int, list[int]] = defaultdict(list)
    with bz2.open(t / "cmn-eng_links.tsv.bz2", "rt", encoding="utf-8") as f:
        for line in f:
            a, b = line.split()
            if int(a) in cmn:
                links[int(a)].append(int(b))
    wanted = {e for es in links.values() for e in es}
    eng: dict[int, str] = {}
    with bz2.open(t / "eng_sentences.tsv.bz2", "rt", encoding="utf-8") as f:
        for line in f:
            sid, _lang, text = line.rstrip("\n").split("\t", 2)
            if int(sid) in wanted:
                eng[int(sid)] = text.strip()
    out, seen = [], set()
    for sid in sorted(cmn):
        text = cmn[sid]
        if text in seen:
            continue
        translations = [eng[e] for e in sorted(links.get(sid, [])) if e in eng]
        if not translations:
            continue
        seen.add(text)
        out.append((sid, text, min(translations, key=len)))
    return out


def build_sentences(
    raw: list[tuple[int, str, str]], words: list[dict], cedict: Cedict
) -> tuple[list[tuple], list[tuple]]:
    by_hanzi: dict[str, list[dict]] = defaultdict(list)
    for w in words:
        by_hanzi[w["hanzi"]].append(w)
    for lst in by_hanzi.values():
        lst.sort(key=lambda w: (w.get("ord") or 10**9))
    vocab = set(by_hanzi)

    large_pinyin.load()
    phrases = {}
    for hanzi, same in by_hanzi.items():  # of course words written alike, the one taught first gives the reading
        if len(hanzi) > 1:
            sylls = py.split_marked(ALIKE.get(hanzi, same[0]["pinyin"]))
            if len(sylls) == len(hanzi):
                phrases[hanzi] = [[s.marked()] for s in sylls]
    load_phrases_dict(phrases)
    jieba.setLogLevel(logging.WARNING)
    for h in sorted(vocab, key=lambda h: (len(h), h)):  # in a fixed order: jieba's splitting depends on it
        if len(h) > 1:
            jieba.add_word(h)
    taught = {hanzi: {w["pinyin"] for w in same} for hanzi, same in by_hanzi.items()}

    def unstressed(new: str, own: str) -> bool:
        """Whether `new` is the syllable `own` without its tone (ge for gè)."""
        try:
            a, b = py.split_marked(new)[0], py.split_marked(own)[0]
        except (ValueError, IndexError):
            return False
        return a.plain == b.plain and a.tone == py.NEUTRAL and b.tone != py.NEUTRAL

    def spelt(p: str) -> str:
        """Pinyin without the capitals, spaces, hyphens and apostrophes of a word's spelling."""
        return re.sub(r"[\s'’-]", "", p).lower()

    def as_taught(w: dict, piece: str, sylls: list[str]) -> bool:
        """Whether the course word is read as `sylls` (a syllable for each character of `piece`):
        the same but for its spelling, or for 儿 written as r (zhèr for zhè ér)."""
        own = spelt(w["pinyin"])
        if own == spelt("".join(sylls)):
            return True
        return own.endswith("r") and own == spelt("".join(s for s, c in zip(sylls, piece) if c != "儿")) + "r"

    def split_into_vocab(tok: str) -> list[str] | None:
        n = len(tok)
        best: list[list[str] | None] = [None] * (n + 1)
        best[0] = []
        for i in range(n):
            if best[i] is None:
                continue
            for j in range(i + 1, min(n, i + 8) + 1):
                piece = tok[i:j]
                if piece in vocab and piece not in TWO_WORDS and (best[j] is None or len(best[i]) + 1 < len(best[j])):
                    best[j] = best[i] + [piece]
        return best[n]

    def proper(word: str) -> tuple[str, str, list[str]] | None:
        """CC-CEDICT's pinyin, English and syllables for a sentence word that is a proper noun and
        that the course would cut into pieces with a single character among them (日本 into 日
        and 本); None for any other. A name made of whole course words is spelt well as those
        (北京烤鸭, Běijīng kǎoyā)."""
        if word in vocab or word in NOT_NAMES or word in SPLIT_READINGS or DATES.fullmatch(word):
            return None
        pieces = split_into_vocab(word)
        if pieces is None or all(len(p) > 1 for p in pieces):
            return None
        found = cedict.proper(word)
        return found and (found[0], NAMES_ENGLISH.get(word, found[1]), found[2])

    def proper_head(tok: str) -> tuple[str, str] | None:
        """A word the splitter glued as the proper noun it starts with and the rest: 加拿大人 as
        加拿大 and 人, 日本料理 as 日本 and 料理. A word CC-CEDICT has is left whole (马拉松 doesn't
        start with Marat), but for a people, which is cut like 中国人: 德国人 as 德国 and 人."""
        if not HAN.search(tok) or tok in vocab or cedict.name_gloss(tok):
            return None
        if cedict.by_simp.get(tok) and not (tok.endswith("人") and proper(tok)):
            return None
        for cut in range(len(tok) - 1, 1, -1):
            if proper(tok[:cut]) and split_into_vocab(tok[cut:]) is not None:
                return tok[:cut], tok[cut:]
        return None

    def read_split(
        tok: str, pieces: list[str], apart: list[str], starts: bool,
        flat: list[str], at: int, near: tuple[str, str], loose: bool,
    ) -> list[str]:
        """A syllable for each character of a sentence word that is not a course word and was
        split into course words (`pieces`; `apart` is their reading one by one; `starts`: the
        word starts a clause). Read one by one, a character with several readings gets its
        commonest, which is often not the one it has in the word (还 hái in 还给 huán gěi, 子 zi
        in 天子 tiānzǐ). So the word is read whole: as CC-CEDICT gives it; where CC-CEDICT gives
        several readings, the one of them the pieces have, or else pypinyin's; and where it has
        none, as pypinyin reads the word. A piece that is a course word of several characters
        keeps the course's reading (衣服 yīfu in 穿衣服), and a character keeps its tone where the
        whole word's reading only drops it (个 stays gè in 这个), unless the course teaches the
        character without one (得 de). A word CC-CEDICT doesn't have is no word (很长, 喝得,
        两只), and so are the course words that are two words here (`loose`, 都会): a character
        of theirs is read as CC-CEDICT reads a word it makes with its neighbours inside (随地 and
        吐痰 in 随地吐痰), or else as a character on its own, by read_lone, from the course words
        around it (`flat`, in which the word's first piece is number `at`); only then as pypinyin
        reads the word. SPLIT_AT (by the splitter's words either side, `near`), CLAUSE_START and
        SPLIT_READINGS hold the words all this reads wrongly."""
        for place in ((near[0], tok, near[1]), (near[0], tok, None), (None, tok, near[1])):
            if place in SPLIT_AT:
                return SPLIT_AT[place].split()
        if tok == "还给" and "除了" in "".join(flat[:at]):  # 除了…还给…: gave as well, not gave back
            return ["hái", "gěi"]
        if starts and tok in CLAUSE_START:
            return CLAUSE_START[tok].split()
        if tok in SPLIT_READINGS:
            return SPLIT_READINGS[tok].split()
        whole = [SANDHI.get(c, {}).get(r[0], r[0]) for c, r in zip(tok, pypinyin_pinyin(tok, style=Style.TONE))]
        if len(whole) != len(tok) or len(apart) != len(tok):
            return apart
        listed = [] if loose else cedict.readings(tok)
        if len(listed) == 1:
            read = listed[0]
        elif listed:
            read = apart if apart in listed else whole if whole in listed else listed[0]
        else:
            read = apart if loose else whole
        inside: dict[int, str] = {}  # a character's reading in a dictionary word inside the word, by its place
        begins = [sum(len(p) for p in pieces[:i]) for i in range(len(pieces) + 1)]
        i = 0
        while not listed and i < len(pieces):
            for j in range(len(pieces), i + 1, -1):  # the longest run of pieces first
                found = cedict.readings("".join(pieces[i:j])) if j - i < len(pieces) else []
                if len(found) == 1:
                    inside.update(zip(range(begins[i], begins[j]), found[0]))
                    i = j - 1
                    break
            i += 1
        # the characters pypinyin reads in no phrase: those have its commonest reading, whatever they
        # mean. In a phrase its reading stands (为 in 天下为公), but for 地 and 得, which its phrases get
        # wrong (不停地 as dì)
        single, pos = set(range(len(tok))) if loose else set(), 0
        for word in pypinyin_words.cut(tok):
            if len(word) == 1:
                single.add(pos)
            pos += len(word)
        out: list[str] = []
        for i, piece in enumerate(pieces):
            pos = len(out)
            out += (apart if len(piece) > 1 else read)[pos : pos + len(piece)]
            if len(piece) > 1:
                continue
            alone = None if listed else inside.get(pos) or read_lone(piece, flat, at + i, phrase=pos not in single)
            # but not one that only drops the character's tone, unless the course teaches it both ways (得)
            drops = bool(alone) and unstressed(alone, apart[pos])
            if alone and not (drops and (alone not in taught[piece] or len(taught[piece]) == 1)):
                out[pos] = alone
            elif unstressed(out[pos], apart[pos]) and out[pos] not in taught[piece]:
                out[pos] = apart[pos]
        return out

    kinds = {hanzi: set("/".join(w.get("pos") or "" for w in same).split("/")) - {""} for hanzi, same in by_hanzi.items()}

    def kind(tok: str) -> set[str]:
        """The course's parts of speech for a word; for a word it has none for, its last character's."""
        return kinds.get(tok) or kinds.get(tok[-1:], set())

    def verbish(tok: str) -> bool:
        """Whether the word is a verb or an adjective that 得 or 过 can lean on (跑 in 跑得快)."""
        return bool(kind(tok) & {"V", "Adj"}) and tok not in HELPING and tok[-1:] not in HELPING

    def two_words(tok: str, prev: str, nxt: str) -> bool:
        """Whether a course word is here two words that only stand side by side: those of
        TWO_WORDS; 穿着 before what is worn (穿 着, not the noun chuānzhuó); 得了 after a verb
        (帮得了, de liǎo, not déle); 背着 before what is carried on the back (bēi zhe, not bèizhe,
        behind someone's back); 同行 that isn't someone of the same trade (伴我同行)."""
        if tok in TWO_WORDS:
            return True
        if tok == "穿着":
            return bool(HAN.search(nxt)) and nxt not in ("上", "打扮") and nxt[:1] != "前"
        if tok == "得了":
            return verbish(prev) and prev != "并"
        if tok == "背着":
            return nxt in ("书包", "包", "背包", "行李", "孩子")
        return tok == "同行" and prev not in ("的", "是", "个", "位", "名")

    def read_lone(
        ch: str, flat: list[str], j: int, near: tuple[str, str] | None = None, phrase: bool = False
    ) -> str | None:
        """The reading of a character that is a sentence word on its own, or a character of a word
        that is none (read_split), from the course words either side (`flat[j]` is the character;
        `near` is the splitter's words either side of one that is a word on its own, which
        LONE_AT's older entries name); None to leave it pypinyin's. `phrase`: pypinyin reads it in
        a phrase, and then only LONE_AT and the rules for 地 and 得 are let to say otherwise. In
        turn: LONE_AT; the rules below for the
        characters whose reading follows from their neighbours (了 is liǎo in 来得了; 长 is zhǎng
        before 得 or 着; 地 is dì at the end of a sentence; 数 is shù before a number; 得 is de
        after a verb, dé before a
        noun and děi before a verb; 过 is guo after a verb; 只 and 种 are measure words after a
        number or 这; 为 is wéi after 以 or a verb of naming, and before a figure; 还 is huán before
        what is given back; 落 is là in 把…落在; 当 is dàng in 把…当…; 啊 and 哦 by their place in
        the clause);
        LONE_DEFAULT; and the course's reading, where it teaches one only (教 jiāo, for which
        pypinyin gives jiào)."""
        prev, nxt = flat[j - 1] if j else "", flat[j + 1] if j + 1 < len(flat) else ""
        for before, after in ([near] if near else []) + [(prev, nxt)]:
            for at in ((before, ch, after), (before, ch, None), (None, ch, after)):
                if at in LONE_AT:
                    return LONE_AT[at]
        if phrase and ch not in "地得":
            return None
        first = max((i + 1 for i in range(j) if not HAN.search(flat[i])), default=0)
        clause = "".join(flat[first:j])  # the words before it since the last stop
        after = nxt + (flat[j + 2] if j + 2 < len(flat) else "")
        if ch == "了" and prev == "得" and j >= 2 and verbish(flat[j - 2]) and flat[j - 2] != "并":
            return "liǎo"  # 来得了, 帮得了: can
        if ch == "长" and (nxt in ("得", "着", "回", "有", "不大") or after in ("不大", "不高")):
            return "zhǎng"  # grows
        if ch == "地" and nxt[:1] in ("", "。", "！", "？", ".", "!", "?"):
            return "dì"  # 玉米地。 is ground: the 地 of 慢慢地 has a verb after it
        if ch == "数" and (nxt[:1] in COUNTING or nxt in ("里", "个")):
            return "shù"  # several
        if ch == "得":
            if nxt in DEGREE or after in DEGREE or (verbish(prev) and prev not in ("还", "准")) or prev == "快":
                return "de"
            if prev[-1:] in NUMBERS and nxt[:1] in NUMBERS:
                return "dé"  # 二得三: makes
            return "dé" if not HAN.search(nxt) or nxt in ("了", "过") or kinds.get(nxt) == {"N"} else "děi"
        if ch == "过":
            return "guo" if verbish(prev) else "guò"
        if ch == "只":
            if prev in ("这", "那") and nxt in HELPING:
                return "zhǐ"  # 那只会…: that only…
            thing = near[1] if near else nxt  # the splitter's word after it: 老狗 in 这是只老狗
            return "zhī" if prev[-1:] in COUNTING or (prev[-1:] in "了有是" and kind(thing) == {"N"}) else "zhǐ"
        if ch == "种":
            return "zhǒng" if prev[-1:] in COUNTING | set("是么各某同另多有少换") or prev[-1:].isdigit() else "zhòng"
        if ch == "为":
            named = "以" in flat[first:j] or prev in BECOMING
            named = named or any(v in clause for v in ("任命", "选", "称", "看待", "翻译"))
            return "wéi" if named or nxt[:1].isdigit() else "wèi"
        if ch == "还":
            back = nxt in ("了", "的", "回去", "回来", "我", "你", "他", "她", "钱", "债")
            return "huán" if back or ("把" in clause and nxt in ("到", "上")) else "hái"
        if ch == "落":
            return "là" if nxt.startswith("在") and "把" in clause else "luò"
        if ch == "当" and ("把" in clause or "拿" in clause):
            return "dàng"
        if ch == "啊":
            return "a" if HAN.search(prev) else "á" if nxt[:1] in "？?" else "ā"
        if ch == "哦":
            return "o" if HAN.search(prev) and not HAN.search(nxt) else "ò"
        if ch in LONE_DEFAULT:
            return LONE_DEFAULT[ch]
        return next(iter(taught[ch])) if len(taught[ch]) == 1 else None

    def choose(hanzi: str, reading: str, sure: bool) -> dict:
        """The course word written `hanzi` that is read so: exactly, if the reading is `sure`
        (a word's own, or a piece's from the word it is in); or else but for the tones (a
        character on its own gets its commonest reading, whatever it means there); or else the
        one taught first."""
        cands = by_hanzi[hanzi]
        for same in (
            lambda w: sure and spelt(w["pinyin"]) == spelt(reading),
            lambda w: toneless(w["pinyin"]) == toneless(reading),
        ):
            for w in cands:
                if same(w):
                    return w
        return cands[0]

    sentences, needs = [], []
    for sid, zh, en in raw:
        tokens_out, need, ok = [], [], True
        toks = []
        for tok in jieba.lcut(zh):
            toks += proper_head(tok) or [tok]
        # each of the splitter's words as the course words it is made of (itself, if it is one, a
        # name or not Chinese), and all of them in a row: what read_lone reads a character by
        parts: list[list[str] | None] = []
        names: list[str | None] = []
        places: list[tuple[str, str, list[str]] | None] = []  # the proper nouns among them
        loose: list[bool] = []
        for k, tok in enumerate(toks):
            near = (toks[k - 1] if k else "", toks[k + 1] if k + 1 < len(toks) else "")
            loose.append(tok in vocab and two_words(tok, *near) and all(c in vocab for c in tok))
            names.append(None if not HAN.search(tok) or tok in vocab else cedict.name_gloss(tok))
            places.append(None if not HAN.search(tok) or names[k] else proper(tok))
            if places[k]:
                names[k] = places[k][1]
            if loose[k]:
                parts.append(list(tok))
            elif not HAN.search(tok) or tok in vocab or names[k]:
                parts.append([tok])
            else:
                parts.append(split_into_vocab(tok))
        flat = [piece for pieces in parts for piece in pieces or []]
        at = 0
        for k, tok in enumerate(toks):
            pieces, first = parts[k], at
            at += len(pieces or [])
            if not HAN.search(tok):
                tokens_out.append([tok, None, "", None])
                continue
            if places[k]:  # one word in the sentence, which still needs the course words it is written with
                reading, _english, sylls = places[k]
                tokens_out.append([tok, None, reading, names[k]])
                pos = 0
                for piece in split_into_vocab(tok):
                    w = choose(piece, joined(sylls[pos : pos + len(piece)]), True)
                    pos += len(piece)
                    if w["id"] not in need:
                        need.append(w["id"])
                continue
            if names[k]:
                reading = joined([s[0] for s in pypinyin_pinyin(tok, style=Style.TONE)])
                reading = reading[:1].upper() + reading[1:]
                tokens_out.append([tok, None, reading, names[k]])
                continue
            if pieces is None:
                ok = False
                break
            near = (toks[k - 1] if k else "", toks[k + 1] if k + 1 < len(toks) else "")
            # pypinyin returns one list per character; regroup per piece.
            readings = [r[0] for r in pypinyin_pinyin(pieces, style=Style.TONE)]
            lone = read_lone(tok, flat, first, near) if pieces == [tok] and len(tok) == 1 else None
            if lone:
                readings = [lone]
            if len(pieces) > 1:
                starts = not tokens_out or not HAN.search(tokens_out[-1][0])
                readings = read_split(tok, pieces, readings, starts, flat, first, near, loose[k])
            pos = 0
            for piece in pieces:
                sylls = readings[pos : pos + len(piece)]
                reading = joined(sylls)
                pos += len(piece)
                w = choose(piece, reading, len(pieces) > 1 or len(piece) > 1 or bool(lone))
                if len(piece) > 1 and as_taught(w, piece, sylls):
                    reading = w["pinyin"]  # as the course spells the word: Zhōngguó, wèi shénme, zhèr
                tokens_out.append([piece, w["id"], reading, None])
                if w["id"] not in need:
                    need.append(w["id"])
        if not ok or not need:
            continue
        pin = " ".join(t[2] if t[2] else t[0] for t in tokens_out)
        pin = re.sub(r"\s+([，。！？、：；,.!?:;”’）)])", r"\1", pin)
        pin = re.sub(r"([“‘（(])\s+", r"\1", pin)
        sentences.append(
            (sid, zh, en, pin, json.dumps(tokens_out, ensure_ascii=False), len(HAN.findall(zh)))
        )
        needs.extend((sid, wid) for wid in need)
    return sentences, needs


# ---------------------------------------------------------------- main
def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    t0 = time.time()
    cedict = Cedict(SOURCES / "cedict" / "cedict.txt.gz")
    log.info("CC-CEDICT: %d headwords, %d traditional-only characters", len(cedict.by_simp), len(cedict.trad_only))

    hsk = load_hsk(cedict)
    teaching_order(hsk)
    for w in hsk:
        w["source"] = "hsk"
    log.info("HSK 3.0: %d words", len(hsk))
    log.info("Entries listed again for an earlier one, folded into it: %d", fold_listed_twice(hsk))
    characters = character_entries(hsk, cedict)
    log.info("Characters of HSK words that the list has as no word, as entries of their own: %d", len(characters))

    chars = load_chars()
    for c in chars:
        c["readings"] = json.dumps(char_readings(cedict, c["ch"]), ensure_ascii=False)
    char_def = {c["ch"]: c["definition"] for c in chars}

    poems = load_poems(char_def)

    raw = load_tatoeba(cedict)
    log.info("Tatoeba: %d simplified sentences with English", len(raw))
    sentences, needs = build_sentences(raw, hsk, cedict)
    log.info("Sentences made only of known vocabulary: %d", len(sentences))

    tmp = CONTENT_DB.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript(SCHEMA)
    db.executemany(
        "INSERT INTO words VALUES (:id,:hanzi,:pinyin,:meanings,:pos,:level,:source,:freq,:ord,:same_hanzi)",
        [
            {
                **{"freq": None, "ord": None, "same_hanzi": 0},
                **w,
                "meanings": json.dumps(w["meanings"], ensure_ascii=False),
            }
            for w in hsk + characters
        ],
    )
    db.executemany(
        "INSERT INTO chars VALUES (:ch,:pinyin,:definition,:decomposition,:etym_type,:etym_hint,:semantic,:phonetic,"
        ":hsk_level,:readings)",
        chars,
    )
    db.executemany("INSERT INTO sentences VALUES (?,?,?,?,?,?)", sentences)
    db.executemany("INSERT INTO sentence_need VALUES (?,?)", needs)
    db.executemany(
        "INSERT INTO poems VALUES (:id,:ord,:title,:title_pinyin,:title_en,:author,:dynasty,:lines,:pinyin,:translation,:note,:required_chars,:glossed)",
        poems,
    )
    built = time.strftime("%Y-%m-%d %H:%M")
    db.executemany(
        "INSERT INTO meta VALUES (?,?)",
        [("built_at", built), ("chars_notice", CHARS_NOTICE.format(when=built))],
    )
    db.commit()
    log.info("Stroke data: %d characters", add_strokes(db))
    log.info("Words a look-alike character also makes: %d", add_twins(db))
    db.close()
    tmp.replace(CONTENT_DB)
    log.info("Wrote %s in %.0f s", CONTENT_DB, time.time() - t0)


if __name__ == "__main__":
    sys.exit(main())
