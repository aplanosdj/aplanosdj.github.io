#!/usr/bin/env python3
"""Build the final set of "Les Rois du Monde (aplanos Rituel Edit)" from the automated set.

Adds what the guide leaves to be done by hand, in a COPY of the set (the source is never modified):
  - GUIDE 5: groups DRUMS (CLAP HATS RIDE PERC CRASH), MUSIC (BELL ACID PAD ARP LEAD) and VOX
    (VOX REF, VOX COUP, VOX FX, CHANT CHOP and the CHOPS audio track); Glue Compressor on DRUMS and
    MUSIC; on MUSIC a Compressor fed by the VOX group through a 1-4 kHz band-pass sidechain EQ;
  - GUIDE 5, option "Memory": on MUSIC an Audio Effect Rack whose single macro drives Redux, Erosion,
    an Auto Filter low-pass and a slow Chorus-Ensemble, automated high in Intro/Smoke, down to 0 at
    bar 177, back up through Embers and the Outro;
  - GUIDE 4: a little Redux on the closed hat of HATS from Fire (bar 113), in the closed hat pad of
    the Drum Rack so the open hat is left alone;
  - GUIDE 7: REF ORIGINAL switched off (CHORD MAP already is).

    python3 rois_finalize.py SRC.als DST.als        # writes DST (refuses to overwrite)
    python3 rois_finalize.py SRC.als --dry-run      # builds everything, checks it, writes nothing

Group tracks come from the "Podcast & Radio" template that ships with Live 12 (same file version);
Redux and Erosion from Live's factory presets; the other devices are copies of devices already in
the set. Macro mappings are written the way Live writes them in its racks: a KeyMidi on the mapped
parameter, channel 16, controller number = macro index, MidiControllerRange = value at macro 0 and
at macro 127.
"""
import copy
import gzip
import os
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rois_automation import B, CUT, Lane, envelope_xml, fmt  # noqa: E402

LIB = "/Applications/Ableton Live 12 Suite.app/Contents/App-Resources/Core Library"
GROUP_TEMPLATE = LIB + "/Templates/Podcast & Radio.als"
REDUX_PRESET = LIB + "/Devices/Audio Effects/Redux/Some Dust.adv"
EROSION_PRESET = LIB + "/Devices/Audio Effects/Erosion/Dusty Mids.adv"

# name, track Id, colour, members in order
GROUPS = [
    ("DRUMS", 40, 12, ["CLAP", "HATS", "RIDE", "PERC", "CRASH"]),
    ("MUSIC", 41, 24, ["BELL", "ACID", "PAD", "ARP", "LEAD"]),
    ("VOX", 42, 27, ["VOX REF", "VOX COUP", "VOX FX", "CHANT CHOP", "CHOPS"]),
]
ORDER = ["KICK", "DRUMS", "ROLL BASS", "MUSIC", "RISER", "IMPACT", "VOX", "CHORD MAP", "REF ORIGINAL"]
MEMORY_HIGH = 101.6   # macro value (0-127) of the worn sound: 80 %
SET_VERSION = "12.0_12402"
CLOSED_HAT_NOTE = 42  # F#1: the closed hat pad of the HATS Drum Rack (ReceivingNote = 128 - note)


def db(x):
    return 10.0 ** (x / 20.0)


def is_pointee(tag):
    return (tag in ("AutomationTarget", "ModulationTarget", "Pointee") or tag.endswith("ModulationTarget")
            or tag.startswith("ControllerTargets."))


class Ids:
    """Fresh ids in Live's global pointee namespace (AutomationTarget, ModulationTarget, ...)."""

    def __init__(self, root):
        self.ls = root.find("LiveSet")
        used = [int(e.get("Id")) for e in root.iter() if "Id" in e.attrib and is_pointee(e.tag)]
        self.next = max(int(self.ls.find("NextPointeeId").get("Value")), max(used) + 1)

    def renumber(self, el):
        for e in el.iter():
            if "Id" in e.attrib and is_pointee(e.tag):
                e.set("Id", str(self.next))
                self.next += 1

    def commit(self):
        self.ls.find("NextPointeeId").set("Value", str(self.next))


def par(dev, tag):
    e = dev.find(tag)
    if e is None or e.find("Manual") is None:
        raise ValueError(f"{dev.tag}: no parameter {tag}")
    return e


