"""Split every character in the course into the hanzi font's strokes ahead of time.

    venv/bin/python -I tools/split_glyphs.py [font]

The app splits a character the first time a lesson may need it (glyphs.py), with the window
waiting meanwhile: up to several seconds for a character whose first ways of splitting all
fail. This splits them all now, in as many processes as there are cores less one, and keeps
them in data/glyphs.sqlite. Run it after raising glyphs.VERSION; characters this version has
split already are skipped. The font is the hanzi font setting unless one is given.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chinese_daily import glyphs  # noqa: E402
from chinese_daily.paths import CONTENT_DB  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402

_store = None


def _start() -> None:
    """Each worker: Qt without a screen, and a store of its own (its progress file thrown away)."""
    global _store
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from chinese_daily.store import Store
    _start.app = QApplication.instance() or QApplication([])
    _store = Store(progress_path=Path(tempfile.mkdtemp()) / "progress.sqlite")


def _split(job: tuple[str, str]) -> tuple[str, str, str | None]:
    ch, family = job
    char = _store.strokes(ch)
    return family, ch, (glyphs.encode(glyphs._split(char, family)) if char is not None else None)


def course_characters() -> list[str]:
    db = sqlite3.connect(CONTENT_DB)
    chars = dict.fromkeys(c for (hanzi,) in db.execute("SELECT hanzi FROM words ORDER BY ord") for c in hanzi)
    return list(chars)


def main() -> None:
    family = sys.argv[1] if len(sys.argv) > 1 else Settings.load().hanzi_font
    db = glyphs._connect()
    done = {ch for (ch,) in db.execute("SELECT ch FROM splits WHERE font=? AND version=?", (family, glyphs.VERSION))}
    todo = [ch for ch in course_characters() if ch not in done]
    print(f"{len(todo)} characters to split in {family} ({len(done)} done already)", flush=True)
    start, rows, failed = time.time(), [], 0
    workers = max(1, (os.cpu_count() or 2) - 1)
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn"), initializer=_start) as pool:
        for i, row in enumerate(pool.map(_split, [(ch, family) for ch in todo], chunksize=4), 1):
            rows.append(row)
            failed += row[2] is None
            if len(rows) >= 50 or i == len(todo):
                glyphs.store_encoded(rows)
                rows = []
                print(f"{i}/{len(todo)} split, {failed} kept Make Me a Hanzi's strokes,"
                      f" {time.time() - start:.0f} s", flush=True)


if __name__ == "__main__":
    main()
