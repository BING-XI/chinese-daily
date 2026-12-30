"""Pitch tracking (YIN / probabilistic YIN) and TD-PSOLA pitch reshaping (numpy only).

Used to reshape tone-guide examples (`track`, `reshape`) and to extract and clean pitch contours
of spoken recordings for display (`follow`, `clean`). See docs/speech-models.md and docs/speaking.md."""

from __future__ import annotations

import numpy as np

HOP_S = 0.01

FOLLOW_FRAME = 1024  # samples in one of `follow`'s windows (64 ms at 16 kHz)
FOLLOW_HOP = 160  # samples between them: 10 ms, the speech model's frame
FOLLOW_FRAME_S = 0.064
FOLLOW_HOP_S = 0.01
MIN_HZ, MAX_HZ = 50.0, 500.0
THRESHOLDS = (0.05, 0.10, 0.15, 0.20)  # dips of the difference function below these count for more
VOICED = 0.5  # a frame is voiced when its best pitch is at least this probable
QUIET = 0.08  # a frame this many times quieter than the loudest counts as silence
JUMP_COST = 0.2  # per semitone between neighbouring frames


def track(x: np.ndarray, sr: int, fmin: float = 70, fmax: float = 450, threshold: float = 0.15) -> np.ndarray:
    """Pitch in Hz per 10 ms frame, NaN where unvoiced or silent."""
    win = int(sr / fmin) * 2
    hop = int(sr * HOP_S)
    tau_min, tau_max = max(2, int(sr / fmax)), int(sr / fmin)
    n = max(0, (len(x) - win) // hop + 1)
    out = np.full(n, np.nan)
    if n == 0:
        return out
    loud = np.array([np.sqrt(np.mean(x[i * hop : i * hop + win] ** 2)) for i in range(n)])
    max_loud = float(loud.max())
    if max_loud <= 1e-9:
        return out
    floor = 0.08 * max_loud
    for i in range(n):
        if loud[i] < floor or loud[i] <= 1e-9:
            continue
        f = x[i * hop : i * hop + win]
        half = win // 2
        d = np.array([np.sum((f[:half] - f[tau : tau + half]) ** 2) for tau in range(tau_max + 1)])
        cmnd = np.ones_like(d)
        cumulative = np.cumsum(d[1:])
        cmnd[1:] = d[1:] * np.arange(1, len(d)) / np.where(cumulative == 0, 1, cumulative)
        below = np.nonzero(cmnd[tau_min:] < threshold)[0]
        if not len(below):
            continue
        tau = tau_min + int(below[0])
        while tau + 1 < len(cmnd) and cmnd[tau + 1] < cmnd[tau]:
            tau += 1
        refined = float(tau)
        if 0 < tau < len(cmnd) - 1:  # parabolic interpolation
            a, b, c = cmnd[tau - 1], cmnd[tau], cmnd[tau + 1]
            denom = a - 2 * b + c
            if denom > 1e-12:
                refined = tau + 0.5 * (a - c) / denom
        refined = min(max(refined, float(tau_min)), float(tau_max))
        out[i] = sr / refined
    return out


def frame_time(i: int, sr: int, fmin: float = 70) -> float:
    """Centre of frame i in seconds (matches `track`)."""
    return (i * int(sr * HOP_S) + int(sr / fmin)) / sr


def _pulses(x: np.ndarray, sr: int, f0: np.ndarray) -> np.ndarray:
    """Sample positions of glottal pulses (the biggest peak in each period) where voiced."""
    voiced = np.nonzero(~np.isnan(f0))[0]
    if not len(voiced):
        return np.array([], dtype=int)
    times = np.array([frame_time(i, sr) for i in range(len(f0))])
    f_interp = np.interp(np.arange(len(x)) / sr, times[voiced], f0[voiced])
    start = int(times[voiced[0]] * sr) - int(sr / f0[voiced[0]])
    end = int(times[voiced[-1]] * sr) + int(sr / f0[voiced[-1]])
    start, end = max(0, start), min(len(x) - 1, end)
    marks = []
    period = int(sr / f_interp[start])
    pos = start + int(np.argmax(np.abs(x[start : start + period])))
    while pos < end:
        marks.append(pos)
        period = int(sr / f_interp[min(pos, len(x) - 1)])
        lo, hi = pos + int(period * 0.8), min(len(x), pos + int(period * 1.2))
        if lo >= hi:
            break
        pos = lo + int(np.argmax(np.abs(x[lo:hi])))
    return np.array(marks, dtype=int)


def reshape(x: np.ndarray, sr: int, contour, duration_scale: float = 1.0) -> np.ndarray:
    """Give the voiced part of `x` a new pitch.

    `contour(p)` returns the target pitch in Hz at position p (0 to 1) through the voiced part.
    `duration_scale` stretches the voiced part (1.2 = 20% longer). Unvoiced edges are kept.
    """
    f0 = track(x, sr)
    marks = _pulses(x, sr, f0)
    if len(marks) < 4:
        return x.copy()
    v0, v1 = marks[0], marks[-1]
    in_len = v1 - v0
    out_len = int(in_len * duration_scale)
    head, tail = x[:v0].copy(), x[v1:]
    # The first grain overlaps the end of the head; fade the head out under it.
    fade = min(len(head), marks[1] - marks[0])
    head[len(head) - fade :] *= np.linspace(1, 0, fade)
    out = np.zeros(len(head) + out_len + len(tail) + sr // 10)
    out[: len(head)] = head
    t = 0.0
    while t < out_len:
        p = t / out_len
        period_out = sr / contour(p)
        src = v0 + p * in_len  # the matching place in the original
        k = int(np.argmin(np.abs(marks - src)))
        k = min(max(k, 1), len(marks) - 2)
        m = marks[k]
        left, right = m - marks[k - 1], marks[k + 1] - m
        grain = x[m - left : m + right].copy()
        window = np.concatenate([np.hanning(2 * left)[:left], np.hanning(2 * right)[right:]])
        grain *= window
        at = len(head) + int(t)
        if at - left < 0:
            grain, left = grain[left - at :], at
        out[at - left : at + right] += grain
        t += period_out
    # The original tail, faded in so it joins without a click.
    at = len(head) + out_len
    fade = min(len(tail), int(0.01 * sr))
    tail = tail.copy()
    tail[:fade] *= np.linspace(0, 1, fade)
    out[at : at + len(tail)] += tail
    return out[: at + len(tail)]


def chao(points: list[tuple[float, float]], low_hz: float, high_hz: float):
    """A contour from (position 0-1, Chao level 1-5) points, levels spaced evenly on a log scale."""
    xs = [p for p, _ in points]
    levels = [lvl for _, lvl in points]

    def contour(p: float) -> float:
        level = float(np.interp(p, xs, levels))
        return low_hz * (high_hz / low_hz) ** ((level - 1) / 4)

    return contour


# ---------------------------------------------------------------- the pitch of a recorded voice
def _candidates(frames: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    """Up to four pitch candidates per windowed frame: (Hz, probability), 0 where there is none."""
    n = frames.shape[1]
    tau_max = min(n - 1, int(sr / MIN_HZ))
    tau_min = max(2, int(sr / MAX_HZ))
    energy = np.concatenate([np.zeros((len(frames), 1)), np.cumsum(frames ** 2, axis=1)], axis=1)
    spectrum = np.fft.rfft(frames, 2 * n, axis=1)
    acf = np.fft.irfft(spectrum * np.conj(spectrum), axis=1)[:, : tau_max + 1]
    taus = np.arange(tau_max + 1)
    d = energy[:, n - taus] + (energy[:, [n]] - energy[:, taus]) - 2 * acf  # the difference function
    running = np.cumsum(d[:, 1:], axis=1)
    cmndf = np.ones_like(d)
    cmndf[:, 1:] = np.where(running > 0, d[:, 1:] * taus[1:] / np.where(running > 0, running, 1), 1)
    freqs = np.zeros((len(frames), 4))
    probs = np.zeros((len(frames), 4))
    for i, c in enumerate(cmndf):
        inner = np.arange(tau_min, tau_max)
        minima = inner[(c[inner] < c[inner - 1]) & (c[inner] <= c[inner + 1])]
        if not len(minima):
            minima = np.array([tau_min + int(np.argmin(c[tau_min: tau_max + 1]))])
        found = []
        for tau in minima:
            tau = int(tau)
            refined = float(tau)
            if 0 < tau < len(c) - 1:
                a, b, e = c[tau - 1], c[tau], c[tau + 1]
                denom = a - 2 * b + e
                if denom > 1e-12:
                    refined = tau + 0.5 * (a - e) / denom
            refined = min(max(refined, float(tau_min)), float(tau_max))
            freq = sr / refined
            if not MIN_HZ <= freq <= MAX_HZ:
                continue
            # Gentle human-speech log-frequency prior flat across ~91-298 Hz (replaces the old
            # Beta(2, 18) prior on tau/tau_max whose mode peaked at 900 Hz).
            log_dist = max(0.0, abs(float(np.log2(freq / 165.0))) - 0.85)
            prior = float(np.exp(-0.5 * (log_dist / 0.7) ** 2))
            hits = sum(c[tau] < th for th in THRESHOLDS) / len(THRESHOLDS)
            periodicity = min(max(1 - c[tau], 0.0), 1.0)
            found.append((min(1.0, periodicity * (0.85 + 0.15 * (0.6 * prior + 0.4 * hits))), freq))
        found.sort(reverse=True)
        for k, (p, f) in enumerate(found[:4]):
            freqs[i, k], probs[i, k] = f, p
    return freqs, probs


def follow(x: np.ndarray, sr: int = 16000, hop: int | None = None) -> np.ndarray:
    """The pitch in Hz of each frame of speech, NaN where it is unvoiced or silent. Frame i is
    centred on sample i * hop. Unlike `track`, it weighs several candidates in each frame and takes
    the smoothest likely path through them, which keeps it off the octave above or below."""
    x = np.asarray(x, dtype=np.float64)
    frame = max(4, int(round(sr * FOLLOW_FRAME_S)))
    hop = max(1, int(round(sr * FOLLOW_HOP_S))) if hop is None else hop
    count = len(x) // hop + 1
    if len(x) < hop:
        return np.full(0, np.nan)
    padded = np.concatenate([np.zeros(frame // 2), x, np.zeros(frame)])
    window = np.hanning(frame)
    frames = np.stack([padded[i * hop: i * hop + frame] for i in range(count)]) * window
    loud = np.sqrt((frames ** 2).mean(axis=1))
    max_loud = float(loud.max()) if len(loud) else 0.0
    if max_loud <= 1e-9:
        return np.full(count, np.nan)
    freqs, probs = _candidates(frames, sr)
    probs[(loud < QUIET * max_loud) | (loud <= 1e-9)] = 0
    # the smoothest likely path through the candidates
    score = np.log(probs[0] + 1e-6)
    back = np.zeros((count, 4), dtype=int)
    for t in range(1, count):
        prev, cur = freqs[t - 1], freqs[t]
        both = (prev[:, None] > 0) & (cur[None, :] > 0)
        ratio = np.where(both, cur[None, :] / np.where(prev[:, None] > 0, prev[:, None], 1), 1)
        jump = np.where(both, np.abs(12 * np.log2(np.where(ratio > 0, ratio, 1))), 0)
        total = score[:, None] - JUMP_COST * jump
        back[t] = total.argmax(axis=0)
        score = total.max(axis=0) + np.log(probs[t] + 1e-6)
    k = int(score.argmax())
    out = np.full(count, np.nan)
    for t in range(count - 1, -1, -1):
        if probs[t, k] > VOICED and freqs[t, k] > 0:
            out[t] = freqs[t, k]
        k = back[t, k]
    return out


def clean(hz: np.ndarray) -> np.ndarray:
    """A voiced contour with octave slips pulled back towards its median, single-frame spikes
    smoothed out, and the first and last frame, the least sure ones, dropped."""
    hz = np.asarray(hz, dtype=float)
    hz = hz[np.isfinite(hz) & (hz > 0)]
    if len(hz) < 5:
        return hz
    median = float(np.median(hz))
    if not np.isfinite(median) or median <= 0:
        return hz
    fixed = hz.copy()
    for i, v in enumerate(fixed):
        while 0 < v < 0.6 * median:
            v *= 2
        while v > 1.7 * median:
            v /= 2
        fixed[i] = v
    smooth = fixed.copy()
    smooth[1:-1] = np.median(np.stack([fixed[:-2], fixed[1:-1], fixed[2:]]), axis=0)
    return smooth[1:-1]


def resample(values: np.ndarray, n: int) -> np.ndarray:
    """The values at `n` points evenly spread over them."""
    values = np.asarray(values, dtype=float)
    if not len(values):
        return np.zeros(n)
    return np.interp(np.linspace(0, len(values) - 1, n), np.arange(len(values)), values)


def semitones(hz: np.ndarray, middle: float, n: int) -> list[float]:
    """A voiced contour in semitones above `middle` (Hz), at `n` points evenly spread over it, to
    one decimal place; [] for a contour of fewer than five values, too short to show a shape, or
    with no middle to measure from."""
    hz = np.asarray(hz, dtype=float)
    hz = hz[np.isfinite(hz) & (hz > 0)]
    if len(hz) < 5 or middle <= 0:
        return []
    return [round(float(v), 1) for v in resample(12 * np.log2(hz / middle), n)]
