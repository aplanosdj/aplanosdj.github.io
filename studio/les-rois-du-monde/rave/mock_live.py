#!/usr/bin/env python3
"""Rave Edit: test double of the AbletonMCP remote script, for rig.py (no Live needed).

    python3 mock_live.py [--port 9877] [--scratch] [--plain-returns] [--no-each]
        serves until Ctrl+C; with --port 9877 the command line of live.py talks to it
        (`python3 live.py info`, `python3 live.py catalogue OUT.json "Simpler" ...` with --scratch).
    from mock_live import MockLive
        m = MockLive(); m.start(); Live(port=m.port) ...; m.stop()

What it is: a TCP server on 127.0.0.1 speaking the JSON protocol live.py expects (one JSON object in,
one out; command `aplanos_lom` with ops get / set / call / dir / each; paths with `[n]` and `{NAME}`
selectors, `{"ref": path}` arguments). It holds a fake song: the 24 tracks of SPEC.md section 4 (20 MIDI,
4 audio), three return tracks and the master, all without devices. `insert_device(name[, index])` creates
a fake device from the table DEVICES below; `delete_device(i)`, Simpler `replace_sample(path)`, and the
mixer volume / panning / sends work like the Live objects rig.py uses.

WHAT IT PROVES AND WHAT IT DOES NOT. The parameter names, ranges, value items and display formats in
DEVICES are my own best knowledge of Live 12.4, written in the Linux container without access to Live.
They are NOT a copy of Live's. A green self-test therefore proves the logic of rig.py (walking the
table, display search through `str_for_value`, error collection, skip / --only / --rebuild / --update,
the report) and nothing about the real names: those are checked on the Mac with
`live.py catalogue` + `rig.py --check`.

Behaviour copied from the remote script (rois_patch_lom.py, patch_lom_ref.py): objects come back as
"Type<name>", nested sequences as "<seq n>", a failing op gives {"ok": false, "error": ...} without
failing the command. Behaviour assumed for Live: a return track named HALL has the LOM name "A-HALL"
(switch off with plain_returns=True); setting a disabled parameter or a value outside min..max raises;
a parameter with value items stores whole numbers.

For the tests the server counts what it is asked to change: `mutations` (every set / changing call, with
the track it belongs to) and `violations` (changes outside the devices and the mixer of a track, which
rig.py must never make: transport, tempo, track names, tracks, clips).
"""
import json
import math
import re
import socket
import socketserver
import sys
import threading
from pathlib import Path

# SPEC.md section 4, in order.
TRACKS = [("KICK", "midi"), ("CLAP", "midi"), ("HAT OFF", "midi"), ("HAT 16", "midi"), ("RIDE", "midi"),
          ("CRASH", "midi"), ("ROLL", "midi"), ("PERC", "midi"), ("BASS OFF", "midi"), ("BASS OCT", "midi"),
          ("ACID", "midi"), ("LEAD", "midi"), ("STAB m", "midi"), ("STAB M", "midi"), ("HOOVER", "midi"),
          ("ARP", "midi"), ("PAD", "midi"), ("RISER", "midi"), ("IMPACT", "midi"), ("NOISE", "midi"),
          ("VOX REFRAIN", "audio"), ("VOX HOOK A", "audio"), ("VOX HOOK B", "audio"), ("VOX FX", "audio")]
RETURNS = ["HALL", "DELAY", "PLATE"]


# ---------------------------------------------------------------------------- display formats
def f_hz(v):
    if v < 10:
        return "%.2f Hz" % v
    if v < 100:
        return "%.1f Hz" % v
    if v < 1000:
        return "%.0f Hz" % v
    return "%.2f kHz" % (v / 1000.0)


def f_ms(v):
    if v < 10:
        return "%.2f ms" % v
    if v < 100:
        return "%.1f ms" % v
    if v < 1000:
        return "%.0f ms" % v
    return "%.2f s" % (v / 1000.0)


def f_db(v):
    return "-inf dB" if v is None else "%.1f dB" % v


def fader_db(raw, top):
    """Mixer fader: raw 0..1, two straight pieces, -inf at the bottom (top = +6 volume, 0 send)."""
    if raw <= 1e-4:
        return None
    if raw >= 0.4:
        return top - (1.0 - raw) * 40.0
    return top - 24.0 - (0.4 - raw) * 115.0


