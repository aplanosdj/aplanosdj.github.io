#!/usr/bin/env python3
"""Rave Edit: place the vocal phrases in the arrangement of the set open in Live.

    python3 place_vox.py --dry-run      # print the plan and the overlaps, touch nothing
    python3 place_vox.py                # create the clips (skips those already there), then read them back
    python3 place_vox.py --mute-moved   # also mute a phrase's clip left on another track by an earlier run

Reads <project>/build/rave_song.json (list `vocals`: track, phrase_id, bar, shift_beats) and
<project>/Samples/Imported/vox/vox_manifest.json (per phrase: file, offset_beats, length_beats).
Clip position in beats = (bar - 1) * 4 + shift_beats + offset_beats. The files are already at 155 BPM,
so the clips are unwarped. Standard library only. Never deletes a clip and never saves the set.
"""
import argparse
import json
import sys
from pathlib import Path

from live import Live, LiveError

PROJECT = Path.home() / "Music/Les Rois du Monde - Rave Edit Project"


# A phrase that overlaps the previous one on its track goes to the first of these tracks where it fits. The hook
# tracks carry the same chain and level as VOX REFRAIN; VOX FX is the filtered "radio" double (last resort).
OVERFLOW = {"VOX REFRAIN": ["VOX HOOK B", "VOX HOOK A", "VOX FX"]}


def plan(song, man, vox_dir):
    rows, problems, notes = [], [], []
    for v in song["vocals"]:
        m = man.get(v["phrase_id"])
        if not m:
            problems.append(f"phrase {v['phrase_id']} (bar {v['bar']}, {v['track']}) is not in the manifest")
            continue
        f = vox_dir / m["file"]
        if not f.is_file():
            problems.append(f"file missing: {f}")
            continue
        pos = (v["bar"] - 1) * 4 + v.get("shift_beats", 0) + m["offset_beats"]
        if pos < 0:
            problems.append(f"{v['phrase_id']} at bar {v['bar']}: position {pos} before the start")
            continue
        rows.append({"track": v["track"], "id": v["phrase_id"], "bar": v["bar"], "section": v.get("section", ""),
                     "pos": round(pos, 4), "end": round(pos + m["length_beats"], 4), "path": str(f),
                     "name": f"{v['phrase_id']} @{v['bar']}"})
    # A whole chorus starts half a beat before its bar (pick-up) and rings past its last bar, so two
    # choruses in a row overlap. A clip placed over another one cuts it, so the later clip of such a pair
    # goes to the overflow track, where both can sound.
    def clash(r, track):
        return [o for o in rows if o is not r and o["track"] == track
                and o["pos"] < r["end"] - 1e-6 and r["pos"] < o["end"] - 1e-6]

    rows.sort(key=lambda r: (r["pos"], r["track"]))
    for r in rows:
        earlier = [o for o in clash(r, r["track"]) if o["pos"] <= r["pos"]]
        if not earlier:
            continue
        alt = next((t for t in OVERFLOW.get(r["track"], []) if not clash(r, t)), None)
        if alt:
            notes.append(f"{r['name']}: moved from {r['track']} to {alt} (overlaps {earlier[0]['name']} by "
                         f"{round(earlier[0]['end'] - r['pos'], 2)} beats)")
            r["track"] = alt
        else:
            problems.append(f"overlap on {r['track']}: {earlier[0]['name']} ends at beat {earlier[0]['end']}, "
                            f"{r['name']} starts at {r['pos']}")
    rows.sort(key=lambda r: (r["track"], r["pos"]))
    return rows, problems, notes


def existing(lv, tpath):
    ok, v = lv.try_({"each": tpath + ".arrangement_clips", "attrs": ["name", "start_time", "end_time", "warping"]})
    if not ok:
        raise LiveError(f"cannot list the clips of {tpath}: {v}")
    return v


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--project", default=str(PROJECT))
    ap.add_argument("--mute-moved", action="store_true",
                    help="mute (never delete) a clip of a planned phrase that sits on another track than the plan's "
                         "(left there by an earlier run with another overflow track)")
    a = ap.parse_args()
    project = Path(a.project)
    song = json.loads((project / "build/rave_song.json").read_text(encoding="utf-8"))
    vox_dir = project / "Samples/Imported/vox"
    man = json.loads((vox_dir / "vox_manifest.json").read_text(encoding="utf-8"))
    rows, problems, notes = plan(song, man, vox_dir)
    print(f"{len(rows)} clips planned on {len({r['track'] for r in rows})} tracks; {len(problems)} problems")
    for n in notes:
        print("  NOTE", n)
    for p in problems:
        print("  PROBLEM", p)
    if a.dry_run:
        for r in rows:
            print(f"  {r['track']:12s} bar {r['bar']:3d} beat {r['pos']:8.2f}-{r['end']:8.2f}  {r['id']:9s} {r['section']}")
        return 1 if problems else 0
    if problems:
        print("nothing created: fix the problems first")
        return 1

    lv = Live()
    names = lv.names("song.tracks")
    made = skipped = 0
    errors = []
    for track in sorted({r["track"] for r in rows}):
        if names.count(track) != 1:
            errors.append(f"{names.count(track)} tracks named {track}")
            continue
        ti = names.index(track)
        tpath = f"song.tracks[{ti}]"
        have = existing(lv, tpath)
        for r in [x for x in rows if x["track"] == track]:
            if any(abs((c.get("start_time") or -1e9) - r["pos"]) < 1e-3 for c in have):
                skipped += 1
                continue
            resp = lv.send("aplanos_create_arrangement_audio_clip",
                           {"track_index": ti, "path": r["path"], "position": r["pos"], "warping": False, "name": r["name"]})
            if resp.get("status") != "success":
                errors.append(f"{r['name']} on {track}: {resp.get('message') or resp}")
                continue
            made += 1
        back = existing(lv, tpath)
        for r in [x for x in rows if x["track"] == track]:
            hit = [c for c in back if abs((c.get("start_time") or -1e9) - r["pos"]) < 1e-3]
            if len(hit) != 1:
                errors.append(f"{r['name']} on {track}: {len(hit)} clips at beat {r['pos']}")
            elif hit[0].get("warping"):
                errors.append(f"{r['name']} on {track}: clip is warped")
            elif abs(hit[0]["end_time"] - r["end"]) > 0.05:
                errors.append(f"{r['name']} on {track}: ends at {hit[0]['end_time']}, expected {r['end']}")
        print(f"  {track}: {len(back)} clips in the arrangement", flush=True)
    if a.mute_moved:
        planned = {(r["track"], r["name"]) for r in rows}
        for track in sorted({r["track"] for r in rows} | {t for ts in OVERFLOW.values() for t in ts}):
            if names.count(track) != 1:
                continue
            tpath = f"song.tracks[{names.index(track)}]"
            for i, c in enumerate(existing(lv, tpath)):
                name = c.get("name") or ""
                if any(name == r["name"] for r in rows) and (track, name) not in planned:
                    ok, err = lv.try_({"set": f"{tpath}.arrangement_clips[{i}].muted", "value": True})
                    got = lv.get(f"{tpath}.arrangement_clips[{i}].muted")
                    print(f"  muted {name} on {track} (the plan puts it elsewhere): {got}", flush=True)
                    if not ok or not got:
                        errors.append(f"{name} on {track}: not muted ({err if not ok else got})")
    print(f"created {made}, already there {skipped}, errors {len(errors)}")
    for e in errors:
        print("  ERROR", e)
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
