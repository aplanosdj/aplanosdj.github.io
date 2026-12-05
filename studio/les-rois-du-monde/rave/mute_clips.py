#!/usr/bin/env python3
"""Rave Edit: mute (never delete) named arrangement clips of one track in the running Live, then read them back.

    python3 mute_clips.py TRACK "CLIP NAME" ["CLIP NAME" ...] [--dry-run] [--unmute]

A clip is matched by its exact name; each name must match exactly one clip of the track. --unmute undoes it.
Standard library only (live.py).
"""
import sys

from live import Live, LiveError


def main():
    a = sys.argv[1:]
    dry, unmute = "--dry-run" in a, "--unmute" in a
    a = [x for x in a if x not in ("--dry-run", "--unmute")]
    if len(a) < 2:
        print(__doc__)
        return 2
    track, want = a[0], a[1:]
    lv = Live()
    tpath = lv.track(track)
    ok, clips = lv.try_({"each": tpath + ".arrangement_clips", "attrs": ["name", "start_time", "end_time", "muted"]})
    if not ok:
        raise LiveError(f"cannot list the clips of {track}: {clips}")
    errors = []
    for name in want:
        hits = [i for i, c in enumerate(clips) if (c.get("name") or "") == name]
        if len(hits) != 1:
            errors.append(f"{name!r}: {len(hits)} clips with this name on {track}")
            continue
        i = hits[0]
        c = clips[i]
        where = f"bars {c['start_time'] / 4 + 1:.2f}-{c['end_time'] / 4 + 1:.2f}"
        if dry:
            print(f"  would {'unmute' if unmute else 'mute'} {name} ({where}), muted now: {c.get('muted')}", flush=True)
            continue
        ok, err = lv.try_({"set": f"{tpath}.arrangement_clips[{i}].muted", "value": not unmute})
        got = lv.get(f"{tpath}.arrangement_clips[{i}].muted")
        back = lv.get(f"{tpath}.arrangement_clips[{i}].name")
        print(f"  {name} ({where}): muted = {got}", flush=True)
        if not ok or bool(got) == unmute or back != name:
            errors.append(f"{name}: not {'unmuted' if unmute else 'muted'} ({err if not ok else got}, name {back!r})")
    print(f"{len(want) - len(errors)} of {len(want)} done, errors {len(errors)}")
    for e in errors:
        print("  ERROR", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