# ---------------------------------------------------------------------------- parameters
class Param:
    _settable = ("value",)

    def __init__(self, name, lo, hi, default, show, items=None, whole=False, enabled=None):
        self.name = name
        self.original_name = name
        self.min, self.max = float(lo), float(hi)
        self.value = float(default)
        self.default_value = float(default)
        self.value_items = list(items or [])
        self.is_quantized = bool(items)
        self.automation_state = 0
        self._show, self._whole, self._enabled, self._device = show, whole or bool(items), enabled, None

    @property
    def is_enabled(self):
        return True if self._enabled is None or self._device is None else bool(self._enabled(self._device))

    def str_for_value(self, v):
        return self._show(float(v))

    def _set_value(self, v):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise TypeError("value of %r must be a number" % self.name)
        if not self.is_enabled:
            raise RuntimeError("parameter %r is disabled in this state of the device" % self.name)
        if not self.min - 1e-9 <= v <= self.max + 1e-9:
            raise ValueError("Invalid value %r for %r (%r .. %r)" % (v, self.name, self.min, self.max))
        self.value = float(round(v)) if self._whole else float(v)


# Each helper returns a factory, so every device gets its own Param objects.
def lin(name, lo, hi, default, unit="", dec=1, **kw):
    fmt = "%%.%df%s" % (dec, (" " + unit.replace("%", "%%")) if unit else "")
    return lambda: Param(name, lo, hi, default, lambda v: fmt % v, **kw)


def whole(name, lo, hi, default, unit="", **kw):
    return lambda: Param(name, lo, hi, default, lambda v: "%d %s" % (round(v), unit), whole=True, **kw)


def expo(name, dlo, dhi, default, show, **kw):
    """raw 0..1, displayed value dlo * (dhi / dlo) ** raw: frequencies and times (non-linear display)."""
    raw = math.log(default / dlo) / math.log(dhi / dlo)
    return lambda: Param(name, 0.0, 1.0, raw, lambda v: show(dlo * (dhi / dlo) ** v), **kw)


def hz(name, lo, hi, default, **kw):
    return expo(name, lo, hi, default, f_hz, **kw)


def ms(name, lo, hi, default, **kw):
    return expo(name, lo, hi, default, f_ms, **kw)


def cube(name, top_ms, default_raw=0.0, **kw):
    """raw 0..1, time = top * raw ** 3 (starts at 0 ms)."""
    return lambda: Param(name, 0.0, 1.0, default_raw, lambda v: f_ms(top_ms * v ** 3), **kw)


def gain(name, default_raw=1.0, top=0.0, **kw):
    """raw 0..1, level = top + 20 log10(raw), -inf at 0 (non-linear display with an 'inf' end)."""
    return lambda: Param(name, 0.0, 1.0, default_raw,
                         lambda v: f_db(None if v <= 1e-5 else top + 20.0 * math.log10(v)), **kw)


def ratio(name, default_raw=0.5, **kw):
    """raw 0..1, ratio 1 / (1 - raw) : 1, 'inf : 1' at the top."""
    return lambda: Param(name, 0.0, 1.0, default_raw,
                         lambda v: "inf : 1" if v >= 1 - 1e-6 else "%.2f : 1" % (1.0 / (1.0 - v)), **kw)


def enum(name, items, default=0, **kw):
    return lambda: Param(name, 0, len(items) - 1, default,
                         lambda v: items[int(round(min(max(v, 0), len(items) - 1)))], items=items, **kw)


def sw(name, default=False, **kw):
    return enum(name, ["Off", "On"], 1 if default else 0, **kw)


def pan(name="Pan"):
    def show(v):
        n = int(round(abs(v) * 50))
        return "C" if n == 0 else "%d%s" % (n, "L" if v < 0 else "R")
    return lambda: Param(name, -1.0, 1.0, 0.0, show)


ONE_SHOT = lambda d: d._props.get("playback_mode") == 1      # noqa: E731  Simpler states
CLASSIC = lambda d: d._props.get("playback_mode") == 0       # noqa: E731


# Name of EQ Eight's Q in "N <EQ_Q> A". The mock's own guess is "Resonance"; Live 12.4.16 shows "N Q A"
# (scratchpad rave/auto/params_live_12_4.md). A test sets mock_live.EQ_Q = "Q" before the devices are inserted.
EQ_Q = "Resonance"


