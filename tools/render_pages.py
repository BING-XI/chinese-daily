"""Draw every page of the lesson window off-screen into PNG files, to check the design.

    CHINESE_DAILY_DATA=/tmp/cd-pages QT_QPA_PLATFORM=offscreen venv/bin/python -I tools/render_pages.py OUT_DIR

It needs a throwaway data folder (CHINESE_DAILY_DATA) because it learns words and finishes a day.
The screen stands in for a pen display, so the writing tests and the pad (files named "pad") are
drawn too; strokes are written on the pad along the printed strokes' centre lines. Groups of
tests are drawn at random, from a fixed seed (--seed).
"""

from __future__ import annotations

import argparse
import random
import shutil
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from chinese_daily.paths import DATA, PROJECT  # noqa: E402


class SilentSpeech:
    """Stands in for audio.Speech: no sound, no speech process."""

    voice = "zf_001"

    def __getattr__(self, name):
        return lambda *a, **k: False


def draw(pad, box: int, median) -> None:
    """Write one stroke on the pad along a centre line (1024 units to the box)."""
    from chinese_daily.strokes import _resample

    rect = pad._box_rects()[box]
    pts = [QPoint(round(rect.x() + x / 1024 * rect.width()), round(rect.y() + y / 1024 * rect.height()))
           for x, y in _resample(median, 25)]
    QTest.mousePress(pad, Qt.LeftButton, Qt.NoModifier, pts[0])
    for p in pts[1:]:
        QTest.mouseMove(pad, p)
    QTest.mouseRelease(pad, Qt.LeftButton, Qt.NoModifier, pts[-1])


