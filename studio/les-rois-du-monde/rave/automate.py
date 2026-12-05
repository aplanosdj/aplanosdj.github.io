#!/usr/bin/env python3
"""Rave Edit: write the arrangement automation into a COPY of the saved set (the source is never modified).

    python3 automate.py SRC.als --list "TRACK" ["DEVICE NAME"]     # automatable parameters of a device: XML path,
                                                                   # stored value, range (to fill TAGS)
    python3 automate.py SRC.als --plan RESOLVED.json --dry-run     # resolve every target, print the plan
    python3 automate.py SRC.als DST.als --plan RESOLVED.json       # write DST (refuses to overwrite)

RESOLVED.json comes from resolve_plan.py: lanes {track, device, param, device_class, current, current_shown, min,
max, segments [{from_bar, to_bar, a, b, shown, interp}]} with values already in Live's internal units. A lane is
found in the set by track name, device display name and TAGS[(device XML tag, parameter name)]; the stored value
and range in the file must agree with what Live reported, otherwise the lane is refused (wrong tag or another
scale).

MIXER lanes (device "MIXER", param "volume" or "send <RETURN>") are the exception. The set stores a fader or a
send as a LINEAR GAIN (1 = 0 dB, the range minimum 0.0003162277571 = -70 dB, which Live shows as "-inf dB"): the
Manual, the MidiControllerRange and the envelope events alike (Live's own sets: the producer's v03a, the demo
songs; tools/als.py). Live's object model gives a FADER POSITION instead (0-1, a send at -24 dB is 0.4), so
`current`, `min`, `max`, `a` and `b` of a MIXER lane are not used. The values come from what Live DISPLAYED:
`shown` [a, b] of each segment and `current_shown`; "X dB" -> 10 ** (X / 20), "-inf dB" -> the range minimum,
clamped to the stored range. The lane is refused when
  - the stored range is not the one Live's own sets use (GAIN_RANGE: a send 0.0003162277571-1, a track volume
    0.0003162277571-1.99526238, that is -inf to +6 dB),
  - the file's Manual is more than 0.1 dB away from current_shown (the minimum counts as -inf),
  - a displayed value is missing or not in dB ("X dB" or "-inf dB"),
  - a segment's interp is "geo" or "via" (resolve_plan.py works those out on fader positions, which mean
    nothing in the stored unit; a level ramp is "lin").
"lin" means linear in displayed dB: a ramp between two levels is written as points at least every beat and
every dB (no closer than 1/64 beat), so the level moves linearly in dB whatever Live does between two points;
"-inf dB" counts as -70 dB there. A step is two events at one time, as for any lane. A ramp steeper than 64 dB per
beat cannot keep 1 dB steps 1/64 beat apart: it is written with bigger steps and a "note" line says so. A segment
shorter than 1/64 beat, or a gap that short between two segments (song.py makes neither), is written as it is, so
events around it can be closer than 1/64 beat (a ramp in such a segment is its two ends, with a "note" line when it
moves more than 1 dB).

FREQUENCY lanes (HZ_TAGS: Drift "LP Freq", Wavetable "Flt 1 Freq") are the other exception. The set stores these
cutoffs in Hz (the producer's v03a: Drift Filter_Frequency 599.512024 in [19.9999981, 19999.9961], Wavetable
Voice_Filter1_Frequency in [19.9999981, 20479.998]) while Live's object model gives 0-1, so no stored value can
match Live's (match_param: "0 parameters match"). When the parameter's stored range is its range in Hz (HZ_TAGS),
the values come from what Live DISPLAYED, as for a MIXER lane: `shown` and `current_shown`, "600 Hz" or
"3.00 kHz", clamped to the stored range; `current`, `min`, `max`, `a`, `b`, `interp` and `via` are not used. The
lane is refused when the file's Manual is more than 1 % away from current_shown, when a displayed value is missing,
not in Hz or kHz, or outside the stored range, and when a ramp's lane has a curve other than "log". A "log" ramp is
geometric in Hz (even in octaves), with points at least every beat and every semitone (no closer than 1/64 beat; a
steeper ramp, and a segment or a gap shorter than 1/64 beat, are written as for a level lane, in semitones).
A parameter of HZ_TAGS stored on Live's own scale goes the usual way below, as before; stored in another range in
Hz, it is refused (check the set, then HZ_TAGS).

Envelope format as Live writes it: first event at Time -63072000, FloatEvent in stored units, a sudden change
as two events at the same time. Standard library only.
"""
import gzip
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

