#!/usr/bin/env python3
"""Rave Edit: turn the automation plan (values as Live displays them) into stored values, with Live's help.

    python3 resolve_plan.py automation_plan.json automation_resolved.json [--no-default-pump]

Runs on the Mac while Live has the set open. Every track or return with a device named PUMP that has no lane for
its "LFO Amount" in the plan gets the default pump depth per section (automate.PUMP_DB, PUMP_SHARE), unless
--no-default-pump. For each lane it finds the parameter in Live (track, device display
name, parameter name; "MIXER" for volume and sends), converts every displayed value ("900 Hz", "-6 dB", "45 %")
to the parameter's internal value by searching Live's own display function, and writes the lanes with internal
values. Only reads from Live. Errors are collected; exit status 2 when a lane could not be resolved.
"""
import json
import sys

from live import Live, LiveError, number
from automate import PROJECT, PUMP_DB, PUMP_SHARE, amt


def default_pump_lanes(lv, plan):
    """Plan lanes (displayed values) for the PUMP devices the plan leaves out."""
    song = json.loads((PROJECT / "build/rave_song.json").read_text(encoding="utf-8"))
    have = {l["track"] for l in plan["lanes"] if l["device"] == "PUMP" and l["param"] == "LFO Amount"}
    names = lv.names("song.tracks") + lv.names("song.return_tracks")
    lanes = []
    for name in names:
        bare = name[2:] if len(name) > 2 and name[1] == "-" and name[0] in "ABCDEFGHIJKL" else name
        if name in have or bare in have:
            continue
        if not any(d["name"] == "PUMP" for d in lv.devices(lv.track(bare))):
            continue
        share = PUMP_SHARE.get(bare, 1.0)
        segs = []
        for sec in song["sections"]:
            d = PUMP_DB[sec["name"]]
            a, b = d if isinstance(d, tuple) else (d, d)
            segs.append({"from_bar": sec["first_bar"], "to_bar": sec["last_bar"] + 1,
                         "a": "%.1f %%" % (100 * amt(a * share)), "b": "%.1f %%" % (100 * amt(b * share))})
        segs[-1]["to_bar"] = 220
        lanes.append({"track": bare, "device": "PUMP", "param": "LFO Amount", "curve": "lin", "segments": segs,
                      "why": "default pump depth per section x%.2f" % share})
    return lanes


def main():
    src, dst = sys.argv[1], sys.argv[2]
    plan = json.load(open(src, encoding="utf-8"))
    lv = Live()
    if "--no-default-pump" not in sys.argv:
        extra = default_pump_lanes(lv, plan)
        print(f"{len(extra)} default pump lanes added: {[l['track'] for l in extra]}", flush=True)
        plan["lanes"] = plan["lanes"] + extra
    returns = [n[2:] if len(n) > 2 and n[1] == "-" else n for n in lv.names("song.return_tracks")]
    out, errors, cache = [], [], {}
    for lane in plan["lanes"]:
        label = f"{lane['track']} / {lane['device']} / {lane['param']}"
        try:
            tpath = lv.track(lane["track"])
            if lane["device"] == "MIXER":
                if lane["param"] == "volume":
                    p, dev_index, dev_class = tpath + ".mixer_device.volume", None, "MIXER"
                elif lane["param"].startswith("send "):
                    p = f"{tpath}.mixer_device.sends[{returns.index(lane['param'][5:])}]"
                    dev_index, dev_class = None, "MIXER"
                else:
                    raise LiveError(f"unknown mixer parameter {lane['param']!r}")
            else:
                devs = lv.devices(tpath)
                hits = [d for d in devs if d["name"] == lane["device"]]
                if len(hits) != 1:
                    raise LiveError(f"{len(hits)} devices named {lane['device']!r} (have {[d['name'] for d in devs]})")
                dev_index, dev_class = hits[0]["index"], hits[0]["class"]
                p = lv.param_path(f"{tpath}.devices[{dev_index}]", lane["param"])
            lo, hi, cur, quant = lv.lom([{"get": p + ".min"}, {"get": p + ".max"}, {"get": p + ".value"},
                                         {"get": p + ".is_quantized"}])
            if quant:
                raise LiveError("quantized parameter: not automated by this tool")

            def raw(text):
                key = (p, str(text))
                if key not in cache:
                    w = number(text)
                    if w is None:
                        raise LiveError(f"no number in {text!r}")
                    r = lv._search(p, lane["param"], lo, hi, w)
                    shown = lv.call(p + ".str_for_value", r)
                    got = number(shown)
                    if got is None or abs(got - w) > max(0.04 * abs(w), 0.11):
                        raise LiveError(f"{text!r} resolves to {shown!r}")
                    cache[key] = (r, shown)
                return cache[key]

            segs = []
            for s in lane["segments"]:
                (ra, sa), (rb, sb) = raw(s["a"]), raw(s["b"])
                seg = {"from_bar": s["from_bar"], "to_bar": s["to_bar"], "a": ra, "b": rb, "shown": [sa, sb],
                       "interp": "lin"}
                wa, wb = number(s["a"]), number(s["b"])
                if lane.get("curve") == "log" and ra != rb and wa > 0 and wb > 0:
                    # A frequency sweep must be even in octaves. If the internal value is already a log scale,
                    # a straight line in internal values does that; if it is in Hz, the points must be geometric.
                    geo = (wa * wb) ** 0.5
                    mid_lin = number(lv.call(p + ".str_for_value", (ra + rb) / 2.0))
                    if mid_lin is not None and abs(mid_lin / geo - 1.0) < 0.12:
                        seg["interp"] = "lin"
                    elif ra > 0 and rb > 0 and abs(number(lv.call(p + ".str_for_value", (ra * rb) ** 0.5)) / geo - 1.0) < 0.12:
                        seg["interp"] = "geo"
                    else:
                        n = 8                      # neither: sample the sweep
                        seg["via"] = [raw("%.6g" % (wa * (wb / wa) ** (i / n)))[0] for i in range(1, n)]
                        seg["interp"] = "via"
                segs.append(seg)
            out.append({"track": lane["track"], "device": lane["device"], "param": lane["param"],
                        "device_class": dev_class, "device_index": dev_index, "curve": lane.get("curve", "lin"),
                        "min": lo, "max": hi, "current": cur, "current_shown": lv.call(p + ".str_for_value", cur),
                        "segments": segs, "why": lane.get("why", "")})
            print(f"ok    {label}: {len(segs)} segments", flush=True)
        except (LiveError, ValueError, KeyError) as e:
            errors.append(f"{label}: {e}")
            print(f"ERROR {label}: {e}", flush=True)
    json.dump({"lanes": out, "static_changes": plan.get("static_changes", [])}, open(dst, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"{len(out)} lanes resolved, {len(errors)} errors -> {dst}")
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
