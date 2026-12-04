#!/usr/bin/env python3
"""Show or set the mix controls of the final set in the running Live, through `aplanos_lom`.

    python3 rois_balance.py --show                 # print the controls below with their displayed value
    python3 rois_balance.py settings.json          # set them, then print them again

settings.json maps a parameter path to the wanted displayed value, in the parameter's own unit:
    {"song.tracks{VOX}.mixer_device.volume": 1.5,
     "song.tracks{DRUMS}.devices{Glue Compressor}.parameters{Threshold}": -17.2}
The raw value is found from the parameter's str_for_value (batched search), so non-linear scales
(track volume, Compressor threshold) are handled like linear ones. Only the listed parameters change.
"""
import json
import re
import socket
import sys

sys.path.insert(0, "/Users/antoine.gllrd/Music/aplanos-studio")
import rois_live as L  # noqa: E402

SHOW = [
    "song.tracks{DRUMS}.devices{Glue Compressor}.parameters{Threshold}",
    "song.tracks{DRUMS}.devices{Glue Compressor}.parameters{Output}",
    "song.tracks{MUSIC}.devices{Glue Compressor}.parameters{Threshold}",
    "song.tracks{MUSIC}.devices{Glue Compressor}.parameters{Output}",
    "song.tracks{MUSIC}.devices{Compressor}.parameters{Threshold}",
    "song.tracks{DRUMS}.mixer_device.volume",
    "song.tracks{MUSIC}.mixer_device.volume",
    "song.tracks{VOX}.mixer_device.volume",
    "song.master_track.devices{EQ Eight}.parameters{4 Frequency A}",
    "song.master_track.devices{EQ Eight}.parameters{4 Gain A}",
    "song.master_track.devices{Glue Compressor}.parameters{Threshold}",
    "song.master_track.devices{Limiter}.parameters{Device On}",
    "song.master_track.devices{Limiter}.parameters{Input Gain}",
    "song.master_track.devices{Limiter}.parameters{Ceiling}",
    "song.master_track.mixer_device.volume",
]
NUM = re.compile(r"[-+]?\d*\.?\d+")


def number(s):
    s = (s or "").strip()
    if s in ("On", "Off"):
        return 1.0 if s == "On" else 0.0
    if "inf" in s:
        return -1000.0
    m = NUM.search(s)
    if not m:
        raise ValueError(f"no number in {s!r}")
    x = float(m.group())
    return x * 1000.0 if re.search(r"\d\s*k", s) else x


def connect():
    s = socket.create_connection((L.HOST, L.PORT), timeout=10)

    def lom(ops):
        res = L.send(s, "aplanos_lom", {"ops": ops})["result"]["results"]
        for op, r in zip(ops, res):
            if not r["ok"]:
                raise RuntimeError(f"{op}: {r['error']}")
        return [r["value"] for r in res]
    return lom


def shown(lom, path, v=None):
    if v is None:
        v = lom([{"get": path + ".value"}])[0]
    return v, lom([{"call": path + ".str_for_value", "args": [v]}])[0]


def show(lom, paths):
    for p in paths:
        v, s = shown(lom, p)
        auto = lom([{"get": p + ".automation_state"}])[0]
        print(f"{p:72s} {s:>12s}  (raw {v:.6g}, automation {auto})")


def set_display(lom, path, want):
    """Find the raw value whose display is `want`: 3 rounds of 101 str_for_value calls, each
    round sent as one batch (one round trip to Live) and narrowed to the bracket around `want`."""
    lo, hi = lom([{"get": path + ".min"}, {"get": path + ".max"}])
    best = None
    for _ in range(3):
        vs = [lo + (hi - lo) * i / 100.0 for i in range(101)]
        fs = [number(x) for x in lom([{"call": path + ".str_for_value", "args": [v]} for v in vs])]
        if _ == 0 and not min(fs) - 1e-9 <= want <= max(fs) + 1e-9:
            raise ValueError(f"{path}: {want} outside [{min(fs)}, {max(fs)}]")
        i = min(range(101), key=lambda k: (abs(fs[k] - want), k))
        best = vs[i]
        j = [k for k in range(100) if min(fs[k], fs[k + 1]) - 1e-9 <= want <= max(fs[k], fs[k + 1]) + 1e-9]
        if not j:
            break
        lo, hi = vs[j[0]], vs[j[0] + 1]
    if lom([{"get": path + ".automation_state"}])[0] != 0:
        raise ValueError(f"{path} is automated: setting it would be overridden")
    lom([{"set": path + ".value", "value": best}])
    print(f"set {path}: {shown(lom, path)[1]} (wanted {want})", flush=True)


def main():
    lom = connect()
    if sys.argv[1] == "--show":
        show(lom, SHOW + sys.argv[2:])
        print("master devices:", lom([{"get": "song.master_track.devices"}])[0])
        return
    settings = json.load(open(sys.argv[1], encoding="utf-8"))
    for path, want in settings.items():
        set_display(lom, path, float(want))
    show(lom, list(settings))


if __name__ == "__main__":
    main()
