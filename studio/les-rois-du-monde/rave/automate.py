#!/usr/bin/env python3
"""Rave Edit: write the arrangement automation into a COPY of the saved set (the source is never modified).

    python3 automate.py SRC.als --list "TRACK" ["DEVICE NAME"]   # automatable parameters of a device (XML tags,
                                                                 # stored value, range): to find tags and scales
    python3 automate.py SRC.als --dry-run                        # resolve every target, print the plan
    python3 automate.py SRC.als DST.als                          # write DST (refuses to overwrite)

The plan (PLAN below) is given per section of rave_song.json: a number holds the value over the section, a pair
(a, b) ramps from a to b over the section, None leaves the parameter where the previous section left it.
Envelope format as Live writes it: first event at Time -63072000, FloatEvent in the parameter's stored units,
a sudden change as two events at the same time. Standard library only.
"""
import gzip
import json
import math
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

PRE = -63072000
PROJECT = Path.home() / "Music/Les Rois du Monde - Rave Edit Project"
SECTIONS = ["INTRO", "KICK", "HATS", "GROOVE A", "GROOVE B", "BREAK 1", "BUILD 1", "DROP 1A", "DROP 1B", "DROP 1C",
            "THEME", "PEAK 1", "BREAKDOWN", "BREAKDOWN THEME", "BUILD 2", "DROP 2A", "PEAK 2", "PEAK 3A", "PEAK 3B",
            "OUTRO A", "OUTRO B"]


def amt(db):
    """Depth of the pump in dB -> LFO Amount (0..1), taking the tremolo as a linear gain dip: 6 dB = 0.5."""
    return round(1.0 - 10.0 ** (-db / 20.0), 4)


# ------------------------------------------------------------------------------------------------ the plan
# Pump depth per section in dB (track B: 8-12 dB in sparse sections, about 6 dB in the first drop, 3-5 dB with
# the theme, none in the main breakdown; it keeps pulsing when the kick is out).
PUMP_DB = {"INTRO": 9, "KICK": 10, "HATS": 10, "GROOVE A": 10, "GROOVE B": 9, "BREAK 1": 4, "BUILD 1": (4, 8),
           "DROP 1A": 6, "DROP 1B": 6, "DROP 1C": 6, "THEME": 4, "PEAK 1": 4, "BREAKDOWN": 0,
           "BREAKDOWN THEME": 0, "BUILD 2": (0, 8), "DROP 2A": 6, "PEAK 2": 4, "PEAK 3A": 4, "PEAK 3B": 5,
           "OUTRO A": 9, "OUTRO B": 9}
PUMP_TRACKS = {  # track: share of the depth above (the voice pumps with the music, a little less deep)
    "ACID": 1.0, "LEAD": 1.0, "STAB m": 1.0, "STAB M": 1.0, "HOOVER": 1.0, "ARP": 1.0, "PAD": 1.0,
    "RISER": 0.5, "IMPACT": 0.0, "NOISE": 0.7,
    "VOX REFRAIN": 0.75, "VOX HOOK A": 0.75, "VOX HOOK B": 0.75, "VOX FX": 0.75,
    "HALL": 1.0, "DELAY": 1.0, "PLATE": 1.0,
}
# Other lanes: (track, device display name, parameter key of TAGS, {section: value}); values in stored units.
LANES = []

# XML tag of each automated parameter, per device tag (filled from --list on the saved set).
TAGS = {"PUMP": None}


# ------------------------------------------------------------------------------------------------ set access
def tracks(ls):
    out = {}
    for tr in list(ls.find("Tracks")) + [ls.find("MainTrack") if ls.find("MainTrack") is not None else ls.find("MasterTrack")]:
        if tr is None:
            continue
        name = tr.find("Name/EffectiveName").get("Value")
        out[name] = tr
        if len(name) > 2 and name[1] == "-" and name[0] in "ABCDEFGHIJKL":
            out.setdefault(name[2:], tr)          # return tracks: "A-HALL" also as "HALL"
    return out


def devices(tr):
    d = tr.find("DeviceChain/DeviceChain/Devices")
    return list(d) if d is not None else []


def dev_name(dev):
    u = dev.find("UserName")
    return u.get("Value") if u is not None else ""


def find_device(tr, name):
    hits = [d for d in devices(tr) if dev_name(d) == name]
    if len(hits) != 1:
        raise ValueError(f"{len(hits)} devices named {name!r} (have {[dev_name(d) or d.tag for d in devices(tr)]})")
    return hits[0]


def automatable(dev):
    """[(path, element)] of every parameter of the device that has an AutomationTarget."""
    out = []

    def walk(e, path):
        for c in e:
            p = path + [c.tag]
            if c.find("AutomationTarget") is not None and c.find("Manual") is not None:
                out.append(("/".join(p), c))
            else:
                walk(c, p)
    walk(dev, [])
    return out


