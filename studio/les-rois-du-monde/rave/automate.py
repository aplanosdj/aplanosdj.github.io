#!/usr/bin/env python3
"""Rave Edit: write the arrangement automation into a COPY of the saved set (the source is never modified).

    python3 automate.py SRC.als --list "TRACK" ["DEVICE NAME"]     # automatable parameters of a device: XML path,
                                                                   # stored value, range (to fill TAGS)
    python3 automate.py SRC.als --plan RESOLVED.json --dry-run     # resolve every target, print the plan
    python3 automate.py SRC.als DST.als --plan RESOLVED.json       # write DST (refuses to overwrite)

RESOLVED.json comes from resolve_plan.py: lanes {track, device, param, device_class, current, min, max,
segments [{from_bar, to_bar, a, b, interp}]} with values already in Live's internal units. A lane is found in the
set by track name, device display name and TAGS[(device XML tag, parameter name)]; the stored value and range in
the file must agree with what Live reported, otherwise the lane is refused (wrong tag or another scale).
Tracks with a device named PUMP and no pump lane in the plan get the default depth per section (PUMP_DB).
Envelope format as Live writes it: first event at Time -63072000, FloatEvent in stored units, a sudden change
as two events at the same time. Standard library only.
"""
import gzip
import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

PRE = -63072000
PROJECT = Path.home() / "Music/Les Rois du Monde - Rave Edit Project"


def amt(db):
    """Depth of the pump in dB -> LFO Amount (0..1), taking the tremolo as a linear gain dip: 6 dB = 0.5."""
    return round(1.0 - 10.0 ** (-db / 20.0), 4)


# Default pump depth per section in dB (track B: 8-12 dB in sparse sections, about 6 dB in the first drop,
# 3-5 dB with the theme, none in the main breakdown; it keeps pulsing when the kick is out).
PUMP_DB = {"INTRO": 9, "KICK": 10, "HATS": 10, "GROOVE A": 10, "GROOVE B": 9, "BREAK 1": 4, "BUILD 1": (4, 8),
           "DROP 1A": 6, "DROP 1B": 6, "DROP 1C": 6, "THEME": 4, "PEAK 1": 4, "BREAKDOWN": 0,
           "BREAKDOWN THEME": 0, "BUILD 2": (0, 8), "DROP 2A": 6, "PEAK 2": 4, "PEAK 3A": 4, "PEAK 3B": 5,
           "OUTRO A": 9, "OUTRO B": 9}
PUMP_SHARE = {"RISER": 0.5, "IMPACT": 0.0, "NOISE": 0.7,
              "VOX REFRAIN": 0.75, "VOX HOOK A": 0.75, "VOX HOOK B": 0.75, "VOX FX": 0.75}   # others 1.0

# (device XML tag, parameter name in Live) -> path of the parameter element inside the device.
# Filled from `--list` on the saved set; a pair that is missing is reported, never guessed.
TAGS = {}
MIXER_TAGS = {"volume": "Volume"}


# ------------------------------------------------------------------------------------------------ set access
def tracks(ls):
    out = {}
    main = ls.find("MainTrack") if ls.find("MainTrack") is not None else ls.find("MasterTrack")
    for tr in list(ls.find("Tracks")) + ([main] if main is not None else []):
        name = tr.find("Name/EffectiveName").get("Value")
        out[name] = tr
        if len(name) > 2 and name[1] == "-" and name[0] in "ABCDEFGHIJKL":
            out.setdefault(name[2:], tr)          # return tracks: "A-HALL" also as "HALL"
    if main is not None:
        out["MASTER"] = main
    return out


def return_ids(ls):
    """Return track name (without letter prefix) -> index of its send."""
    names = []
    for tr in ls.find("Tracks"):
        if tr.tag == "ReturnTrack":
            n = tr.find("Name/EffectiveName").get("Value")
            names.append(n[2:] if len(n) > 2 and n[1] == "-" else n)
    return {n: i for i, n in enumerate(names)}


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


