#!/usr/bin/env python3
"""kit_prep.py - choose, measure and collect the one-shot samples of the Rave Edit (SPEC.md section 7, owner "samples").

Runs on the Mac:
    uv run --with numpy --with soundfile --with scipy python kit_prep.py [--dry-run] [--all-kicks] [--top N] [--perc PATH]
    uv run --with numpy --with soundfile --with scipy python kit_prep.py --roles perc [--perc PATH] [--dry-run]
        (v03) measures and collects only the named drum / FX roles with a fixed source and merges them into the
        existing kit.json and kit_detail.json: every other role, file and number of the kit stays as it is

What it does
  1. Kick: measures every candidate the way the kick of track B was measured (ref_profile section 6:
     pitch sweep from zero crossings of the 30-400 Hz band, 20-120 Hz envelope, band shares, peak), then
     simulates what Simpler and the rig can do (transpose so that the tail sits at Bb1, fade out near an
     8th note, saturation) and ranks the candidates by distance to the reference. Keeps the best two.
  2. Tonal samples (bass, hoover, stabs): real pitch (fundamental, MIDI note, cents), chord of the stabs,
     Simpler Transpose / Detune so that a MIDI note plays its real pitch (note 60 plays a sample untransposed),
     lengths after transposition to the notes of the song.
  3. Copies (never moves) the chosen files into <project>/Samples/Imported/kit/ under role names; a source
     that is not WAV is converted to WAV 24 bit. Writes kit.json (contract, compact) and kit_detail.json
     (all measurements) next to them.

Only reads the sources. Writes only inside the kit folder. Re-runnable: same input, same output.
Note numbers are MIDI numbers; note names are scientific (A4 = 69 = 440 Hz, so Eb2 = 39 = 77.8 Hz),
which is what SPEC.md uses for frequencies. Live shows the same key one octave lower (39 = "D#1").
"""
import argparse
import json
import math
import os
import re
import shutil
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np
import scipy.signal as sg
import soundfile as sf

HOME = Path.home()
PACK = HOME / "Music/Ableton/User Library/Samples/APLANOS_RAVE_PACK"
JUNO = HOME / "Music/Ableton/User Library/Samples/Juno2_Hoover_woowah_CC0"
CORE = Path("/Applications/Ableton Live 12 Suite.app/Contents/App-Resources/Core Library/Samples")
CORE_DRUMS = CORE / "One Shots/Drums"
CORE_FX = CORE / "One Shots/FX"
UL = HOME / "Library/Caches/Ableton/PackDownloads/User Library/Samples"
BROOTLE = UL / "Studio Brootle Kicks"
SUBKICKS = UL / "SampleRadar/Sub Bass Weight/Sub Kicks"
PROJECT = HOME / "Music/Les Rois du Monde - Rave Edit Project"
KIT = PROJECT / "Samples/Imported/kit"

SR = 44100
BPM = 155.0
BEAT = 60.0 / BPM            # 0.38710 s
EIGHTH = BEAT / 2.0          # 0.19355 s
BAR = 4 * BEAT
BB1 = 440.0 * 2 ** ((34 - 69) / 12.0)   # 58.27 Hz, MIDI 34
NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

# Kick of track B (ref_profile.json, key "kick": coherent average of bars 9-16), numbers only.
REF = {
    "spectrum_peak_hz": 61.403, "low_band_median_hz": 76.376,
    "shares_db": [-8.212, -2.634, -6.369, -11.773, -21.785],     # 20-60, 60-120, 120-250, 250-2k, >2k
    "t_low_peak_ms": 108.753, "t_low_m6_ms": 185.125, "t_low_m12_ms": 207.823, "t_low_m20_ms": 219.501,
    "low_env_peak_db": -5.203, "peak_dbfs": -1.084,
    "sweep": [[5.5, 372.1], [8.3, 343.2], [12.0, 226.6], [16.1, 256.8], [20.5, 205.4], [25.6, 190.0],
              [31.5, 150.9], [38.2, 150.6], [45.2, 135.0], [53.1, 118.0], [62.0, 108.9], [71.9, 93.8],
              [83.0, 85.8], [95.4, 76.3], [109.0, 70.9], [123.7, 65.4], [139.4, 62.1], [156.0, 58.8],
              [173.3, 56.3], [191.5, 54.0], [210.2, 52.9]],
    "low_env_10ms": [-34.66, -23.57, -23.48, -17.73, -22.16, -12.53, -9.67, -7.79, -7.86, -6.29, -6.26, -5.66,
                     -7.25, -6.41, -6.24, -7.11, -7.61, -8.37, -9.49, -11.44, -14.27, -18.38, -26.29, -43.19],
    "full_env_10ms": [-11.84, -6.96, -5.51, -6.64, -5.64, -5.6, -6.53, -7.33, -7.53, -6.49, -5.96, -5.61,
                      -7.48, -6.34, -6.11, -7.18, -7.54, -8.38, -9.54, -11.33, -14.26, -18.01, -25.16, -32.72],
}
PITCH_T = [5, 20, 40, 60, 100, 140, 190]      # ms
BANDS = [(20, 60), (60, 120), (120, 250), (250, 2000), (2000, 20000)]
BAND_NAMES = ["20-60", "60-120", "120-250", "250-2k", ">2k"]
TAIL_WIN = (135.0, 195.0)                     # ms: window in which the "tail" pitch is read

# ----------------------------------------------------------------------------- candidates
CORE_KICKS = ["Kick 909 DMX 1.wav", "Kick 909 DMX LX.wav", "Kick 909 Prommer.wav", "Kick 909 ES.wav",
              "Kick 909 DMX 2.wav", "Kick 90s 1.wav", "Kick 90s 3.wav", "Kick Vinyl Prommer.wav",
              "Kick KUCKA 2.aif", "Kick Buss Ride.wav", "Kick PT Vinyl.wav", "Kick Synth Bass.aif",
              "Kick XYXY.wav", "Kick Buzzy Bang.wav", "Kick DECAP 3.wav", "Kick Mule Hit.wav",
              "Kick Distort.wav", "Kick KUCKA Distorted.aif", "Kick 909 1.aif", "Kick 909 2.wav",
              "Kick Analog 1.aif", "Kick Machine Loose.aif", "Kick Taka Slice.wav", "Kick Oracle.wav",
              "Kick Sub 909 Long.wav"]
BROOTLE_IDS = ["33 (2)", "4 (2) kick", "34 (2)", "29 (4)", "28 (2)", "29 (2)", "37 (2)", "9 (5)", "31 (5)",
               "8 (2)", "5 (1)", "4 (4) kick", "19 (3)", "17 (1)", "24 (1)", "26 (2)", "15 (2)", "13 (1)",
               "23 (3)", "21 (3)", "16 (5)", "24 (5)", "15 (3)"]
SUB_KICKS = ["Distorted Sub Kick 20.wav", "Sub Kick 37.wav", "Sub Kick 38.wav", "Sub Kick 72.wav",
             "Sub Kick 77.wav", "Sub Kick 19.wav", "Sub Kick 84.wav", "Sub Kick 06.wav", "Sub Kick 62.wav",
             "Sub Kick 64.wav", "Sub Kick 46.wav", "Sub Kick 12.wav", "Distorted Sub Kick 14.wav",
             "Distorted Sub Kick 07.wav"]
PACK_KICKS = ["APL_Kick_Hard_A_01.wav", "APL_Kick_Hard_A_02_long.wav", "APL_Kick_Punch_short.wav"]


def kick_candidates(all_kicks):
    c = [PACK / "01_DRUMS" / n for n in PACK_KICKS]
    c += [CORE_DRUMS / "Kick" / n for n in CORE_KICKS]
    c += [BROOTLE / ("Studio Brootle - free kicks pack %s.wav" % i) for i in BROOTLE_IDS]
    c += [SUBKICKS / n for n in SUB_KICKS]
    if all_kicks:
        seen = set(c)
        for d in (CORE_DRUMS / "Kick", BROOTLE, SUBKICKS):
            for p in sorted(d.iterdir()) if d.is_dir() else []:
                if p.suffix.lower() in (".wav", ".aif", ".aiff") and p not in seen:
                    c.append(p)
    return c