def eq_band(n):
    types = ["High Pass 48dB", "High Pass 12dB", "Low Shelf", "Bell", "Notch", "High Shelf", "Low Pass 12dB",
             "Low Pass 48dB"]
    freq = [80, 120, 400, 1000, 2500, 5000, 7500, 12000][n - 1]
    return [sw("%d Filter On A" % n, n <= 4), enum("%d Filter Type A" % n, types, 3),
            hz("%d Frequency A" % n, 10, 22000, freq), lin("%d Gain A" % n, -15, 15, 0, "dB", 2),
            lambda: lin("%d %s A" % (n, EQ_Q), 0.1, 18, 0.71, "", 2)()]     # EQ_Q read when the device is made


WAVES = ["Sine", "Triangle", "Shark Tooth", "Saw Up", "Saw Down", "Square", "Random", "Wander", "S&H"]
SYNC_RATES = ["1/64", "1/48", "1/32", "1/24", "1/16", "1/12", "1/8", "1/6", "3/16", "1/4", "5/16", "1/3", "3/8",
              "1/2", "3/4", "1", "1.5", "2", "3", "4", "6", "8"]
FILTERS = ["Lowpass", "Highpass", "Bandpass", "Notch", "Morph"]


def wt_osc(n, on):
    return [sw("Osc %d On" % n, on), whole("Osc %d Transp" % n, -24, 24, 0, "st"),
            lin("Osc %d Detune" % n, -50, 50, 0, "ct", 0), lin("Osc %d Pos" % n, 0, 1, 0, "", 2),
            gain("Osc %d Gain" % n, 0.5, 6.0), lin("Osc %d Effect 1" % n, 0, 1, 0, "", 2)]


def env(prefix, names=("Attack", "Decay", "Sustain", "Release"), sustain_db=True, **kw):
    a, d, s, r = names
    return [ms("%s %s" % (prefix, a), 0.1, 20000, 1.0, **kw), ms("%s %s" % (prefix, d), 1, 60000, 600, **kw),
            (gain("%s %s" % (prefix, s), 1.0, **kw) if sustain_db else lin("%s %s" % (prefix, s), 0, 1, 0.7, "", 2)),
            ms("%s %s" % (prefix, r), 1, 60000, 50, **kw)]


