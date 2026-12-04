#!/usr/bin/env python3
"""Check, in the running Live set, that the arrangement automation written by rois_automation.py
drives each parameter: the playhead is moved to a bar, then the displayed value is read back.

    python3 rois_verify_automation.py

Run with the transport stopped. Moves the playhead only (nothing else is changed); it is put back
to bar 1 at the end.
"""
import json
import re
import socket
import sys
import time

sys.path.insert(0, "/Users/antoine.gllrd/Music/aplanos-studio")
import rois_live as L  # noqa: E402

NUM = re.compile(r"[-+]?\d*\.?\d+")


def B(bar, beat=1.0):
    return (bar - 1) * 4.0 + (beat - 1.0)


def parse(s):
    s = (s or "").strip()
    if "inf" in s:
        return -1000.0
    m = NUM.search(s)
    if not m:
        return None
    x = float(m.group(0))
    return x * 1000.0 if "kHz" in s else x


# (bar, beat) -> [(label, track, device or "send"/"volume", parameter name or send index, expectation)]
# expectation: number (±6 %, or ±2 in %/dB units), (lo, hi) range, or a displayed string.
PROBES = {
    (5, 1): [("rumble KICK->C", 0, "send", 2, "-inf"), ("PAD volume", 8, "volume", None, "-inf"),
             ("HATS HP", 2, 1, "1 Frequency A", 600), ("ACID cutoff", 7, 2, "Frequency", 348),
             ("PAD cutoff", 8, 2, "Frequency", 600), ("LEAD cutoff", 10, 0, "Flt 1 Freq", 5010),
             ("VOX FX dry/wet", 18, 0, "Dry/Wet", 100), ("VOX REF delay", 16, 3, "Dry/Wet", 0),
             ("CLAP type", 1, 1, "Filter Type", "High-pass"), ("CLAP freq", 1, 1, "Frequency", 200),
             ("RISER LP", 13, 0, "LP Freq", 200), ("RISER HP", 13, 1, "Frequency", 200),
             ("RISER width", 13, 2, "Stereo Width", 0),
             ("HATS b8 on", 2, 1, "8 Filter On A", "Off"), ("RIDE b8 on", 3, 1, "8 Filter On A", "Off"),
             ("PERC b8 on", 4, 1, "8 Filter On A", "Off"), ("HATS b8 type", 2, 1, "8 Filter Type A", "Low Pass 48dB")],
    (13, 1): [("HATS HP", 2, 1, "1 Frequency A", (299, 600)), ("rumble KICK->C", 0, "send", 2, -6)],
    (20, 1): [("HATS HP", 2, 1, "1 Frequency A", 299)],
    (37, 1): [("PAD volume", 8, "volume", None, (-48, -14))],
    (45, 1): [("PAD volume", 8, "volume", None, -14), ("ACID cutoff", 7, 2, "Frequency", (348, 875))],
    (63, 1): [("RISER LP", 13, 0, "LP Freq", (1000, 2500)), ("RISER width", 13, 2, "Stereo Width", (0, 150)),
              ("RISER HP", 13, 1, "Frequency", (200, 1500)),
              ("rumble KICK->C", 0, "send", 2, "-inf")],
    (69, 1): [("PAD cutoff", 8, 2, "Frequency", (800, 2000)), ("VOX FX dry/wet", 18, 0, "Dry/Wet", (0, 100))],
    (76, 1): [("PAD cutoff", 8, 2, "Frequency", 2000), ("VOX FX dry/wet", 18, 0, "Dry/Wet", 0)],
    (85, 1): [("PAD cutoff", 8, 2, "Frequency", 1200), ("rumble KICK->C", 0, "send", 2, -6),
              ("VOX FX dry/wet", 18, 0, "Dry/Wet", 100)],
    (100, 1): [("PAD cutoff", 8, 2, "Frequency", 2000), ("rumble KICK->C", 0, "send", 2, "-inf"),
               ("LEAD cutoff", 10, 0, "Flt 1 Freq", 5010)],
    (110, 1): [("LEAD cutoff", 10, 0, "Flt 1 Freq", 900), ("ACID cutoff", 7, 2, "Frequency", 418)],
    (113, 2.5): [("VOX REF delay", 16, 3, "Dry/Wet", 100)],
    (113, 4.5): [("VOX REF delay", 16, 3, "Dry/Wet", 100)],
    (114, 2): [("VOX REF delay", 16, 3, "Dry/Wet", 0)],
    (116, 1): [("ACID cutoff", 7, 2, "Frequency", (605, 2645)), ("PAD cutoff", 8, 2, "Frequency", 900),
               ("rumble KICK->C", 0, "send", 2, -3)],
    (121, 1): [("LEAD cutoff", 10, 0, "Flt 1 Freq", 5010)],
    (142, 1): [("HATS b8 on", 2, 1, "8 Filter On A", "On"), ("RIDE b8 on", 3, 1, "8 Filter On A", "On"),
               ("PERC b8 on", 4, 1, "8 Filter On A", "On"), ("HATS b8 freq", 2, 1, "8 Frequency A", (300, 20000)),
               ("CLAP type", 1, 1, "Filter Type", "Low-pass"), ("CLAP freq", 1, 1, "Frequency", (300, 20000)),
               ("ACID cutoff", 7, 2, "Frequency", (289, 2645)), ("RISER LP", 13, 0, "LP Freq", (200, 12000))],
    (143, 1): [("HATS b8 freq", 2, 1, "8 Frequency A", (1500, 4000))],
    (146, 1): [("HATS b8 on", 2, 1, "8 Filter On A", "On"), ("PERC b8 on", 4, 1, "8 Filter On A", "Off"),
               ("CLAP type", 1, 1, "Filter Type", "Low-pass"), ("PAD cutoff", 8, 2, "Frequency", 4000),
               ("ACID cutoff", 7, 2, "Frequency", 289), ("rumble KICK->C", 0, "send", 2, "-inf")],
    (148, 1): [("HATS b8 on", 2, 1, "8 Filter On A", "Off"), ("RIDE b8 on", 3, 1, "8 Filter On A", "Off"),
               ("CLAP type", 1, 1, "Filter Type", "High-pass"), ("CLAP freq", 1, 1, "Frequency", 200)],
    (165, 1): [("PAD cutoff", 8, 2, "Frequency", 3000)],
    (175, 1): [("CLAP freq", 1, 1, "Frequency", (200, 1500)), ("RISER LP", 13, 0, "LP Freq", (200, 12000)),
               ("RISER HP", 13, 1, "Frequency", (200, 1500))],
    (176, 3.8): [("CLAP freq", 1, 1, "Frequency", 1500)],
    (178, 1): [("CLAP freq", 1, 1, "Frequency", 200), ("PAD cutoff", 8, 2, "Frequency", 6000),
               ("LEAD cutoff", 10, 0, "Flt 1 Freq", (1200, 8000))],
    (200, 1): [("LEAD cutoff", 10, 0, "Flt 1 Freq", 8000), ("ACID cutoff", 7, 2, "Frequency", (503, 1829))],
    (215, 1): [("LEAD cutoff", 10, 0, "Flt 1 Freq", 5010), ("PAD cutoff", 8, 2, "Frequency", 4000),
               ("ACID cutoff", 7, 2, "Frequency", 1829)],
    (230, 1): [("PAD cutoff", 8, 2, "Frequency", 1500), ("ACID cutoff", 7, 2, "Frequency", (200, 1829)),
               ("rumble KICK->C", 0, "send", 2, -6)],
    (236, 1): [("ACID cutoff", 7, 2, "Frequency", 200)],
    (245, 1): [("rumble KICK->C", 0, "send", 2, "-inf")],
}


