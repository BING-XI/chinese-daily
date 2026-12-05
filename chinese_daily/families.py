"""
Family tests: a page that tests together the words you have begun that belong together, asked for
on 2026-12-03 ("For new characters like this one, I'd like to be tested with groups of similar words
in terms of the constituent characters and sub-characters"), of three kinds:

- the words with a character: 什么 and 怎么 have 么, 人们 and 大人 have 人;
- the words with a part: 怎, 作 and 昨 have 乍, and 想, 您 and 忙 have 心, its side form 忄 counting as
  the part (SIDE_FORMS), from each character's parts in Make Me a Hanzi (Store.char, decomposition),
  together with the word that is the part itself (大 with 天 and 太); a part that means nothing of
  its own there, or is in too many characters, makes no family (NO_FAMILY);
- the words of a kind: question words, pronouns, opposites (content/families.toml).

A family with the same words as another is left out, kinds kept before characters and characters
before parts. A family is tested once FAMILY_LEAST of its words are begun, again whenever a word has joined it
since its last test, and again FAMILY_DAYS days after that; at most FAMILIES_A_DAY a day (`due`),
the families a word begun today has joined first. A test is a reading test of up to FAMILY_MOST of
its words on one page (`test_words`): the words begun today first, then the weakest. Its answers
are practice tries, and a word got wrong on it does not come back for it, so that a family test
never lengthens a lesson by more than its page (session.py).
"""

from __future__ import annotations

import tomllib
from collections import Counter
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from . import pinyin as py
from . import tones
from .paths import CONTENT_DIR

FAMILY_LEAST = 2  # words begun that a family needs before it is tested
FAMILY_MOST = 6  # words on a family's page, at most
FAMILY_DAYS = 14  # a family is tested again this many days after its last test
FAMILIES_A_DAY = 3  # family tests in a day, at most
# a part's side form, as it stands at the side of a character, and the part it is
SIDE_FORMS = {"忄": "心", "亻": "人", "氵": "水", "扌": "手", "讠": "言", "饣": "食", "钅": "金", "纟": "糸",
              "灬": "火", "刂": "刀", "犭": "犬", "礻": "示", "衤": "衣", "⺮": "竹", "艹": "艸", "⻊": "足"}
STROKES = set("一丨丿丶乙亅乛㇏？")  # single strokes, and Make Me a Hanzi's unknown part, which make no family
# Parts that make no family (since 2026-12-04). Four are fragments that mean nothing of their own in
# the characters they are in: 厶 in 去, 能 and 么; 丷 in 来 and 前; 冂 in 用 and 两; 寸 in 对, 过 and
# 时. 人, with its side form 亻, is in so many characters (20 of their first 122 words: 你, 他, 们,
# 个, 会, 做 …) that it sets no words apart from the rest.
NO_FAMILY = set("厶丷冂寸人")
IDS = set("⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻")  # how parts are put together, not parts


@dataclass(frozen=True)
class Family:
    id: str  # "char:么", "part:心", "kind:question-words"
    kind: str  # char | part | kind
    name: str  # the page's title
    words: tuple[str, ...]  # the words begun in it, in course order


