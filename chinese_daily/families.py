"""Word-family grouping and scheduling for combined reading tests.

Groups begun words by shared category (content/families.toml), shared character, or shared
component, and selects which families are due for practice. See docs/reading.md and docs/lesson.md."""

from __future__ import annotations

import re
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
SIDE_FORMS = {"忄": "心", "⺗": "心", "亻": "人", "氵": "水", "扌": "手", "讠": "言", "饣": "食", "钅": "金",
              "糸": "纟", "灬": "火", "刂": "刀", "犭": "犬", "礻": "示", "衤": "衣", "⺮": "竹", "艸": "艹",
              "⻊": "足", "⺼": "肉"}
RARE_SIDE = frozenset("艸糸⺗")  # shown in the label only when a word in the family actually uses it
STROKES = set("一丨丿丶乙亅乛㇏？")  # single strokes, and Make Me a Hanzi's unknown part, which make no family
# Parts excluded from family grouping: four meaningless fragments (厶 in 去/能/么, 丷 in 来/前,
# 冂 in 用/两, 寸 in 对/过/时) and 人/亻, which appears in too many common words to group meaningfully.
NO_FAMILY = set("厶丷冂寸人")
IDS = set("⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻")  # how parts are put together, not parts
WORD_ID_RE = re.compile(r"L\d+-\d+")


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
    ("长:cháng") or explicit word id ("两:L1-0215", "L1-0215") if it gives one."""
    if WORD_ID_RE.fullmatch(entry):
        rows = store.db.execute("SELECT id FROM c.words WHERE id=? AND source='hsk'", (entry,)).fetchall()
        return [wid for (wid,) in rows]
    hanzi, _, spec = entry.partition(":")
    if spec and WORD_ID_RE.fullmatch(spec):
        rows = store.db.execute("SELECT id FROM c.words WHERE id=? AND hanzi=? AND source='hsk'",
                                (spec, hanzi)).fetchall()
        return [wid for (wid,) in rows]
    rows = store.db.execute("SELECT id, pinyin FROM c.words WHERE hanzi=? AND source='hsk' ORDER BY ord",
                            (hanzi,)).fetchall()
    return [wid for wid, pin in rows if not spec or py.to_numbered(pin) == py.to_numbered(spec)]


def _parts_from(ch: str, decomp: str) -> set[str]:
    found = {SIDE_FORMS.get(c, c) for c in decomp if c not in IDS}
    return {c for c in found if c not in STROKES and c not in NO_FAMILY and c != ch}


def parts(store, ch: str) -> set[str]:
    """A character's parts, a side form as its part (忄 as 心); none for a part that is a stroke
    or makes no family (NO_FAMILY)."""
    info = store.char(ch)
    return _parts_from(ch, info.decomposition if info else "")


def families(store) -> list[Family]:
    """Every family with FAMILY_LEAST or more words begun: of characters, parts and kinds."""
    begun = store.db.execute(
        "SELECT w.id, w.hanzi, w.pinyin, w.source FROM memory m JOIN c.words w ON w.id = m.word_id ORDER BY w.ord"
    ).fetchall()
    ids = [wid for wid, _hz, _pin, _src in begun]
    id_pos = {wid: i for i, wid in enumerate(ids)}
    by_id = {wid: (hz, pin) for wid, hz, pin, _src in begun}
    hsk_by_id = {wid: (hz, pin) for wid, hz, pin, src in begun if src == "hsk"}
    hsk_by_hanzi: dict[str, list[tuple[str, str]]] = {}
    for wid, hz, pin, src in begun:
        if src == "hsk":
            hsk_by_hanzi.setdefault(hz, []).append((wid, pin))

    all_chars = {c for _wid, hz, _pin, _src in begun for c in hz}
    decomps: dict[str, str] = {}
    if all_chars:
        marks = ",".join("?" * len(all_chars))
        decomps = dict(store.db.execute(
            f"SELECT ch, coalesce(decomposition, '') FROM c.chars WHERE ch IN ({marks})", tuple(all_chars)
        ).fetchall())
    char_parts = {ch: _parts_from(ch, decomps.get(ch, "")) for ch in all_chars}

    out = []
    by_char: dict[str, list[str]] = {}
    by_part: dict[str, list[str]] = {}
    for wid, hanzi, _pin, _src in begun:
        for ch in dict.fromkeys(hanzi):
            by_char.setdefault(ch, []).append(wid)
            for part in char_parts[ch]:
                if wid not in by_part.setdefault(part, []):
                    by_part[part].append(wid)
    for wid, hanzi, _pin, _src in begun:  # the word that is the part itself belongs with the words that have it: 大 with 天 and 太
        if hanzi in by_part and wid not in by_part[hanzi]:
            by_part[hanzi] = sorted(by_part[hanzi] + [wid], key=id_pos.__getitem__)
    for ch, words in by_char.items():
        if len(words) >= FAMILY_LEAST:
            # Readings this character takes across the family's words, most common first,
            # so a family built on 地 dì is not titled with Make Me a Hanzi's first reading (de).
            said = Counter(py.mark(s.plain, s.tone) for wid in words
                           for c, s in zip(by_id[wid][0], tones.syllables(*by_id[wid]) or [])
                           if c == ch and s.tone is not None)
            if ch == "儿" and "ér" in said:
                said.pop("er", None)
            reading = ", ".join(r for r, _n in said.most_common())
            out.append(Family(f"char:{ch}", "char", f"Words with {ch} {reading}".strip(), tuple(words)))
    side = {part: [s for s, p in SIDE_FORMS.items() if p == part] for part in by_part}
    for part, words in by_part.items():
        if len(words) >= FAMILY_LEAST:
            used_raw = {c for wid in words for ch in by_id[wid][0] for c in decomps.get(ch, "")}
            shown_sides = [s for s in side[part] if s not in RARE_SIDE or s in used_raw]
            forms = " or ".join([part] + shown_sides)
            out.append(Family(f"part:{part}", "part", f"Words with the part {forms}", tuple(words)))

    def resolve_begun(entry: str) -> list[str]:
        if WORD_ID_RE.fullmatch(entry):
            return [entry] if entry in hsk_by_id else []
        hanzi, _, spec = entry.partition(":")
        if spec and WORD_ID_RE.fullmatch(spec):
            return [spec] if spec in hsk_by_id and hsk_by_id[spec][0] == hanzi else []
        rows = hsk_by_hanzi.get(hanzi, ())
        if not spec:
            return [wid for wid, _pin in rows]
        want = py.to_numbered(spec)
        return [wid for wid, pin in rows if py.to_numbered(pin) == want]

    for fid, name, listed in kinds():
        words = [wid for entry in listed for wid in resolve_begun(entry)]
        words = sorted(dict.fromkeys(words), key=id_pos.__getitem__)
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


def due(store, day: date, limit: int | None = None) -> list[Family]:
    """The families to test on `day` (see docs/reading.md): those a word begun today has joined
    first, then those joined since their last test or never tested, then those tested FAMILY_DAYS
    ago or more. Round-robins across kind, char, and part families within each tier so radical
    (`part:`) families are never starved behind character/kind families. Capped at `limit` (or
    FAMILIES_A_DAY) minus any already tested on `day`."""
    tested = {fid: (date.fromisoformat(d), words.split()) for fid, d, words in
              store.db.execute("SELECT family, day, words FROM family_tests")}
    cap = FAMILIES_A_DAY if limit is None else min(FAMILIES_A_DAY, limit)
    left = cap - sum(1 for d, _ in tested.values() if d == day)
    if left <= 0:
        return []
    today = set(store.introduced_on(day))
    order = ("kind", "char", "part")
    # Tier 0: joined by a word begun today; Tier 1: joined earlier / never tested; Tier 2: periodic refresh
    tiers: dict[int, dict[str, list[tuple[tuple, Family]]]] = {
        t: {k: [] for k in order} for t in (0, 1, 2)
    }
    for f in families(store):
        last = tested.get(f.id)
        if last is not None and last[0] == day:
            continue
        joined = last is None or bool(set(f.words) - set(last[1]))
        if joined and today & set(f.words):
            tiers[0][f.kind].append(((-len(f.words), f.id), f))
        elif joined:
            tiers[1][f.kind].append(((-len(f.words), f.id), f))
        elif (day - last[0]).days >= FAMILY_DAYS:
            tiers[2][f.kind].append(((last[0].toordinal(), f.id), f))
    out: list[Family] = []
    for t in (0, 1, 2):
        buckets = {k: [f for _, f in sorted(tiers[t][k], key=lambda r: r[0])] for k in order}
        while len(out) < left and any(buckets.values()):
            for k in order:
                if buckets[k] and len(out) < left:
                    out.append(buckets[k].pop(0))
    return out


def test_words(store, family: Family, day: date) -> list[str]:
    """The words a family's page tests: FAMILY_MOST at most, the words begun today first, then the
    weakest by their reading score; in course order on the page."""
    today = set(store.introduced_on(day))
    score = {wid: store.memory(wid).score(day) for wid in family.words}
    chosen = sorted(family.words, key=lambda w: (w not in today, score[w]))[:FAMILY_MOST]
    return [w for w in family.words if w in chosen]


def find(store, family_id: str) -> Family | None:
    return next((f for f in families(store) if f.id == family_id), None)
