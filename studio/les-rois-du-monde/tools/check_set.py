"""Structural checks for a generated .als (not a Live readback).

Implements the seven "hard QA gates" documented by als-generator (references/qa-gates.md,
MIT, https://github.com/daitomanabe/als-generator): gzip, XML, NextPointeeId above every Id,
unique Pointee-namespace Ids, every list member has an Id, no dangling references, no device
class newer than the document version. Plus checks specific to this project.

    python3 tools/check_set.py "<set>.als" [--expect-tracks N] [--expect-locators N]

Exit status 1 on any failure.
"""
from __future__ import annotations

import argparse
import gzip
import sys
from xml.etree import ElementTree as ET

LIST_STRICT = ("Devices", "Tracks", "Envelopes", "Events", "ClipSlotList", "Scenes", "WarpMarkers",
               "TimeSignatures", "Sends", "SendsPre")


def is_pointee_tag(tag: str) -> bool:
    return tag in ("Pointee", "AutomationTarget") or tag.endswith("ModulationTarget") or tag.startswith("ControllerTargets.")


def list_ids(root):
    bad = []
    for e in root.iter():
        kids = [k for k in e if k.tag != e.tag]
        if kids and (e.tag in LIST_STRICT or (e.tag in ("Locators", "AutomationLanes") and kids[0].tag == e.tag[:-1])):
            bad += [(e.tag, k.tag) for k in kids if "Id" not in k.attrib]
    return bad