PRE = -63072000
PROJECT = Path.home() / "Music/Les Rois du Monde - Rave Edit Project"

# A mixer level in the set is a linear gain. Its range as Live's own sets store it (the producer's v03a set saved
# by Live 12.4.16: every send 0.0003162277571-1 and every track, return and main volume 0.0003162277571-1.99526238;
# tools/als.py VOL_MIN, VOL_MAX).
GAIN_RANGE = {"send": (0.0003162277571, 1.0), "volume": (0.0003162277571, 1.99526238)}
DB_STEP, BEAT_STEP, MIN_GAP = 1.0, 1.0, 1.0 / 64     # a level ramp: a point every dB and every beat at least
ST_STEP = 1.0                                        # a frequency ramp: a point every semitone (and beat) at least
LEVEL = re.compile(r"([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s*dB", re.I)
NO_LEVEL = re.compile(r"-\s*inf\s*dB", re.I)
FREQ = re.compile(r"(\d+(?:\.\d*)?|\.\d+)\s*(k?)Hz", re.I)
# A filter cutoff the set stores in Hz while Live's object model reports it on 0-1: (device XML tag, parameter name
# in Live) -> (path of the parameter element in the device, its MidiControllerRange in Hz). Read in the producer's
# v03a set saved by Live 12.4.16 (Live displays the same ranges: "20.0 Hz .. 20.0 kHz", "20.0 Hz .. 20.5 kHz");
# tools/live/rois_automation.py wrote these two paths in Hz too.
HZ_TAGS = {("Drift", "LP Freq"): ("Filter_Frequency", (19.9999981, 19999.9961)),
           ("InstrumentVector", "Flt 1 Freq"): ("Voice_Filter1_Frequency", (19.9999981, 20479.998))}
HZ_TOL = 0.01          # the file's Manual against current_shown (Live shows 3 digits: at worst 0.5 % off)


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
    """Return track name (without letter prefix) -> index of its send; None for a name two returns share
    (resolve_plan.py takes the first one in Live, so which send is meant cannot be told)."""
    names = []
    for tr in ls.find("Tracks"):
        if tr.tag == "ReturnTrack":
            n = tr.find("Name/EffectiveName").get("Value")
            names.append(n[2:] if len(n) > 2 and n[1] == "-" else n)
    return {n: i if names.count(n) == 1 else None for i, n in enumerate(names)}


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


def hz_param(dev, name):
    """(element, None) of a parameter of HZ_TAGS that the set stores in Hz (its stored range is the one in HZ_TAGS);
    (None, None) when the lane goes the usual way (not in HZ_TAGS, or stored on another scale, such as Live's 0-1);
    (None, error) when it is stored in another range in Hz."""
    spec = HZ_TAGS.get((dev.tag, name))
    e = dev.find(spec[0]) if spec else None
    r = e.find("MidiControllerRange") if e is not None else None
    if r is None or e.find("AutomationTarget") is None or e.find("Manual") is None:
        return None, None
    lo, hi = float(r.find("Min").get("Value")), float(r.find("Max").get("Value"))
    if math.isclose(lo, spec[1][0], rel_tol=1e-6) and math.isclose(hi, spec[1][1], rel_tol=1e-6):
        return e, None
    if lo >= 1.0:
        return None, (f"{dev.tag}/{spec[0]} is stored in [{lo}, {hi}] Hz, not in the range HZ_TAGS gives it "
                      f"{list(spec[1])}: check the set, then HZ_TAGS")
    return None, None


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