STATIC = {"HATS b8 type"}   # set once, not automated: automation_state stays 0


def ok(shown, want):
    if isinstance(want, str):
        if want == "-inf":
            return "inf" in shown
        return shown.strip() == want
    x = parse(shown)
    if x is None:
        return False
    unit_abs = any(u in shown for u in ("%", "dB"))
    if isinstance(want, tuple):
        lo, hi = want
        slack = 2.0 if unit_abs else 0.03 * hi
        return lo - slack <= x <= hi + slack
    return abs(x - want) <= (2.0 if unit_abs else 0.06 * abs(want) + 1)


def main():
    s = socket.create_connection((L.HOST, L.PORT), timeout=10)
    fails = total = 0
    for (bar, beat), probes in sorted(PROBES.items()):
        L.send(s, "set_current_song_time", {"time": B(bar, beat)})
        time.sleep(0.4)
        cache = {}
        for label, t, d, p, want in probes:
            total += 1
            try:
                if d in ("send", "volume"):
                    st = cache.get(("mix", t)) or L.send(s, "get_track_mix_state", {"track_index": t})["result"]
                    cache[("mix", t)] = st
                    par = st["sends"][p] if d == "send" else st["volume"]
                    shown = par.get("value_string") or par.get("display") or json.dumps(par)
                else:
                    dev = cache.get((t, d)) or L.send(s, "get_device_parameters",
                                                      {"track_index": t, "device_index": d})["result"]["device"]
                    cache[(t, d)] = dev
                    par = next(x for x in dev["parameters"] if x["name"] == p)
                    shown = par.get("value_string", "")
                astate = par.get("automation_state")
                good = ok(shown, want) and (label in STATIC or astate == 1)
            except Exception as e:  # noqa: BLE001
                shown, astate, good = f"ERREUR {e}", None, False
            fails += not good
            print(f"{'OK  ' if good else 'FAIL'} {bar:>3}.{beat:<4g} {label:16s} {shown:>12s}   attendu {want}"
                  f"   automation={astate}")
    for t in (6, 7, 13):
        dev = L.send(s, "get_device_parameters", {"track_index": t, "device_index": 0})["result"]["device"]
        info = [(x["name"], x.get("value_string")) for x in dev["parameters"]
                if any(k in x["name"] for k in ("Voice Depth", "Glide", "Legato"))]
        print(f"INFO Drift piste {t}: {info}")
    L.send(s, "set_current_song_time", {"time": 0.0})
    print(f"{total - fails}/{total} sondes conformes")


if __name__ == "__main__":
    main()