# native device name: (class_name, instrument?, parameter factories, {property: (default, check)})
DEVICES = {
    "Simpler": ("OriginalSimpler", True, [
        sw("Snap", True), whole("Transpose", -48, 48, 0, "st"), lin("Detune", -50, 50, 0, "ct", 0),
        lin("Volume", -36, 36, -12, "dB"), pan(), lin("Spread", 0, 100, 0, "%", 0),
        lin("Vol < Vel", 0, 100, 35, "%", 0), enum("Glide Mode", ["Off", "Portamento", "Glide"]),
        ms("Glide Time", 5, 5000, 50),
        enum("Trigger Mode", ["Trigger", "Gate"], enabled=ONE_SHOT), cube("Fade In", 2000, enabled=ONE_SHOT),
        cube("Fade Out", 2000, 0.1, enabled=ONE_SHOT)]
        + env("Ve", enabled=CLASSIC)
        + [lin("S Start", 0, 100, 0, "%"), lin("S Length", 0, 100, 100, "%"), sw("S Loop On"),
           sw("Filter On"), enum("Filter Type", FILTERS), hz("Filter Freq", 30, 22000, 22000),
           lin("Filter Res", 0, 125, 0, "%", 0), sw("Fe On"), sw("Pe On"), sw("L On")],
        {"playback_mode": (0, lambda v: v in (0, 1, 2)), "voices": (6, lambda v: 1 <= v <= 32),
         "retrigger": (True, lambda v: isinstance(v, bool))}),
    "Wavetable": ("InstrumentVector", True,
                  wt_osc(1, True) + wt_osc(2, False)
                  + [sw("Sub On"), gain("Sub Gain", 0.5), sw("Flt 1 On", True), enum("Flt 1 Type", FILTERS),
                     enum("Flt 1 Slope", ["12", "24"], 1), hz("Flt 1 Freq", 20, 20000, 20000),
                     lin("Flt 1 Res", 0, 125, 0, "%", 0), lin("Flt 1 Drive", 0, 24, 0, "dB"), sw("Flt 2 On")]
                  + env("Amp") + env("Env 2")
                  + [hz("LFO 1 Rate", 0.01, 30, 1.0), lin("Unison Amount", 0, 100, 30, "%", 0),
                     ms("Glide", 0.1, 5000, 0.1), lin("Volume", -36, 12, -9, "dB"),
                     whole("Transpose", -24, 24, 0, "st")],
                  {"unison_mode": (0, lambda v: v in range(7)), "unison_voice_count": (3, lambda v: 2 <= v <= 8),
                   "mono_poly": (1, lambda v: v in (0, 1)), "poly_voices": (6, lambda v: 0 <= v <= 6),
                   "filter_routing": (0, lambda v: v in (0, 1, 2))}),
    "Drift": ("Drift", True, [
        sw("Osc 1 On", True), enum("Osc 1 Wave", ["Sine", "Triangle", "Shark Tooth", "Saturated", "Saw", "Pulse",
                                                 "Rectangle"], 4), whole("Osc 1 Oct", -2, 3, 0),
        lin("Osc 1 Shape", 0, 1, 0, "", 2), gain("Osc 1 Gain", 0.5, 6.0),
        sw("Osc 2 On", True), enum("Osc 2 Wave", ["Sine", "Triangle", "Saturated", "Saw", "Rectangle"], 0),
        whole("Osc 2 Oct", -3, 2, -1), lin("Osc 2 Detune", -7, 7, 0, "st", 2), gain("Osc 2 Gain", 0.5, 6.0),
        sw("Noise On"), gain("Noise Gain", 0.5, 6.0),
        lin("Pitch Mod Amt 1", -100, 100, 0, "%", 0), lin("Pitch Mod Amt 2", -100, 100, 0, "%", 0),
        enum("LP Type", ["I", "II"]), hz("LP Freq", 20, 20000, 20000), lin("LP Res", 0, 1.01, 0, "", 2),
        lin("LP Mod Amt 1", -1, 1, 0.5, "", 2), lin("LP Mod Amt 2", -1, 1, 0, "", 2), hz("HP Freq", 10, 2000, 10)]
        + env("Env 1", sustain_db=False) + env("Env 2", sustain_db=False)
        + [hz("LFO Rate", 0.17, 1700, 0.4), ms("Glide Time", 0.1, 2000, 0.1), sw("Legato"),
           lin("Drift", 0, 1, 0.07, "", 2), lin("Volume", -36, 6, -12, "dB"), whole("Transpose", -48, 48, 0, "st")],
        {"voice_mode_index": (0, lambda v: v in (0, 1, 2, 3)), "voice_count_index": (1, lambda v: 0 <= v <= 5),
         "pitch_bend_range": (2, lambda v: 0 <= v <= 12)}),
    "EQ Eight": ("Eq8", False,
                 [x for n in range(1, 9) for x in eq_band(n)]
                 + [lin("Scale", -200, 200, 100, "%", 0), lin("Output Gain", -12, 12, 0, "dB"), sw("Adaptive Q", True)],
                 {"global_mode": (0, lambda v: v in (0, 1, 2)), "oversample": (False, lambda v: isinstance(v, bool))}),
    "Saturator": ("Saturator", False, [
        lin("Drive", -36, 36, 0, "dB"),
        enum("Type", ["Analog Clip", "Soft Sine", "Medium Curve", "Hard Curve", "Sinoid Fold", "Digital Clip",
                      "Waveshaper"]),
        lin("Output", -36, 0, 0, "dB"), lin("Dry/Wet", 0, 100, 100, "%", 0), sw("Soft Clip"), sw("Color"),
        hz("Base", 20, 1000, 200), lin("Depth", -12, 12, 0, "dB")], {}),
    "Drum Buss": ("DrumBuss", False, [
        lin("Drive", 0, 100, 0, "%", 0), enum("Drive Type", ["Soft", "Medium", "Hard"]),
        lin("Crunch", 0, 100, 0, "%", 0), hz("Damping Freq", 500, 20000, 20000),
        lin("Transients", -1, 1, 0, "", 2), lin("Boom Amt", 0, 100, 0, "%", 0), hz("Boom Freq", 30, 90, 50),
        lin("Boom Decay", 0, 100, 100, "%", 0), sw("Boom Audition"), sw("Compressor On"),
        lin("Trim", -24, 0, 0, "dB"), lin("Output Gain", -24, 12, 0, "dB"), lin("Dry/Wet", 0, 100, 100, "%", 0)], {}),
    "Compressor": ("Compressor2", False, [
        lin("Threshold", -70, 6, 0, "dB"), ratio("Ratio", 0.75), ms("Attack", 0.01, 1000, 2.0),
        ms("Release", 1, 3000, 50), lin("Knee", 0, 18, 6, "dB"), lin("Output Gain", -36, 36, 0, "dB"),
        sw("Makeup"), enum("Model", ["Peak", "RMS", "Expand"]), enum("LookAhead", ["0 ms", "1 ms", "10 ms"]),
        lin("Dry/Wet", 0, 100, 100, "%", 0), sw("S/C On")], {}),
    "Glue Compressor": ("GlueCompressor", False, [
        lin("Threshold", -40, 0, 0, "dB"), enum("Ratio", ["2", "4", "10"], 1),
        enum("Attack", [".01", ".1", ".3", "1", "3", "10", "30"], 2),
        enum("Release", [".1", ".2", ".4", ".6", ".8", "1.2", "A"], 2), lin("Makeup", 0, 20, 0, "dB"),
        lin("Range", -70, 0, -70, "dB"), lin("Dry/Wet", 0, 100, 100, "%", 0), sw("Peak Clip In"), sw("S/C On")], {}),
    "Limiter": ("Limiter", False, [
        lin("Gain", -24, 24, 0, "dB"), lin("Ceiling", -24, 0, -0.3, "dB"), ms("Release", 0.01, 3000, 300),
        sw("Auto", True), enum("Lookahead", ["1.5 ms", "3 ms", "6 ms"], 1),
        enum("Mode", ["Standard", "Soft Clip", "True Peak"])], {}),
    "Utility": ("StereoGain", False, [
        lin("Gain", -35, 35, 0, "dB"), lin("Stereo Width", 0, 400, 100, "%", 0), sw("Mono"), sw("Bass Mono"),
        hz("Bass Freq", 50, 500, 120), pan("Balance"), sw("Mute"), sw("DC Filter")], {}),
    "Auto Pan-Tremolo": ("AutoPan2", False, [
        enum("Mode", ["Panning", "Tremolo"]), lin("Amount", 0, 100, 50, "%", 0), enum("Waveform", WAVES),
        lin("Shape", -100, 100, 0, "%", 0), enum("Time Mode", ["Free", "Synced", "Triplet", "Dotted", "16th"], 1),
        hz("Rate", 0.01, 40, 1.0), enum("Sync Rate", SYNC_RATES, 6), lin("Phase Offset", 0, 360, 0, "°", 0),
        lin("Stereo Phase", 0, 360, 180, "°", 0), sw("Invert"), cube("Attack Time", 1000),
        lin("Dyn Freq Mod", -100, 100, 0, "%", 0), sw("Harmonic"), sw("Vintage")], {}),
    "Auto Filter": ("AutoFilter2", False, [
        enum("Filter Type", ["Low-pass", "High-pass", "Band-pass", "Notch", "Morph"]),
        hz("Frequency", 20, 20000, 20000), lin("Resonance", 0, 100, 0, "%", 0), enum("Slope", ["12 dB", "24 dB"]),
        lin("Drive", 0, 24, 0, "dB"), lin("Dry/Wet", 0, 100, 100, "%", 0)], {}),
    "Chorus-Ensemble": ("Chorus2", False, [
        enum("Mode", ["Chorus", "Ensemble", "Vibrato"]), hz("Rate", 0.01, 15, 0.9), lin("Amount", 0, 100, 50, "%", 0),
        lin("Feedback", 0, 99, 0, "%", 0), sw("Feedback Inv"), lin("Output Gain", -12, 12, 0, "dB"),
        lin("Warmth", 0, 100, 0, "%", 0), lin("Width", 0, 200, 100, "%", 0), lin("Dry/Wet", 0, 100, 50, "%", 0),
        sw("HPF Enabled"), hz("HPF Frequency", 20, 2000, 20)], {}),
    "Reverb": ("Reverb", False, [
        ms("Predelay", 0.5, 250, 2.5), sw("In LowCut On", True), sw("In HighCut On", True),
        hz("In Filter Freq", 50, 18000, 830), lin("In Filter Width", 0.5, 9, 5.85, "", 2),
        ms("Decay Time", 200, 60000, 1200), lin("Room Size", 0.22, 500, 100, "", 2),
        lin("Stereo Image", 0, 120, 100, "", 2), sw("Chorus On", True), lin("Diffusion", 0.1, 96, 60, "%"),
        lin("Reflect Level", -30, 6, 0, "dB"), lin("Diffuse Level", -30, 6, 0, "dB"),
        lin("Dry/Wet", 0, 100, 55, "%", 0), sw("Freeze On")], {}),
    "Delay": ("Delay", False, [
        sw("Link"), sw("Ping Pong"), sw("L Sync", True), sw("R Sync", True), ms("L Time", 1, 5000, 100),
        ms("R Time", 1, 5000, 100), enum("L 16th", ["1", "2", "3", "4", "5", "6", "8", "16"], 2),
        enum("R 16th", ["1", "2", "3", "4", "5", "6", "8", "16"], 3), lin("L Offset", -33.3, 33.3, 0, "%"),
        lin("Feedback", 0, 95, 50, "%", 0), sw("Freeze"), sw("Filter On", True), hz("Filter Freq", 50, 18000, 1000),
        lin("Filter Width", 0.5, 9, 9, "", 2), lin("Dry/Wet", 0, 100, 50, "%", 0)], {}),
}


