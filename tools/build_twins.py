"""Populate the `twins` and `sound_twins` ambiguity tables in data/content.sqlite.

    venv/bin/python -I tools/build_twins.py

Finds course words that remain valid CC-CEDICT words with the same reading when a look-alike or
homophone character is substituted, so gap tests exclude ambiguous prompts. See docs/reading.md."""

from __future__ import annotations

import gzip
import re
import sqlite3
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chinese_daily import pinyin as py  # noqa: E402
from chinese_daily.paths import CONTENT_DB, CONTENT_DIR, SOURCES  # noqa: E402

CEDICT = SOURCES / "cedict" / "cedict.txt.gz"


def dictionary_readings(path: Path = CEDICT) -> dict[str, set[tuple[str, ...]]]:
    """Each simplified word of CC-CEDICT with its readings, as tone-marked syllables in lower case."""
    out: dict[str, set[tuple[str, ...]]] = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            m = re.match(r"\S+ (\S+) \[([^\]]*)\] /", line)
            if m and not line.startswith("#"):
                out.setdefault(m.group(1), set()).add(tuple(py.numbered_to_marked(m.group(2).lower()).split()))
    return out


def twins(words: list[tuple[str, str]], groups: list[str],
          dictionary: dict[str, set[tuple[str, ...]]]) -> list[tuple[str, str, str]]:
    """(word, character, other) for each of `words` (characters, pinyin) that is a dictionary word
    with the same reading when look-alike `other` of the character's group stands in its place."""
    out = []
    for hanzi, pin in words:
        try:
            reading = tuple(s.marked().lower() for s in py.split_marked(pin))
        except ValueError:
            continue
        for chars in groups:
            for ch in chars:
                if hanzi.count(ch) != 1 or len(hanzi) < 2:
                    continue
                for other in chars:
                    if other != ch and reading in dictionary.get(hanzi.replace(ch, other), ()):
                        out.append((hanzi, ch, other))
    return sorted(set(out))


def sound_twins(words: list[tuple[str, str]],
                dictionary: dict[str, set[tuple[str, ...]]]) -> list[tuple[str, str, str]]:
    """(word, character, other) for each of `words` (characters, pinyin) of two characters or more
    that is a dictionary word with the same reading when `other` stands in the place of `character`,
    which it has once: (其他, 他, 它), since 其它 is qítā too."""
    by_reading: dict[tuple[str, ...], list[str]] = {}
    for word, readings in dictionary.items():
        for reading in readings:
            by_reading.setdefault(reading, []).append(word)
    out = set()
    for hanzi, pin in words:
        if len(hanzi) < 2:
            continue
        try:
            reading = tuple(s.marked().lower() for s in py.split_marked(pin))
        except ValueError:
            continue
        for other in by_reading.get(reading, ()):
            if len(other) != len(hanzi) or other == hanzi:
                continue
            changed = [k for k in range(len(hanzi)) if hanzi[k] != other[k]]
            if len(changed) == 1 and hanzi.count(hanzi[changed[0]]) == 1:
                out.add((hanzi, hanzi[changed[0]], other[changed[0]]))
    return sorted(out)


def add_twins(db: sqlite3.Connection) -> int:
    """Write the tables `twins` and `sound_twins`; returns the number of rows of `twins`."""
    groups = tomllib.loads((CONTENT_DIR / "lookalikes.toml").read_text(encoding="utf-8")).get("groups", [])
    words = db.execute("SELECT hanzi, pinyin FROM words WHERE source='hsk'").fetchall()
    dictionary = dictionary_readings()
    found = twins(words, groups, dictionary)
    db.execute("DROP TABLE IF EXISTS twins")
    db.execute("CREATE TABLE twins(hanzi TEXT NOT NULL, ch TEXT NOT NULL, other TEXT NOT NULL,"
               " PRIMARY KEY (hanzi, ch, other))")
    db.executemany("INSERT INTO twins VALUES (?,?,?)", found)
    db.execute("DROP TABLE IF EXISTS sound_twins")
    db.execute("CREATE TABLE sound_twins(hanzi TEXT NOT NULL, ch TEXT NOT NULL, other TEXT NOT NULL,"
               " PRIMARY KEY (hanzi, ch, other))")
    db.executemany("INSERT INTO sound_twins VALUES (?,?,?)", sound_twins(words, dictionary))
    db.commit()
    return len(found)


def main() -> int:
    db = sqlite3.connect(CONTENT_DB)
    n = add_twins(db)
    print(f"{n} look-alike word pairs:",
          " ".join(h for (h,) in db.execute("SELECT DISTINCT hanzi FROM twins ORDER BY hanzi")))
    pairs, words = db.execute("SELECT count(*), count(DISTINCT hanzi) FROM sound_twins").fetchone()
    print(f"{words} course words that a character read alike also makes ({pairs} characters in all)")
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
