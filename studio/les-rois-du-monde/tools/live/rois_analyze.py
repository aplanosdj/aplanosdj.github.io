#!/usr/bin/env python3
"""Measure the takes recorded by rois_record.py: loudness (ITU-R BS.1770 / EBU R128) per section,
peaks, dropouts, and the settings that give the gain reduction asked by the guide.

    uv run --with numpy --with soundfile --with pyloudnorm --with scipy \
        python rois_analyze.py takes.json report.json [--ducker-threshold-db -26] [--master-glue-threshold-db -8]

Takes used when present: MASTER, DRUMS PRE, DRUMS, MUSIC PRE, MUSIC, VOX, KICK, BASS, RISER, IMPACT,
A REVERB, B DELAY, C RUMBLE. Times follow the arrangement: 145 BPM, 4/4, bar 1 at 0 s.

Compressor models are simple (detector smoothed in dB with the device's attack/release, static curve
with ratio and knee); they are used to place thresholds, then checked on the next recorded pass.
"""
import json
import math
import sys

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy import signal

BPM = 145.0
SECTIONS = [("Intro", 1, 33), ("Smoke", 33, 65), ("Chant I", 65, 81), ("Procession", 81, 97),
            ("Chant II", 97, 113), ("Fire", 113, 145), ("Clairiere", 145, 161), ("Pont Rise", 161, 177),
            ("Rois", 177, 209), ("Embers", 209, 225), ("Outro", 225, 241), ("Drums", 241, 257)]


def bar_s(bar):
    return (bar - 1) * 4 * 60.0 / BPM


def load(path):
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    return x[:, :2], sr


def kweight(x, sr):
    m = pyln.Meter(sr)
    y = x.astype(np.float64)
    for f in m._filters.values():
        y = np.stack([f.apply_filter(y[:, c]) for c in range(y.shape[1])], 1)
    return y


def block_power(y, sr, block_s):
    n = int(round(sr * block_s))
    k = len(y) // n
    return (y[:k * n] ** 2).reshape(k, n, -1).mean(axis=1).sum(axis=1), n


def lufs_frames(x, sr):
    """Momentary loudness (400 ms) every 100 ms, from K-weighted 100 ms blocks."""
    p, _ = block_power(kweight(x, sr), sr, 0.1)
    mom = np.convolve(p, np.ones(4) / 4, mode="valid")
    return -0.691 + 10 * np.log10(mom + 1e-20)      # frame i covers [0.1 i, 0.1 i + 0.4) s


def gated(lufs_m):
    """BS.1770 gating over momentary frames (absolute -70, relative -10)."""
    p = 10 ** ((lufs_m + 0.691) / 10)
    a = lufs_m > -70
    if not a.any():
        return -np.inf
    rel = -0.691 + 10 * np.log10(p[a].mean()) - 10
    g = a & (lufs_m > rel)
    return float(-0.691 + 10 * np.log10(p[g].mean())) if g.any() else -np.inf


def short_term(lufs_m):
    p = 10 ** ((lufs_m + 0.691) / 10)
    st = np.convolve(p, np.ones(26) / 26, mode="valid")   # 3 s ≈ 26 momentary frames at 100 ms hop
    return -0.691 + 10 * np.log10(st + 1e-20)


def sec_slice(arr, hop_s, a, b, offset_s=0.0):
    """Momentary frames lying entirely inside bars [a, b) (a frame spans 0.4 s = 4 hops)."""
    i0 = math.ceil(max(0.0, (bar_s(a) - offset_s) / hop_s) - 1e-9)
    i1 = int(max(0, (bar_s(b) - offset_s) / hop_s)) - 3
    return arr[i0:max(i0, i1)]


def true_peak_db(x, sr):
    peak = 0.0
    step = sr * 20
    for i in range(0, len(x), step):
        seg = x[max(0, i - 64):i + step + 64]
        up = signal.resample_poly(seg, 4, 1, axis=0)
        peak = max(peak, float(np.abs(up).max()))
    return 20 * np.log10(peak + 1e-12)


def dropouts(x, sr):
    """Runs of digital silence of 3 ms or more inside audible music (CPU overload signature)."""
    s = np.abs(x).max(axis=1) < 1e-7
    out = []
    n3 = int(sr * 0.003)
    edges = np.flatnonzero(np.diff(np.concatenate([[0], s.astype(np.int8), [0]])))
    end = int(bar_s(257) * sr)
    for a, b in zip(edges[::2], edges[1::2]):
        if b - a < n3 or a >= end:
            continue
        pre = x[max(0, a - int(0.05 * sr)):a]
        post = x[b:b + int(0.05 * sr)]
        if len(pre) and len(post) and np.sqrt((pre ** 2).mean()) > 10 ** (-50 / 20) \
                and np.sqrt((post ** 2).mean()) > 10 ** (-50 / 20):
            out.append((round(a / sr, 3), round((b - a) / sr * 1000, 1)))
    return out


