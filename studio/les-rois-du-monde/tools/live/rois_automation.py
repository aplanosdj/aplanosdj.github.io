#!/usr/bin/env python3
"""Write the arrangement automation of GUIDE section 6 (plus the RISER sweeps of section 4 and the
Mono voice of the two Drift basses) into a COPY of the saved Live set. The source is never modified.

    python3 rois_automation.py SRC.als DST.als            # writes DST (refuses to overwrite)
    python3 rois_automation.py SRC.als --dry-run          # resolves every target, prints the plan

Format follows what Live itself writes (checked on Ableton's demo sets): one AutomationEnvelope per
parameter in the owning track's AutomationEnvelopes/Envelopes (rack-chain parameters included), a
first event at Time -63072000 for the value before the song, FloatEvent in the parameter's own units
(Hz, linear gain, semitones), BoolEvent for switches, EnumEvent for list parameters, and a sudden
change written as two events at the same time.
"""
import gzip
import math
import os
import sys
import xml.etree.ElementTree as ET

PRE = -63072000          # Live's time for "before the song"
CUT = 0.0003162277571    # minimum of a send / track volume, displayed as -inf dB


def B(bar, beat=1.0):
    """Arrangement time in beats of bar.beat (4/4, bar 1 beat 1 = 0)."""
    return (bar - 1) * 4.0 + (beat - 1.0)


def db(x):
    return 10.0 ** (x / 20.0)


def pct(p):
    """'Cutoff %' of GUIDE section 6: log scale, 0 % = 200 Hz, 50 % = 1.26 kHz, 100 % = 8 kHz."""
    return 200.0 * 40.0 ** p


class Lane:
    """Breakpoints of one parameter. step() = sudden change, ramp() = linear move from the last point."""

    def __init__(self, pre):
        self.pre = pre
        self.pts = [(0.0, pre)]

    @property
    def last(self):
        return self.pts[-1][1]

    def hold(self, t):
        if self.pts[-1][0] != t:
            self.pts.append((t, self.last))
        return self

    def step(self, t, v):
        """Vertical jump: two events at the same time, as Live writes it (never three)."""
        if self.pts[-1][0] != t:
            self.pts.append((t, self.last))
        self.pts.append((t, v))
        return self

    def ramp(self, t, v):
        self.pts.append((t, v))
        return self

    def ramp_log(self, t, v, per_beat=1):
        """Frequency sweep on a log curve: one point per beat (or finer), so the sweep is
        logarithmic whatever interpolation Live uses between two points."""
        t0, v0 = self.pts[-1]
        n = max(1, int(math.ceil((t - t0) * per_beat)))
        for i in range(1, n + 1):
            self.pts.append((t0 + (t - t0) * i / n, v0 * (v / v0) ** (i / n)))
        return self


# ---------------------------------------------------------------- targets
def tracks(ls):
    out = {}
    for tr in list(ls.find("Tracks")):
        out[tr.find("Name/EffectiveName").get("Value")] = tr
    return out


def device(tr, idx, tag):
    devs = list(tr.find("DeviceChain/DeviceChain/Devices"))
    dev = devs[idx]
    if dev.tag != tag:
        raise ValueError(f"device {idx} is {dev.tag}, expected {tag}")
    return dev


def resolve(tr, where):
    kind = where[0]
    if kind == "volume":
        return tr.find("DeviceChain/Mixer/Volume")
    if kind == "send":
        return tr.find(f"DeviceChain/Mixer/Sends/TrackSendHolder[@Id='{where[1]}']/Send")
    if kind == "param":
        _, idx, tag, path = where
        return device(tr, idx, tag).find(path)
    if kind == "drumpad":
        _, idx, note, tag = where
        rack = device(tr, idx, "DrumGroupDevice")
        receiving = 128 - note          # Live stores a pad's MIDI note n as ReceivingNote 128 - n
        hits = []
        for br in rack.find("Branches"):
            rn = br.find("BranchInfo/ReceivingNote")
            if rn is not None and int(rn.get("Value")) == receiving:
                hits += list(br.iter(tag))
        if len(hits) != 1:
            raise ValueError(f"pad {note}: {len(hits)} '{tag}' found")
        return hits[0]
    raise ValueError(kind)


