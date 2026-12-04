#!/usr/bin/env python3
"""Measure a recording of the Rave Edit against the profile of the reference track (track B)
and print a correction table.

    uv run --with numpy --with soundfile --with scipy --with pyloudnorm \
        python analyze.py RECORDING.wav [--json out.json] [--bpm 155] [--layout spec|ref|old-edit|FILE.json]
                                        [--offset SECONDS] [--first-kick-bar N] [--targets ref_targets.json]

The reference numbers come from ref_targets.json next to this script (derived from ref_profile.json with
--make-targets); the reference audio is not needed. Only numbers and text are written.

Definitions are those of the reference profile, so the numbers are comparable:
  levels          dBFS RMS, mean of left and right power; each bar is measured from 20 ms before its downbeat
  band levels     FFT of the bar (8 ms raised-cosine fades), power summed per band, relative to the full band
  side/mid        10*log10(power of (L-R)/2 over power of (L+R)/2)
  loudness        ITU-R BS.1770 K-weighting; short-term = 3 s windows every 0.1 s lying wholly inside the bars
  pump            10 ms centred RMS envelope of the zero-phase 150 Hz-2 kHz band, power-averaged over the beats that
                  carry a kick on them and on both neighbours; 0 ms = grid beat
  kick            coherent average of the beats of the kick-only bars; pitch from zero crossings of its 30-400 Hz band
  grid            bar 1 = click of the first kick minus (first kick bar - 1) bars at the given tempo
Differences are always measured minus reference. The file is analysed at 44.1 kHz (resampled when needed);
peaks are read at the file's own rate.
"""
import argparse
import json
import math
import os
import sys
from fractions import Fraction
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")

import numpy as np
import scipy.signal as sg
import soundfile as sf

SR = 44100
HERE = Path(__file__).resolve().parent
BANDS = [(20, 60), (60, 120), (120, 250), (250, 500), (500, 1000),
         (1000, 2000), (2000, 4000), (4000, 8000), (8000, 16000)]
BAND_NAMES = ['20-60', '60-120', '120-250', '250-500', '500-1k', '1-2k', '2-4k', '4-8k', '8-16k']
NOTE_NAMES = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B']
PRE = 0.020        # bar window starts 20 ms before the downbeat
TAPER = 0.008
NFFT = 1 << 17
PUMP_SMOOTH = 0.010

# --------------------------------------------------------------------------------------------------------------
# Layouts: what is where in the recording. "spec" = SPEC.md section 3 (the new edit).
# types: bars measured for each reference section type (core bars, kick-out bars left out).
# sections: (name, first bar, last bar, chord grid, reference section it is compared with).
# --------------------------------------------------------------------------------------------------------------
SPEC_SECTIONS = [
    ("INTRO", 1, 8, "R"), ("KICK", 9, 16, "R"), ("HATS", 17, 24, "R"),
    ("GROOVE A", 25, 40, "R"), ("GROOVE B", 41, 56, "R"),
    ("BREAK 1", 57, 64, "R"), ("BUILD 1", 65, 72, "R"),
    ("DROP 1A", 73, 80, "R"), ("DROP 1B", 81, 88, "R"), ("DROP 1C", 89, 104, "R"),
    ("THEME", 105, 112, "C"), ("PEAK 1", 113, 120, "C"),
    ("BREAKDOWN", 121, 128, "C"), ("BREAKDOWN THEME", 129, 136, "C"),
    ("BUILD 2", 137, 145, "R"),
    ("DROP 2A", 146, 161, "R"), ("PEAK 2", 162, 177, "C"),
    ("PEAK 3A", 178, 185, "C"), ("PEAK 3B", 186, 193, "R"),
    ("OUTRO A", 194, 209, "R"), ("OUTRO B", 210, 217, "R"),
]
REF_TYPE_BARS = {
    'full_drop': [(113, 119), (162, 176)], 'drop_riff': [(178, 192)], 'groove_no_lead': [(25, 39), (194, 208)],
    'groove_with_riff': [(41, 55)], 'drop_hats_low': [(73, 80), (146, 160)],
    'breakdown': [(122, 136)], 'breakdown_quiet': [(122, 128)], 'breakdown_theme': [(129, 136)],
    'build_up': [(137, 145)], 'kick_only': [(9, 16)],
}
LAYOUTS = {
    'spec': {
        'description': 'new edit, SPEC.md section 3',
        'bpm': 155.0, 'n_bars': 217, 'first_kick_bar': 9,
        'sections': [(n, a, b, g, None) for n, a, b, g in SPEC_SECTIONS],     # reference section found by name
        'kick_out_bars': [24, 40, 56, 72, 88, 104, 120, 145, 161, 177, 193, 209],
        'no_kick': [(1, 8), (57, 72), (121, 145)],
        'no_bass': [(1, 24), (57, 64), (121, 140), (145, 145)],
        'types': REF_TYPE_BARS,
        'grids': {'R': [['Eb'], ['Gb'], ['Ab'], ['Db']], 'C': [['Eb', 'Ab'], ['Db', 'D']]},
    },
    'ref': {
        'description': 'the reference track itself (self-test of this script against its targets)',
        'bpm': 155.0, 'n_bars': 217, 'first_kick_bar': 9,
        'sections': [(n, a, b, 'F', None) for n, a, b, g in SPEC_SECTIONS],
        'kick_out_bars': [24, 40, 56, 72, 88, 104, 120, 145, 161, 177, 193, 209, 217],
        'no_kick': [(1, 8), (57, 72), (121, 145)],
        'no_bass': [(1, 24), (57, 64), (72, 72), (121, 145), (161, 161)],
        'types': REF_TYPE_BARS,
        # 4-bar loop F - Ab - Db - Eb counted from bar 25; "anchor" = bar on which the loop starts
        'grids': {'F': [['F'], ['Ab'], ['Db'], ['Eb']]}, 'grid_anchor_bar': {'F': 25},
    },
    'old-edit': {
        'description': 'the rejected first version (145 BPM, 256 bars), for testing',
        'bpm': 145.0, 'n_bars': 256, 'first_kick_bar': 1,
        'sections': [("Intro", 1, 32, None, 'Kick in'), ("Smoke", 33, 64, None, 'Groove A (bass)'),
                     ("Chant I", 65, 80, None, 'Groove B (riff)'), ("Procession", 81, 96, None, 'Groove A (bass)'),
                     ("Chant II", 97, 112, None, 'Groove B (riff)'), ("Fire", 113, 144, None, 'Peak 1'),
                     ("Clairiere", 145, 160, None, 'Main breakdown B (theme)'),
                     ("Pont Rise", 161, 176, None, 'Build 2 (theme + top end)'), ("Rois", 177, 208, None, 'Peak 2'),
                     ("Embers", 209, 224, None, 'Outro A'), ("Outro", 225, 240, None, 'Outro A'),
                     ("Drums", 241, 256, None, 'Outro B')],
        'kick_out_bars': [], 'no_kick': [(145, 160)], 'no_bass': None,
        'types': {'full_drop': [(177, 208)], 'drop_riff': [(113, 144)], 'groove_no_lead': [(33, 64), (81, 96)],
                  'breakdown': [(145, 160)], 'build_up': [(161, 176)], 'kick_only': [(1, 8)]},
        'grids': None,
    },
}
TYPE_LABELS = {'full_drop': 'full drop', 'groove_no_lead': 'groove', 'breakdown': 'main breakdown', 'build_up': 'build',
               'drop_riff': 'riff drop', 'groove_with_riff': 'groove with riff', 'drop_hats_low': 'drop, hats low',
               'breakdown_quiet': 'breakdown, quiet part', 'breakdown_theme': 'breakdown, theme part',
               'kick_only': 'kick only'}
MAIN_TYPES = ['full_drop', 'groove_no_lead', 'breakdown', 'build_up']
PUMP_TYPES = ['full_drop', 'groove_no_lead', 'drop_riff']

# --------------------------------------------------------------------------------------------------------------
# helpers (same as the profile code)
# --------------------------------------------------------------------------------------------------------------


def db10(p, floor=1e-12):
    return 10.0 * np.log10(np.maximum(p, floor))


def bandpass_zero(x, lo, hi, sr=SR, order=4):
    sos = sg.butter(order, [lo, hi], btype='band', fs=sr, output='sos')
    return sg.sosfiltfilt(sos, x, axis=0)


def highpass_zero(x, f, sr=SR, order=4):
    sos = sg.butter(order, f, btype='high', fs=sr, output='sos')
    return sg.sosfiltfilt(sos, x, axis=0)


def lowpass_zero(x, f, sr=SR, order=4):
    sos = sg.butter(order, f, btype='low', fs=sr, output='sos')
    return sg.sosfiltfilt(sos, x, axis=0)


def smooth_power(p, win_s, sr=SR):
    """Centred moving average of a power signal (zero delay)."""
    n = max(1, int(round(win_s * sr)))
    if n % 2 == 0:
        n += 1
    c = np.cumsum(np.concatenate([[0.0], p.astype(np.float64)]))
    out = (c[n:] - c[:-n]) / n
    pad = n // 2
    return np.concatenate([np.full(pad, out[0]), out, np.full(pad, out[-1])])


def k_weight(x, sr=SR):
    """ITU-R BS.1770 K-weighting (coefficients of pyloudnorm)."""
    import pyloudnorm as pyln
    m = pyln.Meter(sr)
    y = x.astype(np.float64)
    for f in m._filters.values():
        y = f.passband_gain * sg.lfilter(f.b, f.a, y, axis=0)
    return y


def seg(x, a, b):
    """x[a:b] with zero padding outside the file."""
    n = len(x)
    if a >= 0 and b <= n:
        return x[a:b]
    out = np.zeros((b - a,) + x.shape[1:], dtype=x.dtype)
    aa, bb = max(a, 0), min(b, n)
    if bb > aa:
        out[aa - a: bb - a] = x[aa:bb]
    return out


def bars_of(ranges):
    return np.concatenate([np.arange(a - 1, b) for a, b in ranges])


def in_ranges(bar, ranges):
    return any(a <= bar <= b for a, b in (ranges or []))


def sm(ps, pm):
    return float(max(db10(ps / max(pm, 1e-30)), -99.0)) if pm > 0 else -99.0


def note_name(pc):
    return NOTE_NAMES[int(pc) % 12]


def pc_of(name):
    alias = {'C#': 'Db', 'D#': 'Eb', 'F#': 'Gb', 'G#': 'Ab', 'A#': 'Bb'}
    return NOTE_NAMES.index(alias.get(name, name))

# --------------------------------------------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------------------------------------------


def true_peak(x, sr, os_=4, chunk=1 << 20, ov=4096):
    """Max inter-sample peak with 4x polyphase oversampling, chunked."""
    tp = 0.0
    n = len(x)
    for ch in range(x.shape[1]):
        for a in range(0, n, chunk):
            aa = max(0, a - ov); bb = min(n, a + chunk + ov)
            y = sg.resample_poly(x[aa:bb, ch].astype(np.float64), os_, 1)
            y = y[(a - aa) * os_: (a - aa) * os_ + min(chunk, n - a) * os_]
            tp = max(tp, float(np.abs(y).max()))
    return 20 * math.log10(max(tp, 1e-9))


def load(path):
    """Returns (x at 44.1 kHz float32 stereo, info). Peaks are measured at the file's own rate."""
    x, sr = sf.read(str(path), dtype='float32', always_2d=True)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    x = x[:, :2]
    info = {'file': str(path), 'sample_rate': int(sr), 'duration_s': len(x) / sr,
            'true_peak_dbtp': true_peak(x, sr),
            'sample_peak_dbfs': 20 * math.log10(max(float(np.abs(x).max()), 1e-9))}
    if sr != SR:
        fr = Fraction(SR, int(sr))
        x = sg.resample_poly(x, fr.numerator, fr.denominator, axis=0).astype(np.float32)
        info['resampled_to'] = SR
    return x, info

# --------------------------------------------------------------------------------------------------------------
# loudness
# --------------------------------------------------------------------------------------------------------------


def short_term_series(kp, win=3.0, hop=0.1):
    """kp = K-weighted L+R power. Returns window start times and LUFS."""
    c = np.cumsum(np.concatenate([[0.0], kp]))
    n = int(round(win * SR)); h = int(round(hop * SR))
    starts = np.arange(0, len(kp) - n + 1, h)
    ms = (c[starts + n] - c[starts]) / n
    return starts / SR, -0.691 + db10(ms)


