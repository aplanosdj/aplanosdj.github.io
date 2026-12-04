#!/usr/bin/env python3
"""Set device parameters in Live through AbletonMCP, by displayed value.

    python3 rois_set.py plan.json

plan.json: [{"t": track, "d": device, "p": "parameter name", "display": 380}            # Hz, ms, dB, %, st...
            {"t": ..., "d": ..., "p": "...", "item": "II"}                                # a choice from the list
            {"t": ..., "d": ..., "p": "...", "raw": 0.3}]                                 # internal value
Display targets use base units: Hz (not kHz), ms (not s), dB, %, ratio (x : 1), st.
Prints, for each line, what Live displays afterwards.
"""
import json
import re
import socket
import sys

sys.path.insert(0, "/Users/antoine.gllrd/Music/aplanos-studio")
import rois_live as L  # noqa: E402

NUM = re.compile(r"[-+]?\d*\.?\d+")


def parse(s):
    s = (s or "").strip()
    if "-inf" in s:
        return -1000.0
    m = NUM.search(s)
    if not m:
        return None
    x = float(m.group(0))
    if "kHz" in s:
        x *= 1000.0
    elif re.search(r"\d\s*s$", s) or s.endswith(" s"):
        x *= 1000.0
    return x


class Live:
    def __init__(self):
        self.s = socket.create_connection((L.HOST, L.PORT), timeout=10)
        self.cache = {}

    def params(self, t, d, fresh=False):
        if fresh or (t, d) not in self.cache:
            r = L.send(self.s, "get_device_parameters", {"track_index": t, "device_index": d})
            if r.get("status") != "success":
                raise RuntimeError(r.get("message"))
            self.cache[(t, d)] = r["result"]["device"]
        return self.cache[(t, d)]

    def find(self, t, d, name):
        dev = self.params(t, d)
        for p in dev["parameters"]:
            if p["name"] == name:
                return p
        raise KeyError(f"{dev.get('name')} (track {t}, device {d}) has no parameter {name!r}")

    def set_raw(self, t, d, idx, v):
        r = L.send(self.s, "set_device_parameter", {"track_index": t, "device_index": d, "parameter_index": idx, "value": v})
        if r.get("status") != "success":
            raise RuntimeError(r.get("message"))

    def display_of(self, t, d, idx):
        dev = self.params(t, d, fresh=True)
        return dev["parameters"][idx].get("value_string", "")

    def set_display(self, t, d, p, target):
        idx, lo, hi = p["index"], float(p["min"]), float(p["max"])
        self.set_raw(t, d, idx, lo)
        flo = parse(self.display_of(t, d, idx))
        self.set_raw(t, d, idx, hi)
        fhi = parse(self.display_of(t, d, idx))
        increasing = fhi >= flo
        a, b = lo, hi
        best = None
        for _ in range(22):
            mid = (a + b) / 2
            self.set_raw(t, d, idx, mid)
            f = parse(self.display_of(t, d, idx))
            if best is None or abs(f - target) < abs(best[1] - target):
                best = (mid, f)
            if abs(f - target) <= max(abs(target) * 0.004, 0.05):
                break
            if (f < target) == increasing:
                a = mid
            else:
                b = mid
        self.set_raw(t, d, idx, best[0])
        return self.display_of(t, d, idx)


def main():
    plan = json.load(open(sys.argv[1], encoding="utf-8"))
    live = Live()
    failures = 0
    for step in plan:
        t, d, name = step["t"], step["d"], step["p"]
        try:
            p = live.find(t, d, name)
            if "item" in step:
                items = p.get("value_items") or []
                if step["item"] not in items:
                    raise ValueError(f"{step['item']!r} not in {items}")
                live.set_raw(t, d, p["index"], float(p["min"]) + items.index(step["item"]))
                shown = live.display_of(t, d, p["index"])
            elif "raw" in step:
                live.set_raw(t, d, p["index"], float(step["raw"]))
                shown = live.display_of(t, d, p["index"])
            else:
                shown = live.set_display(t, d, p, float(step["display"]))
            print(f"OK   t{t:<2} d{d} {name:24s} -> {shown}")
        except Exception as e:  # noqa: BLE001
            failures += 1
            print(f"FAIL t{t:<2} d{d} {name:24s} : {e}")
    print(f"{len(plan) - failures}/{len(plan)} reglages appliques")


if __name__ == "__main__":
    main()
