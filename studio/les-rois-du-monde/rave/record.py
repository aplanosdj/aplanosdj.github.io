#!/usr/bin/env python3
"""Rave Edit: record the master of the open set in real time, for measurement with analyze.py.

    python3 record.py OUT.json [--end-bar 220] [--name MEAS MASTER]
    python3 record.py --remove [--name MEAS MASTER]     # remove the measurement track this script added

An audio track named "MEAS MASTER" is added at the end of the set, its input set to Resampling, monitoring
Off (it plays nothing back) and armed. Arrangement recording runs from bar 1 to --end-bar with the metronome,
loop and punch off, then the track is disarmed. Live writes the take in the project's Samples/Recorded folder;
its path, start and end are read back and written to OUT.json. Nothing else in the set is changed; the set is
not saved. The take stays on the Mac. Standard library only.
"""
import json
import sys
import time

from live import Live, LiveError


def find(lv, name):
    names = lv.names("song.tracks")
    return [i for i, n in enumerate(names) if n == name]


def remove(lv, name):
    hits = find(lv, name)
    if len(hits) != 1:
        raise SystemExit(f"{len(hits)} tracks named {name!r}: nothing removed")
    lv.call("song.delete_track", hits[0])
    print("removed", name)


def record(lv, out_path, end_bar, name):
    if find(lv, name):
        raise SystemExit(f"a track named {name!r} already exists: run --remove first")
    end_beat = (end_bar - 1) * 4.0
    lv.lom([{"call": "song.stop_playing"}, {"set": "song.record_mode", "value": False}])
    n = len(lv.get("song.tracks"))
    t = f"song.tracks[{n}]"
    lv.lom([{"call": "song.create_audio_track", "args": [-1]}, {"set": f"{t}.name", "value": name}])
    lv.lom([{"route": t, "kind": "input", "type": "Resampling"}])
    lv.lom([{"set": f"{t}.current_monitoring_state", "value": 2}, {"set": f"{t}.arm", "value": True}])
    got = lv.lom([{"get": f"{t}.input_routing_type"}, {"get": f"{t}.arm"}, {"get": f"{t}.current_monitoring_state"}])
    print(f"{name} <- {got[0]}  arm={got[1]} monitor={got[2]}", flush=True)
    lv.lom([{"set": "song.metronome", "value": False}, {"set": "song.loop", "value": False},
            {"set": "song.punch_in", "value": False}, {"set": "song.punch_out", "value": False},
            {"set": "song.current_song_time", "value": 0.0}])
    time.sleep(1.0)
    lv.lom([{"set": "song.record_mode", "value": True}, {"call": "song.start_playing"}])
    t0, last, cpu = time.time(), -1.0, 0.0
    while True:
        time.sleep(2.0)
        r = lv.lom_raw([{"get": "song.current_song_time"}, {"get": "song.is_playing"},
                        {"get": "app.average_process_usage"}])
        pos = r[0]["value"]
        if r[2]["ok"] and isinstance(r[2]["value"], (int, float)):
            cpu = max(cpu, r[2]["value"])
        if int(pos // 64) != int(last // 64):
            print(f"  bar {pos / 4 + 1:6.1f}  {time.time() - t0:6.1f} s  cpu max {cpu:.2f}", flush=True)
        last = pos
        if pos >= end_beat or not r[1]["value"]:
            break
    lv.lom([{"call": "song.stop_playing"}, {"set": "song.record_mode", "value": False}])
    time.sleep(2.0)
    lv.set(f"{t}.arm", False)
    clips = lv.get(f"{t}.arrangement_clips")
    if len(clips) != 1:
        raise LiveError(f"{len(clips)} clips recorded")
    f, s, e = lv.lom([{"get": f"{t}.arrangement_clips[0].file_path"},
                      {"get": f"{t}.arrangement_clips[0].start_time"},
                      {"get": f"{t}.arrangement_clips[0].end_time"}])
    lv.set("song.current_song_time", 0.0)
    out = {"file": f, "start_beat": s, "end_beat": e, "elapsed_s": round(time.time() - t0, 1), "peak_cpu": cpu,
           "stopped_early": last < end_beat - 1}
    json.dump(out, open(out_path, "w", encoding="utf-8"), indent=1)
    print(json.dumps(out, indent=1))
    return 0 if not out["stopped_early"] else 2


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    name = a[a.index("--name") + 1] if "--name" in a else "MEAS MASTER"
    end_bar = int(a[a.index("--end-bar") + 1]) if "--end-bar" in a else 220
    lv = Live()
    if a[0] == "--remove":
        remove(lv, name)
        return 0
    return record(lv, a[0], end_bar, name)


if __name__ == "__main__":
    sys.exit(main())