@lru_cache(maxsize=4)
def kinds(path: Path = CONTENT_DIR / "families.toml") -> list[tuple[str, str, tuple[str, ...]]]:
    """(id, name, the words as listed) of each family of a kind."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return []
    return [(f["id"], f["name"], tuple(f["words"])) for f in data.get("family", [])]


def resolve(store, entry: str) -> list[str]:
    """The course words a listed word stands for: those with its characters, and with its reading
    if it gives one ("长:cháng")."""
    hanzi, _, reading = entry.partition(":")
    rows = store.db.execute("SELECT id, pinyin FROM c.words WHERE hanzi=? AND source='hsk' ORDER BY ord",
                            (hanzi,)).fetchall()
    return [wid for wid, pin in rows if not reading or py.to_numbered(pin) == py.to_numbered(reading)]


def parts(store, ch: str) -> set[str]:
    """A character's parts, a side form as its part (忄 as 心); none for a part that is a stroke
    or makes no family (NO_FAMILY)."""
    info = store.char(ch)
    found = {SIDE_FORMS.get(c, c) for c in (info.decomposition if info else "") if c not in IDS}
    return {c for c in found if c not in STROKES and c not in NO_FAMILY and c != ch}


def families(store) -> list[Family]:
    """Every family with FAMILY_LEAST or more words begun: of characters, parts and kinds."""
    begun = store.db.execute("SELECT w.id, w.hanzi FROM memory m JOIN c.words w ON w.id = m.word_id ORDER BY w.ord").fetchall()
    ids = [wid for wid, _ in begun]
    out = []
    by_char: dict[str, list[str]] = {}
    by_part: dict[str, list[str]] = {}
    for wid, hanzi in begun:
        for ch in dict.fromkeys(hanzi):
            by_char.setdefault(ch, []).append(wid)
            for part in parts(store, ch):
                if wid not in by_part.setdefault(part, []):
                    by_part[part].append(wid)
    for wid, hanzi in begun:  # the word that is the part itself belongs with the words that have it: 大 with 天 and 太
        if hanzi in by_part and wid not in by_part[hanzi]:
            by_part[hanzi] = sorted(by_part[hanzi] + [wid], key=ids.index)
    for ch, words in by_char.items():
        if len(words) >= FAMILY_LEAST:
            # the readings its words give it, the commonest first (until 2026-12-04 Make Me a Hanzi's
            # first reading, which titled the words with 地 dì "Words with 地 de")
            said = Counter(py.mark(s.plain, s.tone) for w in map(store.word, words)
                           for c, s in zip(w.hanzi, tones.syllables(w.hanzi, w.pinyin) or []) if c == ch)
            reading = ", ".join(r for r, _n in said.most_common())
            out.append(Family(f"char:{ch}", "char", f"Words with {ch} {reading}".strip(), tuple(words)))
    side = {part: [s for s, p in SIDE_FORMS.items() if p == part] for part in by_part}
    for part, words in by_part.items():
        if len(words) >= FAMILY_LEAST:
            forms = " or ".join([part] + side[part])
            out.append(Family(f"part:{part}", "part", f"Words with the part {forms}", tuple(words)))
    for fid, name, listed in kinds():
        words = [wid for entry in listed for wid in resolve(store, entry) if wid in ids]
        words = sorted(dict.fromkeys(words), key=ids.index)
        if len(words) >= FAMILY_LEAST:
            out.append(Family(f"kind:{fid}", "kind", name, tuple(words)))
    # a family with the same words as another is the same test: kinds kept first, then characters
    # (什么 and 怎么 are the question words, and the words with 么, and with its part 厶)
    kept, seen = [], set()
    for f in sorted(out, key=lambda f: ("kind", "char", "part").index(f.kind)):
        if frozenset(f.words) not in seen:
            seen.add(frozenset(f.words))
            kept.append(f)
    return kept


def due(store, day: date) -> list[Family]:
    """The families to test on `day` (see the top of this file), the most urgent first: those a
    word begun today has joined, of kinds, then characters, then parts; then those joined by
    another word since their last test, or never tested; then those tested FAMILY_DAYS ago or more,
    the longest ago first. None once FAMILIES_A_DAY have been tested that day."""
    tested = {fid: (date.fromisoformat(d), words.split()) for fid, d, words in
              store.db.execute("SELECT family, day, words FROM family_tests")}
    left = FAMILIES_A_DAY - sum(1 for d, _ in tested.values() if d == day)
    if left <= 0:
        return []
    today = set(store.introduced_on(day))
    order = {"kind": 0, "char": 1, "part": 2}
    ranked = []
    for f in families(store):
        last = tested.get(f.id)
        if last is not None and last[0] == day:
            continue
        joined = last is None or bool(set(f.words) - set(last[1]))
        if joined and today & set(f.words):
            rank = (0, order[f.kind], -len(f.words))
        elif joined:
            rank = (1, order[f.kind], -len(f.words))
        elif (day - last[0]).days >= FAMILY_DAYS:
            rank = (2, last[0].toordinal(), 0)
        else:
            continue
        ranked.append((rank, f))
    return [f for _, f in sorted(ranked, key=lambda r: r[0])][:left]


def test_words(store, family: Family, day: date) -> list[str]:
    """The words a family's page tests: FAMILY_MOST at most, the words begun today first, then the
    weakest by their reading score; in course order on the page."""
    today = set(store.introduced_on(day))
    score = {wid: store.memory(wid).score(day) for wid in family.words}
    chosen = sorted(family.words, key=lambda w: (w not in today, score[w]))[:FAMILY_MOST]
    return [w for w in family.words if w in chosen]


def find(store, family_id: str) -> Family | None:
    return next((f for f in families(store) if f.id == family_id), None)
