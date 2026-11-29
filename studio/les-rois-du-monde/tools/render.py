"""Rough audio preview of the arrangement (numpy synthesis, no samples).

This is a sketch to hear structure, harmony and energy before building the track in Live:
the real sounds come from Live's instruments (see GUIDE.md). Needs numpy and scipy.
"""
from __future__ import annotations

import subprocess
from functools import lru_cache

import numpy as np
from scipy.signal import butter, lfilter, oaconvolve, sosfilt

SR = 44100
RNG = np.random.default_rng(1999)


def mtof(p):
    return 440.0 * 2 ** ((p - 69) / 12.0)


def env_adsr(n, a, d, s, r, sr=SR, gate=None):
    """Linear-attack, exponential-decay ADSR of n samples; gate = samples held before release."""
    gate = n if gate is None else min(gate, n)
    t = np.arange(n) / sr
    e = np.empty(n)
    a = max(a, 1e-4)
    att = t < a
    e[att] = t[att] / a
    dec = ~att
    e[dec] = s + (1 - s) * np.exp(-(t[dec] - a) / max(d, 1e-4))
    if gate < n:
        g_level = e[gate - 1] if gate > 0 else 0.0
        tr = np.arange(n - gate) / sr
        e[gate:] = g_level * np.exp(-tr / max(r, 1e-4))
    return e


def lp(x, fc, order=2):
    fc = min(max(fc, 20.0), SR * 0.45)
    sos = butter(order, fc, btype="low", fs=SR, output="sos")
    return sosfilt(sos, x, axis=0)


def hp(x, fc, order=2):
    fc = min(max(fc, 10.0), SR * 0.45)
    sos = butter(order, fc, btype="high", fs=SR, output="sos")
    return sosfilt(sos, x, axis=0)


def bp(x, lo, hi, order=2):
    sos = butter(order, [lo, min(hi, SR * 0.45)], btype="band", fs=SR, output="sos")
    return sosfilt(sos, x, axis=0)


def saw(freq, n, phase=0.0):
    """Band-limited-ish saw via polyBLEP."""
    dt = freq / SR
    ph = (phase + dt * np.arange(n)) % 1.0
    y = 2 * ph - 1
    # polyBLEP correction
    m1 = ph < dt
    t1 = ph[m1] / dt
    y[m1] -= t1 + t1 - t1 * t1 - 1
    m2 = ph > 1 - dt
    t2 = (ph[m2] - 1) / dt
    y[m2] -= t2 * t2 + t2 + t2 + 1
    return y


def resonant_lp(x, cutoff, q):
    """State-variable filter with per-sample cutoff array (for acid / sweeps)."""
    cutoff = np.broadcast_to(np.asarray(cutoff, dtype=float), x.shape)
    y = np.empty_like(x)
    low = band = 0.0
    damp = 1.0 / max(q, 0.5)
    f_arr = 2 * np.sin(np.pi * np.clip(cutoff, 20, SR / 6) / SR)
    for i in range(len(x)):
        f = f_arr[i]
        high = x[i] - low - damp * band
        band += f * high
        low += f * band
        y[i] = low
    return y


# ------------------------------------------------------------------ instruments (mono unless noted)
@lru_cache(maxsize=256)
def kick(vel, n):
    t = np.arange(n) / SR
    f = 46 + 130 * np.exp(-t / 0.035)
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(ph) * np.exp(-t / 0.32)
    click = hp(RNG.standard_normal(n) * np.exp(-t / 0.004), 1500) * 0.25
    y = np.tanh(2.2 * (body + click)) * (vel / 127)
    return y


