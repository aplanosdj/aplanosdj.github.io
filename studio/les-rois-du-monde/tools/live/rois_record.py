#!/usr/bin/env python3
"""Record the arrangement in real time inside Live, through the AbletonMCP `aplanos_lom` command.

    python3 rois_record.py --probe                     # list the input sources a new audio track offers
    python3 rois_record.py plan.json out.json          # record, write the recorded file paths to out.json
    python3 rois_record.py --delete PREFIX             # delete the tracks whose name starts with PREFIX

plan.json: {"prefix": "MEAS", "end_beat": 1032, "sources": [["MASTER", "Resampling", null],
            ["DRUMS PRE", "DRUMS", "Pre FX"], ...]}
For each source an audio track "<prefix> <name>" is added at the end of the set, its input set to
the source, monitoring Off (it plays nothing back, so nothing is fed twice), and armed. Arrangement
recording then runs from bar 1 to `end_beat` with the metronome and the arrangement loop off.
Live writes the takes in the project's Samples/Recorded folder; their paths are read back from the
new clips. Nothing else in the set is changed.
"""
import json
import socket
import sys
import time

sys.path.insert(0, "/Users/antoine.gllrd/Music/aplanos-studio")
import rois_live as L  # noqa: E402


def connect():
    s = socket.create_connection((L.HOST, L.PORT), timeout=10)

    def lom(ops, strict=True):
        res = L.send(s, "aplanos_lom", {"ops": ops})["result"]["results"]
        if strict:
            for op, r in zip(ops, res):
                if not r["ok"]:
                    raise RuntimeError(f"{op}: {r['error']}")
        return res
    return s, lom


def names(lom):
    return [x.split("<", 1)[1][:-1] for x in lom([{"get": "song.tracks"}])[0]["value"]]


def probe():
    _, lom = connect()
    n = len(names(lom))
    lom([{"call": "song.create_audio_track", "args": [-1]}])
    t = f"song.tracks[{n}]"
    r = lom([{"get": f"{t}.available_input_routing_types"}, {"dir": "app"}])
    print("input types:", r[0]["value"])
    for typ in ("Resampling", "DRUMS", "KICK"):
        rr = lom([{"route": t, "kind": "input", "type": typ}], strict=False)[0]
        ch = lom([{"get": f"{t}.available_input_routing_channels"}])[0]["value"]
        print(typ, rr, "channels:", ch)
    print("app attrs:", [a for a in r[1]["value"] if "usage" in a or "cpu" in a.lower() or "process" in a])
    lom([{"call": "song.delete_track", "args": [n]}])
    print("tracks back to", len(names(lom)))


def delete(prefix):
    _, lom = connect()
    nm = names(lom)
    for i in reversed(range(len(nm))):
        if nm[i].startswith(prefix + " "):
            lom([{"call": "song.delete_track", "args": [i]}])
            print("deleted", nm[i])


def record(plan_path, out_path):
    plan = json.load(open(plan_path, encoding="utf-8"))
    prefix, end_beat = plan["prefix"], float(plan["end_beat"])
    s, lom = connect()
    if any(n.startswith(prefix + " ") for n in names(lom)):
        raise SystemExit(f"tracks named '{prefix} ...' already exist")
    lom([{"call": "song.stop_playing"}, {"set": "song.record_mode", "value": False}])
    created = []
    for name, typ, ch in plan["sources"]:
        n = len(names(lom))
        t = f"song.tracks[{n}]"
        lom([{"call": "song.create_audio_track", "args": [-1]},
             {"set": f"{t}.name", "value": f"{prefix} {name}"}])
        lom([{"route": t, "kind": "input", "type": typ, **({"channel": ch} if ch else {})}])
        lom([{"set": f"{t}.current_monitoring_state", "value": 2},
             {"set": f"{t}.arm", "value": True}])
        got = lom([{"get": f"{t}.input_routing_type"}, {"get": f"{t}.input_routing_channel"},
                   {"get": f"{t}.arm"}, {"get": f"{t}.current_monitoring_state"}])
        print(f"{prefix} {name:12s} <- {got[0]['value']} / {got[1]['value']}  arm={got[2]['value']} "
              f"monitor={got[3]['value']}")
        created.append(n)
    lom([{"set": "song.metronome", "value": False}, {"set": "song.loop", "value": False},
         {"set": "song.punch_in", "value": False}, {"set": "song.punch_out", "value": False},
         {"set": "song.current_song_time", "value": 0.0}])
    time.sleep(1.0)
    lom([{"set": "song.record_mode", "value": True}, {"call": "song.start_playing"}])
    t0 = time.time()
    peak_cpu = 0.0
    last = -1.0
    while True:
        time.sleep(2.0)
        r = lom([{"get": "song.current_song_time"}, {"get": "song.is_playing"},
                 {"get": "app.average_process_usage"}], strict=False)
        pos = r[0]["value"]
        if r[2]["ok"] and isinstance(r[2]["value"], (int, float)):
            peak_cpu = max(peak_cpu, r[2]["value"])
        if int(pos // 64) != int(last // 64):
            print(f"  bar {pos / 4 + 1:6.1f}  {time.time() - t0:6.1f} s  cpu max {peak_cpu:.2f}", flush=True)
        last = pos
        if pos >= end_beat or not r[1]["value"]:
            break
    lom([{"call": "song.stop_playing"}, {"set": "song.record_mode", "value": False}])
    time.sleep(2.0)
    out = {"elapsed_s": round(time.time() - t0, 1), "peak_cpu": peak_cpu, "takes": {}}
    for (name, _, _), n in zip(plan["sources"], created):
        t = f"song.tracks[{n}]"
        lom([{"set": f"{t}.arm", "value": False}])
        r = lom([{"get": f"{t}.arrangement_clips"}])[0]["value"]
        if len(r) != 1:
            raise RuntimeError(f"{name}: {len(r)} clips recorded")
        c = lom([{"get": f"{t}.arrangement_clips[0].file_path"},
                 {"get": f"{t}.arrangement_clips[0].start_time"},
                 {"get": f"{t}.arrangement_clips[0].end_time"}])
        out["takes"][name] = {"file": c[0]["value"], "start": c[1]["value"], "end": c[2]["value"]}
        print(f"{name:12s} {c[1]['value']:.3f}-{c[2]['value']:.3f}  {c[0]['value']}")
    lom([{"set": "song.current_song_time", "value": 0.0}])
    json.dump(out, open(out_path, "w", encoding="utf-8"), indent=1)
    print("ok:", out_path)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "--probe":
        probe()
    elif a[0] == "--delete":
        delete(a[1])
    else:
        record(a[0], a[1])
