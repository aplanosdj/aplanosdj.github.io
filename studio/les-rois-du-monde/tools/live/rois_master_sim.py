#!/usr/bin/env python3
"""Predict the loudness of the master for more drive into its Limiter, from a recorded master take.

    uv run --with numpy --with soundfile --with pyloudnorm --with scipy \
        python rois_master_sim.py MASTER.wav [target_lufs] [ceiling_dbfs] [max_gain_db]

MASTER.wav is the master recorded with the Limiter switched off (or not yet limiting). For each
gain from 0 to max_gain_db (default 12) the take is amplified and limited by a simple look-ahead
peak limiter at ceiling_dbfs (default -0.5; 1.5 ms look-ahead, 100 ms release, as the set's
Limiter), then measured (integrated loudness, true peak, largest gain reduction). The first gain
that reaches target_lufs (default -8) is the Limiter input gain to use.
"""
import math
import sys

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy import signal
from scipy.ndimage import minimum_filter1d


def true_peak_db(x):
    peak = 0.0
    step = 48000 * 20
    for i in range(0, len(x), step):
        up = signal.resample_poly(x[max(0, i - 64):i + step + 64], 4, 1, axis=0)
        peak = max(peak, float(np.abs(up).max()))
    return 20 * math.log10(peak + 1e-12)


def limit(x, sr, ceiling, lookahead_ms=1.5, release_ms=100.0, block=24):
    n = len(x) // block * block
    peaks = np.abs(x[:n]).max(axis=1).reshape(-1, block).max(axis=1)
    need = np.minimum(1.0, ceiling / np.maximum(peaks, 1e-12))
    k = max(1, math.ceil(lookahead_ms / 1000 * sr / block))
    target = minimum_filter1d(need, size=2 * k + 1, mode="nearest")
    rel = 1.0 - math.exp(-block / (release_ms / 1000 * sr))
    g = np.empty_like(target)
    cur = 1.0
    for i, t in enumerate(target):
        cur = t if t < cur else cur + (1.0 - cur) * rel
        g[i] = cur
    y = x.copy()
    y[:n] *= np.repeat(g, block)[:, None]
    return np.clip(y, -ceiling, ceiling), float(1 - g.min())


def main():
    x, sr = sf.read(sys.argv[1], dtype="float32", always_2d=True)
    target = float(sys.argv[2]) if len(sys.argv) > 2 else -8.0
    ceiling = 10 ** ((float(sys.argv[3]) if len(sys.argv) > 3 else -0.5) / 20)
    top = float(sys.argv[4]) if len(sys.argv) > 4 else 12.0
    meter = pyln.Meter(sr)
    print(f"take: {len(x) / sr:.1f} s, sample peak {20 * math.log10(float(np.abs(x).max())):.2f} dBFS, "
          f"{meter.integrated_loudness(x):.2f} LUFS")
    best = None
    for g_db in np.arange(0.0, top + 0.01, 0.5):
        y, gr = limit(x * 10 ** (g_db / 20), sr, ceiling)
        lufs = meter.integrated_loudness(y)
        print(f"  +{g_db:4.1f} dB -> {lufs:6.2f} LUFS, true peak {true_peak_db(y):6.2f} dBTP, "
              f"max reduction {-20 * math.log10(1 - gr + 1e-12):5.2f} dB")
        if best is None and lufs >= target:
            best = g_db
    print(f"gain to reach {target} LUFS: {f'more than +{top} dB' if best is None else f'+{best:.1f} dB'}")


if __name__ == "__main__":
    main()
