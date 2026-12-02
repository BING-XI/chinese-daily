"""Train the classifier that judges the tone of a syllable said into the microphone
(chinese_daily/tone_model.json, see speaking.py) on recordings of words by native speakers
(data/sources/lingua-libre, see tools/fetch_recordings.py).

    venv/bin/python -I tools/train_tones.py [--check]

Each recording goes through the speech model, its word's sounds are found in it, and each
syllable's tone evidence (speaking.tone_evidence) is paired with the tone the word gives it. A
syllable whose tone speech may change (不, 一, a third tone before a third) is left out of the
training, since either tone may have been said. The classifier is one linear layer and a softmax,
fitted with the tones weighted so that each counts the same in all, and with a small penalty on
large weights.

Before the classifier is saved, it is tested the honest way: for each speaker, one is trained on
all the other speakers and judges that speaker's syllables. The figures printed are how often
the likeliest tone is the word's, how often the word's own tone would be called wrong at
speaking.TONE_OK, and how often each other tone would pass. --check prints them and saves nothing.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chinese_daily import phones as ph  # noqa: E402
from chinese_daily import pinyin as py  # noqa: E402
from chinese_daily import speaking  # noqa: E402
from chinese_daily.listen import REPO_ID, Listener, read_wav, resample  # noqa: E402
from chinese_daily.paths import SOURCES  # noqa: E402

FOLDER = SOURCES / "lingua-libre"
PENALTY = 0.01  # on the squared weights


def fit(x: np.ndarray, y: np.ndarray) -> speaking.ToneModel:
    """The classifier fitted to evidence `x` (one row a syllable) and tones `y` (1 to 5)."""
    import torch

    mean, std = x.mean(axis=0), x.std(axis=0) + 1e-5
    xs = torch.tensor((x - mean) / std, dtype=torch.float64)
    ys = torch.tensor(y - 1)
    counts = torch.bincount(ys, minlength=5).double()
    balance = counts.sum() / (5 * counts.clamp(min=1))
    weights = torch.zeros(x.shape[1], 5, dtype=torch.float64, requires_grad=True)
    bias = torch.zeros(5, dtype=torch.float64, requires_grad=True)
    opt = torch.optim.LBFGS([weights, bias], lr=1, max_iter=500, line_search_fn="strong_wolfe")

    def loss():
        opt.zero_grad()
        value = torch.nn.functional.cross_entropy(xs @ weights + bias, ys, weight=balance) + PENALTY * (weights ** 2).sum()
        value.backward()
        return value

    opt.step(loss)
    return speaking.ToneModel(mean, std, weights.detach().numpy(), bias.detach().numpy())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="test only; save nothing")
    args = ap.parse_args()
    index = json.loads((FOLDER / "index.json").read_text(encoding="utf-8"))
    listener = Listener()
    rows = []  # (speaker, evidence, the word's tone, the tones that count as right)
    for e in index:
        word = ph.word_sounds(e["pinyin"])
        if word is None or len(word) != len(e["hanzi"]):
            continue
        audio, rate = read_wav(FOLDER / e["file"])
        logp = listener.frames(resample(audio, rate))
        segments = ph.align(logp, word)
        if segments is None:
            continue
        p = np.exp(logp)
        expected = py.split_marked(e["pinyin"])
        for k, sounds in enumerate(word):
            finals = [g for g in segments if g.syllable == k and g.is_final]
            evidence = speaking.tone_evidence(p, finals[0].start, finals[-1].end, speaking._position(k, len(word)))
            rows.append((e["speaker"], evidence, sounds.tone, {t for t in ph.TONES if py.tone_accepted(expected, k, t)}))
    speakers = np.array([r[0] for r in rows])
    x = np.array([r[1] for r in rows])
    y = np.array([r[2] for r in rows])
    right = [r[3] for r in rows]
    sure = np.array([len(r) == 1 for r in right])
    print(f"{len(rows)} syllables in {len(index)} recordings by {len(set(speakers))} speakers; "
          f"{dict(sorted(collections.Counter(y.tolist()).items()))} of each tone")

    # each speaker judged by a classifier trained on the others
    likely = np.zeros((len(rows), 5))
    for speaker in sorted(set(speakers)):
        test = speakers == speaker
        model = fit(x[~test & sure], y[~test & sure])
        likely[test] = [model.probabilities(row) for row in x[test]]
    best = likely.argmax(axis=1) + 1
    own = np.array([max(likely[i, t - 1] for t in right[i]) for i in range(len(rows))])
    limit = np.where(y == py.NEUTRAL, speaking.TONE_OK / 2, speaking.TONE_OK)
    passes = [likely[i, t - 1] >= speaking.TONE_OK for i in range(len(rows)) for t in (1, 2, 3, 4)
              if t not in right[i] and y[i] != py.NEUTRAL]
    hit = np.array([b in r for b, r in zip(best, right)])
    notes = {
        "trained_on": f"{int(sure.sum())} syllables of {len(index)} Lingua Libre recordings by {len(set(speakers))} speakers",
        "speech_model": REPO_ID,
        "likeliest_is_the_words_tone": round(float(hit.mean()), 3),
        "own_tone_called_wrong": round(float((own < limit).mean()), 3),
        "other_tone_passes": round(float(np.mean(passes)), 3),
    }
    print("each speaker judged by a classifier trained on the others:")
    print(f"  the likeliest tone is the word's: {hit.mean():.1%}  (" + ", ".join(
        f"tone {t} {hit[y == t].mean():.0%}" for t in ph.TONES if (y == t).any()) + ")")
    print(f"  the word's own tone called wrong: {(own < limit).mean():.1%}")
    print(f"  another tone passes: {np.mean(passes):.1%}")
    for speaker, n in collections.Counter(speakers).most_common():
        print(f"    {speaker[:28]:28} {n:4d} syllables  likeliest right {hit[speakers == speaker].mean():.0%}")
    if args.check:
        return 0
    fit(x[sure], y[sure]).save(speaking.TONE_MODEL, **notes)
    print(f"saved {speaking.TONE_MODEL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