def lra(st):
    """EBU Tech 3342 loudness range from short-term values."""
    v = st[st > -70.0]
    if len(v) == 0:
        return float('nan'), float('nan'), float('nan')
    mean_abs = db10(np.mean(10 ** (v / 10)))
    v = v[v > mean_abs - 20.0]
    lo, hi = np.percentile(v, 10), np.percentile(v, 95)
    return float(hi - lo), float(lo), float(hi)


def global_stats(x, kp, info):
    import pyloudnorm as pyln
    I = float(pyln.Meter(SR).integrated_loudness(x.astype(np.float64)))
    t, st = short_term_series(kp)
    _, mom = short_term_series(kp, 0.4, 0.1)
    L, lo, hi = lra(st)
    tp = info['true_peak_dbtp']; sp = info['sample_peak_dbfs']
    rms = float(db10(float(np.mean(x.astype(np.float64) ** 2))))
    return {'integrated_lufs': I, 'loudness_range_lu': L, 'lra_low_lufs': lo, 'lra_high_lufs': hi,
            'true_peak_dbtp': tp, 'sample_peak_dbfs': sp, 'plr_db': tp - I,
            'max_short_term_lufs': float(st.max()), 'max_momentary_lufs': float(mom.max()),
            'rms_dbfs': rms, 'crest_db_whole_file': sp - rms}, (t, st)

# --------------------------------------------------------------------------------------------------------------
# grid: bar 1 from the first kick and the tempo
# --------------------------------------------------------------------------------------------------------------


def low_onsets(mono, sr=SR):
    """40-110 Hz onset function (4410 Hz rate) and its picked peaks."""
    D = 10
    lo = sg.resample_poly(mono, 1, D)
    sr2 = sr // D
    band = bandpass_zero(lo, 40, 110, sr=sr2, order=4)
    env = np.sqrt(smooth_power(band ** 2, 0.012, sr=sr2))
    lag = int(0.008 * sr2)
    d = np.zeros_like(env)
    d[lag:] = env[lag:] - env[:-lag]
    d = np.maximum(d, 0)
    thr = 0.25 * np.percentile(d, 99.5)
    pk, _ = sg.find_peaks(d, height=thr, distance=int(0.12 * sr2))
    return d, pk / sr2, d[pk], sr2, thr


def progressive_fit(t, T_guess):
    """Assign beat indices onset by onset, refitting the period as the fit window grows."""
    T = T_guess; t0 = t[0]
    idx = [0]; ts = [t[0]]
    for k in range(1, len(t)):
        n = int(round((t[k] - t0) / T))
        if n > idx[-1] and abs(t[k] - (t0 + n * T)) < 0.03:
            idx.append(n); ts.append(t[k])
            if len(idx) >= 16 and len(idx) % 8 == 0:
                A = np.vstack([np.array(idx), np.ones(len(idx))]).T
                (T, t0), *_ = np.linalg.lstsq(A, np.array(ts), rcond=None)
    return np.array(idx), np.array(ts)


def linfit(idx, ts):
    A = np.vstack([idx, np.ones(len(idx))]).T
    (T, t0), *_ = np.linalg.lstsq(A, ts, rcond=None)
    r = ts - (t0 + idx * T)
    return float(T), float(t0), r


def detect_grid(mono, ton, bpm, first_kick_bar, run=8):
    """First kick = first low-band onset followed by `run`-1 more, one beat apart. Its click is timed with a
    matched filter (as in the reference profile). Bar 1 = that click minus (first_kick_bar - 1) bars."""
    T = 60.0 / bpm
    dur = len(mono) / SR
    first = None
    for i, t0 in enumerate(ton):
        ok = True
        for k in range(1, run):
            tg = t0 + k * T
            j = int(np.searchsorted(ton, tg))
            near = min(abs(ton[j - 1] - tg) if j > 0 else 9.0, abs(ton[j] - tg) if j < len(ton) else 9.0)
            if near > 0.020:
                ok = False; break
        if ok:
            first = i; break
    res = {'bpm_given': bpm}
    if len(ton) > 8:
        ioi = np.diff(ton)
        h, e = np.histogram(ioi, bins=np.arange(0.2, 1.0, 0.002))
        i = int(np.argmax(h))
        sel = ioi[(ioi > e[i] - 0.01) & (ioi < e[i + 1] + 0.01)]
        if len(sel):
            res['bpm_from_onset_intervals'] = 60.0 / float(np.median(sel))
    if first is None:
        res['error'] = ('no run of %d kicks one beat apart at %.3f BPM (onset intervals suggest %.2f BPM): '
                        'check --bpm or give --offset' % (run, bpm, res.get('bpm_from_onset_intervals', float('nan'))))
        return res
    idx, ts = progressive_fit(ton[first:], T)
    Tc, t0c, rc = linfit(idx.astype(float), ts)
    res.update({'n_low_onsets': int(len(ton)), 'n_kicks_on_grid': int(len(idx)),
                'bpm_fit_low_band_onsets': 60.0 / Tc})
    # where the kick really starts: kick-averaged > 2 kHz power around the low-band onsets
    hp = highpass_zero(mono, 2000.0)
    pre = int(0.100 * SR); post = int(0.020 * SR)
    Pw = np.zeros(pre + post); nacc = 0
    for b in idx:
        s = int(round((t0c + b * Tc) * SR))
        if s - pre < 0 or s + post > len(hp):
            continue
        Pw += hp[s - pre: s + post] ** 2; nacc += 1
    del hp
    d = db10(Pw / max(nacc, 1))
    n2 = int(0.002 * SR)
    start = None
    for k in range(n2, len(d)):
        if d[k] >= np.median(d[k - n2:k]) + 6.0:
            start = k; break
    if start is None:
        start = pre; res['warning_click'] = 'no click found above 2 kHz: grid anchored on the low-band onset'
    res['low_band_onset_latency_ms'] = 1e3 * (pre - start) / SR
    t_k0 = (int(round(t0c * SR)) - (pre - start)) / SR
    # matched filter: template = first 25 ms of the mean of 16 kicks
    L = int(0.025 * SR); W = int(0.015 * SR)
    tm = np.zeros(L); nt = 0
    for b in idx[1:17]:
        s = int(round((t_k0 + b * T) * SR))
        if s < 0 or s + L > len(mono):
            continue
        tm += mono[s:s + L]; nt += 1
    tm -= tm.mean(); tn = tm / math.sqrt(max((tm ** 2).sum(), 1e-20))
    on = []; keep = []; cc = []
    for b in idx:
        s = int(round((t_k0 + b * T) * SR))
        if s - W < 0 or s + W + L > len(mono):
            continue
        sg_ = mono[s - W: s + W + L]
        num = np.correlate(sg_, tn, mode='valid')
        c2 = np.cumsum(np.concatenate([[0.0], sg_ ** 2])); c1 = np.cumsum(np.concatenate([[0.0], sg_]))
        en = (c2[L:] - c2[:-L]) - (c1[L:] - c1[:-L]) ** 2 / L
        ncc = num / np.sqrt(np.maximum(en, 1e-12))
        k = int(np.argmax(ncc)); dk = 0.0
        if 0 < k < len(ncc) - 1:
            y0, y1, y2 = ncc[k - 1], ncc[k], ncc[k + 1]
            den = y0 - 2 * y1 + y2
            dk = 0.5 * (y0 - y2) / den if den != 0 else 0.0
        on.append((s - W + k + dk) / SR); keep.append(b); cc.append(float(ncc[k]))
    on = np.array(on); keep = np.array(keep, dtype=float)
    Tm, t0m, rm = linfit(keep, on)
    dev = on - (t0m + keep * T)
    nb = (first_kick_bar - 1) * 4
    res.update({'bpm_fit_kick_clicks': 60.0 / Tm, 'first_kick_s': t0m, 'first_kick_bar': first_kick_bar,
                'first_downbeat_s': t0m - nb * T,
                'kick_click_dev_from_grid_ms': {'std': 1e3 * float(dev.std()), 'maxabs': 1e3 * float(np.abs(dev).max())},
                'template_ncc_median': float(np.median(cc)),
                'last_kick_s': float(on[-1]), 'audio_after_last_kick_s': dur - float(on[-1])})
    return res

# --------------------------------------------------------------------------------------------------------------
# per-bar features
# --------------------------------------------------------------------------------------------------------------


def bar_features(x, kp, bpm, t_db, n_bars):
    N = len(x)
    T = 60.0 / bpm
    L = x[:, 0].astype(np.float64); R = x[:, 1].astype(np.float64)
    M = 0.5 * (L + R); S = 0.5 * (L - R)
    starts = np.round((t_db + 4 * T * np.arange(n_bars + 1) - PRE) * SR).astype(np.int64)
    A, B = starts[:-1], starts[1:]
    o = {'bpm': bpm, 't_downbeat': t_db, 'n_bars': n_bars, 'bar_s': 4 * T}
    freqs = np.fft.rfftfreq(NFFT, 1 / SR)
    extra = {'lt120': (20, 120), 'gt250': (250, 20000), 'all': (0, 22050.1)}
    bandsM = np.zeros((n_bars, len(BANDS))); bandsS = np.zeros((n_bars, len(BANDS)))
    exM = {k: np.zeros(n_bars) for k in extra}; exS = {k: np.zeros(n_bars) for k in extra}
    rms_t = np.zeros(n_bars); peak = np.zeros(n_bars); lufs = np.zeros(n_bars)
    ntp = int(TAPER * SR)
    ramp = 0.5 - 0.5 * np.cos(np.pi * (np.arange(ntp) + 0.5) / ntp)
    bsel = [(freqs >= lo) & (freqs < hi) for lo, hi in BANDS]
    esel = {k: (freqs >= lo) & (freqs < hi) for k, (lo, hi) in extra.items()}
    for i in range(n_bars):
        a, b = int(A[i]), int(B[i])
        m = seg(M, a, b); s = seg(S, a, b); l = seg(L, a, b); r = seg(R, a, b)
        rms_t[i] = np.mean(0.5 * (l ** 2 + r ** 2))
        peak[i] = max(np.abs(l).max(), np.abs(r).max())
        lufs[i] = -0.691 + 10 * np.log10(max(np.mean(seg(kp, a, b)), 1e-12))
        w = np.ones(b - a); w[:ntp] = ramp; w[-ntp:] = ramp[::-1]
        sw = (w ** 2).sum()
        Xm = np.abs(np.fft.rfft(m * w, NFFT)) ** 2 * (2.0 / (NFFT * sw))
        Xs = np.abs(np.fft.rfft(s * w, NFFT)) ** 2 * (2.0 / (NFFT * sw))
        for j, k in enumerate(bsel):
            bandsM[i, j] = Xm[k].sum(); bandsS[i, j] = Xs[k].sum()
        for kname, k in esel.items():
            exM[kname][i] = Xm[k].sum(); exS[kname][i] = Xs[k].sum()
    o['rms_db'] = db10(rms_t); o['peak_db'] = 20 * np.log10(np.maximum(peak, 1e-9))
    o['crest_db'] = o['peak_db'] - o['rms_db']
    o['lufs'] = lufs
    o['bandM'] = bandsM; o['bandS'] = bandsS; o['exM'] = exM; o['exS'] = exS
    # hats: > 7 kHz stereo power envelope (5 ms)
    hpL = highpass_zero(L, 7000.0); hpR = highpass_zero(R, 7000.0)
    hp_p = smooth_power(0.5 * (hpL ** 2 + hpR ** 2), 0.005)
    del hpL, hpR
    hat_db = np.zeros(n_bars); hat_off = np.zeros(n_bars)
    w8 = T / 8
    for i in range(n_bars):
        hat_db[i] = db10(seg(hp_p, int(A[i]), int(B[i])).mean())
        on = []; off = []
        for q in range(4):
            tb = t_db + (4 * i + q) * T
            on.append(seg(hp_p, int((tb - w8) * SR), int((tb + w8) * SR)).mean())
            off.append(seg(hp_p, int((tb + T / 2 - w8) * SR), int((tb + T / 2 + w8) * SR)).mean())
        hat_off[i] = db10(np.mean(off)) - db10(np.mean(on))
    o['hat_db'] = hat_db; o['hat_offbeat_db'] = hat_off
    return o, M, S


