#!/usr/bin/env python3
"""Rave Edit: a new version of the set = the devices and mixer of a set saved by Live + the score of a new base.

    python3 transplant.py RIGGED.als BASE.als OUT.als [--was OLD_BASE.als] [--keep-vox] [--drop-old] [--dry-run]

RIGGED.als is a set saved by Live after rig.py and sc_pass.py (devices, samples, mixer, sidechain routing).
BASE.als is the set song.py writes (score only, no devices). OUT.als gets, track by track (same name):
  * MIDI tracks: RIGGED's track (devices, mixer, routing) with BASE's arrangement clips in place of its own.
    A clip of RIGGED that BASE lacks (no BASE clip with the same start and end: the part has no notes there in
    the new score) is kept, muted, never deleted (--drop-old drops it, only with the producer's OK). A clip of
    RIGGED that is muted stays muted: the BASE clip that replaces it is muted too;
  * audio tracks (the vocals): RIGGED's track with BASE's arrangement clips, i.e. none: place_vox.py places
    the phrases of the new version (--keep-vox keeps RIGGED's clips instead);
  * a track that exists in BASE only (a new part): BASE's track, inserted after the track that precedes it in
    BASE, with a fresh track Id and fresh object ids (it has no devices: rig.py builds them);
  * a track of RIGGED that BASE lacks: refused (nothing is ever dropped silently). A GroupTrack too: ungroup it
    in Live before, group again after;
  * locators: BASE's. Tempo, returns, master and everything else: RIGGED's.
--was OLD_BASE.als, the base RIGGED.als was made from (for v03: v02's build/rave_base.als, kept as
rave_base_v02.als): refuse, writing nothing, when a MIDI clip of RIGGED differs from OLD_BASE's (notes, mute,
clip envelopes, name, loop) or was added or removed by hand, since BASE's clip would replace it. The list says
what differs. Without --was nothing is checked.
OUT.als must not exist; RIGGED.als, BASE.als and OLD_BASE.als are only read. The clips of tools/als.py carry no
object ids, so only an inserted track needs new ones (NextPointeeId is raised past them). Standard library only.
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
EPS = 1e-6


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


def span(clip):
    """(start, end) in beats of an arrangement clip, the key that pairs the clips of two sets."""
    return (round(float(clip.find("CurrentStart").get("Value")), 6),
            round(float(clip.find("CurrentEnd").get("Value")), 6))


def label(clip):
    return "%r (beats %g-%g)" % ((clip.find("Name").get("Value"),) + span(clip))


def fingerprint(clip):
    """What a hand edit of an arrangement MIDI clip changes, field by field. Attributes that Live adds when it
    saves a set written by tools/als.py (IsEnabled, Probability, VelocityDeviation) count at their defaults."""
    def val(path, default=None):
        e = clip.find(path)
        return default if e is None else e.get("Value")

    def num(x):
        return round(float(x), 6)

    notes = []
    for kt in clip.iter("KeyTrack"):
        key = int(kt.find("MidiKey").get("Value"))
        notes += [(key, num(n.get("Time")), num(n.get("Duration")), num(n.get("Velocity")),
                   n.get("IsEnabled", "true"), num(n.get("Probability", 1)), num(n.get("VelocityDeviation", 0)))
                  for n in kt.iter("MidiNoteEvent")]
    return {"name": val("Name"), "place": span(clip),
            "loop": (num(val("Loop/LoopStart", 0)), num(val("Loop/LoopEnd", 0)), val("Loop/LoopOn")),
            "mute": val("Disabled", "false"), "notes": sorted(notes),
            "clip envelopes": len(list(clip.iter("ClipEnvelope")))}


def hand_edits(rigged, was):
    """MIDI clips of RIGGED that differ from those of WAS, the base RIGGED was made from: one line each."""
    old_tracks = {name_of(t): t for t in was.getroot().find("LiveSet/Tracks") if t.tag == "MidiTrack"}
    out = []
    for t in rigged.getroot().find("LiveSet/Tracks"):
        if t.tag != "MidiTrack":
            continue
        name = name_of(t)
        mine = {span(c): c for c in events(t) if c.tag == "MidiClip"}
        old = {span(c): c for c in events(old_tracks[name]) if c.tag == "MidiClip"} if name in old_tracks else {}
        for k in sorted(set(mine) | set(old)):
            if k not in old:
                out.append(f"{name}: clip {label(mine[k])} added by hand")
            elif k not in mine:
                out.append(f"{name}: clip {label(old[k])} removed by hand")
            else:
                a, b = fingerprint(mine[k]), fingerprint(old[k])
                diff = [f for f in a if a[f] != b[f]]
                if diff:
                    out.append(f"{name}: clip {label(mine[k])} edited by hand ({', '.join(diff)})")
    return out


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


def merge_clips(name, old, new):
    """RIGGED's clips `old` and BASE's clips `new` (copies) of one MIDI track: BASE's clips, a BASE clip muted
    where the RIGGED clip of the same span is muted, and the RIGGED clips BASE lacks, muted, in time order."""
    by_span = {span(c): c for c in new}
    next_id = max([int(c.get("Id")) for c in old + new if c.get("Id") is not None] + [-1]) + 1
    kept, muted = [], []
    for c in old:
        k, off = span(c), c.find("Disabled")
        if off is None:
            raise SystemExit(f"{name}: clip {label(c)} has no Disabled element (mute): nothing written")
        if k in by_span:
            if off.get("Value") == "true":
                by_span[k].find("Disabled").set("Value", "true")
                muted.append(c.find("Name").get("Value"))
            continue
        if any(k[0] < e - EPS and s < k[1] - EPS for s, e in by_span):
            raise SystemExit(f"{name}: clip {label(c)} overlaps a clip of the base: nothing written")
        off.set("Value", "true")
        c.set("Id", str(next_id))
        next_id += 1
        kept.append(c)
    return sorted(new + kept, key=lambda c: span(c)), kept, muted


def transplant(rigged, base, keep_vox=False, say=print, drop_old=False):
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
            old, new = list(ev_r), [copy.deepcopy(c) for c in ev_b]
            for c in old:
                ev_r.remove(c)
            kept, muted = [], []
            if rt.tag == "MidiTrack" and not drop_old:
                new, kept, muted = merge_clips(name, old, new)
            for c in new:
                ev_r.append(c)
            line = f"~ {name}: {len(old)} -> {len(ev_r)} clips"
            if kept:
                line += f", {len(kept)} kept muted (no notes there now): {[c.find('Name').get('Value') for c in kept]}"
            if muted:
                line += f", {len(muted)} muted as in the rigged set: {muted}"
            report.append(line)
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
    ap.add_argument("--was", metavar="OLD_BASE.als",
                    help="the base RIGGED was made from: refuse when a MIDI clip of RIGGED differs from it")
    ap.add_argument("--keep-vox", action="store_true", help="keep the rigged set's vocal clips")
    ap.add_argument("--drop-old", action="store_true",
                    help="drop the rigged set's MIDI clips that the base lacks instead of keeping them muted")
    ap.add_argument("--dry-run", action="store_true", help="print what would change, write nothing")
    a = ap.parse_args()
    out = Path(a.out)
    if out.exists() and not a.dry_run:
        raise SystemExit(f"{out} exists: nothing written")
    rigged = load(a.rigged)
    if a.was:
        edits = hand_edits(rigged, load(a.was))
        if edits:
            print(f"{len(edits)} MIDI clips of the rigged set differ from {a.was}; the base's clips would replace "
                  f"them. Nothing written.")
            for line in edits:
                print("  " + line)
            return 1
        print(f"--was: every MIDI clip of the rigged set is as in {a.was}")
    else:
        print("hand edits of MIDI clips not checked (no --was)")
    tree = transplant(rigged, load(a.base), a.keep_vox, drop_old=a.drop_old)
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
