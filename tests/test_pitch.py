"""Pitch tracking and reshaping on a synthetic voice (a filtered pulse train)."""

import numpy as np

from chinese_daily import pitch

SR = 24000


def voice(f0: float, seconds: float = 0.5) -> np.ndarray:
    n = int(SR * seconds)
    pulses = np.zeros(n)
    pulses[:: int(SR / f0)] = 1.0
    t = np.arange(int(0.01 * SR)) / SR
    formant = np.exp(-t * 400) * np.sin(2 * np.pi * 700 * t)  # one damped resonance
    x = np.convolve(pulses, formant)[:n]
    edge = int(0.03 * SR)
    x[:edge] *= np.linspace(0, 1, edge)
    x[-edge:] *= np.linspace(1, 0, edge)
    return x / np.abs(x).max() * 0.5


def thirds(x: np.ndarray) -> list[float]:
    f0 = pitch.track(x, SR)
    voiced = f0[~np.isnan(f0)]
    return [float(np.median(c)) for c in np.array_split(voiced, 3)]


def test_track_finds_a_steady_pitch():
    start, mid, end = thirds(voice(220))
    for f in (start, mid, end):
        assert abs(f - 220) < 6


def test_semitones_measures_a_contour_from_the_middle_of_the_voice():
    fall = np.array([200.0] * 4 + [100.0] * 4)  # down an octave
    above = pitch.semitones(fall, 200.0, 5)
    assert len(above) == 5 and above[0] == 0.0 and above[-1] == -12.0
    assert pitch.semitones(fall[:4], 200.0, 5) == []  # too short to show a shape
    assert pitch.semitones(fall, 0.0, 5) == []  # no middle to measure from


def test_reshape_makes_a_rise_a_fall_and_a_dip():
    x = voice(220)
    rise = thirds(pitch.reshape(x, SR, pitch.chao([(0, 3), (1, 5)], 160, 260)))
    assert rise[0] < rise[1] < rise[2] and rise[2] - rise[0] > 30
    fall = thirds(pitch.reshape(x, SR, pitch.chao([(0, 5), (1, 1)], 160, 260)))
    assert fall[0] > fall[1] > fall[2] and fall[0] - fall[2] > 50
    dip = thirds(pitch.reshape(x, SR, pitch.chao([(0, 2), (0.55, 1), (1, 4)], 160, 260), 1.3))
    assert dip[1] < dip[0] and dip[1] < dip[2]


def test_silence_returns_nan_instead_of_fmax():
    quiet = np.zeros(SR)
    f0_track = pitch.track(quiet, SR)
    assert len(f0_track) > 0 and np.isnan(f0_track).all()
    f0_follow = pitch.follow(quiet, SR)
    assert len(f0_follow) > 0 and np.isnan(f0_follow).all()


def test_follow_tracks_48khz_audio_accurately():
    sr48 = 48000
    n = int(sr48 * 0.5)
    t = np.arange(n) / sr48
    sig = sum(np.sin(2 * np.pi * k * 140 * t) / k for k in range(1, 6)) * 0.3
    f0 = pitch.follow(sig, sr=sr48)
    voiced = f0[~np.isnan(f0)]
    assert len(voiced) > 30 and abs(float(np.median(voiced)) - 140) < 3


def test_clean_guards_nonpositive_and_nan_without_hanging():
    bad = np.array([0.0, -10.0, np.nan, 0.0, 0.0, 100.0])
    cleaned = pitch.clean(bad)
    assert np.all(cleaned > 0) and len(cleaned) == 1
    assert len(pitch.clean(np.zeros(10))) == 0