def setp(dev, tag, v):
    e = par(dev, tag)
    rng = e.find("MidiControllerRange")
    if rng is not None and not isinstance(v, bool):
        lo, hi = sorted(float(rng.find(k).get("Value")) for k in ("Min", "Max"))
        if not lo - 1e-6 <= float(v) <= hi + 1e-6:
            raise ValueError(f"{dev.tag}.{tag} = {v} outside [{lo}, {hi}]")
    e.find("Manual").set("Value", fmt(v))


def macro_mappings(el):
    return [k for k in el.iter("KeyMidi") if k.find("Channel").get("Value") == "16"]


def clean_copy(dev):
    """Deep copy of a device template with its MIDI mappings removed. A template mapped to a macro
    is refused: its MidiControllerRange would hold the mapping range, not the parameter's range."""
    d = copy.deepcopy(dev)
    if macro_mappings(d):
        raise ValueError(f"{dev.tag}: template is mapped to a macro")
    for e in d.iter():
        for k in e.findall("KeyMidi"):
            e.remove(k)
    return d


def map_macro(dev, tag, macro, at0, at127):
    """Map a continuous parameter to macro `macro` of the enclosing rack, as Live stores it."""
    p = par(dev, tag)
    rng = p.find("MidiControllerRange")
    if rng is None or p.find("KeyMidi") is not None:
        raise ValueError(f"{dev.tag}.{tag}: cannot be mapped")
    lo, hi = sorted(float(rng.find(k).get("Value")) for k in ("Min", "Max"))
    for v in (at0, at127):
        if not lo - 1e-6 <= v <= hi + 1e-6:
            raise ValueError(f"{dev.tag}.{tag}: {v} outside [{lo}, {hi}]")
    km = ET.fromstring(
        '<KeyMidi><PersistentKeyString Value="" /><IsNote Value="false" /><Channel Value="16" />'
        f'<NoteOrController Value="{macro}" /><LowerRangeNote Value="-1" /><UpperRangeNote Value="-1" />'
        '<ControllerMapMode Value="0" /></KeyMidi>')
    p.insert(list(p).index(p.find("LomId")) + 1, km)
    rng.find("Min").set("Value", fmt(at0))
    rng.find("Max").set("Value", fmt(at127))
    p.find("Manual").set("Value", fmt(at0))


def put_devices(devs_el, devices):
    for d in list(devs_el):
        devs_el.remove(d)
    for i, d in enumerate(devices):
        d.set("Id", str(i))
        devs_el.append(d)


def tracks_by_name(ls):
    out = {}
    for tr in ls.find("Tracks"):
        name = tr.find("Name/EffectiveName").get("Value")
        if name in out:
            raise ValueError(f"two tracks named {name}")
        out[name] = tr
    return out


def preset_device(path, tag):
    root = ET.fromstring(gzip.open(path).read())
    dev = root[0]
    if dev.tag != tag:
        raise ValueError(f"{path}: {dev.tag}, expected {tag}")
    if root.get("MinorVersion") != SET_VERSION:
        raise ValueError(f"{path}: file version {root.get('MinorVersion')}, expected {SET_VERSION}")
    d = clean_copy(dev)
    d.find("Annotation").set("Value", "")
    return d


# ---------------------------------------------------------------- devices
def glue(T, threshold, attack_idx, ratio_idx, release_idx, makeup, soft_clip):
    """Glue Compressor; Attack 0-6 = 0.01 0.1 0.3 1 3 10 30 ms, Ratio 0-2 = 2 4 10,
    Release 0-6 = 0.1 0.2 0.4 0.6 0.8 1.2 s, Auto."""
    g = clean_copy(T["__main__"].find("DeviceChain/DeviceChain/Devices/GlueCompressor"))
    setp(g, "Threshold", threshold)
    setp(g, "Attack", attack_idx)
    setp(g, "Ratio", ratio_idx)
    setp(g, "Release", release_idx)
    setp(g, "Makeup", makeup)
    setp(g, "Range", 70.0)
    setp(g, "DryWet", 1.0)
    setp(g, "PeakClipIn", soft_clip)
    return g


