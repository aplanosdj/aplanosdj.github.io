#!/usr/bin/env python3
"""Predict the loudness of the master for more drive into its Limiter, from a recorded master take.

    uv run --with numpy --with soundfile --with pyloudnorm --with scipy \
        python rois_master_sim.py MASTER.wav [target_lufs]

The take already went through Live's Limiter, so its sample peak is the ceiling. For each extra gain
from 0 to +6 dB the take is amplified and limited again by a simple look-ahead peak limiter at that
ceiling (1.5 ms look-ahead, 80 ms release), then measured (integrated loudness, true peak). The gain
that reaches target_lufs (default -8) is what to add to the Limiter's input gain.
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


def limit(x, sr, ceiling, lookahead_ms=1.5, release_ms=80.0, block=24):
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
    meter = pyln.Meter(sr)
    ceiling = float(np.abs(x).max())
    print(f"take: {len(x) / sr:.1f} s, sample peak {20 * math.log10(ceiling):.2f} dBFS, "
          f"{meter.integrated_loudness(x):.2f} LUFS")
    best = None
    for g_db in np.arange(0.0, 6.01, 0.5):
        y, _ = limit(x * 10 ** (g_db / 20), sr, ceiling)
        lufs = meter.integrated_loudness(y)
        print(f"  +{g_db:.1f} dB -> {lufs:6.2f} LUFS, true peak {true_peak_db(y):6.2f} dBTP")
        if best is None and lufs >= target:
            best = g_db
    print(f"gain to reach {target} LUFS: {'more than +6 dB' if best is None else f'+{best:.1f} dB'}")


if __name__ == "__main__":
    main()
