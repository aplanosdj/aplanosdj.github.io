#!/usr/bin/env python3
"""Rave Edit: a new version of the set = the devices and mixer of a set saved by Live + the score of a new base.

    python3 transplant.py RIGGED.als BASE.als OUT.als [--keep-vox] [--dry-run]

RIGGED.als is a set saved by Live after rig.py and sc_pass.py (devices, samples, mixer, sidechain routing).
BASE.als is the set song.py writes (score only, no devices). OUT.als gets, track by track (same name):
  * MIDI tracks: RIGGED's track (devices, mixer, routing) with BASE's arrangement clips in place of its own;
  * audio tracks (the vocals): RIGGED's track with BASE's arrangement clips, i.e. none: place_vox.py places
    the phrases of the new version (--keep-vox keeps RIGGED's clips instead);
  * a track that exists in BASE only (a new part): BASE's track, inserted after the track that precedes it in
    BASE, with a fresh track Id and fresh object ids (it has no devices: rig.py builds them);
  * a track of RIGGED that BASE lacks: refused (nothing is ever dropped silently);
  * locators: BASE's. Tempo, returns, master and everything else: RIGGED's.
OUT.als must not exist; RIGGED.als and BASE.als are only read. The clips of tools/als.py carry no object ids,
so only an inserted track needs new ones (NextPointeeId is raised past them). Standard library only.
"""
import argparse
import copy
import gzip
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

# Elements of the "Pointee" id namespace (the one NextPointeeId counts): AutomationTarget, ModulationTarget,
# Pointee, ControllerTargets.N and every *ModulationTarget (VolumeModulationTarget, ...).
POINTEE = re.compile(r"(AutomationTarget|ModulationTarget|Pointee|ControllerTargets\.\d+|\w+ModulationTarget)")
TRACK_TAGS = ("MidiTrack", "AudioTrack", "GroupTrack")


def load(path):
    raw = gzip.open(path).read()
    return ET.ElementTree(ET.fromstring(raw))


def name_of(track):
    return track.find("Name/EffectiveName").get("Value")


def events(track):
    path = "DeviceChain/MainSequencer/ClipTimeable/ArrangerAutomation/Events" if track.tag == "MidiTrack" else \
        "DeviceChain/MainSequencer/Sample/ArrangerAutomation/Events"
    ev = track.find(path)
    if ev is None:
        raise SystemExit(f"{track.tag} {name_of(track)}: no arrangement events at {path}")
    return ev


def pointee_ids(root):
    return [int(e.get("Id")) for e in root.iter() if POINTEE.fullmatch(e.tag) and e.get("Id") is not None]


def renumber(track, start):
    """Fresh ids from `start` for the Pointee namespace inside `track`; returns the next free id."""
    n = start
    for e in track.iter():
        if POINTEE.fullmatch(e.tag) and e.get("Id") is not None:
            e.set("Id", str(n))
            n += 1
    return n


def transplant(rigged, base, keep_vox=False, say=print):
    ls, lb = rigged.getroot().find("LiveSet"), base.getroot().find("LiveSet")
    tr_r, tr_b = ls.find("Tracks"), lb.find("Tracks")
    r_tracks = [t for t in tr_r if t.tag in TRACK_TAGS]
    b_tracks = [t for t in tr_b if t.tag in TRACK_TAGS]
    r_by = {name_of(t): t for t in r_tracks}
    b_names = [name_of(t) for t in b_tracks]
    if len(r_by) != len(r_tracks) or len(set(b_names)) != len(b_names):
        raise SystemExit("track names must be unique in both sets")
    missing = [n for n in r_by if n not in b_names]
    if missing:
        raise SystemExit(f"tracks of the rigged set that the base lacks (refused): {missing}")
    next_id = int(ls.find("NextPointeeId").get("Value"))
    ids = pointee_ids(ls)
    if ids and max(ids) >= next_id:
        raise SystemExit(f"rigged set: an object id {max(ids)} is not under NextPointeeId {next_id}")
    track_id = max(int(t.get("Id")) for t in tr_r) + 1
    report = []
    prev = None
    for bt in b_tracks:
        name = name_of(bt)
        rt = r_by.get(name)
        if rt is None:
            new = copy.deepcopy(bt)
            new.set("Id", str(track_id))
            next_id = renumber(new, next_id)
            pos = list(tr_r).index(prev) + 1 if prev is not None else 0
            tr_r.insert(pos, new)
            report.append(f"+ {name}: new track (Id {track_id}), {len(events(new))} clips, no devices")
            track_id += 1
            prev = new
            continue
        if rt.tag != bt.tag:
            raise SystemExit(f"{name}: {rt.tag} in the rigged set, {bt.tag} in the base")
        if rt.tag == "AudioTrack" and keep_vox:
            report.append(f"= {name}: kept {len(events(rt))} clips")
        else:
            ev_r, ev_b = events(rt), events(bt)
            before = len(ev_r)
            for c in list(ev_r):
                ev_r.remove(c)
            for c in ev_b:
                ev_r.append(copy.deepcopy(c))
            report.append(f"~ {name}: {before} -> {len(ev_r)} clips")
        prev = rt
    ls.find("NextPointeeId").set("Value", str(next_id))
    loc_r, loc_b = ls.find("Locators/Locators"), lb.find("Locators/Locators")
    if loc_r is not None and loc_b is not None:
        for c in list(loc_r):
            loc_r.remove(c)
        for c in loc_b:
            loc_r.append(copy.deepcopy(c))
        report.append(f"locators: {len(loc_r)} from the base")
    ids = pointee_ids(ls)
    if len(ids) != len(set(ids)) or max(ids) >= next_id:
        raise SystemExit("object ids are not unique after the transplant: nothing written")
    for line in report:
        say(line)
    return rigged


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("rigged")
    ap.add_argument("base")
    ap.add_argument("out")
    ap.add_argument("--keep-vox", action="store_true", help="keep the rigged set's vocal clips")
    ap.add_argument("--dry-run", action="store_true", help="print what would change, write nothing")
    a = ap.parse_args()
    out = Path(a.out)
    if out.exists() and not a.dry_run:
        raise SystemExit(f"{out} exists: nothing written")
    tree = transplant(load(a.rigged), load(a.base), a.keep_vox)
    if a.dry_run:
        return 0
    xml = ET.tostring(tree.getroot(), encoding="unicode")
    ET.fromstring(xml)
    data = ('<?xml version="1.0" encoding="UTF-8"?>\n' + xml).encode("utf-8")
    tmp = out.with_name(out.name + ".tmp")
    with open(tmp, "wb") as f, gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as z:
        z.write(data)
    tmp.rename(out)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