def match_param(dev, lane):
    """Path of the one automatable parameter whose stored value and range equal what Live reported for the lane
    (resolve_plan.py), when TAGS has no entry. Ambiguous or no match: error, never a guess."""
    if "current" not in lane:
        raise ValueError(f"no XML path known for ({dev.tag!r}, {lane['param']!r}) and no value from Live to match")
    tol = 1e-4 * max(1.0, abs(lane["max"] - lane["min"]))
    hits = []
    for path, e in automatable(dev):
        r = e.find("MidiControllerRange")
        if r is None:
            continue
        lo, hi, v = (float(r.find("Min").get("Value")), float(r.find("Max").get("Value")),
                     float(e.find("Manual").get("Value")))
        if abs(lo - lane["min"]) <= tol and abs(hi - lane["max"]) <= tol and abs(v - lane["current"]) <= tol:
            hits.append(path)
    if len(hits) != 1:
        raise ValueError(f"({dev.tag!r}, {lane['param']!r}): {len(hits)} parameters match value {lane['current']} "
                         f"and range [{lane['min']}, {lane['max']}] {hits[:6]}: add it to TAGS")
    return hits[0]


def fmt(v):
    return f"{float(v):.10g}"


def envelope_xml(env_id, pointee, pre, pts):
    ev = [f'<FloatEvent Id="0" Time="{PRE}" Value="{fmt(pre)}" />']
    for i, (t, v) in enumerate(pts, start=1):
        ev.append(f'<FloatEvent Id="{i}" Time="{fmt(t)}" Value="{fmt(v)}" />')
    return ET.fromstring(
        f'<AutomationEnvelope Id="{env_id}"><EnvelopeTarget><PointeeId Value="{pointee}" /></EnvelopeTarget>'
        f'<Automation><Events>{"".join(ev)}</Events><AutomationTransformViewState>'
        f'<IsTransformPending Value="false" /><TimeAndValueTransforms /></AutomationTransformViewState>'
        f'</Automation></AutomationEnvelope>')


def points(segments):
    """Segments [{from_bar, to_bar, a, b, interp, via}] (bars from 1, to_bar exclusive) -> (pre, [(beat, value)])."""
    pts = []
    for s in segments:
        t0, t1 = (s["from_bar"] - 1) * 4.0, (s["to_bar"] - 1) * 4.0
        a, b = float(s["a"]), float(s["b"])
        if t1 <= t0:
            raise ValueError(f"segment {s['from_bar']}-{s['to_bar']} has no length")
        if not pts:
            if t0 != 0:
                raise ValueError("the first segment must start at bar 1")
            pts.append((0.0, a))
        else:
            lt, lv = pts[-1]
            if t0 < lt - 1e-9:
                raise ValueError(f"segment at bar {s['from_bar']} starts before the previous one ends")
            if lt < t0:
                pts.append((t0, lv))               # hold
            if lv != a:
                pts.append((t0, a))                # jump
        if b != a:
            kind = s.get("interp", "lin")
            if kind == "geo" and a > 0 and b > 0:
                n = max(1, int(round(t1 - t0)))
                pts += [(t0 + (t1 - t0) * i / n, a * (b / a) ** (i / n)) for i in range(1, n + 1)]
            elif kind == "via" and s.get("via"):
                mids = list(s["via"])
                n = len(mids) + 1
                pts += [(t0 + (t1 - t0) * i / n, float(mids[i - 1])) for i in range(1, n)] + [(t1, b)]
            else:
                pts.append((t1, b))
    times = [t for t, _ in pts]
    if any(x == y == z for x, y, z in zip(times, times[1:], times[2:])):
        raise ValueError("three events at one time")
    return pts[0][1], pts


def default_pump(sections, share):
    segs = []
    for s in sections:
        d = PUMP_DB[s["name"]]
        a, b = (d if isinstance(d, tuple) else (d, d))
        segs.append({"from_bar": s["first_bar"], "to_bar": s["last_bar"] + 1, "a": amt(a * share), "b": amt(b * share)})
    segs[-1]["to_bar"] = 220
    return segs