def ducker(T, vox_id):
    """Compressor on MUSIC, sidechain = VOX group (Post FX) through a band-pass at 2 kHz (Q 0.7,
    about 1-4 kHz). Threshold is a first guess, calibrated on the measurement pass."""
    c = clean_copy(T["ROLL BASS"].find("DeviceChain/DeviceChain/Devices/Compressor2"))
    setp(c, "Threshold", db(-26.0))
    setp(c, "Ratio", 3.0)
    setp(c, "Attack", 10.0)
    setp(c, "Release", 180.0)
    setp(c, "AutoReleaseControlOnOff", False)
    setp(c, "Gain", 0.0)
    setp(c, "DryWet", 1.0)
    setp(c, "Model", 1)          # RMS
    setp(c, "Knee", 6.0)
    setp(c, "LookAhead", 0)
    setp(c, "SideListen", False)
    setp(c, "SideChainEq_On", True)
    setp(c, "SideChainEq_Mode", 4)   # band pass (Auto Filter lists the same slot as "Band pass")
    setp(c, "SideChainEq_Freq", 2000.0)
    setp(c, "SideChainEq_Q", 0.7071067691)
    setp(c, "SideChainEq_Gain", 0.0)
    sc = c.find("SideChain")
    setp(sc, "OnOff", True)
    routes = [e for e in sc.iter() if e.find("Target") is not None
              and e.find("Target").get("Value", "").startswith("AudioIn/")]
    if len(routes) != 1:
        raise ValueError(f"Compressor sidechain: {len(routes)} input routings")
    r = routes[0]
    r.find("Target").set("Value", f"AudioIn/Track.{vox_id}/PostFxOut")
    r.find("UpperDisplayString").set("Value", "VOX")
    r.find("LowerDisplayString").set("Value", "Post FX")
    return c


def memory_rack(T):
    kick = T["KICK"]
    racks = list(kick.iter("AudioEffectGroupDevice"))
    if not racks:
        raise ValueError("no Audio Effect Rack template in KICK")
    rack = copy.deepcopy(racks[0])
    for e in rack.iter():
        for k in e.findall("KeyMidi"):
            e.remove(k)
    branches = rack.find("Branches")
    for b in list(branches)[1:]:
        branches.remove(b)
    br = branches[0]
    br.set("Id", "0")
    br.find("Name/EffectiveName").set("Value", "Memory")
    br.find("Name/UserName").set("Value", "Memory")
    mix = br.find("MixerDevice")
    setp(mix, "Volume", 1.0)
    setp(mix, "Panorama", 0.0)
    setp(mix, "Speaker", True)
    for s in list(mix.find("SendInfos")):
        mix.find("SendInfos").remove(s)
    rb = rack.find("ReturnBranches")
    for b in list(rb):
        rb.remove(b)
    rng = br.find("BranchSelectorRange")
    for k, v in (("Min", 0), ("Max", 127), ("CrossfadeMin", 0), ("CrossfadeMax", 127)):
        if rng is not None and rng.find(k) is not None:
            rng.find(k).set("Value", str(v))
    rack.find("UserName").set("Value", "Memory")
    rack.find("NumVisibleMacroControls").set("Value", "1")
    rack.find("AreMacroControlsVisible").set("Value", "true")
    rack.find("IsExpanded").set("Value", "true")
    for i in range(16):
        rack.find(f"MacroControls.{i}/Manual").set("Value", "0")
        rack.find(f"MacroDisplayNames.{i}").set("Value", "Memory" if i == 0 else f"Macro {i + 1}")
        rack.find(f"MacroDefaults.{i}").set("Value", "0")
        rack.find(f"MacroAnnotations.{i}").set("Value", "")
    snaps = rack.find("MacroVariations/MacroSnapshots")
    for s in list(snaps):
        snaps.remove(s)
    setp(rack, "ChainSelector", 0)

    redux = preset_device(REDUX_PRESET, "Redux2")
    for k, v in (("Jitter", 0.0), ("BitDepth", 16.0), ("QuantizerShape", 0.0), ("QuantizerDcShift", False),
                 ("EnablePreFilter", True), ("EnablePostFilter", False), ("PostFilterValue", 0.0),
                 ("SampleRate", 40000.0), ("DryWet", 0.0)):
        setp(redux, k, v)
    map_macro(redux, "DryWet", 0, 0.0, 0.5)
    map_macro(redux, "SampleRate", 0, 40000.0, 10000.0)
    map_macro(redux, "BitDepth", 0, 16.0, 9.0)

    erosion = preset_device(EROSION_PRESET, "Erosion2")
    setp(erosion, "Amount", 0.0)
    map_macro(erosion, "Amount", 0, 0.0, 0.35)

    lp = clean_copy(T["BELL"].find("DeviceChain/DeviceChain/Devices/AutoFilter2"))
    for k, v in (("Filter_Type", 0), ("Filter_Slope", 1), ("Filter_Circuit", 0), ("Filter_Resonance", 0.0),
                 ("Filter_Morph", 0.0), ("Filter_Drive", 0.0), ("Lfo_Amount", 0.0), ("Envelope_Amount", 0.0),
                 ("Output", 1.0), ("SoftClipOn", False), ("DryWet", 1.0), ("SideChainEq_On", False)):
        setp(lp, k, v)
    map_macro(lp, "Filter_Frequency", 0, 19999.0, 2800.0)

    chorus = clean_copy(T["PAD"].find("DeviceChain/DeviceChain/Devices/Chorus2"))
    for k, v in (("Mode", 1), ("Shaping", 0.0), ("Rate", 0.25), ("Amount", 0.5), ("Feedback", 0.0),
                 ("HighpassEnabled", True), ("HighpassFrequency", 180.0), ("Width", 1.0), ("Warmth", 0.2),
                 ("OutputGain", 1.0)):
        setp(chorus, k, v)
    map_macro(chorus, "DryWet", 0, 0.0, 0.45)

    # The Redux preset remembers another preset ("Dusty 2020") that Live would show as the device
    # title: name it explicitly. The others show their device name.
    for d, n in ((redux, "Redux"), (erosion, ""), (lp, ""), (chorus, "")):
        d.find("UserName").set("Value", n)
    put_devices(br.find("DeviceChain/AudioToAudioDeviceChain/Devices"), [redux, erosion, lp, chorus])
    return rack