def write(pad, box: int, share: float = 1.0) -> None:
    """Write the box's strokes that aren't drawn for you, or the first `share` of them."""
    b = pad.boxes[box]
    todo = [m for k, m in enumerate(b.char.medians) if k not in b.given]
    for median in todo[: round(len(todo) * share)]:
        draw(pad, box, median)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--size", default="820x860", help="window size, WIDTHxHEIGHT")
    ap.add_argument("--known", type=int, default=60, help="words to mark as learned first, so sentences appear")
    ap.add_argument("--seed", type=int, default=1, help="seed for the random groups of tests")
    args = ap.parse_args()
    if DATA.resolve() == (PROJECT / "data").resolve():
        sys.exit("Set CHINESE_DAILY_DATA to a throwaway folder; this would change your real progress.")
    shutil.rmtree(DATA, ignore_errors=True)
    args.out.mkdir(parents=True, exist_ok=True)
    random.seed(args.seed)

    app = QApplication(["render_pages"])
    from chinese_daily import meaning as mn
    from chinese_daily import pinyin as py
    from chinese_daily import window as window_module
    from chinese_daily.session import Step
    from chinese_daily.settings import Settings
    from chinese_daily.store import Store
    from chinese_daily.window import LessonWindow

    window_module.pen_display = lambda: app.primaryScreen()
    settings = Settings(new_per_day=2)
    store = Store()
    day = store.study_day()
    learned = store.db.execute(
        "SELECT id FROM c.words WHERE source='hsk' ORDER BY ord LIMIT ? OFFSET 2", (args.known,)
    ).fetchall()
    for n, (wid,) in enumerate(learned):  # keep the first two as today's new words
        for direction in ("read", "write"):
            if n < 3:  # memory 26%: tested today
                store.learn(wid, day - timedelta(days=3), half_life=2, direction=direction)
            else:  # memory 83%: not today
                store.learn(wid, day - timedelta(days=1), half_life=8, days=4, direction=direction)

    win = LessonWindow(store, settings, SilentSpeech())
    w, h = (int(x) for x in args.size.split("x"))
    win.resize(w, h)
    win.opened = True  # keep this size: the first open() would maximise the window
    win.show()
    count = 0

    def shot(name: str, widget=None) -> None:
        nonlocal count
        # Layout settles over several event-loop passes (the scroll area resizes the page last).
        for _ in range(6):
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
            app.processEvents()
        count += 1
        (widget or win).grab().save(str(args.out / f"{count:02d}-{name}.png"))

    def right_answer(word) -> tuple[str, str]:
        senses = mn.senses(word.answers())
        return py.to_numbered(word.pinyin), senses[0] if senses else ""

    def read(first=None) -> None:
        """Type the right answers, the first word's from `first(word)` if given, and check."""
        for i, (word, (pinyin, meanings)) in enumerate(zip(win.tested, win.inputs)):
            typed, gloss = first(word) if i == 0 and first else right_answer(word)
            pinyin.setText(typed)
            for meaning in meanings[:1]:  # a word asked for several meanings gets the first alone
                meaning.setText(gloss)
        win._check()

    def another(word) -> tuple[str, str]:
        other = next(store.word(m.word_id) for m in store.all_memory() if store.word(m.word_id).hanzi != word.hanzi)
        return right_answer(other)

    def wrong_tone(word) -> tuple[str, str]:
        typed, gloss = right_answer(word)
        last = typed.rstrip("r")[-1]
        return (typed.replace(last, str(int(last) % 4 + 1)) if last.isdigit() else typed), gloss

    win.open()
    shot("home")
    win.start()
    seen: list[str] = []
    for _ in range(300):
        step = win.session.current()
        kind = ("write" if step.kind == "test" and win.direction == "write" else
                "comparison" if step.kind == "test" and step.direction == "similar" else step.kind)
        if kind == "done":
            shot("done")
            win.show_word_list()
            shot("word-list")
            win.render_word(win.store.all_memory()[0].word_id)
            shot("word-from-list")
            win.render_done()
            win.keep_going()
            shot("next-round")
            if win.direction == "write":
                win._check()  # nothing written
            else:
                for pinyin, _meaning in win.inputs:
                    pinyin.setText("xx")
                win._check()
            shot("practice-wrong")
            for prompt in ("pinyin", "meaning"):  # as for words well learned
                ids = [m.word_id for m in store.all_memory()[3:6]]
                win.session.queue = [Step("test", wid, direction="write", prompt=prompt) for wid in ids]
                win.session._group = []
                win.render()
                shot(f"writing-from-{prompt}")
                for i, (word, (pinyin, meanings)) in enumerate(zip(win.tested, win.inputs)):
                    if pinyin is not None:
                        pinyin.setText(right_answer(word)[0] if i == 0 else wrong_tone(word)[0])
                    for meaning in meanings[:1]:
                        meaning.setText(right_answer(word)[1] if i == 0 else "something else")
                for box in range(len(win.pad.boxes)):
                    write(win.pad, box)  # the last stroke checks the test
                shot(f"writing-from-{prompt}-result")
            break
        if step.kind == "intro":
            if "intro" not in seen:
                shot("intro")
            win._finish_intro()
        elif step.kind == "similar":
            if "similar" not in seen:
                shot("similar-words")
            win._finish_similar()
        elif kind == "comparison":
            first = "comparison" not in seen
            if first:
                shot("comparison")
            for i, gap in enumerate(win.gaps):  # the first gap wrong the first time, the rest right
                wrong = next((c.id for c in win.choices if c.id not in gap.fits), gap.fits[0])
                win._pick(i, wrong if first and i == 0 else gap.fits[0])
            if first:
                shot("comparison-filled")
            win.shown_at -= 2
            win._check_by_hand()
            if first:
                shot("comparison-result")
            win._next_gaps()
        elif kind == "write":
            n = seen.count("write")
            if n == 0:
                shot("writing-test")
                shot("writing-pad", win.pad)
            if n == 1:  # half the first word's strokes, then Check
                write(win.pad, 0, 0.5)
                win._check()
                shot("writing-partly")
                shot("writing-pad-partly", win.pad)
            else:
                for box in range(len(win.pad.boxes)):
                    write(win.pad, box)  # the last stroke checks the test
                if n == 0:
                    shot("writing-right")
                    shot("writing-pad-answer", win.pad)
            win._next()
        elif step.kind == "test":
            n = seen.count("test")
            if n == 0:
                shot("test")
                read()
                shot("test-right")
            elif n == 1:
                read(another)
                shot("test-another-word")
            elif n == 2:
                read(lambda word: (right_answer(word)[0], "something else"))
                shot("test-meaning-rejected")
                win.accept_meaning()
                shot("test-meaning-accepted")
            elif n == 3:
                read(wrong_tone)
                shot("test-wrong-tone")
            else:
                read()
            win._next()
        elif step.kind == "sentence":
            if "sentence" not in seen:
                shot("sentence")
                win.primary()
                shot("sentence-meaning")
            else:
                win.primary()
            win.primary()
        elif step.kind == "poem":
            win.primary()
            win.primary()
        seen.append(kind)
    else:
        sys.exit("The day never ended: a page is no longer answered as this tool expects.")

    win.session.queue.insert(0, Step("poem", "jing-ye-si"))
    win.render()
    shot("poem")
    win.primary()
    shot("poem-pinyin")

    dlg = win.pinyin_help_dialog()
    dlg.resize(w, h)
    dlg.show()
    shot("pinyin-help", dlg)
    print(f"{count} pages in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