def list_params(T, track, want):
    tr = T[track]
    for d in devices(tr):
        if want and dev_name(d) != want:
            continue
        print(f'## {d.tag} "{dev_name(d)}"')
        for path, e in automatable(d):
            r = e.find("MidiControllerRange")
            rng = f"{r.find('Min').get('Value')}..{r.find('Max').get('Value')}" if r is not None else "switch"
            print(f"  {path:58s} {e.find('Manual').get('Value'):>14s}  [{rng}]")
    mx = tr.find("DeviceChain/Mixer")
    print("## Mixer: volume", mx.find("Volume/Manual").get("Value"), "sends",
          [(h.get("Id"), h.find("Send/Manual").get("Value")) for h in mx.findall("Sends/TrackSendHolder")])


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
        list_params(T, a[i + 1], a[i + 2] if len(a) > i + 2 else None)
        return 0
    dry = "--dry-run" in a
    plan_path = a[a.index("--plan") + 1] if "--plan" in a else None
    rest = [x for i, x in enumerate(a[1:], 1) if not x.startswith("--") and a[i - 1] != "--plan"]
    dst = None if dry else rest[0]
    if dst and (os.path.abspath(dst) == os.path.abspath(src) or os.path.exists(dst)):
        sys.exit(f"refuse to write {dst}: same as the source or already exists")
    song = json.loads((PROJECT / "build/rave_song.json").read_text(encoding="utf-8"))
    lanes = json.load(open(plan_path, encoding="utf-8"))["lanes"] if plan_path else []
    have_pump = {l["track"] for l in lanes if l["device"] == "PUMP" and l["param"] == "LFO Amount"}
    for name, tr in T.items():
        if name in have_pump or (len(name) > 2 and name[1] == "-") or name == "MASTER":
            continue
        if any(dev_name(d) == "PUMP" for d in devices(tr)):
            share = PUMP_SHARE.get(name, 1.0)
            lanes.append({"track": name, "device": "PUMP", "param": "LFO Amount", "default": True,
                          "segments": default_pump(song["sections"], share), "why": f"default pump depth x{share}"})
    sends = return_ids(ls)
    errors, n = [], 0
    for lane in lanes:
        label = f"{lane['track']} / {lane['device']} / {lane['param']}"
        try:
            tr = T[lane["track"]]
            if lane["device"] == "MIXER":
                mx = tr.find("DeviceChain/Mixer")
                if lane["param"].startswith("send "):
                    e = mx.find(f"Sends/TrackSendHolder[@Id='{sends[lane['param'][5:]]}']/Send")
                else:
                    e = mx.find(MIXER_TAGS[lane["param"]])
            else:
                dev = find_device(tr, lane["device"])
                tag = TAGS.get((dev.tag, lane["param"]))
                if not tag:
                    tag = match_param(dev, lane)
                    print(f"     {label}: matched by value and range -> {dev.tag}/{tag}")
                e = dev.find(tag)
            if e is None or e.find("AutomationTarget") is None:
                raise ValueError("parameter not found in the set")
            manual = float(e.find("Manual").get("Value"))
            r = e.find("MidiControllerRange")
            lo, hi = float(r.find("Min").get("Value")), float(r.find("Max").get("Value"))
            if "current" in lane:
                tol = 1e-3 * max(1.0, abs(hi - lo))
                if abs(lo - lane["min"]) > tol or abs(hi - lane["max"]) > tol:
                    raise ValueError(f"range in the file [{lo}, {hi}] differs from Live's [{lane['min']}, {lane['max']}]")
                if abs(manual - lane["current"]) > 10 * tol:
                    raise ValueError(f"value in the file {manual} differs from Live's {lane['current']}: wrong path?")
            pre, pts = points(lane["segments"])
            bad = [v for _, v in pts if not lo - 1e-6 <= v <= hi + 1e-6]
            if bad:
                raise ValueError(f"values {bad[:3]} outside [{lo}, {hi}]")
            pointee = e.find("AutomationTarget").get("Id")
            envs = tr.find("AutomationEnvelopes/Envelopes")
            if any(x.find("EnvelopeTarget/PointeeId").get("Value") == pointee for x in envs):
                raise ValueError("this parameter already has automation")
            env_id = 1 + max([int(x.get("Id")) for x in envs] or [-1])
            envs.append(envelope_xml(env_id, pointee, pre, pts))
            n += 1
            print(f"auto {label:52s} target {pointee:>6s} {len(pts) + 1:3d} points  "
                  f"{min(v for _, v in pts):.4g}..{max(v for _, v in pts):.4g}")
        except (ValueError, KeyError) as ex:
            errors.append(f"{label}: {ex}")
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
