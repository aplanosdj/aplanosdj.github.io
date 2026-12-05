#!/usr/bin/env python3
r"""lowend_metrics.py: kick, low-end and pump (sidechain) metrics of one audio file on a known beat grid.

Needs only numpy, scipy and soundfile. On the Mac, the same way as analyze.py:
  uv run --with numpy --with scipy --with soundfile python lowend_metrics.py MIX.wav --bpm 155 --downbeat 0.7741 \
      --kick-bars 9-16 --pump-bars 113-119,162-176 --json mix.json
  uv run --with numpy --with scipy --with soundfile python lowend_metrics.py MUSIC.wav --beats mix.json \
      --source isolated --pump-bars 113-119 --json music.json
A reference whose tempo drifts: add --align (each beat is moved onto the kick transient; see grid.aligned).

Conventions. 0 ms = the grid beat (with --align: the onset of the kick). Bars are 1-based; bar 1 starts at
--downbeat. Absolute levels in dBFS. Envelopes = squared magnitude of the analytic signal (Hilbert), smoothed by a
centred moving average: no time shift, no ripple at twice the frequency. Mid = (L+R)/2, side = (L-R)/2.
KICK (--kick-bars): the beats of those bars are cut from -10 ms to +1 beat and averaged sample by sample (coherent
  average: what repeats on every beat survives, the rest averages out; coherent_fraction = share of the power that
  repeats). Kick numbers are read on that averaged hit inside --kick-window-ms. beat_slots describe the whole
  averaged beat per 16th: what follows the kick (the bass pattern of a kick+bass loop, or of an isolated bass).
PUMP (--pump-bars): per band, the 10 ms envelope is averaged in power over the selected beats. depth = highest level
  before the next beat minus the lowest point after the kick; times from the beat. Same definitions as the track B
  profile (profile/pump.py), plus duck start, a rise-shape index and the curve per 32nd of a beat.
LOUDNESS: BS.1770-4 integrated (K-weighting as pyloudnorm), 3 s short-term, 4x oversampled true peak; band shares,
  side/mid and crest per bar over the --pump-bars.
"""
import argparse
import json
import sys

import numpy as np
import scipy.signal as sg
import soundfile as sf

NOTES = 'C C# D D# E F F# G G# A A# B'.split()
DEF_BANDS = 'sub:20-60,low:60-120,lowmid:120-250,mid:250-2000,high:2000-8000,air:8000-20000'
DEF_PUMP = '30-60,60-120,120-250,150-2000,2000-8000'
SLOT_BANDS = (('30_60', 30, 60), ('60_120', 60, 120), ('120_250', 120, 250))

def db(p, floor=1e-12):
    return 10.0 * np.log10(np.maximum(p, floor))