@lru_cache(maxsize=64)
def rumble(vel, n):
    """Low, filtered, reverberant tail of a kick (the techno 'rumble')."""
    t = np.arange(n) / SR
    k = kick(100, min(n, int(0.25 * SR)))
    tail = np.zeros(n)
    tail[: len(k)] = k
    ir_n = int(0.6 * SR)
    ir = RNG.standard_normal(ir_n) * np.exp(-np.arange(ir_n) / SR / 0.18)
    wet = oaconvolve(tail, ir)[:n]
    wet = lp(hp(wet, 35), 140, 4)
    wet = np.tanh(wet / (np.abs(wet).max() + 1e-9) * 2.0)
    duck = 1 - np.exp(-t / 0.06)
    return wet * duck * (vel / 127)


@lru_cache(maxsize=64)
def clap(vel, n):
    t = np.arange(n) / SR
    noise = RNG.standard_normal(n)
    e = np.zeros(n)
    for off in (0.0, 0.011, 0.022):
        tt = t - off
        e += np.where(tt >= 0, np.exp(-np.clip(tt, 0, None) / 0.008), 0)
    tt = t - 0.03
    e += np.where(tt >= 0, 0.6 * np.exp(-np.clip(tt, 0, None) / 0.12), 0)
    return bp(noise * e, 900, 5000) * 1.6 * (vel / 127)


@lru_cache(maxsize=64)
def hat(vel, n, open_=False):
    t = np.arange(n) / SR
    metal = sum(np.sign(np.sin(2 * np.pi * f * t)) for f in (317, 450, 563, 788, 1088, 1311)) / 6
    src = 0.6 * RNG.standard_normal(n) + 0.4 * metal
    dec = 0.16 if open_ else 0.028
    return hp(src, 7500, 4) * np.exp(-t / dec) * 0.9 * (vel / 127)


@lru_cache(maxsize=64)
def ride(vel, n):
    t = np.arange(n) / SR
    metal = sum(np.sin(2 * np.pi * f * t + i) for i, f in enumerate((2010, 2540, 3120, 4380, 5210, 6310))) / 6
    src = 0.5 * RNG.standard_normal(n) + 0.8 * metal
    return hp(src, 4000, 2) * np.exp(-t / 0.35) * 0.5 * (vel / 127)


@lru_cache(maxsize=1024)
def bass(pitch, vel, n, gate, cutoff=900.0):
    f = mtof(pitch)
    y = 0.65 * saw(f, n) + 0.55 * np.sin(2 * np.pi * f * np.arange(n) / SR)
    e = env_adsr(n, 0.002, 0.09, 0.35, 0.03, gate=gate)
    fenv = cutoff * (0.35 + 0.65 * np.exp(-np.arange(n) / SR / 0.05))
    y = resonant_lp(y, fenv, 1.4) * e
    return np.tanh(1.6 * y) * (vel / 127)


@lru_cache(maxsize=1024)
def acid(pitch, vel, n, gate, cutoff=600.0, accent=False):
    f = mtof(pitch)
    y = saw(f, n)
    t = np.arange(n) / SR
    peak = cutoff * (3.5 if accent else 2.2)
    fenv = cutoff + (peak - cutoff) * np.exp(-t / (0.07 if accent else 0.12))
    y = resonant_lp(y, fenv, 6.0 if accent else 4.0)
    y *= env_adsr(n, 0.002, 0.2, 0.6, 0.02, gate=gate)
    return np.tanh(2.5 * y) * 0.6 * (vel / 127)


def supersaw_st(pitch, n, voices=7, detune=0.18, spread=0.8, seed=0):
    """Stereo supersaw (n, 2)."""
    f0 = mtof(pitch)
    rng = np.random.default_rng(seed + pitch)
    out = np.zeros((n, 2))
    offs = np.linspace(-1, 1, voices)
    for i, o in enumerate(offs):
        f = f0 * 2 ** (o * detune / 12)
        v = saw(f, n, rng.random())
        pan = 0.5 + 0.5 * spread * o
        out[:, 0] += v * np.cos(pan * np.pi / 2)
        out[:, 1] += v * np.sin(pan * np.pi / 2)
    return out / voices * 1.6


