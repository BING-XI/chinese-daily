"""Check the judging of spoken words against recordings of native speakers
(data/sources/lingua-libre, see tools/fetch_recordings.py).

    venv/bin/python -I tools/check_speaking.py [--limit 100] [--speaker NAME] [--wrong]

Each recording is judged as the word it says, which should come out right: the share that
doesn't is the judge's rate of false alarms, by sound and by tone, and the scores of the rest
show what a native speaker's word is worth to the judge. Then it is judged as if it
were meant to be another word: the same syllables with one tone changed (to each other tone, for
a syllable not in the neutral tone), and another course word of as many syllables. Those should
come out wrong: the share that passes is what the judge lets through. --wrong lists the
recordings judged wrong as themselves. The tone classifier was trained on these recordings
(tools/train_tones.py), so its own figures for speakers left out of training are the fairer ones.
"""

from __future__ import annotations

import argparse
import collections
import json
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chinese_daily import pinyin as py  # noqa: E402
from chinese_daily.listen import Listener, read_wav  # noqa: E402
from chinese_daily.paths import SOURCES  # noqa: E402

FOLDER = SOURCES / "lingua-libre"


def retoned(pinyin: str, k: int, tone: int) -> str:
    """The pinyin with its k-th syllable in another tone."""
    sylls = py.split_marked(pinyin)
    return " ".join(py.mark(s.base, tone if i == k else s.tone) for i, s in enumerate(sylls))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--speaker")
    ap.add_argument("--wrong", action="store_true", help="list the recordings judged wrong as themselves")
    ap.add_argument("--cpu", action="store_true")
    args = ap.parse_args()
    index = json.loads((FOLDER / "index.json").read_text(encoding="utf-8"))
    if args.speaker:
        index = [e for e in index if e["speaker"] == args.speaker]
    random.Random(1).shuffle(index)
    index = index[: args.limit or None]
    listener = Listener(device="cpu" if args.cpu else None)
    count = collections.Counter()
    scores = []  # of the recordings judged right as themselves
    by_length = collections.defaultdict(list)
    for e in index:
        by_length[len(py.split_marked(e["pinyin"]))].append(e["pinyin"])
    for e in index:
        audio, rate = read_wav(FOLDER / e["file"])
        sylls = py.split_marked(e["pinyin"])
        own = listener.hear(audio, rate, e["pinyin"])
        if not own.found:
            count["not heard"] += 1
            continue
        count["words"] += 1
        count["syllables"] += len(own.syllables)
        count["words right"] += own.right()
        if own.right():
            scores.append(own.score())
        count["sounds wrong"] += sum(not s.sound_ok for s in own.syllables)
        count["tones wrong"] += sum(s.sound_ok and not s.tone_ok for s in own.syllables)
        if args.wrong and not own.right():
            print(f"  {e['hanzi']} {e['speaker'][:12]:12}  {own.describe()}")
        for k, s in enumerate(sylls):  # one tone changed
            if s.tone == py.NEUTRAL:
                continue
            for tone in (1, 2, 3, 4):
                if py.tone_accepted(sylls, k, tone):
                    continue
                other = listener.hear(audio, rate, retoned(e["pinyin"], k, tone))
                count["tones changed"] += 1
                count["tones changed, passed"] += other.right()
        others = [p for p in by_length[len(sylls)] if py.to_numbered(p).lower() != py.to_numbered(e["pinyin"]).lower()]
        if others:  # another word
            other = listener.hear(audio, rate, random.Random(e["file"]).choice(others))
            count["other words"] += 1
            count["other words, passed"] += other.right()

    def share(a: str, b: str) -> str:
        return f"{count[a]} of {count[b]} ({count[a] / count[b]:.1%})" if count[b] else "none"

    print(f"{count['words']} recordings heard, {count['not heard']} not heard")
    print(f"judged right as themselves: {share('words right', 'words')}")
    if scores:
        print(f"  their scores: half at {np.median(scores):.0%} or more, nine in ten at {np.percentile(scores, 10):.0%} or more,"
              f" the lowest {min(scores):.0%}")
    print(f"  syllables with a sound judged wrong: {share('sounds wrong', 'syllables')}")
    print(f"  syllables with the tone judged wrong: {share('tones wrong', 'syllables')}")
    print(f"passed with one tone changed: {share('tones changed, passed', 'tones changed')}")
    print(f"passed as another word: {share('other words, passed', 'other words')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