def steep_note(s, beats, size, n, unit):
    """A line about a ramp of `size` units (dB or semitones) over `beats` that MIN_GAP allows only n steps."""
    r = (10.0 ** (size / 20.0) if unit == "dB" else 2.0 ** (size / 12.0)) ** (1.0 / n)   # ratio of one step
    k = (r - 1.0) / math.log(r)               # linear interpolation in the stored unit between two points: worst
    off = math.log(k) - (k - 1.0) / (r - 1.0) * math.log(r)   # distance from the line, in nepers, at u = (k-1)/(r-1)
    off *= 20.0 / math.log(10.0) if unit == "dB" else 12.0 / math.log(2.0)
    top = (DB_STEP if unit == "dB" else ST_STEP) / MIN_GAP
    return (f"the ramp at bars {s['from_bar']}-{s['to_bar']} ({size:.1f} {unit} in {beats:g} beat) is steeper than "
            f"{top:g} {unit} per beat: {n} step{'s' if n > 1 else ''} of {size / n:.2f} {unit}, {beats / n:.4g} beat "
            f"apart; between two points, a line in the stored unit leaves the curve by up to {off:.2f} {unit}")


def points(segments, level=False, hz=False, notes=None):
    """Segments [{from_bar, to_bar, a, b, interp, via}] (bars from 1, to_bar exclusive) -> (pre, [(beat, value)]).
    level=True: a and b are mixer levels (linear gains); a ramp moves linearly in dB, with a point at least every
    BEAT_STEP beat and every DB_STEP dB. hz=True: a and b are frequencies in Hz; a ramp is geometric (even in
    octaves), with a point at least every BEAT_STEP beat and every ST_STEP semitone. In both cases interp is not read,
    and the points of a ramp at least MIN_GAP beat long are never closer than MIN_GAP beat: a ramp too steep for that
    gets bigger steps, and a line about it goes into `notes` (a list) when one is given. A segment shorter than
    MIN_GAP, or a gap that short between two segments (song.py makes neither), is written as it is, so events around
    it can be closer than MIN_GAP (a ramp in such a segment is its two ends, with a note when it moves more than
    DB_STEP dB or ST_STEP semitone). No segments at all: refused (ValueError)."""
    if not segments:
        raise ValueError("no segments (a lane needs at least one, from bar 1)")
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
            if level or hz:
                size = abs(20.0 * math.log10(b / a)) / DB_STEP if level else abs(12.0 * math.log2(b / a)) / ST_STEP
                n = max(1, math.ceil((t1 - t0) / BEAT_STEP - 1e-9),
                        min(math.ceil(size - 1e-6), int((t1 - t0) / MIN_GAP)))
                pts += [(t0 + (t1 - t0) * i / n, a * (b / a) ** (i / n)) for i in range(1, n)] + [(t1, b)]
                if notes is not None and n < math.ceil(size - 1e-6):
                    notes.append(steep_note(s, t1 - t0, size * (DB_STEP if level else ST_STEP), n,
                                            "dB" if level else "semitones"))
            elif kind == "geo" and a > 0 and b > 0:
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


# ------------------------------------------------------------------------------------------------ mixer levels
def level_db(text):
    """A level as Live displays a fader or a send ("-24.0 dB", "0.0 dB", "-inf dB") -> dB, None for -inf."""
    t = str(text).strip()
    if NO_LEVEL.fullmatch(t):
        return None
    m = LEVEL.fullmatch(t)
    if not m:
        raise ValueError(f"{text!r} is not a level in dB")
    return float(m.group(1))


def gain(db, lo, hi):
    """dB (None = -inf) -> linear gain as the set stores it, clamped to the stored range [lo, hi] (a level too high
    for a float, above about +6165 dB, is clamped like any level above the range)."""
    if db is None:
        return lo
    try:
        g = 10.0 ** (db / 20.0)
    except OverflowError:
        g = math.inf
    return min(max(g, lo), hi)


def db_text(g, lo):
    """Stored gain -> 'X dB', '-inf dB' at the range minimum lo."""
    return "-inf dB" if g <= lo * (1 + 1e-6) else f"{20.0 * math.log10(g):.2f} dB"


