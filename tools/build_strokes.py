"""Add stroke data for every character in the course to data/content.sqlite.

    venv/bin/python -I tools/build_strokes.py

Reads Make Me a Hanzi's graphics.txt (data/sources/makemeahanzi/): each character's strokes as
SVG outlines and medians (the centre line of each stroke, in drawing order), on a 1024-unit
square with y pointing up. From its dictionary.txt it takes which part of the character each
stroke belongs to: the top-level parts of the decomposition (亻 and 也 for 他), and for each
stroke the number of its part, or null where Make Me a Hanzi doesn't say.
build_content.py calls this too, so a rebuild keeps them.

graphics.txt is under the Arphic Public License, since Make Me a Hanzi made it from Arphic's fonts,
and dictionary.txt under the GNU Lesser General Public License 3: both are in
licences/makemeahanzi/. The Arphic Public License asks that a changed copy say how and when it
was changed (its section 2a), so the meta table gets a notice (NOTICE) each time the strokes
table is made. Until 2026-12-11 this said graphics.txt was under the LGPL.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chinese_daily.paths import CONTENT_DB, SOURCES  # noqa: E402

GRAPHICS = SOURCES / "makemeahanzi" / "graphics.txt"
DICTIONARY = SOURCES / "makemeahanzi" / "dictionary.txt"
ARITY = {"⿲": 3, "⿳": 3, **{c: 2 for c in "⿰⿱⿴⿵⿶⿷⿸⿹⿺⿻"}}  # ideographic description characters
NOTICE = ("The strokes table's outlines and medians are those of Make Me a Hanzi's graphics.txt "
          "(https://github.com/skishore/makemeahanzi), which it made from Arphic's fonts AR PL KaitiM GB and "
          "AR PL UKai, for the characters of Chinese Daily's course. tools/build_strokes.py converted them from "
          "its JSON lines into this table on {when}, and changed nothing else. They are under the Arphic Public "
          "License: licences/makemeahanzi/APL. The parts column comes from the decompositions and matches of "
          "Make Me a Hanzi's dictionary.txt, which is under the GNU Lesser General Public License 3: "
          "licences/makemeahanzi/LGPL.")


def top_parts(decomposition: str) -> list[str]:
    """The top-level parts of a decomposition such as ⿰亻也 (["亻", "也"]); a part that is itself
    split stays a description (⿱⿰xyz gives ["⿰xy", "z"]). [] for a character of one part."""
    if not decomposition or decomposition[0] not in ARITY:
        return []

    def subtree(i: int) -> int:  # the index after the subtree starting at i
        if decomposition[i] in ARITY:
            j = i + 1
            for _ in range(ARITY[decomposition[i]]):
                j = subtree(j)
            return j
        return i + 1

    parts, i = [], 1
    try:
        for _ in range(ARITY[decomposition[0]]):
            j = subtree(i)
            parts.append(decomposition[i:j])
            i = j
    except IndexError:
        return []
    return parts


def stroke_parts(dictionary: Path = DICTIONARY) -> dict[str, dict]:
    """{character: {"components": top-level parts, "parts": each stroke's part number or None}}."""
    out = {}
    with open(dictionary, encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            components = top_parts(d.get("decomposition") or "")
            matches = d.get("matches") or []
            if len(components) >= 2 and matches:
                parts = [m[0] if m and m[0] < len(components) else None for m in matches]
                out[d["character"]] = {"components": components, "parts": parts}
    return out


def add_notice(db: sqlite3.Connection, when: str) -> None:
    """Say in the meta table how the strokes table was made from Make Me a Hanzi's files, and when."""
    db.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
    db.execute("INSERT OR REPLACE INTO meta VALUES ('strokes_notice', ?)", (NOTICE.format(when=when),))


def add_strokes(db: sqlite3.Connection, graphics: Path = GRAPHICS, dictionary: Path = DICTIONARY) -> int:
    """Replace the strokes table with the characters used by c.words, with its notice in the meta
    table (add_notice); returns how many."""
    wanted = set("".join(r[0] for r in db.execute("SELECT hanzi FROM words")))
    parts = stroke_parts(dictionary)
    db.execute("DROP TABLE IF EXISTS strokes")
    db.execute("CREATE TABLE strokes(ch TEXT PRIMARY KEY, outlines TEXT NOT NULL, medians TEXT NOT NULL,"
               " parts TEXT)")
    rows = []
    with open(graphics, encoding="utf-8") as f:
        for line in f:
            entry = json.loads(line)
            ch = entry["character"]
            if ch in wanted:
                p = parts.get(ch)
                if p and len(p["parts"]) != len(entry["medians"]):
                    p = None
                rows.append((ch, json.dumps(entry["strokes"]), json.dumps(entry["medians"]),
                             json.dumps(p, ensure_ascii=False) if p else None))
    db.executemany("INSERT INTO strokes VALUES (?,?,?,?)", rows)
    add_notice(db, time.strftime("%Y-%m-%d %H:%M"))
    db.commit()
    return len(rows)


def main() -> int:
    db = sqlite3.connect(CONTENT_DB)
    n = add_strokes(db)
    db.close()
    print(f"strokes for {n} characters in {CONTENT_DB}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