def kick_per_bar(o, ton, hon):
    """A beat carries a kick when a 40-110 Hz onset lies within +-15 ms of (grid beat + band latency); the latency
    is the mode of the onset phases. kick bar = at least 3 of its 4 beats."""
    T = 60.0 / o['bpm']; t_db = o['t_downbeat']; n_bars = o['n_bars']
    ph = ((ton - t_db) / T) % 1.0
    hist, he = np.histogram(ph, bins=200, range=(0, 1), weights=hon)
    hs = np.convolve(np.concatenate([hist[-1:], hist, hist[:1]]), [0.25, 0.5, 0.25], mode='valid')
    m0 = float(he[np.argmax(hs)] + 0.0025)
    near = np.abs(((ph - m0 + 0.5) % 1.0) - 0.5) < 0.02
    mode = float((m0 + np.median(((ph[near] - m0 + 0.5) % 1.0) - 0.5)) % 1.0) if near.any() else m0
    lat = mode * T
    tol = 0.015
    hits = np.zeros(n_bars, int); kick_beats = []
    for i in range(n_bars):
        for q in range(4):
            tb = t_db + (4 * i + q) * T + lat
            if np.any(np.abs(ton - tb) < tol):
                hits[i] += 1; kick_beats.append(4 * i + q)
    o['kick_hits'] = hits; o['kick'] = hits >= 3
    o['kick_latency_lowband_ms'] = 1e3 * lat
    o['kick_beats'] = np.array(kick_beats, dtype=int)


def lufs_mean(l):
    return float(-0.691 + db10(np.mean(10 ** ((np.asarray(l) + 0.691) / 10))))


def profile(o, st, ranges):
    """Mix profile of a set of bars."""
    idx = bars_of(ranges)
    idx = idx[idx < o['n_bars']]
    PM = o['bandM'][idx].mean(axis=0); PS = o['bandS'][idx].mean(axis=0)
    full_m = o['exM']['all'][idx].mean(); full_s = o['exS']['all'][idx].mean(); full = full_m + full_s
    tot = PM + PS
    lt_s = o['exS']['lt120'][idx].mean(); lt_m = o['exM']['lt120'][idx].mean()
    res = {
        'bar_ranges': [list(r) for r in ranges], 'n_bars': int(len(idx)),
        'full_band_rms_dbfs': float(db10(full)),
        'band_balance_db_re_fullband': {n: float(db10(v / max(full, 1e-30))) for n, v in zip(BAND_NAMES, tot)},
        'side_mid_db_per_band': {n: sm(s, m) for n, s, m in zip(BAND_NAMES, PS, PM)},
        'side_mid_db_below_120': sm(lt_s, lt_m),
        'correlation_below_120': float((lt_m - lt_s) / max(lt_m + lt_s, 1e-30)),
        'side_mid_db_overall': sm(full_s, full_m),
        'side_mid_db_above_250': sm(o['exS']['gt250'][idx].mean(), o['exM']['gt250'][idx].mean()),
        'lufs_energy_mean': lufs_mean(o['lufs'][idx]),
        'lufs_bar_median': float(np.median(o['lufs'][idx])),
        'crest_db_bar_median': float(np.median(o['crest_db'][idx])),
        'peak_dbfs_max': float(o['peak_db'][idx].max()),
        'hat_db_gt7k': float(db10(np.mean(10 ** (o['hat_db'][idx] / 10)))),
        'hat_offbeat_minus_onbeat_db': float(np.mean(o['hat_offbeat_db'][idx])),
        'kick_bars': int(o['kick'][idx].sum()),
    }
    res['hat_db_gt7k_re_fullband'] = res['hat_db_gt7k'] - res['full_band_rms_dbfs']
    t, v = st
    vals = []
    for a, b in ranges:
        t0 = o['t_downbeat'] + (a - 1) * o['bar_s']; t1 = o['t_downbeat'] + b * o['bar_s']
        vals.append(v[(t >= t0) & (t + 3.0 <= t1)])
    vals = np.concatenate(vals) if vals else np.array([])
    res['short_term_lufs_median'] = float(np.median(vals)) if len(vals) else None
    res['short_term_lufs_max'] = float(vals.max()) if len(vals) else None
    return res

# --------------------------------------------------------------------------------------------------------------
# pump: beat-synchronous envelopes
# --------------------------------------------------------------------------------------------------------------


def band_powers(M, S, lo, hi):
    if lo is None:
        bm = lowpass_zero(M, hi); bs = lowpass_zero(S, hi)
    elif hi is None:
        bm = highpass_zero(M, lo); bs = highpass_zero(S, lo)
    else:
        bm = bandpass_zero(M, lo, hi); bs = bandpass_zero(S, lo, hi)
    pm = smooth_power(bm ** 2, PUMP_SMOOTH); del bm
    ps = smooth_power(bs ** 2, PUMP_SMOOTH); del bs
    return pm, ps


def beat_average(p, beats, bpm, t_db, pre=0.060, post_extra=0.020):
    """Power-average p over the given beat indices. t = 0 at the grid beat."""
    T = 60.0 / bpm
    npre = int(round(pre * SR)); npost = int(round((T + post_extra) * SR))
    acc = np.zeros(npre + npost); n = 0
    for b in beats:
        s = int(round((t_db + b * T) * SR))
        if s - npre < 0 or s + npost > len(p):
            continue
        acc += p[s - npre: s + npost]; n += 1
    t = (np.arange(npre + npost) - npre) / SR
    return t, acc / max(n, 1), n


def pump_metrics(t, p, T):
    """Depth and recovery of the dip that follows the kick (definitions of the reference profile).
    recovered = highest level between the dip and the next kick; dip = minimum between +20 ms and 60 % of the beat;
    depth = recovered - dip; floor = first time after the kick burst within 1 dB of the dip."""
    d = db10(p)
    sel = lambda a, b: (t >= a) & (t < b)
    pre = db10(p[sel(-0.030, -0.010)].mean())
    k0 = sel(-0.005, 0.040)
    t_kick_pk = t[k0][np.argmax(d[k0])]
    win = sel(0.020, 0.60 * T)
    i_min = np.where(win)[0][np.argmin(d[win])]
    dip = d[i_min]; t_dip = t[i_min]
    after = (t > t_dip) & (t < T - 0.010)
    i_ref = np.where(after)[0][np.argmax(d[after])]
    ref = d[i_ref]
    depth = ref - dip

    def t_cross(level):
        idx = np.where((t > t_dip) & (d >= level))[0]
        return float(t[idx[0]]) if len(idx) else float('nan')

    def t_cross_after(t0, level):
        idx = np.where((t >= t0) & (d >= level))[0]
        return float(t[idx[0]]) if len(idx) else float('nan')

    def t_last_below(t1, level):
        idx = np.where((t > t_dip) & (t < t1) & (d < level))[0]
        return float(t[idx[-1]]) if len(idx) else float(t_dip)

    t50 = t_cross(dip + 0.5 * depth)
    out = {'pre_kick_db': float(pre), 'dip_db': float(dip), 't_dip_ms': 1e3 * float(t_dip),
           'recovered_db': float(ref), 'depth_db': float(depth), 'depth_vs_pre_kick_db': float(pre - dip),
           't_recover_50pct_ms': 1e3 * t50,
           't_recover_90pct_ms': 1e3 * t_cross_after(t50, dip + 0.9 * depth)}
    idx = np.where((t > t_kick_pk) & (d <= dip + 1.0))[0]
    out['t_fall_to_floor_ms'] = 1e3 * float(t[idx[0]]) if len(idx) else float('nan')
    out['t_recover_10pct_ms'] = 1e3 * t_last_below(t50, dip + 0.1 * depth)
    out['rise_ms_10_to_90pct'] = out['t_recover_90pct_ms'] - out['t_recover_10pct_ms']
    for k in ['t_fall_to_floor_ms', 't_recover_10pct_ms', 't_recover_50pct_ms', 't_recover_90pct_ms']:
        out[k.replace('_ms', '_beats')] = out[k] / (1e3 * T)

    def lvl(a, b):
        return float(db10(p[sel(a, b)].mean()))
    out['slots_db'] = {'kick_0_40ms': lvl(0.0, 0.040), 's1_40ms_to_1/16': lvl(0.040, T / 4),
                       's2_1/16_to_1/8': lvl(T / 4, T / 2), 's3_1/8_to_3/16': lvl(T / 2, 3 * T / 4),
                       's4_3/16_to_next': lvl(3 * T / 4, T - 0.010)}
    out['second_half_db'] = lvl(T / 2, T - 0.010)
    out['second_half_minus_first_half_db'] = out['second_half_db'] - lvl(0.060, T / 2 - 0.010)
    return out


def curve_5ms(t, p):
    """The curve as stored in the reference profile: every 5 ms from -50 ms."""
    step = int(round(0.005 * SR)); i0 = int(np.argmin(np.abs(t + 0.050)))
    ii = np.arange(i0, len(t), step)
    return [round(1e3 * float(t[i]), 1) for i in ii], [round(float(db10(p[i])), 2) for i in ii]


def curve_on_beat_axis(t_ms, lev_db, beat_ms, second_half_db):
    """Level relative to the second half of the beat, on a beat-fraction axis (1/80 beat steps)."""
    f = np.arange(0.0, 0.975, 0.0125)
    return f, np.interp(f * beat_ms, np.asarray(t_ms, float), np.asarray(lev_db, float)) - second_half_db


def low_end_metrics(t_ms, lev_db, beat_ms):
    """Kick body against bass inside the beat, from the 20-120 Hz beat envelope (5 ms steps):
    kick = highest level between 20 ms and the off-beat 8th; bass = mean level from 0.60 to 0.95 beat."""
    t = np.asarray(t_ms, float); d = np.asarray(lev_db, float)
    k = (t >= 20.0) & (t < 0.5 * beat_ms)
    b = (t >= 0.60 * beat_ms) & (t < 0.95 * beat_ms)
    kick = float(d[k].max()); t_k = float(t[k][np.argmax(d[k])])
    bass = float(db10(np.mean(10 ** (d[b] / 10))))
    return {'kick_body_peak_db': kick, 't_kick_body_peak_ms': t_k, 'bass_level_db': bass,
            'bass_minus_kick_db': bass - kick}

# --------------------------------------------------------------------------------------------------------------
# kick profile
# --------------------------------------------------------------------------------------------------------------


def sweep_at(sweep, t_ms):
    c = [h for (ms, h) in sweep if ms >= t_ms]
    return float(c[0]) if c else float('nan')


def kick_profile(M, bpm, t_db, bar_a, bar_b):
    T = 60.0 / bpm
    n = int(round(T * SR)); pre = int(0.010 * SR)
    segs = []
    for b in range((bar_a - 1) * 4, bar_b * 4):
        s = int(round((t_db + b * T) * SR))
        if s - pre < 0 or s - pre + n > len(M):
            continue
        segs.append(M[s - pre: s - pre + n])
    segs = np.array(segs)
    avg = segs.mean(axis=0)
    coh = float((avg ** 2).sum() / max((segs ** 2).mean(axis=0).sum(), 1e-30))
    t = (np.arange(n) - pre) / SR
    nf = 1 << 18
    w = np.ones(n); k = int(0.005 * SR); r = 0.5 - 0.5 * np.cos(np.pi * (np.arange(k) + 0.5) / k); w[:k] = r; w[-k:] = r[::-1]
    X = np.abs(np.fft.rfft(avg * w, nf)) ** 2
    f = np.fft.rfftfreq(nf, 1 / SR)
    lowsel = (f >= 25) & (f <= 250)
    f_peak = float(f[lowsel][np.argmax(X[lowsel])])
    tot = max(X[(f >= 20) & (f < 20000)].sum(), 1e-30)

    def frac(lo, hi):
        return float(db10(X[(f >= lo) & (f < hi)].sum() / tot))
    lp = bandpass_zero(avg, 30, 400)
    zc = np.where((lp[:-1] < 0) & (lp[1:] >= 0))[0]
    zc_t = (zc + lp[zc] / (lp[zc] - lp[zc + 1])) / SR - pre / SR
    per = np.diff(zc_t); tm = 0.5 * (zc_t[1:] + zc_t[:-1]); fr = 1.0 / np.maximum(per, 1e-9)
    sweep = [(round(1e3 * float(a), 1), round(float(b_), 1)) for a, b_ in zip(tm, fr) if 0.0 <= a <= 0.30 and 20 < b_ < 500]
    e_low = db10(smooth_power(bandpass_zero(avg, 20, 120) ** 2, 0.010))
    ipk = int(np.argmax(e_low)); pk = float(e_low[ipk])

    def t_below(th):
        idx = np.where((np.arange(n) > ipk) & (e_low < pk - th))[0]
        return 1e3 * float(t[idx[0]]) if len(idx) else float('nan')
    out = {'bars_used': [bar_a, bar_b], 'n_beats': int(len(segs)), 'coherent_power_fraction': coh,
           'peak_sample_dbfs': float(20 * np.log10(max(np.abs(avg).max(), 1e-9))),
           'spectrum_peak_hz': f_peak,
           'share_20_60_db': frac(20, 60), 'share_60_120_db': frac(60, 120), 'share_120_250_db': frac(120, 250),
           'share_250_2k_db': frac(250, 2000), 'share_2k_up_db': frac(2000, 20000),
           'low_env_peak_db': pk, 't_low_env_peak_ms': 1e3 * float(t[ipk]),
           't_low_env_minus6_ms': t_below(6.0), 't_low_env_minus12_ms': t_below(12.0), 't_low_env_minus20_ms': t_below(20.0),
           'pitch_sweep_ms_hz': sweep}
    for ms in (100, 140, 190):
        out['pitch_hz_at_%d_ms' % ms] = sweep_at(sweep, ms)
    return out