def detector_db(x, sr, rms_ms, attack_ms, release_ms):
    """1 ms detector level in dB: RMS over rms_ms, then attack/release smoothing in dB."""
    p, _ = block_power(x.astype(np.float64), sr, 0.001)
    p = p / 2.0                                         # mean over 2 channels -> per-channel power
    w = max(1, int(rms_ms))
    p = np.convolve(p, np.ones(w) / w, mode="same")
    lvl = 10 * np.log10(p + 1e-20)
    a, r = np.exp(-1.0 / attack_ms), np.exp(-1.0 / release_ms)
    out = np.empty_like(lvl)
    y = lvl[0]
    for i, v in enumerate(lvl):
        c = a if v > y else r
        y = c * y + (1 - c) * v
        out[i] = y
    return out


def gain_reduction(env_db, thr_db, ratio, knee_db):
    o = env_db - thr_db
    gr = np.zeros_like(o)
    hi = 2 * o > knee_db
    mid = np.abs(2 * o) <= knee_db
    gr[hi] = (1 - 1 / ratio) * o[hi]
    if knee_db > 0:
        gr[mid] = (1 - 1 / ratio) * (o[mid] + knee_db / 2) ** 2 / (2 * knee_db)
    return gr


def bandpass(x, sr, f0, q):
    w0 = 2 * np.pi * f0 / sr
    al = np.sin(w0) / (2 * q)
    b = np.array([al, 0, -al]) / (1 + al)
    a = np.array([1 + al, -2 * np.cos(w0), 1 - al]) / (1 + al)
    return signal.lfilter(b, a, x, axis=0)


def calibrate(env, active, ratio, knee, target):
    """Threshold giving a median gain reduction of `target` dB over the active 1 ms frames."""
    lo, hi = -60.0, 0.0
    for _ in range(40):
        mid = (lo + hi) / 2
        med = float(np.median(gain_reduction(env[active], mid, ratio, knee)))
        lo, hi = (mid, hi) if med > target else (lo, mid)
    thr = (lo + hi) / 2
    gr = gain_reduction(env[active], thr, ratio, knee)
    return thr, float(np.median(gr)), float(np.percentile(gr, 95))


def active_ms(env, sections, offset_s=0.0, below_max_db=20.0):
    """1 ms frames inside `sections` whose level is within below_max_db of that range's loud level."""
    m = np.zeros(len(env), bool)
    for a, b in sections:
        i0, i1 = int((bar_s(a) - offset_s) * 1000), int((bar_s(b) - offset_s) * 1000)
        seg = env[i0:i1]
        if len(seg):
            ref = np.percentile(seg, 95)
            m[i0:i1] = seg > ref - below_max_db
    return m