# ---------------------------------------------------------------------------- song objects
class Sample:
    _settable = ("start_marker", "end_marker", "warping", "gain")

    def __init__(self, path):
        self.file_path = str(path)
        self.name = Path(path).name
        self.length = 88200                  # frames: every fake file is 2 s at 44.1 kHz
        self.sample_rate = 44100
        self.start_marker, self.end_marker = 0, self.length
        self.warping = True                  # so that switching it off is a real change
        self.gain = 0.4

    def _check(self, attr, v):
        if attr in ("start_marker", "end_marker"):
            if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= self.length:
                raise ValueError("%s must be a whole number of frames in 0..%d, got %r" % (attr, self.length, v))
        if attr == "warping" and not isinstance(v, bool):
            raise TypeError("warping must be a bool")


class Device:
    def __init__(self, native):
        cls, self._instrument, makers, props = DEVICES[native]
        self.name = native
        self.class_name = cls
        self.class_display_name = native
        self.is_active = True
        self._props = {k: d for k, (d, _) in props.items()}
        self._checks = {k: c for k, (_, c) in props.items()}
        self.parameters = [sw("Device On", True)()] + [mk() for mk in makers]
        for p in self.parameters:
            p._device = self
        self._sample = None
        if native == "Simpler":
            self.replace_sample = self._replace_sample

    def __getattr__(self, attr):             # properties of the device class, and Simpler's sample
        if attr.startswith("_"):
            raise AttributeError(attr)
        if attr in self._props:
            return self._props[attr]
        if attr == "sample" and self.class_name == "OriginalSimpler":
            if self._sample is None:
                raise AttributeError("the Simpler holds no sample")
            return self._sample
        raise AttributeError("'%s' object has no attribute '%s'" % (self.class_name, attr))

    def _replace_sample(self, path):
        if not Path(str(path)).is_file():
            raise RuntimeError("could not load %r" % (path,))
        self._sample = Sample(path)

    def _setattr(self, attr, v):
        if attr == "name":
            self.name = str(v)
        elif attr in self._props:
            if not self._checks[attr](v):
                raise ValueError("invalid value %r for %s.%s" % (v, self.class_name, attr))
            self._props[attr] = v
        else:
            raise AttributeError("'%s' object has no settable attribute '%s'" % (self.class_name, attr))