def check(path: str, expect_tracks=None, expect_locators=None, verbose=True) -> bool:
    results = []

    def ok(cond, msg):
        results.append((bool(cond), msg))

    try:
        raw = gzip.open(path).read()
        ok(True, "1 gzip readable")
    except Exception as e:  # noqa: BLE001
        ok(False, f"1 gzip readable: {e}")
        return report(results, verbose)
    try:
        root = ET.fromstring(raw)
        ok(True, "2 XML parses")
    except Exception as e:  # noqa: BLE001
        ok(False, f"2 XML parses: {e}")
        return report(results, verbose)
    ls = root.find("LiveSet")

    max_id, pids, dups = 0, set(), []
    for e in root.iter():
        for a in ("Id", "LomId", "LomIdView"):
            v = e.attrib.get(a)
            if v is not None and v.lstrip("-").isdigit():
                max_id = max(max_id, int(v))
        if e.tag == "PointeeId":
            max_id = max(max_id, int(e.get("Value")))
        if e.get("Id") is not None and is_pointee_tag(e.tag):
            i = int(e.get("Id"))
            if i in pids:
                dups.append(i)
            pids.add(i)
    nxt = int(ls.find("NextPointeeId").get("Value"))
    ok(nxt > max_id, f"3 NextPointeeId {nxt} > max Id {max_id}")
    ok(not dups, f"4 Pointee namespace unique ({len(pids)} ids, {len(dups)} duplicates)")

    bad = list_ids(root)
    ok(not bad, f"5 list members all have Id ({len(bad)} missing {bad[:3]})")

    grooves = {x.get("Id") for x in ls.findall("GroovePool/Grooves/Groove")}
    badg = [c.find("GrooveSettings/GrooveId").get("Value") for c in root.iter()
            if c.tag in ("AudioClip", "MidiClip") and c.find("GrooveSettings/GrooveId") is not None
            and c.find("GrooveSettings/GrooveId").get("Value") not in ("-1", *grooves)]
    ok(not badg, f"6a GrooveId all -1 or in pool ({len(badg)} dangling)")
    dang = {p.get("Value") for p in root.iter("PointeeId")} - {str(i) for i in pids}
    ok(not dang, f"6b PointeeId all resolve ({len(dang)} dangling)")
    tracks = list(ls.find("Tracks"))
    track_ids = [t.get("Id") for t in tracks]
    ok(len(set(track_ids)) == len(track_ids), "6c track Ids unique")
    refs = [r.find("Target").get("Value") for r in root.iter() if r.tag.endswith("Routing") and r.find("Target") is not None]
    bad_t = [t for t in refs if "/Track." in t and t.split("/Track.")[1].split("/")[0] not in set(track_ids)]
    ok(not bad_t, f"6d routing Track.N refs exist ({len(bad_t)} dangling)")
    scenes = len(ls.findall("Scenes/Scene"))
    players = [t for t in tracks if t.tag in ("MidiTrack", "AudioTrack")]
    ok(all(len(t.find("DeviceChain/MainSequencer/ClipSlotList")) == scenes for t in players),
       f"6e clip slots per track == scenes ({scenes})")
    n_ret = len([t for t in tracks if t.tag == "ReturnTrack"])
    ok(all(len(t.find("DeviceChain/Mixer/Sends")) == n_ret for t in players), f"6f sends per track == returns ({n_ret})")
    ok(len(ls.find("SendsPre")) == n_ret, "6g SendsPre count == returns")

    devices = [d.tag for d in root.iter("Devices") for d in d]
    ok(not devices, f"7 no device classes written ({len(devices)} found)")
    ok(root.get("MinorVersion") == "12.0_12300", f"7b document version {root.get('MinorVersion')}")

    # project-specific
    tempo = float(ls.find("MainTrack/DeviceChain/Mixer/Tempo/Manual").get("Value"))
    env_tempo = [ev for env in ls.findall("MainTrack/AutomationEnvelopes/Envelopes/AutomationEnvelope")
                 for ev in env.iter("FloatEvent")]
    ok(env_tempo and float(env_tempo[0].get("Value")) == tempo, f"P1 tempo {tempo} matches its envelope anchor")
    clip_problems = []
    n_clips = n_notes = 0
    for t in players:
        prev_end = -1.0
        for c in t.iter("MidiClip"):
            n_clips += 1
            s = float(c.find("CurrentStart").get("Value"))
            e = float(c.find("CurrentEnd").get("Value"))
            L = float(c.find("Loop/LoopEnd").get("Value"))
            if abs(float(c.get("Time")) - s) > 1e-9 or abs(e - s - L) > 1e-9:
                clip_problems.append(f"{c.find('Name').get('Value')}: start/end/loop mismatch")
            if s < prev_end - 1e-9:
                clip_problems.append(f"{c.find('Name').get('Value')}: overlaps previous clip")
            prev_end = e
            ids = []
            for kt in c.iter("KeyTrack"):
                p = int(kt.find("MidiKey").get("Value"))
                if not 0 <= p <= 127:
                    clip_problems.append(f"pitch {p}")
                for n in kt.iter("MidiNoteEvent"):
                    n_notes += 1
                    ids.append(int(n.get("NoteId")))
                    tt, d, v = float(n.get("Time")), float(n.get("Duration")), int(n.get("Velocity"))
                    if tt < 0 or d <= 0 or tt + d > L + 1e-9 or not 1 <= v <= 127:
                        clip_problems.append(f"{c.find('Name').get('Value')}: bad note {tt},{d},{v}")
            nxt_note = int(c.find("Notes/NoteIdGenerator/NextId").get("Value"))
            if ids and (sorted(ids) != list(range(1, len(ids) + 1)) or nxt_note != len(ids) + 1):
                clip_problems.append(f"{c.find('Name').get('Value')}: NoteIds not 1..n")
    ok(not clip_problems, f"P2 {n_clips} clips / {n_notes} notes consistent ({clip_problems[:3]})")
    if expect_tracks is not None:
        ok(len(tracks) == expect_tracks, f"P3 {len(tracks)} tracks (expected {expect_tracks})")
    locs = ls.findall("Locators/Locators/Locator")
    if expect_locators is not None:
        ok(len(locs) == expect_locators, f"P4 {len(locs)} locators (expected {expect_locators})")
    times = [float(x.find("Time").get("Value")) for x in locs]
    ok(times == sorted(times), "P5 locators in time order")
    return report(results, verbose)


def report(results, verbose=True) -> bool:
    if verbose:
        for good, msg in results:
            print(("PASS " if good else "FAIL ") + msg)
    return all(g for g, _ in results)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("als")
    ap.add_argument("--expect-tracks", type=int)
    ap.add_argument("--expect-locators", type=int)
    a = ap.parse_args()
    sys.exit(0 if check(a.als, a.expect_tracks, a.expect_locators) else 1)