def note(f):
    if not f or not np.isfinite(f) or f <= 0:
        return None
    m = 69 + 12 * np.log2(f / 440.0)
    k = int(round(m))
    return '%s%d %+d ct' % (NOTES[k % 12], k // 12 - 1, int(round(100 * (m - k))))

def filt(x, lo, hi, fs, order=4):
    """Zero-phase Butterworth along axis 0 (order doubled by filtfilt). lo None = low-pass, hi None = high-pass."""
    hi = None if hi is not None and hi >= 0.49 * fs else hi
    if lo is None and hi is None:
        return np.asarray(x, float)
    kind, wn = ('lowpass', hi) if lo is None else ('highpass', lo) if hi is None else ('bandpass', [lo, hi])
    return sg.sosfiltfilt(sg.butter(order, wn, kind, fs=fs, output='sos'), x, axis=0)

def smooth(p, win_s, fs):
    n = max(1, int(round(win_s * fs))) | 1
    c = np.cumsum(np.concatenate([[0.0], p]))
    out = (c[n:] - c[:-n]) / n
    return np.concatenate([np.full(n // 2, out[0]), out, np.full(n // 2, out[-1])])

def henv(y, win_s, fs):
    """Power envelope: |analytic signal|^2 / 2 (same mean as y^2, no ripple at twice the frequency), smoothed."""
    return smooth(0.5 * np.abs(sg.hilbert(y)) ** 2, win_s, fs)

def ranges(s):
    """'9-15,17' -> [9, ..., 15, 17]"""
    return [i for p in (s or '').split(',') if p.strip() for a, _, b in [p.strip().partition('-')]
            for i in range(int(a), int(b or a) + 1)]

def bands(s):
    """'sub:20-60,60-120' -> [('sub', 20, 60), ('60-120', 60, 120)]"""
    return [(nm or r, float(r.split('-')[0]), float(r.split('-')[1])) for nm, _, r in (p.rpartition(':') for p in s.split(','))]

def first_cross(t, d, t0, level, below=True, t1=None):
    m = (t > t0) & ((d < level) if below else (d >= level)) & (t <= (np.inf if t1 is None else t1))
    i = np.flatnonzero(m)
    return float(t[i[0]]) if len(i) else None

def last_above(t, d, t0, level, t1):
    i = np.flatnonzero((t >= t0) & (t <= t1) & (d >= level))
    return float(t[i[-1]]) if len(i) else None

def onset_idx(sig, fs, lo, hi):
    """Onset of a hit, searched in [lo, hi): steepest 2 ms rise of the 0.5 ms power envelope above 1 kHz (the click;
    any hit has some energy there), among rises that end within 25 dB of the loudest point of the search window."""
    e = db(smooth(filt(sig, 1000, None, fs) ** 2, 0.0005, fs))
    k = int(0.001 * fs)
    lo, hi = max(lo, k), min(hi, len(e) - k)
    i = np.arange(lo, hi)
    r = np.where(e[i + k] >= e[lo:hi + k].max() - 25.0, e[i + k] - e[i - k], -np.inf)
    return int(i[np.argmax(r)])

def spec_peaks(y, fs, lo, hi, n=3, nf=1 << 17):
    """Up to n spectral peaks (Hann window, zero-padded FFT) in [lo, hi] Hz within 20 dB of the highest, >= 8 Hz apart."""
    X = np.abs(np.fft.rfft(y * np.hanning(len(y)), nf)) ** 2
    f = np.fft.rfftfreq(nf, 1 / fs)
    b = (f >= lo) & (f <= hi)
    d = db(X[b] / X[b].max())
    pk, _ = sg.find_peaks(d, height=-20, distance=max(1, int(8 / f[1])))
    pk = pk[np.argsort(d[pk])[::-1][:n]]
    return [[round(float(f[b][p]), 1), note(f[b][p]), round(float(d[p]), 1)] for p in pk]

def grid(args, n, fs):
    if args.beats:
        d = json.load(open(args.beats))
        g = d.get('grid', d)
        return np.array(g['beat_times'], float), g.get('kick_beats')
    T = 60.0 / args.bpm
    return args.downbeat + T * np.arange(int((n / fs - args.downbeat) / T) + 1), None

def align(mono, tb, fs, ref, search=0.020):
    """Move every beat onto the kick transient: template = average of the reference beats (-25..+45 ms), normalised
    cross-correlation within +-search; beats that match below 0.6 are interpolated from their neighbours.
    Afterwards 0 ms = onset of the template (onset_idx)."""
    a, L, W = int(0.025 * fs), int(0.070 * fs), int(search * fs)
    for _ in range(2):
        tm = np.mean([mono[int(round(tb[i] * fs)) - a:int(round(tb[i] * fs)) - a + L] for i in ref], axis=0)
        tn = (tm - tm.mean()) / (np.linalg.norm(tm - tm.mean()) + 1e-20)
        new, ok = tb.copy(), np.zeros(len(tb), bool)
        for i, t in enumerate(tb):
            s = int(round(t * fs)) - a - W
            if s < 0 or s + 2 * W + L > len(mono):
                continue
            seg = mono[s:s + 2 * W + L]
            ncc = np.correlate(seg, tn, 'valid') / (np.sqrt(np.convolve(seg ** 2, np.ones(L), 'valid')) + 1e-20)
            k = int(np.argmax(ncc))
            if ncc[k] >= 0.6:
                new[i], ok[i] = t + (k - W) / fs, True
        idx = np.arange(len(tb))
        tb = np.interp(idx, idx[ok], new[ok]) if ok.sum() > 1 else tb
    return tb + (onset_idx(tm, fs, a - W, a + W) - a) / fs, ok

def kick_flags(mono, tb, fs, T, beats):
    """A beat carries a kick when its 40-150 Hz level over the first quarter beat is within 10 dB of the median."""
    lo = filt(mono, 40, 150, fs, 3)
    lv = np.array([db(np.mean(lo[int(tb[i] * fs):int((tb[i] + T / 4) * fs)] ** 2)) for i in beats])
    return dict(zip(beats, lv > np.median(lv) - 10.0))

def kick_metrics(x, fs, tb, beats, T, win_ms, bal):
    pre, n = int(0.010 * fs), int(round(T * fs))
    st = [s for s in (int(round(tb[i] * fs)) - pre for i in beats) if s >= 0 and s + n <= len(x)]
    segs = np.array([x[s:s + n] for s in st])
    avg2 = segs.mean(axis=0)
    avg, mono = avg2.mean(axis=1), segs.mean(axis=2)
    t = (np.arange(n) - pre) / fs * 1e3
    win_ms = min(win_ms or 1e3 * T, t[-1])
    out = {'n_beats': len(st), 'kick_window_ms': win_ms,
           'coherent_fraction': float((avg ** 2).sum() / (mono ** 2).mean(axis=0).sum())}
    on = float(t[onset_idx(avg, fs, pre - int(0.007 * fs), pre + int(0.020 * fs))])
    w = (t >= on) & (t <= win_ms)
    out.update(onset_ms=on, peak_dbfs=float(20 * np.log10(np.abs(avg[w]).max())), rms_dbfs=float(db(np.mean(avg[w] ** 2))))
    out['crest_db'] = out['peak_dbfs'] - out['rms_dbfs']
    # spectrum of the hit
    nf = 1 << 18
    tap = np.ones(w.sum())
    k5 = min(int(0.003 * fs), len(tap) // 4)
    tap[-k5:] = 0.5 + 0.5 * np.cos(np.pi * np.arange(k5) / k5)
    X = np.abs(np.fft.rfft(avg[w] * tap, nf)) ** 2
    f = np.fft.rfftfreq(nf, 1 / fs)
    s = (f >= 25) & (f <= 250)
    out['spectrum_peak_hz'] = float(f[s][np.argmax(X[s])])
    out['spectrum_peak_note'] = note(out['spectrum_peak_hz'])
    tot = X[(f >= 20) & (f < 20000)].sum()
    out['band_share_db'] = {nm: float(db(X[(f >= lo) & (f < hi)].sum() / tot)) for nm, lo, hi in bal}
    Xw = X[(f >= 20) & (f <= 16000)] + 1e-30
    out['spectral_flatness'] = float(np.exp(np.mean(np.log(Xw))) / np.mean(Xw))
    # pitch: zero crossings of the 20-400 Hz band; settled pitch = spectral peak of the last 60 ms of the window
    lp = filt(avg, 20, 400, fs, 3)
    zc = np.flatnonzero((lp[:-1] < 0) & (lp[1:] >= 0))
    zt = (zc + lp[zc] / (lp[zc] - lp[zc + 1]) - pre) / fs * 1e3
    el = db(henv(lp, 0.005, fs))
    ft, fr = 0.5 * (zt[1:] + zt[:-1]), 1e3 / np.diff(zt)
    ok = (ft >= on) & (ft <= win_ms) & (el[np.clip(np.round(ft * fs / 1e3).astype(int) + pre, 0, n - 1)] > el.max() - 40)
    ft, fr = ft[ok], fr[ok]
    if len(fr) >= 3:    # 3-point median, end points kept
        fr = np.concatenate([fr[:1], np.median(np.stack([fr[:-2], fr[1:-1], fr[2:]]), axis=0), fr[-1:]])
    tend = last_above(t, el, on, el[w].max() - 20, win_ms) or win_ms    # the tail ends 20 dB down, or with the window
    tail = (t >= max(on, tend - 60)) & (t <= tend)
    Xt = np.abs(np.fft.rfft(avg[tail] * np.hanning(tail.sum()), nf)) ** 2
    s2 = (f >= 25) & (f <= 150)
    f_end = float(f[s2][np.argmax(Xt[s2])])
    pitch = {'tail_hz_last_60ms': f_end, 'tail_note': note(f_end), 'tail_window_ms': [max(on, tend - 60), tend]}
    if len(fr) >= 4:
        pitch.update(start_hz=float(fr[0]), start_at_ms=float(ft[0]),
                     at_ms={str(m): float(np.interp(m, ft, fr)) for m in (5, 10, 20, 30, 40, 60, 80, 100, 140, 190, 250)
                            if ft[0] <= m <= ft[-1]},
                     track_ms_hz=[[round(float(a), 1), round(float(c), 1)] for a, c in zip(ft, fr)])
        for lab, fac in (('t_2x_tail_ms', 2.0), ('t_1p2x_tail_ms', 1.2), ('t_1p1x_tail_ms', 1.1)):
            above = np.flatnonzero(fr > fac * f_end)
            pitch[lab] = float(ft[above[-1] + 1]) if len(above) and above[-1] + 1 < len(ft) else None
        m = fr > 1.15 * f_end
        if m.sum() >= 4:
            sl, ic = np.polyfit(ft[m], np.log(fr[m] - f_end), 1)
            pitch['exp_tau_ms'] = float(-1 / sl) if sl < 0 else None
            pitch['exp_start_hz_at_0ms'] = float(f_end + np.exp(ic))
            pitch['sweep_semitones'] = float(12 * np.log2(pitch['exp_start_hz_at_0ms'] / f_end))
    out['pitch'] = pitch
    # level envelopes: first fall below peak-X dB, and last time above it inside the window (robust to beating)
    env = {}
    for nm, lo, hi in (('full', None, None), ('20_120', 20, 120), ('tail_pm25pct', 0.8 * f_end, 1.25 * f_end)):
        y = filt(avg, lo, hi, fs, 3) if lo else avg
        d = db(henv(y, 0.005, fs))
        ip = np.flatnonzero(w)[np.argmax(d[w])]
        r = {'band_hz': [lo, hi], 'peak_db': float(d[ip]), 't_peak_ms': float(t[ip])}
        for th in (3, 6, 12, 20, 40):
            r['t_minus%d_ms' % th] = first_cross(t, d, t[ip], d[ip] - th, t1=win_ms)
            r['t_last_above_minus%d_ms' % th] = last_above(t, d, t[ip], d[ip] - th, win_ms)
        q = (t > t[ip]) & (t <= win_ms) & (d < d[ip] - 6) & (d > d[ip] - 30)
        if q.sum() > 10:
            r['decay_db_per_ms'] = rate = float(np.polyfit(t[q], d[q], 1)[0])
            if rate < 0:
                r['t_minus20_extrap_ms'] = r['t_minus6_ms'] - 14 / rate
                r['t_minus40_extrap_ms'] = r['t_minus6_ms'] - 34 / rate
        c = np.cumsum(henv(y, 0.001, fs)[w])
        r['t_energy90_ms'] = float(t[w][np.searchsorted(c, 0.9 * c[-1])])
        r['env_5ms_db'] = [round(float(v), 1) for v in d[pre::int(0.005 * fs)][:int(win_ms / 5) + 1]]
        env[nm] = r
    out['envelope'] = env
    # click / transient
    c0 = (t >= on - 1) & (t <= on + 8)
    Xc = np.abs(np.fft.rfft(avg[c0] * np.hanning(c0.sum()), 1 << 14)) ** 2
    fc = np.fft.rfftfreq(1 << 14, 1 / fs)
    hb = (fc >= 1000) & (fc <= 16000)
    hf, lf = filt(avg, 1000, None, fs, 4), filt(avg, None, 150, fs, 4)
    eh, elw = db(henv(hf, 0.001, fs)), db(henv(lf, 0.005, fs))
    out['click'] = {'peak_hz_1k_16k': float(fc[hb][np.argmax(Xc[hb])]),
                    'centroid_hz_1k_16k': float((fc[hb] * Xc[hb]).sum() / Xc[hb].sum()),
                    'click_peak_minus_body_peak_db': float(eh[w].max() - elw[w].max()),
                    'energy_above_1k_first15ms_minus_below_150_whole_db':
                        float(db(np.sum(hf[(t >= on) & (t <= on + 15)] ** 2)) - db(np.sum(lf[w] ** 2))),
                    't_above1k_minus30db_ms': first_cross(t, eh, t[w][np.argmax(eh[w])], eh[w].max() - 30, t1=win_ms)}
    # harmonics of the settled tail
    hpk = [Xt[(f >= 0.92 * k * f_end) & (f <= 1.08 * k * f_end)].max() for k in range(1, 6)]
    up = Xt[(f >= 2.5 * f_end) & (f <= 2000)].sum() / Xt[(f >= 0.7 * f_end) & (f <= 1.4 * f_end)].sum()
    out['harmonics_tail'] = {'h%d_db' % (k + 1): float(db(hpk[k] / hpk[0])) for k in range(1, 5)}
    out['harmonics_tail'].update(h2_to_h5_sum_db=float(db(sum(hpk[1:]) / hpk[0])), above_2p5f0_to_2k_db=float(db(up)))
    # air and room
    a30 = (t >= on) & (t <= on + 30)
    h5 = filt(avg, 5000, None, fs, 4)
    out['air'] = {'above5k_first30ms_dbfs': float(db(np.mean(h5[a30] ** 2))),
                  'above5k_minus_full_first30ms_db': float(db(np.sum(h5[a30] ** 2) / np.sum(avg[a30] ** 2)))}
    h2 = db(henv(filt(avg, 2000, None, fs, 4), 0.005, fs))
    pk = np.flatnonzero(w)[np.argmax(h2[w])]
    out['air']['above2k_rel_peak_db_at_ms'] = {str(m): float(h2[min(pk + int(m * fs / 1e3), n - 1)] - h2[pk])
                                                for m in (10, 20, 40, 80, 150)}
    out['air']['t_above2k_minus30db_ms'] = first_cross(t, h2, t[pk], h2[pk] - 30)
    # stereo
    S = 0.5 * (avg2[:, 0] - avg2[:, 1])
    out['stereo_side_minus_mid_db'] = 'mono (L = R)' if np.abs(S).max() == 0 else {
        nm: float(db(np.sum(filt(S, lo, hi, fs, 3)[w] ** 2) / np.sum(filt(avg, lo, hi, fs, 3)[w] ** 2))) for nm, lo, hi in bal}
    out['beat_slots'] = beat_slots(avg, mono, t, on, fs, T, win_ms)
    return out

def beat_slots(avg, mono, t, on, fs, T, win_ms):
    """Per 16th of the averaged beat: levels, main spectral peaks (25-250 Hz) and how much of the low band repeats."""
    lm = filt(mono.T, 25, 250, fs, 3)
    la = lm.mean(axis=1)
    bf = {nm: filt(avg, lo, hi, fs, 3) for nm, lo, hi in SLOT_BANDS}
    q, res = 1e3 * T / 4, {}
    for k in range(4):
        m = (t >= max(on, k * q)) & (t < min((k + 1) * q, t[-1]))
        res['16th_%d' % (k + 1)] = {
            'from_ms': round(k * q, 1), 'to_ms': round(min((k + 1) * q, t[-1]), 1),
            'level_25_250_dbfs': float(db(np.mean(la[m] ** 2))),
            'bands_dbfs': {nm: float(db(np.mean(v[m] ** 2))) for nm, v in bf.items()},
            'peaks_hz_note_reldb': spec_peaks(avg[m], fs, 25, 250),
            'coherent_fraction_25_250': float(np.sum(la[m] ** 2) / np.mean(np.sum(lm[m] ** 2, axis=0)))}
    k, r = (t >= on) & (t <= win_ms), (t > win_ms)
    if r.sum() > int(0.02 * fs):
        res['after_window_minus_kick_window_25_250_db'] = float(db(np.mean(la[r] ** 2) / np.mean(la[k] ** 2)))
    return res

def pump_band(x, fs, tb, beats, T, lo, hi):
    a0 = max(0, int((min(tb[i] for i in beats) - 1.0) * fs))
    a1 = min(len(x), int((max(tb[i] for i in beats) + T + 1.0) * fs))
    seg = x[a0:a1]
    npre, npost = int(0.060 * fs), int(round((T + 0.020) * fs))
    t = (np.arange(npre + npost) - npre) / fs * 1e3
    env = {ch: henv(filt(sig, lo, hi, fs), 0.010, fs) for ch, sig in
           (('mid', seg.mean(axis=1)), ('side', 0.5 * (seg[:, 0] - seg[:, 1]))) if np.abs(sig).max() > 0}
    if 'side' in env:
        env['total'] = env['mid'] + env['side']    # = (L^2 + R^2) / 2: what the profile's section table uses
    c = [int(round(tb[i] * fs)) - a0 for i in beats]
    res = {}
    for ch, p in env.items():
        segs = [p[k - npre:k + npost] for k in c if k - npre >= 0 and k + npost <= len(p)]
        if segs:
            res[ch] = pump_metrics(t, np.mean(segs, axis=0), 1e3 * T, len(segs))
    return res

def pump_metrics(t, p, Tms, nb):
    d = db(p)
    sel = lambda a, b: (t >= a) & (t < b)
    lvl = lambda a, b: float(db(p[sel(a, b)].mean()))
    pre = lvl(-30, -10)
    k0 = sel(-5, 40)
    t_kpk = t[k0][np.argmax(d[k0])]
    win = sel(20, 0.6 * Tms)
    i_min = np.flatnonzero(win)[np.argmin(d[win])]
    dip, t_dip = d[i_min], t[i_min]
    after = (t > t_dip) & (t < Tms - 10)
    i_ref = np.flatnonzero(after)[np.argmax(d[after])] if after.any() else i_min
    ref = d[i_ref]
    depth = ref - dip
    up = lambda lev, t0=t_dip: first_cross(t, d, t0, lev, below=False)
    o = {'n_beats': nb, 'pre_kick_db': pre, 'kick_window_peak_db': float(d[k0].max()), 't_kick_peak_ms': float(t_kpk),
         'dip_db': float(dip), 't_dip_ms': float(t_dip), 'recovered_db': float(ref), 't_recovered_peak_ms': float(t[i_ref]),
         'depth_db': float(depth), 'depth_vs_pre_kick_db': float(pre - dip)}
    o['t_recover_50pct_ms'] = up(dip + 0.5 * depth)
    o['t_recover_90pct_ms'] = up(dip + 0.9 * depth, o['t_recover_50pct_ms'] or t_dip)
    o['t_recover_to_minus3dB_ms'] = up(ref - 3.0)
    i = np.flatnonzero((t > t_kpk) & (d <= dip + 1.0))
    o['t_fall_to_floor_ms'] = float(t[i[0]]) if len(i) else None
    i = np.flatnonzero((t > t_dip) & (t < (o['t_recover_50pct_ms'] or Tms)) & (d < dip + 0.1 * depth))
    o['t_recover_10pct_ms'] = float(t[i[-1]]) if len(i) else float(t_dip)
    o['duck_start_3dB_ms'] = first_cross(t, d, -50, pre - 3.0)
    if o['t_recover_90pct_ms'] is not None:
        tm = 0.5 * (o['t_recover_10pct_ms'] + o['t_recover_90pct_ms'])
        o['rise_shape_index'] = float((np.interp(tm, t, d) - dip) / depth)  # 0.5 = straight line in dB, > 0.5 fast then slow
    for k in ('t_dip_ms', 't_recover_50pct_ms', 't_recover_90pct_ms', 't_recover_to_minus3dB_ms', 'duck_start_3dB_ms'):
        o[k[:-3] + '_beats'] = o[k] / Tms if o[k] is not None else None
    q = Tms / 4
    o['slots_db'] = {'kick_0_40ms': lvl(0, 40), 's1_40ms_to_1/16': lvl(40, q), 's2_1/16_to_1/8': lvl(q, 2 * q),
                     's3_1/8_to_3/16': lvl(2 * q, 3 * q), 's4_3/16_to_next': lvl(3 * q, Tms - 10)}
    o['second_half_minus_first_half_db'] = lvl(Tms / 2, Tms - 10) - lvl(60, Tms / 2 - 10)
    o['curve_db_re_recovered_per_32nd'] = [round(float(np.interp(k * Tms / 32, t, d) - ref), 2) for k in range(33)]
    o['curve_dbfs_per_10ms'] = {str(m): round(float(np.interp(m, t, d)), 2) for m in range(-30, int(Tms) + 1, 10)}
    return o

def kweight(x, fs):
    A, w0 = 10 ** (4.0 / 40), 2 * np.pi * 1500.0 / fs
    al, c = np.sin(w0) / (2 / np.sqrt(2)), np.cos(w0)
    b = [A * ((A + 1) + (A - 1) * c + 2 * np.sqrt(A) * al), -2 * A * ((A - 1) + (A + 1) * c),
         A * ((A + 1) + (A - 1) * c - 2 * np.sqrt(A) * al)]
    a = [(A + 1) - (A - 1) * c + 2 * np.sqrt(A) * al, 2 * ((A - 1) - (A + 1) * c), (A + 1) - (A - 1) * c - 2 * np.sqrt(A) * al]
    y = sg.lfilter(b, a, x, axis=0)
    w0 = 2 * np.pi * 38.0 / fs
    al, c = np.sin(w0) / (2 * 0.5), np.cos(w0)
    return sg.lfilter([(1 + c) / 2, -(1 + c), (1 + c) / 2], [1 + al, -2 * c, 1 - al], y, axis=0)

def loudness(x, fs, spans):
    z = (kweight(x, fs) ** 2).sum(axis=1)
    c = np.cumsum(np.concatenate([[0.0], z]))
    blk = lambda win, hop: (np.arange(0, len(z) - int(win * fs) + 1, int(hop * fs)), int(win * fs))
    st, n4 = blk(0.4, 0.1)
    zb = (c[st + n4] - c[st]) / n4
    g = zb[-0.691 + db(zb) > -70]
    g = g[-0.691 + db(g) > -0.691 + db(g.mean()) - 10]
    s3, n3 = blk(3.0, 0.1)
    stl = -0.691 + db((c[s3 + n3] - c[s3]) / n3)
    tp = 0.0
    for ch in range(x.shape[1]):
        for a in range(0, len(x), 1 << 20):
            aa, bb = max(0, a - 2048), min(len(x), a + (1 << 20) + 2048)
            y = sg.resample_poly(x[aa:bb, ch], 4, 1)[(a - aa) * 4:(a - aa) * 4 + min(1 << 20, len(x) - a) * 4]
            tp = max(tp, float(np.abs(y).max()))
    out = {'integrated_lufs': float(-0.691 + db(g.mean())), 'true_peak_dbtp': float(20 * np.log10(tp)),
           'sample_peak_dbfs': float(20 * np.log10(np.abs(x).max())), 'max_short_term_lufs': float(stl.max())}
    m = np.zeros(len(stl), bool)
    for a, b in spans:
        m |= (s3 / fs >= a) & (s3 / fs + 3.0 <= b)
    if m.any():
        out['pump_bars_short_term_lufs'] = {'median': float(np.median(stl[m])), 'max': float(stl[m].max())}
    return out

def balance(x, fs, spans, bal, bar_s):
    M, S = x.mean(axis=1), 0.5 * (x[:, 0] - x[:, 1])
    Pm = Ps = 0
    for a, b in spans:
        f, pm = sg.welch(M[int(a * fs):int(b * fs)], fs, nperseg=8192)
        f, ps = sg.welch(S[int(a * fs):int(b * fs)], fs, nperseg=8192)
        Pm, Ps = Pm + pm * (b - a), Ps + ps * (b - a)
    tot = (Pm + Ps)[(f >= 20) & (f < 20000)].sum()
    out = {'band_share_db': {nm: float(db((Pm + Ps)[(f >= lo) & (f < hi)].sum() / tot)) for nm, lo, hi in bal}}
    if np.abs(S).max() > 0:
        out['side_minus_mid_db'] = {nm: float(db(Ps[(f >= lo) & (f < hi)].sum() / Pm[(f >= lo) & (f < hi)].sum()))
                                    for nm, lo, hi in bal}
    crest = [20 * np.log10(np.abs(x[int(s * fs):int((s + bar_s) * fs)]).max()) - db(np.mean(x[int(s * fs):int((s + bar_s) * fs)] ** 2))
             for a, b in spans for s in np.arange(a, b - 0.5, bar_s)]
    out['crest_per_bar_db_median'] = float(np.median(crest))
    out['rms_dbfs'] = float(db(sum(np.mean(x[int(a * fs):int(b * fs)] ** 2) * (b - a) for a, b in spans) /
                               sum(b - a for a, b in spans)))
    return out

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('audio', help='WAV/AIFF/FLAC file (any sample rate, mono or stereo)')
    ap.add_argument('--bpm', type=float, help='tempo of a fixed grid (required unless --beats)')
    ap.add_argument('--downbeat', type=float, default=0.0, help='time of bar 1, beat 1 in seconds (default 0)')
    ap.add_argument('--beats-per-bar', type=int, default=4)
    ap.add_argument('--beats', help='take beat times and kick flags from a JSON written by this script (e.g. of the mix)')
    ap.add_argument('--align', action='store_true', help='move each beat onto the kick transient (references that drift)')
    ap.add_argument('--source', choices=['mix', 'isolated'], default='mix',
                    help='mix (default): kick and pump use only beats that carry a kick; isolated: every beat of the bars')
    ap.add_argument('--kick-bars', help='bars to average for the kick and the beat slots, e.g. 9-16 or 9-15,17-19')
    ap.add_argument('--kick-window-ms', type=float, help='part of the averaged beat that is the kick (default 1 beat)')
    ap.add_argument('--pump-bars', help='bars for the pump, loudness and balance, e.g. 113-119,162-176')
    ap.add_argument('--pump-bands', default=DEF_PUMP, help='Hz bands for the pump, default ' + DEF_PUMP)
    ap.add_argument('--bands', default=DEF_BANDS, help='named bands for balance and kick, default ' + DEF_BANDS)
    ap.add_argument('--label', default='')
    ap.add_argument('--json', help='output file')
    a = ap.parse_args()
    if not a.beats and not a.bpm:
        ap.error('give --bpm (and --downbeat) or --beats')
    x, fs = sf.read(a.audio, dtype='float64', always_2d=True)
    x = x[:, :2] if x.shape[1] >= 2 else np.repeat(x, 2, axis=1)
    mono = x.mean(axis=1)
    tb, kb = grid(a, len(x), fs)
    T = float(np.median(np.diff(tb)))
    bpb = a.beats_per_bar
    in_bars = lambda bars: [i for b in bars for i in range((b - 1) * bpb, b * bpb) if i + 1 < len(tb)]
    kbeats, pbeats = in_bars(ranges(a.kick_bars)), in_bars(ranges(a.pump_bars))
    aligned = None
    if a.align:
        tb, ok = align(mono, tb, fs, kbeats or pbeats)
        aligned = {'n_matched': int(ok.sum()), 'n_beats': len(tb)}
    allb = sorted(set(kbeats) | set(pbeats) | {i + d for i in pbeats for d in (-1, 1)} - {-1})
    flags = {i: bool(kb[i]) for i in allb if kb is not None and i < len(kb) and kb[i] is not None}
    miss = [i for i in allb if i not in flags and i + 1 < len(tb)]
    if miss:
        flags.update(kick_flags(mono, tb, fs, T, miss) if a.source == 'mix' else {i: True for i in miss})
    has = lambda i: flags.get(i, a.source == 'isolated')
    out = {'file': a.audio, 'label': a.label, 'sample_rate': fs, 'duration_s': len(x) / fs, 'source': a.source,
           'mono_file': bool(np.abs(x[:, 0] - x[:, 1]).max() == 0),
           'grid': {'bpm_median': 60.0 / T, 'beat_s': T, 'bar1_s': float(tb[0]), 'aligned': aligned,
                    'beat_times': [round(float(v), 6) for v in tb],
                    'kick_beats': [bool(has(i)) if i in flags else None for i in range(len(tb))]}}
    bal = bands(a.bands)
    if kbeats:
        out['kick'] = kick_metrics(x, fs, tb, [i for i in kbeats if has(i)], T, a.kick_window_ms, bal)
        out['kick']['bars'] = a.kick_bars
    spans = []
    if pbeats:
        sel = [i for i in pbeats if a.source == 'isolated' or (has(i) and has(i - 1) and has(i + 1))]
        out['pump'] = {'bars': a.pump_bars, 'beats_used': len(sel), 'bands': {}}
        for lo, hi in ((float(u), float(v)) for u, v in (b.split('-') for b in a.pump_bands.split(','))):
            out['pump']['bands']['%g-%g' % (lo, hi)] = pump_band(x, fs, tb, sel, T, lo, hi)
        for b in ranges(a.pump_bars):
            s0, s1 = tb[(b - 1) * bpb], tb[min(b * bpb, len(tb) - 1)]
            spans[-1:] = [(spans[-1][0], s1)] if spans and abs(spans[-1][1] - s0) < 1e-6 else spans[-1:] + [(s0, s1)]
        out['balance'] = balance(x, fs, spans, bal, bpb * T)
    out['loudness'] = loudness(x, fs, spans)
    clean = lambda v: (None if isinstance(v, float) and not np.isfinite(v) else
                       {k: clean(u) for k, u in v.items()} if isinstance(v, dict) else
                       [clean(u) for u in v] if isinstance(v, (list, tuple)) else v)
    if a.json:
        with open(a.json, 'w') as fh:
            json.dump(clean(out), fh, indent=1)
    lo_ = out['loudness']
    print('%s  %.3f BPM  I %.1f LUFS  TP %.1f dBTP' % (a.audio, 60 / T, lo_['integrated_lufs'], lo_['true_peak_dbtp']))
    k = out.get('kick')
    if k:
        e = k['envelope']['full']
        print('kick: %d beats, coherent %.2f, peak %.1f Hz (%s), tail %.1f Hz, full band -6/-20 dB at %s/%s ms' % (
            k['n_beats'], k['coherent_fraction'], k['spectrum_peak_hz'], k['spectrum_peak_note'],
            k['pitch']['tail_hz_last_60ms'], e['t_minus6_ms'], e['t_minus20_ms']))
        for nm, s in k['beat_slots'].items():
            if isinstance(s, dict):
                print('  %s %6.1f dBFS  %s' % (nm, s['level_25_250_dbfs'], ', '.join('%s Hz %s' % (p[0], p[1])
                                                                                    for p in s['peaks_hz_note_reldb'])))
    for bd, r in out.get('pump', {}).get('bands', {}).items():
        m = r.get('total', r.get('mid'))
        if m:
            print('pump %-10s depth %5.1f dB  back 50%% at %s ms  2nd-1st half %5.1f dB' % (
                bd, m['depth_db'], m['t_recover_50pct_ms'] and round(m['t_recover_50pct_ms']),
                m['second_half_minus_first_half_db']))

if __name__ == '__main__':
    sys.exit(main())
