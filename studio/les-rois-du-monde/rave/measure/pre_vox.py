#!/usr/bin/env python3
"""Rave Edit: what sounds just before each vocal entry, from the takes of record.py --stems. Numbers only.

    uv run --with numpy --with soundfile --with scipy python measure/pre_vox.py TAKES.json [MORE.json ...] [--json OUT]

For each vocal entry of song.py's plan (nominal first sounding beat of a placed phrase):
  W   the 2 beats before the entry        W2  the last half beat before it        V  the 2 beats after it
  lvl full-band level, dBFS RMS           hf  4-16 kHz level, dBFS RMS
  share  the take's 4-16 kHz power against the master's in the same window, dB (0 = all of it)
Rows per entry: the master, then the takes with the highest 4-16 kHz share in W. The takes are those of the set that
was recorded (vocal tracks included), so a vocal take in W may come from an older vocal plan.
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import song as S  # noqa: E402

BEAT = 60.0 / S.TEMPO
PAD = 0.1                                   # seconds read before a window and dropped (filter settling)


def db(x):
    return 10 * np.log10(np.maximum(x, 1e-20))


def window(path, start_beat, b0, b1):
    """Full-band and 4-16 kHz levels of a take between song beats b0 and b1."""
    sr = sf.info(path).samplerate
    t0, t1 = (b0 - start_beat) * BEAT, (b1 - start_beat) * BEAT
    a, b = int(max(0.0, t0 - PAD) * sr), int(max(0.0, t1) * sr)
    if b - a < 256:
        return -200.0, -200.0
    x, sr = sf.read(path, start=a, stop=b, always_2d=True, dtype="float32")
    m = x.mean(axis=1).astype(np.float64)
    sos = butter(6, [4000, min(16000, 0.45 * sr)], btype="band", fs=sr, output="sos")
    h = sosfilt(sos, m)
    k = int(round((t0 - max(0.0, t0 - PAD)) * sr))
    m, h = m[k:], h[k:]
    if len(m) < 64:
        return -200.0, -200.0
    return round(float(db(np.mean(m ** 2))), 1), round(float(db(np.mean(h ** 2))), 1)


def main():
    a = sys.argv[1:]
    out = a[a.index("--json") + 1] if "--json" in a else None
    takes = []
    for f in [x for x in a if x.endswith(".json") and x != out]:
        takes += json.load(open(f, encoding="utf-8"))["takes"]
    seen, uniq = set(), []
    for t in takes:                          # one master is enough
        if t["source"] in seen:
            continue
        seen.add(t["source"])
        uniq.append(t)
    entries = {}
    for p in S.placements():
        entries.setdefault(round(p["nominal_start_beat"], 3), []).append(f"{p['phrase_id']}@{p['track']}")
    res = []
    for e in sorted(entries):
        row = {"entry_beat": e, "bar": round(e / 4 + 1, 2), "phrases": entries[e], "takes": {}}
        for t in uniq:
            sb = t.get("start_beat", 0.0)
            row["takes"][t["source"]] = {"W": window(t["file"], sb, e - 2, e), "W2": window(t["file"], sb, e - 0.5, e),
                                         "V": window(t["file"], sb, e, e + 2)}
        m = row["takes"].get("MASTER")
        for src, r in row["takes"].items():
            for k in ("W", "W2", "V"):
                r[k + "_share"] = round(r[k][1] - m[k][1], 1) if m and r[k][1] > -199 else None
        res.append(row)
        print(f"\nbar {row['bar']:7.2f}  {', '.join(row['phrases'])}")
        print(f"   {'MASTER':12s} W lvl {m['W'][0]:6.1f} hf {m['W'][1]:6.1f} | W2 lvl {m['W2'][0]:6.1f} hf {m['W2'][1]:6.1f}"
              f" | V lvl {m['V'][0]:6.1f} hf {m['V'][1]:6.1f}")
        rows = sorted(((s, r) for s, r in row["takes"].items() if s != "MASTER" and r["W_share"] is not None),
                      key=lambda kv: -kv[1]["W_share"])
        for s, r in rows[:5]:
            print(f"   {s:12s} W lvl {r['W'][0]:6.1f} hf {r['W'][1]:6.1f} share {r['W_share']:6.1f} | W2 hf {r['W2'][1]:6.1f}"
                  f" share {r['W2_share']} | V hf {r['V'][1]:6.1f} share {r['V_share']}")
    count = {}
    for row in res:
        rows = [(s, r) for s, r in row["takes"].items() if s != "MASTER" and r["W2_share"] is not None]
        if rows:
            top = max(rows, key=lambda kv: kv[1]["W2_share"])[0]
            count[top] = count.get(top, 0) + 1
    print("\nloudest 4-16 kHz take in the last half beat before an entry:", count)
    if out:
        Path(out).write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