class Mixer:
    def __init__(self, n_sends):
        self.name = "Mixer"
        self.volume = Param("Track Volume", 0, 1, 0.85, lambda v: f_db(fader_db(v, 6.0)))
        self.panning = pan("Track Panning")()
        self.sends = [Param("Send %s" % "ABCDEFGHIJKL"[i], 0, 1, 0.0, lambda v: f_db(fader_db(v, 0.0)))
                      for i in range(n_sends)]


class Track:
    _settable = ("name", "mute", "solo")     # allowed by the object; rig.py must never use them

    def __init__(self, name, kind, n_sends):
        self.name = name
        self.devices = []
        self.mixer_device = Mixer(n_sends)
        self.has_midi_input = kind == "midi"
        self.has_audio_input = kind == "audio"
        self.mute = self.solo = False
        self._kind = kind

    def insert_device(self, device_name, index=None):
        if device_name not in DEVICES:
            raise ValueError("insert_device: no native device named %r" % (device_name,))
        dev = Device(device_name)
        if dev._instrument and self._kind != "midi":
            raise RuntimeError("insert_device: %r is an instrument and %r is not a MIDI track" % (device_name, self.name))
        if dev._instrument and any(d._instrument for d in self.devices):
            raise RuntimeError("insert_device: %r already has an instrument" % self.name)
        at = len(self.devices) if index is None else int(index)
        if not 0 <= at <= len(self.devices):
            raise IndexError("insert_device: index %r out of range" % (index,))
        self.devices.insert(at, dev)
        return dev

    def delete_device(self, index):
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(self.devices):
            raise IndexError("delete_device: index %r out of range" % (index,))
        del self.devices[index]