def mixer_points(lane, manual, lo, hi, notes=None):
    """(pre, [(beat, gain)]) of a MIXER lane, from the levels Live displayed, after checking the stored range
    and the stored value against them (see the module docstring). `notes`: see points()."""
    kind = "send" if lane["param"].startswith("send ") else "volume"
    rlo, rhi = GAIN_RANGE[kind]
    if not (math.isclose(lo, rlo, rel_tol=1e-6) and math.isclose(hi, rhi, rel_tol=1e-6)):
        raise ValueError(f"range in the file [{lo}, {hi}] is not the range of a {kind} in Live's sets [{rlo}, {rhi}]"
                         f" (a linear gain): another parameter or another scale")
    if "current_shown" not in lane:
        raise ValueError("no current_shown: a MIXER lane takes the levels Live displayed (resolve_plan.py)")

    def db_of(g):                       # the minimum counts as -inf, i.e. as the minimum's own -70 dB
        return 20.0 * math.log10(max(g, lo))
    try:
        want = gain(level_db(lane["current_shown"]), lo, hi)
    except ValueError as ex:
        raise ValueError(f"current_shown: {ex}") from None
    if abs(db_of(manual) - db_of(want)) > 0.1:
        raise ValueError(f"value in the file {manual} ({db_text(manual, lo)}) differs from Live's "
                         f"{lane['current_shown']!r} by more than 0.1 dB: wrong path?")
    segs = []
    for s in lane["segments"]:
        where = f"segment {s.get('from_bar')}-{s.get('to_bar')}"
        if segs and s["from_bar"] < segs[-1]["to_bar"]:
            raise ValueError(f"{where} starts before the previous segment ends (bar {segs[-1]['to_bar']})")
        if s.get("interp", "lin") != "lin":
            raise ValueError(f"{where}: interp {s['interp']!r} is refused on a MIXER lane (resolve_plan.py works it "
                             f"out on Live's fader positions, which the set does not store); a level ramp is 'lin', "
                             f"linear in dB")
        shown = s.get("shown")
        if not isinstance(shown, (list, tuple)) or len(shown) != 2:
            raise ValueError(f"{where}: no displayed levels ('shown': [a, b]) from resolve_plan.py")
        try:
            a, b = (gain(level_db(x), lo, hi) for x in shown)
        except ValueError as ex:
            raise ValueError(f"{where}: {ex}") from None
        segs.append(dict(s, a=a, b=b))
    return points(segs, level=True, notes=notes)


# ------------------------------------------------------------------------------------------------ frequencies
def freq(text, lo, hi):
    """A frequency as Live displays it ("600 Hz", "3.00 kHz") -> Hz, clamped to the stored range [lo, hi]; refused
    when it is not in Hz or kHz, or more than HZ_TOL outside the range (Live shows only values inside it)."""
    m = FREQ.fullmatch(str(text).strip())
    if not m:
        raise ValueError(f"{text!r} is not a frequency in Hz or kHz")
    f = float(m.group(1)) * (1000.0 if m.group(2) else 1.0)
    if not lo / (1.0 + HZ_TOL) <= f <= hi * (1.0 + HZ_TOL):
        raise ValueError(f"{text!r} is outside the stored range [{lo}, {hi}] Hz")
    return min(max(f, lo), hi)


