#!/usr/bin/env python3
"""Rave Edit, first pass on the open set: a real sidechain from the kick in place of the tremolo pump, and a
bigger lead. Answers the producer's "il faut vraiment un lead avec side chain hard trance emotionnelle".

    python3 sc_pass.py [--dry-run] [--only "LEAD,PAD"] [--no-lead]

On each track of DEPTH: a Compressor named SIDECHAIN is added at the end of the chain, keyed by the KICK track
(Post FX), with the settings of DUCK; the Auto Pan-Tremolo named PUMP on that track is switched off (kept, not
deleted). Then the LEAD supersaw gets 8 unison voices, more detune, full sustain, a longer release, and more
reverb and delay (LEAD). Every write is read back. Nothing is deleted; the set is not saved (python3 live.py save).
Running it again finds the SIDECHAIN devices and only sets the values again. Exit 0, 2 if something failed.

The duck: ratio 8 and threshold -16 dB on a key peaking near 0 dBFS give about 14 dB of gain reduction on the
kick's peak; attack 0.3 ms with 1 ms look-ahead puts it on the beat, release 170 ms brings the music back by the
off-beat 8th (194 ms at 155 BPM). The S/C EQ low-passes the key at 150 Hz so the duck follows the kick's body,
not its click. Dry/Wet sets the depth per track: dip in dB = 20*log10(1 - w + w*10^(-14/20)), so 90 % = -11 dB,
80 % = -9 dB, 70 % = -7 dB, 55 % = -5 dB, 40 % = -3.3 dB.
"""
import sys

from live import Live, LiveError

SOURCE, TAP = "KICK", "Post FX"
DUCK = {
    "Model": "Peak", "Ratio": 8, "Threshold": "-16 dB", "Attack": "0.3 ms", "Release": "170 ms",
    "Auto Release On/Off": "Off", "Knee": "3 dB", "LookAhead": "1 ms", "Makeup": "Off", "Output": "0 dB",
    "S/C EQ On": "On", "S/C EQ Type": "Low pass", "S/C EQ Freq": "150 Hz", "S/C Gain": "0 dB", "S/C Mix": "100 %",
    "S/C On": "On",
}
DEPTH = {   # Dry/Wet of SIDECHAIN: the 17 tracks that carried a PUMP, and BELLS (v02)
    "LEAD": "80 %", "PAD": "90 %", "STAB m": "70 %", "STAB M": "70 %", "HOOVER": "70 %", "ARP": "70 %",
    "ACID": "55 %", "NOISE": "70 %", "RISER": "50 %", "IMPACT": "60 %", "BELLS": "40 %",   # v02: BELLS
    "VOX REFRAIN": "40 %", "VOX HOOK A": "40 %", "VOX HOOK B": "40 %", "VOX FX": "50 %",
    "HALL": "90 %", "DELAY": "80 %", "PLATE": "80 %",
}
LEAD = {
    "LEAD SUPERSAW": {"Unison Amount": "45 %", "Osc 1 Detune": "-6 ct", "Osc 2 Detune": "9 ct", "Osc 2 Gain": "-4 dB",
                      "Amp Sustain": "0 dB", "Amp Release": "350 ms", "Flt 1 Freq": "11 kHz", "Flt 1 Res": "8 %"},
    "props": {"unison_voice_count": 8},
    "sends": {"HALL": "-6 dB", "DELAY": "-12 dB"},
}


def flat_index(lv, name):
    """Index for the remote script's flat track numbering: tracks, then returns, then the master."""
    tracks = lv.names("song.tracks")
    if name in tracks:
        return tracks.index(name)
    rets = [n[2:] if len(n) > 2 and n[1] == "-" else n for n in lv.names("song.return_tracks")]
    return len(tracks) + rets.index(name)


