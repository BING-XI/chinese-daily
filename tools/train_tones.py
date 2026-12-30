"""Train and cross-validate the single-word tone classifier (chinese_daily/tone_model.json).

    venv/bin/python -I tools/train_tones.py [--check]

Fits a softmax classifier on Lingua Libre recordings (excluding sandhi syllables), reports
leave-one-speaker-out accuracy, and saves unless --check is passed. See docs/speaking.md."""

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
    """The classifier fitted to evidence `x` (one row a syllable) and tones `y` (1 to 5).

    Uses position-stratified sample weights so word-final Tone 5 (which is ~83% of all Tone 5
    examples) gets the same effective prior as each full tone in `pos_last` (~20%) rather than
    a 4x inflated global prior (~42%) that steals probability from word-final full tones."""
    import torch

    mean, std = x.mean(axis=0), x.std(axis=0) + 1e-5
    xs = torch.tensor((x - mean) / std, dtype=torch.float64)
    ys = torch.tensor(y - 1)
    # Columns 20..22 are one-hot indicators for POSITIONS = ("alone", "last", "inside").
    pos = np.argmax(x[:, 20:23], axis=1)
    sample_w = np.ones(len(y), dtype=np.float64)
    for p_idx in (0, 1, 2):
        in_pos = pos == p_idx
        n_pos = int(in_pos.sum())
        if n_pos == 0:
            continue
        # In "last", Tone 5 is genuinely frequent -> balance all 5 tones equally (20% each).
        # In "alone"/"inside", Tone 5 is very rare -> balance full tones 1-4 equally (25% each)
        # and cap Tone 5's per-sample weight at 2x so rare outliers aren't blown up 50x.
        full_counts = [int((in_pos & (y == t)).sum()) for t in (1, 2, 3, 4)]
        present_full = sum(1 for c in full_counts if c > 0)
        n_neutral = int((in_pos & (y == 5)).sum())
        for t in (1, 2, 3, 4):
            mask = in_pos & (y == t)
            cnt = int(mask.sum())
            if cnt > 0:
                target = n_pos / (present_full + (1 if p_idx == 1 and n_neutral >= 10 else 0))
                sample_w[mask] = target / cnt
        if n_neutral > 0:
            mask5 = in_pos & (y == 5)
            if p_idx == 1 and n_neutral >= 10:
                sample_w[mask5] = (n_pos / (present_full + 1)) / n_neutral
            else:
                sample_w[mask5] = min(2.0, (n_pos / max(1, present_full)) / n_neutral)
    sw = torch.tensor(sample_w / sample_w.mean(), dtype=torch.float64)
    weights = torch.zeros(x.shape[1], 5, dtype=torch.float64, requires_grad=True)
    bias = torch.zeros(5, dtype=torch.float64, requires_grad=True)
    opt = torch.optim.LBFGS([weights, bias], lr=1, max_iter=500, line_search_fn="strong_wolfe")

    def loss():
        opt.zero_grad()
        per = torch.nn.functional.cross_entropy(xs @ weights + bias, ys, reduction="none")
        value = (per * sw).mean() + PENALTY * (weights ** 2).sum()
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
            if not finals:
                continue
            evidence = speaking.tone_evidence(p, finals[0].start, finals[-1].end, speaking._position(k, len(word)))
            rows.append((e["speaker"], evidence, sounds.tone,
                         {t for t in ph.TONES if py.tone_accepted(expected, k, t, hanzi=e["hanzi"])}))
    if not rows:
        raise SystemExit("no usable recordings in index")
    speakers = np.array([r[0] for r in rows])
    x = np.array([r[1] for r in rows])
    y = np.array([r[2] for r in rows])
    right = [r[3] for r in rows]
    sure = np.array([len(r) == 1 for r in right])
    if not sure.any():
        raise SystemExit("no unambiguous tone syllables to train on")
    print(f"{len(rows)} syllables in {len(index)} recordings by {len(set(speakers))} speakers; "
          f"{dict(sorted(collections.Counter(y.tolist()).items()))} of each tone")

    # each speaker judged by a classifier trained on the others (or in-sample if only one speaker)
    unique_speakers = sorted(set(speakers))
    likely = np.zeros((len(rows), 5))
    if len(unique_speakers) > 1:
        for speaker in unique_speakers:
            test = speakers == speaker
            train = ~test & sure
            if not train.any():
                continue
            model = fit(x[train], y[train])
            likely[test] = [model.probabilities(row) for row in x[test]]
    else:
        model = fit(x[sure], y[sure])
        likely[:] = [model.probabilities(row) for row in x]
    best = likely.argmax(axis=1) + 1
    own = np.array([max(likely[i, t - 1] for t in right[i]) for i in range(len(rows))])
    limit = np.where(y == py.NEUTRAL, speaking.TONE_OK / 2, speaking.TONE_OK)
    passes = [likely[i, t - 1] >= speaking.TONE_OK for i in range(len(rows)) for t in (1, 2, 3, 4)
              if t not in right[i] and y[i] != py.NEUTRAL]
    other_passes = float(np.mean(passes)) if passes else 0.0
    hit = np.array([b in r for b, r in zip(best, right)])
    notes = {
        "trained_on": f"{int(sure.sum())} syllables of {len(index)} Lingua Libre recordings by {len(set(speakers))} speakers",
        "speech_model": REPO_ID,
        "likeliest_is_the_words_tone": round(float(hit.mean()), 3),
        "own_tone_called_wrong": round(float((own < limit).mean()), 3),
        "other_tone_passes": round(other_passes, 3),
    }
    print("each speaker judged by a classifier trained on the others:")
    print(f"  the likeliest tone is the word's: {hit.mean():.1%}  (" + ", ".join(
        f"tone {t} {hit[y == t].mean():.0%}" for t in ph.TONES if (y == t).any()) + ")")
    print(f"  the word's own tone called wrong: {(own < limit).mean():.1%}")
    print(f"  another tone passes: {other_passes:.1%}")
    for speaker, n in collections.Counter(speakers).most_common():
        print(f"    {speaker[:28]:28} {n:4d} syllables  likeliest right {hit[speakers == speaker].mean():.0%}")
    if args.check:
        return 0
    fit(x[sure], y[sure]).save(speaking.TONE_MODEL, **notes)
    print(f"saved {speaking.TONE_MODEL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