@lru_cache(maxsize=512)
def pad(pitch, vel, n, gate):
    y = supersaw_st(pitch, n, voices=6, detune=0.12, spread=0.9, seed=11)
    y = lp(y, 2400, 2)
    e = env_adsr(n, 0.35, 1.0, 0.85, 0.8, gate=gate)[:, None]
    return y * e * (vel / 127) * 0.7


@lru_cache(maxsize=512)
def lead(pitch, vel, n, gate):
    y = supersaw_st(pitch, n, voices=7, detune=0.22, spread=1.0, seed=23)
    y = y + 0.5 * supersaw_st(pitch + 12, n, voices=3, detune=0.1, spread=0.6, seed=29)
    t = np.arange(n) / SR
    y = lp(y, 5200, 2)
    e = env_adsr(n, 0.004, 0.25, 0.55, 0.18, gate=gate)[:, None]
    return np.tanh(y * e * 1.4) * (vel / 127) * 0.6


@lru_cache(maxsize=512)
def pluck(pitch, vel, n, gate):
    f = mtof(pitch)
    t = np.arange(n) / SR
    y = 0.6 * saw(f, n) + 0.4 * np.sign(np.sin(2 * np.pi * f * t))
    fenv = 400 + 5200 * np.exp(-t / 0.06)
    y = resonant_lp(y, fenv, 2.0) * env_adsr(n, 0.001, 0.12, 0.0, 0.05, gate=gate)
    return y * (vel / 127) * 0.55


@lru_cache(maxsize=256)
def piano(pitch, vel, n, gate):
    f = mtof(pitch)
    t = np.arange(n) / SR
    y = sum((0.7 ** k) * np.sin(2 * np.pi * f * (k + 1) * t * (1 + 0.0004 * k * k)) for k in range(6))
    y *= np.exp(-t / (1.6 * 220 / max(f, 110)) ** 0.5 / 1.0) * env_adsr(n, 0.002, 2.5, 0.0, 0.4, gate=gate)
    return y * (vel / 127) * 0.35


@lru_cache(maxsize=64)
def stab(pitch, vel, n, gate):
    y = supersaw_st(pitch, n, voices=5, detune=0.25, spread=1.0, seed=41)
    y = hp(lp(y, 3500, 2), 250, 1)
    e = env_adsr(n, 0.001, 0.09, 0.0, 0.05, gate=gate)[:, None]
    return y * e * (vel / 127) * 0.8


def fx_riser(n, vel):
    t = np.arange(n) / SR
    x = RNG.standard_normal(n)
    cut = 300 * (40 ** (t / max(t[-1], 1e-9)))
    y = resonant_lp(x, cut, 2.0) * (t / t[-1]) ** 2
    return y * 0.35 * (vel / 127)


def fx_down(n, vel):
    t = np.arange(n) / SR
    x = RNG.standard_normal(n)
    cut = 9000 * (0.02 ** (t / max(t[-1], 1e-9)))
    y = resonant_lp(x, cut, 1.5) * np.exp(-t / (t[-1] / 2.5))
    return y * 0.35 * (vel / 127)


def fx_impact(n, vel):
    t = np.arange(n) / SR
    boom = np.sin(2 * np.pi * np.cumsum(40 + 80 * np.exp(-t / 0.08)) / SR) * np.exp(-t / 0.7)
    noise = lp(RNG.standard_normal(n), 2500) * np.exp(-t / 0.4) * 0.4
    return np.tanh((boom + noise) * 1.5) * 0.7 * (vel / 127)


@lru_cache(maxsize=32)
def rim(vel, n):
    t = np.arange(n) / SR
    tone = np.sin(2 * np.pi * 1700 * t) * np.exp(-t / 0.012) + 0.5 * np.sin(2 * np.pi * 820 * t) * np.exp(-t / 0.02)
    click = bp(RNG.standard_normal(n), 1500, 6000) * np.exp(-t / 0.006)
    return (0.7 * tone + 0.6 * click) * 0.6 * (vel / 127)