def hats_redux():
    r = preset_device(REDUX_PRESET, "Redux2")
    for k, v in (("SampleRate", 18000.0), ("Jitter", 0.1), ("BitDepth", 10.0), ("QuantizerShape", 0.0),
                 ("QuantizerDcShift", False), ("EnablePreFilter", False), ("EnablePostFilter", False),
                 ("PostFilterValue", 0.0), ("DryWet", 0.0)):
        setp(r, k, v)
    r.find("UserName").set("Value", "Redux")
    return r


def closed_hat_chain(hats):
    """Devices list of the closed hat pad in the HATS Drum Rack, and the pad's name."""
    rack = hats.find("DeviceChain/DeviceChain/Devices/DrumGroupDevice")
    hits = [b for b in rack.find("Branches")
            if b.find("BranchInfo/ReceivingNote").get("Value") == str(128 - CLOSED_HAT_NOTE)]
    if len(hits) != 1:
        raise ValueError(f"HATS: {len(hits)} pads on note {CLOSED_HAT_NOTE}")
    name = hits[0].find("Name/EffectiveName").get("Value")
    if "closed" not in name.lower():
        raise ValueError(f"HATS: pad {CLOSED_HAT_NOTE} is '{name}'")
    return name, hits[0].find("DeviceChain/MidiToAudioDeviceChain/Devices")


# ---------------------------------------------------------------- groups
def make_group(tpl, T, main_out, name, tid, colour, devices, nscenes):
    g = copy.deepcopy(tpl)
    g.set("Id", str(tid))
    g.find("Name/EffectiveName").set("Value", name)
    g.find("Name/UserName").set("Value", name)
    g.find("Color").set("Value", str(colour))
    g.find("TrackGroupId").set("Value", "-1")
    g.find("TrackUnfolded").set("Value", "true")
    g.find("Freeze").set("Value", "false")
    envs = g.find("AutomationEnvelopes/Envelopes")
    for e in list(envs):
        envs.remove(e)
    slots = g.find("Slots")
    first = copy.deepcopy(slots[0])
    for s in list(slots):
        slots.remove(s)
    for i in range(nscenes):
        s = copy.deepcopy(first)
        s.set("Id", str(i))
        slots.append(s)
    mixer = g.find("DeviceChain/Mixer")
    sends = mixer.find("Sends")
    for s in list(sends):
        sends.remove(s)
    for holder in T["VOX REF"].find("DeviceChain/Mixer/Sends"):
        h = copy.deepcopy(holder)
        h.find("Send/Manual").set("Value", fmt(CUT))
        sends.append(h)
    setp(mixer, "Volume", 1.0)
    setp(mixer, "Pan", 0.0)
    setp(mixer, "Speaker", True)
    dc = g.find("DeviceChain")
    out = dc.find("AudioOutputRouting")
    dc.insert(list(dc).index(out), copy.deepcopy(main_out))
    dc.remove(out)
    put_devices(dc.find("DeviceChain/Devices"), devices)
    return g


