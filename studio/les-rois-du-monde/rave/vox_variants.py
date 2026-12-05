#!/usr/bin/env python3
"""Rave Edit v03: variant phrase files (runs on the Mac; the audio never leaves it).

    uv run --with numpy --with soundfile --with scipy --with pedalboard==0.9.26 python vox_variants.py [TAKE ...]
    (default take: c1; --dry-run: measure, check and print, write nothing; --backup-ok: go on when
    vox_manifest_v02.json exists and differs from vox_manifest.json; --project DIR: another project folder)

L3s, the producer's option D for "sur la Terre" (scratchpad rave/v03/vox_terre/finding.md): <take>_L3s.wav is
<take>_L3.wav with "terre" 20 % slower, made exactly as terre_preview.py made the preview B that the producer chose:
  1. the split: the level minimum of 10 ms RMS frames (2 ms hop), 280-450 ms before the end of the file (the closure
     of the t of "terre");
  2. the tail, from the split to the last non-zero sample, through pedalboard.time_stretch (stretch_factor 0.8,
     high_quality, transient_mode "crisp", preserve_formants): it lasts 25 % longer; the head is untouched, so the
     line starts where it did and the file keeps the offset_beats of L3;
  3. 5 ms cosine fades on both sides of the join, an 80 ms cosine fade-out at the new end;
  4. zeros up to the next 16th of the 155 BPM grid, counted from the start of the file (which is on the grid);
  5. 24-bit WAV at the sample rate and with the channels of the source. No gain change.

Writes into <project>/Samples/Imported/vox/ and never replaces a file: a variant already there with its manifest
entry is left alone; a variant file without an entry is taken only if it is byte for byte what this run makes. Before
its first change it copies vox_manifest.json to vox_manifest_v02.json (refused when that copy exists and differs,
unless --backup-ok), then adds an entry <take>_L3s right after <take>_L3, in the manifest's format: every key of the
L3 entry (offset_beats, lines, text, cut_in, cut_out, fade_in_ms, the cut levels, first_onset_beats and the timing
values of `check` are the source's, whose audio the variant keeps up to the split; file, samples, length_beats,
audio_end_beats, fade_out_ms, peak_dbfs, rms_dbfs and the file values of `check` are measured on the new file), plus
split_beats, tail_stretch and source; and `_variants` (script, time, pedalboard version, backup, numbers per variant).
Reads back what it writes: each file (length on the grid, the head equal to the source, peak under -0.3 dBFS, no
clipped sample, the level of the 20 ms around the join within 3 dB of the source's level there), then the manifest
(old entries unchanged, the new ones as meant). A file that fails a check before the write never gets its name. A
write that fails midway (a name another process took meanwhile, a file that reads back differently once it has its
name, a manifest changed while this ran) stops the run with exit 2 and the list of what it had written (the backup,
a variant file). The manifest is written last, so it then has no entry for that variant; the next run takes such a
file only if it is byte for byte what that run makes, and refuses it otherwise.
Compares the numbers of the take song.py places on the hooks with song.py's L3S_TIMING (the DELAY throw window of the
hooks is worked out from them). When song.py cannot be read, it says why, and the exit status says the comparison did
not run.

Exit status: 0 done or nothing to do; 1 refused, nothing written; 2 a check failed (that variant was not added), or a
write failed midway (what was written is printed); 3 written and checked, but song.py's L3S_TIMING differs from the
measured numbers (update it, run song.py --check); 4 written and checked (with --dry-run: would be), but song.py
could not be read, so L3S_TIMING was not compared (make song.py --check pass, then run this again).
"""
from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
PROJECT = Path.home() / "Music" / "Les Rois du Monde - Rave Edit Project"
BPM = 155.0
BEAT_S = 60.0 / BPM
SOURCE, VARIANT = "L3", "L3s"
SLOW = 0.8                     # pedalboard stretch_factor: below 1 = slower (terre_preview.py SLOW)
PEDALBOARD = "0.9.26"          # the version of vox_prep.py's manifest and of the uv command above
SILENT = 1e-7                  # terre_preview.py: last sample above this = end of the audio
SPLIT_FROM_END_S = (0.45, 0.28)
FRAME_S, HOP_S = 0.01, 0.002
JOIN_FADE_S, END_FADE_S = 0.005, 0.08
PEAK_MAX_DBFS = -0.3
CLIP = 0.9999                  # vox_prep.py's clipped-sample threshold
LSB24 = 1.01 / 2 ** 23         # the head must come back as the source's samples (one 24-bit step for rounding)
JOIN_WIN_S, JOIN_TOL_DB = 0.02, 3.0
TIMING_TOL_BEATS = 0.01        # song.py L3S_TIMING against the measured numbers (3.9 ms)
BACKUP = "vox_manifest_v02.json"
MANIFEST = "vox_manifest.json"