def sidechain(lv, name, depth, dry):
    tpath = lv.track(name)
    devs = lv.devices(tpath)
    pump = [d for d in devs if d["name"] == "PUMP"]
    have = [d for d in devs if d["name"] == "SIDECHAIN"]
    print(f"{name:12s} {[d['name'] for d in devs]}", flush=True)
    if dry:
        return []
    errs = []
    if have:
        dev = f"{tpath}.devices[{have[0]['index']}]"
    else:
        dev = lv.insert_device(tpath, "Compressor", name="SIDECHAIN")
    di = int(dev.rsplit("[", 1)[1][:-1])
    r = lv.send("aplanos_set_sidechain", {"track_index": flat_index(lv, name), "device_index": di,
                                          "source": SOURCE, "channel": TAP})
    if r.get("status") != "success":
        errs.append(f"{name}: sidechain routing: {r.get('message') or r}")
    else:
        got = r["result"]
        print(f"   key {got.get('input_routing_type')} / {got.get('input_routing_channel')}", flush=True)
        if SOURCE not in str(got.get("input_routing_type")) or TAP not in str(got.get("input_routing_channel")):
            errs.append(f"{name}: key is {got}")
    try:
        shown = lv.set_params(dev, dict(DUCK, **{"Dry/Wet": depth}))
        print("   " + ", ".join(f"{k} {v}" for k, v in shown.items()), flush=True)
    except LiveError as e:
        errs.append(f"{name}: {e}")
    for d in pump:
        try:
            lv.set_param(f"{tpath}.devices[{d['index']}]", "Device On", "Off")
            print("   PUMP off", flush=True)
        except LiveError as e:
            errs.append(f"{name}: PUMP off: {e}")
    return errs


def lead(lv, dry):
    tpath = lv.track("LEAD")
    devs = lv.devices(tpath)
    hit = [d for d in devs if d["name"] == "LEAD SUPERSAW"]
    if len(hit) != 1 or dry:
        return [] if dry else [f"LEAD: {len(hit)} devices named LEAD SUPERSAW"]
    dev = f"{tpath}.devices[{hit[0]['index']}]"
    errs = []
    try:
        shown = lv.set_params(dev, LEAD["LEAD SUPERSAW"])
        print("LEAD   " + ", ".join(f"{k} {v}" for k, v in shown.items()), flush=True)
    except LiveError as e:
        errs.append(f"LEAD: {e}")
    for k, v in LEAD["props"].items():
        ok, err = lv.try_({"set": f"{dev}.{k}", "value": v})
        got = lv.get(f"{dev}.{k}")
        print(f"LEAD   {k} = {got}", flush=True)
        if not ok or got != v:
            errs.append(f"LEAD: {k}: wanted {v}, got {got} ({err if not ok else ''})")
    rets = [n[2:] if len(n) > 2 and n[1] == "-" else n for n in lv.names("song.return_tracks")]
    try:
        lv.mixer(tpath, sends={rets.index(k): v for k, v in LEAD["sends"].items()})
        print("LEAD   sends", LEAD["sends"], flush=True)
    except (LiveError, ValueError) as e:
        errs.append(f"LEAD: sends: {e}")
    return errs


def main():
    a = sys.argv[1:]
    if "-h" in a or "--help" in a:
        print(__doc__)
        return 0
    dry = "--dry-run" in a
    only = [x.strip() for x in a[a.index("--only") + 1].split(",")] if "--only" in a else list(DEPTH)
    lv = Live()
    if lv.dialog():
        print("Live shows a dialog:", lv.dialog())
        return 2
    errs = []
    for name in only:
        if name in DEPTH:
            try:
                errs += sidechain(lv, name, DEPTH[name], dry)
            except LiveError as e:
                errs.append(f"{name}: {e}")
    if "--no-lead" not in a and ("--only" not in a or "LEAD" in only):
        errs += lead(lv, dry)
    for e in errs:
        print("ERROR", e)
    print(f"{len(errs)} errors")
    return 2 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