class Song:
    _settable = ("tempo", "is_playing", "record_mode")

    def __init__(self, plain_returns=False, scratch=False):
        self.name = "mock song"
        self.tempo = 155.0
        self.is_playing = False
        self.record_mode = False
        self.file_path = ""
        n = len(RETURNS)
        self.tracks = [Track(nm, kind, n) for nm, kind in TRACKS]
        if scratch:
            self.tracks.append(Track("SCRATCH", "midi", n))
        self.return_tracks = [Track(nm if plain_returns else "%s-%s" % ("ABC"[i], nm), "return", n)
                              for i, nm in enumerate(RETURNS)]
        self.master_track = Track("Main", "master", 0)

    def start_playing(self):
        self.is_playing = True

    def stop_playing(self):
        self.is_playing = False


class App:
    def __init__(self):
        self.name = "mock app"
        self.current_dialog_message = ""

    def get_major_version(self):
        return 12


# ---------------------------------------------------------------------------- the command
TRACK_RE = r"song\.(?:tracks\[\d+\]|tracks\{[^{}]*\}|return_tracks\[\d+\]|return_tracks\{[^{}]*\}|master_track)"
ALLOWED = re.compile(r"^(" + TRACK_RE + r")\.(?:insert_device|delete_device|devices\[\d+\]\..+|"
                     r"mixer_device\.(?:volume|panning|sends\[\d+\])\.value)$")
READ_ONLY_CALLS = ("str_for_value", "get_major_version")
PART = re.compile(r"^([A-Za-z][A-Za-z_0-9]*)((?:\[-?\d+\]|\{[^{}]*\})*)$")


def split_path(path):
    parts, cur, depth = [], "", 0
    for ch in path:
        depth += (ch == "{") - (ch == "}")
        if ch == "." and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    return parts + [cur]


def jsonable(v, deep=0, top=True):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, (list, tuple)):
        if top or deep > 0:
            return [jsonable(x, deep - (0 if top else 1), False) for x in v]
        return "<seq %d>" % len(v)
    return "%s<%s>" % (type(v).__name__, getattr(v, "name", ""))