def add_envelope(track, target_param, lane, label, log):
    pointee = target_param.find("AutomationTarget").get("Id")
    envs = track.find("AutomationEnvelopes/Envelopes")
    if any(x.find("EnvelopeTarget/PointeeId").get("Value") == pointee for x in envs):
        raise ValueError(f"{label}: already automated")
    rng = target_param.find("MidiControllerRange")
    if rng is not None:
        lo, hi = sorted(float(rng.find(k).get("Value")) for k in ("Min", "Max"))
        for _, v in [(None, lane.pre)] + lane.pts:
            if not lo - 1e-9 <= v <= hi + 1e-9:
                raise ValueError(f"{label}: {v} outside [{lo}, {hi}]")
    times = [t for t, _ in lane.pts]
    if any(b < a for a, b in zip(times, times[1:])) or times[-1] > B(257):
        raise ValueError(f"{label}: bad times")
    env_id = 1 + max([int(x.get("Id")) for x in envs] or [-1])
    envs.append(envelope_xml(env_id, pointee, lane, "FloatEvent"))
    log.append(f"auto   {label}: target {pointee}, {len(lane.pts) + 1} points")


# ---------------------------------------------------------------- checks
def check(root, n_returns):
    ls = root.find("LiveSet")
    ids = [int(e.get("Id")) for e in root.iter() if "Id" in e.attrib and is_pointee(e.tag)]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate pointee ids")
    if max(ids) >= int(ls.find("NextPointeeId").get("Value")):
        raise ValueError("NextPointeeId too small")
    tids = [int(t.get("Id")) for t in ls.find("Tracks")]
    if len(tids) != len(set(tids)):
        raise ValueError("duplicate track ids")
    order = list(ls.find("Tracks"))
    for tr in order:
        name = tr.find("Name/EffectiveName").get("Value")
        if tr.tag != "ReturnTrack" and len(tr.find("DeviceChain/Mixer/Sends")) != n_returns:
            raise ValueError(f"{name}: send count")
        local = {e.get("Id") for e in tr.iter("AutomationTarget")}
        for env in tr.find("AutomationEnvelopes/Envelopes"):
            if env.find("EnvelopeTarget/PointeeId").get("Value") not in local:
                raise ValueError(f"{name}: envelope target not in the track")
    for gname, gid, _, members in GROUPS:
        pos = [i for i, t in enumerate(order) if t.get("Id") == str(gid)][0]
        got = [t.find("Name/EffectiveName").get("Value") for t in order[pos + 1:pos + 1 + len(members)]]
        if got != members:
            raise ValueError(f"{gname}: members {got}")
        for t in order[pos + 1:pos + 1 + len(members)]:
            if t.find("TrackGroupId").get("Value") != str(gid):
                raise ValueError(f"{gname}: TrackGroupId")
            if t.find("DeviceChain/AudioOutputRouting/Target").get("Value") != "AudioOut/GroupTrack":
                raise ValueError(f"{gname}: output routing")
        nxt = order[pos + 1 + len(members)] if pos + 1 + len(members) < len(order) else None
        if nxt is not None and nxt.find("TrackGroupId").get("Value") == str(gid):
            raise ValueError(f"{gname}: extra member")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry-run" in sys.argv
    src = args[0]
    dst = None if dry else args[1]
    if dst is not None and (os.path.abspath(dst) == os.path.abspath(src) or os.path.exists(dst)):
        sys.exit(f"refuse to write {dst}: same as the source or already exists")

    root = ET.fromstring(gzip.open(src).read())
    ls = root.find("LiveSet")
    T = tracks_by_name(ls)
    T["__main__"] = ls.find("MainTrack")
    returns = [t for t in ls.find("Tracks") if t.tag == "ReturnTrack"]
    nscenes = len(ls.find("Scenes"))
    mappings_before = len(macro_mappings(root))
    ids = Ids(root)
    log = []

    tpl_root = ET.fromstring(gzip.open(GROUP_TEMPLATE).read())
    tpl = [t for t in tpl_root.find("LiveSet/Tracks") if t.tag == "GroupTrack"][0]
    gid = {name: tid for name, tid, _, _ in GROUPS}
    for tid in gid.values():
        if any(t.get("Id") == str(tid) for t in ls.find("Tracks")):
            raise ValueError(f"track id {tid} already used")

    rack = memory_rack(T)
    devices = {
        "DRUMS": [glue(T, -14.0, 5, 1, 1, 2.0, True)],          # 10 ms, 4:1, 0.2 s, soft clip
        "MUSIC": [rack, glue(T, -16.0, 6, 0, 6, 1.5, False),    # 30 ms, 2:1, auto
                  ducker(T, gid["VOX"])],
        "VOX": [],
    }
    main_out = copy.deepcopy(T["KICK"].find("DeviceChain/AudioOutputRouting"))
    if main_out.find("Target").get("Value") != "AudioOut/Main":
        raise ValueError("KICK does not go to the Main output")
    groups = {}
    for name, tid, colour, members in GROUPS:
        g = make_group(tpl, T, main_out, name, tid, colour, devices[name], nscenes)
        ids.renumber(g)
        groups[name] = g
        log.append(f"group  {name} (Id {tid}): {', '.join(members)}; devices "
                   f"{[d.tag for d in g.find('DeviceChain/DeviceChain/Devices')]}")
        for m in members:
            tr = T[m]
            tr.find("TrackGroupId").set("Value", str(tid))
            out = tr.find("DeviceChain/AudioOutputRouting")
            out.find("Target").set("Value", "AudioOut/GroupTrack")
            out.find("UpperDisplayString").set("Value", "Group")
            out.find("LowerDisplayString").set("Value", "")

    # Memory macro: 80 % in Intro and Smoke, down to 0 exactly at the drop (177), 0 through Rois,
    # back up through Embers and the Outro, 80 % again for the closing drums.
    music = groups["MUSIC"]
    macro = music.find("DeviceChain/DeviceChain/Devices")[0].find("MacroControls.0")
    music_lane = Lane(MEMORY_HIGH).hold(B(65)).ramp(B(177), 0.0).hold(B(209)).ramp(B(241), MEMORY_HIGH)
    add_envelope(music, macro, music_lane, "MUSIC Memory macro", log)

    # HATS: Redux on the closed hat only (GUIDE 4: "Fermée : ... un peu de Redux à partir de Fire";
    # the open hat keeps its own sound), after the pad's instrument, inside the Drum Rack. Dry until
    # Fire, 30 % wet from bar 113 to the end. The envelope sits on the HATS track and points at the
    # nested parameter, as Live stores automation of a device inside a rack.
    hats = T["HATS"]
    pad, hdevs = closed_hat_chain(hats)
    r = hats_redux()
    ids.renumber(r)
    r.set("Id", str(1 + max(int(d.get("Id")) for d in hdevs)))
    hdevs.append(r)
    hats_lane = Lane(0.0).step(B(113) - 0.0625, 0.3).hold(B(257))
    add_envelope(hats, par(r, "DryWet"), hats_lane, f"HATS {pad} Redux Dry/Wet", log)

    # Export state.
    setp(T["REF ORIGINAL"].find("DeviceChain/Mixer"), "Speaker", False)
    if T["CHORD MAP"].find("DeviceChain/Mixer/Speaker/Manual").get("Value") != "false":
        setp(T["CHORD MAP"].find("DeviceChain/Mixer"), "Speaker", False)
    log.append("static REF ORIGINAL and CHORD MAP switched off")

    # Track order: groups followed by their members; returns stay last.
    new = []
    for name in ORDER:
        if name in groups:
            new.append(groups[name])
            new += [T[m] for m in dict((g[0], g[3]) for g in GROUPS)[name]]
        else:
            new.append(T[name])
    new += returns
    olds = [t for t in ls.find("Tracks")]
    if len(new) != len(olds) + len(GROUPS) or {id(t) for t in olds} - {id(t) for t in new}:
        raise ValueError("track order does not cover every track")
    tl = ls.find("Tracks")
    for t in olds:
        tl.remove(t)
    for t in new:
        tl.append(t)
    ids.commit()

    added = len(macro_mappings(root)) - mappings_before
    if added != 6:
        raise ValueError(f"{added} macro mappings added, expected 6")
    check(root, len(returns))
    log.append(f"order  {[t.find('Name/EffectiveName').get('Value') for t in ls.find('Tracks')]}")
    log.append(f"ids    NextPointeeId {ls.find('NextPointeeId').get('Value')}, 6 macro mappings")
    print("\n".join(log))
    if dry:
        print("dry run: nothing written")
        return
    data = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode").encode("utf-8")
    tmp = dst + ".tmp"
    with gzip.open(tmp, "wb") as f:
        f.write(data)
    check(ET.fromstring(gzip.open(tmp).read()), len(returns))      # re-read before publishing
    os.replace(tmp, dst)
    print(f"ecrit : {dst} ({os.path.getsize(dst)} octets)")


if __name__ == "__main__":
    main()
