#!/usr/bin/env python3
"""Rave Edit: vocal phrase files (runs on the Mac; the audio never leaves it).

    uv run --with numpy --with soundfile --with scipy --with pedalboard python vox_prep.py [KEY_SHIFT] [OUT_DIR]
    (same as --key-shift N --out DIR; --src DIR for the folder of the stems; --dry-run writes nothing)

Source: `~/Downloads/VOX REF.flac` (+ `VOX COUP.flac` for the last beat of chorus 1), the separated vocal
already stretched to 145 BPM and placed on the first edit's grid (tools/export_vocal_stems.py). The six chorus
takes sit at edit bars 73 (c1), 105 (c2, also at 97 without its last beat), 177, 185, 193, 201 (c3..c6).

What it does
  1. checks where the takes sit in the stem: 300 Hz-5 kHz onsets against REF_ONSETS (measured once on the
     unstretched stem, in 16ths of the original's bar grid) and removes the constant offset it finds;
  2. stretches each take 145 -> 155 BPM (pedalboard.time_stretch, pitch unchanged, + KEY_SHIFT semitones),
     checks the length and the stretcher's delay;
  3. cuts cN_full, cN_L3, cN_L7, cN_L3a, cN_L3b, cN_L7a, cN_L7b at level minima, each file starting exactly on
     a 16th of the 155 BPM grid (silence up to the cut, 5 ms fade in, 30-80 ms fade out ending on the cut);
  4. writes 24-bit WAV files and `vox_manifest.json` (SPEC.md section 5) into OUT_DIR;
  5. reads the files back and checks every syllable onset against REF_ONSETS on the 155 BPM grid.

Manifest: one top-level key per phrase id `{file, take, lines, offset_beats, length_beats, peak_dbfs, rms_dbfs,
first_onset_beats, ...}`; keys starting with "_" hold everything else (`_meta`, `_takes`, `_recommend`).
clip position in beats = (bar - 1) * 4 + shift_beats + offset_beats.
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal
from scipy.interpolate import CubicSpline

SR = 44100
SRC_BPM = 145.0            # tempo of the stems
DST_BPM = 155.0            # tempo of the Rave Edit
ORIG_BPM = 115.0           # tempo of the 2009 recording as measured on the stem used here
RATIO = DST_BPM / SRC_BPM  # stretch_factor: above 1 = faster
SPB_SRC = 60.0 / SRC_BPM
S16_SRC = SPB_SRC / 4
S16_DST = 60.0 / DST_BPM / 4

HOME = Path.home()
DEF_SRC = HOME / "Downloads"
DEF_OUT = HOME / "Music" / "Les Rois du Monde - Rave Edit Project" / "Samples" / "Imported" / "vox"
REPO_COPY = Path(__file__).resolve().parent / "vox_manifest.json"

LINES = {
    1: "Nous on fait l'amour, on vit la vie", 2: "Jour apres jour, nuit apres nuit",
    3: "A quoi ca sert d'etre sur la terre", 4: "Si c'est pour faire nos vies a genoux",
    5: "On sait que le temps c'est comme le vent", 6: "De vivre y a que ca d'important",
    7: "On se fout pas mal de la morale", 8: "On sait bien qu'on fait pas de mal",
}
HALVES = {"L3a": "A quoi ca sert", "L3b": "d'etre sur la terre", "L7a": "On se fout pas mal", "L7b": "de la morale"}

# Positions are counted in 16ths from the downbeat of chorus bar 1 on the original's bar grid (16 per bar,
# tempo independent). `cuts`: level minima of the unstretched stem (vocal/analysis.json): Bn = end of line n
# (B0 = start of the pick-up of line 1), H3 / H7 = between the two halves of lines 3 and 7.
# `edit_bar`: bar of the 145 BPM stem that carries chorus bar 1. `tail_limit`: last usable position after
# line 8 (None = one beat after B8; "B8" = the next chorus starts right there).
TAKES = {
    "c1": dict(orig_bar=25, bar1_s=51.1685, edit_bar=73, tail_limit=128.0,
               cuts=dict(B0=-1.1, B1=19.117, B2=34.082, H3=41.849, B3=50.489, B4=66.052, B5=81.547, B6=98.245,
                         H7=107.23, B7=114.368, B8=127.125),
               lead_lines=[], layers="take A: group of male voices, no solo lead"),
    "c2": dict(orig_bar=49, bar1_s=101.2554, edit_bar=105, tail_limit=None,
               cuts=dict(B0=-0.241, B1=19.608, B2=34.06, H3=42.11, B3=50.306, B4=65.969, B5=81.747, B6=98.498,
                         H7=106.303, B7=114.276, B8=127.892),
               lead_lines=[6, 7, 8], layers="take A again (same recording as c1) + solo lead ad-libs from line 6"),
    "c3": dict(orig_bar=65, bar1_s=134.6467, edit_bar=177, tail_limit="B8",
               cuts=dict(B0=-1.224, B1=19.721, B2=34.172, H3=41.632, B3=50.341, B4=65.82, B5=81.744, B6=98.235,
                         H7=107.259, B7=114.588, B8=127.438),
               lead_lines=[5, 6, 7], layers="take A + choir B + solo lead ad-libs on lines 5-7"),
    "c4": dict(orig_bar=73, bar1_s=151.3424, edit_bar=185, tail_limit="B8",
               cuts=dict(B0=-0.509, B1=19.716, B2=33.799, H3=42.264, B3=50.045, B4=66.176, B5=81.44, B6=98.514,
                         H7=106.717, B7=114.982, B8=127.939),
               lead_lines=[1, 2, 3, 4, 5, 6, 7, 8], layers="choir C + solo lead ad-libs over every line"),
    "c5": dict(orig_bar=81, bar1_s=168.0380, edit_bar=193, tail_limit="B8",
               cuts=dict(B0=-0.445, B1=18.821, B2=33.994, H3=41.921, B3=50.416, B4=66.048, B5=81.619, B6=98.608,
                         H7=107.118, B7=114.586, B8=127.42),
               lead_lines=[], layers="choir B alone on lines 1-4 (very wide), take A added from line 5"),
    "c6": dict(orig_bar=89, bar1_s=184.7337, edit_bar=201, tail_limit=None,
               cuts=dict(B0=-0.58, B1=19.116, B2=34.119, H3=41.955, B3=50.533, B4=66.173, B5=81.959, B6=98.458,
                         H7=106.991, B7=114.32, B8=128.158),
               lead_lines=[], layers="choir C + take A, no solo lead"),
}
# Other places where a take can be measured (not cut): chorus 2 without its last beat.
EXTRA_COPIES = [("c2", 97, 123.5)]
# VOX REF regions of the first edit that end one beat early: (first beat, length in beats) of the region and
# of the VOX COUP region that carries the following audio (both cut from one stretched file, 10 ms fades).
C1_REGION_REF = (287.0, 32.0)    # "72.4" -> "80.4"
C1_REGION_COUP = (575.0, 64.0)   # "144.4" -> "160.4": original bar 32 beat 4 onwards
REGION_FADE = 441                # tools/assemble.py fade(): int(10 ms * SR) samples, linear

P0, P1 = -8.0, 140.0             # window read around each take, in 16ths from chorus bar 1

# phrase id suffix -> (lines, nominal chorus bar, start cut, end cut, fade out ms)
PHRASES = {
    "full": ([1, 2, 3, 4, 5, 6, 7, 8], 1, "B0", "TAIL", 80.0),
    "L3": ([3], 3, "B2", "B3", 50.0),
    "L7": ([7], 7, "B6", "B7", 50.0),
    "L3a": ([3], 3, "B2", "H3", 30.0),
    "L3b": ([3], 3, "H3", "B3", 50.0),
    "L7a": ([7], 7, "B6", "H7", 30.0),
    "L7b": ([7], 7, "H7", "B7", 50.0),
}
FADE_IN_MS = 5.0
PEAK_CEILING = 10 ** (-0.3 / 20)

# REF_ONSETS_BEGIN (written by --make-ref from the unstretched stem; [position in 16ths, strength])
REF_ONSETS = {
    "c1": [
        [-2.916, 0.33], [-0.995, 0.32], [-0.024, 0.92], [0.619, 0.3], [4.113, 1.77], [5.867, 0.56], [7.938, 0.87], [8.893, 0.47],
        [11.928, 1.2], [13.81, 0.76], [16.046, 0.82], [20.008, 0.92], [21.958, 0.55], [24.125, 0.49], [25.171, 0.39], [26.057, 1.03],
        [27.851, 0.96], [29.933, 0.82], [32.112, 0.71], [34.042, 0.34], [35.79, 1.33], [37.784, 1.37], [39.801, 1.02], [42.141, 0.42],
        [43.841, 0.79], [45.757, 0.67], [47.701, 0.78], [51.206, 0.45], [52.099, 0.73], [53.7, 1.54], [55.689, 1.56], [57.84, 0.44],
        [58.474, 0.41], [59.796, 0.7], [60.57, 0.3], [61.749, 0.56], [66.207, 1.35], [68.201, 1.0], [69.556, 1.54], [71.688, 1.4],
        [74.146, 0.32], [75.598, 1.54], [77.725, 0.38], [79.689, 1.0], [81.731, 0.51], [82.353, 0.6], [83.675, 0.84], [84.39, 0.37],
        [85.544, 0.81], [87.759, 0.65], [89.75, 1.18], [91.636, 0.91], [93.586, 1.33], [95.645, 1.42], [98.816, 0.59], [100.154, 0.86],
        [101.662, 1.96], [103.69, 0.93], [106.383, 0.45], [107.689, 1.26], [109.716, 0.54], [111.67, 0.74], [114.865, 0.3], [116.118, 0.91],
        [117.405, 0.9], [119.797, 0.99], [121.657, 0.9], [123.514, 1.28], [125.357, 0.82], [128.195, 1.45], [130.137, 1.42], [131.431, 0.31],
    ],
    "c2": [
        [-1.441, 0.49], [0.212, 1.21], [4.211, 1.03], [5.852, 0.41], [8.219, 0.72], [11.949, 1.05], [13.686, 0.62], [16.142, 0.89],
        [19.869, 1.39], [21.954, 1.39], [24.353, 0.92], [26.147, 0.6], [27.837, 0.76], [29.946, 0.81], [32.143, 0.61], [34.209, 0.79],
        [35.727, 1.42], [37.736, 1.32], [39.774, 0.98], [43.772, 0.92], [45.766, 0.7], [47.714, 0.69], [52.007, 1.35], [53.727, 1.38],
        [55.729, 1.22], [57.832, 0.59], [59.781, 0.97], [60.602, 0.43], [61.454, 0.45], [66.094, 0.79], [68.211, 0.88], [69.556, 1.08],
        [71.671, 1.14], [74.125, 0.44], [75.622, 1.28], [77.414, 0.7], [79.597, 0.92], [83.667, 1.09], [85.755, 0.69], [87.765, 0.74],
        [89.762, 1.35], [91.618, 0.95], [93.581, 1.06], [95.625, 1.09], [97.685, 0.87], [98.619, 0.41], [99.744, 1.11], [101.669, 1.12],
        [103.702, 0.81], [106.055, 0.36], [107.727, 0.43], [109.711, 0.4], [111.645, 0.68], [114.133, 1.4], [115.939, 1.51], [117.695, 0.64],
        [119.921, 0.63], [123.647, 0.65],
    ],
    "c3": [
        [-0.553, 0.49], [0.133, 1.1], [4.159, 0.8], [5.861, 0.47], [7.806, 0.37], [12.307, 0.36], [13.901, 0.55], [16.141, 0.48],
        [18.876, 0.35], [19.828, 0.82], [22.074, 0.67], [24.442, 0.56], [26.328, 0.41], [27.846, 0.86], [29.934, 0.5], [32.151, 0.52],
        [33.863, 0.33], [35.864, 0.59], [37.753, 1.44], [39.82, 1.2], [42.067, 0.44], [43.89, 0.61], [44.88, 0.31], [45.841, 0.79],
        [47.71, 0.85], [51.79, 0.87], [53.704, 1.0], [55.632, 1.16], [57.771, 0.34], [58.467, 0.31], [59.755, 0.67], [61.506, 0.81],
        [63.66, 0.64], [64.408, 0.6], [65.896, 2.29], [68.157, 1.24], [69.567, 0.81], [71.712, 1.07], [73.095, 0.39], [74.212, 0.34],
        [75.433, 0.4], [76.438, 0.33], [79.876, 0.49], [81.854, 0.78], [84.063, 0.69], [85.029, 0.35], [85.872, 0.58], [88.208, 1.06],
        [88.962, 0.43], [89.807, 0.39], [97.259, 0.35], [99.049, 0.35], [101.89, 0.39], [103.711, 0.51], [107.673, 0.81], [109.794, 0.41],
        [111.604, 0.71], [116.157, 0.86], [117.254, 0.66], [117.973, 0.41], [119.703, 0.84], [121.766, 0.69], [123.611, 1.41], [125.577, 1.0],
        [127.727, 0.82], [128.711, 0.35], [129.469, 0.78],
    ],
    "c4": [
        [-2.423, 1.01], [-0.273, 0.82], [0.71, 0.36], [1.469, 0.78], [4.048, 0.83], [5.699, 0.9], [7.843, 1.02], [17.828, 0.66],
        [19.828, 0.68], [23.985, 0.94], [27.75, 0.45], [29.153, 0.39], [30.59, 0.57], [33.482, 0.87], [35.914, 0.92], [37.768, 0.98],
        [39.814, 0.76], [42.052, 0.63], [42.723, 0.33], [43.811, 1.75], [45.844, 0.73], [55.702, 0.95], [58.16, 0.62], [59.384, 0.3],
        [60.12, 1.21], [62.136, 0.96], [65.695, 0.4], [67.896, 1.07], [69.576, 1.25], [70.223, 0.31], [71.256, 0.35], [72.079, 0.59],
        [82.437, 0.43], [83.841, 0.41], [84.448, 0.51], [86.789, 0.31], [87.714, 0.61], [88.573, 0.53], [90.323, 0.31], [91.72, 0.39],
        [95.597, 0.6], [97.619, 0.77], [99.957, 0.86], [101.702, 1.2], [103.819, 0.63], [104.422, 0.4], [106.411, 0.59], [107.695, 0.68],
        [108.612, 0.35], [109.692, 0.75], [110.954, 0.49], [112.109, 0.88], [113.472, 0.3], [115.716, 0.38], [125.436, 0.37], [127.697, 0.52],
        [129.523, 0.59], [130.375, 0.43],
    ],
    "c5": [
        [-2.564, 0.37], [-0.302, 0.52], [1.523, 0.6], [2.375, 0.44], [4.165, 0.86], [4.895, 0.42], [7.815, 0.46], [8.645, 0.35],
        [10.417, 0.34], [11.5, 0.48], [12.155, 0.52], [14.356, 0.3], [16.562, 0.48], [19.733, 0.42], [20.992, 0.34], [21.935, 0.45],
        [25.375, 0.31], [26.346, 0.48], [27.811, 0.57], [29.946, 0.36], [32.208, 0.3], [34.277, 0.39], [36.082, 0.95], [37.736, 0.88],
        [39.788, 1.04], [42.039, 0.45], [43.888, 0.79], [45.646, 0.57], [47.782, 0.73], [51.781, 0.76], [53.699, 0.97], [55.598, 0.97],
        [59.771, 0.81], [60.777, 0.67], [61.549, 0.36], [63.965, 0.37], [66.179, 0.37], [67.878, 1.16], [69.323, 0.47], [70.044, 0.59],
        [71.788, 0.87], [74.653, 0.68], [75.829, 0.73], [77.753, 0.33], [79.823, 0.38], [84.266, 0.45], [85.931, 0.36], [87.794, 0.44],
        [89.828, 0.74], [91.583, 0.73], [93.563, 0.66], [95.643, 0.66], [96.883, 0.36], [100.203, 0.44], [101.653, 1.37], [103.619, 0.6],
        [106.081, 0.38], [107.623, 0.91], [109.589, 0.43], [111.585, 0.51], [116.114, 1.25], [117.61, 0.77], [119.693, 0.6], [121.183, 0.33],
        [121.868, 0.72], [123.466, 1.54], [125.265, 0.55], [127.764, 0.77], [128.578, 0.68], [130.637, 0.32], [131.784, 1.26],
    ],
    "c6": [
        [-2.735, 0.55], [-0.236, 0.78], [0.578, 0.69], [2.637, 0.32], [3.784, 1.28], [4.572, 0.39], [5.722, 0.58], [7.773, 0.48],
        [8.431, 0.34], [10.566, 0.35], [11.821, 0.76], [13.724, 0.7], [16.738, 0.32], [19.769, 0.71], [21.92, 0.33], [24.429, 0.36],
        [26.123, 0.61], [27.81, 0.55], [29.898, 0.34], [34.147, 0.55], [35.903, 0.74], [37.779, 1.06], [39.827, 0.74], [44.094, 0.55],
        [45.838, 0.68], [47.805, 1.04], [52.254, 0.77], [53.617, 0.61], [55.698, 1.13], [57.815, 0.36], [59.77, 0.61], [60.783, 0.6],
        [61.656, 0.72], [63.724, 0.75], [64.642, 0.57], [68.178, 1.37], [69.395, 0.57], [71.691, 1.31], [73.533, 0.3], [74.372, 0.34],
        [75.757, 0.87], [77.05, 0.31], [77.778, 0.48], [79.842, 0.64], [85.895, 0.31], [87.739, 0.44], [89.769, 0.57], [91.608, 0.98],
        [93.67, 0.93], [95.587, 0.63], [100.737, 0.52], [101.503, 1.28], [103.763, 0.74], [107.701, 1.01], [109.621, 0.63], [111.849, 0.61],
        [115.81, 0.73], [117.573, 0.63], [119.787, 0.88], [121.624, 0.67], [123.457, 1.5], [125.707, 0.49],
    ],
}
# REF_ONSETS_END


# ------------------------------------------------------------------ signal helpers
def db(x):
    return 20.0 * np.log10(np.maximum(np.abs(x), 1e-10))


def pdb(p):
    return 10.0 * np.log10(np.maximum(p, 1e-20))


def band_amp(x, bpm, lo=300.0, hi=5000.0, win_beats=0.04):
    """Amplitude envelope of the 300 Hz-5 kHz band (energies of L and R summed, so a wide voice counts as
    much as a centred one). The smoothing window is a fixed fraction of a beat: the same shape at any tempo."""
    sos = signal.butter(4, [lo, hi], btype="bandpass", fs=SR, output="sos")
    y = signal.sosfiltfilt(sos, np.asarray(x, np.float64), axis=0)
    e = (y ** 2).sum(axis=1)
    n = max(16, int(round(win_beats * 60.0 / bpm * SR))) | 1
    w = signal.windows.hann(n)
    e = signal.fftconvolve(e, w / w.sum(), mode="same")
    return np.sqrt(np.maximum(e, 0.0))


def find_onsets(amp, bpm, ref_level, min_rise=0.30):
    """Onsets = moments of fastest rise of the compressed envelope log(1 + 40 a / ref).
    Returns (sample indices, strengths)."""
    c = np.log1p(40.0 * amp / max(ref_level, 1e-9))
    d = max(2, int(round(0.03 * 60.0 / bpm * SR)))
    rise = np.zeros_like(c)
    rise[d:-d] = c[2 * d:] - c[:-2 * d]
    dist = max(1, int(0.6 * 0.25 * 60.0 / bpm * SR))
    idx, prop = signal.find_peaks(rise, height=min_rise, distance=dist)
    return idx, prop["peak_heights"]


def match(ref_p, det_p, off=0.0, tol=0.30):
    """Nearest detection for every reference onset; residuals det - ref - off (16ths) of the matched ones."""
    det_p = np.asarray(det_p, float)
    res, used = [], []
    if len(det_p) == 0:
        return np.array([]), used
    for i, r in enumerate(ref_p):
        j = int(np.argmin(np.abs(det_p - r - off)))
        e = det_p[j] - r - off
        if abs(e) <= tol:
            res.append(e)
            used.append((i, j))
    return np.array(res), used


def best_offset(ref_p, det_p, span=0.9, step=0.01):
    """Constant offset (16ths) that puts most detections on the reference onsets."""
    ref_p, det_p = np.asarray(ref_p, float), np.asarray(det_p, float)
    best, best_s = 0.0, -1.0
    for off in np.arange(-span, span + step / 2, step):
        dmin = np.abs(det_p[None, :] - ref_p[:, None] - off).min(axis=1)
        s = float(np.exp(-(dmin / 0.06) ** 2).sum())
        if s > best_s:
            best, best_s = float(off), s
    res, _ = match(ref_p, det_p, best, tol=0.15)
    return best + (float(np.median(res)) if len(res) else 0.0)


def level_db(x, win_ms=10.0):
    """Short-time level in dBFS (power of L and R averaged, Hann window)."""
    e = (np.asarray(x, np.float64) ** 2).mean(axis=1)
    n = max(8, int(win_ms / 1000 * SR)) | 1
    w = signal.windows.hann(n)
    return pdb(signal.fftconvolve(e, w / w.sum(), mode="same"))


def rms_db(x):
    x = np.asarray(x, np.float64)
    return float(pdb((x ** 2).mean())) if x.size else -200.0


def stats_ms(res_16ths, s16):
    r = np.asarray(res_16ths, float) * s16 * 1000.0
    if len(r) == 0:
        return dict(n=0)
    return dict(n=int(len(r)), median_ms=round(float(np.median(r)), 2),
                mad_ms=round(float(np.median(np.abs(r - np.median(r)))), 2),
                p90_abs_ms=round(float(np.percentile(np.abs(r), 90)), 2),
                max_abs_ms=round(float(np.abs(r).max()), 2))


def read_win(path, a, b):
    """Samples [a, b) of a file as float32 (n, 2); zeros outside the file."""
    out = np.zeros((b - a, 2), np.float32)
    with sf.SoundFile(str(path)) as f:
        if f.samplerate != SR or f.channels != 2:
            raise SystemExit(f"{path}: expected 44.1 kHz stereo, got {f.samplerate} Hz {f.channels} ch")
        lo, hi = max(a, 0), min(b, f.frames)
        if hi > lo:
            f.seek(lo)
            out[lo - a: hi - a] = f.read(hi - lo, dtype="float32", always_2d=True)
    return out


def src_time(edit_bar, p, off_s=0.0):
    """Time (s) in a 145 BPM stem of position p (16ths from chorus bar 1) of the take placed at edit_bar."""
    return ((edit_bar - 1) * 4 + p / 4.0) * SPB_SRC + off_s


# ------------------------------------------------------------------ step 0: reference onsets (developer)
def make_ref(stem_path):
    """Measure the syllable onsets of the six takes on the UNSTRETCHED vocal stem and print REF_ONSETS."""
    s16 = 60.0 / ORIG_BPM / 4
    out = {}
    for tid, T in TAKES.items():
        a = int(round((T["bar1_s"] + P0 * s16) * SR))
        b = int(round((T["bar1_s"] + P1 * s16) * SR))
        x = read_win(stem_path, a, b)
        amp = band_amp(x, ORIG_BPM)
        pos = (np.arange(len(amp)) + a) / SR
        p = (pos - T["bar1_s"]) / s16
        ref = float(np.percentile(amp[(p >= 0) & (p <= 128)], 95))
        idx, st = find_onsets(amp, ORIG_BPM, ref)
        out[tid] = [[round(float(p[i]), 3), round(float(s), 2)] for i, s in zip(idx, st) if -3.0 <= p[i] <= 132.0]
    lines = ["REF_ONSETS = {"]
    for tid, v in out.items():
        lines.append(f'    "{tid}": [')
        for k in range(0, len(v), 8):
            lines.append("        " + ", ".join(f"[{p}, {s}]" for p, s in v[k:k + 8]) + ",")
        lines.append("    ],")
    lines.append("}")
    print("\n".join(lines))


# ------------------------------------------------------------------ step 1: where the takes sit in the stem
def take_onsets_src(path, edit_bar, p_max=132.0):
    a = int(round(src_time(edit_bar, P0) * SR))
    b = int(round(src_time(edit_bar, P1) * SR))
    x = read_win(path, a, b)
    amp = band_amp(x, SRC_BPM)
    p = ((np.arange(len(amp)) + a) / SR - src_time(edit_bar, 0.0)) / S16_SRC
    sel = (p >= 0) & (p <= min(128.0, p_max))
    ref = float(np.percentile(amp[sel], 95))
    idx, st = find_onsets(amp, SRC_BPM, ref)
    return p[idx], st


def measure_mapping(src_dir):
    """Residuals between the predicted and the measured onset positions in VOX REF, and the constant offset."""
    ref_file = src_dir / "VOX REF.flac"
    rows, pooled = {}, []
    places = [(tid, T["edit_bar"], 132.0) for tid, T in TAKES.items()] + EXTRA_COPIES
    dets = {}
    for tid, bar, p_max in places:
        ref_p = np.array([p for p, s in REF_ONSETS[tid] if p <= p_max and (tid != "c1" or p <= 123.5)])
        det_p, _ = take_onsets_src(ref_file, bar, p_max)
        dets[(tid, bar)] = (ref_p, det_p)
        off = best_offset(ref_p, det_p)
        res, _ = match(ref_p, det_p, 0.0, tol=abs(off) + 0.30)
        res = res[np.abs(res - off) <= 0.30]
        rows[f"{tid}@{bar}"] = dict(offset_ms=round(off * S16_SRC * 1000, 2), n_ref=int(len(ref_p)),
                                    **stats_ms(res - off, S16_SRC))
        if (tid, bar) != ("c2", 97):
            pooled.extend(res.tolist())
    off = float(np.median(pooled))
    for (tid, bar), (ref_p, det_p) in dets.items():
        res, _ = match(ref_p, det_p, off, tol=0.30)
        rows[f"{tid}@{bar}"]["after_correction"] = stats_ms(res, S16_SRC)
    res_all = np.array(pooled) - off
    res_all = res_all[np.abs(res_all) <= 0.30]
    return off * S16_SRC, dict(constant_offset_ms=round(off * S16_SRC * 1000, 2),
                               all_takes_after_correction=stats_ms(res_all, S16_SRC), per_take=rows)


# ------------------------------------------------------------------ step 2: the takes at 145 BPM
def region_samples(first_beat, beats):
    d0 = int(round(first_beat * SPB_SRC * SR))
    return d0, d0 + int(beats * SPB_SRC * SR)


def undo_fade(x, ramp, min_gain=8.0 / 440.0):
    """Divide by a known linear fade; returns the samples and a mask of those too faint to restore."""
    ok = ramp >= min_gain
    y = x.astype(np.float64).copy()
    y[ok] /= ramp[ok, None]
    return y, ~ok


def load_take(src_dir, tid, off_s):
    """The take at 145 BPM: samples (n, 2) float64, the file sample index of its first sample, notes."""
    T = TAKES[tid]
    a = int(round(src_time(T["edit_bar"], P0) * SR))
    b = int(round(src_time(T["edit_bar"], P1) * SR))
    x = read_win(src_dir / "VOX REF.flac", a, b).astype(np.float64)
    note = None
    if tid == "c1":
        # VOX REF stops one beat before the end of chorus 1; the missing beat opens the VOX COUP region.
        coup = src_dir / "VOX COUP.flac"
        _, jr = region_samples(*C1_REGION_REF)
        dc, _ = region_samples(*C1_REGION_COUP)
        note = dict(done=False, junction_16ths=round((jr / SR - src_time(T["edit_bar"], 0.0, off_s)) / S16_SRC, 3))
        if not coup.exists():
            note["why"] = "VOX COUP.flac not found: c1 stops one beat early"
            return x, a, note
        k = jr - a
        tail = read_win(coup, dc, dc + (b - jr)).astype(np.float64)
        before = read_win(coup, dc - 2000, dc)
        clean = (np.abs(x[k:k + 2000]).max() == 0.0 and np.abs(before).max() == 0.0
                 and np.abs(x[k - 1]).max() < 1e-3 and np.abs(tail[0]).max() < 1e-3)
        if not clean:
            note["why"] = "region edges not where expected: c1 left as it is"
            return x, a, note
        n = REGION_FADE
        head, bad1 = undo_fade(x[k - n:k], np.linspace(1.0, 0.0, n))
        foot, bad2 = undo_fade(tail[:n], np.linspace(0.0, 1.0, n))
        x[k - n:k] = head
        tail[:n] = foot
        x[k:] = tail
        h0, h1 = k - int(bad1.sum()), k + int(bad2.sum())   # samples too faint to restore: interpolate
        xs = np.r_[np.arange(h0 - 32, h0), np.arange(h1, h1 + 32)]
        x[h0:h1] = CubicSpline(xs, x[xs], axis=0)(np.arange(h0, h1))
        lv = level_db(x[k - 4410:k + 4410], 2.0)
        note.update(done=True, interpolated_samples=int(h1 - h0),
                    dip_db=round(float(lv[4410 - 220:4410 + 220].min() - np.median(lv[4410 - 1323:4410 + 1323])), 1),
                    neighbour_dip_db=round(float(lv[4410 - 1100:4410 - 660].min()
                                                 - np.median(lv[4410 - 1323:4410 + 1323])), 1))
    return x, a, note


# ------------------------------------------------------------------ step 3: stretch
def stretch(x, key_shift):
    import pedalboard
    y = pedalboard.time_stretch(np.ascontiguousarray(x.T, dtype=np.float32), float(SR), stretch_factor=RATIO,
                                pitch_shift_in_semitones=float(key_shift), high_quality=True)
    return np.asarray(y, np.float64).T, pedalboard.__version__


def stretch_delay(x_in, y_out):
    """Delay (samples, fractional) of the stretched audio against the ideal mapping n_out = n_in / RATIO."""
    a_in, a_out = band_amp(x_in, SRC_BPM), band_amp(y_out, DST_BPM)
    n = len(a_out)
    ideal = np.interp(np.arange(n) * RATIO, np.arange(len(a_in)), a_in, right=0.0)
    u, v = a_out - a_out.mean(), ideal - ideal.mean()
    c = signal.correlate(u, v, mode="full", method="fft")
    mid = n - 1
    w = int(0.05 * SR)
    seg = c[mid - w: mid + w + 1]
    j = int(np.argmax(seg))
    frac = 0.0
    if 0 < j < len(seg) - 1:
        y0, y1, y2 = seg[j - 1], seg[j], seg[j + 1]
        den = y0 - 2 * y1 + y2
        frac = 0.5 * (y0 - y2) / den if den != 0 else 0.0
    return j - w + frac


class Take:
    """One take stretched to 155 BPM, with the mapping position (16ths) <-> sample."""

    def __init__(self, tid, src_dir, off_s, key_shift):
        self.tid, self.T = tid, TAKES[tid]
        x, a, self.repair = load_take(src_dir, tid, off_s)
        self.in_pos0 = src_time(self.T["edit_bar"], 0.0, off_s) * SR - a     # input sample of chorus bar 1
        y, self.pb_version = stretch(x, key_shift)
        self.len_error = len(y) - len(x) / RATIO
        self.delay = stretch_delay(x, y)
        self.y = y
        # onset positions before and after the stretch
        amp_in, amp_out = band_amp(x, SRC_BPM), band_amp(y, DST_BPM)
        p_in = (np.arange(len(x)) - self.in_pos0) / (S16_SRC * SR)
        p_out = self.p_of(np.arange(len(y)))
        self.ref_level = float(np.percentile(amp_out[(p_out >= 0) & (p_out <= 128)], 95))
        ref_in = float(np.percentile(amp_in[(p_in >= 0) & (p_in <= 128)], 95))
        i_in, _ = find_onsets(amp_in, SRC_BPM, ref_in)
        i_out, _ = find_onsets(amp_out, DST_BPM, self.ref_level)
        res, _ = match(p_in[i_in], p_out[i_out], 0.0, tol=0.30)
        self.onset_shift = stats_ms(res, S16_DST)
        self.level = None

    def n_of(self, p):
        """Output sample (fractional) of position p."""
        return (self.in_pos0 + np.asarray(p, float) * S16_SRC * SR) / RATIO + self.delay

    def p_of(self, n):
        return ((np.asarray(n, float) - self.delay) * RATIO - self.in_pos0) / (S16_SRC * SR)

    def refine(self, p, win_ms=25.0):
        """Level minimum near p, moved to the nearest zero crossing of L+R within 1 ms. Returns a sample."""
        if self.level is None:
            self.level = level_db(self.y, 10.0)
        n = int(round(float(self.n_of(p))))
        w = int(win_ms / 1000 * SR)
        lo, hi = max(n - w, 0), min(n + w + 1, len(self.y))
        m = lo + int(np.argmin(self.level[lo:hi]))
        mid = self.y[:, 0] + self.y[:, 1]
        z0, z1 = max(m - 44, 1), min(m + 45, len(mid))
        zc = np.nonzero(np.signbit(mid[z0 - 1:z1 - 1]) != np.signbit(mid[z0:z1]))[0]
        if len(zc):
            m = z0 + int(zc[np.argmin(np.abs(zc + z0 - m))])
        return m

    def signal_end(self):
        lv = self.level if self.level is not None else level_db(self.y, 10.0)
        hot = np.nonzero(lv > -70.0)[0]
        return int(hot[-1]) if len(hot) else 0


# ------------------------------------------------------------------ step 4: cuts
def cos_fade(n, up):
    r = 0.5 - 0.5 * np.cos(np.pi * (np.arange(n) + 0.5) / n)
    return r if up else r[::-1]


def cut_points(tk):
    """Refined cut samples of one take: B0..B8, H3, H7 and TAIL (end of the full file)."""
    c = {k: tk.refine(p) for k, p in tk.T["cuts"].items()}
    lim = tk.T["tail_limit"]
    one_beat = int(round(4 * S16_DST * SR))
    if lim == "B8":
        tail = c["B8"]
    elif lim is None:
        tail = c["B8"] + one_beat
    else:
        tail = min(c["B8"] + one_beat, tk.refine(lim, 12.0))
    c["TAIL"] = min(tail, tk.signal_end())
    return c


def cut_phrase(tk, cuts, suffix, gain):
    lines, bar, k_in, k_out, fade_out_ms = PHRASES[suffix]
    bar_p = (bar - 1) * 16.0
    n_in, n_out = cuts[k_in], cuts[k_out]
    q0 = int(np.floor(float(tk.p_of(n_in)) + 0.1))        # file starts on this 16th
    if suffix == "full":
        q0 = min(q0, -2)
    q1 = int(np.ceil(float(tk.p_of(n_out)) - 1e-6))       # and is padded up to this one
    s0, s1 = int(round(float(tk.n_of(q0)))), int(round(float(tk.n_of(q1))))
    n_in = max(n_in, s0)
    y = tk.y[s0:s1].copy() * gain
    i, o = n_in - s0, n_out - s0
    y[:i] = 0.0
    y[o:] = 0.0
    fi = min(int(FADE_IN_MS / 1000 * SR), (o - i) // 2)
    fo = min(int(fade_out_ms / 1000 * SR), (o - i) // 2)
    y[i:i + fi] *= cos_fade(fi, True)[:, None]
    y[o - fo:o] *= cos_fade(fo, False)[:, None]
    meta = dict(
        file=f"{tk.tid}_{suffix}.wav", take=tk.tid, lines=lines,
        text=(" / ".join(LINES[n] for n in lines) if suffix in ("full", "L3", "L7") else HALVES[suffix]),
        offset_beats=(q0 - bar_p) / 4.0, length_beats=(q1 - q0) / 4.0,
        nominal_chorus_bar=bar, samples=int(len(y)),
        audio_start_beats=round((float(tk.p_of(n_in)) - bar_p) / 4.0, 4),
        audio_end_beats=round((float(tk.p_of(n_out)) - bar_p) / 4.0, 4),
        cut_in=k_in, cut_out=k_out, fade_in_ms=round(fi / SR * 1000, 1), fade_out_ms=round(fo / SR * 1000, 1),
        level_at_cut_in_dbfs=round(float(tk.level[n_in]) + db(gain), 1),
        level_at_cut_out_dbfs=round(float(tk.level[min(n_out, len(tk.level) - 1)]) + db(gain), 1),
        peak_dbfs=round(float(db(np.abs(y).max())), 2), rms_dbfs=round(rms_db(y[i:o]), 2),
    )
    return y.astype(np.float32), meta, (q0, i, o)


# ------------------------------------------------------------------ quality numbers per take
BANDS = [(20, 150), (150, 300), (300, 1000), (1000, 3000), (3000, 8000), (8000, 16000)]


def band_levels(x):
    f, pxx = signal.welch(np.asarray(x, np.float64), SR, nperseg=8192, axis=0)
    pxx = pxx.mean(axis=1)
    df = f[1] - f[0]
    return {f"{lo}-{hi}": round(float(pdb(pxx[(f >= lo) & (f < hi)].sum() * df)), 1) for lo, hi in BANDS}


def corr_lr(x):
    sos = signal.butter(4, [300, 5000], btype="bandpass", fs=SR, output="sos")
    y = signal.sosfiltfilt(sos, np.asarray(x, np.float64), axis=0)
    d = np.sqrt((y[:, 0] ** 2).sum() * (y[:, 1] ** 2).sum())
    return float((y[:, 0] * y[:, 1]).sum() / d) if d > 0 else 0.0


def take_quality(tk, cuts, gain):
    y = tk.y * gain
    a, b = cuts["B0"], cuts["B8"]
    seg = y[a:b]
    mid, side = (seg[:, 0] + seg[:, 1]) / 2, (seg[:, 0] - seg[:, 1]) / 2
    bands = band_levels(seg)
    lv = tk.level + db(gain)
    gaps = [float(lv[cuts[f"B{n}"]]) for n in range(1, 8)]
    pa, pb = int(tk.n_of(64.2)), int(tk.n_of(65.8))
    per_line = []
    for n in range(1, 9):
        s = y[cuts[f"B{n - 1}"]:cuts[f"B{n}"]]
        per_line.append(dict(line=n, rms_dbfs=round(rms_db(s), 1), peak_dbfs=round(float(db(np.abs(s).max())), 1),
                             corr_lr=round(corr_lr(s), 2),
                             side_to_mid_db=round(rms_db(s[:, 0] - s[:, 1]) - rms_db(s[:, 0] + s[:, 1]), 1)))
    rms = rms_db(seg)
    return dict(
        layers=tk.T["layers"], lines_with_solo_lead_on_top=tk.T["lead_lines"],
        rms_dbfs=round(rms, 2), peak_dbfs=round(float(db(np.abs(seg).max())), 2),
        side_to_mid_db=round(rms_db(side) - rms_db(mid), 2), corr_lr_300_5k=round(corr_lr(seg), 2),
        band_levels_dbfs=bands,
        bleed=dict(below_150hz_dbfs=bands["20-150"], below_150hz_rel_db=round(bands["20-150"] - rms, 1),
                   gap_levels_dbfs=[round(g, 1) for g in gaps],
                   gap_median_dbfs=round(float(np.median(gaps)), 1),
                   gap_median_rel_db=round(float(np.median(gaps)) - rms, 1),
                   pause_before_line5_dbfs=round(rms_db(y[pa:pb]), 1),
                   pause_before_line5_corr_lr=round(corr_lr(y[pa:pb]), 2)),
        lines=per_line,
        stretch=dict(length_error_samples=round(float(tk.len_error), 2), delay_samples=round(float(tk.delay), 2),
                     onset_shift_after_compensation=tk.onset_shift),
        cut_positions_16ths={k: round(float(tk.p_of(v)), 3) for k, v in cuts.items()},
        cut_moved_ms={k: round((float(tk.p_of(cuts[k])) - p) * S16_DST * 1000, 1) for k, p in tk.T["cuts"].items()},
    )


# ------------------------------------------------------------------ step 5: check the written files
def check_file(path, meta, tk, gain):
    """Onsets of a written file on the 155 BPM grid against REF_ONSETS; first onset; clipping; silence."""
    y, sr = sf.read(str(path), dtype="float64", always_2d=True)
    info = sf.info(str(path))
    bar_p = (meta["nominal_chorus_bar"] - 1) * 16.0
    p = bar_p + meta["offset_beats"] * 4.0 + np.arange(len(y)) / (SR * S16_DST)
    amp = band_amp(y, DST_BPM)
    idx, st = find_onsets(amp, DST_BPM, tk.ref_level * gain)
    det = p[idx]
    lo, hi = bar_p + meta["audio_start_beats"] * 4.0, bar_p + meta["audio_end_beats"] * 4.0
    # the cut itself makes an onset when it falls in sounding audio: leave 0.5 16th at the head, 1 at the end
    ref = [(q, s) for q, s in REF_ONSETS[tk.tid] if lo + 0.5 <= q <= hi - 1.0]
    ref_p = np.array([q for q, s in ref])
    res, used = match(ref_p, det, 0.0, tol=0.30)
    out = dict(sample_rate=int(sr), subtype=info.subtype, frames=int(info.frames),
               clipped_samples=int((np.abs(y) >= 0.9999).sum()), silent=bool(rms_db(y) < -45.0),
               onsets_ref=int(len(ref_p)), onsets=stats_ms(res, S16_DST))
    if len(idx):
        out["first_onset_beats"] = round(float(det[0] - bar_p) / 4.0, 4)
        out["first_onset_16ths_from_chorus_bar1"] = round(float(det[0]), 3)
        out["first_onset_strength"] = round(float(st[0]), 2)
    if meta["file"].endswith("_full.wav") and len(res):
        per_line = {}
        for n in range(1, 9):
            a, b = tk.T["cuts"][f"B{n - 1}"], tk.T["cuts"][f"B{n}"]
            r = np.array([e for e, (i, j) in zip(res, used) if a <= ref_p[i] < b])
            if len(r):
                per_line[str(n)] = dict(n=int(len(r)), median_ms=round(float(np.median(r)) * S16_DST * 1000, 2),
                                        max_abs_ms=round(float(np.abs(r).max()) * S16_DST * 1000, 2))
        out["onsets_per_line"] = per_line
    return out


# ------------------------------------------------------------------ step 6: which take where
def recommend(takes_q, man):
    """Rankings from the measured numbers plus what is known of each take (solo lead ad-libs on top)."""
    ids = list(takes_q)

    def lead(tid, lines):
        return any(n in TAKES[tid]["lead_lines"] for n in lines)

    # exposed breakdown: no solo lead on top, whole ending, then the quietest gaps between the lines
    clean = sorted([t for t in ids if not lead(t, range(1, 9))],
                   key=lambda t: takes_q[t]["bleed"]["gap_median_rel_db"])
    strong = sorted(ids, key=lambda t: -takes_q[t]["rms_dbfs"])

    def hook(n):
        cand = [t for t in ids if not lead(t, [n])]
        # loud, and cut at quiet points: rms minus what is left at the two cuts
        def score(t):
            m = man[f"{t}_L{n}"]
            floor = max(m["level_at_cut_in_dbfs"], m["level_at_cut_out_dbfs"])
            return -(m["rms_dbfs"] - floor)
        return sorted(cand, key=score)

    return dict(
        breakdown_cleanest=clean, peaks_strongest=strong, hook_L3=hook(3), hook_L7=hook(7),
        how="breakdown: takes without solo lead ad-libs, by level left in the gaps between lines (lowest first); "
            "peaks: by rms (loudest first); hooks: takes without solo lead on that line, by rms above the level "
            "at the two cut points (largest first)")


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("key_shift_pos", nargs="?", type=float, default=None, metavar="KEY_SHIFT")
    ap.add_argument("out_pos", nargs="?", default=None, metavar="OUT_DIR")
    ap.add_argument("--key-shift", type=float, default=0.0, help="semitones, default 0")
    ap.add_argument("--out", default=None, help=f"output folder (default {DEF_OUT})")
    ap.add_argument("--src", default=str(DEF_SRC), help="folder of VOX REF.flac and VOX COUP.flac")
    ap.add_argument("--dry-run", action="store_true", help="measure and report, write nothing")
    ap.add_argument("--make-ref", metavar="STEM.wav", help="developer: print REF_ONSETS from the unstretched stem")
    a = ap.parse_args()
    if a.make_ref:
        make_ref(Path(a.make_ref))
        return
    key_shift = a.key_shift_pos if a.key_shift_pos is not None else a.key_shift
    out_dir = Path(a.out_pos or a.out or DEF_OUT).expanduser()
    src_dir = Path(a.src).expanduser()
    if not (src_dir / "VOX REF.flac").exists():
        raise SystemExit(f"missing {src_dir / 'VOX REF.flac'}")

    # 1. mapping
    off_s, mapping = measure_mapping(src_dir)
    print("1. mapping: constant offset %.2f ms; after correction %s" % (off_s * 1000,
                                                                        mapping["all_takes_after_correction"]))
    for k, v in mapping["per_take"].items():
        print("   %-7s offset %7.2f ms  n %2d/%2d  mad %.2f  p90 %.2f  max %.2f" % (
            k, v["offset_ms"], v.get("n", 0), v["n_ref"], v.get("mad_ms", 0), v.get("p90_abs_ms", 0),
            v.get("max_abs_ms", 0)))
    if abs(off_s) > 0.08 or mapping["all_takes_after_correction"].get("n", 0) < 100:
        raise SystemExit("the takes are not where expected in VOX REF.flac: nothing written")

    # 2-3. takes at 155 BPM
    takes = {}
    for tid in TAKES:
        takes[tid] = tk = Take(tid, src_dir, off_s, key_shift)
        tk.level = level_db(tk.y, 10.0)
        print("3. %s stretched: length error %+.1f samples, delay %+.2f samples, onsets after compensation %s%s" % (
            tid, tk.len_error, tk.delay, tk.onset_shift, ("  repair %s" % tk.repair) if tk.repair else ""))
    peak = max(float(np.abs(tk.y).max()) for tk in takes.values())
    gain = 1.0 if peak <= PEAK_CEILING else PEAK_CEILING / peak
    print("   peak of the stretched takes %.2f dBFS, common gain %.2f dB" % (db(peak), db(gain)))

    # 4. cuts
    man, takes_q, audio = {}, {}, {}
    for tid, tk in takes.items():
        cuts = cut_points(tk)
        takes_q[tid] = take_quality(tk, cuts, gain)
        for suffix in PHRASES:
            y, meta, _ = cut_phrase(tk, cuts, suffix, gain)
            pid = f"{tid}_{suffix}"
            man[pid] = meta
            audio[pid] = y
    if a.dry_run:
        print(json.dumps(dict(mapping=mapping, takes=takes_q, phrases=man), indent=1))
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    for pid, y in audio.items():
        sf.write(str(out_dir / man[pid]["file"]), y, SR, subtype="PCM_24")

    # 5. check what was written
    worst = 0.0
    print("5. files (onset error against the original's 16ths, ms)")
    for pid, meta in man.items():
        chk = check_file(out_dir / meta["file"], meta, takes[meta["take"]], gain)
        meta["first_onset_beats"] = chk.pop("first_onset_beats", None)
        meta["check"] = chk
        o = chk["onsets"]
        worst = max(worst, abs(o.get("median_ms", 0.0)))
        print("   %-8s off %+5.2f len %5.2f  peak %6.2f rms %6.2f  first onset %+.3f  onsets %2d/%2d med %+5.2f "
              "p90 %5.2f max %5.2f  clip %d" % (
                  pid, meta["offset_beats"], meta["length_beats"], meta["peak_dbfs"], meta["rms_dbfs"],
                  meta["first_onset_beats"] if meta["first_onset_beats"] is not None else float("nan"),
                  o.get("n", 0), chk["onsets_ref"], o.get("median_ms", float("nan")),
                  o.get("p90_abs_ms", float("nan")), o.get("max_abs_ms", float("nan")), chk["clipped_samples"]))
    rec = recommend(takes_q, man)
    doc = dict(man)
    doc["_meta"] = dict(
        script="vox_prep.py", written=datetime.datetime.now().isoformat(timespec="seconds"),
        key_shift=key_shift, bpm=DST_BPM, source_bpm=SRC_BPM, stretch_factor=round(RATIO, 6), sample_rate=SR,
        subtype="PCM_24", common_gain_db=round(float(db(gain)), 3), pedalboard=next(iter(takes.values())).pb_version,
        source=["VOX REF.flac", "VOX COUP.flac (last beat of c1)"],
        position="clip position in beats = (bar - 1) * 4 + shift_beats + offset_beats; files are at 155 BPM, unwarped",
        fields="offset_beats: file start from the bar line of the phrase's nominal bar (full: chorus bar 1; "
               "others: the line's own bar). audio_start_beats / audio_end_beats: first and last sounding sample, "
               "same origin. first_onset_beats: first measured onset, same origin. rms over the sounding part.",
        mapping=mapping, c1_last_beat=takes["c1"].repair,
        worst_file_median_onset_error_ms=round(worst, 2))
    doc["_takes"] = takes_q
    doc["_recommend"] = rec
    text = json.dumps(doc, indent=1, ensure_ascii=True) + "\n"
    (out_dir / "vox_manifest.json").write_text(text)
    print("6. recommend:", json.dumps({k: v for k, v in rec.items() if k != "how"}))
    print("written: %d files + vox_manifest.json in %s" % (len(audio), out_dir))


if __name__ == "__main__":
    main()
