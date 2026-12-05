#!/usr/bin/env python3
"""Rave Edit: record the master (and, on request, single tracks) of the open set in real time, for measurement.

    python3 record.py OUT.json [--end-bar 220] [--name "MEAS MASTER"]
    python3 record.py OUT.json --stems "KICK,NOISE,HALL" [--channel "Post Mixer"] [--prefix MEAS] [--end-bar 220]
    python3 record.py --remove [--name "MEAS MASTER"]     # remove the measurement track this script added
    python3 record.py --remove --prefix MEAS              # remove every "MEAS ..." track (stems run)

One audio track per source is added at the end of the set: "MEAS MASTER" takes Resampling; with --stems, one
"<prefix> <source>" track per named track or return track takes that track's output at --channel (default
"Post Mixer": after its devices, fader and pan; the returns it feeds are recorded as their own sources).
Monitoring is Off (the tracks play nothing while recording) and they are armed. Arrangement recording runs
from bar 1 to --end-bar with the metronome, loop and punch off; then the tracks are disarmed and muted, so
that their takes do not double the mix when the set is played. Live writes the takes in the project's
Samples/Recorded folder; their paths, start and end are read back and written to OUT.json. Nothing else in
the set is changed; the set is not saved. The takes stay on the Mac. Standard library only.
"""
import json
import re
import sys
import time

from live import Live, LiveError


def find(lv, name):
    return [i for i, n in enumerate(lv.names("song.tracks")) if n == name]


def remove(lv, name=None, prefix=None):
    names = lv.names("song.tracks")
    if prefix:
        hits = [i for i, n in enumerate(names) if n.startswith(prefix + " ")]
    else:
        hits = [i for i, n in enumerate(names) if n == name]
        if len(hits) != 1:
            raise SystemExit(f"{len(hits)} tracks named {name!r}: nothing removed")
    for i in reversed(hits):
        lv.call("song.delete_track", i)
        print("removed", names[i])


def input_type(available, source):
    """Display name of the input routing type that carries `source` (a track or a return track)."""
    if source in available:
        return source
    pat = re.compile(r"(?:\d+|[A-L])-" + re.escape(source))       # "3-KICK", "A-HALL"
    hits = [a for a in available if pat.fullmatch(a)]
    if len(hits) != 1:
        raise LiveError(f"no single input for {source!r}: {available}")
    return hits[0]


def label(x):
    """'RoutingType<A-HALL>' -> 'A-HALL' (the remote script names Live objects by type and display name)."""
    m = re.fullmatch(r"\w+<(.*)>", x) if isinstance(x, str) else None
    return m.group(1) if m else x


def add_track(lv, name, source=None, channel=None):
    n = len(lv.get("song.tracks"))
    t = f"song.tracks[{n}]"
    lv.lom([{"call": "song.create_audio_track", "args": [-1]}, {"set": f"{t}.name", "value": name}])
    if source is None:
        lv.lom([{"route": t, "kind": "input", "type": "Resampling"}])
    else:
        avail = [label(a) for a in lv.get(f"{t}.available_input_routing_types")]
        typ = input_type(avail, source)
        lv.lom([{"route": t, "kind": "input", "type": typ, **({"channel": channel} if channel else {})}])
    lv.lom([{"set": f"{t}.current_monitoring_state", "value": 2}, {"set": f"{t}.arm", "value": True}])
    got = lv.lom([{"get": f"{t}.input_routing_type"}, {"get": f"{t}.input_routing_channel"},
                  {"get": f"{t}.arm"}, {"get": f"{t}.current_monitoring_state"}])
    print(f"{name:22s} <- {label(got[0])} / {label(got[1])}  arm={got[2]} monitor={got[3]}", flush=True)
    return t


def record(lv, out_path, end_bar, tracks):
    """tracks: list of (track name, source or None for the master, channel)."""
    for name, _, _ in tracks:
        if find(lv, name):
            raise SystemExit(f"a track named {name!r} already exists: run --remove first")
    end_beat = (end_bar - 1) * 4.0
    lv.lom([{"call": "song.stop_playing"}, {"set": "song.record_mode", "value": False}])
    made = [(name, src, ch, add_track(lv, name, src, ch)) for name, src, ch in tracks]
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
    takes = []
    for name, src, ch, t in made:
        lv.lom([{"set": f"{t}.arm", "value": False}, {"set": f"{t}.mute", "value": True}])
        clips = lv.get(f"{t}.arrangement_clips")
        if len(clips) != 1:
            raise LiveError(f"{name}: {len(clips)} clips recorded")
        f, s, e = lv.lom([{"get": f"{t}.arrangement_clips[0].file_path"},
                          {"get": f"{t}.arrangement_clips[0].start_time"},
                          {"get": f"{t}.arrangement_clips[0].end_time"}])
        takes.append({"track": name, "source": src or "MASTER", "channel": ch or "Resampling", "file": f,
                      "start_beat": s, "end_beat": e})
    lv.set("song.current_song_time", 0.0)
    out = {"takes": takes, "elapsed_s": round(time.time() - t0, 1), "peak_cpu": cpu,
           "stopped_early": last < end_beat - 1}
    if len(takes) == 1:                          # the master-only format of the first version
        out.update({k: takes[0][k] for k in ("file", "start_beat", "end_beat")})
    json.dump(out, open(out_path, "w", encoding="utf-8"), indent=1)
    print(json.dumps(out, indent=1))
    return 0 if not out["stopped_early"] else 2


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 0

    def opt(key, default=None):
        return a[a.index(key) + 1] if key in a else default

    end_bar = int(opt("--end-bar", 220))
    lv = Live()
    if a[0] == "--remove":
        if "--prefix" in a:
            remove(lv, prefix=opt("--prefix"))
        else:
            remove(lv, name=opt("--name", "MEAS MASTER"))
        return 0
    if "--stems" in a:
        prefix, channel = opt("--prefix", "MEAS"), opt("--channel", "Post Mixer")
        sources = [s.strip() for s in opt("--stems").split(",") if s.strip()]
        tracks = [(f"{prefix} MASTER", None, None)] + [(f"{prefix} {s}", s, channel) for s in sources]
    else:
        tracks = [(opt("--name", "MEAS MASTER"), None, None)]
    return record(lv, a[0], end_bar, tracks)


if __name__ == "__main__":
    sys.exit(main())