class MockLive:
    def __init__(self, plain_returns=False, scratch=False, each=True, port=0):
        self.song = Song(plain_returns, scratch)
        self.app = App()
        self.each = each                     # False: behaves like a remote script without patch_lom_ref.py
        self.mutations = []                  # (track name, "set" | "call", path)
        self.violations = []                 # changes rig.py is not allowed to make
        self.ops = 0
        self.port = port
        self._lock = threading.Lock()
        self._server = None

    # ------------------------------------------------------------------ paths
    def step(self, obj, part):
        m = PART.match(part)
        if not m or m.group(1).startswith("_"):
            raise ValueError("bad path element: " + part)
        obj = getattr(obj, m.group(1))
        for sel in re.findall(r"\[-?\d+\]|\{[^{}]*\}", m.group(2)):
            seq = list(obj)
            if sel[0] == "[":
                obj = seq[int(sel[1:-1])]
            else:
                key = sel[1:-1]
                hits = [x for x in seq if getattr(x, "name", None) == key]
                if not hits:
                    hits = [x for x in seq if getattr(x, "display_name", None) == key]
                if len(hits) != 1:
                    raise ValueError("%d matches for {%s}" % (len(hits), key))
                obj = hits[0]
        return obj

    def resolve(self, path):
        parts = split_path(path)
        if parts[0] not in ("song", "app"):
            raise ValueError("a path starts with song or app: " + path)
        obj = self
        for part in parts:
            obj = self.step(obj, part)
        return obj

    def deref(self, v):
        if isinstance(v, dict) and list(v.keys()) == ["ref"]:
            return self.resolve(v["ref"])
        if isinstance(v, list):
            return [self.deref(x) for x in v]
        return v

    def note_change(self, kind, path):
        m = ALLOWED.match(path)
        if not m:
            self.violations.append("%s %s" % (kind, path))
            self.mutations.append(("?", kind, path))
            return
        try:
            name = self.resolve(m.group(1)).name
        except Exception:
            name = "?"
        self.mutations.append((name, kind, path))

    # ------------------------------------------------------------------ ops
    def op(self, op):
        self.ops += 1
        try:
            op = dict(op)
            deep = int(op.get("deep", 0))
            if "each" in op:
                if not self.each:
                    raise ValueError("unknown op: " + json.dumps(op))
                rows = []
                for x in list(self.resolve(op["each"])):
                    row = {}
                    for a in op.get("attrs", ["name"]):
                        try:
                            row[a] = jsonable(getattr(x, a))
                        except Exception:
                            row[a] = None
                    if op.get("str"):
                        for key, src in (("display", "value"), ("display_min", "min"), ("display_max", "max"),
                                         ("display_default", "default_value")):
                            try:
                                row[key] = x.str_for_value(getattr(x, src))
                            except Exception:
                                row[key] = None
                    rows.append(row)
                return {"ok": True, "value": rows}
            if "get" in op:
                return {"ok": True, "value": jsonable(self.resolve(op["get"]), deep)}
            if "dir" in op:
                obj = self.resolve(op["dir"])
                names = [a for a in dir(obj) if not a.startswith("_")] + sorted(getattr(obj, "_props", {}))
                return {"ok": True, "value": sorted(set(names))}
            if "set" in op:
                parts = split_path(op["set"])
                attr = parts[-1]
                if len(parts) < 2 or not re.match(r"^[A-Za-z][A-Za-z_0-9]*$", attr):
                    raise ValueError("set needs a path that ends in an attribute: " + op["set"])
                obj = self.resolve(".".join(parts[:-1]))
                value = self.deref(op.get("value"))
                self.note_change("set", op["set"])
                if hasattr(obj, "_set_" + attr):
                    getattr(obj, "_set_" + attr)(value)
                elif hasattr(obj, "_setattr"):
                    obj._setattr(attr, value)
                elif attr in getattr(obj, "_settable", ()):
                    if hasattr(obj, "_check"):
                        obj._check(attr, value)
                    setattr(obj, attr, value)
                else:
                    raise AttributeError("'%s' object has no settable attribute '%s'" % (type(obj).__name__, attr))
                return {"ok": True, "value": jsonable(getattr(obj, attr), deep)}
            if "call" in op:
                fn = self.resolve(op["call"])
                if not callable(fn):
                    raise TypeError("not callable: " + op["call"])
                if split_path(op["call"])[-1] not in READ_ONLY_CALLS:
                    self.note_change("call", op["call"])
                return {"ok": True, "value": jsonable(fn(*self.deref(op.get("args", []))), deep)}
            raise ValueError("unknown op: " + json.dumps(op))
        except Exception as e:               # like the remote script: the op fails, the command goes on
            return {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}

    def handle(self, msg):
        with self._lock:
            kind = msg.get("type")
            if kind == "aplanos_lom":
                ops = (msg.get("params") or {}).get("ops", [])
                return {"status": "success", "result": {"results": [self.op(o) for o in ops]}}
            return {"status": "error", "message": "Unknown command: %s" % kind}

    # ------------------------------------------------------------------ server
    def start(self):
        mock = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                buf = b""
                while True:
                    try:
                        chunk = self.request.recv(1 << 16)
                    except OSError:
                        return
                    if not chunk:
                        return
                    buf += chunk
                    try:
                        msg = json.loads(buf.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        continue             # the object is not complete yet
                    buf = b""
                    self.request.sendall(json.dumps(mock.handle(msg)).encode("utf-8"))

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self._server = Server(("127.0.0.1", self.port), Handler)
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def stop(self):
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    # ------------------------------------------------------------------ helpers for the tests
    def track(self, name):
        if name == "MASTER":
            return self.song.master_track
        for t in self.song.tracks + self.song.return_tracks:
            if t.name == name or (len(t.name) > 2 and t.name[1] == "-" and t.name[2:] == name):
                return t
        raise KeyError(name)

    def changed_tracks(self, since=0):
        return sorted({m[0] for m in self.mutations[since:]})


def main():
    a = sys.argv[1:]
    if "-h" in a or "--help" in a:
        print(__doc__)
        return 0
    port = int(a[a.index("--port") + 1]) if "--port" in a else 9877
    mock = MockLive(plain_returns="--plain-returns" in a, scratch="--scratch" in a, each="--no-each" not in a,
                    port=port).start()
    print("mock Live on 127.0.0.1:%d (%d tracks, %d returns). Ctrl+C stops it." % (
        mock.port, len(mock.song.tracks), len(mock.song.return_tracks)), flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    mock.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