# ------------------------------------------------------------------ terre_preview.py's helpers, unchanged
def rms_db(x, c, n):
    seg = x[max(0, c - n // 2):c + n // 2]
    return 10 * np.log10(np.mean(seg * seg) + 1e-12)


def cos_fade(n, up):
    r = 0.5 - 0.5 * np.cos(np.pi * (np.arange(n) + 0.5) / n)
    return r if up else r[::-1]


def onset_ms(s, sr, n10):
    """terre_preview.py's alignment check: first 10 ms frame 10 dB over the level at the start of the segment."""
    m = s.mean(axis=1)
    base = rms_db(m, n10, 2 * n10)
    for c in range(n10, len(m) - n10, int(0.002 * sr)):
        if rms_db(m, c, n10) > base + 10:
            return c / sr * 1000
    return None


def dbfs(v):
    return float(20 * np.log10(max(float(v), 1e-10)))


def mean_db(x):
    """vox_prep.py's rms_db: power of every sample of every channel."""
    x = np.asarray(x, np.float64)
    return float(10 * np.log10(max(float((x ** 2).mean()), 1e-20))) if x.size else -200.0


# ------------------------------------------------------------------ the variant
def make_variant(x, sr):
    """terre_preview.py's preview B without its placement in 3 bars and its listening gain, padded to the grid.
    x: (frames, channels) float64 as soundfile reads the source. -> (data, numbers in samples)."""
    import pedalboard
    mono = x.mean(axis=1)
    nz = np.nonzero(np.abs(mono) > SILENT)[0]
    if not len(nz):
        raise ValueError("the source is silent")
    a_start, a_end = int(nz[0]), int(nz[-1]) + 1
    n10 = int(FRAME_S * sr)
    lo, hi = len(x) - int(SPLIT_FROM_END_S[0] * sr), len(x) - int(SPLIT_FROM_END_S[1] * sr)
    cand = list(range(lo, hi, int(HOP_S * sr)))
    if lo < 0 or not cand:
        raise ValueError(f"the file is too short for a split 280-450 ms before its end ({len(x) / sr * 1000:.0f} ms)")
    lv = [rms_db(mono, c, n10) for c in cand]
    split = cand[int(np.argmin(lv))]
    f5, f80 = int(JOIN_FADE_S * sr), int(END_FADE_S * sr)
    if not a_start + f5 <= split < a_end - f80:
        raise ValueError(f"the split ({split / sr * 1000:.0f} ms) is not inside the audio "
                         f"({a_start / sr * 1000:.0f}-{a_end / sr * 1000:.0f} ms) with room for the fades")
    seg1, seg2 = x[:split].copy(), x[split:a_end].copy()
    y2 = pedalboard.time_stretch(np.ascontiguousarray(seg2.T, dtype=np.float32), float(sr), stretch_factor=SLOW,
                                 high_quality=True, transient_mode="crisp", preserve_formants=True)
    y2 = np.asarray(y2, np.float64).T
    if y2.ndim != 2 or y2.shape[1] != x.shape[1] or len(y2) < f5 + f80:
        raise ValueError(f"time_stretch returned {y2.shape} for {seg2.shape}")
    o1, o2 = onset_ms(seg2, sr, n10), onset_ms(y2, sr, n10)
    seg1[-f5:] *= cos_fade(f5, False)[:, None]
    y2[:f5] *= cos_fade(f5, True)[:, None]
    y2[-f80:] *= cos_fade(f80, False)[:, None]
    slow = np.concatenate([seg1, y2])
    q = int(np.ceil(len(slow) / (sr * BEAT_S / 4) - 1e-9))
    while grid_frames(q, sr) < len(slow):
        q += 1
    data = np.zeros((grid_frames(q, sr), x.shape[1]))
    data[:len(slow)] = slow
    return data, dict(a_start=a_start, a_end=a_end, split=split, split_level_db=float(min(lv)), seg2=len(seg2),
                      y2=len(y2), end=len(slow), sixteenths=q, fade_join=f5, fade_end=f80, onset_ms=(o1, o2))


def grid_frames(sixteenths, sr):
    """Frames of a file that lasts a whole number of 16ths at 155 BPM."""
    return int(round(sixteenths * sr * BEAT_S / 4))


def wav_bytes(data, sr):
    buf = io.BytesIO()
    sf.write(buf, data, sr, subtype="PCM_24", format="WAV")
    return buf.getvalue()


def check_audio(blob, src, sr_src, info):
    """Read back (from the bytes of the file) and check. -> (numbers, problems)."""
    y, sr = sf.read(io.BytesIO(blob), always_2d=True, dtype="float64")
    sub = sf.info(io.BytesIO(blob)).subtype
    split, end, f5 = info["split"], info["end"], info["fade_join"]
    want = grid_frames(info["sixteenths"], sr_src)
    n20 = int(JOIN_WIN_S * sr_src)
    peak = dbfs(np.abs(y).max()) if len(y) else -200.0
    clipped = int((np.abs(y) >= CLIP).sum())
    join = float(rms_db(y.mean(axis=1), split, n20)) if len(y) > split else -200.0
    there = float(rms_db(src.mean(axis=1), split, n20))
    bad = []
    if sr != sr_src or y.shape[1] != src.shape[1] or sub != "PCM_24":
        bad.append(f"{sr} Hz, {y.shape[1]} channel(s), {sub}; the source is {sr_src} Hz, {src.shape[1]}, PCM_24 wanted")
    if len(y) != want or end > len(y) or np.any(y[end:] != 0.0):
        bad.append(f"{len(y)} frames, {want} wanted ({info['sixteenths']} 16ths), zeros after frame {end}")
    elif np.abs(y[:split - f5] - src[:split - f5]).max(initial=0.0) > LSB24:
        bad.append("the head (up to the join) differs from the source")
    if not peak < PEAK_MAX_DBFS:
        bad.append(f"peak {peak:.2f} dBFS, not under {PEAK_MAX_DBFS}")
    if clipped:
        bad.append(f"{clipped} clipped samples")
    if abs(join - there) > JOIN_TOL_DB:
        bad.append(f"level of the 20 ms around the join {join:.1f} dB, the source's there {there:.1f} dB "
                   f"(more than {JOIN_TOL_DB:g} dB apart)")
    return dict(sample_rate=int(sr), subtype=sub, frames=int(len(y)), clipped_samples=clipped, peak_dbfs=round(peak, 2),
                silent=bool(mean_db(y) < -45.0), join_level_db=round(join, 1), source_level_at_join_db=round(there, 1),
                rms_sounding_dbfs=round(mean_db(y[info["head_start"]:end]), 2)), bad


def variant_entry(src_entry, src_name, var_name, sr, info, got, ok):
    """The manifest entry: the keys of the source entry in its order, then split_beats, tail_stretch, source."""
    off = src_entry["offset_beats"]
    beat_n = sr * BEAT_S
    e = json.loads(json.dumps(src_entry))
    e.update(file=var_name, samples=got["frames"], length_beats=info["sixteenths"] / 4.0,
             audio_end_beats=round(off + info["end"] / beat_n, 4), fade_out_ms=round(info["fade_end"] / sr * 1000, 1),
             peak_dbfs=got["peak_dbfs"], rms_dbfs=got["rms_sounding_dbfs"])
    chk = e.get("check")
    if isinstance(chk, dict):
        chk.update(sample_rate=got["sample_rate"], subtype=got["subtype"], frames=got["frames"],
                   clipped_samples=got["clipped_samples"], silent=got["silent"], ok=bool(chk.get("ok", True) and ok))
        chk["variant"] = dict(
            timing_values_from=f"{src_name} (vox_prep.py): the same audio up to split_beats",
            join_level_db=got["join_level_db"], source_level_at_join_db=got["source_level_at_join_db"],
            peak_limit_dbfs=PEAK_MAX_DBFS, join_tolerance_db=JOIN_TOL_DB)
    e["split_beats"] = round(off + info["split"] / beat_n, 4)
    e["tail_stretch"] = SLOW
    e["source"] = src_name
    return e


def song_timing():
    """(take song.py places on the hooks, L3S_TIMING) or (None, reason)."""
    try:
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import song
        return song.TAKES["*"], dict(song.L3S_TIMING)
    except Exception as e:                       # the files come first; the comparison is a cross-check
        return None, f"song.py not read ({type(e).__name__}: {e})"


def timing_note(entry, timing):
    got = dict(split=entry["split_beats"], audio_end=entry["audio_end_beats"],
               file_end=round(entry["offset_beats"] + entry["length_beats"], 4))
    diff = {k: (timing.get(k), v) for k, v in got.items()
            if timing.get(k) is None or abs(v - timing[k]) > (1e-9 if k == "file_end" else TIMING_TOL_BEATS)}
    if diff:
        return False, "song.py L3S_TIMING DIFFERS (song.py, measured): " + ", ".join(
            f"{k} {a} vs {b}" for k, (a, b) in diff.items())
    return True, (f"song.py L3S_TIMING agrees (split {timing['split']} / {got['split']}, last sample "
                  f"{timing['audio_end']} / {got['audio_end']}, file end {timing['file_end']} / {got['file_end']})")


# ------------------------------------------------------------------ files
def exclusive_write(path: Path, blob: bytes, mode: int):
    """Write blob as `path` only if no such file exists, so that the name appears with the whole file."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        if Path(tmp).read_bytes() != blob:
            raise OSError(f"{tmp} reads back different from what was written")
        try:
            os.link(tmp, path)                   # fails if the name exists
        except FileExistsError:
            raise
        except OSError:                          # a file system without hard links
            fd2 = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
            with os.fdopen(fd2, "wb") as f:
                f.write(blob)
                f.flush()
                os.fsync(f.fileno())
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    if path.read_bytes() != blob:
        raise OSError(f"{path} reads back different from what was written")


def replace_manifest(path: Path, text: str, expect: bytes):
    """Write the manifest through a temporary file; refuse if it changed since it was read."""
    if path.read_bytes() != expect:
        raise OSError(f"{path} changed while this script ran: not updated")
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="ascii", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, stat.S_IMODE(os.stat(path).st_mode))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def manifest_text(doc):
    return json.dumps(doc, indent=1, ensure_ascii=True) + "\n"     # vox_prep.py's format


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("takes", nargs="*", default=["c1"], help="takes (default c1)")
    ap.add_argument("--dry-run", action="store_true", help="measure, check and print; write nothing")
    ap.add_argument("--backup-ok", action="store_true",
                    help=f"go on when {BACKUP} exists and differs from {MANIFEST} (it is kept as it is)")
    ap.add_argument("--project", default=str(PROJECT), help="project folder (default: %(default)s)")
    a = ap.parse_args(argv)
    vox = Path(a.project) / "Samples" / "Imported" / "vox"
    man_path, bak_path = vox / MANIFEST, vox / BACKUP
    if not man_path.is_file():
        print(f"REFUSED: no {man_path}")
        return 1
    raw = man_path.read_bytes()
    man = json.loads(raw.decode("utf-8"))
    takes = list(dict.fromkeys(a.takes))
    hook_take, timing = song_timing()
    try:
        import pedalboard
        pb_version = pedalboard.__version__
    except ImportError:
        print("REFUSED: pedalboard is not installed (run it with the uv command at the top of this file)")
        return 1
    if pb_version != PEDALBOARD:
        print(f"note: pedalboard {pb_version}; the preview and the manifest were made with {PEDALBOARD}")
    print(f"vox_variants.py: {VARIANT} from {SOURCE} (tail x{SLOW}) for {', '.join(takes)} in {vox}"
          f"{' (dry run)' if a.dry_run else ''}")
    unread = hook_take is None          # v03 review (verify_vox D4): say so, and never exit 0 without the comparison
    if unread:
        print(f"NOTE: {timing}: the L3S_TIMING cross-check cannot run (exit 4 unless something else fails)")

    jobs, refused = [], []
    for take in takes:
        sid, vid = f"{take}_{SOURCE}", f"{take}_{VARIANT}"
        src_e = man.get(sid)
        var_e = man.get(vid)
        if not isinstance(src_e, dict) or "file" not in src_e or "offset_beats" not in src_e:
            refused.append(f"{take}: no {sid} in {MANIFEST}")
            continue
        src_f, var_f = vox / src_e["file"], vox / f"{vid}.wav"
        if var_e is not None:
            if not (vox / var_e.get("file", "")).is_file():
                refused.append(f"{take}: {MANIFEST} lists {vid} but {var_e.get('file')} is missing (restore it; "
                               f"this script does not remake a listed variant)")
            else:
                jobs.append(dict(take=take, sid=sid, vid=vid, state="there", entry=var_e,
                                 path=vox / var_e["file"], src_e=src_e, src_f=src_f))
            continue
        if not src_f.is_file():
            refused.append(f"{take}: {src_f.name} is missing")
            continue
        x, sr = sf.read(str(src_f), always_2d=True, dtype="float64")
        n_ok = src_e.get("samples") in (None, len(x))
        sr_ok = (src_e.get("check") or {}).get("sample_rate", sr) == sr
        grid = abs(src_e["offset_beats"] * 4 - round(src_e["offset_beats"] * 4)) < 1e-6
        if not (n_ok and sr_ok and grid):
            refused.append(f"{take}: {src_f.name} ({len(x)} frames, {sr} Hz) does not match its entry "
                           f"(samples {src_e.get('samples')}, offset_beats {src_e['offset_beats']} on a 16th)")
            continue
        try:
            data, info = make_variant(x, sr)
        except ValueError as e:
            refused.append(f"{take}: {src_f.name}: {e}")
            continue
        # the sounding part for rms_dbfs, as vox_prep.py: from the cut-in (audio_start_beats) to the end
        start = src_e.get("audio_start_beats")
        info["head_start"] = info["a_start"] if start is None else \
            min(max(int(round((start - src_e["offset_beats"]) * sr * BEAT_S)), 0), info["split"])
        blob = wav_bytes(data, sr)
        got, bad = check_audio(blob, x, sr, info)
        job = dict(take=take, sid=sid, vid=vid, state="make", src_e=src_e, src_f=src_f, path=var_f, x=x, sr=sr,
                   info=info, blob=blob, got=got, bad=bad)
        if var_f.exists():
            if var_f.read_bytes() == blob:
                job["state"] = "adopt"
            else:
                refused.append(f"{take}: {var_f.name} exists, has no entry in {MANIFEST} and differs from what this "
                               f"run makes: not replaced (move it away to make it again)")
                continue
        job["entry"] = variant_entry(src_e, src_f.name, var_f.name, sr, info, got, not bad)
        jobs.append(job)

    def line(j, verb):
        e = j["entry"]
        if j["state"] == "there":
            return f"{j['take']}: {e['file']} already there (split {e.get('split_beats')}, last sample " \
                   f"{e.get('audio_end_beats')}, {e.get('length_beats')} beats): nothing done"
        i, sr = j["info"], j["sr"]
        o1, o2 = i["onset_ms"]
        before = (len(j["x"]) - i["split"]) / sr * 1000
        return (f"{j['take']}: {verb} {e['file']}: split {e['split_beats']} beats ({before:.1f} ms before the end of "
                f"{j['src_f'].name}, {i['split_level_db']:.1f} dB), tail {i['seg2'] / sr * 1000:.1f} -> "
                f"{i['y2'] / sr * 1000:.1f} ms ('te' {o1 if o1 is None else round(o1)} -> "
                f"{o2 if o2 is None else round(o2)} ms after the split), last sample {e['audio_end_beats']}, file "
                f"{e['offset_beats']}-{e['offset_beats'] + e['length_beats']:g} beats ({i['sixteenths']} 16ths, "
                f"{e['samples']} frames, {sr} Hz, {j['x'].shape[1]} ch), peak {e['peak_dbfs']} dBFS, join "
                f"{j['got']['join_level_db']} dB (source {j['got']['source_level_at_join_db']}), "
                + ("checks ok" if not j["bad"] else "CHECK FAILED: " + "; ".join(j["bad"])))

    late = []
    for j in jobs:
        if j["state"] == "there":
            try:
                y, sr = sf.read(str(j["path"]), always_2d=True, dtype="float64")
                ok = len(y) == j["entry"].get("samples") and dbfs(np.abs(y).max()) < PEAK_MAX_DBFS \
                    and not (np.abs(y) >= CLIP).any()
            except RuntimeError:
                ok = False
            j["bad"] = [] if ok else [f"{j['path'].name} does not read back as its entry says"]
        if j["take"] == hook_take and isinstance(timing, dict):
            agree, j["timing"] = timing_note(j["entry"], timing)
            if not agree:
                late.append(j["take"])
        elif j["take"] == hook_take:
            j["timing"] = timing
    if refused:
        for j in jobs:
            print(line(j, "would write" if j["state"] == "make" else "would take"))
        for r in refused:
            print("REFUSED", r)
        print("nothing written")
        return 1
    todo = [j for j in jobs if j["state"] in ("make", "adopt") and not j["bad"]]
    failed = [j for j in jobs if j["bad"]]
    if a.dry_run:
        for j in jobs:
            print(line(j, "would write" if j["state"] == "make" else "would take the file there,")
                  + (f"; {j['timing']}" if j.get("timing") else ""))
        for j in todo:
            print(f"entry {j['vid']} (inserted after {j['sid']}):")
            print(json.dumps(j["entry"], indent=1, ensure_ascii=True))
        print(f"dry run: nothing written ({len(todo)} variant(s) would be added to {MANIFEST}"
              f"{', after a copy to ' + BACKUP if todo and not bak_path.exists() else ''})")
        if unread:
            print("NOTE: song.py not read: L3S_TIMING was not compared (exit 4)")
        return 2 if failed else (3 if late else (4 if unread else 0))

    done, trying = [], None           # what this run has written, and the file it is writing (verify_vox D6)
    try:
        if todo:
            if bak_path.exists():
                if bak_path.read_bytes() != raw and not a.backup_ok:
                    for j in jobs:
                        print(line(j, "would write" if j["state"] == "make" else "would take"))
                    print(f"REFUSED: {BACKUP} exists and differs from {MANIFEST} (the copy from before an earlier "
                          f"run, or another file). Nothing written. Pass --backup-ok to keep it as it is and go on.")
                    return 1
                bak_note = f"{BACKUP} kept as it was" + (" (same as the manifest)" if bak_path.read_bytes() == raw
                                                         else "")
            else:
                trying = (bak_path, bak_path.exists())
                exclusive_write(bak_path, raw, stat.S_IMODE(os.stat(man_path).st_mode))
                done.append(f"{BACKUP} ({len(raw)} bytes, the manifest as it was)")
                trying = None
                bak_note = f"{BACKUP} written ({len(raw)} bytes, read back equal)"
            for j in todo:
                if j["state"] == "make":
                    trying = (j["path"], j["path"].exists())
                    exclusive_write(j["path"], j["blob"], stat.S_IMODE(os.stat(j["src_f"]).st_mode))
                    j["written"] = True
                    done.append(j["path"].name)
                    trying = None
                got, bad = check_audio(j["path"].read_bytes(), j["x"], j["sr"], j["info"])
                if bad or got != j["got"]:
                    j["bad"] = bad or ["the file on disk reads back differently from the bytes checked"]
            failed = [j for j in jobs if j["bad"]]
            add = [j for j in todo if not j["bad"]]
            doc = {}
            for k, v in man.items():
                doc[k] = v
                for j in add:
                    if k == j["sid"]:
                        doc[j["vid"]] = j["entry"]
            meta = dict(man.get("_variants") or {})
            meta.update(script="vox_variants.py", written=datetime.datetime.now().isoformat(timespec="seconds"),
                        pedalboard=pb_version, backup=BACKUP,
                        how=f"{VARIANT}: {SOURCE} with its tail, from the level minimum 280-450 ms before the end (the "
                            f"closure of the t of 'terre') to the last sample, time-stretched x{SLOW} (pedalboard "
                            f"time_stretch, high_quality, crisp, formants preserved), 5 ms cosine fades at the join, "
                            f"80 ms cosine fade-out, zeros to the next 16th (terre_preview.py preview B)")
            phr = dict(meta.get("phrases") or {})
            for j in add:
                i, sr = j["info"], j["sr"]
                phr[j["vid"]] = dict(source=j["src_f"].name,
                                     split_ms_before_end=round((len(j["x"]) - i["split"]) / sr * 1000, 1),
                                     split_level_db=round(i["split_level_db"], 1),
                                     tail_ms=[round(i["seg2"] / sr * 1000, 1), round(i["y2"] / sr * 1000, 1)],
                                     te_onset_ms_after_split=[None if v is None else round(v) for v in i["onset_ms"]],
                                     song_py_timing=j.get("timing"))
            meta["phrases"] = phr
            doc["_variants"] = meta
            if add:
                text = manifest_text(doc)
                replace_manifest(man_path, text, raw)
                done.append(f"{MANIFEST} (+{', '.join(j['vid'] for j in add)})")
                back = json.loads(man_path.read_text(encoding="utf-8"))
                same_old = all(back.get(k) == v for k, v in man.items() if k != "_variants")
                if back != doc or not same_old or man_path.read_text(encoding="ascii") != text:
                    print(f"CHECK FAILED: {MANIFEST} reads back differently from what was meant")
                    return 2
                man_note = (f"{MANIFEST}: {len(man)} keys -> {len(back)} (+{', '.join(j['vid'] for j in add)}"
                            f"{', _variants' if '_variants' not in man else ''}), old entries unchanged; {bak_note}")
            else:
                man_note = f"{MANIFEST} unchanged; {bak_note}"
        else:
            man_note = f"{MANIFEST} unchanged"
    except OSError as e:              # FileExistsError included: a name another process took meanwhile
        if trying and not trying[1] and not isinstance(e, FileExistsError) and trying[0].exists():
            done.append(f"{trying[0].name} (it got its name, but the write or its read-back failed)")
        print(f"FAILED while writing: {type(e).__name__}: {e}")
        print("written by this run: " + ("; ".join(done) if done else "nothing")
              + ("" if any(d.startswith(MANIFEST + " ") for d in done) else
                 f"; {MANIFEST} not changed, no variant added (the next run takes a variant file written here only "
                 f"if it is byte for byte what that run makes)"))
        return 2
    for j in jobs:
        verb = {"make": "wrote" if j.get("written") else "did NOT write",
                "adopt": "took the file there," if not j["bad"] else "did NOT take the file there,"}.get(j["state"])
        print(line(j, verb) + (f"; {j['timing']}" if j.get("timing") else ""))
    print(man_note)
    if failed:
        print("FAILED:", "; ".join(j["vid"] + (": the file there does not read back as its entry says"
                                                if j["state"] == "there" else ": not added to the manifest"
                                                + ("" if j["path"].exists() else ", no file of that name made"))
                                     for j in failed))
        return 2
    if unread:
        print("NOTE: song.py not read: L3S_TIMING was not compared (exit 4)")
    return 3 if late else (4 if unread else 0)


if __name__ == "__main__":
    sys.exit(main())