def fmt(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    return f"{float(v):.10g}"


def envelope_xml(env_id, pointee, pre, pts, etype="FloatEvent"):
    ev = [f'<{etype} Id="0" Time="{PRE}" Value="{fmt(pre)}" />']
    for i, (t, v) in enumerate(pts, start=1):
        ev.append(f'<{etype} Id="{i}" Time="{fmt(t)}" Value="{fmt(v)}" />')
    return ET.fromstring(
        f'<AutomationEnvelope Id="{env_id}"><EnvelopeTarget><PointeeId Value="{pointee}" /></EnvelopeTarget>'
        f'<Automation><Events>{"".join(ev)}</Events><AutomationTransformViewState>'
        f'<IsTransformPending Value="false" /><TimeAndValueTransforms /></AutomationTransformViewState>'
        f'</Automation></AutomationEnvelope>')


def lane_points(spec, sections, default, log=False):
    """spec {section: value | (a, b) | None} -> (value before the song, [(time, value)])."""
    pts, cur = [], None
    for s in sections:
        v = spec.get(s["name"])
        t0, t1 = s["start_beat"], s["end_beat"]
        if v is None:
            continue
        a, b = (v if isinstance(v, tuple) else (v, v))
        if cur is None:
            pre = a
            pts.append((t0, a))
        elif a != cur:
            if pts[-1][0] != t0:
                pts.append((t0, cur))
            pts.append((t0, a))
        if b != a:
            if pts[-1][0] != t0:
                pts.append((t0, a))               # hold up to the start of the ramp
            if log and a > 0 and b > 0:
                n = max(1, int(t1 - t0))
                for i in range(1, n + 1):
                    pts.append((t0 + (t1 - t0) * i / n, a * (b / a) ** (i / n)))
            else:
                pts.append((t1, b))
        cur = b
    if not pts:
        return default, [(0.0, default)]
    if pts[0][0] > 0:
        pts.insert(0, (0.0, pre))
    times = [t for t, _ in pts]
    assert all(b >= a for a, b in zip(times, times[1:])), "times go backwards"
    assert not any(a == b == c for a, b, c in zip(times, times[1:], times[2:])), "three events at one time"
    return pre, pts


def build_plan():
    plan = []
    for track, share in PUMP_TRACKS.items():
        spec = {}
        for sec, d in PUMP_DB.items():
            spec[sec] = tuple(amt(x * share) for x in d) if isinstance(d, tuple) else amt(d * share)
        plan.append((track, "PUMP", "PUMP", spec, False, f"pump depth x{share}"))
    for track, dev, key, spec, log in LANES:
        plan.append((track, dev, key, spec, log, key))
    return plan


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    src = a[0]
    root = ET.fromstring(gzip.open(src).read())
    ls = root.find("LiveSet")
    T = tracks(ls)
    if "--list" in a:
        i = a.index("--list")
        tr = T[a[i + 1]]
        want = a[i + 2] if len(a) > i + 2 else None
        for d in devices(tr):
            if want and dev_name(d) != want:
                continue
            print(f"## {d.tag} \"{dev_name(d)}\"")
            for path, e in automatable(d):
                r = e.find("MidiControllerRange")
                rng = f"{r.find('Min').get('Value')}..{r.find('Max').get('Value')}" if r is not None else "switch"
                print(f"  {path:60s} {e.find('Manual').get('Value'):>14s}  [{rng}]")
        mx = tr.find("DeviceChain/Mixer")
        print("## Mixer sends:", [h.get("Id") for h in mx.findall("Sends/TrackSendHolder")],
              "volume", mx.find("Volume/Manual").get("Value"))
        return 0
    dry = "--dry-run" in a
    dst = None if dry else a[1]
    if dst and (os.path.abspath(dst) == os.path.abspath(src) or os.path.exists(dst)):
        sys.exit(f"refuse to write {dst}: same as the source or already exists")
    song = json.loads((PROJECT / "build/rave_song.json").read_text(encoding="utf-8"))
    sections = song["sections"]
    assert [s["name"] for s in sections] == SECTIONS, "sections of rave_song.json differ from this script"
    errors, n = [], 0
    for track, dev, key, spec, log, label in build_plan():
        try:
            tr = T[track]
            if dev == "MIXER":
                e = tr.find("DeviceChain/Mixer/" + TAGS[key])
            else:
                tag = TAGS.get(key)
                if not tag:
                    raise ValueError(f"no XML tag known for {key}")
                e = find_device(tr, dev).find(tag)
            if e is None or e.find("AutomationTarget") is None:
                raise ValueError("parameter not found")
            manual = float(e.find("Manual").get("Value"))
            pre, pts = lane_points(spec, sections, manual, log)
            r = e.find("MidiControllerRange")
            lo, hi = float(r.find("Min").get("Value")), float(r.find("Max").get("Value"))
            bad = [v for _, v in pts if not lo - 1e-9 <= v <= hi + 1e-9]
            if bad:
                raise ValueError(f"values {bad[:3]} outside [{lo}, {hi}]")
            pointee = e.find("AutomationTarget").get("Id")
            envs = tr.find("AutomationEnvelopes/Envelopes")
            if any(x.find("EnvelopeTarget/PointeeId").get("Value") == pointee for x in envs):
                raise ValueError("this parameter already has automation")
            env_id = 1 + max([int(x.get("Id")) for x in envs] or [-1])
            envs.append(envelope_xml(env_id, pointee, pre, pts))
            n += 1
            print(f"auto {track:12s} {dev:16s} {label:22s} target {pointee:>6s} {len(pts) + 1:3d} points  "
                  f"{min(v for _, v in pts):.4g}..{max(v for _, v in pts):.4g}")
        except (ValueError, KeyError) as ex:
            errors.append(f"{track} / {dev} / {key}: {ex}")
    for e in errors:
        print("ERROR", e)
    if errors:
        print(f"{len(errors)} errors: nothing written")
        return 2
    if dry:
        print(f"dry run: {n} envelopes resolved, nothing written")
        return 0
    data = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode").encode("utf-8")
    tmp = dst + ".tmp"
    with gzip.open(tmp, "wb") as f:
        f.write(data)
    ET.fromstring(gzip.open(tmp).read())
    os.replace(tmp, dst)
    print(f"written: {dst} ({os.path.getsize(dst)} bytes), {n} envelopes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