@lru_cache(maxsize=64)
def tom(pitch, vel, n):
    t = np.arange(n) / SR
    f0 = mtof(pitch)
    ph = 2 * np.pi * np.cumsum(f0 * (1 + 0.6 * np.exp(-t / 0.03))) / SR
    y = np.sin(ph) * np.exp(-t / 0.22)
    return np.tanh(1.5 * y) * 0.6 * (vel / 127)


@lru_cache(maxsize=64)
def bell(pitch, vel, n):
    """Two-operator FM bell (ratio 3.5)."""
    t = np.arange(n) / SR
    f = mtof(pitch)
    mod = 2.2 * np.exp(-t / 0.12) * np.sin(2 * np.pi * f * 3.5 * t)
    y = np.sin(2 * np.pi * f * t + mod) * np.exp(-t / 0.4)
    return y * 0.45 * (vel / 127)


@lru_cache(maxsize=8)
def crash(vel, n):
    t = np.arange(n) / SR
    y = hp(RNG.standard_normal(n), 3500, 2) * np.exp(-t / 0.9)
    return y * 0.35 * (vel / 127)


DRUMS = {"kick": kick, "clap": clap, "rumble": rumble, "ride": ride, "rim": rim, "crash": crash}
TONAL = {"bass": bass, "acid": acid, "pad": pad, "lead": lead, "pluck": pluck, "piano": piano, "stab": stab}


# ------------------------------------------------------------------ rendering
class Mixer:
    def __init__(self, tempo, length_beats, tail_s=4.0):
        self.tempo = tempo
        self.spb = 60.0 / tempo * SR
        self.n = int(length_beats * self.spb + tail_s * SR)

    def s(self, beat):
        return int(round(beat * self.spb))

    def render(self, inst, notes, params=None):
        """notes: (pitch, start_beat_abs, dur_beats, vel). Returns (n, 2)."""
        params = params or {}
        out = np.zeros((self.n, 2), dtype=np.float32)
        for note in notes:
            p, b, d, v = note[:4]
            nparams = dict(params, **(note[4] if len(note) > 4 else {}))
            st = self.s(b)
            gate = max(1, int(d * self.spb))
            if inst in ("kick", "clap", "ride", "rim", "crash"):
                n = int(SR * {"ride": 1.2, "crash": 2.5, "rim": 0.15}.get(inst, 0.5))
                y = DRUMS[inst](int(v), n)
            elif inst == "tom":
                y = tom(int(p), int(v), int(0.6 * SR))
            elif inst == "bell":
                y = bell(int(p), int(v), int(0.9 * SR))
            elif inst == "rumble":
                n = int(min(d * self.spb, SR))
                y = rumble(int(v), max(n, 64))
            elif inst in ("hat", "ohat"):
                n = int(SR * (0.4 if inst == "ohat" else 0.12))
                y = hat(int(v), n, inst == "ohat")
            elif inst in ("riser", "down", "impact"):
                n = gate if inst != "impact" else int(2.5 * SR)
                y = {"riser": fx_riser, "down": fx_down, "impact": fx_impact}[inst](n, v)
            else:
                rel = {"pad": 1.2, "lead": 0.35, "piano": 0.6}.get(inst, 0.08)
                n = gate + int(rel * SR)
                kw = {}
                if inst in ("bass", "acid") and "cutoff" in nparams:
                    kw["cutoff"] = float(round(nparams["cutoff"] / 25.0) * 25.0)
                if inst == "acid":
                    kw["accent"] = v >= 110
                y = TONAL[inst](int(p), int(v), n, gate, **kw)
            if y.ndim == 1:
                y = np.stack([y, y], axis=1)
            end = min(self.n, st + len(y))
            if st < self.n:
                out[st:end] += y[: end - st]
        return out

    def sidechain(self, x, kick_beats, depth=0.7, release_beats=0.45):
        """Duck x after each kick (shape of a fast compressor)."""
        g = np.ones(self.n, dtype=np.float32)
        rel = int(release_beats * self.spb)
        curve = 1 - depth * (1 - np.linspace(0, 1, rel)) ** 2
        for b in kick_beats:
            st = self.s(b)
            end = min(self.n, st + rel)
            if st < self.n:
                g[st:end] = np.minimum(g[st:end], curve[: end - st])
        return x * g[:, None].astype(x.dtype)

    def gain_curve(self, x, points):
        """points: [(beat, gain_linear), ...] linear interpolation."""
        bs = np.array([self.s(b) for b, _ in points])
        gs = np.array([gv for _, gv in points])
        g = np.interp(np.arange(self.n), bs, gs).astype(x.dtype)
        return x * g[:, None]

    def filter_curve(self, x, points, block=1024, kind="low"):
        """Time-varying 2-pole filter; points: [(beat, cutoff_hz), ...]."""
        bs = np.array([self.s(b) for b, _ in points])
        cs = np.array([np.log(c) for _, c in points])
        out = np.empty_like(x)
        zi = None
        for st in range(0, self.n, block):
            c = float(np.exp(np.interp(st, bs, cs)))
            c = min(max(c, 20), SR * 0.45)
            b, a = butter(2, c, btype=kind, fs=SR)
            if zi is None:
                zi = np.zeros((2, max(len(a), len(b)) - 1))
            seg = x[st:st + block]
            y0, zi0 = lfilter(b, a, seg[:, 0], zi=zi[0])
            y1, zi1 = lfilter(b, a, seg[:, 1], zi=zi[1])
            zi = np.stack([zi0, zi1])
            out[st:st + block, 0], out[st:st + block, 1] = y0, y1
        return out


