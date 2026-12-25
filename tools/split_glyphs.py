"""Pre-split every course character in the hanzi font into individual strokes in data/glyphs.sqlite.

    venv/bin/python -I tools/split_glyphs.py [font]

Runs across worker processes and skips characters already cached for glyphs.VERSION.
See docs/writing.md and docs/development.md."""

from __future__ import annotations

import atexit
import contextlib
import os
import shutil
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
    tmp_dir = Path(tempfile.mkdtemp(prefix="chinese-daily-split-"))
    _store = Store(progress_path=tmp_dir / "progress.sqlite")

    def _cleanup() -> None:
        if _store is not None:
            try:
                _store.db.close()
            except sqlite3.Error:
                pass
        shutil.rmtree(tmp_dir, ignore_errors=True)

    atexit.register(_cleanup)


def _split(job: tuple[str, str]) -> tuple[str, str, str | None]:
    ch, family = job
    char = _store.strokes(ch)
    return family, ch, (glyphs.encode(glyphs._split(char, family)) if char is not None else None)


def course_characters() -> list[str]:
    with contextlib.closing(sqlite3.connect(CONTENT_DB)) as db:
        chars = dict.fromkeys(c for (hanzi,) in db.execute("SELECT hanzi FROM words ORDER BY ord") for c in hanzi)
    return list(chars)


def _check_font(family: str) -> bool:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    return glyphs.font_available(family)


def main() -> int:
    family = sys.argv[1] if len(sys.argv) > 1 else Settings.load().hanzi_font
    if not _check_font(family):
        print(f"error: font {family!r} is not installed", file=sys.stderr)
        return 1
    try:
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
    except sqlite3.Error as exc:
        print(f"error: failed writing splits to {glyphs.CACHE_FILE}: {exc}", file=sys.stderr)
        return 1
    finally:
        glyphs.close_db()
    return 0


if __name__ == "__main__":
    sys.exit(main())
