#!/usr/bin/env python3
"""Assemble a full demo of the edit: the generated instrumental plus YOUR vocal stem.

    python3 tools/assemble.py --vocal voix.wav --bar1 1.11 --orig-bpm 115.0 --out dossier/

The vocal stem (an a cappella or a separated vocal of the original) is time-stretched from its own
tempo to 145 BPM without changing its pitch (ffmpeg's rubberband filter), cut into the regions of
build.VOCAL_PLAN / VOCAL_REGIONS and the CHANT CHOP notes, processed, ducked against the music and
mastered. Nothing of the original is stored in this repository: the vocal is read from the path you
give and the result is written to --out.

--bar1     time (s) of the first downbeat of the original (bar 1 beat 1) in the vocal file
--orig-bpm tempo of the original (constant)
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, lfilter, sosfilt

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tools"))

import build as S  # noqa: E402
import preview  # noqa: E402
import render as R  # noqa: E402

SR = R.SR


# ------------------------------------------------------------------ io
def read_wav(path):
    with wave.open(str(path), "rb") as w:
        sr, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        raw = w.readframes(n)
    if sw == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
    elif sw == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        x = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
        x = np.where(x >= 1 << 23, x - (1 << 24), x).astype(np.float32) / float(1 << 23)
    elif sw == 4:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / float(1 << 31)
    else:
        raise ValueError(f"unsupported sample width {sw}")
    x = x.reshape(-1, ch)
    if ch == 1:
        x = np.repeat(x, 2, axis=1)
    if sr != SR:
        raise ValueError(f"vocal must be {SR} Hz (got {sr}); convert it with ffmpeg first")
    return x[:, :2]


def stretch(src: Path, dst: Path, factor: float):
    """Tempo x factor, pitch unchanged (rubberband)."""
    flt = (f"rubberband=tempo={factor:.6f}:transients=mixed:phase=laminar:formant=preserved:"
           f"pitchq=quality:channels=together")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af", flt, "-ar", str(SR), "-ac", "2",
                    "-c:a", "pcm_s16le", str(dst)], check=True)


def onset_env(x, hop=512):
    m = np.abs(x.mean(1))
    n = len(m) // hop
    e = np.sqrt((m[: n * hop].reshape(n, hop) ** 2).mean(1))
    d = np.maximum(np.diff(np.log(e + 1e-6), prepend=0), 0)
    return d


def stretch_latency(orig, stretched, factor, hop=512):
    """Offset (s) to subtract from stretched times so that t_stretched = t_orig / factor."""
    eo, es = onset_env(orig, hop), onset_env(stretched, hop)
    # resample the original envelope onto the stretched time axis
    t_s = np.arange(len(es)) * hop / SR
    ref = np.interp(t_s * factor, np.arange(len(eo)) * hop / SR, eo)
    best, best_lag = -1, 0
    for lag in range(-int(0.25 * SR / hop), int(0.25 * SR / hop) + 1):
        a = es[max(lag, 0): len(es) + min(lag, 0)]
        b = ref[max(-lag, 0): len(ref) - max(lag, 0)]
        n = min(len(a), len(b))
        c = float(np.dot(a[:n] - a[:n].mean(), b[:n] - b[:n].mean()))
        if c > best:
            best, best_lag = c, lag
    return best_lag * hop / SR


# ------------------------------------------------------------------ dsp
def biquad_peak(f0, gain_db, q):
    A = 10 ** (gain_db / 40)
    w = 2 * np.pi * f0 / SR
    al = np.sin(w) / (2 * q)
    b = [1 + al * A, -2 * np.cos(w), 1 - al * A]
    a = [1 + al / A, -2 * np.cos(w), 1 - al / A]
    return np.array(b) / a[0], np.array(a) / a[0]


def biquad_highshelf(f0, gain_db):
    A = 10 ** (gain_db / 40)
    w = 2 * np.pi * f0 / SR
    al = np.sin(w) / 2 * np.sqrt(2)
    cw = np.cos(w)
    b = [A * ((A + 1) + (A - 1) * cw + 2 * np.sqrt(A) * al), -2 * A * ((A - 1) + (A + 1) * cw),
         A * ((A + 1) + (A - 1) * cw - 2 * np.sqrt(A) * al)]
    a = [(A + 1) - (A - 1) * cw + 2 * np.sqrt(A) * al, 2 * ((A - 1) - (A + 1) * cw),
         (A + 1) - (A - 1) * cw - 2 * np.sqrt(A) * al]
    return np.array(b) / a[0], np.array(a) / a[0]


def filt(x, ba):
    b, a = ba
    return lfilter(b, a, x, axis=0).astype(np.float32)


def env_follow(x, attack=0.005, release=0.12):
    """Peak envelope with separate attack and release, computed on 64-sample blocks."""
    m = np.abs(x).max(axis=1)
    out = np.empty_like(m)
    hop = 64
    md = m[: len(m) // hop * hop].reshape(-1, hop).max(1)
    e, prev = np.empty_like(md), 0.0
    ga, gr = np.exp(-hop / (attack * SR)), np.exp(-hop / (release * SR))
    for i, v in enumerate(md):
        g = ga if v > prev else gr
        prev = g * prev + (1 - g) * v
        e[i] = prev
    out[: len(e) * hop] = np.repeat(e, hop)
    out[len(e) * hop:] = e[-1] if len(e) else 0
    return out


def compress(x, threshold_db=-18, ratio=4.0, makeup_db=3.0):
    e = env_follow(x, 0.005, 0.06)
    lvl = 20 * np.log10(e + 1e-9)
    over = np.maximum(lvl - threshold_db, 0)
    g = 10 ** ((-over * (1 - 1 / ratio) + makeup_db) / 20)
    return (x * g[:, None]).astype(np.float32)


def vocal_chain(x):
    sos = butter(4, 140, btype="high", fs=SR, output="sos")
    x = sosfilt(sos, x, axis=0).astype(np.float32)
    x = filt(x, biquad_peak(350, -3.0, 1.0))
    x = filt(x, biquad_highshelf(8000, 2.0))
    x = compress(x, -20, 4.0, 4.0)
    return (0.7 * x + 0.3 * np.tanh(1.6 * x) / 1.6).astype(np.float32)


def delay_throw(x, tempo, beats=0.75, fb=0.55, n=8, hp=400, lp=5000):
    d = int(60.0 / tempo * beats * SR)
    y = np.zeros((len(x) + d * n, 2), np.float32)
    src = sosfilt(butter(2, [hp, lp], btype="band", fs=SR, output="sos"), x, axis=0).astype(np.float32)
    for k in range(1, n + 1):
        tap = src * (fb ** k)
        if k % 2:
            tap = tap[:, ::-1]
        y[d * k: d * k + len(x)] += tap
    return y


def place(dst, x, start):
    start = int(round(start))
    if start < 0:
        x, start = x[-start:], 0
    end = min(len(dst), start + len(x))
    if end > start:
        dst[start:end] += x[: end - start]


def fade(x, ms=10):
    n = min(int(ms / 1000 * SR), len(x) // 2)
    if n > 0:
        x[:n] *= np.linspace(0, 1, n)[:, None]
        x[-n:] *= np.linspace(1, 0, n)[:, None]
    return x


def parse_pos(s):
    bar, beat = s.split(".")
    return (int(bar) - 1) * 4 + (int(beat) - 1)


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vocal", required=True)
    ap.add_argument("--bar1", type=float, required=True)
    ap.add_argument("--orig-bpm", type=float, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--vocal-db", type=float, default=3.0, help="voice vs instrumental, 300 Hz-4 kHz band")
    ap.add_argument("--skip-final-note", action="store_true",
                    help="do not use the last sung note (CHANT CHOP D1) when it is not an Eb or a Bb")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tempo = S.TEMPO
    factor = tempo / a.orig_bpm
    period = 60.0 / a.orig_bpm
    spb_edit = 60.0 / tempo

    # 1. stretch the whole stem once (constant-tempo source), measure the filter's latency
    orig = read_wav(a.vocal)
    st_path = out / "_vocal_145.wav"
    stretch(Path(a.vocal), st_path, factor)
    st = read_wav(st_path)
    lat = stretch_latency(orig, st, factor)
    print(f"stretch x{factor:.4f}, latency {lat * 1000:+.1f} ms")
    st_path.unlink()

    def st_time(orig_beat):
        """orig beat (0 = bar 1 beat 1) -> time in the stretched stem."""
        return (a.bar1 + orig_beat * period) / factor + lat

    parts = S.generate(0)
    n = int((S.B(S.TOTAL_BARS + 1) * spb_edit + 6.0) * SR)
    vox = np.zeros((n, 2), np.float32)        # dry vocal bus (all regions)
    vox_fx = np.zeros_like(vox)               # the band-passed pass of Chant I
    throws = np.zeros_like(vox)               # delay throws
    big_rev = np.zeros_like(vox)              # send to the long reverb (final note, clearing)

    # 2. vocal regions
    for track, start, bars, o1, o2, label in S.VOCAL_PLAN:
        r0, r1 = S.VOCAL_REGIONS[start]
        e0, e1 = parse_pos(r0), parse_pos(r1)
        shift = (start - o1) * 4
        t0 = st_time(e0 - shift)
        seg = st[int(t0 * SR): int(t0 * SR) + int((e1 - e0) * spb_edit * SR)].copy()
        seg = fade(seg)
        pos = e0 * spb_edit * SR
        if track == "VOX FX":
            place(vox_fx, seg, pos)
        else:
            place(vox, seg, pos)
        if start == 145:
            place(big_rev, seg * 0.35, pos)
        print(f"  {track:9s} {r0:>6s} -> {r1:<6s} orig {o1}-{o2}  ({label})")

    # Chant I pass 1: band-pass that opens over bars 65-72
    m = R.Mixer(tempo, S.B(S.TOTAL_BARS + 1), tail_s=6.0)
    vox_fx = vox_fx[: m.n] if len(vox_fx) >= m.n else np.vstack([vox_fx, np.zeros((m.n - len(vox_fx), 2), np.float32)])
    vox_fx = m.filter_curve(vox_fx, [(0, 700), (S.B(65), 700), (S.B(73), 150), (S.B(257), 150)], kind="high")
    vox_fx = m.filter_curve(vox_fx, [(0, 2200), (S.B(65), 2200), (S.B(73), 14000), (S.B(257), 14000)], kind="low")

    def grow(x):
        return x[: m.n] if len(x) >= m.n else np.vstack([x, np.zeros((m.n - len(x), 2), np.float32)])

    vox, throws, big_rev = grow(vox), grow(throws), grow(big_rev)
    vox = vocal_chain(vox + vox_fx * 0.7)

    # delay throws on line ends: Chant II pass 2 (every 2nd bar, beat 4) and the last word of Rois
    # (bar, 16th step, beats fed): Chant II pass 2 line ends, the held Bb that ends refrain 2 (113.1),
    # the last word of Rois
    for bar, step, beats, fb in ((106, 13, 1, 0.5), (108, 13, 1, 0.5), (110, 13, 1, 0.5), (113, 1, 2, 0.6),
                                 (208, 13, 1, 0.55)):
        a0 = int(S.B(bar, step) * spb_edit * SR)
        chunk = vox[a0: a0 + int(beats * spb_edit * SR)].copy()
        place(throws, delay_throw(fade(chunk, 5), tempo, 0.75, fb), a0)

    # 3. chops (CHANT CHOP drum rack: C1 chop, C#1 reversed, D1 last sung note)
    c0 = st_time((25 - 1) * 4)
    chop = fade(vocal_chain(st[int(c0 * SR): int(c0 * SR) + int(2 * spb_edit * SR)].copy()), 8)
    rev_chop = chop[::-1].copy()
    f0 = st_time((97 - 1) * 4)
    final = st[int(f0 * SR):].copy()
    final = fade(vocal_chain(final[: int(min(len(final), 4.0 * SR))]), 30)
    chops = np.zeros_like(vox)
    for p, b, d, v in parts["CHANT CHOP"]:
        g = v / 127
        sample = {36: chop, 37: rev_chop, 38: final}[p]
        pos = b * spb_edit * SR
        if p == 38:
            if a.skip_final_note:
                continue
            place(big_rev, sample * g, pos)
            place(chops, sample * g * 0.5, pos)
            continue
        smoke_or_outro = b < S.B(65) or b >= S.B(225)
        s2 = sample * g
        if smoke_or_outro:
            s2 = sosfilt(butter(2, [700, 3000], btype="band", fs=SR, output="sos"), s2, axis=0).astype(np.float32) * 1.6
        place(chops, s2, pos)
        place(throws, delay_throw(s2, tempo, 0.75, 0.55) * 0.4, pos)

    # 4. levels: voice vs instrumental in the 300 Hz-4 kHz band, measured over Rois (177-208)
    print("rendu de l'instru...")
    bus = preview.render_buses(parts, tempo, S.TOTAL_BARS)
    inst = bus["beat"] + bus["music"] + bus["fx"] + bus["rev"] + bus["dly"]
    band = butter(2, [300, 4000], btype="band", fs=SR, output="sos")
    ra, rz = int(S.B(177) * spb_edit * SR), int(S.B(209) * spb_edit * SR)
    li = np.sqrt(np.mean(sosfilt(band, inst[ra:rz].mean(1)) ** 2))
    lv = np.sqrt(np.mean(sosfilt(band, vox[ra:rz].mean(1)) ** 2))
    gain = (li / (lv + 1e-9)) * 10 ** (a.vocal_db / 20)
    print(f"gain voix {20 * np.log10(gain):+.1f} dB")
    vox, chops, throws, big_rev = vox * gain, chops * gain, throws * gain, big_rev * gain

    # 5. returns for the voice
    vrev = R.reverb((vox * 0.18 + chops * 0.3).astype(np.float64), seconds=1.8, predelay=0.03, hp_hz=350).astype(np.float32)
    lrev = R.reverb(big_rev.astype(np.float64), seconds=7.0, predelay=0.04, hp_hz=300).astype(np.float32)

    # 6. duck the music bus (and its delay) under the voice, about 3 dB
    N = len(bus["beat"])

    def fit(x):
        return x[:N] if len(x) >= N else np.vstack([x, np.zeros((N - len(x), x.shape[1]), x.dtype)])

    vox, chops, throws, vrev, lrev = fit(vox), fit(chops), fit(throws), fit(vrev), fit(lrev)
    vb = vox + chops * 0.5
    e = env_follow(vb, 0.01, 0.25)
    e = e / (np.percentile(e[e > 1e-4], 95) + 1e-9) if np.any(e > 1e-4) else e
    duck = (1 - 0.3 * np.clip(e, 0, 1)).astype(np.float32)[:, None]
    mix = bus["beat"] + bus["fx"] + bus["rev"] + (bus["music"] + bus["dly"]) * duck
    del bus, inst
    mix = mix + vox + chops + throws * 0.5 + vrev * 0.6 + lrev * 0.5
    master = R.master(mix.astype(np.float64))

    base = "Les Rois du Monde (aplanos Rituel Edit) - maquette avec voix"
    wav = out / f"{base}.wav"
    R.write_wav(wav, master)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-codec:a", "libmp3lame", "-b:a", "320k",
                    "-metadata", "title=Les Rois du Monde (aplanos Rituel Edit) - maquette", "-metadata",
                    "artist=aplanos", str(out / f"{base}.mp3")], check=True)
    ex0, ex1 = int(S.B(145) * spb_edit * SR), int(S.B(209) * spb_edit * SR)
    ex = fade(master[ex0:ex1].copy(), 50)
    R.write_wav(out / "_ex.wav", ex)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out / "_ex.wav"), "-codec:a", "libmp3lame", "-b:a", "320k",
                    str(out / f"{base} - extrait 145-208.mp3")], check=True)
    (out / "_ex.wav").unlink()
    print(f"ecrit : {out / (base + '.mp3')}")


if __name__ == "__main__":
    main()