# --------------------------------------------------------------------------------------------------------------
# bass roots
# --------------------------------------------------------------------------------------------------------------


def bass_roots(M, bpm, t_db, n_bars):
    """Root of the off-beat bass in each half bar. The mid signal is low-passed at 400 Hz; in each beat the part
    from 0.54 beat to 8 ms before the next beat is taken (kick body is over, two bass 16ths are in it).
    Root = pitch class whose partials 1 to 4 carry the most power, searched over one octave (B1 to Bb2) in
    10-cent steps. Level = RMS of the 55-330 Hz band in the same windows (dBFS)."""
    T = 60.0 / bpm
    D = 10; sr2 = SR // D
    lo = sg.resample_poly(M, 1, D)
    lo = bandpass_zero(lo, 55, 330, sr=sr2, order=4)
    nf = 1 << 15
    freqs = np.fft.rfftfreq(nf, 1 / sr2)
    midi = np.arange(34.5, 46.5, 0.1)                       # B1 - 50 cents ... Bb2 + 50 cents
    f0 = 440.0 * 2 ** ((midi - 69 + 12) / 12.0)             # Live octave naming: MIDI 60 = C3 -> Eb2 = MIDI 51 here
    hw = [1.0, 1.0, 0.7, 0.5]
    bins = [np.round(h * f0 / (sr2 / nf)).astype(int) for h in (1, 2, 3, 4)]
    n = int((T - 0.008 - 0.54 * T) * sr2)
    win = np.hanning(n)
    roots = np.full((n_bars, 2), -1, dtype=int); cents = np.zeros((n_bars, 2)); level = np.full((n_bars, 2), -120.0)
    for i in range(n_bars):
        for h in range(2):
            P = np.zeros(nf // 2 + 1); pw = 0.0; cnt = 0
            for q in (2 * h, 2 * h + 1):
                s = int(round((t_db + (4 * i + q + 0.54) * T) * sr2))
                if s < 0 or s + n > len(lo):
                    continue
                sgm = lo[s:s + n]
                pw += float(np.mean(sgm ** 2)); cnt += 1
                P += np.abs(np.fft.rfft(sgm * win, nf)) ** 2
            if cnt == 0:
                continue
            level[i, h] = float(db10(pw / cnt))
            score = sum(wt * P[b] for wt, b in zip(hw, bins))
            j = int(np.argmax(score))
            m = midi[j]
            roots[i, h] = int(round(m)) % 12
            cents[i, h] = 100.0 * (m - round(m))
    return roots, cents, level


def expected_roots(layout):
    """bar (1-based) -> [pitch class first half, second half] or None, from the chord grids of the layout."""
    exp = {}
    grids = layout.get('grids')
    if not grids:
        return exp
    anchor = layout.get('grid_anchor_bar') or {}
    for name, a, b, g, _ in layout['sections']:
        if g not in grids:
            continue
        loop = grids[g]
        a0 = anchor.get(g, a)
        for bar in range(a, b + 1):
            ch = loop[(bar - a0) % len(loop)]
            exp[bar] = [pc_of(ch[0]), pc_of(ch[-1])]
    return exp

# --------------------------------------------------------------------------------------------------------------
# comparison rows
# --------------------------------------------------------------------------------------------------------------


class Report:
    def __init__(self):
        self.rows = []

    def add(self, group, name, ref, meas, tol=None, unit='dB', kind='abs', fix=None, limit=None, note=''):
        """kind: 'abs' |meas-ref| <= tol; 'max' meas <= limit; 'min' meas >= limit; 'info' no mark.
        fix: (text when measured is too low, text when too high) with {n} for the size of the correction."""
        ok = None; diff = None
        if meas is not None and isinstance(meas, float) and math.isnan(meas):
            meas = None
        if ref is not None and meas is not None:
            diff = meas - ref
        if meas is None:
            ok = None if kind == 'info' else False
        elif kind == 'abs' and diff is not None and tol is not None:
            ok = abs(diff) <= tol
        elif kind == 'max' and limit is not None:
            ok = meas <= limit
        elif kind == 'min' and limit is not None:
            ok = meas >= limit
        err = None; action = None
        if ok is False and meas is not None:
            if kind == 'abs':
                err = diff; size = abs(diff) / tol
            elif kind == 'max':
                err = meas - limit; size = 1.0 + abs(err) / (tol or 1.0)
            else:
                err = meas - limit; size = 1.0 + abs(err) / (tol or 1.0)
            if fix:
                txt = fix[0] if err < 0 else fix[1]
                action = txt.format(n=fmt_num(abs(err), unit), u=unit)
            else:
                action = '%s: %s %s %s' % (name, 'raise by' if err < 0 else 'lower by', fmt_num(abs(err), unit), unit)
        elif ok is False:
            size = 99.0; action = '%s: could not be measured' % name
        else:
            size = 0.0
        row = {'group': group, 'name': name, 'ref': ref, 'measured': meas, 'diff': diff, 'tolerance': tol,
               'limit': limit, 'unit': unit, 'kind': kind, 'ok': ok, 'error_over_tolerance': round(size, 2),
               'action': action, 'note': note}
        self.rows.append(row)
        return row

    def flag(self, group, name, text, size=5.0):
        row = {'group': group, 'name': name, 'ref': None, 'measured': None, 'diff': None, 'tolerance': None,
               'limit': None, 'unit': '', 'kind': 'flag', 'ok': False, 'error_over_tolerance': size, 'action': text,
               'note': ''}
        self.rows.append(row)
        return row


def fmt_num(v, unit=''):
    if v is None:
        return 'n/a'
    if unit in ('ms',):
        return '%.0f' % v
    if unit in ('Hz',):
        return '%.1f' % v
    if unit in ('', 'corr'):
        return '%.3f' % v
    return '%.1f' % v


def mark(ok):
    return 'ok' if ok is True else ('FAIL' if ok is False else '-')


def table(headers, rows, align=None):
    cols = len(headers)
    w = [max(len(str(headers[c])), *(len(str(r[c])) for r in rows)) if rows else len(str(headers[c])) for c in range(cols)]
    align = align or ['l'] + ['r'] * (cols - 1)
    def line(r):
        return '  ' + '  '.join(str(r[c]).ljust(w[c]) if align[c] == 'l' else str(r[c]).rjust(w[c]) for c in range(cols)).rstrip()
    out = [line(headers), '  ' + '  '.join('-' * w[c] for c in range(cols))]
    out += [line(r) for r in rows]
    return '\n'.join(out)


def row_cells(r, signed=True):
    u = r['unit']
    d = r['diff']
    ds = 'n/a' if d is None else (('%+.0f' if u == 'ms' else ('%+.3f' if u in ('', 'corr') else '%+.1f')) % d)
    return [fmt_num(r['ref'], u), fmt_num(r['measured'], u), ds, mark(r['ok'])]

# --------------------------------------------------------------------------------------------------------------
# targets from ref_profile.json
# --------------------------------------------------------------------------------------------------------------

SPEC_TO_REF = {
    'INTRO': 'Intro pad', 'KICK': 'Kick in', 'HATS': 'Hats in', 'GROOVE A': 'Groove A (bass)',
    'GROOVE B': 'Groove B (riff)', 'BREAK 1': 'Break 1', 'BUILD 1': 'Build 1 (bass, no kick)',
    'DROP 1A': 'Drop 1a (hats out)', 'DROP 1B': 'Drop 1b (hats back)', 'DROP 1C': 'Drop 1c (brighter)',
    'THEME': 'Drop 1d (theme, hats out)', 'PEAK 1': 'Peak 1', 'BREAKDOWN': 'Main breakdown A (quiet)',
    'BREAKDOWN THEME': 'Main breakdown B (theme)', 'BUILD 2': 'Build 2 (theme + top end)',
    'DROP 2A': 'Drop 2a (hats low)', 'PEAK 2': 'Peak 2', 'PEAK 3A': 'Peak 3 (riff)', 'PEAK 3B': 'Peak 3 (riff)',
    'OUTRO A': 'Outro A', 'OUTRO B': 'Outro B',
}
TOLERANCES = {
    'integrated_lu': 0.5, 'loudness_range_lu': 1.0, 'plr_db': 1.0, 'true_peak_max_dbtp': -0.3,
    'section_lu': 1.0, 'band_db': 1.5, 'side_mid_db': 1.5, 'mono_below_120_side_mid_max_db': -20.0,
    'inactive_band_re_fullband_db': -30.0, 'pump_depth_db': 2.0, 'pump_timing_ms': 20.0, 'pump_shape_db': 2.0,
    'hat_accent_db': 2.0, 'kick_pitch_semitones': 1.5, 'kick_length_ms': 20.0, 'kick_share_db': 1.5,
    'bass_vs_kick_db': 2.0, 'breakdown_depth_lu': 1.0, 'crest_db': 1.5,
}


def make_targets(profile_path, out_path):
    p = json.load(open(profile_path))
    r3 = lambda v: None if v is None else round(float(v), 3)
    tg = {'meta': {'title': 'Reference targets for analyze.py, derived from ref_profile.json (track B)',
                   'source': p['meta']['title'], 'sample_rate': p['meta']['sample_rate'],
                   'bpm': p['tempo']['bpm'], 'beat_ms': 1e3 * p['tempo']['beat_s'], 'n_bars': p['grid']['n_bars'],
                   'first_downbeat_s': p['downbeat']['first_downbeat_s'], 'first_kick_bar': p['downbeat']['first_kick_bar'],
                   'difference_sign': 'measured minus reference'},
          'tolerances': TOLERANCES, 'spec_to_ref_section': SPEC_TO_REF}
    w = p['whole_file']
    tg['whole_file'] = {k: r3(w[k]) for k in ['integrated_lufs', 'loudness_range_lu', 'true_peak_dbtp', 'sample_peak_dbfs',
                                              'plr_db', 'max_short_term_lufs', 'rms_dbfs', 'crest_db_whole_file']}
    tg['sections'] = []
    for s in p['sections']:
        q = s['profile']; bs = s['beat_shape_150_2k']
        tg['sections'].append({'name': s['name'], 'type': s['type'], 'bars': [s['bar_start'], s['bar_end']], 'kick': s['kick'],
                               'short_term_lufs_median': r3(q['short_term_lufs']['median']),
                               'lufs_bar_median': r3(q['lufs_bar_median']),
                               'pump_second_half_minus_first_half_db': r3(bs['second_half_minus_first_half_db']),
                               'pump_depth_db': r3(bs['depth_db'])})
    # per-bar loudness (for layouts whose sections do not match a reference section by name)
    cols = p['bars']['columns']; il = cols.index('lufs')
    tg['lufs_per_bar'] = [round(float(r[il]), 2) for r in p['bars']['rows']]
    tg['types'] = {}
    for k, q in p['section_types'].items():
        lt = q['side_mid_db_below_120']; rr = 10 ** (lt / 10)
        tg['types'][k] = {
            'description': q['description'], 'bars': q['bar_ranges'],
            'short_term_lufs_median': r3(q['short_term_lufs']['median']), 'lufs_bar_median': r3(q['lufs_bar_median']),
            'full_band_rms_dbfs': r3(q['full_band_rms_dbfs']),
            'band_balance_db_re_fullband': {n: r3(v) for n, v in q['band_balance_db_re_fullband'].items()},
            'side_mid_db_per_band': {n: r3(v) for n, v in q['side_mid_db_per_band'].items()},
            'side_mid_db_below_120': r3(lt), 'correlation_below_120': round((1 - rr) / (1 + rr), 4),
            'side_mid_db_above_250': r3(q['side_mid_db_above_250']), 'side_mid_db_overall': r3(q['side_mid_db_overall']),
            'crest_db_bar_median': r3(q['crest_db_bar_median']),
            'hat_db_gt7k_re_fullband': r3(q['hat_db_gt7k'] - q['full_band_rms_dbfs']),
            'hat_offbeat_minus_onbeat_db': r3(q['hat_offbeat_minus_onbeat_db'])}
    beat_ms = 1e3 * p['tempo']['beat_s']
    tg['pump'] = {}
    for k, blk in p['pumping'].items():
        if 'metrics' not in blk['band_150-2000_total']:
            continue
        e = {'n_beats': blk['n_beats_averaged'], 'beats': blk['beats']}
        for sig in ('total', 'side'):
            c = blk['band_150-2000_' + sig]; m = c['metrics']
            sh = float(db10(np.mean([10 ** (m['slots_db']['s3_1/8_to_3/16'] / 10), 10 ** (m['slots_db']['s4_3/16_to_next'] / 10)])))
            e[sig] = {'metrics': {kk: r3(m[kk]) for kk in ['depth_db', 'depth_vs_pre_kick_db', 'second_half_minus_first_half_db',
                                                           't_fall_to_floor_ms', 't_recover_10pct_ms', 't_recover_50pct_ms',
                                                           't_recover_90pct_ms', 't_recover_50pct_beats', 't_recover_90pct_beats',
                                                           'rise_ms_10_to_90pct', 'dip_db', 'recovered_db']},
                      'slots_db': {kk: r3(v) for kk, v in m['slots_db'].items()},
                      'second_half_db_from_slots': r3(sh)}
            if sig == 'total':
                e[sig]['t_ms'] = c['t_ms']; e[sig]['level_db'] = c['level_db']
        lo = blk.get('band_20-120_total')
        if lo:
            e['low_20_120'] = dict(low_end_metrics(lo['t_ms'], lo['level_db'], beat_ms), t_ms=lo['t_ms'], level_db=lo['level_db'])
            e['low_20_120'] = {kk: (r3(v) if isinstance(v, float) else v) for kk, v in e['low_20_120'].items()}
        tg['pump'][k] = e
    kk = p['kick']
    sweep = [s for s in kk['pitch_sweep_ms_hz'] if s[0] <= 215]
    tg['kick'] = {k: r3(kk[k]) for k in ['spectrum_peak_hz', 'share_20_60_db', 'share_60_120_db', 'share_120_250_db',
                                         'share_250_2k_db', 'share_2k_up_db', 'low_env_peak_db', 't_low_env_peak_ms',
                                         't_low_env_minus6_ms', 't_low_env_minus12_ms', 't_low_env_minus20_ms',
                                         'coherent_power_fraction', 'peak_sample_dbfs']}
    tg['kick']['bars_used'] = kk['bars_used']
    tg['kick']['pitch_sweep_ms_hz'] = sweep
    for ms in (100, 140, 190):
        tg['kick']['pitch_hz_at_%d_ms' % ms] = sweep_at(kk['pitch_sweep_ms_hz'], ms)
    ec = p['energy_curve']
    tg['kick_layout'] = {'no_kick_runs': [[r['bar_start'], r['bar_end']] for r in ec['no_kick_runs']],
                         'kick_dropout_bars_after_kick': ec['kick_dropout_bars_after_kick'],
                         'bass_plays_in_dropout_bar': ec['bass_plays_in_dropout_bar']}
    t = p['section_types']
    tg['contrast'] = {
        'breakdown_minus_full_drop_lufs_bar_median': r3(t['breakdown']['lufs_bar_median'] - t['full_drop']['lufs_bar_median']),
        'breakdown_quiet_minus_full_drop_lufs_bar_median': r3(t['breakdown_quiet']['lufs_bar_median'] - t['full_drop']['lufs_bar_median']),
        'breakdown_minus_full_drop_short_term_median': r3(t['breakdown']['short_term_lufs']['median'] - t['full_drop']['short_term_lufs']['median']),
        'build_up_minus_full_drop_lufs_bar_median': r3(t['build_up']['lufs_bar_median'] - t['full_drop']['lufs_bar_median'])}
    tg['bass'] = {'roots_4_bar_loop': p['harmony_extra']['bass_roots_per_bar_4_bar_loop'],
                  'note': 'the reference is in F minor; the edit is checked against the chord grids of its own layout'}
    with open(out_path, 'w') as f:
        json.dump(tg, f, indent=1)
        f.write('\n')
    return tg

# --------------------------------------------------------------------------------------------------------------
# main analysis
# --------------------------------------------------------------------------------------------------------------


def ref_section_for(name, a, b, explicit, tg):
    """Reference section by name (alias table, then case-insensitive start of name), else by bar overlap."""
    by_name = {s['name']: s for s in tg['sections']}
    if explicit and explicit in by_name:
        return by_name[explicit], 'name'
    al = tg['spec_to_ref_section'].get(name)
    if al in by_name:
        return by_name[al], 'name'
    for s in tg['sections']:
        if s['name'].lower().startswith(name.lower()):
            return s, 'name'
    best = None; ov = 0
    for s in tg['sections']:
        o = min(b, s['bars'][1]) - max(a, s['bars'][0]) + 1
        if o > ov:
            best, ov = s, o
    return best, 'bars'


def analyze(path, tg, layout, bpm=None, offset=None, first_kick_bar=None, log=lambda s: None):
    tol = tg['tolerances']
    bpm = float(bpm or layout['bpm'])
    n_bars = int(layout['n_bars'])
    fkb = int(first_kick_bar or layout['first_kick_bar'])
    T = 60.0 / bpm
    x, info = load(path)
    log('loaded %.1f s at %d Hz' % (info['duration_s'], info['sample_rate']))
    mono = x.mean(axis=1).astype(np.float64)
    d_on, ton, hon, sr2, thr = low_onsets(mono)
    del d_on
    grid = detect_grid(mono, ton, bpm, fkb)
    del mono
    if offset is not None:
        grid['first_downbeat_detected_s'] = grid.get('first_downbeat_s')
        grid['first_downbeat_s'] = float(offset); grid['offset_given'] = True
    if 'first_downbeat_s' not in grid or grid['first_downbeat_s'] is None:
        raise SystemExit('grid: ' + grid.get('error', 'not found'))
    t_db = grid['first_downbeat_s']
    grid['offset_beats'] = t_db / T
    grid['end_of_last_bar_s'] = t_db + n_bars * 4 * T
    log('grid: bar 1 at %.4f s' % t_db)
    kw = k_weight(x)
    kp = (kw ** 2).sum(axis=1); del kw
    g, st = global_stats(x, kp, info)
    o, M, S = bar_features(x, kp, bpm, t_db, n_bars)
    del kp, x
    kick_per_bar(o, ton, hon)
    log('bars measured')
    R = Report()
    res = {'file': info, 'layout': {'name': layout.get('name'), 'description': layout.get('description'), 'bpm': bpm, 'n_bars': n_bars},
           'grid': grid, 'whole_file': g}
    wf = tg['whole_file']

    # ---- 1. loudness of the whole file
    R.add('loudness', 'Integrated loudness', wf['integrated_lufs'], g['integrated_lufs'], tol['integrated_lu'], 'LUFS',
          fix=('raise the whole mix by {n} LU (integrated loudness)', 'lower the whole mix by {n} LU (integrated loudness)'))
    R.add('loudness', 'Loudness range', wf['loudness_range_lu'], g['loudness_range_lu'], tol['loudness_range_lu'], 'LU',
          fix=('widen the loudness range by {n} LU (quieter breaks or louder drops)', 'narrow the loudness range by {n} LU'))
    R.add('loudness', 'True peak', wf['true_peak_dbtp'], g['true_peak_dbtp'], 0.5, 'dBTP', kind='max', limit=tol['true_peak_max_dbtp'],
          fix=('', 'lower the true peak by {n} dB (ceiling %.1f dBTP)' % tol['true_peak_max_dbtp']),
          note='judged against the ceiling of %.1f dBTP, not against the reference' % tol['true_peak_max_dbtp'])
    R.add('loudness', 'Peak to loudness ratio', wf['plr_db'], g['plr_db'], tol['plr_db'], 'dB',
          fix=('PLR {n} dB under the reference: less limiting', 'PLR {n} dB over the reference: more limiting or clipping, the mix is less dense'))
    R.add('loudness', 'Loudest short-term', wf['max_short_term_lufs'], g['max_short_term_lufs'], None, 'LUFS', kind='info')
    R.add('crest', 'Crest factor, whole file', wf['crest_db_whole_file'], g['crest_db_whole_file'], tol['crest_db'], 'dB',
          fix=('crest factor {n} dB under the reference (whole file)', 'crest factor {n} dB over the reference (whole file): denser mix or more limiting'))

    # ---- 2. section types
    types = {}
    for k, ranges in layout['types'].items():
        ranges = [tuple(r) for r in ranges]
        types[k] = profile(o, st, ranges)
    res['types'] = types
    drop_ref = tg['types']['full_drop']; drop = types.get('full_drop')
    drop_gap = (drop['short_term_lufs_median'] - drop_ref['short_term_lufs_median']) if drop and drop['short_term_lufs_median'] is not None else None
    res['drop_gap_lu'] = drop_gap

    # ---- 3. sections
    secs = []
    for name, a, b, gname, explicit in layout['sections']:
        q = profile(o, st, [(a, b)])
        rs, how = ref_section_for(name, a, b, explicit, tg)
        e = {'name': name, 'bars': [a, b], 'ref_section': rs['name'] if rs else None, 'matched_by': how,
             'short_term_lufs_median': q['short_term_lufs_median'], 'lufs_bar_median': q['lufs_bar_median'],
             'kick_bars': q['kick_bars'], 'n_bars': b - a + 1}
        row = R.add('sections', name, rs['short_term_lufs_median'] if rs else None, q['short_term_lufs_median'], tol['section_lu'], 'LU',
                    fix=('raise %s (bars %d-%d) by {n} LU' % (name, a, b), 'lower %s (bars %d-%d) by {n} LU' % (name, a, b)))
        e['row'] = row
        if rs and drop and q['short_term_lufs_median'] is not None:
            e['re_drop_lu'] = q['short_term_lufs_median'] - drop['short_term_lufs_median']
            e['ref_re_drop_lu'] = rs['short_term_lufs_median'] - drop_ref['short_term_lufs_median']
            if row['action'] and drop_gap is not None and abs(drop_gap) > 0.3:
                row['action'] += ' (%+.1f LU once the full drop is at the reference level)' % -(row['diff'] - drop_gap)
        secs.append(e)
    res['sections'] = secs

    # ---- 4. bands and stereo per type
    inact = tol['inactive_band_re_fullband_db']
    for k in MAIN_TYPES:
        if k not in types or k not in tg['types']:
            continue
        q = types[k]; r = tg['types'][k]; lab = TYPE_LABELS[k]
        for n in BAND_NAMES:
            rv = r['band_balance_db_re_fullband'][n]; mv = q['band_balance_db_re_fullband'][n]
            fx = ('raise %s Hz in the %s by {n} dB' % (n, lab), 'cut %s Hz in the %s by {n} dB' % (n, lab))
            if rv < inact:      # nothing there in the reference: only too much is an error
                R.add('bands:' + k, n, rv, mv, tol['band_db'], 'dB', kind='max', limit=max(rv + tol['band_db'], inact), fix=fx,
                      note='empty band in the reference')
            else:
                R.add('bands:' + k, n, rv, mv, tol['band_db'], 'dB', fix=fx)
        for n in BAND_NAMES:
            rv = r['side_mid_db_per_band'][n]; mv = q['side_mid_db_per_band'][n]
            fx = ('widen %s Hz in the %s by {n} dB (side/mid)' % (n, lab), 'narrow %s Hz in the %s by {n} dB (side/mid)' % (n, lab))
            if r['band_balance_db_re_fullband'][n] < inact:
                R.add('stereo:' + k, n, rv, mv, None, 'dB', kind='info', note='empty band in the reference')
            elif rv < -20.0:    # mono band: only too wide is an error
                R.add('stereo:' + k, n, rv, mv, tol['side_mid_db'], 'dB', kind='max', limit=max(rv + tol['side_mid_db'], -20.0), fix=fx)
            else:
                R.add('stereo:' + k, n, rv, mv, tol['side_mid_db'], 'dB', fix=fx)
        R.add('stereo:' + k, 'above 250 Hz', r['side_mid_db_above_250'], q['side_mid_db_above_250'], tol['side_mid_db'], 'dB',
              fix=('widen the %s above 250 Hz by {n} dB (side/mid)' % lab, 'narrow the %s above 250 Hz by {n} dB (side/mid)' % lab))
        R.add('stereo:' + k, 'whole band', r['side_mid_db_overall'], q['side_mid_db_overall'], None, 'dB', kind='info')
        low_active = (r['band_balance_db_re_fullband']['60-120'] >= inact)
        lim = tol['mono_below_120_side_mid_max_db']
        R.add('stereo:' + k, 'below 120 Hz', r['side_mid_db_below_120'], q['side_mid_db_below_120'], 3.0, 'dB',
              kind='max' if low_active else 'info', limit=lim,
              fix=('', 'make the %s mono below 120 Hz: side is {n} dB over the limit of %.0f dB under mid' % (lab, -lim)))
        clim = (1 - 10 ** (lim / 10)) / (1 + 10 ** (lim / 10))
        R.add('stereo:' + k, 'correlation below 120 Hz', r['correlation_below_120'], q['correlation_below_120'], 0.01, 'corr',
              kind='min' if low_active else 'info', limit=round(clim, 3),
              fix=('correlation below 120 Hz in the %s is {n} under the limit of %.2f: mono the low end' % (lab, clim), ''))
        R.add('crest', 'Crest factor per bar, ' + lab, r['crest_db_bar_median'], q['crest_db_bar_median'], tol['crest_db'], 'dB',
              fix=('crest factor of the %s {n} dB under the reference: less limiting or more transient' % lab,
                   'crest factor of the %s {n} dB over the reference: denser mix or more limiting' % lab))

    # ---- 5. hats
    for k in ['full_drop', 'groove_no_lead', 'drop_riff']:
        if k not in types or k not in tg['types']:
            continue
        q = types[k]; r = tg['types'][k]; lab = TYPE_LABELS[k]
        R.add('hats', 'Off-beat minus on-beat above 7 kHz, ' + lab, r['hat_offbeat_minus_onbeat_db'], q['hat_offbeat_minus_onbeat_db'],
              tol['hat_accent_db'], 'dB',
              fix=('raise the off-beat hat accent in the %s by {n} dB (open hat up, or less top end on the beat)' % lab,
                   'lower the off-beat hat accent in the %s by {n} dB' % lab))
        R.add('hats', 'Level above 7 kHz re full band, ' + lab, r['hat_db_gt7k_re_fullband'], q['hat_db_gt7k_re_fullband'],
              tol['band_db'], 'dB',
              fix=('raise the hats (above 7 kHz) in the %s by {n} dB' % lab, 'lower the hats (above 7 kHz) in the %s by {n} dB' % lab))

    # ---- 6. pump
    kb = set(o['kick_beats'].tolist())
    def kick_beats_of(ranges):
        beats = [b for (a, c) in ranges for b in range((a - 1) * 4, min(c, n_bars) * 4)]
        return [b for b in beats if b in kb and (b - 1) in kb and (b + 1) in kb]
    pm, ps = band_powers(M, S, 150, 2000)
    ptot = pm + ps
    pump = {}
    for k in PUMP_TYPES:
        if k not in layout['types'] or k not in tg['pump']:
            continue
        beats = kick_beats_of([tuple(r) for r in layout['types'][k]])
        if len(beats) < 4:
            pump[k] = {'n_beats': len(beats), 'error': 'not enough beats with a kick'}
            R.flag('pump:' + k, 'pump', 'pump in the %s: fewer than 4 beats with a kick on them and both neighbours' % TYPE_LABELS[k])
            continue
        t, c, n = beat_average(ptot, beats, bpm, t_db)
        m = pump_metrics(t, c, T)
        _, cs, _ = beat_average(ps, beats, bpm, t_db)
        mside = pump_metrics(t, cs, T)
        tm, lv = curve_5ms(t, c)
        pump[k] = {'n_beats': n, 'metrics': m, 'side_metrics': {kk: mside[kk] for kk in ['depth_db', 'second_half_minus_first_half_db', 't_recover_50pct_beats']},
                   't_ms': tm, 'level_db': lv}
    # per-section beat shape (all beats of the section)
    for e in secs:
        a, b = e['bars']
        beats = list(range((a - 1) * 4, b * 4))
        t, c, n = beat_average(ptot, beats, bpm, t_db)
        if n >= 4:
            m = pump_metrics(t, c, T)
            e['pump_second_half_minus_first_half_db'] = m['second_half_minus_first_half_db']; e['pump_depth_db'] = m['depth_db']
            e['pump_t_recover_50pct_beats'] = m['t_recover_50pct_beats']
    del pm, ps, ptot
    ref_beat_ms = tg['meta']['beat_ms']; beat_ms = 1e3 * T
    for k, pk in pump.items():
        if 'metrics' not in pk:
            continue
        r = tg['pump'][k]['total']; rm = r['metrics']; m = pk['metrics']; lab = TYPE_LABELS[k]; grp = 'pump:' + k
        R.add(grp, 'Depth (level regained minus lowest point)', rm['depth_db'], m['depth_db'], tol['pump_depth_db'], 'dB',
              fix=('deepen the pump of the mid layers in the %s by {n} dB' % lab, 'reduce the pump of the mid layers in the %s by {n} dB' % lab))
        R.add(grp, 'Second half of the beat minus first half', rm['second_half_minus_first_half_db'], m['second_half_minus_first_half_db'],
              tol['pump_depth_db'], 'dB',
              fix=('first half of the beat is {n} dB too loud against the second half in the %s (150 Hz-2 kHz): duck harder and hold until the off-beat' % lab,
                   'first half of the beat is {n} dB too quiet against the second half in the %s (150 Hz-2 kHz)' % lab))
        R.add(grp, 'Floor reached, within 1 dB', rm['t_fall_to_floor_ms'], m['t_fall_to_floor_ms'], tol['pump_timing_ms'], 'ms',
              fix=('pump floor in the %s is reached {n} ms earlier than in the reference' % lab,
                   'pump floor in the %s is reached {n} ms late: shorten the duck attack' % lab))
        for key, nm in (('t_recover_50pct', 'Recovered 50 %'), ('t_recover_90pct', 'Recovered 90 %')):
            R.add(grp, nm + ' (ref = %.2f beat)' % rm[key + '_beats'], rm[key + '_beats'] * beat_ms, m[key + '_ms'], tol['pump_timing_ms'], 'ms',
                  fix=('pump recovery in the %s comes {n} ms early (%s): hold the duck until the off-beat 8th at %.0f ms' % (lab, nm.lower(), beat_ms / 2),
                       'pump recovery in the %s comes {n} ms late (%s): release at the off-beat 8th at %.0f ms' % (lab, nm.lower(), beat_ms / 2)))
        R.add(grp, 'Rise 10 to 90 %', rm['rise_ms_10_to_90pct'], m['rise_ms_10_to_90pct'], tol['pump_timing_ms'], 'ms', kind='max',
              limit=rm['rise_ms_10_to_90pct'] + tol['pump_timing_ms'],
              fix=('', 'pump in the %s is a ramp, not a square: rise 10-90 %% lasts {n} ms too long (reference %.0f ms): gate the layers on the off-beat 8th instead of a slow release' % (lab, rm['rise_ms_10_to_90pct'])))
        # shape: slots relative to the second half of the beat
        sh_r = r['second_half_db_from_slots']
        s3 = m['slots_db']['s3_1/8_to_3/16']; s4 = m['slots_db']['s4_3/16_to_next']
        sh_m = float(db10(np.mean([10 ** (s3 / 10), 10 ** (s4 / 10)])))
        names = {'kick_0_40ms': 'first 40 ms (kick burst)', 's1_40ms_to_1/16': '1st 16th (from 40 ms)', 's2_1/16_to_1/8': '2nd 16th',
                 's3_1/8_to_3/16': '3rd 16th', 's4_3/16_to_next': '4th 16th'}
        for sk, sn in names.items():
            rv = r['slots_db'][sk] - sh_r; mv = m['slots_db'][sk] - sh_m
            R.add(grp + ':shape', sn, rv, mv, tol['pump_shape_db'], 'dB', kind='info' if sk == 'kick_0_40ms' else 'abs',
                  fix=('%s of the beat is {n} dB too low against the second half in the %s (150 Hz-2 kHz)' % (sn, lab),
                       '%s of the beat is {n} dB too high against the second half in the %s (150 Hz-2 kHz): the floor must hold there' % (sn, lab)))
        f, cr = curve_on_beat_axis(r['t_ms'], r['level_db'], ref_beat_ms, sh_r)
        _, cm = curve_on_beat_axis(pk['t_ms'], pk['level_db'], beat_ms, sh_m)
        w = f >= 0.12
        dd = cm[w] - cr[w]
        pk['shape_rms_db'] = float(np.sqrt(np.mean(dd ** 2)))
        iw = int(np.argmax(np.abs(dd)))
        pk['shape_worst'] = {'beat_fraction': float(f[w][iw]), 'diff_db': float(dd[iw])}
        pk['shape'] = 'square' if m['rise_ms_10_to_90pct'] <= 40 else ('ramp' if m['rise_ms_10_to_90pct'] > 60 else 'soft')
        pk['ref_shape'] = 'square' if rm['rise_ms_10_to_90pct'] <= 40 else ('ramp' if rm['rise_ms_10_to_90pct'] > 60 else 'soft')
        pk['curve_16ths'] = {'beat_fraction': [round(float(v), 4) for v in f], 'ref_db_re_second_half': [round(float(v), 2) for v in cr],
                             'measured_db_re_second_half': [round(float(v), 2) for v in cm]}
        R.add(grp, 'Curve against the reference curve, RMS (0.12-0.96 beat)', 0.0, pk['shape_rms_db'], tol['pump_shape_db'], 'dB', kind='max',
              limit=tol['pump_shape_db'],
              fix=('', 'pump curve in the %s is {n} dB (RMS) further from the reference curve than allowed; worst at %.2f beat (%+.1f dB)' % (lab, pk['shape_worst']['beat_fraction'], pk['shape_worst']['diff_db'])))
    res['pump'] = pump

    # ---- 7. low end inside the beat: bass against kick
    pm, ps = band_powers(M, S, 20, 120)
    plow = pm + ps; del pm, ps
    low = {}
    for k in ['groove_no_lead', 'full_drop']:
        if k not in layout['types'] or k not in tg['pump'] or 'low_20_120' not in tg['pump'][k]:
            continue
        beats = kick_beats_of([tuple(r) for r in layout['types'][k]])
        if len(beats) < 4:
            continue
        t, c, n = beat_average(plow, beats, bpm, t_db)
        tm, lv = curve_5ms(t, c)
        m = low_end_metrics(tm, lv, beat_ms); m['n_beats'] = n
        low[k] = m
        r = tg['pump'][k]['low_20_120']; lab = TYPE_LABELS[k]
        R.add('bass', 'Bass minus kick body, 20-120 Hz, ' + lab, r['bass_minus_kick_db'], m['bass_minus_kick_db'], tol['bass_vs_kick_db'], 'dB',
              fix=('raise the bass by {n} dB against the kick in the %s (20-120 Hz)' % lab, 'lower the bass by {n} dB against the kick in the %s (20-120 Hz)' % lab))
        R.add('bass', 'Kick body peak, 20-120 Hz, ' + lab, r['kick_body_peak_db'], m['kick_body_peak_db'], None, 'dBFS', kind='info')
        R.add('bass', 'Bass level, 0.60-0.95 beat, 20-120 Hz, ' + lab, r['bass_level_db'], m['bass_level_db'], None, 'dBFS', kind='info')
    del plow
    res['low_end'] = low

    # ---- 8. kick
    kr = tg['kick']
    kbars = layout['types'].get('kick_only')
    if kbars:
        a, b = kbars[0]
        kp_ = kick_profile(M, bpm, t_db, a, b)
        res['kick'] = kp_
        for ms in (100, 140, 190):
            rv = kr['pitch_hz_at_%d_ms' % ms]; mv = kp_['pitch_hz_at_%d_ms' % ms]
            st_ = 12 * math.log2(mv / rv) if (mv and mv == mv and mv > 0) else None
            row = R.add('kick', 'Pitch at %d ms' % ms, rv, mv, None, 'Hz', kind='info')
            R.add('kick', 'Pitch at %d ms, semitones re reference' % ms, 0.0, st_, tol['kick_pitch_semitones'], 'st',
                  fix=('raise the kick pitch at %d ms by {n} semitones (%.1f Hz against %.1f Hz)' % (ms, mv, rv),
                       'lower the kick pitch at %d ms by {n} semitones (%.1f Hz against %.1f Hz)' % (ms, mv, rv)))
        R.add('kick', 'Length: 20-120 Hz envelope 20 dB under its peak', kr['t_low_env_minus20_ms'], kp_['t_low_env_minus20_ms'], tol['kick_length_ms'], 'ms',
              fix=('lengthen the kick by {n} ms (time to -20 dB)', 'shorten the kick by {n} ms (time to -20 dB): it must end at the off-beat 8th'))
        R.add('kick', '250 Hz-2 kHz share of the kick', kr['share_250_2k_db'], kp_['share_250_2k_db'], tol['kick_share_db'], 'dB',
              fix=('raise the 250 Hz-2 kHz part of the kick by {n} dB (more knock/click)', 'lower the 250 Hz-2 kHz part of the kick by {n} dB'))
        R.add('kick', '20-60 Hz share of the kick', kr['share_20_60_db'], kp_['share_20_60_db'], tol['kick_share_db'], 'dB',
              fix=('raise the 20-60 Hz part of the kick by {n} dB', 'cut the 20-60 Hz part of the kick by {n} dB (tune the kick higher or high-pass it)'))
        R.add('kick', '60-120 Hz share of the kick', kr['share_60_120_db'], kp_['share_60_120_db'], tol['kick_share_db'], 'dB',
              fix=('raise the 60-120 Hz part of the kick by {n} dB', 'cut the 60-120 Hz part of the kick by {n} dB'))
        R.add('kick', 'Spectrum peak', kr['spectrum_peak_hz'], kp_['spectrum_peak_hz'], None, 'Hz', kind='info')
        R.add('kick', '20-120 Hz envelope peaks at', kr['t_low_env_peak_ms'], kp_['t_low_env_peak_ms'], None, 'ms', kind='info')
        R.add('kick', 'Share of the power identical beat to beat', kr['coherent_power_fraction'], kp_['coherent_power_fraction'], None, '', kind='info')
        if kp_['coherent_power_fraction'] < 0.8:
            R.flag('kick', 'kick-only bars', 'kick profile: only %.0f %% of the power of bars %d-%d repeats beat to beat; the kick numbers include other layers' % (100 * kp_['coherent_power_fraction'], a, b), size=1.0)

    # ---- 9. kick-out bars and kick presence
    exp_out = set(layout.get('kick_out_bars') or [])
    for a, b in (layout.get('no_kick') or []):
        exp_out.update(range(a, b + 1))
    kk = {'kick_hits_per_bar': [int(v) for v in o['kick_hits']], 'kick_in_kick_out_bars': [], 'kick_missing': []}
    for bar in range(1, n_bars + 1):
        h = int(o['kick_hits'][bar - 1])
        if bar in exp_out and h > 0:
            kk['kick_in_kick_out_bars'].append([bar, h])
            R.flag('kick-out', 'bar %d' % bar, 'bar %d must have no kick: %d of 4 beats carry a kick' % (bar, h), size=2.0 + h)
        elif bar not in exp_out and h < 4:
            kk['kick_missing'].append([bar, h])
            R.flag('kick-out', 'bar %d' % bar, 'bar %d must have a kick on every beat: %d of 4 found' % (bar, h), size=2.0 + (4 - h))
    kk['kick_out_bars_checked'] = sorted(layout.get('kick_out_bars') or [])
    kk['kick_out_bars_clean'] = [b for b in kk['kick_out_bars_checked'] if o['kick_hits'][b - 1] == 0]
    kk['kick_latency_lowband_ms'] = o['kick_latency_lowband_ms']
    res['kick_bars'] = kk

    # ---- 10. bass roots
    roots, cents, level = bass_roots(M, bpm, t_db, n_bars)
    exp = expected_roots(layout)
    no_bass = layout.get('no_bass')
    dropbars = bars_of([tuple(r) for r in layout['types'].get('full_drop', [])]) if layout['types'].get('full_drop') else np.array([], int)
    dropbars = dropbars[dropbars < n_bars]
    lev_ref = float(np.median(level[dropbars])) if len(dropbars) else -20.0
    present = level > (lev_ref - 15.0)
    br = {'bass_level_full_drop_dbfs_55_330': lev_ref, 'per_bar': [], 'wrong_root': [], 'bass_missing': [], 'bass_in_no_bass_bars': []}
    n_exp = 0; n_ok = 0
    for bar in range(1, n_bars + 1):
        i = bar - 1
        names = [note_name(roots[i, h]) if present[i, h] and roots[i, h] >= 0 else '-' for h in range(2)]
        br['per_bar'].append({'bar': bar, 'roots': names, 'cents': [round(float(cents[i, 0])), round(float(cents[i, 1]))],
                              'level_db': [round(float(level[i, 0]), 1), round(float(level[i, 1]), 1)]})
        if no_bass is None:
            continue
        if in_ranges(bar, no_bass):
            if present[i].any():
                br['bass_in_no_bass_bars'].append(bar)
            continue
        if not present[i].all():
            br['bass_missing'].append(bar)
            continue
        if bar in exp:
            want = [note_name(v) for v in exp[bar]]
            n_exp += 1
            if names == want:
                n_ok += 1
            else:
                br['wrong_root'].append({'bar': bar, 'expected': want, 'found': names})
    br['bars_with_expected_root'] = n_exp; br['bars_with_right_root'] = n_ok
    if no_bass is not None:
        if br['wrong_root']:
            ex = ', '.join('%d (%s, expected %s)' % (w['bar'], '/'.join(w['found']), '/'.join(w['expected'])) for w in br['wrong_root'][:8])
            R.flag('bass', 'roots', 'bass root differs from the chord grid in %d of %d bars: %s%s' % (len(br['wrong_root']), n_exp, ex, ' ...' if len(br['wrong_root']) > 8 else ''),
                   size=1.0 + 10.0 * len(br['wrong_root']) / max(n_exp, 1))
        if br['bass_missing']:
            R.flag('bass', 'bass missing', 'no bass found in bars where it is expected: %s' % compact(br['bass_missing']), size=1.0 + 0.2 * len(br['bass_missing']))
        if br['bass_in_no_bass_bars']:
            R.flag('bass', 'bass in no-bass bars', 'bass-range level (55-330 Hz, second half of the beat) within 15 dB of the drop in bars without bass: %s' % compact(br['bass_in_no_bass_bars']),
                   size=1.0 + 0.1 * len(br['bass_in_no_bass_bars']))
    res['bass_roots'] = br

    # ---- 11. contrast
    ct = tg['contrast']
    if drop and 'breakdown' in types:
        v = types['breakdown']['lufs_bar_median'] - drop['lufs_bar_median']
        R.add('contrast', 'Main breakdown minus full drop (bar loudness, median)', ct['breakdown_minus_full_drop_lufs_bar_median'], v, tol['breakdown_depth_lu'], 'LU',
              fix=('the main breakdown is {n} LU too far under the drop: raise it', 'the main breakdown is {n} LU too close to the drop: lower the breakdown (or raise the drop)'))
        v2 = types['breakdown']['short_term_lufs_median'] - drop['short_term_lufs_median']
        R.add('contrast', 'Main breakdown minus full drop (short-term, median)', ct['breakdown_minus_full_drop_short_term_median'], v2, None, 'LU', kind='info')
    if drop and 'breakdown_quiet' in types:
        v = types['breakdown_quiet']['lufs_bar_median'] - drop['lufs_bar_median']
        R.add('contrast', 'Quiet part of the breakdown minus full drop', ct['breakdown_quiet_minus_full_drop_lufs_bar_median'], v, None, 'LU', kind='info')
    if drop and 'build_up' in types:
        v = types['build_up']['lufs_bar_median'] - drop['lufs_bar_median']
        R.add('contrast', 'Build minus full drop (bar loudness, median)', ct['build_up_minus_full_drop_lufs_bar_median'], v, None, 'LU', kind='info')

    res['bars'] = {'lufs': [round(float(v), 2) for v in o['lufs']], 'crest_db': [round(float(v), 2) for v in o['crest_db']],
                   'hat_offbeat_db': [round(float(v), 2) for v in o['hat_offbeat_db']]}
    res['rows'] = R.rows
    fails = [r for r in R.rows if r['ok'] is False]
    fails.sort(key=lambda r: -r['error_over_tolerance'])
    res['verdict'] = [r['action'] for r in fails if r['action']]
    res['n_checks'] = sum(1 for r in R.rows if r['ok'] is not None); res['n_failed'] = len(fails)
    return res


def compact(bars):
    """[1,2,3,7] -> '1-3, 7'"""
    out = []; bars = sorted(bars); i = 0
    while i < len(bars):
        j = i
        while j + 1 < len(bars) and bars[j + 1] == bars[j] + 1:
            j += 1
        out.append('%d' % bars[i] if i == j else '%d-%d' % (bars[i], bars[j]))
        i = j + 1
    return ', '.join(out)

# --------------------------------------------------------------------------------------------------------------
# text report
# --------------------------------------------------------------------------------------------------------------


def text_report(res, tg):
    R = res['rows']; tol = tg['tolerances']
    grp = lambda g: [r for r in R if r['group'] == g]
    L = []
    A = L.append
    fi = res['file']; g = res['grid']; lay = res['layout']
    A('RAVE EDIT AGAINST TRACK B')
    A('file      %s' % fi['file'])
    A('          %.2f s, %d Hz%s' % (fi['duration_s'], fi['sample_rate'], ', analysed at %d Hz' % fi['resampled_to'] if 'resampled_to' in fi else ''))
    A('layout    %s (%s): %.3f BPM, %d bars' % (lay['name'], lay['description'], lay['bpm'], lay['n_bars']))
    if g.get('offset_given'):
        A('grid      bar 1 at %.4f s (given); detected %s' % (g['first_downbeat_s'], '%.4f s' % g['first_downbeat_detected_s'] if g.get('first_downbeat_detected_s') is not None else 'nothing'))
    else:
        A('grid      bar 1 at %+.4f s from the start of the file (%+.3f beat); first kick (bar %d) at %.4f s' % (g['first_downbeat_s'], g['offset_beats'], g['first_kick_bar'], g['first_kick_s']))
    if 'bpm_fit_kick_clicks' in g:
        dv = g['kick_click_dev_from_grid_ms']
        A('          tempo fitted on %d kick clicks: %.4f BPM; clicks off the grid: std %.2f ms, max %.2f ms; 40-110 Hz onset %.0f ms after the click' % (
            g['n_kicks_on_grid'], g['bpm_fit_kick_clicks'], dv['std'], dv['maxabs'], g['low_band_onset_latency_ms']))
        if abs(g['bpm_fit_kick_clicks'] - lay['bpm']) > 0.02:
            A('          WARNING: fitted tempo differs from the tempo given; the bar positions drift')
    for k in ('warning_click', 'error'):
        if g.get(k):
            A('          WARNING: ' + g[k])
    if g['end_of_last_bar_s'] > fi['duration_s'] + 0.05:
        A('          WARNING: the file ends %.2f s before the end of bar %d' % (g['end_of_last_bar_s'] - fi['duration_s'], lay['n_bars']))
    A('All differences are measured minus reference. Marks: ok / FAIL / - (shown for information).')
    A('checks    %d, failed %d' % (res['n_checks'], res['n_failed']))
    A('')
    A('1. LOUDNESS, WHOLE FILE  (tolerances: integrated %.1f LU, range %.1f LU, PLR %.1f dB, true peak ceiling %.1f dBTP)' % (
        tol['integrated_lu'], tol['loudness_range_lu'], tol['plr_db'], tol['true_peak_max_dbtp']))
    A(table(['measure', 'ref', 'measured', 'diff', ''], [[r['name'] + (' (' + r['unit'] + ')')] + row_cells(r) for r in grp('loudness') + grp('crest')[:1]]))
    A('')
    A('2. SECTIONS: short-term loudness, median of the 3 s windows inside the section (tolerance %.1f LU)' % tol['section_lu'])
    rows = []
    for e in res['sections']:
        r = e['row']
        rs = next((s for s in tg['sections'] if s['name'] == e['ref_section']), None)
        f1 = lambda v: 'n/a' if v is None else '%.1f' % v
        f1s = lambda v: 'n/a' if v is None else '%+.1f' % v
        rd = (e.get('re_drop_lu') - e.get('ref_re_drop_lu')) if e.get('re_drop_lu') is not None else None
        rows.append(['%d-%d' % tuple(e['bars']), e['name'], (e['ref_section'] or '') + ('' if e['matched_by'] == 'name' else ' [by bars]'),
                     f1(r['ref']), f1(r['measured']), f1s(r['diff']), mark(r['ok']), f1s(rd),
                     '%d/%d' % (e['kick_bars'], e['n_bars']),
                     f1s(rs['pump_second_half_minus_first_half_db']) if rs else 'n/a', f1s(e.get('pump_second_half_minus_first_half_db'))])
    A(table(['bars', 'section', 'reference section', 'ref', 'meas', 'diff', '', 're drop', 'kick bars', 'ref 2nd-1st half', 'meas'], rows,
            ['l', 'l', 'l', 'r', 'r', 'r', 'l', 'r', 'r', 'r', 'r']))
    A('  "re drop" = the same difference once the full drop is put at the reference level (shape of the energy curve).')
    A('  "2nd-1st half" = 150 Hz-2 kHz level of the second half of the beat minus the first half, all beats of the section (dB).')
    if res.get('drop_gap_lu') is not None:
        A('  Full drop: %+.1f LU against the reference drop.' % res['drop_gap_lu'])
    A('')
    A('3. BAND LEVELS relative to the full band, dB (tolerance %.1f dB; a band that is empty in the reference only fails when too loud)' % tol['band_db'])
    for k in MAIN_TYPES:
        rr = grp('bands:' + k)
        if not rr:
            continue
        A('  %s, bars %s (reference bars %s)' % (TYPE_LABELS[k].upper(), compact_ranges(res['types'][k]['bar_ranges']), compact_ranges(tg['types'][k]['bars'])))
        A(table(['band (Hz)', 'ref', 'measured', 'diff', ''], [[r['name']] + row_cells(r) for r in rr]))
    A('')
    A('4. STEREO: side/mid per band, dB (tolerance %.1f dB; mono bands only fail when too wide; below 120 Hz side must stay %.0f dB under mid)' % (
        tol['side_mid_db'], -tol['mono_below_120_side_mid_max_db']))
    for k in MAIN_TYPES:
        rr = grp('stereo:' + k)
        if not rr:
            continue
        A('  %s' % TYPE_LABELS[k].upper())
        A(table(['band (Hz)', 'ref', 'measured', 'diff', ''], [[r['name']] + row_cells(r) for r in rr]))
    A('')
    A('5. PUMP: 150 Hz-2 kHz inside the beat, beats with a kick on them and on both neighbours (tolerances %.0f dB, %.0f ms)' % (tol['pump_depth_db'], tol['pump_timing_ms']))
    for k in PUMP_TYPES:
        pk = res['pump'].get(k)
        if not pk:
            continue
        if 'metrics' not in pk:
            A('  %s: %s' % (TYPE_LABELS[k].upper(), pk.get('error')))
            continue
        A('  %s: %d beats; shape measured: %s, reference: %s' % (TYPE_LABELS[k].upper(), pk['n_beats'], pk['shape'], pk['ref_shape']))
        A(table(['measure', 'ref', 'measured', 'diff', ''], [[r['name'] + ' (' + r['unit'] + ')'] + row_cells(r) for r in grp('pump:' + k)]))
        A('  level of each part of the beat relative to its second half (dB):')
        A(table(['part of the beat', 'ref', 'measured', 'diff', ''], [[r['name']] + row_cells(r) for r in grp('pump:' + k + ':shape')]))
        if k == 'full_drop':
            c = pk['curve_16ths']; f = np.array(c['beat_fraction'])
            pts = [0.0, 0.0625, 0.125, 0.1875, 0.25, 0.3125, 0.375, 0.4375, 0.5, 0.5625, 0.625, 0.75, 0.875, 0.95]
            rows = []
            for q in pts:
                i = int(np.argmin(np.abs(f - q)))
                rows.append(['%.3f' % f[i], '%.0f' % (f[i] * 60000.0 / res['layout']['bpm']), '%+.1f' % c['ref_db_re_second_half'][i],
                             '%+.1f' % c['measured_db_re_second_half'][i], '%+.1f' % (c['measured_db_re_second_half'][i] - c['ref_db_re_second_half'][i])])
            A('  curve (level relative to the second half of the beat, dB):')
            A(table(['beat', 'ms', 'ref', 'measured', 'diff'], rows, ['r'] * 5))
    A('')
    A('6. HATS above 7 kHz (tolerances %.0f dB accent, %.1f dB level)' % (tol['hat_accent_db'], tol['band_db']))
    A(table(['measure', 'ref', 'measured', 'diff', ''], [[r['name'] + ' (dB)'] + row_cells(r) for r in grp('hats')]))
    A('')
    if 'kick' in res:
        kq = res['kick']
        A('7. KICK: coherent average of bars %d-%d, %d beats (tolerances %.1f semitones, %.0f ms, %.1f dB)' % (
            kq['bars_used'][0], kq['bars_used'][1], kq['n_beats'], tol['kick_pitch_semitones'], tol['kick_length_ms'], tol['kick_share_db']))
        A(table(['measure', 'ref', 'measured', 'diff', ''], [[r['name'] + (' (' + r['unit'] + ')' if r['unit'] else '')] + row_cells(r) for r in grp('kick') if r['kind'] != 'flag']))
        A('')
    A('8. BASS (tolerance %.0f dB)' % tol['bass_vs_kick_db'])
    rr = [r for r in grp('bass') if r['kind'] != 'flag']
    if rr:
        A(table(['measure', 'ref', 'measured', 'diff', ''], [[r['name'] + ' (' + r['unit'] + ')'] + row_cells(r) for r in rr]))
    br = res['bass_roots']
    if br['bars_with_expected_root']:
        A('  roots: %d of %d bars with bass carry the root of the chord grid' % (br['bars_with_right_root'], br['bars_with_expected_root']))
        for w in br['wrong_root'][:24]:
            A('    bar %d: found %s, expected %s' % (w['bar'], ' '.join(w['found']), ' '.join(w['expected'])))
        if len(br['wrong_root']) > 24:
            A('    ... %d more' % (len(br['wrong_root']) - 24))
    else:
        A('  roots: no chord grid in this layout; roots found per bar are in the JSON output')
    # roots per bar, compact: one line per section
    for e in res['sections']:
        a, b = e['bars']
        seq = []
        for bar in range(a, b + 1):
            n = br['per_bar'][bar - 1]['roots']
            seq.append(n[0] if n[0] == n[1] else n[0] + '/' + n[1])
        A('    %-16s %s' % (e['name'], ' '.join(seq)))
    if br['bass_missing']:
        A('  bass expected but not found in bars: %s' % compact(br['bass_missing']))
    if br['bass_in_no_bass_bars']:
        A('  bass-range level found in bars without bass: %s' % compact(br['bass_in_no_bass_bars']))
    A('')
    kk = res['kick_bars']
    A('9. KICK-OUT BARS (40-110 Hz onsets on the grid, %.0f ms after the click)' % kk['kick_latency_lowband_ms'])
    chk = kk['kick_out_bars_checked']
    A('  kick-out bars without any kick: %d of %d%s' % (len(kk['kick_out_bars_clean']), len(chk), '' if len(kk['kick_out_bars_clean']) == len(chk) else
                                                       '; with kick: ' + ', '.join('%d (%d/4)' % (b, h) for b, h in kk['kick_in_kick_out_bars'] if b in chk)))
    others = [(b, h) for b, h in kk['kick_in_kick_out_bars'] if b not in chk]
    A('  other bars that must have no kick: %s' % ('all clean' if not others else ', '.join('%d (%d/4)' % (b, h) for b, h in others)))
    A('  bars that must have 4 kicks: %s' % ('all complete' if not kk['kick_missing'] else ', '.join('%d (%d/4)' % (b, h) for b, h in kk['kick_missing'][:40]) + (' ...' if len(kk['kick_missing']) > 40 else '')))
    A('')
    A('10. CONTRAST AND CREST (tolerances %.1f LU, %.1f dB)' % (tol['breakdown_depth_lu'], tol['crest_db']))
    A(table(['measure', 'ref', 'measured', 'diff', ''], [[r['name'] + ' (' + r['unit'] + ')'] + row_cells(r) for r in grp('contrast') + grp('crest')]))
    A('')
    A('VERDICT: %d of %d checks failed; corrections ordered by size of the error (error divided by its tolerance)' % (res['n_failed'], res['n_checks']))
    fails = sorted([r for r in R if r['ok'] is False], key=lambda r: -r['error_over_tolerance'])
    if not fails:
        A('  nothing to correct')
    for i, r in enumerate(fails, 1):
        A('  %2d. [%4.1fx] %s' % (i, r['error_over_tolerance'], r['action']))
    return '\n'.join(L)


def compact_ranges(rr):
    return ', '.join('%d-%d' % (a, b) for a, b in rr)


def clean(o, nd=4):
    if isinstance(o, dict):
        return {str(k): clean(v, nd) for k, v in o.items() if k != 'row'}
    if isinstance(o, (list, tuple)):
        return [clean(v, nd) for v in o]
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if (f != f or f in (float('inf'), float('-inf'))) else round(f, nd)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.ndarray):
        return clean(o.tolist(), nd)
    return o


