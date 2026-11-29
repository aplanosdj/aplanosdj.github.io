"""Standard MIDI File export (one file per part, plus one multitrack file). Needs mido."""
from __future__ import annotations

import mido

TPB = 480  # ticks per beat


def _track_events(notes, channel=0):
    """notes: (pitch, start_beat, dur_beats, vel) absolute -> list of (tick, msg) sorted."""
    ev = []
    for p, b, d, v in notes:
        on = int(round(b * TPB))
        off = max(on + 1, int(round((b + d) * TPB)) - 1)   # 1 tick gap so repeated notes re-trigger
        ev.append((on, 1, mido.Message("note_on", note=int(p), velocity=max(1, min(127, int(v))), channel=channel)))
        ev.append((off, 0, mido.Message("note_off", note=int(p), velocity=64, channel=channel)))
    ev.sort(key=lambda e: (e[0], e[1]))
    return ev


def _to_track(name, notes, channel=0, end_beat=None):
    tr = mido.MidiTrack()
    tr.append(mido.MetaMessage("track_name", name=name, time=0))
    last = 0
    for tick, _, msg in _track_events(notes, channel):
        msg.time = tick - last
        tr.append(msg)
        last = tick
    end_tick = int(round(end_beat * TPB)) if end_beat is not None else last
    tr.append(mido.MetaMessage("end_of_track", time=max(0, end_tick - last)))
    return tr


def tempo_track(tempo, name, markers=(), end_beat=None):
    tr = mido.MidiTrack()
    tr.append(mido.MetaMessage("track_name", name=name, time=0))
    tr.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(tempo), time=0))
    tr.append(mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0))
    last = 0
    for beat, label in markers:
        t = int(round(beat * TPB))
        tr.append(mido.MetaMessage("marker", text=label, time=t - last))
        last = t
    end_tick = int(round(end_beat * TPB)) if end_beat is not None else last
    tr.append(mido.MetaMessage("end_of_track", time=max(0, end_tick - last)))
    return tr


def write_part(path, name, notes, tempo, end_beat, channel=0):
    f = mido.MidiFile(type=1, ticks_per_beat=TPB)
    f.tracks.append(tempo_track(tempo, "tempo", end_beat=end_beat))
    f.tracks.append(_to_track(name, notes, channel, end_beat))
    f.save(path)


def write_multitrack(path, title, parts, tempo, markers, end_beat):
    """parts: list of (name, notes, channel)."""
    f = mido.MidiFile(type=1, ticks_per_beat=TPB)
    f.tracks.append(tempo_track(tempo, title, markers, end_beat))
    for name, notes, ch in parts:
        f.tracks.append(_to_track(name, notes, ch, end_beat))
    f.save(path)


def read_back(path):
    """Notes per track as (pitch, start_beat, dur_beats, vel), for verification."""
    f = mido.MidiFile(path)
    out = {}
    for tr in f.tracks:
        name, t, open_, notes = None, 0, {}, []
        for m in tr:
            t += m.time
            if m.type == "track_name":
                name = m.name
            elif m.type == "note_on" and m.velocity > 0:
                open_[(m.note, m.channel)] = (t, m.velocity)
            elif m.type in ("note_off", "note_on"):
                k = (m.note, m.channel)
                if k in open_:
                    s, v = open_.pop(k)
                    notes.append((m.note, s / f.ticks_per_beat, (t - s) / f.ticks_per_beat, v))
        out[name] = notes
    return out, f
