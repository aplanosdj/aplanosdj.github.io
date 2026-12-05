#!/usr/bin/env python3
"""Rave Edit: find what fills the top end of the mix, from the takes of record.py --stems. Numbers only.

    uv run --with numpy --with soundfile --with scipy python stem_check.py TAKES.json [--json OUT.json]

For every take (the master and each recorded track or return) and every section of song.py:
  lvl     full-band level, dBFS RMS
  hf      6-14 kHz level, dBFS RMS            hf_floor  its 20th percentile over 23 ms frames (the bed under the hits)
  pres    3-6 kHz level, dBFS RMS             pres_floor
  flat    spectral flatness of 6-14 kHz in the frames above the floor (1 = white noise, 0 = tones)
  share   the take's 6-14 kHz power against the master's in the same section, dB (0 = all of it)
  beat    6-14 kHz level by position in the beat (8 steps, dB against the take's own mean): a reverb or a noise that
          swells between the kicks shows a rising curve
A constant hiss shows as a high hf_floor close to hf, with a high flatness, and a share close to 0 dB.
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

sys.path.insert(0, str(Path(__file__).resolve().parent))
from song import SECS, TEMPO  # noqa: E402

BEAT_S = 60.0 / TEMPO
FRAME_S = 0.023


def db(x):
    return 10 * np.log10(np.maximum(x, 1e-20))


def band(x, sr, lo, hi):
    sos = butter(6, [lo, min(hi, 0.45 * sr)], btype="band", fs=sr, output="sos")
    return sosfilt(sos, x).astype(np.float32)   # one pass: only the power matters


def framed_power(x, n):
    k = len(x) // n
    return (x[: k * n].reshape(k, n) ** 2).mean(axis=1)


def flatness(x, n, sr, lo, hi):
    k = len(x) // n
    fr = x[: k * n].reshape(k, n) * np.hanning(n).astype(np.float32)
    spec = np.abs(np.fft.rfft(fr, axis=1)) ** 2 + 1e-20
    f = np.fft.rfftfreq(n, 1 / sr)
    b = spec[:, (f >= lo) & (f < hi)]
    return np.exp(np.log(b).mean(axis=1)) / b.mean(axis=1)


def analyse(path, offset_s):
    x, sr = sf.read(path, always_2d=True, dtype="float32")   # float32 and mono: light on the Mac's memory
    m = x.mean(axis=1)
    del x
    n = int(FRAME_S * sr)
    full = framed_power(m, n)
    hf_sig = band(m, sr, 6000, 14000)
    pres_sig = band(m, sr, 3000, 6000)
    hf = framed_power(hf_sig, n)
    pres = framed_power(pres_sig, n)
    flat = flatness(m, n, sr, 6000, 14000)
    t = np.arange(len(full)) * FRAME_S + offset_s           # song time of each frame, s
    out = {}
    for s in SECS:
        a, b = (s.first - 1) * 4 * BEAT_S, s.last * 4 * BEAT_S
        sel = (t >= a) & (t < b)
        if sel.sum() < 10:
            continue
        hf_s, pres_s = hf[sel], pres[sel]
        floor = np.percentile(hf_s, 20)
        above = hf_s > floor
        phase = ((t[sel] - a) / BEAT_S) % 1.0
        steps = np.floor(phase * 8).astype(int)
        mean_hf = hf_s.mean()
        beat = [round(float(db(hf_s[steps == k].mean() / mean_hf)), 1) if (steps == k).any() else None
                for k in range(8)]
        out[s.name] = {
            "lvl": round(float(db(full[sel].mean())), 1),
            "hf": round(float(db(mean_hf)), 1),
            "hf_floor": round(float(db(floor)), 1),
            "pres": round(float(db(pres_s.mean())), 1),
            "pres_floor": round(float(db(np.percentile(pres_s, 20))), 1),
            "flat": round(float(np.median(flat[sel][above])), 2) if above.any() else None,
            "beat": beat,
            "_hf_power": float(mean_hf),
        }
    return out


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    takes = json.load(open(a[0], encoding="utf-8"))["takes"]
    res = {}
    for tk in takes:
        res[tk["source"]] = analyse(tk["file"], tk["start_beat"] * BEAT_S)
        print("measured", tk["source"], flush=True)
    master = res.get("MASTER", {})
    for src, secs in res.items():
        for name, r in secs.items():
            mp = master.get(name, {}).get("_hf_power")
            r["share"] = round(float(db(r["_hf_power"] / mp)), 1) if mp else None
    for secs in res.values():
        for r in secs.values():
            r.pop("_hf_power", None)
    # the table: per section, the takes ranked by share of the master's 6-14 kHz power
    for s in SECS:
        if s.name not in master:
            continue
        mr = master[s.name]
        print(f"\n{s.name} (bars {s.first}-{s.last})  master: hf {mr['hf']} floor {mr['hf_floor']} "
              f"pres {mr['pres']} floor {mr['pres_floor']} flat {mr['flat']}")
        rows = sorted(((src, r[s.name]) for src, r in res.items() if src != "MASTER" and s.name in r),
                      key=lambda kv: -(kv[1]["share"] if kv[1]["share"] is not None else -999))
        for src, r in rows[:6]:
            print(f"   {src:12s} share {r['share']:6.1f} dB  hf {r['hf']:6.1f} floor {r['hf_floor']:6.1f} "
                  f"flat {r['flat']}  beat {r['beat']}")
    if "--json" in a:
        Path(a[a.index("--json") + 1]).write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