# Fixed choices (pack first; Core Library for what the pack does not have). Kick, bass, hoover and stabs are
# chosen by measurement below; the lists here are their candidates.
FIXED = {
    "clap": PACK / "01_DRUMS/APL_Clap_Rave.wav",
    "snare": PACK / "01_DRUMS/APL_Snare_909.wav",
    "hat_open": PACK / "01_DRUMS/APL_HatOpen.wav",
    "hat_closed": PACK / "01_DRUMS/APL_HatClosed.wav",
    "ride": CORE_DRUMS / "Ride/Ride 909.aif",
    "crash": CORE_DRUMS / "Cymbal/Crash 909.aif",
    "riser": PACK / "06_FX/APL_Riser_4bars_146.wav",
    "impact": PACK / "06_FX/APL_Impact_Down.wav",
    "noise_up": CORE_FX / "Riser White Noise.wav",
    "noise_down": CORE_FX / "Sweep White Noise Fall.wav",
}
ALTERNATIVES = {   # measured for comparison only, never copied
    "clap": [CORE_DRUMS / "Clap/Clap 909.aif", CORE_DRUMS / "Clap/Clap 909 Reviv.wav"],
    "snare": [CORE_DRUMS / "Snare/Snare 909 Hard 1.wav", CORE_DRUMS / "Snare/Snare 909 DMX.wav"],
    "hat_open": [CORE_DRUMS / "Hihat/Hihat Open 909.aif", CORE_DRUMS / "Hihat/Hihat Open 707.aif"],
    "hat_closed": [CORE_DRUMS / "Hihat/Hihat Closed 909.aif", CORE_DRUMS / "Hihat/Hihat Closed 808.aif"],
    "ride": [CORE_DRUMS / "Ride/Ride EDM Toned.wav", CORE_DRUMS / "Ride/Ride 707.aif"],
    "crash": [CORE_DRUMS / "Cymbal/Crash 707.wav", CORE_DRUMS / "Cymbal/Cymbal Acid House.aif"],
    "riser": [CORE_FX / "Riser Synth.wav", CORE_FX / "Riser Sine.wav"],
    "impact": [CORE_FX / "Impact Layered.wav", CORE_FX / "Impact Slam.wav"],
    "noise_up": [CORE_FX / "Riser Whoosh Up.wav", CORE_FX / "Swell Short Noise.wav", CORE_FX / "Swell Rusher.wav",
                 CORE_FX / "Riser Noise Gated.wav"],
    "noise_down": [CORE_FX / "Whoosh Down Dark.wav"],
}
# v03: the role "perc" (track PERC, the gallop 16th after each kick): a non-metallic one-shot, never a bell.
# First choice the 909 low tom (909 Core Kit, pad G#1 "Tom Low"), else the 808 low conga (808 Core Kit, E1). Their
# file names are looked up in the Core Library (plain AIFF / WAV there, unlike the able-encoded pack samples): the
# first file whose name holds every word of an entry of PERC_WORDS, in that order of preference. --perc PATH
# overrides the search.
PERC_CAND = [CORE_DRUMS / "Tom/Tom 909 Low.aif", CORE_DRUMS / "Tom/Tom 909 Lo.aif"]
PERC_WORDS = [("tom", "909", "lo|low"), ("conga", "808", "lo|low")]
BASS_CAND = [PACK / "02_BASS" / n for n in ("APL_Bass_Offbeat_A0.wav", "APL_Bass_Offbeat_C1.wav",
                                            "APL_Bass_Offbeat_E1.wav", "APL_Sub_A0_long.wav")]
HOOVER_CAND = [PACK / "03_HOOVER_LEAD" / n for n in ("APL_Hoover_A1.wav", "APL_Hoover_C2.wav", "APL_Hoover_E2.wav",
                                                     "APL_Hoover_A2.wav", "APL_Hoover_A1_long.wav")]
HOOVER_ALT = [JUNO / "11507__woowah__hoover-short.wav", JUNO / "11512__woowah__hardhouse-hoover.wav",
              JUNO / "11506__woowah__hooooover.wav"]
STAB_CAND = [PACK / "04_STABS" / n for n in ("APL_Stab_Am.wav", "APL_Stab_Am_oct.wav", "APL_Stab_F.wav",
                                             "APL_Stab_G.wav")]
# Notes of the song (SPEC section 3), MIDI numbers.
BASS_TARGETS = [("Db2", 37), ("D2", 38), ("Eb2", 39), ("Gb2", 42), ("Ab2", 44)]
HOOVER_TARGETS = [("Eb3", 51), ("F3", 53), ("Gb3", 54), ("Ab3", 56), ("Bb3", 58)]
MINOR_CHORDS = [("Ebm", 3), ("Abm", 8)]                       # (name, pitch class of the root)
MAJOR_CHORDS = [("Gb", 6), ("Db", 1), ("Cb", 11), ("Bb", 10)]
ROLE_ORDER = ["kick", "kick_alt", "clap", "snare", "perc", "hat_open", "hat_closed", "ride", "crash", "bass", "hoover",
              "stab_minor", "stab_major", "riser", "impact", "noise_up", "noise_down"]
FX_ROLES = ("riser", "impact", "noise_up", "noise_down")
# kit.json "processing": how each role is meant to be used (kick and kick_alt come from the kick search).
PROCESSING = {
    "clap": "Transpose 0. High-pass 200 Hz. Send to PLATE. Level by ear against the kick (target: under the kick by 6 to 8 dB peak).",
    "snare": "Roll and fills only. High-pass 150 Hz; in rolls automate Simpler volume or velocity up and a high-pass from 150 Hz to 1 kHz.",
    "perc": "v03 track PERC, the gallop: the 16th after each kick (steps 1, 5, 9, 13 at 64 / 100), drops and peaks only. Note 60, Transpose 0. High-pass 80 Hz, low-pass 3 kHz at 48 dB (about -20 dB at 4 kHz, -48 dB at 6 kHz), no sends, peak 10 dB under the kick.",
    "hat_open": "Off-beat 8th. High-pass 6 kHz. Keep the tail under an 8th (194 ms): if len20_ms is longer, 1-Shot Fade Out or Classic decay so that it is silent before the next kick. Target +7 dB above 7 kHz against the on-beat level.",
    "hat_closed": "16ths. High-pass 7 kHz. Velocity to volume 40 to 60 % so the accents of the pattern are heard.",
    "ride": "Peaks only. High-pass 5 kHz, 2 to 3 dB under the open hat. Converted from AIFF.",
    "crash": "First beat after each kick-out bar. High-pass 300 Hz, send to HALL. Converted from AIFF.",
    "bass": "Transpose and Detune as given, so MIDI 39 = Eb2 = 77.8 Hz. Mono. High-pass 30 Hz, low-pass or Saturator to taste; sidechain or volume shape so it only sounds on 16ths 3 and 4 of each beat; about 6 dB under the kick.",
    "hoover": "Transpose and Detune as given. High-pass 150 Hz, chorus or widening above 250 Hz only, send to HALL and DELAY. The pitch movement at the start of the file is part of the sound: see pitch_settles_at_ms.",
    "stab_minor": "Root-note MIDI. Transpose and Detune as given. High-pass 180 Hz, pumping on the off-beat 8th, send to PLATE.",
    "stab_major": "Root-note MIDI. Transpose and Detune as given. Same chain as the minor stab so both sound like one instrument.",
    "riser": "See transpose_to_fit to make it last a whole number of bars at 155 BPM; high-pass rising with the build; cut at the drop.",
    "impact": "On the first beat of each drop, note 60. High-pass 30 Hz, mono below 120 Hz, send to HALL.",
    "noise_up": "Layer under the riser in builds; high-pass 300 Hz; see transpose_to_fit.",
    "noise_down": "After each drop entry and into breaks, note 60; high-pass 300 Hz, send to HALL.",
}


# ----------------------------------------------------------------------------- small helpers
def db10(p):
    return 10.0 * np.log10(np.maximum(p, 1e-14))


def db20(a):
    return 20.0 * math.log10(max(float(a), 1e-7))


def rnd(v, n=2):
    if v is None:
        return None
    v = float(v)
    return None if (math.isnan(v) or math.isinf(v)) else round(v, n)


def hz_to_midi(f):
    return 69.0 + 12.0 * math.log2(f / 440.0)


def midi_to_hz(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)


