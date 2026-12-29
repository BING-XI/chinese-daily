"""Verify corpus meaning invariants across data/content.sqlite and content/plain_meanings.toml.

    venv/bin/python -I tools/audit_meanings.py [--most-level 3]

Checks three invariants against a throwaway store and exits with status 1 on unexpected failures:
1. Every meaning displayed on a word's pages and etymology panel passes meaning.grade_box.
2. Zero duplicate (hanzi, pinyin) pairs exist among active HSK words (source = 'hsk').
3. Every curated word without `drop_glosses = true` accepts all its modern non-excluded CC-CEDICT
   senses. See docs/development.md."""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chinese_daily import meaning as mn  # noqa: E402
from chinese_daily import pinyin as py  # noqa: E402
from chinese_daily import tones  # noqa: E402
from chinese_daily.paths import CONTENT_DIR  # noqa: E402
from chinese_daily.store import Store  # noqa: E402

# meanings that are notes on grammar, which no one would type: shown, and not taken
KNOWN: set[str] = set()


def as_typed(meaning: str) -> str:
    """A meaning as a learner would type it: without its bracketed notes."""
    bare = meaning
    while True:
        nxt = re.sub(r"\s*[(（][^)）]*[)）]\s*", " ", bare)
        if nxt == bare:
            break
        bare = nxt
    return re.sub(r"\s+", " ", bare.strip(" ;,"))


def audit(store: Store, most_level: int = 9) -> list[tuple[str, str, str, str, str]]:
    """(word id, characters, pinyin, where, meaning) for each meaning shown and not taken."""
    out = []
    rows = store.db.execute(
        "SELECT id FROM c.words WHERE source IN ('hsk', 'char') AND level<=? ORDER BY ord",
        (most_level,),
    )
    for (wid,) in rows.fetchall():
        w = store.word(wid)
        answers = w.answers()
        shown = [("meanings", m) for m in w.meanings]
        sylls = tones.syllables(w.hanzi, w.pinyin) if len(w.hanzi) == 1 else None
        if sylls:
            shown += [("etymology panel", g) for g in store.char_meanings(w.hanzi, first=wid).get(sylls[0].marked(), [])]
        for where, m in shown:
            typed = as_typed(m)
            if mn.words(typed) and mn.grade_box(answers, typed, w.uses) < 1:
                out.append((wid, w.hanzi, w.pinyin, where, m))
    return out


def audit_duplicate_words(store: Store) -> list[tuple[str, str, str, str]]:
    """(first_id, dup_id, hanzi, pinyin) for any active HSK word sharing (hanzi, pinyin) with another."""
    seen: dict[tuple[str, str], str] = {}
    out = []
    for wid, hanzi, pinyin in store.db.execute(
        "SELECT id, hanzi, pinyin FROM c.words WHERE source='hsk' ORDER BY ord"
    ).fetchall():
        key = (hanzi, py.to_numbered(pinyin).lower().replace(" ", ""))
        if key in seen:
            out.append((seen[key], wid, hanzi, pinyin))
        else:
            seen[key] = wid
    return out


def audit_dropped_senses(store: Store, most_level: int = 9) -> list[tuple[str, str, str, str]]:
    """(word id, hanzi, pinyin, sense) for any modern non-excluded CC-CEDICT sense rejected on a
    curated word that does not explicitly set `drop_glosses = true`."""
    data = tomllib.loads((CONTENT_DIR / "plain_meanings.toml").read_text(encoding="utf-8"))
    curated_ids = sorted({e["id"] for e in data.get("meaning", []) if "text" in e})
    out = []
    for wid in curated_ids:
        row = store.db.execute("SELECT level, source FROM c.words WHERE id=?", (wid,)).fetchone()
        if row is None or row[1] != "hsk" or row[0] > most_level:
            continue
        w = store.word(wid)
        if w.drop_glosses:
            continue
        raw = mn.grading_glosses(w.glosses, w.exclude, keep_all_if_empty=False)
        answers = w.answers()
        for sense in mn.senses(raw):
            if mn.MW in sense.split():
                continue
            if not mn.check(answers, sense):
                out.append((wid, w.hanzi, w.pinyin, sense))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--most-level", type=int, default=9, help="check words up to this HSK level")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        store = Store(progress_path=Path(folder) / "progress.sqlite")
        found = audit(store, args.most_level)
        dups = audit_duplicate_words(store)
        dropped = audit_dropped_senses(store, args.most_level)
        store.db.close()
    for row in found:
        print("  ".join(row))
    for row in dups:
        print("DUPLICATE  " + "  ".join(row))
    for row in dropped:
        print("DROPPED    " + "  ".join(row))
    unknown = [r for r in found if r[0] not in KNOWN]
    print(f"{len(found)} meanings shown and not taken; {len(unknown)} not known before; "
          f"{len(dups)} duplicate active words; {len(dropped)} dropped modern senses")
    return 1 if (unknown or dups or dropped) else 0


if __name__ == "__main__":
    sys.exit(main())
