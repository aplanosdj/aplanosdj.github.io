#!/usr/bin/env python3
"""Export the vocal, already stretched to 145 BPM and placed, as one file per Live track.

    python3 tools/export_vocal_stems.py --vocal voix.wav --bar1 1.11 --orig-bpm 115 --out dossier/

Writes FLAC files that all start at bar 1 of the edit and last the whole track, so each one goes on
its track at 1.1.1 with Warp OFF:

    VOX REF.flac, VOX COUP.flac, VOX FX.flac      the regions of build.VOCAL_PLAN / VOCAL_REGIONS
    CHOP C1.flac, CHOP C#1 (inverse).flac        the two chop samples for the CHANT CHOP drum rack

The audio is dry (no EQ, compression or effects): the processing is done in Live (GUIDE.md, section 4).
These files contain the original recording: keep them out of this repository.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tools"))

import assemble as A  # noqa: E402
import build as S  # noqa: E402

SR = A.SR


def write_flac(path, x):
    tmp = path.with_suffix(".tmp.wav")
    A.R.write_wav(tmp, x)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-c:a", "flac", "-compression_level", "8",
                    str(path)], check=True)
    tmp.unlink()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vocal", required=True)
    ap.add_argument("--bar1", type=float, required=True)
    ap.add_argument("--orig-bpm", type=float, required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tempo = S.TEMPO
    factor = tempo / a.orig_bpm
    period = 60.0 / a.orig_bpm
    spb = 60.0 / tempo

    orig = A.read_wav(a.vocal)
    st_path = out / "_vocal_145.wav"
    A.stretch(Path(a.vocal), st_path, factor)
    st = A.read_wav(st_path)
    lat = A.stretch_latency(orig, st, factor)
    st_path.unlink()

    def st_time(orig_beat):
        return (a.bar1 + orig_beat * period) / factor + lat

    n = int(round(S.B(S.TOTAL_BARS + 1) * spb * SR))
    tracks = {"VOX REF": np.zeros((n, 2), np.float32), "VOX COUP": np.zeros((n, 2), np.float32),
              "VOX FX": np.zeros((n, 2), np.float32)}
    rows = []
    for track, start, bars, o1, o2, label in S.VOCAL_PLAN:
        r0, r1 = S.VOCAL_REGIONS[start]
        e0, e1 = A.parse_pos(r0), A.parse_pos(r1)
        t0 = st_time(e0 - (start - o1) * 4)
        seg = A.fade(st[int(t0 * SR): int(t0 * SR) + int((e1 - e0) * spb * SR)].copy())
        A.place(tracks[track], seg, e0 * spb * SR)
        rows.append(f"{track:9s} {r0:>6s} -> {r1:<6s}  original {o1}-{o2}  {label}")
    for name, x in tracks.items():
        write_flac(out / f"{name}.flac", x)

    c0 = st_time((25 - 1) * 4)
    chop = A.fade(st[int(c0 * SR): int(c0 * SR) + int(2 * spb * SR)].copy(), 8)
    write_flac(out / "CHOP C1.flac", chop)
    write_flac(out / "CHOP C#1 (inverse).flac", chop[::-1].copy())
    print("\n".join(rows))
    print(f"ecrit dans {out}")


if __name__ == "__main__":
    main()
