"""Evaluate sentence-translation graders (translation.py) against hand-labelled answers and traps.

    venv/bin/python -I tools/measure_translation.py [--graders words,nli,model] [--runs 3] [--server URL] [--model NAME]

Scores data/grading/translations.tsv and data/grading/traps.tsv and writes per-grader JSON reports
to data/grading/. See docs/reading.md and docs/development.md."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chinese_daily import translation as tr  # noqa: E402
from chinese_daily.paths import CONTENT_DB, PROJECT  # noqa: E402
from chinese_daily.settings import Settings  # noqa: E402

FOLDER = PROJECT / "data" / "grading"



def safe_filename(name: str) -> str:
    """Replace path separators and unsafe filename characters."""
    return re.sub(r"[^\w.-]+", "_", name).strip("._") or "model"


def labelled() -> list[dict]:
    with (FOLDER / "translations.tsv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    traps_path = FOLDER / "traps.tsv"
    if traps_path.exists():
        with traps_path.open(encoding="utf-8") as f:
            rows += [{**r, "source": "trap", "group": r["group"] or None}
                     for r in csv.DictReader(f, delimiter="\t")]
    db = sqlite3.connect(f"file:{CONTENT_DB}?mode=ro", uri=True)
    try:
        for r in rows:
            r["label"] = float(r["label"])
            found = db.execute("SELECT en FROM sentences WHERE zh=?", (r["zh"],)).fetchone()
            if found is None:
                raise KeyError(f"sentence not found in {CONTENT_DB}: {r['zh']!r}")
            r["en"] = found[0]
    finally:
        db.close()
    return rows


def counts(rows: list[dict], marks: list[float]) -> str:
    pairs = list(zip(marks, (r["label"] for r in rows)))
    return (f"{sum(m == lab for m, lab in pairs):3} of {len(pairs):3} marks match;"
            f" {sum(m == 1 and lab < 1 for m, lab in pairs):2} ticks for answers not right,"
            f" {sum(m == 0 and lab == 1 for m, lab in pairs):2} crosses for right ones")


def report(name: str, rows: list[dict], runs: list[list[tr.Grade]], seconds: list[float]) -> None:
    """Each run's counts for the labelled answers, then how the runs differ, and the traps."""
    plain = [i for i, r in enumerate(rows) if r["source"] != "trap"]
    yours = [i for i in plain if rows[i]["source"] == "yours"]
    print(f"\n{name}")
    for k, grades in enumerate(runs):
        print(f"  run {k + 1}, all:          {counts([rows[i] for i in plain], [grades[i].mark for i in plain])}")
        print(f"  run {k + 1}, from lessons: {counts([rows[i] for i in yours], [grades[i].mark for i in yours])}")
    if len(runs) > 1:
        marks = [len({run[i].mark for run in runs}) > 1 for i in range(len(rows))]
        scores = [len({run[i].score for run in runs}) > 1 for i in range(len(rows))]
        print(f"  answers whose mark differs between runs: {sum(marks[i] for i in plain)} of {len(plain)};"
              f" whose score differs: {sum(scores[i] for i in plain)}")
        for i in plain:
            if scores[i]:
                print(f"    {rows[i]['label']:>3} {[round(100 * run[i].score) for run in runs]}"
                      f"  {rows[i]['zh']}  {rows[i]['typed']}")
    if seconds:
        print(f"  seconds per answer: {mean(seconds):.2f} on average, {max(seconds):.2f} at most")
    traps = [i for i, r in enumerate(rows) if r["source"] == "trap"]
    if traps:
        print("  traps (label, scores in each run):")
        for i in traps:
            print(f"    {rows[i]['label']:>3} {[round(100 * run[i].score) for run in runs]}  {rows[i]['zh']}  {rows[i]['typed']}")
        groups = Counter()
        for i in traps:
            if rows[i]["group"]:
                groups[rows[i]["group"]] += 1
        for g in groups:
            members = [i for i in traps if rows[i]["group"] == g]
            differ = [k + 1 for k, run in enumerate(runs) if len({run[i].mark for i in members}) > 1]
            print(f"    group {g}: " + (f"different marks in run {', '.join(map(str, differ))}" if differ
                                        else "the same mark in each run"))


def save(name: str, rows: list[dict], runs: list[list[tr.Grade]], extra: dict | None = None) -> None:
    out = [{**r, "scores": [run[i].score for run in runs], "marks": [run[i].mark for run in runs]}
           for i, r in enumerate(rows)]
    path = FOLDER / f"{safe_filename(name)}-{date.today().isoformat()}.json"
    path.write_text(json.dumps({"rows": out, **(extra or {})}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  saved {path}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--graders", default="words,nli,model")
    ap.add_argument("--runs", type=int, default=3, help="times the language model grades each answer")
    ap.add_argument("--server", help="the llama.cpp server's address (default: Settings')")
    ap.add_argument("--model", help="the language model's name on it (default: Settings')")
    args = ap.parse_args(argv)
    settings = Settings.load()
    server = settings.grading_server if args.server is None else args.server
    model = settings.grading_model if args.model is None else args.model
    rows = labelled()
    graders = args.graders.split(",")
    if "words" in graders:
        runs = [[tr.word_grade(r["en"], r["typed"]) for r in rows]]
        report("word check", rows, runs, [])
        save("words", rows, runs)
    if "nli" in graders:
        nli = tr.Nli()
        seconds, grades = [], []
        for r in rows:
            started = time.monotonic()
            grades.append(nli.grade(r["en"], r["typed"]))
            seconds.append(time.monotonic() - started)
        report(f"NLI model ({tr.NLI_MODEL}, processor)", rows, [grades], seconds)
        save("nli", rows, [grades])
    if "model" in graders:
        if not model:
            ap.error("give the language model's name with --model")
        grader = tr.Grader(server, model)
        try:
            if grader.language_model() is None:
                print(f"\nlanguage model: {model} not to be had on {server}")
                return 1
            runs, seconds, judged = [], [], []
            for k in range(args.runs):
                grades = []
                for r in rows:
                    started = time.monotonic()
                    j = grader.judge(r["zh"], r["en"], r["typed"])
                    seconds.append(time.monotonic() - started)
                    score = tr.score_of(j)
                    grades.append(tr.Grade(score, tr.mark(score), model))
                    judged.append({"run": k, "zh": r["zh"], "typed": r["typed"], "judgement": j})
                    print(f"  run {k + 1}: {r['label']:>3} {round(100 * score):>3}  {r['zh']}  {r['typed']}", flush=True)
                runs.append(grades)
        finally:
            grader.close()
        report(f"language model ({model} on {server})", rows, runs, seconds)
        save(f"model-{safe_filename(model)}", rows, runs, {"judgements": judged})
    return 0


if __name__ == "__main__":
    sys.exit(main())