def hz_points(lane, manual, lo, hi, notes=None):
    """(pre, [(beat, Hz)]) of a lane on a frequency the set stores in Hz (HZ_TAGS), from the values Live displayed,
    after checking the stored value against current_shown (see the module docstring). `notes`: see points()."""
    if "current_shown" not in lane:
        raise ValueError("no current_shown: a frequency stored in Hz takes the values Live displayed "
                         "(resolve_plan.py)")
    try:
        want = freq(lane["current_shown"], lo, hi)
    except ValueError as ex:
        raise ValueError(f"current_shown: {ex}") from None
    if not manual > 0 or abs(math.log(manual / want)) > math.log(1.0 + HZ_TOL):
        raise ValueError(f"value in the file {manual} Hz differs from Live's {lane['current_shown']!r} by more than "
                         f"{HZ_TOL:.0%}: wrong path, or the set changed in Live since it was saved?")
    segs = []
    for s in lane["segments"]:
        where = f"segment {s.get('from_bar')}-{s.get('to_bar')}"
        if segs and s["from_bar"] < segs[-1]["to_bar"]:
            raise ValueError(f"{where} starts before the previous segment ends (bar {segs[-1]['to_bar']})")
        shown = s.get("shown")
        if not isinstance(shown, (list, tuple)) or len(shown) != 2:
            raise ValueError(f"{where}: no displayed values ('shown': [a, b]) from resolve_plan.py")
        try:
            a, b = (freq(x, lo, hi) for x in shown)
        except ValueError as ex:
            raise ValueError(f"{where}: {ex}") from None
        if a != b and lane.get("curve") != "log":
            raise ValueError(f"{where}: a ramp on a frequency stored in Hz is written even in octaves, so the lane's "
                             f"curve must be 'log', not {lane.get('curve')!r}")
        segs.append(dict(s, a=a, b=b))
    return points(segs, hz=True, notes=notes)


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
    if not plan_path:
        sys.exit("--plan RESOLVED.json is needed (made by resolve_plan.py, which also adds the default pump lanes)")
    lanes = json.load(open(plan_path, encoding="utf-8"))["lanes"]
    seen = set()
    for lane in lanes:
        key = (lane["track"], lane["device"], lane["param"])
        if key in seen:
            sys.exit(f"two lanes for {key}")
        seen.add(key)
    sends = return_ids(ls)
    errors, n = [], 0
    for lane in lanes:
        label = f"{lane['track']} / {lane['device']} / {lane['param']}"
        try:
            tr = T[lane["track"]]
            mixer, hz = lane["device"] == "MIXER", False
            if mixer:
                mx = tr.find("DeviceChain/Mixer")
                if lane["param"].startswith("send "):
                    if lane["param"][5:] not in sends:
                        raise ValueError(f"no return track {lane['param'][5:]!r} in the set (returns: {list(sends)})")
                    if sends[lane["param"][5:]] is None:
                        raise ValueError(f"two return tracks are named {lane['param'][5:]!r} in the set: which send "
                                         f"is meant cannot be told")
                    e = mx.find(f"Sends/TrackSendHolder[@Id='{sends[lane['param'][5:]]}']/Send")
                elif lane["param"] in MIXER_TAGS:
                    e = mx.find(MIXER_TAGS[lane["param"]])
                else:
                    raise ValueError(f"unknown mixer parameter {lane['param']!r}: 'volume' or 'send <RETURN>'")
            else:
                dev = find_device(tr, lane["device"])
                e, why = hz_param(dev, lane["param"])
                if why:
                    raise ValueError(why)
                hz = e is not None
                if hz:
                    print(f"     {label}: stored in Hz -> {dev.tag}/{HZ_TAGS[dev.tag, lane['param']][0]}")
                else:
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
            if "current" in lane and not mixer and not hz:   # MIXER, Hz: another unit in the set than in Live
                tol = 1e-3 * max(1.0, abs(hi - lo))
                if abs(lo - lane["min"]) > tol or abs(hi - lane["max"]) > tol:
                    raise ValueError(f"range in the file [{lo}, {hi}] differs from Live's [{lane['min']}, {lane['max']}]")
                if abs(manual - lane["current"]) > 10 * tol:
                    raise ValueError(f"value in the file {manual} differs from Live's {lane['current']}: wrong path?")
            notes = []
            pre, pts = (mixer_points(lane, manual, lo, hi, notes) if mixer else
                        hz_points(lane, manual, lo, hi, notes) if hz else points(lane["segments"]))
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
            vmin, vmax = min(v for _, v in pts), max(v for _, v in pts)
            span = f"{vmin:.6g}..{vmax:.6g}" if hz else f"{vmin:.4g}..{vmax:.4g}"   # Hz: "14900", not "1.49e+04"
            print(f"auto {label:52s} target {pointee:>6s} {len(pts) + 1:3d} points  {span}"
                  + (f"  (gain: {db_text(vmin, lo)} .. {db_text(vmax, lo)})" if mixer else "  (Hz)" if hz else ""))
            for x in notes:
                print(f"     note {label}: {x}")
        except (ValueError, KeyError, OverflowError) as ex:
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
