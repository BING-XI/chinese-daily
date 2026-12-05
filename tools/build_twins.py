"""Add to data/content.sqlite the course words that a look-alike character also makes, and those
that a character read alike also makes.

    venv/bin/python -I tools/build_twins.py

For each group of look-alike characters (content/lookalikes.toml) and each course word that has one
of them once, it puts each other character of the group in that one's place. If CC-CEDICT
(data/sources/cedict/) has the result as a word with the same reading, the course word and the
character go into the table `twins`: 做法 with 做, because 作法 is a word too, and both are zuòfǎ;
坐位 and 座位 likewise. A look-alike test leaves these words out (Store.shape_examples), because
their gap would have two right answers, and the reading under the gap, which is hidden, could not
tell them apart either. build_content.py calls this too, so a rebuild keeps them.

The groups of characters read alike are made from the words you have learned (Store._sound_groups),
so for them the table `sound_twins` holds every course word that CC-CEDICT has with one character
changed and the same reading, with the character and the one in its place: 其他 with 他 and 它, since
其它 is qítā too. A test of such a group leaves the word out where the other character is in the group.
"""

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
          dictionary: dict[str, set[tuple[str, ...]]]) -> list[tuple[str, str]]:
    """(word, character) for each of `words` (characters, pinyin) that is a dictionary word with the
    same reading when another character of the character's group stands in its place."""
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
                if any(reading in dictionary.get(hanzi.replace(ch, other), ()) for other in chars if other != ch):
                    out.append((hanzi, ch))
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
    db.execute("CREATE TABLE twins(hanzi TEXT NOT NULL, ch TEXT NOT NULL, PRIMARY KEY (hanzi, ch))")
    db.executemany("INSERT INTO twins VALUES (?,?)", found)
    db.execute("DROP TABLE IF EXISTS sound_twins")
    db.execute("CREATE TABLE sound_twins(hanzi TEXT NOT NULL, ch TEXT NOT NULL, other TEXT NOT NULL,"
               " PRIMARY KEY (hanzi, ch, other))")
    db.executemany("INSERT INTO sound_twins VALUES (?,?,?)", sound_twins(words, dictionary))
    db.commit()
    return len(found)


def main() -> int:
    db = sqlite3.connect(CONTENT_DB)
    n = add_twins(db)
    print(f"{n} course words that a look-alike character also makes:",
          " ".join(h for h, _ in db.execute("SELECT hanzi, ch FROM twins ORDER BY hanzi")))
    pairs, words = db.execute("SELECT count(*), count(DISTINCT hanzi) FROM sound_twins").fetchone()
    print(f"{words} course words that a character read alike also makes ({pairs} characters in all)")
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
