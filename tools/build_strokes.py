"""Populate stroke outlines, medians, and component part indices in data/content.sqlite.

    venv/bin/python -I tools/build_strokes.py

Reads Make Me a Hanzi's graphics.txt (Arphic Public License) and dictionary.txt (LGPL-3.0) and
writes the required modification notice to the meta table. See docs/development.md and docs/licences.md."""

from __future__ import annotations

import contextlib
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
    rows = []
    with open(graphics, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            if not line.strip():
                continue
            entry = json.loads(line)
            if not isinstance(entry, dict) or not {"character", "strokes", "medians"} <= entry.keys():
                raise ValueError(f"{graphics}:{lineno}: invalid stroke entry")
            ch = entry["character"]
            if ch in wanted:
                p = parts.get(ch)
                if p and len(p["parts"]) != len(entry["medians"]):
                    p = None
                rows.append((ch, json.dumps(entry["strokes"]), json.dumps(entry["medians"]),
                             json.dumps(p, ensure_ascii=False) if p else None))
    if wanted and not rows:
        raise ValueError(f"{graphics}: no stroke entries matched {len(wanted)} course characters")
    with db:
        db.execute("DROP TABLE IF EXISTS strokes")
        db.execute("CREATE TABLE strokes(ch TEXT PRIMARY KEY, outlines TEXT NOT NULL, medians TEXT NOT NULL,"
                   " parts TEXT)")
        db.executemany("INSERT OR REPLACE INTO strokes VALUES (?,?,?,?)", rows)
        add_notice(db, time.strftime("%Y-%m-%d %H:%M"))
    return len(rows)


def main() -> int:
    with contextlib.closing(sqlite3.connect(CONTENT_DB)) as db:
        n = add_strokes(db)
    print(f"strokes for {n} characters in {CONTENT_DB}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