def main():
    takes = json.load(open(sys.argv[1], encoding="utf-8"))["takes"]
    out_path = sys.argv[2]
    opts = dict(zip(sys.argv[3::2], sys.argv[4::2]))
    rep = {"sections": {}, "takes": {}, "calibration": {}}
    audio = {}
    for name, t in takes.items():
        x, sr = load(t["file"])
        audio[name] = (x, sr)
        rep["takes"][name] = {"file": t["file"], "seconds": round(len(x) / sr, 2), "sr": sr}

    frames = {name: lufs_frames(x, sr) for name, (x, sr) in audio.items()}
    for name, (x, sr) in audio.items():
        fm = frames[name]
        info = rep["takes"][name]
        info["integrated_lufs"] = round(gated(fm), 2)
        info["sample_peak_db"] = round(20 * np.log10(np.abs(x).max() + 1e-12), 2)
        if name == "MASTER":
            info["true_peak_db"] = round(true_peak_db(x, sr), 2)
            info["clipped_samples"] = int((np.abs(x) >= 0.999).sum())
            info["dropouts"] = dropouts(x, sr)
            st = short_term(fm)
            info["lra_like_st_p10_p95"] = [round(float(np.percentile(st[st > -70], q)), 2) for q in (10, 95)]
    for sname, a, b in SECTIONS:
        row = {}
        for name in audio:
            fm = sec_slice(frames[name], 0.1, a, b)
            st = short_term(fm) if len(fm) > 26 else fm
            row[name] = {"lufs": round(gated(fm), 2), "st_max": round(float(st.max()), 2) if len(st) else None}
        rep["sections"][sname] = row

    # Vocal over music, on the frames where the voice is present.
    if "VOX" in frames and "MUSIC" in frames:
        v, m = frames["VOX"], frames["MUSIC"]
        n = min(len(v), len(m))
        diffs = {}
        for sname, a, b in SECTIONS:
            vv, mm = sec_slice(v[:n], 0.1, a, b), sec_slice(m[:n], 0.1, a, b)
            if len(vv) == 0 or gated(vv) < -45:
                continue
            on = vv > gated(vv) - 8
            if on.sum() < 20:
                continue
            p_v = 10 ** ((vv[on] + 0.691) / 10)
            p_m = 10 ** ((mm[on] + 0.691) / 10)
            diffs[sname] = round(float(10 * np.log10(p_v.mean() / max(p_m.mean(), 1e-20))), 2)
        rep["vox_minus_music_db"] = diffs

    # Thresholds for the guide's gain reductions.
    cal = rep["calibration"]
    if "DRUMS PRE" in audio:
        x, sr = audio["DRUMS PRE"]
        env = detector_db(x, sr, 5, 10, 200)
        act = active_ms(env, [(113, 145), (177, 209), (241, 257)])
        cal["DRUMS glue (4:1, 10 ms, 0.2 s)"] = dict(zip(("threshold_db", "median_gr", "p95_gr"),
                                                         map(lambda v: round(v, 2), calibrate(env, act, 4.0, 3.0, 2.0))))
    if "MUSIC PRE" in audio:
        x, sr = audio["MUSIC PRE"]
        env = detector_db(x, sr, 10, 30, 300)
        act = active_ms(env, [(177, 209)])
        cal["MUSIC glue (2:1, 30 ms, auto)"] = dict(zip(("threshold_db", "median_gr", "p95_gr"),
                                                        map(lambda v: round(v, 2), calibrate(env, act, 2.0, 3.0, 1.5))))
    if "VOX" in audio:
        x, sr = audio["VOX"]
        env = detector_db(bandpass(x, sr, 2000.0, 0.7071), sr, 10, 10, 180)
        vocal = [(a, b) for s, a, b in SECTIONS if s in rep.get("vox_minus_music_db", {})]
        act = active_ms(env, vocal, below_max_db=15)
        thr, med, p95 = calibrate(env, act, 3.0, 6.0, 2.5)
        cal["MUSIC ducker from VOX (3:1, band-pass 2 kHz)"] = {"threshold_db": round(thr, 2),
                                                              "median_gr": round(med, 2), "p95_gr": round(p95, 2)}
        old = float(opts.get("--ducker-threshold-db", -26))
        cal["MUSIC ducker at current threshold"] = {
            "threshold_db": old, "median_gr": round(float(np.median(gain_reduction(env[act], old, 3.0, 6.0))), 2)}

    # Master bus input = sum of everything that feeds the master (tracks and groups post mixer,
    # returns). Glue on the master: 2:1, 30 ms, auto release, 1 to 2 dB (GUIDE 7).
    feeds = ["KICK", "DRUMS", "BASS", "MUSIC", "RISER", "IMPACT", "VOX", "A REVERB", "B DELAY", "C RUMBLE"]
    if all(f in audio for f in feeds):
        sr = audio["KICK"][1]
        n = min(len(audio[f][0]) for f in feeds)
        mix = np.zeros((n, 2))
        for f in feeds:
            mix += audio[f][0][:n]
        env = detector_db(mix, sr, 10, 30, 300)
        act = active_ms(env, [(33, 145), (161, 241)])
        cal["MASTER glue (2:1, 30 ms, auto)"] = dict(zip(("threshold_db", "median_gr", "p95_gr"),
                                                         map(lambda v: round(v, 2), calibrate(env, act, 2.0, 3.0, 1.5))))
        old = float(opts.get("--master-glue-threshold-db", -8))
        cal["MASTER glue at current threshold"] = {
            "threshold_db": old, "median_gr": round(float(np.median(gain_reduction(env[act], old, 2.0, 3.0))), 2)}
        mf = lufs_frames(mix, sr)
        rep["takes"]["MASTER IN (sum)"] = {"integrated_lufs": round(gated(mf), 2),
                                           "sample_peak_db": round(20 * np.log10(np.abs(mix).max() + 1e-12), 2)}

    json.dump(rep, open(out_path, "w", encoding="utf-8"), indent=1, default=float)
    print(json.dumps({k: rep[k] for k in ("takes", "calibration") if k in rep}, indent=1, default=float))
    print("vox - music (dB):", rep.get("vox_minus_music_db"))
    print(f"{'section':11s}" + "".join(f"{n[:9]:>10s}" for n in audio))
    for sname, row in rep["sections"].items():
        print(f"{sname:11s}" + "".join(f"{row[n]['lufs']:>10.1f}" for n in audio))


if __name__ == "__main__":
    main()