def reverb(x, seconds=2.8, predelay=0.02, hp_hz=300, seed=5):
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    ir = rng.standard_normal((n, 2)) * np.exp(-t / (seconds / 6.9))[:, None]
    ir = lp(ir, 7000)
    pd = int(predelay * SR)
    ir = np.vstack([np.zeros((pd, 2)), ir])
    ir /= np.sqrt((ir ** 2).sum(axis=0))
    wet = np.stack([oaconvolve(x[:, 0], ir[:, 0])[: len(x)], oaconvolve(x[:, 1], ir[:, 1])[: len(x)]], axis=1)
    return hp(wet, hp_hz)


def delay(x, tempo, beats=0.75, fb=0.4, mix_hp=400):
    d = int(60.0 / tempo * beats * SR)
    y = np.zeros_like(x)
    src = hp(x, mix_hp)
    for k in range(1, 7):
        sh = d * k
        if sh >= len(x):
            break
        gain = fb ** k
        tap = src[:-sh] * gain
        if k % 2:
            tap = tap[:, ::-1]   # ping-pong
        y[sh:] += tap
    return lp(y, 5000)


def master(x, target_peak_db=-1.0):
    x = hp(x, 25)
    # gentle glue: slow RMS compression
    rms = np.sqrt(lp(np.mean(x ** 2, axis=1), 3, 1) + 1e-9)
    thr = np.percentile(rms, 70)
    gain = np.where(rms > thr, (thr / rms) ** 0.2, 1.0)
    x = x * gain[:, None]
    x = x / (np.abs(x).max() + 1e-9) * 1.25
    x = np.tanh(x)
    x = x / (np.abs(x).max() + 1e-9) * 10 ** (target_peak_db / 20)
    return x


def write_wav(path, x):
    import wave
    y = np.clip(x, -1, 1)
    pcm = (y * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def to_mp3(wav_path, mp3_path, title="", artist=""):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav_path), "-codec:a", "libmp3lame", "-b:a", "192k",
                    "-metadata", f"title={title}", "-metadata", f"artist={artist}", str(mp3_path)], check=True)
