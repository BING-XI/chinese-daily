"""Verify that every displayed word and character meaning passes the meaning check (meaning.grade_box).

    venv/bin/python -I tools/audit_meanings.py [--most-level 3]

Runs against a throwaway store and exits with status 1 on unexpected failures. See docs/development.md."""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chinese_daily import meaning as mn  # noqa: E402
from chinese_daily import tones  # noqa: E402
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--most-level", type=int, default=9, help="check words up to this HSK level")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        store = Store(progress_path=Path(folder) / "progress.sqlite")
        found = audit(store, args.most_level)
        store.db.close()
    for row in found:
        print("  ".join(row))
    unknown = [r for r in found if r[0] not in KNOWN]
    print(f"{len(found)} meanings shown and not taken; {len(unknown)} not known before")
    return 1 if unknown else 0


if __name__ == "__main__":
    sys.exit(main())
