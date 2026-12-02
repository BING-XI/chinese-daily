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
from collections import defaultdict
from pathlib import Path

import jieba
from pypinyin import Style, load_phrases_dict, pinyin as pypinyin_pinyin
from pypinyin_dict.phrase_pinyin_data import large_pinyin

from chinese_daily import pinyin as py
from chinese_daily import tones
from chinese_daily.paths import CONTENT_DB, CONTENT_DIR, SOURCES

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_strokes import add_strokes  # noqa: E402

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
    "葡萄牙": "pú táo yá", "葡萄牙人": "pú táo yá rén", "辩护士": "biàn hù shì",
    "待在家里": "dāi zài jiā li", "再待": "zài dāi", "人待": "rén dāi", "这待": "zhè dāi", "正待": "zhèng dāi",
    "我待": "wǒ dāi", "想待": "xiǎng dāi", "上待": "shàng dāi", "砍倒": "kǎn dǎo", "树倒": "shù dǎo",
    "刮倒": "guā dǎo", "烧干": "shāo gān",
}
# A word read otherwise where it starts a clause: 不了，谢谢 (no, thanks) against 去不了 (can't go).
CLAUSE_START = {"不了": "bù le"}
assert all(len(reading.split()) == len(word) for word, reading in (SPLIT_READINGS | CLAUSE_START).items())
# Course words written alike and read differently (地方 is dìfang, a place, and dìfāng, local). A
# sentence can't tell them apart, so it gets the reading of the one taught first; these it gets in
# their other reading, the one the sentences they come in mean (checked on 2026-12-02).
ALIKE = {"转动": "zhuàndòng", "地道": "dìdao", "大意": "dàyi"}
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

    def name_gloss(self, word: str) -> str | None:
        """'Tom' for 汤姆: transliterated given names Tatoeba uses a lot."""
        for _trad, _simp, pnum, defs in self.by_simp.get(word, []):
            if pnum[:1].isupper():
                for d in defs:
                    m = re.fullmatch(r"(.+?) \((?:name|given name|personal name)\)", d)
                    if m:
                        return m.group(1)
        return None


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


# ---------------------------------------------------------------- characters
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

    def split_into_vocab(tok: str) -> list[str] | None:
        n = len(tok)
        best: list[list[str] | None] = [None] * (n + 1)
        best[0] = []
        for i in range(n):
            if best[i] is None:
                continue
            for j in range(i + 1, min(n, i + 8) + 1):
                piece = tok[i:j]
                if piece in vocab and (best[j] is None or len(best[i]) + 1 < len(best[j])):
                    best[j] = best[i] + [piece]
        return best[n]

    def read_split(tok: str, pieces: list[str], apart: list[str], starts: bool) -> list[str]:
        """A syllable for each character of a sentence word that is not a course word and was
        split into course words (`pieces`; `apart` is their reading one by one; `starts`: the
        word starts a clause). Read one by one, a character with several readings gets its
        commonest, which is often not the one it has in the word (还 hái in 还给 huán gěi, 子 zi
        in 天子 tiānzǐ). So the word is read whole: as CC-CEDICT gives it; where CC-CEDICT gives
        several readings, the one of them the pieces have, or else pypinyin's; and where it has
        none, as pypinyin reads the word. A piece that is a course word of several characters
        keeps the course's reading (衣服 yīfu in 穿衣服), and a character keeps its tone where the
        whole word's reading only drops it (个 stays gè in 这个), unless the course teaches the
        character without one (得 de). SPLIT_READINGS and CLAUSE_START hold the words this reads
        wrongly."""
        if starts and tok in CLAUSE_START:
            return CLAUSE_START[tok].split()
        if tok in SPLIT_READINGS:
            return SPLIT_READINGS[tok].split()
        whole = [SANDHI.get(c, {}).get(r[0], r[0]) for c, r in zip(tok, pypinyin_pinyin(tok, style=Style.TONE))]
        if len(whole) != len(tok) or len(apart) != len(tok):
            return apart
        listed = cedict.readings(tok)
        if len(listed) == 1:
            read = listed[0]
        elif listed:
            read = apart if apart in listed else whole if whole in listed else listed[0]
        else:
            read = whole
        out: list[str] = []
        for piece in pieces:
            pos = len(out)
            out += (apart if len(piece) > 1 else read)[pos : pos + len(piece)]
            if len(piece) == 1 and unstressed(out[pos], apart[pos]) and out[pos] not in taught[piece]:
                out[pos] = apart[pos]
        return out

    def choose(hanzi: str, reading: str, sure: bool) -> dict:
        """The course word written `hanzi` that is read so: exactly, if the reading is `sure`
        (a word's own, or a piece's from the word it is in); or else but for the tones (a
        character on its own gets its commonest reading, whatever it means there); or else the
        one taught first."""
        cands = by_hanzi[hanzi]
        for same in (lambda w: sure and w["pinyin"] == reading, lambda w: toneless(w["pinyin"]) == toneless(reading)):
            for w in cands:
                if same(w):
                    return w
        return cands[0]

    sentences, needs = [], []
    for sid, zh, en in raw:
        tokens_out, need, ok = [], [], True
        for tok in jieba.lcut(zh):
            if not HAN.search(tok):
                tokens_out.append([tok, None, "", None])
                continue
            pieces = [tok] if tok in vocab else None
            if pieces is None:
                name = cedict.name_gloss(tok)
                if name:
                    reading = "".join(s[0] for s in pypinyin_pinyin(tok, style=Style.TONE))
                    reading = reading[:1].upper() + reading[1:]
                    tokens_out.append([tok, None, reading, name])
                    continue
                pieces = split_into_vocab(tok)
            if pieces is None:
                ok = False
                break
            # pypinyin returns one list per character; regroup per piece.
            readings = [r[0] for r in pypinyin_pinyin(pieces, style=Style.TONE)]
            if len(pieces) > 1:
                starts = not tokens_out or not HAN.search(tokens_out[-1][0])
                readings = read_split(tok, pieces, readings, starts)
            pos = 0
            for piece in pieces:
                reading = "".join(readings[pos : pos + len(piece)])
                pos += len(piece)
                w = choose(piece, reading, len(pieces) > 1 or len(piece) > 1)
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
            for w in hsk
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
    db.executemany(
        "INSERT INTO meta VALUES (?,?)",
        [("built_at", time.strftime("%Y-%m-%d %H:%M"))],
    )
    db.commit()
    log.info("Stroke data: %d characters", add_strokes(db))
    db.close()
    tmp.replace(CONTENT_DB)
    log.info("Wrote %s in %.0f s", CONTENT_DB, time.time() - t0)


if __name__ == "__main__":
    sys.exit(main())