def fmt(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    return f"{v:.10g}"


# ---------------------------------------------------------------- plan
def build_plan(T):
    """Return [(track, where, lane, event_type, label)] and [(track, where_static, new_value, label)]."""
    auto, static = [], []

    def cur(track, where):
        e = resolve(T[track], where)
        return float(e.find("Manual").get("Value"))

    # KICK -> C RUMBLE: only on the Eb pedal (GUIDE 5 and 6). Changes a 32nd before the downbeat,
    # where the short kick is silent.
    rumble = Lane(CUT)
    for bar, v in [(9, db(-6)), (63, CUT), (81, db(-6)), (95, CUT), (113, db(-3)), (143, CUT),
                   (225, db(-6)), (241, CUT)]:
        rumble.step(B(bar) - 0.125, v)
    auto.append(("KICK", ("send", 2), rumble, "FloatEvent", "envoi C (rumble) selon la pedale Eb"))

    # HATS: high-pass 600 Hz opening over 9-16, down to the set's own 300 Hz.
    hp = cur("HATS", ("param", 1, "Eq8", "Bands.0/ParameterA/Freq"))
    auto.append(("HATS", ("param", 1, "Eq8", "Bands.0/ParameterA/Freq"),
                 Lane(600.0).hold(B(9)).ramp_log(B(17), hp), "FloatEvent", "EQ HP 600 Hz -> %.0f Hz (9-16)" % hp))

    # PAD: fade-in 33-41 (dB-linear, one point per bar), then the set's level.
    vol = cur("PAD", ("volume",))
    fade = Lane(CUT).hold(B(33)).ramp(B(33) + 0.5, db(-48))
    top = 20 * math.log10(vol)
    for k in range(1, 9):
        fade.ramp(B(33) + 4 * k, db(-48 + (top + 48) * k / 8) if k < 8 else vol)
    auto.append(("PAD", ("volume",), fade, "FloatEvent", "fondu d'entree 33-41 jusqu'a %.1f dB" % top))

    # PAD: Auto Filter (LP 12) cutoff by section.
    pad = Lane(600.0).step(B(65), 800.0).ramp_log(B(73), 2000.0)
    for bar, hz in [(81, 1200.0), (97, 2000.0), (113, 900.0), (145, 4000.0), (161, 3000.0), (177, 6000.0),
                    (209, 4000.0), (225, 1500.0)]:
        pad.step(B(bar), hz)
    auto.append(("PAD", ("param", 2, "AutoFilter2", "Filter_Frequency"), pad, "FloatEvent", "cutoff par section"))

    # ACID: Auto Filter (LP 24) cutoff, percentages of GUIDE 6 on the pct() scale.
    acid = Lane(pct(.15)).hold(B(41)).ramp_log(B(65), pct(.40))
    acid.step(B(105) - 1, pct(.20))                           # teaser 105-112 (silent before)
    acid.step(B(113), pct(.30)).ramp_log(B(141), pct(.70))    # Fire
    acid.ramp_log(B(145), pct(.10))                           # closing 141-144
    acid.step(B(185) - 1, pct(.25)).ramp_log(B(209), pct(.60))
    acid.hold(B(225)).ramp_log(B(233), pct(0.0))              # Outro: down to 0 %, then no more acid
    auto.append(("ACID", ("param", 2, "AutoFilter2", "Filter_Frequency"), acid, "FloatEvent",
                 "cutoff 15 %->40 %, 20 %, 30 %->70 %->10 %, 25 %->60 %, ->0 %"))

    # LEAD: Wavetable filter 1. Closed teaser 109-112, then 50 % -> 100 % over 177-192, held to 208.
    lf = cur("LEAD", ("param", 0, "InstrumentVector", "Voice_Filter1_Frequency"))
    lead = Lane(lf).step(B(109) - 1, 900.0).step(B(120), lf)
    lead.step(B(177), pct(.5)).ramp_log(B(193), pct(1.0)).step(B(212), lf)
    auto.append(("LEAD", ("param", 0, "InstrumentVector", "Voice_Filter1_Frequency"), lead, "FloatEvent",
                 "LP 900 Hz (109-112), 50 %->100 % (177-192)"))

    # VOX FX: band-pass opening progressively over its region 64.4-72.4 (Dry/Wet 100 % -> 0 %).
    vfx = Lane(1.0).hold(B(65) - 1).ramp(B(72, 4), 0.0).step(B(81), 1.0)
    auto.append(("VOX FX", ("param", 0, "AutoFilter2", "DryWet"), vfx, "FloatEvent", "passe-bande qui s'ouvre (65-72)"))

    # VOX REF: delay throw on the held Bb of bar 113 (region ends 113.4). Wet 100 % from 113.2 while
    # the note is held and its first 3/16 echo arrives (113.4.75), back to 0 % before 114.1.
    thr = Lane(0.0).hold(B(113)).ramp(B(113, 2), 1.0).hold(B(113, 4.75)).ramp(B(114) - 0.05, 0.0)
    auto.append(("VOX REF", ("param", 3, "Delay", "DryWet"), thr, "FloatEvent", "throw de delay mesure 113"))

    # Fire closing 141-144 on the drum tracks (no DRUMS group in the set; the kick stays open).
    # Each filter reopens when its part is silent: PERC at 145 (rim at 145.1.5), the others at 147,
    # so no ride or clap tail comes back at full bandwidth on the Clairiere downbeat.
    reopen = {"HATS": B(147), "RIDE": B(147), "PERC": B(145)}
    for name in ("HATS", "RIDE", "PERC"):
        base = ("param", 1, "Eq8")
        f8 = cur(name, base + ("Bands.7/ParameterA/Freq",))
        auto.append((name, base + ("Bands.7/ParameterA/IsOn",),
                     Lane(False).step(B(141), True).step(reopen[name], False), "BoolEvent", "bande 8 active 141-144"))
        auto.append((name, base + ("Bands.7/ParameterA/Freq",),
                     Lane(f8).step(B(141), 20000.0).ramp_log(B(145), 300.0).step(reopen[name], f8), "FloatEvent",
                     "LP 20 kHz -> 300 Hz (141-144)"))
        static.append((name, base + ("Bands.7/ParameterA/Mode",), 7, "bande 8 en Low Pass 48dB"))

    # CLAP: same closing with its Auto Filter switched to low-pass, then the bridge (173-176):
    # high-pass 200 Hz -> 1.5 kHz and the D#1 pad transposed 0 -> +7 st, both reached on the last
    # roll hit (176.3.75), held through the silent beat, reset at 177.1 (next clap at 177.2).
    cf = cur("CLAP", ("param", 1, "AutoFilter2", "Filter_Frequency"))
    last = B(176, 3.75)
    auto.append(("CLAP", ("param", 1, "AutoFilter2", "Filter_Type"),
                 Lane(1).step(B(141), 0).step(B(147), 1), "EnumEvent", "Low-pass pendant 141-146"))
    clap = Lane(cf).step(B(141), 19999.0).ramp_log(B(145), 300.0).step(B(147), cf)
    clap.hold(B(173)).ramp_log(last, 1500.0).step(B(177), cf)
    auto.append(("CLAP", ("param", 1, "AutoFilter2", "Filter_Frequency"), clap, "FloatEvent",
                 "LP 20 kHz -> 300 Hz (141-144), HP 200 Hz -> 1,5 kHz (173-176)"))
    auto.append(("CLAP", ("drumpad", 0, 39, "TransposeKey"),
                 Lane(0.0).hold(B(173)).ramp(last, 7.0).step(B(177), 0.0), "FloatEvent",
                 "pad D#1 transpose 0 -> +7 st (173-176)"))

    # RISER (GUIDE 4): cutoff 200 Hz -> 12 kHz on each rise, 12 kHz -> 200 Hz on the 141-143 fall,
    # with a parallel high-pass rising from the set's own value and the stereo width 0 -> 150 %.
    # After each note-off the high-pass stays at 1.5 kHz above the 200 Hz low-pass, so the 2 s
    # release tail is muted (beat 176.4 must stay silent); it reopens at the next note.
    hp0 = cur("RISER", ("param", 1, "AutoFilter2", "Filter_Frequency"))
    rises = [(B(61), B(65)), (B(109), B(113)), (B(169), B(176, 4)), (B(205), B(209))]
    fall = (B(141), B(144))
    cut, hpf, wid = Lane(200.0), Lane(hp0), Lane(0.0)

    def rise(s, e):
        cut.hold(s).ramp_log(e, 12000.0).step(e, 200.0)
        hpf.step(s, hp0).ramp_log(e, 1500.0)
        wid.step(s, 0.0).ramp(e, 1.5)

    for s, e in rises[:2]:
        rise(s, e)
    cut.step(fall[0], 12000.0).ramp_log(fall[1], 200.0)
    hpf.hold(fall[0]).ramp_log(fall[1], hp0).step(fall[1], 1500.0)
    wid.step(fall[0], 1.5).ramp(fall[1], 0.0)
    for s, e in rises[2:]:
        rise(s, e)
    auto.append(("RISER", ("param", 0, "Drift", "Filter_Frequency"), cut, "FloatEvent", "cutoff des montees / descente"))
    auto.append(("RISER", ("param", 1, "AutoFilter2", "Filter_Frequency"), hpf, "FloatEvent", "HP en parallele"))
    auto.append(("RISER", ("param", 2, "StereoGain", "StereoWidth"), wid, "FloatEvent", "largeur 0 -> 150 %"))

    # Drift voices (GUIDE 4): Mono on the two basses (1, as in Live's mono factory presets); Stereo
    # on the RISER (2, as in the factory pads), otherwise its noise is mono and the width does nothing.
    for name in ("ACID", "ROLL BASS"):
        static.append((name, ("param", 0, "Drift", "Global_VoiceMode"), 1, "voix Mono"))
    static.append(("RISER", ("param", 0, "Drift", "Global_VoiceMode"), 2, "voix Stereo"))
    return auto, static


# ---------------------------------------------------------------- write
def envelope_xml(env_id, pointee, lane, etype):
    ev = [f'<{etype} Id="0" Time="{PRE}" Value="{fmt(lane.pre)}" />']
    for i, (t, v) in enumerate(lane.pts, start=1):
        ev.append(f'<{etype} Id="{i}" Time="{fmt(float(t))}" Value="{fmt(v)}" />')
    return ET.fromstring(
        f'<AutomationEnvelope Id="{env_id}"><EnvelopeTarget><PointeeId Value="{pointee}" /></EnvelopeTarget>'
        f'<Automation><Events>{"".join(ev)}</Events><AutomationTransformViewState>'
        f'<IsTransformPending Value="false" /><TimeAndValueTransforms /></AutomationTransformViewState>'
        f'</Automation></AutomationEnvelope>')


def check_lane(name, label, e, lane, etype):
    times = [t for t, _ in lane.pts]
    if any(b < a for a, b in zip(times, times[1:])):
        raise ValueError(f"{name} {label}: times go backwards")
    if any(a == b == c for a, b, c in zip(times, times[1:], times[2:])):
        raise ValueError(f"{name} {label}: three events at one time")
    if times[-1] > B(257):
        raise ValueError(f"{name} {label}: point after the end of the song")
    man = e.find("Manual").get("Value")
    if etype == "BoolEvent":
        if man not in ("true", "false") or not all(isinstance(v, bool) for _, v in lane.pts):
            raise ValueError(f"{name} {label}: not a switch")
        return
    rng = e.find("MidiControllerRange")
    lo, hi = float(rng.find("Min").get("Value")), float(rng.find("Max").get("Value"))
    for _, v in [(None, lane.pre)] + lane.pts:
        if not (lo - 1e-9 <= float(v) <= hi + 1e-9):
            raise ValueError(f"{name} {label}: {v} outside [{lo}, {hi}]")
        if etype == "EnumEvent" and not isinstance(v, int):
            raise ValueError(f"{name} {label}: enum value {v} is not an integer")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry-run" in sys.argv
    src = args[0]
    dst = None if dry else args[1]
    if dst is not None and (os.path.abspath(dst) == os.path.abspath(src) or os.path.exists(dst)):
        sys.exit(f"refuse to write {dst}: same as the source or already exists")

    root = ET.fromstring(gzip.open(src).read())
    ls = root.find("LiveSet")
    T = tracks(ls)
    auto, static = build_plan(T)

    for name, where, lane, etype, label in auto:
        tr = T[name]
        e = resolve(tr, where)
        if e is None or e.find("AutomationTarget") is None:
            raise ValueError(f"{name} {where}: parameter not found")
        check_lane(name, label, e, lane, etype)
        pointee = e.find("AutomationTarget").get("Id")
        envs = tr.find("AutomationEnvelopes/Envelopes")
        if any(x.find("EnvelopeTarget/PointeeId").get("Value") == pointee for x in envs):
            raise ValueError(f"{name} {label}: this parameter already has automation")
        env_id = 1 + max([int(x.get("Id")) for x in envs] or [-1])
        envs.append(envelope_xml(env_id, pointee, lane, etype))
        print(f"auto   {name:9s} {e.tag:24s} target {pointee:>5s}  {len(lane.pts) + 1:2d} points  {label}")

    for name, where, value, label in static:
        e = resolve(T[name], where)
        holder = e.find("Manual") if e.find("Manual") is not None else e
        before = holder.get("Value")
        holder.set("Value", str(value))
        print(f"static {name:9s} {e.tag:24s} {before} -> {value}  {label}")

    if dry:
        print("dry run: nothing written")
        return
    data = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode").encode("utf-8")
    tmp = dst + ".tmp"
    with gzip.open(tmp, "wb") as f:
        f.write(data)
    ET.fromstring(gzip.open(tmp).read())      # re-read before publishing
    os.replace(tmp, dst)
    print(f"ecrit : {dst} ({os.path.getsize(dst)} octets)")


if __name__ == "__main__":
    main()