def note_name(m):
    m = int(round(m))
    return "%s%d" % (NAMES[m % 12], m // 12 - 1)


def pitch_fields(f0):
    """f0 -> nearest MIDI note, cents, and the Simpler tuning that makes MIDI note n sound at pitch n."""
    p = hz_to_midi(f0)
    n = int(round(p))
    off = 60.0 - p
    tr = int(round(off))
    return {"f0_hz": rnd(f0, 2), "midi_note": n, "note": note_name(n), "cents": rnd(100 * (p - n), 1),
            "simpler_transpose": tr, "simpler_detune_cents": rnd(100 * (off - tr), 1)}


class Unreadable(Exception):
    pass


def read_audio(path):
    path = Path(path)
    if not path.is_file():
        raise Unreadable("missing")
    with open(path, "rb") as f:
        head = f.read(4096)
    if head[:4] == b"FORM" and head[8:12] == b"AIFC" and b"able" in head:
        raise Unreadable("AIFF-C 'able' compression")
    try:
        x, sr = sf.read(str(path), dtype="float64", always_2d=True)
        info = sf.info(str(path))
    except Exception as e:                                   # noqa: BLE001
        raise Unreadable(str(e)[:80])
    if len(x) < 64:
        raise Unreadable("empty")
    return x, sr, info.format, info.subtype


def to_sr(x, sr):
    if sr == SR:
        return x
    fr = Fraction(SR, sr)
    return sg.resample_poly(x, fr.numerator, fr.denominator, axis=0)


def bandpass(x, lo, hi, order=4):
    sos = sg.butter(order, [lo, hi], btype="band", fs=SR, output="sos")
    return sg.sosfiltfilt(sos, x)


def smooth_power(p, win_s):
    n = max(1, int(round(win_s * SR)))
    if n % 2 == 0:
        n += 1
    if len(p) <= n:
        return np.full(len(p), float(np.mean(p)))
    c = np.cumsum(np.concatenate([[0.0], p]))
    out = (c[n:] - c[:-n]) / n
    pad = n // 2
    return np.concatenate([np.full(pad, out[0]), out, np.full(pad, out[-1])])


def onset_index(x, thresh_db=-30.0):
    a = np.abs(x).max(axis=1)
    return int(np.argmax(a > a.max() * 10 ** (thresh_db / 20.0)))


def basic_measure(x, sr):
    """Fields common to every role, measured on the file as it is (all channels)."""
    a = np.abs(x).max(axis=1)
    peak = float(a.max())
    on = onset_index(x)
    env = db10(smooth_power((x ** 2).mean(axis=1), 0.005) if sr == SR else
               np.convolve((x ** 2).mean(axis=1), np.ones(int(0.005 * sr)) / int(0.005 * sr), "same"))
    ipk = int(np.argmax(env))

    def last_above(th):
        idx = np.where(env > env[ipk] - th)[0]
        return (int(idx[-1]) - on) / sr

    def first_below(th):
        idx = np.where((np.arange(len(env)) > ipk) & (env < env[ipk] - th))[0]
        return ((int(idx[0]) if len(idx) else len(env)) - on) / sr

    n = len(x)
    nf = 1 << int(math.ceil(math.log2(max(n, 4096))))
    P = (np.abs(np.fft.rfft(x, nf, axis=0)) ** 2).mean(axis=1)
    f = np.fft.rfftfreq(nf, 1.0 / sr)
    sel = (f >= 20) & (f <= 20000)
    tot = P[sel].sum() + 1e-30
    return {"sample_rate": int(sr), "channels": int(x.shape[1]), "duration_s": rnd(n / sr, 4),
            "peak_dbfs": rnd(db20(peak), 2), "rms_dbfs": rnd(db10((x ** 2).mean()), 2),
            "onset_ms": rnd(1e3 * on / sr, 2), "t_peak_ms": rnd(1e3 * (ipk - on) / sr, 1),
            "t12_ms": rnd(1e3 * first_below(12), 1), "len20_ms": rnd(1e3 * last_above(20), 1),
            "len30_ms": rnd(1e3 * last_above(30), 1),
            "centroid_hz": rnd((f[sel] * P[sel]).sum() / tot, 0),
            "share_gt7k_db": rnd(db10(P[(f >= 7000) & (f <= 20000)].sum() / tot), 1),
            "share_lt200_db": rnd(db10(P[(f >= 20) & (f < 200)].sum() / tot), 1),
            "side_mid_db": rnd(db10(((x[:, 0] - x[:, 1]) ** 2).mean() / max(((x[:, 0] + x[:, 1]) ** 2).mean(), 1e-14)), 1)
            if x.shape[1] == 2 else None}


def fx_measure(x, sr):
    """Shape of a riser / sweep / impact: where the level peaks and where the spectrum goes."""
    m = x.mean(axis=1)
    n = len(m)
    win = max(8, int(0.05 * sr))
    env = db10(np.convolve((x ** 2).mean(axis=1), np.ones(win) / win, "same"))
    ipk = int(np.argmax(env))
    out = {"t_env_max_s": rnd(ipk / sr, 3), "env_max_at_fraction": rnd(ipk / n, 3)}
    for frac in (0.1, 0.5, 0.9):
        out["level_at_%d%%_db" % int(frac * 100)] = rnd(env[int(frac * (n - 1))] - env[ipk], 1)
    cents = []
    for a, b in ((0.0, 1 / 3), (1 / 3, 2 / 3), (2 / 3, 1.0)):
        seg = m[int(a * n):int(b * n)]
        P = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
        f = np.fft.rfftfreq(len(seg), 1.0 / sr)
        sel = (f >= 20) & (f <= 20000)
        cents.append(rnd((f[sel] * P[sel]).sum() / (P[sel].sum() + 1e-30), 0))
    out["centroid_thirds_hz"] = cents
    return out


# ----------------------------------------------------------------------------- kick analysis
NF = 1 << 17
FREQ = np.fft.rfftfreq(NF, 1.0 / SR)
NBEAT = int(round(BEAT * SR))
PRE = int(0.010 * SR)
_K = int(0.005 * SR)
_R = 0.5 - 0.5 * np.cos(np.pi * (np.arange(_K) + 0.5) / _K)
TAPER = np.ones(NBEAT)
TAPER[:_K] = _R
TAPER[-_K:] = _R[::-1]
REF_SW_T = np.array([p[0] for p in REF["sweep"]])
REF_SW_F = np.array([p[1] for p in REF["sweep"]])


def pitch_track(seg, max_ms=600.0):
    """Zero-crossing periods of the 30-400 Hz band (same method as ref_profile). seg[0] = onset.
    Returns (time of each period in ms, frequency in Hz), only where the band is within 35 dB of its peak."""
    n = min(len(seg), int(max_ms * SR / 1000)) + PRE
    buf = np.zeros(n)
    buf[PRE:] = seg[:n - PRE]
    lp = bandpass(buf, 30, 400)
    zc = np.where((lp[:-1] < 0) & (lp[1:] >= 0))[0]
    if len(zc) < 2:
        return np.array([]), np.array([])
    zt = (zc + lp[zc] / (lp[zc] - lp[zc + 1]) - PRE) / SR
    per = np.diff(zt)
    tm = 0.5 * (zt[1:] + zt[:-1])
    fr = 1.0 / per
    env = db10(smooth_power(lp ** 2, 0.005))
    lvl = env[np.clip((tm * SR).astype(int) + PRE, 0, n - 1)]
    ok = (tm >= 0) & (fr > 20) & (fr < 500) & (lvl > env.max() - 35)
    return 1e3 * tm[ok], fr[ok]


def pitch_at(tm, fr, q):
    if len(tm) < 2 or q < tm[0] - 4 or q > tm[-1] + 6:
        return float("nan")
    return float(2 ** np.interp(q, tm, np.log2(fr)))


def tail_after(tm, fr, rate):
    """Tail pitch after playing the sample at `rate` (time / rate, frequency * rate). Returns (Hz, short)."""
    if len(tm) < 2:
        return float("nan"), True
    t2 = tm / rate
    f2 = fr * rate
    sel = (t2 >= TAIL_WIN[0]) & (t2 <= TAIL_WIN[1])
    if sel.sum() >= 2:
        return float(np.median(f2[sel])), False
    sel = t2 >= t2[-1] - 40
    return float(np.median(f2[sel])), True


def solve_tune(tm, fr):
    """Semitones (Simpler Transpose + Detune) that bring the tail to Bb1."""
    best = (0.0, 1e9, True)
    grid = np.round(np.arange(-14.0, 14.001, 0.05), 2)
    res = []
    for s in grid:
        tail, short = tail_after(tm, fr, 2 ** (s / 12.0))
        if not math.isnan(tail):
            res.append((s, abs(12 * math.log2(tail / BB1)), short))
    if not res:
        return best
    good = [r for r in res if r[1] < 0.08]
    return min(good, key=lambda r: abs(r[0])) if good else min(res, key=lambda r: r[1])


def transpose(seg, semis):
    if abs(semis) < 1e-6:
        return seg.copy()
    fr = Fraction(2 ** (-semis / 12.0)).limit_denominator(400)
    return sg.resample_poly(seg, fr.numerator, fr.denominator)


def shape(seg, fade_start_ms, fade_len_ms, drive_db):
    """Simpler fade out (linear) then a saturator (tanh, peak kept), in the order of the device chain."""
    y = seg.copy()
    if fade_start_ms is not None:
        a = int(fade_start_ms * SR / 1000)
        b = a + max(1, int(fade_len_ms * SR / 1000))
        g = np.ones(len(y))
        if a < len(y):
            g[a:min(b, len(y))] = np.linspace(1.0, 0.0, b - a)[:max(0, min(b, len(y)) - a)]
            g[min(b, len(y)):] = 0.0
        y *= g
    if drive_db > 0:
        pk = np.abs(y).max() + 1e-12
        k = 10 ** (drive_db / 20.0)
        y = np.tanh(k * y / pk) / np.tanh(k) * pk
    return y


def kick_metrics(seg):
    """Measures one beat (155 BPM) of a kick whose onset is seg[0], like ref_profile kick.py."""
    buf = np.zeros(NBEAT)
    k = min(len(seg), NBEAT - PRE)
    buf[PRE:PRE + k] = seg[:k]
    X = np.abs(np.fft.rfft(buf * TAPER, NF)) ** 2
    low = (FREQ >= 25) & (FREQ <= 250)
    tot = X[(FREQ >= 20) & (FREQ < 20000)].sum() + 1e-30
    shares = [float(db10(X[(FREQ >= lo) & (FREQ < hi)].sum() / tot)) for lo, hi in BANDS]
    c = (FREQ >= 20) & (FREQ < 250)
    cum = np.cumsum(X[c])
    t = (np.arange(NBEAT) - PRE) / SR
    e_low = db10(smooth_power(bandpass(buf, 20, 120) ** 2, 0.010))
    e_full = db10(smooth_power(buf ** 2, 0.010))
    ipk = int(np.argmax(e_low))

    def t_below(e, i0, th):
        idx = np.where((np.arange(NBEAT) > i0) & (e < e[i0] - th))[0]
        return 1e3 * float(t[idx[0]]) if len(idx) else float("nan")

    ifull = int(np.argmax(e_full))
    tm, fr = pitch_track(seg, max_ms=1e3 * (NBEAT - PRE) / SR)
    idx10 = PRE + 441 * np.arange(24)
    return {"spectrum_peak_hz": float(FREQ[low][np.argmax(X[low])]),
            "low_band_median_hz": float(FREQ[c][np.searchsorted(cum, 0.5 * cum[-1])]),
            "shares_db": shares, "peak_dbfs": db20(np.abs(buf).max()),
            "t_low_peak_ms": 1e3 * float(t[ipk]),
            "t_low_m6_ms": t_below(e_low, ipk, 6), "t_low_m12_ms": t_below(e_low, ipk, 12),
            "t_low_m20_ms": t_below(e_low, ipk, 20), "t_full_m20_ms": t_below(e_full, ifull, 20),
            "low_rel": e_low[idx10] - e_low[ipk], "full_rel": e_full[idx10] - e_full[idx10].max(),
            "pitch": [pitch_at(tm, fr, q) for q in PITCH_T],
            "tail_hz": tail_after(tm, fr, 1.0)[0]}


REF_LOW_REL = np.array(REF["low_env_10ms"]) - REF["low_env_peak_db"]
REF_FULL_REL = np.array(REF["full_env_10ms"]) - max(REF["full_env_10ms"])
REF_PITCH = [pitch_at(REF_SW_T, REF_SW_F, q) for q in PITCH_T]


def kick_score(m):
    """Distance to the kick of track B. Lower is closer. Components in semitones and dB."""
    pe = []
    for q, fc, fr_ in zip(PITCH_T, m["pitch"], REF_PITCH):
        if q == 5:
            continue                                    # the click: zero crossings mean little there
        pe.append(12.0 if math.isnan(fc) else min(abs(12 * math.log2(fc / fr_)), 12.0))
    pitch = float(np.mean(pe))
    lo = float(np.mean(np.minimum(np.abs(np.maximum(m["low_rel"][:23], -35) - np.maximum(REF_LOW_REL[:23], -35)), 15)))
    fu = float(np.mean(np.minimum(np.abs(np.maximum(m["full_rel"][:23], -25) - np.maximum(REF_FULL_REL[:23], -25)), 15)))
    band = float(np.mean(np.minimum(np.abs(np.array(m["shares_db"]) - np.array(REF["shares_db"])), 15)))
    return {"score": pitch + 0.5 * (lo + fu) / 2 + 0.3 * band, "pitch_err_st": pitch, "env_low_err_db": lo,
            "env_full_err_db": fu, "band_err_db": band}


def analyse_kick(path, do_grid):
    x, sr, fmt, sub = read_audio(path)
    xa = to_sr(x, sr)
    mono = xa.mean(axis=1)
    on = onset_index(xa)
    seg = mono[on:on + int(1.2 * SR)]
    raw = kick_metrics(seg)
    tm, fr = pitch_track(seg)
    semis, tune_err, short = solve_tune(tm, fr)
    tuned = transpose(seg, semis)
    best = None
    grid = [(165.0, 60.0, 0.0)]
    if do_grid:
        grid = [(fs, fl, d) for d in (0.0, 6.0, 12.0, 18.0) for fs in (150.0, 160.0, 170.0, 180.0, 190.0)
                for fl in (20.0, 30.0, 40.0, 60.0)]
    best_nodrive = None
    for fs, fl, d in grid:
        m = kick_metrics(shape(tuned, fs, fl, d))
        s = kick_score(m)
        cand = (s["score"], fs, fl, d, m, s)
        if best is None or cand[0] < best[0]:
            best = cand
        if d == 0.0 and (best_nodrive is None or cand[0] < best_nodrive[0]):
            best_nodrive = cand
    _, fs, fl, d, m, s = best
    rate = 2 ** (semis / 12.0)
    dur = len(x) / sr
    end_ms = fs + fl
    tr = int(round(semis))
    return {"name": Path(path).name, "source_path": str(path), "format": "%s %s" % (fmt, sub),
            "sample_rate": sr, "channels": x.shape[1], "duration_s": dur, "onset_ms": 1e3 * on / SR,
            "peak_dbfs": db20(np.abs(x).max()), "rms_dbfs": float(db10((x ** 2).mean())),
            "raw": raw, "raw_score": kick_score(raw),
            "tune_semitones": float(semis), "tune_residual_st": float(tune_err), "tail_short": bool(short),
            "simpler_transpose": tr, "simpler_detune_cents": round(100 * (semis - tr), 0),
            "fade_start_ms": fs, "fade_len_ms": fl, "drive_db": d,
            "end_fraction_of_file": min(1.0, (on / SR + end_ms / 1000.0 * rate) / dur),
            "proc": m, "proc_score": s, "nodrive_score": best_nodrive[5]["score"],
            "nodrive_fade": [best_nodrive[1], best_nodrive[2]],
            "band_gap_db": [r - c for r, c in zip(REF["shares_db"], m["shares_db"])]}


def kick_row(rank, k):
    r, p = k["raw"], k["proc"]
    return {"rank": rank, "name": k["name"], "score": rnd(k["proc_score"]["score"]),
            "score_no_saturation": rnd(k["nodrive_score"]), "score_raw_file": rnd(k["raw_score"]["score"]),
            "pitch_err_st": rnd(k["proc_score"]["pitch_err_st"]), "env_low_err_db": rnd(k["proc_score"]["env_low_err_db"], 1),
            "env_full_err_db": rnd(k["proc_score"]["env_full_err_db"], 1), "band_err_db": rnd(k["proc_score"]["band_err_db"], 1),
            "raw_tail_hz": rnd(r["tail_hz"], 1), "raw_spectrum_peak_hz": rnd(r["spectrum_peak_hz"], 1),
            "raw_pitch_hz": [rnd(v, 0) for v in r["pitch"]],
            "raw_low_env_m20_ms": rnd(r["t_low_m20_ms"], 0), "raw_full_env_m20_ms": rnd(r["t_full_m20_ms"], 0),
            "raw_low_env_peak_ms": rnd(r["t_low_peak_ms"], 0),
            "raw_shares_db": [rnd(v, 1) for v in r["shares_db"]],
            "duration_s": rnd(k["duration_s"], 3), "peak_dbfs": rnd(k["peak_dbfs"], 1),
            "transpose_st": k["simpler_transpose"], "detune_cents": k["simpler_detune_cents"],
            "tail_short": k["tail_short"], "fade_start_ms": k["fade_start_ms"], "fade_len_ms": k["fade_len_ms"],
            "sim_drive_db": k["drive_db"],
            "proc_pitch_hz": [rnd(v, 0) for v in p["pitch"]], "proc_spectrum_peak_hz": rnd(p["spectrum_peak_hz"], 1),
            "proc_low_env_m6_m12_m20_ms": [rnd(p["t_low_m6_ms"], 0), rnd(p["t_low_m12_ms"], 0), rnd(p["t_low_m20_ms"], 0)],
            "proc_low_env_peak_ms": rnd(p["t_low_peak_ms"], 0),
            "proc_shares_db": [rnd(v, 1) for v in p["shares_db"]],
            "eq_gap_db": [rnd(v, 1) for v in k["band_gap_db"]],
            "source_path": k["source_path"]}


def kick_processing(k):
    g = k["band_gap_db"]
    end_ms = k["fade_start_ms"] + k["fade_len_ms"]
    eq = []
    for name, v in zip(BAND_NAMES, g):
        if abs(v) >= 1.5:
            eq.append("%s %+.1f dB" % (name, v))
    return {
        "simpler": "Transpose %+d st, Detune %+d ct (tail %.1f Hz -> Bb1 58.3 Hz). Voices 1." % (
            k["simpler_transpose"], int(k["simpler_detune_cents"]), k["raw"]["tail_hz"]),
        "length": "full level until %d ms then linear fade of %d ms (silent at %d ms). 1-Shot mode: End at %.1f %% of the "
                  "file and Fade Out %d ms. Or Classic mode: sustain at full level, MIDI notes of 0.5 beat (193.5 ms) "
                  "minus about %d ms and Release %d ms." % (
                      k["fade_start_ms"], k["fade_len_ms"], end_ms, 100 * k["end_fraction_of_file"], k["fade_len_ms"],
                      max(0, round(193.5 - k["fade_start_ms"])), k["fade_len_ms"]),
        "saturation": ("simulated tanh drive that matched best: %d dB (Saturator after Simpler, soft or analog clip, "
                       "output trimmed)" % k["drive_db"]) if k["drive_db"] > 0 else
                      "none needed in the simulation (0 dB drive matched best)",
        "eq_after_saturation": ("reference minus candidate per band after tune, fade and drive: " + ", ".join(eq))
                               if eq else "band shares within 1.5 dB of the reference",
        "sim": {"transpose_st_exact": rnd(k["tune_semitones"]), "fade_start_ms": k["fade_start_ms"],
                "fade_len_ms": k["fade_len_ms"], "drive_db": k["drive_db"],
                "end_fraction_of_file": rnd(k["end_fraction_of_file"], 4),
                "eq_gap_db": dict(zip(BAND_NAMES, [rnd(v, 1) for v in g]))},
    }


# ----------------------------------------------------------------------------- tonal analysis
def acf_f0(frame, sr, fmin, fmax):
    w = (frame - frame.mean()) * np.hanning(len(frame))
    n = len(w)
    ac = np.fft.irfft(np.abs(np.fft.rfft(w, 2 * n)) ** 2)[:n]
    if ac[0] <= 0:
        return float("nan"), 0.0
    ac = ac / ac[0]
    lo = max(2, int(sr / fmax))
    hi = min(int(sr / fmin), n - 2)
    seg = ac[lo:hi]
    pk, _ = sg.find_peaks(seg)
    if len(pk) == 0:
        return float("nan"), 0.0
    top = seg[pk].max()
    i = int(pk[np.argmax(seg[pk] >= 0.85 * top)]) + lo
    a, b, c = ac[i - 1], ac[i], ac[i + 1]
    d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
    return sr / (i + d), float(b)


def f0_track(m, sr, fmin, fmax):
    L = int(sr * 3.5 / fmin)
    L = min(L, max(256, len(m) // 2))
    hop = int(0.005 * sr)
    ts, fs_, cl = [], [], []
    pk = np.abs(m).max()
    for a in range(0, len(m) - L, hop):
        fr = m[a:a + L]
        if np.sqrt((fr ** 2).mean()) < pk * 10 ** (-30 / 20.0):
            continue
        f, c = acf_f0(fr, sr, fmin, fmax)
        if not math.isnan(f):
            ts.append((a + L / 2) / sr)
            fs_.append(f)
            cl.append(c)
    return np.array(ts), np.array(fs_), np.array(cl)


def refine_f0(m, sr, f0, kmax=10):
    """Harmonic fit on a zero-padded spectrum: amplitude-weighted mean of f_k / k."""
    n = len(m)
    nf = 1 << (int(math.ceil(math.log2(n))) + 3)
    X = np.abs(np.fft.rfft(m * np.hanning(n), nf))
    f = np.fft.rfftfreq(nf, 1.0 / sr)
    num = den = 0.0
    levels = []
    for k in range(1, kmax + 1):
        fc = k * f0
        if fc > min(5000, sr / 2 - 100):
            break
        sel = np.where((f > fc * 2 ** (-40 / 1200)) & (f < fc * 2 ** (40 / 1200)))[0]
        if len(sel) < 3:
            continue
        i = int(sel[np.argmax(X[sel])])
        a, b, c = X[i - 1], X[i], X[i + 1]
        d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
        fk = (i + d) * sr / nf
        num += b * fk / k
        den += b
        levels.append(b)
    if den == 0:
        return f0, []
    top = max(levels)
    return num / den, [rnd(20 * math.log10(max(v / top, 1e-6)), 1) for v in levels[:6]]


def analyse_note(path, fmin, fmax):
    """Single-note sample (bass, hoover): settled fundamental and the pitch movement before it."""
    x, sr, fmt, sub = read_audio(path)
    out = basic_measure(x, sr)
    m = x.mean(axis=1)
    on = onset_index(x)
    ts, fs_, cl = f0_track(m[on:], sr, fmin, fmax)
    if len(fs_) < 3:
        out.update({"f0_hz": None, "notes": "pitch not readable"})
        return out
    med = float(np.median(fs_[len(fs_) // 3:]))
    stable = np.abs(12 * np.log2(fs_ / med)) < 0.3
    t0 = float(ts[stable][0])
    t1 = float(ts[stable][-1])
    a = on + int(max(0.0, t0 - 0.01) * sr)
    b = on + int((t1 + 0.01) * sr)
    f0, harm = refine_f0(m[a:b], sr, med)
    out.update(pitch_fields(f0))
    out.update({"f0_track_median_hz": rnd(med, 2), "f0_start_hz": rnd(fs_[0], 1), "f0_end_hz": rnd(fs_[-1], 1),
                "f0_min_hz": rnd(fs_.min(), 1), "f0_max_hz": rnd(fs_.max(), 1),
                "pitch_settles_at_ms": rnd(1e3 * t0, 0), "stable_share": rnd(float(stable.mean()), 2),
                "clarity": rnd(float(np.median(cl)), 2), "harmonics_db": harm, "format": "%s %s" % (fmt, sub)})
    return out


def spectrum_peaks(m, sr, fmin=40.0, fmax=2500.0):
    n = len(m)
    nf = 1 << (int(math.ceil(math.log2(n))) + 3)
    X = np.abs(np.fft.rfft(m * np.hanning(n), nf))
    f = np.fft.rfftfreq(nf, 1.0 / sr)
    band = (f >= fmin) & (f <= fmax)
    d = 20 * np.log10(np.maximum(X / X[band].max(), 1e-9))
    idx, _ = sg.find_peaks(d, height=-36.0, prominence=6.0)
    idx = [i for i in idx if fmin <= f[i] <= fmax]
    peaks = []
    for i in idx:
        a, b, c = d[i - 1], d[i], d[i + 1]
        dd = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
        peaks.append(((i + dd) * sr / nf, float(b)))
    keep = []
    for fq, lv in peaks:                                   # drop window side lobes of a much stronger neighbour
        if not any(abs(fq - f2) < 40 and l2 > lv + 24 for f2, l2 in peaks):
            keep.append((fq, lv))
    return keep


CHORDS = {(0, 4, 7): "", (0, 3, 7): "m", (0, 4, 7, 10): "7", (0, 3, 7, 10): "m7", (0, 4, 7, 11): "maj7",
          (0, 7): "5", (0,): " (single note)", (0, 3): "m (no 5th)", (0, 4): " (no 5th)"}


def analyse_chord(path):
    """Chord stab: notes present (fundamentals), root, quality, tuning."""
    x, sr, fmt, sub = read_audio(path)
    out = basic_measure(x, sr)
    m = x.mean(axis=1)
    on = onset_index(x)
    end = on + int((out["len20_ms"] / 1000.0) * sr)
    seg = m[on:max(end, on + int(0.15 * sr))]
    peaks = spectrum_peaks(seg, sr)

    def fundamentals(floor_db):
        fs = []
        for fq, lv in sorted(peaks):
            harmonic = False
            for f0, _ in fs:
                k = fq / f0
                if round(k) >= 2 and abs(1200 * math.log2(k / round(k))) < 30:
                    harmonic = True
                    break
            if not harmonic and lv > floor_db:
                fs.append((fq, lv))
        return fs

    def is_chord(fs):
        pcs_ = sorted({int(round(hz_to_midi(fq))) % 12 for fq, _ in fs})
        return any(tuple(sorted({(q - r) % 12 for q in pcs_})) in CHORDS for r in pcs_)

    # weak partials (reverb, noise, inharmonic dirt) hide the chord: take the strongest partials first and
    # lower the floor only while no chord is found
    funds = fundamentals(-30.0)
    for floor_db in (-14.0, -10.0, -18.0, -24.0):
        cand = fundamentals(floor_db)
        if len({int(round(hz_to_midi(fq))) % 12 for fq, _ in cand}) >= 3 and is_chord(cand):
            funds = cand
            out["chord_floor_db"] = floor_db
            break
    out["spectrum_peaks"] = [[rnd(fq, 1), note_name(hz_to_midi(fq)), rnd(100 * (hz_to_midi(fq) - round(hz_to_midi(fq))), 0),
                              rnd(lv, 0)] for fq, lv in sorted(peaks)[:16]]
    out["fundamentals"] = [[rnd(fq, 1), note_name(hz_to_midi(fq)), rnd(100 * (hz_to_midi(fq) - round(hz_to_midi(fq))), 0),
                            rnd(lv, 0)] for fq, lv in funds]
    out["format"] = "%s %s" % (fmt, sub)
    if not funds:
        out.update({"f0_hz": None, "chord": None, "notes": "no clear partials"})
        return out
    midis = [hz_to_midi(fq) for fq, _ in funds]
    pcs = sorted({int(round(p)) % 12 for p in midis})
    best = None
    for root in pcs:
        iv = tuple(sorted({(p - root) % 12 for p in pcs}))
        if iv in CHORDS:
            lowest = min(p for p in midis if int(round(p)) % 12 == root)
            cand = (len(iv), -lowest, root, iv)
            if best is None or cand > best:
                best = cand
    w = np.array([10 ** (lv / 20.0) for _, lv in funds])
    cents = float(np.sum(w * np.array([100 * (p - round(p)) for p in midis])) / w.sum())
    if best is None:
        out.update({"f0_hz": None, "chord": "unrecognised, pitch classes " + " ".join(NAMES[p] for p in pcs),
                    "tuning_cents": rnd(cents, 1)})
        return out
    _, _, root, iv = best
    root_midi = min(int(round(p)) for p in midis if int(round(p)) % 12 == root)
    f0 = midi_to_hz(root_midi + cents / 100.0)
    out.update(pitch_fields(f0))
    low = int(round(min(midis)))
    out.update({"chord": NAMES[root] + CHORDS[iv], "quality": "minor" if 3 in iv else ("major" if 4 in iv else "open"),
                "root_pc": root, "tuning_cents": rnd(cents, 1),
                "voicing": [note_name(p) for p in sorted(midis)],
                "lowest_note": note_name(low), "root_position": low % 12 == root})
    return out


def after_transposition(meas, src_midi, targets):
    """Length of the sample when it is played at each target note (rate = 2^(shift/12))."""
    rows = []
    body = meas["duration_s"] - meas["onset_ms"] / 1000.0
    for label, n in targets:
        shift = n - src_midi
        rate = 2 ** (shift / 12.0)
        l20 = meas["len20_ms"] / rate
        rows.append({"target": label, "midi": n, "hz": rnd(midi_to_hz(n), 1), "shift_st": rnd(shift, 2),
                     "duration_ms": rnd(1e3 * body / rate, 0), "len20_ms": rnd(l20, 0),
                     "len30_ms": rnd(meas["len30_ms"] / rate, 0), "shorter_than_8th": bool(l20 < 1e3 * EIGHTH)})
    return rows


def chord_targets(root_midi, chords):
    """For each chord of the song: the root note below and above that is nearest to the sample's own root."""
    t = []
    for name, pc in chords:
        d = (pc - root_midi) % 12
        opts = sorted({d, d - 12}, key=abs)
        for o in opts:
            if abs(o) <= 7:
                t.append(("%s (root %s)" % (name, note_name(root_midi + o)), root_midi + o))
    return t


# ----------------------------------------------------------------------------- main
def measure_plain(path, fx=False):
    x, sr, fmt, sub = read_audio(path)
    out = basic_measure(x, sr)
    out["format"] = "%s %s" % (fmt, sub)
    if fx:
        out.update(fx_measure(x, sr))
    return out


def safe(fn, *a, **k):
    try:
        return fn(*a, **k)
    except Unreadable as e:
        return {"unreadable": str(e)}


def collect(role, src, dry):
    """Copy (WAV) or convert to WAV 24 bit (anything else). Returns (file name, how)."""
    src = Path(src)
    dst = KIT / (role + ".wav")
    if dry:
        return dst.name, "dry run"
    KIT.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".wav":
        shutil.copyfile(src, dst)
        return dst.name, "copied unchanged"
    x, sr, fmt, sub = read_audio(src)
    sf.write(str(dst), x, sr, subtype="PCM_24", format="WAV")
    y, _ = sf.read(str(dst), dtype="float64", always_2d=True)
    return dst.name, "converted from %s %s to WAV PCM_24 (max difference %.1e)" % (fmt, sub, float(np.abs(y - x).max()))


def role_entry(role, src, meas, how, notes, extra=None):
    e = {"file": role + ".wav", "source_path": str(src)}
    for k in ("sample_rate", "channels", "duration_s", "peak_dbfs", "rms_dbfs"):
        e[k] = meas.get(k)
    for k in ("f0_hz", "midi_note", "cents", "chord"):
        e[k] = meas.get(k)
    e["simpler_transpose"] = meas.get("simpler_transpose", 0)
    e["simpler_detune_cents"] = meas.get("simpler_detune_cents", 0)
    e["onset_ms"] = meas.get("onset_ms")
    e["len20_ms"] = meas.get("len20_ms")
    e["len30_ms"] = meas.get("len30_ms")
    if extra:
        e.update(extra)
    e["collected"] = how
    e["notes"] = notes
    return e


def perc_files():
    """Core Library files that fit the role perc, best first: PERC_CAND, then by the words of PERC_WORDS."""
    out = [p for p in PERC_CAND if p.is_file()]
    if CORE_DRUMS.is_dir():
        files = sorted(p for p in CORE_DRUMS.rglob("*") if p.is_file() and p.suffix.lower() in (".aif", ".aiff", ".wav"))
        for words in PERC_WORDS:
            out += [p for p in files if p not in out and all(
                re.search(r"(?<![a-z0-9])(%s)(?![a-z0-9])" % w, p.stem.lower()) for w in words)]
    return out


def fixed_sources(perc_path, warnings):
    """FIXED plus the role perc (--perc PATH, else the first of perc_files()), and the alternatives per role
    (measured for comparison, never copied)."""
    fixed, alternatives = dict(FIXED), dict(ALTERNATIVES)
    found = perc_files()
    src = Path(perc_path).expanduser() if perc_path else (found[0] if found else None)
    if src is None:
        warnings.append("perc: no 909 low tom nor 808 low conga found under %s; give a file with --perc PATH" % CORE_DRUMS)
    else:
        fixed["perc"] = src
        alternatives["perc"] = [p for p in found if p != src][:2]
    return fixed, alternatives


def measure_fixed(role, src, alternatives, warnings, detail):
    """A drum or FX role with a fixed source: measure it and its alternatives and print a line for each. Returns
    (source, measurement, notes, extra), or None when the source cannot be read (a warning says why)."""
    fx = role in FX_ROLES
    m = safe(measure_plain, src, fx)
    if "unreadable" in m:
        warnings.append("%s: %s unreadable (%s)" % (role, src, m["unreadable"]))
        return None
    alts = []
    for a in alternatives:
        am = safe(measure_plain, a, fx)
        am["source_path"] = str(a)
        alts.append(am)
    detail["alternatives"][role] = alts
    extra = {"centroid_hz": m["centroid_hz"], "share_gt7k_db": m["share_gt7k_db"], "t12_ms": m["t12_ms"]}
    notes = "One-shot: play note 60, Transpose 0."
    if fx:
        extra.update({k: m[k] for k in ("t_env_max_s", "env_max_at_fraction", "level_at_10%_db", "level_at_50%_db",
                                        "level_at_90%_db", "centroid_thirds_hz")})
        extra["length_beats_at_155"] = rnd(m["duration_s"] / BEAT, 2)
        extra["length_bars_at_155"] = rnd(m["duration_s"] / BAR, 3)
        if role in ("riser", "noise_up"):
            fits = {}
            for bars in (2, 4, 8):
                st = 12 * math.log2(m["duration_s"] / (bars * BAR))
                fits["%d_bars" % bars] = {"transpose_st": rnd(st, 2), "transpose": int(round(st)),
                                          "detune_cents": rnd(100 * (st - round(st)), 0)}
            extra["transpose_to_fit"] = fits
            extra["start_before_drop_beats_untransposed"] = rnd(m["t_env_max_s"] / BEAT, 2)
            notes = ("Rising one-shot. Untransposed it lasts %.2f beats at 155 BPM: either start the note that many "
                     "beats before the target, or use transpose_to_fit so the file lasts exactly 2, 4 or 8 bars." % (
                         m["duration_s"] / BEAT))
    line = "%-10s %-30s dur %6.3f s peak %6.1f rms %6.1f onset %5.1f ms len20 %7.1f len30 %7.1f centroid %6.0f >7k %5.1f dB" % (
        role, Path(src).name[:30], m["duration_s"], m["peak_dbfs"], m["rms_dbfs"], m["onset_ms"], m["len20_ms"],
        m["len30_ms"], m["centroid_hz"], m["share_gt7k_db"])
    if fx:
        line += " | max at %.2f s (%.0f %%), levels 10/50/90 %% %s %s %s dB, centroid thirds %s" % (
            m["t_env_max_s"], 100 * m["env_max_at_fraction"], m["level_at_10%_db"], m["level_at_50%_db"],
            m["level_at_90%_db"], m["centroid_thirds_hz"])
    print(line)
    for am in alts:
        if "unreadable" in am:
            print("   alt %-30s unreadable: %s" % (Path(am["source_path"]).name[:30], am["unreadable"]))
            continue
        line = "   alt %-30s dur %6.3f s peak %6.1f rms %6.1f onset %5.1f ms len20 %7.1f len30 %7.1f centroid %6.0f >7k %5.1f dB" % (
            Path(am["source_path"]).name[:30], am["duration_s"], am["peak_dbfs"], am["rms_dbfs"], am["onset_ms"],
            am["len20_ms"], am["len30_ms"], am["centroid_hz"], am["share_gt7k_db"])
        if fx:
            line += " | max at %.2f s (%.0f %%), levels %s %s %s dB, centroid thirds %s" % (
                am["t_env_max_s"], 100 * am["env_max_at_fraction"], am["level_at_10%_db"], am["level_at_50%_db"],
                am["level_at_90%_db"], am["centroid_thirds_hz"])
        print(line)
    return src, m, notes, extra


def kit_role(role, chosen, dry, warnings, detail):
    """Collect the chosen file of a role into the kit and return its kit.json entry; the fields describe the
    file that sits in the kit."""
    src, meas, notes, extra = chosen[role]
    name, how = collect(role, src, dry)
    if not dry:
        fin = measure_plain(KIT / name)
        for k in ("sample_rate", "channels", "duration_s", "peak_dbfs", "rms_dbfs"):
            if meas.get(k) is not None and fin[k] != meas[k] and abs(fin[k] - meas[k]) > 0.02:
                warnings.append("%s: %s differs after collection (%s -> %s)" % (role, k, meas[k], fin[k]))
            meas[k] = fin[k]
    detail["roles"][role] = {k: v for k, v in meas.items() if k != "after_transposition"}
    return role_entry(role, src, meas, how, notes, extra)


def write_json(path, obj, **kw):
    """Write through a temporary file, so that an interrupted run leaves the old file whole."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=True, **kw) + "\n")
    os.replace(tmp, path)


def add_roles(args, wanted):
    """--roles (v03): measure and collect only the named roles with a fixed source (FIXED, and perc) and merge them
    into the kit.json and kit_detail.json already in the kit folder. The kick search and the tonal choices are not
    run again: every other role, file and number of the kit stays as it is."""
    kit_file, detail_file = KIT / "kit.json", KIT / "kit_detail.json"
    if not kit_file.is_file():
        print("ERROR: %s is missing: run kit_prep.py once without --roles first" % kit_file)
        return 2
    kit = json.loads(kit_file.read_text())
    detail = json.loads(detail_file.read_text()) if detail_file.is_file() else {}
    detail.setdefault("roles", {})
    detail.setdefault("alternatives", {})
    warnings = []
    fixed, alternatives = fixed_sources(args.perc, warnings)
    unknown = [r for r in wanted if r not in fixed]
    if unknown:
        print("ERROR: --roles takes roles with a fixed source (%s), not %s" % (
            ", ".join(r for r in ROLE_ORDER if r in fixed), ", ".join(unknown)))
        for w in warnings:
            print("  ", w)
        return 2
    chosen = {}
    for role in wanted:
        got = measure_fixed(role, fixed[role], alternatives.get(role, []), warnings, detail)
        if got:
            chosen[role] = got
    new = {r: kit_role(r, chosen, args.dry_run, warnings, detail) for r in ROLE_ORDER if r in chosen}
    print("WARNINGS:", warnings)
    failed = [r for r in wanted if r not in chosen]
    if args.dry_run:
        print("dry run: nothing written; a run would add or replace %s in %s" % (", ".join(new) or "no role", kit_file))
        return 2 if failed else 0
    if new:
        old = kit.get("roles", {})
        order = ROLE_ORDER + [r for r in old if r not in ROLE_ORDER]
        kit["roles"] = {r: new[r] if r in new else old[r] for r in order if r in new or r in old}
        kit.setdefault("processing", {}).update({r: PROCESSING[r] for r in new if r in PROCESSING})
        kit["warnings"] = [w for w in kit.get("warnings", []) if w.split(":")[0] not in wanted] + warnings
        write_json(kit_file, kit)
        write_json(detail_file, detail, default=str)
        print("updated", kit_file, "and", detail_file, "(roles %s; the others unchanged)" % ", ".join(new))
        for role, r in new.items():
            print("  %-11s <- %s (%s)" % (r["file"], r["source_path"], r["collected"]))
    return 2 if failed else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="measure and print, write nothing")
    ap.add_argument("--all-kicks", action="store_true", help="also scan every kick of the three kick folders")
    ap.add_argument("--top", type=int, default=24, help="how many kicks get the fade / drive search")
    ap.add_argument("--perc", help="source file of the role perc (default: the 909 low tom of the Core Library, "
                                   "else its 808 low conga)")
    ap.add_argument("--roles", help="comma-separated roles with a fixed source (e.g. perc): measure and collect only "
                                    "these and merge them into the existing kit.json")
    args = ap.parse_args()
    if args.roles:
        return add_roles(args, [r.strip() for r in args.roles.split(",") if r.strip()])
    warnings = []
    detail = {"kicks": [], "roles": {}, "alternatives": {}}

    # ---- kicks
    quick = []
    for p in kick_candidates(args.all_kicks):
        try:
            quick.append(analyse_kick(p, do_grid=False))
        except Unreadable as e:
            detail.setdefault("skipped", []).append([str(p), str(e)])
    quick.sort(key=lambda k: k["proc_score"]["score"])
    top = []
    for k in quick[:args.top]:
        top.append(analyse_kick(k["source_path"], do_grid=True))
    names = {k["name"] for k in top}
    for k in quick:                                           # pack kicks are always searched
        if k["source_path"].startswith(str(PACK)) and k["name"] not in names:
            top.append(analyse_kick(k["source_path"], do_grid=True))
    top.sort(key=lambda k: k["proc_score"]["score"])
    ranking = [kick_row(i + 1, k) for i, k in enumerate(top)]
    rest = [k for k in quick if k["name"] not in {t["name"] for t in top}]
    detail["kicks"] = ranking + [dict(kick_row(None, k), note="quick pass only: fade 165+60 ms, no drive") for k in rest]
    print("KICK RANKING (reference: track B; score = pitch_err + 0.25*(env_low+env_full) + 0.3*band)")
    print("%2s %-44s %6s %6s %6s | %5s %5s %5s %5s | %6s %6s %-34s %5s %5s | %4s %4s %3s %3s | %s" % (
        "#", "name", "score", "noSat", "raw", "pitch", "envL", "envF", "band", "tailHz", "pkHz",
        "raw pitch 5/20/40/60/100/140/190", "L-20", "F-20", "tr", "det", "fs", "fl", "drive  proc shares / gap"))
    for r in ranking:
        print("%2d %-44s %6.2f %6.2f %6.2f | %5.2f %5.1f %5.1f %5.1f | %6.1f %6.1f %-34s %5s %5s | %+4d %+4d %3d %3d | %2d %s / %s" % (
            r["rank"], r["name"][-44:], r["score"], r["score_no_saturation"], r["score_raw_file"], r["pitch_err_st"],
            r["env_low_err_db"], r["env_full_err_db"], r["band_err_db"], r["raw_tail_hz"] or 0, r["raw_spectrum_peak_hz"],
            "/".join("%s" % ("-" if v is None else int(v)) for v in r["raw_pitch_hz"]),
            r["raw_low_env_m20_ms"], r["raw_full_env_m20_ms"], r["transpose_st"], int(r["detune_cents"]),
            r["fade_start_ms"], r["fade_len_ms"], r["sim_drive_db"], r["proc_shares_db"], r["eq_gap_db"]))
    if args.all_kicks:
        print("quick pass, next 15 not searched:", [(k["name"], rnd(k["proc_score"]["score"])) for k in rest[:15]])

    chosen = {}                                               # role -> (source path, measurement dict, notes, extra)
    k1, k2 = top[0], top[1]
    for role, k in (("kick", k1), ("kick_alt", k2)):
        meas = safe(measure_plain, k["source_path"])
        tail = k["raw"]["tail_hz"]
        pf = pitch_fields(tail)
        meas.update({"f0_hz": pf["f0_hz"], "midi_note": pf["midi_note"], "cents": pf["cents"],
                     "simpler_transpose": k["simpler_transpose"], "simpler_detune_cents": k["simpler_detune_cents"]})
        notes = ("f0 = pitch of the tail (median of the zero-crossing pitch %d-%d ms after the onset) of the raw file. "
                 "Transpose / Detune are relative (note 60 plays the file as it is) and bring the tail to Bb1 = 58.3 Hz. "
                 "Rank %d of %d measured kicks." % (TAIL_WIN[0], TAIL_WIN[1], top.index(k) + 1, len(quick)))
        chosen[role] = (k["source_path"], meas, notes, {"processing": kick_processing(k)})

    # ---- bass, hoover
    def pick_note(cands, targets, fmin, fmax, label):
        rows = []
        for p in cands:
            m = safe(analyse_note, p, fmin, fmax)
            m["source_path"] = str(p)
            if m.get("f0_hz"):
                sh = [n - hz_to_midi(m["f0_hz"]) for _, n in targets]
                m["max_shift_st"] = rnd(max(abs(v) for v in sh), 2)
                m["sum_shift_st"] = rnd(sum(abs(v) for v in sh), 2)
                m["after_transposition"] = after_transposition(m, hz_to_midi(m["f0_hz"]), targets)
            rows.append(m)
            print("%-8s %-28s f0 %8s Hz %-4s %+6s ct | dur %6s s len20 %6s ms | track %s..%s settle %s ms clarity %s | harm %s | max/sum shift %s/%s" % (
                label, Path(p).name[:28], m.get("f0_hz"), m.get("note"), m.get("cents"), m.get("duration_s"), m.get("len20_ms"),
                m.get("f0_min_hz"), m.get("f0_max_hz"), m.get("pitch_settles_at_ms"), m.get("clarity"), m.get("harmonics_db"),
                m.get("max_shift_st"), m.get("sum_shift_st")))
        return rows

    bass_rows = pick_note(BASS_CAND, BASS_TARGETS, 30.0, 220.0, "bass")
    hoov_rows = pick_note(HOOVER_CAND, HOOVER_TARGETS, 50.0, 500.0, "hoover")
    hoov_alt = pick_note(HOOVER_ALT, HOOVER_TARGETS, 50.0, 700.0, "hoov-alt")
    detail["alternatives"]["bass"] = bass_rows
    detail["alternatives"]["hoover"] = hoov_rows + hoov_alt

    def least(rows, only=None):
        ok = [r for r in rows if r.get("f0_hz") and (only is None or only(r))]
        return min(ok, key=lambda r: (r["sum_shift_st"], r["max_shift_st"])) if ok else None

    b = least(bass_rows, only=lambda r: "Offbeat" in r["source_path"])
    h = least(hoov_rows, only=lambda r: "_long" not in r["source_path"])
    for role, r, what in (("bass", b, "bass roots Db2 to Ab2 (MIDI 37 to 44)"), ("hoover", h, "riff notes Eb3 to Bb3 (MIDI 51 to 58)")):
        if r is None:
            warnings.append("%s: no readable candidate" % role)
            continue
        short = [t["target"] for t in r["after_transposition"] if t["shorter_than_8th"]]
        if short:
            warnings.append("%s: sounding length (-20 dB) under an 8th (194 ms) at %s" % (role, ", ".join(short)))
        notes = ("Chosen for the least transposition to the %s: sum %.1f st, max %.1f st. MIDI note n plays pitch n with "
                 "Transpose %+d and Detune %+.0f ct." % (what, r["sum_shift_st"], r["max_shift_st"], r["simpler_transpose"],
                                                        r["simpler_detune_cents"]))
        chosen[role] = (r["source_path"], r, notes, {"after_transposition": r["after_transposition"],
                                                      "pitch_settles_at_ms": r.get("pitch_settles_at_ms"),
                                                      "f0_start_hz": r.get("f0_start_hz")})

    # ---- stabs
    stab_rows = []
    for p in STAB_CAND:
        m = safe(analyse_chord, p)
        m["source_path"] = str(p)
        stab_rows.append(m)
        print("stab     %-22s chord %-6s root %s %s Hz %+s ct voicing %s | dur %s s len20 %s ms" % (
            Path(p).name, m.get("chord"), m.get("note"), m.get("f0_hz"), m.get("tuning_cents"), m.get("voicing"),
            m.get("duration_s"), m.get("len20_ms")))
        print("         peaks", m.get("spectrum_peaks"))
    detail["alternatives"]["stabs"] = stab_rows
    for role, quality, chords in (("stab_minor", "minor", MINOR_CHORDS), ("stab_major", "major", MAJOR_CHORDS)):
        best = None
        for m in stab_rows:
            if m.get("quality") != quality or not m.get("f0_hz") or "_oct" in m["source_path"]:
                continue
            root = hz_to_midi(m["f0_hz"])
            tg = chord_targets(int(round(root)), chords)
            rows = after_transposition(m, root, tg)
            near = {}
            for row in rows:                                  # nearest option per chord
                nm = row["target"].split(" ")[0]
                if nm not in near or abs(row["shift_st"]) < abs(near[nm]["shift_st"]):
                    near[nm] = row
            cost = sum(abs(v["shift_st"]) for v in near.values())
            if best is None or cost < best[0]:
                best = (cost, m, rows)
        if best is None:
            warnings.append("%s: no %s stab identified" % (role, quality))
            continue
        cost, m, rows = best
        short = [t["target"] for t in rows if t["shorter_than_8th"]]
        if short:
            warnings.append("%s: sounding length (-20 dB) under an 8th (194 ms) at %s" % (role, ", ".join(short)))
        notes = ("Chord %s, voicing %s. f0 = root of the chord (lowest %s). MIDI note n plays the chord with root n with "
                 "Transpose %+d and Detune %+.0f ct. Sum of the nearest shifts to the chords of the song: %.1f st." % (
                     m["chord"], " ".join(m["voicing"]), NAMES[m["root_pc"]], m["simpler_transpose"],
                     m["simpler_detune_cents"], cost))
        chosen[role] = (m["source_path"], m, notes, {"after_transposition": rows, "voicing": m["voicing"]})

    # ---- drums and FX with a fixed source (v03: and the perc)
    fixed, alternatives = fixed_sources(args.perc, warnings)
    for role, src in fixed.items():
        got = measure_fixed(role, src, alternatives.get(role, []), warnings, detail)
        if got:
            chosen[role] = got

    # ---- collect and write
    roles = {role: kit_role(role, chosen, args.dry_run, warnings, detail) for role in ROLE_ORDER if role in chosen}
    processing = {
        "kick": roles.get("kick", {}).get("processing"),
        "kick_alt": roles.get("kick_alt", {}).get("processing"),
        **PROCESSING,
    }
    for r in roles.values():
        r.pop("processing", None)
    kit = {
        "meta": {"title": "Les Rois du Monde (aplanos Rave Edit) - kit", "tempo_bpm": BPM, "eighth_ms": rnd(1e3 * EIGHTH, 2),
                 "kit_folder": "~/Music/Les Rois du Monde - Rave Edit Project/Samples/Imported/kit",
                 "written_by": "rave/kit_prep.py",
                 "conventions": "MIDI numbers; note names scientific (A4 = 69, Eb2 = 39 = 77.8 Hz; Live shows 39 as D#1). "
                                "Simpler plays a file untransposed at note 60. For tonal roles Transpose + Detune make MIDI "
                                "note n sound at pitch n. For drums and FX use note 60. Levels in dBFS, rms over the whole "
                                "file. len20_ms / len30_ms: time from the onset to the last moment within 20 / 30 dB of the "
                                "peak level (5 ms window). after_transposition rows give lengths when played at that note.",
                 "key_shift_note": "A global KEY_SHIFT adds the same number of semitones to the Transpose of bass, hoover and stabs."},
        "roles": roles,
        "kick_reference": {"source": "track B, ref_profile section 6", "spectrum_peak_hz": REF["spectrum_peak_hz"],
                           "pitch_hz_at_5_20_40_60_100_140_190_ms": [rnd(v, 0) for v in REF_PITCH],
                           "low_env_peak_ms": 109, "low_env_m6_m12_m20_ms": [185, 208, 220],
                           "shares_db": dict(zip(BAND_NAMES, [rnd(v, 1) for v in REF["shares_db"]])),
                           "tail_hz_same_measure": rnd(tail_after(REF_SW_T, REF_SW_F, 1.0)[0], 1)},
        "kick_ranking": {"how": "Each kick measured like the reference (zero-crossing pitch of the 30-400 Hz band, 20-120 Hz "
                                "and full envelopes in 10 ms steps, band shares over one beat). Then simulated: resampled so "
                                "the tail (135-195 ms) sits at Bb1, linear fade out, tanh drive; fade start 150-190 ms, fade "
                                "length 20-60 ms and drive 0-18 dB searched. score = pitch error (mean of 20-190 ms, "
                                "semitones) + 0.25 * (low envelope error + full envelope error, dB) + 0.3 * band share "
                                "error (dB). Lower is closer. shares / eq_gap order: " + ", ".join(BAND_NAMES) + ".",
                         "candidates_measured": len(quick),
                         "rows": [{k: v for k, v in r.items() if k in (
                             "rank", "name", "score", "score_no_saturation", "score_raw_file", "pitch_err_st", "env_low_err_db",
                             "env_full_err_db", "band_err_db", "raw_tail_hz", "raw_spectrum_peak_hz", "raw_pitch_hz",
                             "raw_low_env_m20_ms", "raw_shares_db", "transpose_st", "detune_cents", "fade_start_ms",
                             "fade_len_ms", "sim_drive_db", "eq_gap_db", "tail_short")} for r in ranking[:14]]},
        "processing": processing,
        "warnings": warnings,
    }
    print("WARNINGS:", warnings)
    if args.dry_run:
        print("dry run: nothing written")
        return 0
    txt = json.dumps(kit, indent=1, ensure_ascii=True)
    (KIT / "kit.json").write_text(txt + "\n")
    (KIT / "kit_detail.json").write_text(json.dumps(detail, indent=1, ensure_ascii=True, default=str) + "\n")
    print("wrote", KIT / "kit.json", len(txt), "characters;", KIT / "kit_detail.json")
    for role, r in roles.items():
        print("  %-11s <- %s (%s)" % (r["file"], r["source_path"], r["collected"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
