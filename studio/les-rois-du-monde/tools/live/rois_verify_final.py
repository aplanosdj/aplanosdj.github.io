#!/usr/bin/env python3
"""Check the final set in the running Live: every probe of rois_verify_automation.py (track indices
looked up by name, since the groups moved the tracks), plus the Memory macro, the parameters it
drives inside the rack, and the HATS Redux (in the closed hat pad of the Drum Rack).

    python3 rois_verify_final.py

Run with the transport stopped. Only the playhead moves; it is put back to bar 1 at the end.
"""
import socket
import sys
import time

sys.path.insert(0, "/Users/antoine.gllrd/Music/aplanos-studio")
import rois_live as L  # noqa: E402
from rois_verify_automation import B, PROBES, STATIC, ok, parse  # noqa: E402,F401

OLD = ["KICK", "CLAP", "HATS", "RIDE", "PERC", "BELL", "ROLL BASS", "ACID", "PAD", "ARP", "LEAD",
       "CHANT CHOP", "CRASH", "RISER", "IMPACT", "CHORD MAP", "VOX REF", "VOX COUP", "VOX FX",
       "REF ORIGINAL", "CHOPS"]           # track order of the set before the groups

# (bar, beat) -> [(label, track name, device index, parameter, expectation)]
EXTRA = {
    (5, 1): [("Memory macro", "MUSIC", 0, "Memory", (100, 103))],
    (60, 1): [("Memory macro", "MUSIC", 0, "Memory", (100, 103))],
    (100, 1): [("Memory macro", "MUSIC", 0, "Memory", (67, 73))],
    (120, 1): [("Memory macro", "MUSIC", 0, "Memory", (49, 55))],
    (177, 1): [("Memory macro", "MUSIC", 0, "Memory", (0, 1))],
    (190, 1): [("Memory macro", "MUSIC", 0, "Memory", (0, 1))],
    (225, 1): [("Memory macro", "MUSIC", 0, "Memory", (48, 54))],
    (245, 1): [("Memory macro", "MUSIC", 0, "Memory", (100, 103))],
}
# The HATS Redux sits in the closed hat pad of the Drum Rack: read through the LOM.
HATS_PAD = "song.tracks{HATS}.devices[0].chains{Closed Hi Hat}.devices"
HATS_REDUX = HATS_PAD + "[1].parameters{Dry/Wet}"
HATS_PROBES = [((5, 1), 0), ((100, 1), 0), ((112, 4.5), 0), ((113, 1.5), 30), ((120, 1), 30), ((245, 1), 30)]
CHAIN = "song.tracks{MUSIC}.devices[0].chains[0].devices"
# (bar) -> [(label, chain device index, parameter name, expectation)]
CHAIN_PROBES = {
    5: [("Memory Redux wet", 0, "Dry/Wet", 40), ("Memory Erosion", 1, "Amount", 28),
        ("Memory LP", 2, "Frequency", (3800, 4500)), ("Memory Chorus wet", 3, "Dry/Wet", 36)],
    190: [("Memory Redux wet", 0, "Dry/Wet", 0), ("Memory Erosion", 1, "Amount", 0),
          ("Memory LP", 2, "Frequency", (19000, 20000)), ("Memory Chorus wet", 3, "Dry/Wet", 0)],
}


def main():
    s = socket.create_connection((L.HOST, L.PORT), timeout=10)

    def lom(ops):
        return L.send(s, "aplanos_lom", {"ops": ops})["result"]["results"]

    names = [x.split("<", 1)[1][:-1] for x in lom([{"get": "song.tracks"}])[0]["value"]]
    idx = {n: i for i, n in enumerate(names)}
    plan = {}
    for key, probes in PROBES.items():
        for label, t, d, p, want in probes:
            plan.setdefault(key, []).append((label, idx[OLD[t]], d, p, want, label in STATIC))
    for key, probes in EXTRA.items():
        for label, t, d, p, want in probes:
            plan.setdefault(key, []).append((label, idx[t], d, p, want, False))

    fails = total = 0
    for (bar, beat), probes in sorted(plan.items()):
        L.send(s, "set_current_song_time", {"time": B(bar, beat)})
        time.sleep(0.4)
        cache = {}
        for label, t, d, p, want, static in probes:
            total += 1
            try:
                if d in ("send", "volume"):
                    st = cache.get(("mix", t)) or L.send(s, "get_track_mix_state", {"track_index": t})["result"]
                    cache[("mix", t)] = st
                    par = st["sends"][p] if d == "send" else st["volume"]
                    shown = par.get("value_string") or par.get("display") or ""
                else:
                    dev = cache.get((t, d)) or L.send(s, "get_device_parameters",
                                                      {"track_index": t, "device_index": d})["result"]["device"]
                    cache[(t, d)] = dev
                    par = next(x for x in dev["parameters"] if x["name"] == p)
                    shown = par.get("value_string", "")
                astate = par.get("automation_state")
                good = ok(shown, want) and (static or astate == 1)
            except Exception as e:  # noqa: BLE001
                shown, astate, good = f"ERREUR {e}", None, False
            fails += not good
            print(f"{'OK  ' if good else 'FAIL'} {bar:>3}.{beat:<4g} {label:18s} {shown:>12s}   attendu {want}"
                  f"   automation={astate}")

    for bar, probes in sorted(CHAIN_PROBES.items()):
        L.send(s, "set_current_song_time", {"time": B(bar)})
        time.sleep(0.4)
        for label, k, pname, want in probes:
            total += 1
            path = f"{CHAIN}[{k}].parameters{{{pname}}}"
            v = lom([{"get": path + ".value"}])[0]
            shown = lom([{"call": path + ".str_for_value", "args": [v.get("value")]}])[0].get("value") or str(v)
            good = ok(shown, want)
            fails += not good
            print(f"{'OK  ' if good else 'FAIL'} {bar:>3}.1    {label:18s} {shown:>12s}   attendu {want}")

    names = lom([{"get": HATS_PAD + "[%d].name" % k} for k in range(2)]
                + [{"get": "song.tracks{HATS}.devices"}, {"get": HATS_REDUX + ".automation_state"}])
    pad = [r.get("value") for r in names]
    total += 1
    good = pad[1] == "Redux" and not any("Redux" in str(d) for d in pad[2]) and pad[3] == 1
    fails += not good
    print(f"{'OK  ' if good else 'FAIL'} HATS closed hat pad: {pad[0]} -> {pad[1]}; track devices {pad[2]}; "
          f"automation={pad[3]}")
    for (bar, beat), want in HATS_PROBES:
        L.send(s, "set_current_song_time", {"time": B(bar, beat)})
        time.sleep(0.4)
        total += 1
        v = lom([{"get": HATS_REDUX + ".value"}])[0]
        shown = lom([{"call": HATS_REDUX + ".str_for_value", "args": [v.get("value")]}])[0].get("value") or str(v)
        good = ok(shown, want)
        fails += not good
        print(f"{'OK  ' if good else 'FAIL'} {bar:>3}.{beat:<4g} {'HATS Redux wet':18s} {shown:>12s}   attendu {want}")

    L.send(s, "set_current_song_time", {"time": 0.0})
    print(f"{total - fails}/{total} sondes conformes")


if __name__ == "__main__":
    main()