def load_layout(name):
    if name in LAYOUTS:
        lay = dict(LAYOUTS[name]); lay['name'] = name
        return lay
    p = Path(name).expanduser()
    lay = json.load(open(p))
    lay.setdefault('name', p.stem); lay.setdefault('description', str(p))
    lay['sections'] = [tuple(list(s) + [None] * (5 - len(s))) for s in lay['sections']]
    for k in ('bpm', 'n_bars', 'first_kick_bar', 'types'):
        if k not in lay:
            raise SystemExit('layout file: "%s" missing' % k)
    return lay


def main(argv=None):
    ap = argparse.ArgumentParser(description='Measure a recording of the Rave Edit against the profile of track B.')
    ap.add_argument('recording', nargs='?', help='WAV/FLAC/AIFF file of the edit')
    ap.add_argument('--json', help='also write every number to this JSON file')
    ap.add_argument('--bpm', type=float, help='tempo of the recording (default: that of the layout, 155)')
    ap.add_argument('--layout', default='spec', help='spec (default, SPEC.md section 3), ref, old-edit, or a JSON file')
    ap.add_argument('--offset', type=float, help='time of bar 1 in seconds (default: detected from the first kick)')
    ap.add_argument('--first-kick-bar', type=int, help='bar of the first kick (default: that of the layout, 9)')
    ap.add_argument('--targets', default=str(HERE / 'ref_targets.json'), help='reference targets (default: next to this script)')
    ap.add_argument('--make-targets', metavar='REF_PROFILE_JSON', help='write the targets file from ref_profile.json and stop')
    ap.add_argument('--quiet', action='store_true', help='no progress lines on stderr')
    a = ap.parse_args(argv)
    if a.make_targets:
        tg = make_targets(a.make_targets, a.targets)
        print('wrote %s (%d bytes)' % (a.targets, os.path.getsize(a.targets)))
        return 0
    if not a.recording:
        ap.error('recording missing')
    tg = json.load(open(a.targets))
    layout = load_layout(a.layout)
    log = (lambda s: None) if a.quiet else (lambda s: print('[analyze] ' + s, file=sys.stderr, flush=True))
    res = analyze(Path(a.recording).expanduser(), tg, layout, bpm=a.bpm, offset=a.offset, first_kick_bar=a.first_kick_bar, log=log)
    print(text_report(res, tg))
    if a.json:
        with open(Path(a.json).expanduser(), 'w') as f:
            json.dump(clean(res), f, indent=1)
            f.write('\n')
        print('\nJSON written: %s' % a.json)
    return 0


if __name__ == '__main__':
    sys.exit(main())
