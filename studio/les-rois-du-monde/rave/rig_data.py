#!/usr/bin/env python3
"""Rave Edit: the sound of the set as one table (read by rig.py, which applies it through live.py).

RIG[track] = {"chain": [device, ...], "mix": {...} or None}, tracks in the order of SPEC.md section 4,
then the returns HALL / DELAY / PLATE and MASTER. A device is
    {"device": native name for insert_device, "name": display name given to it, "role": kit role or None,
     "props": {LOM property path under the device: value}, "params": {parameter name: wanted value}, "note": why}
The helpers below (D, SMP, EQ, PUMP, mix) only build such dicts.

Wanted values, as live.py set_param understands them:
    "190 Hz", "-3 dB", "25 %", "5 ms", "1.1 s"   what Live must display. Write the unit: rig.py reports a
                                                  value whose unit differs from the one Live shows.
    0.55                                          displayed number without unit
    "Tremolo", "24", "1/4"                        item of a quantized parameter
    ON / OFF                                      a switch (True = max, False = min)
    Raw(x[, expect="12 st"])                      internal value (when the display is unknown, or for whole
                                                  semitones); MIN / MAX = lowest / highest internal value
    Kit("field", unit)                            taken from kit.json for the device's role at apply time
A parameter key may hold alternatives, "Synced Rate|Sync Rate": the first name the device has is used.
Property values: plain values, EndFrac(x) / EndMs(ms) for Simpler's `sample.end_marker` and StartFrac(x) for its
`sample.start_marker` (in frames).

WHICH NAMES ARE CERTAIN. Live could not be reached while this was written. SEEN lists the parameter names
and items that the earlier build set through the same remote script on this Mac (tools/live/rois_plan_*.json).
Every other name or item is a guess from memory of Live 12: `python3 rig.py --unsure` lists them, and
`python3 rig.py --check device_catalogue.json` checks all of them against the catalogue read from Live.
Properties (playback_mode, unison_mode ...) are not in the catalogue; they are only checked when applied.

Values come from the scratchpad sheet ableton_recipes.md (sections quoted as "r 1.14") and ref_profile.md.
They are starting points: a measuring pass adjusts levels, pump depth and the master afterwards.
"""
from pathlib import Path

PROJECT = Path.home() / "Music/Les Rois du Monde - Rave Edit Project"
KIT_DIR = PROJECT / "Samples/Imported/kit"
REPORT = PROJECT / "Samples/Imported/rig_report.json"

TRACKS = ["KICK", "CLAP", "HAT OFF", "HAT 16", "RIDE", "CRASH", "ROLL", "PERC", "BASS OFF", "BASS OCT", "ACID", "LEAD",
          "STAB m", "STAB M", "HOOVER", "ARP", "PAD", "RISER", "IMPACT", "NOISE",
          "VOX REFRAIN", "VOX HOOK A", "VOX HOOK B", "VOX FX"]
RETURNS = ["HALL", "DELAY", "PLATE"]
MASTER = "MASTER"
ORDER = TRACKS + RETURNS + [MASTER]

ON, OFF = True, False


# ---------------------------------------------------------------------------- value types
class Raw:
    """Internal parameter value. `value` is a number, "min" or "max"; `expect` is what Live should then show."""

    def __init__(self, value, expect=None):
        self.value, self.expect = value, expect

    def __repr__(self):
        return "Raw(%r)" % (self.value,) if self.expect is None else "Raw(%r, expect=%r)" % (self.value, self.expect)


MIN, MAX = Raw("min"), Raw("max")


class Kit:
    """A number from kit.json for the role of the device: roles[role][field], or processing[role].sim[...]
    when the field starts with "sim.". value = (number limited to lo..hi) * scale; `default` is used when
    kit.json has no such number (None = the track cannot be built without it). `raw`: set as internal value."""

    def __init__(self, field, unit="", default=None, scale=1.0, lo=None, hi=None, digits=1, raw=False, role=None):
        self.field, self.unit, self.default, self.scale = field, unit, default, scale
        self.lo, self.hi, self.digits, self.raw = lo, hi, digits, raw
        self.role = role                     # None: the role of the device that holds the value

    def __repr__(self):
        return "Kit(%r%s)" % (self.field, ", %r" % self.unit if self.unit else "")


class EndFrac:
    """sample.end_marker = fraction of the file length (a number or a Kit value)."""

    def __init__(self, fraction):
        self.fraction = fraction

    def __repr__(self):
        return "EndFrac(%r)" % (self.fraction,)


class StartFrac(EndFrac):
    """sample.start_marker = fraction of the file length. rig.py turns it into frames as it does an EndFrac."""

    def __repr__(self):
        return "StartFrac(%r)" % (self.fraction,)


class EndMs:
    """sample.end_marker = that many ms after the onset of the sample (kit `onset_ms`), at most the file length."""

    def __init__(self, ms):
        self.ms = ms

    def __repr__(self):
        return "EndMs(%r)" % (self.ms,)


# ---------------------------------------------------------------------------- names seen working on this Mac
# From tools/live/rois_plan_b.json, rois_plan_c_sidechain.json, rois_plan_d_chops.json (Live 12.4, same remote
# script). "N" stands for the band number of EQ Eight.
SEEN = {
    "Wavetable": ["Osc 1 Pos", "Osc 2 On", "Osc 2 Pos", "Osc 2 Transp", "Osc 2 Gain", "Osc 2 Detune",
                  "Unison Amount", "Flt 1 Slope", "Flt 1 Freq", "Amp Attack", "Amp Release", "Amp Sustain", "Volume"],
    "Drift": ["Osc 1 On", "Osc 2 On", "Noise On", "Noise Gain", "Osc 1 Wave", "LP Type", "LP Freq", "LP Res",
              "LP Mod Amt 1", "Pitch Mod Amt 1", "Env 1 Attack", "Env 1 Decay", "Env 1 Sustain", "Env 1 Release",
              "Env 2 Attack", "Env 2 Decay", "Env 2 Sustain"],
    "EQ Eight": ["N Filter On A", "N Filter Type A", "N Frequency A", "N Gain A"],
    "Compressor": ["Ratio", "Threshold", "Attack", "Release", "Makeup", "S/C On"],
    "Glue Compressor": ["Threshold", "Ratio", "Attack", "Release"],
    "Saturator": ["Type", "Drive", "Dry/Wet"],
    "Limiter": ["Mode", "Ceiling"],
    "Utility": ["Stereo Width", "Mono"],
    "Auto Filter": ["Filter Type", "Frequency", "Resonance"],
    "Reverb": ["Decay Time", "Predelay", "Dry/Wet"],
    "Delay": ["L 16th", "R 16th", "Ping Pong", "Feedback", "Dry/Wet"],
    # v03: "Device On", set through the same remote script by sc_pass.py (PUMP off on 17 tracks)
    "Auto Pan-Tremolo": ["Device On"],
}
SEEN_ITEMS = {   # (device, parameter): items seen working
    ("EQ Eight", "N Filter Type A"): ["High Pass 48dB", "Bell", "High Shelf", "Low Pass 48dB"],
    ("Saturator", "Type"): ["Soft Sine", "Analog Clip"],
    ("Drift", "LP Type"): ["II"],
    ("Drift", "Osc 1 Wave"): ["Sine"],
    ("Wavetable", "Flt 1 Slope"): ["24"],
    ("Auto Filter", "Filter Type"): ["High-pass", "Band-pass"],
    ("Delay", "L 16th"): ["3", "6"],
    ("Delay", "R 16th"): ["3", "6"],
    ("Limiter", "Mode"): ["True Peak"],
}
# Doubts that a correct name does not settle: what the value does. Printed by `rig.py --unsure`.
DOUBTS = {
    ("Auto Pan-Tremolo", "LFO Offset"):
        "180 puts the quiet half on the beat only if the LFO starts on its loud half at 0: not checked on a "
        "running Live (r 1.14, r 5.1). If the layers are loud ON the beat, use 0 (or Invert).",
    ("Auto Pan-Tremolo", "LFO Amount"):
        "How Amount maps to dB is not verified. If it acts on linear gain: 33 % = 3.5 dB, 52 % = 6.3 dB, "
        "60 % = 8 dB, 74 % = 11.7 dB (r 1.14).",
    ("Auto Pan-Tremolo", "LFO Wave"):
        "Positive Shape should round the sine toward a square (manual); the sign and the range are not verified.",
    ("Wavetable", "Osc 1 Pos"):
        "Raw 0.667 should be the sawtooth of Basic Shapes (r 1.1: 'about 67 %, check the shape in the display').",
    ("Wavetable", "Amp Sustain"):
        "Wanted in dB as the device shows it; the earlier build only set it raw.",
    ("Drift", "LP Mod Amt 1"):
        "Scale of the display unknown (0..1 assumed, as LP Res); the default source of slot 1 is assumed to be "
        "Env 2 / Cyc.",
    ("Drift", "Glide Time|Glide"):
        "Glide only shows on overlapping notes when Legato is on and the voice mode is Mono (property "
        "voice_mode_index = 1).",
    ("Simpler", "Fade Out"):
        "Whether the fade time is measured before or after transposition is not known; kit_prep simulated it "
        "at the transposed speed.",
}


# ---------------------------------------------------------------------------- builders
def D(device, name, params=None, role=None, props=None, note=""):
    return {"device": device, "name": name, "role": role, "props": dict(props or {}), "params": dict(params or {}),
            "note": note}


def hz(f):
    return "%g Hz" % f if f < 1000 else "%g kHz" % (f / 1000.0)


def db(g):
    return "%+g dB" % g if g else "0 dB"


ONE_SHOT, CLASSIC = "one-shot", "classic"
TUNE = (Kit("simpler_transpose", "st", default=0, digits=0, raw=True),     # whole semitones: set raw
        Kit("simpler_detune_cents", "ct", default=0, digits=0))


def SMP(name, role, mode, vel=0, env=None, fade_out="20 ms", end=None, tune=TUNE, start=None, note=""):
    """Simpler with the kit sample of `role`, tuned from kit.json: note 60 plays a one-shot as it is, a tonal
    role sounds MIDI note n at pitch n (SPEC section 4). `vel`: Vol < Vel in %. ONE_SHOT plays the file through
    whatever the note length (the score writes 16th-long notes on note 60); CLASSIC follows the note with
    `env` = (attack, decay, sustain, release). `start`: a StartFrac, where in the file playback starts (v03)."""
    props = {"playback_mode": 1 if mode == ONE_SHOT else 0,     # 0 Classic, 1 One-Shot, 2 Slicing
             "sample.warping": OFF}                             # a warped sample would not follow Transpose
    if start is not None:
        props["sample.start_marker"] = start
    params = {"Transpose": tune[0], "Detune": tune[1],
              "Volume": "0 dB",                                 # Simpler opens at -12 dB; levels are set on the fader
              "Vol < Vel": "%g %%" % vel}
    if mode == ONE_SHOT:
        if end is not None:
            props["sample.end_marker"] = end
        params.update({"Trigger Mode": "Trigger", "Fade In": MIN, "Fade Out": fade_out})
    else:
        a, d, s, r = env
        params.update({"Ve Attack": a, "Ve Decay": d, "Ve Sustain": s, "Ve Release": r})
    return D("Simpler", name, params, role=role, props=props, note=note)


def EQ(name, hp=None, bells=(), shelf=None, lp=None, hp_slope=48, lp_slope=48, note=""):
    """EQ Eight: band 1 high-pass, bands 2-5 bells (freq Hz, gain dB, Q), band 7 high shelf (freq, gain),
    band 8 low-pass. Bands that are not named keep Live's defaults (flat)."""
    p = {}
    if hp:
        p.update({"1 Filter On A": ON, "1 Filter Type A": "High Pass %ddB" % hp_slope, "1 Frequency A": hz(hp)})
    for n, (f, g, q) in zip((2, 3, 4, 5), bells):
        p.update({"%d Filter On A" % n: ON, "%d Filter Type A" % n: "Bell", "%d Frequency A" % n: hz(f),
                  "%d Gain A" % n: db(g), "%d Q A" % n: q})
    if shelf:
        p.update({"7 Filter On A": ON, "7 Filter Type A": "High Shelf", "7 Frequency A": hz(shelf[0]),
                  "7 Gain A": db(shelf[1])})
    if lp:
        p.update({"8 Filter On A": ON, "8 Filter Type A": "Low Pass %ddB" % lp_slope, "8 Frequency A": hz(lp)})
    return D("EQ Eight", name, p, note=note)


def PUMP(amount, note=""):
    """The off-beat pump, without sidechain: Auto Pan-Tremolo as a tremolo at one cycle per beat, quiet in the
    first half of the beat and open from the off-beat 8th. Target (ref_profile section 5): square, floor 64 ms
    after the beat, back at 193 ms of a 387 ms beat. `amount` is a middle depth for the track; the depth per
    section (8-12 dB sparse, about 6 dB first drop, 3-5 dB with the theme, off in the main breakdown) is
    automated later on the device named PUMP. Always the last dynamic stage of a chain, so the sends pump too."""
    return D("Auto Pan-Tremolo", "PUMP", {
        "Mode": "Tremolo",                  # both channels together: a volume gate, not a panner
        "LFO Wave": "Square",               # track B's pump is a square: shut on the beat, open on the off-beat 8th
        "LFO Mode": "16th",
        "LFO 16th": 4,                      # 4 sixteenths = one cycle per beat
        "LFO Offset": 180,                  # degrees: quiet half first (see DOUBTS; checked by the measuring pass)
        "LFO Phase": 0,                     # left and right together
        "LFO Amount": "%g %%" % amount,
    }, note=note)


KICK_PEAK_DBFS = -6.0      # where the kick track peaks before the master chain (r 2.1: 3 to 6 dB of headroom).
                           # With the Glue threshold at -10 dB and ratio 2 that is about 2 dB of reduction.
SYNTH_PEAK_DBFS = -12.0    # assumed peak of a synth chain at fader 0 dB (not measured)
VOX_PEAK_DBFS = -6.0       # assumed peak of a vocal chain at fader 0 dB (compressor with makeup; not measured)


def mix(rel=None, src=None, vol=None, pan=0.0, HALL=None, DELAY=None, PLATE=None):
    """Mixer of a track. `rel`: wanted peak in dB relative to the kick peak (r 2.1). `src`: a kit role (the
    fader is then KICK_PEAK_DBFS + rel - peak_dbfs of that file) or the assumed peak of the chain in dBFS.
    `vol`: fader in dB, given directly. Sends in dB; None = off (-inf)."""
    return {"rel": rel, "src": src, "vol": vol, "pan": pan, "sends": {"HALL": HALL, "DELAY": DELAY, "PLATE": PLATE}}


def SAT(name, kind, drive, out=None, wet=None, note=""):
    """Saturator. `drive` and `out` in dB (numbers) or Kit values; `out` defaults to minus the drive."""
    p = {"Type": kind, "Drive": drive if isinstance(drive, Kit) else db(drive)}
    if out is None and not isinstance(drive, Kit):
        out = -drive
    if out is not None:
        p["Output"] = out if isinstance(out, Kit) else db(out)
    if wet is not None:
        p["Dry/Wet"] = "%g %%" % wet
    return D("Saturator", name, p, note=note)


def CHORUS(name, mode, rate, amount, width, wet, feedback=None, hpf=None, on=True, note=""):
    p = {"Mode": mode, "Rate": "%g Hz" % rate, "Amount": "%g %%" % amount, "Width": "%g %%" % width,
         "Dry/Wet": "%g %%" % wet}
    if not on:
        p["Device On"] = OFF                 # v03: kept in the chain (the chains are fixed), switched off
    if feedback is not None:
        p["Feedback"] = "%g %%" % feedback
    if hpf:
        p.update({"HP On": ON, "HP Freq": hz(hpf)})
    return D("Chorus-Ensemble", name, p, note=note)


def VOX(eq, comp_threshold=-20, sat_drive=5, doubler_wet=25, doubler_width=130, pump=40):
    """The vocal chain (r 3.1). The brief: the voice sat on top of the music; it has to sit inside it. So it
    is band-limited and compressed flat like a synth part, saturated to tie it to the saws, sent through the
    same chorus as the lead, the same PUMP and the same returns as the music."""
    return [
        eq,
        D("Compressor", "VOX COMP", {
            "Ratio": 4,                              # shows "4.00 : 1"
            "Attack": "5 ms", "Release": "80 ms", "Knee": "6 dB",
            "Threshold": db(comp_threshold),         # for 5 to 7 dB on the loud words; set by the measuring pass
            "Makeup": ON,
        }, note="levels the phrases: flat dynamics sit like a synth (r 3.1 device 4)"),
        SAT("VOX SAT", "Soft Sine", sat_drive, out=-(sat_drive - 1), wet=50,
            note="soft harmonics that tie the voice to the saws and mask stretch artefacts"),
        CHORUS("DOUBLER", "Chorus", 0.6, 35, doubler_width, doubler_wet, feedback=0, hpf=300,
               note="doubler / widener: the same modulation as the LEAD chorus (0.6 Hz)"),
        PUMP(pump, "the voice breathes with the chords instead of riding over them"),
    ]


def vox_eq():
    return EQ("VOX EQ", hp=190, bells=[(400, -3, 1.2), (4000, +2.5, 0.9)], lp=11000, lp_slope=12,
              note="high-pass 190 Hz frees the chest range for the chords, dip at 400 Hz, presence at 4 kHz; the "
                   "12 dB cut above 11 kHz takes the watery top of the stretched stem (r 3.1 device 1)")


# ---------------------------------------------------------------------------- the table
RISER_FIT_BARS = None      # None: the riser plays untransposed, the file lasts 17 beats at 155 BPM (6.58 s).
                           # 2, 4 or 8: use kit.json transpose_to_fit so the file lasts that many bars.
# v03: the risers of song.py last 2 and 6 beats (RISERS); the RISER SMP start marker sits RISER_PLAY_BEATS before
# the end of the file, so the 6-beat riser into 146 plays the last 6 beats, the loud end, as v02's 17-beat riser
# did, and the 2-beat riser into 73 plays beats 11-13. song.py check 10: the longest riser = RISER_PLAY_BEATS.
# v02: no start marker, so a 2- or 6-beat note played only the quiet first beats of the file.
RISER_FILE_BEATS = 4 * RISER_FIT_BARS if RISER_FIT_BARS else 17
RISER_PLAY_BEATS = 6
RISER_START = StartFrac(round(1 - RISER_PLAY_BEATS / RISER_FILE_BEATS, 4))      # 0.6471 of the file
RISER_TUNE = TUNE if not RISER_FIT_BARS else (
    Kit("transpose_to_fit.%d_bars.transpose" % RISER_FIT_BARS, "st", default=0, digits=0, raw=True),
    Kit("transpose_to_fit.%d_bars.detune_cents" % RISER_FIT_BARS, "ct", default=0, digits=0))

STAB_ENV = ("2 ms", "300 ms", "-12 dB", "200 ms")      # r 1.5 trance version; the notes are 85 ms, the release rings


def stab(role):
    """STAB m and STAB M share one chain so that both sound like one instrument (kit hint)."""
    return [
        SMP("STAB SMP", role, CLASSIC, vel=30, env=STAB_ENV, note="root-note MIDI, the file holds the chord"),
        EQ("STAB EQ", hp=180, note="mid layer: stays out of the bass roots (kit hint 180 Hz)"),
        SAT("STAB SAT", "Soft Sine", 6, out=-4, note="r 1.5: Soft Sine, about 25 % drive"),
        PUMP(60, "stabs fall on the off-beat; the pump clears their release from the next kick"),
    ]


RIG = {
    # ============================================================== DRUMS
    "KICK": {
        "chain": [
            SMP("KICK SMP", "kick", ONE_SHOT,
                end=EndFrac(Kit("sim.end_fraction_of_file", default=1.0, digits=4)),
                fade_out=Kit("sim.fade_len_ms", "ms", default=40),
                note="tail tuned to Bb1 by kit.json; cut where kit_prep's simulation matched the reference: body "
                     "one 8th long, -20 dB at 220 ms. One-shot: the score's kick notes are a 16th long"),
            SAT("KICK DRIVE", "Analog Clip", Kit("sim.drive_db", "dB", default=5, lo=0, hi=12, role="kick"),
                out=Kit("sim.drive_db", "dB", default=5, lo=0, hi=12, scale=-0.7, role="kick"),
                note="drive that matched the reference kick in kit_prep (0 to 12 dB); r 1.15 step 2"),
            EQ("KICK EQ", hp=30, bells=[(150, +2, 1.0), (320, -3, 1.4), (3500, +2, 1.0)],
               note="r 1.15: punch at 150 Hz, less box at 320 Hz, click at 3.5 kHz"),
            D("Drum Buss", "KICK BUSS", {
                "Drive": "10 %", "Crunch": "0 %", "Transients": 0.2,
                "Boom Amt": "0 %",                   # no Boom: it would lengthen the tail past the 8th
                "Compressor On": ON,
            }, note="r 1.15 step 4, without Boom"),
            D("Utility", "KICK MONO", {"Mono": ON}, note="kick in the centre"),
        ],
        "mix": mix(0, "kick"),                       # the reference of every other level
    },
    "CLAP": {
        "chain": [
            SMP("CLAP SMP", "clap", ONE_SHOT, vel=20),
            EQ("CLAP EQ", hp=200, bells=[(1200, +2, 1.0)], note="r 1.16"),
            SAT("CLAP SAT", "Analog Clip", 3),
        ],
        "mix": mix(-7, "clap", PLATE=-12),           # r 2.1: 6 to 8 dB under the kick; short reverb only
    },
    "HAT OFF": {
        "chain": [
            SMP("HAT OFF SMP", "hat_open", ONE_SHOT, vel=40, end=EndMs(185), fade_out="25 ms",
                note="open hat on every off-beat 8th: cut 185 ms after its onset so it is silent before the next kick"),
            EQ("HAT OFF EQ", hp=400, shelf=(10000, +1), note="r 1.16"),
            SAT("HAT OFF SAT", "Soft Sine", 2),
        ],
        "mix": mix(-15, "hat_open", HALL=-24),       # r 2.1: 14 to 16 dB under the kick; it carries the top end
    },
    "HAT 16": {
        "chain": [
            SMP("HAT 16 SMP", "hat_closed", ONE_SHOT, vel=50, fade_out="10 ms",
                note="Vol < Vel 50 %: the accents of the 16th pattern must be heard (kit hint 40 to 60 %)"),
            EQ("HAT 16 EQ", hp=500, note="r 1.16"),
        ],
        "mix": mix(-22, "hat_closed", HALL=-24),     # 7 dB or more under the open hat: on-beat top end stays low
    },
    "RIDE": {
        "chain": [
            SMP("RIDE SMP", "ride", ONE_SHOT, vel=40),
            EQ("RIDE EQ", hp=600, bells=[(4000, -2, 1.5)], note="r 1.16: low cut 600 Hz, a little less clang at 4 kHz"),
        ],
        "mix": mix(-18, "ride", HALL=-24),           # 3 to 4 dB under the open hat
    },
    "CRASH": {
        "chain": [
            SMP("CRASH SMP", "crash", ONE_SHOT, vel=30, fade_out="100 ms"),
            EQ("CRASH EQ", hp=300, note="kit hint: high-pass 300 Hz, send to HALL"),
        ],
        "mix": mix(-12, "crash", HALL=-10),
    },
    "ROLL": {
        "chain": [
            SMP("ROLL SMP", "snare", ONE_SHOT, vel=80,
                note="Vol < Vel 80 %: the score ramps the roll from velocity 34 to 100 (song.py ROLL_VEL; the "
                     "fills 64 to 96)"),
            EQ("ROLL EQ", hp=180, note="r 1.13"),
            SAT("ROLL SAT", "Soft Sine", 3),
        ],
        "mix": mix(-7, "snare", HALL=-18, PLATE=-14),   # r 2.1: 6 to 8 dB under the kick at the end of the roll
    },
    "PERC": {      # v03 (arrangement review c.2, d.2): the gallop, the 16th after each kick, at velocity 64 and 100
        "chain": [
            SMP("PERC SMP", "perc", ONE_SHOT, vel=40,
                note="kit role perc: the 909 low tom (909 Core Kit pad G#1), else the 808 low conga; nothing "
                     "metallic. Played as it is, as the other drums (Transpose 0); Vol < Vel 40 % as the ride, whose "
                     "100 / 70 pattern is close to the gallop's 100 / 64"),
            EQ("PERC EQ", hp=80, lp=3000, lp_slope=48,
               note="v03 review d.2: high-pass 80 Hz (clear of the kick and bass), low-pass 3 kHz at 48 dB: about "
                    "-20 dB at 4 kHz and -48 dB at 6 kHz, nothing in 4-16 kHz. The review asked 24 dB, which EQ Eight "
                    "has not; 'Low Pass 48dB' on band 8 is seen working on this Mac"),
        ],
        "mix": mix(-10, "perc"),                     # peak 10 dB under the kick peak (Reynea's perc -10.3 dB re kick);
    },                                               # no send: dry, as the review asks
    # ============================================================== BASS
    "BASS OFF": {
        "chain": [
            SMP("BASS SMP", "bass", CLASSIC, vel=0, env=(MIN, "250 ms", "-6 dB", "20 ms"),
                note="two 16th notes on the 3rd and 4th 16th of each beat: tight release, so the second note stops "
                     "on the next kick (r 1.7 envelope). No pump: kick and bass never play together"),
            EQ("BASS EQ", hp=50, lp=2500, lp_slope=12, note="r 1.7: the roots start at 69 Hz; top rolled off"),
            SAT("BASS SAT", "Analog Clip", 5),
            D("Utility", "BASS MONO", {"Mono": ON}, note="mono below 120 Hz (r 2.4)"),
        ],
        "mix": mix(-8, "bass"),                      # r 2.1: 8 to 10 dB under the kick peak
    },
    "BASS OCT": {
        "chain": [
            SMP("BASS OCT SMP", "bass", CLASSIC, vel=0, env=(MIN, "250 ms", "-6 dB", "20 ms"),
                note="same sample and tuning as BASS OFF: the score writes this track one octave up"),
            EQ("BASS OCT EQ", hp=110, lp=3000, lp_slope=12, note="octave layer: leaves 69-104 Hz to BASS OFF"),
            SAT("BASS OCT SAT", "Analog Clip", 8, note="more harmonics than the root layer: it is the audible part"),
            D("Utility", "BASS OCT MONO", {"Mono": ON}),
        ],
        "mix": mix(-14, "bass"),                     # r 1.7: octave layer 12 dB under the main oscillator
    },
    "ACID": {
        "chain": [
            D("Drift", "ACID 303", {
                "Osc 1 Wave": "Saw", "Osc 2 On": OFF, "Noise On": OFF,
                "LP Type": "II",                     # 24 dB low-pass
                "LP Freq": "600 Hz",                 # r 1.6 starts at 345 Hz and automates up to 2.5 kHz
                "LP Res": 0.55,                      # r 1.6: 37 % to 70 %
                "LP Mod Amt 1": 0.6,                 # envelope 2 opens the filter on every note
                "Env 2 Attack": MIN, "Env 2 Decay": "220 ms", "Env 2 Sustain": MIN,
                "Env 1 Attack": MIN, "Env 1 Decay": "800 ms", "Env 1 Sustain": MAX, "Env 1 Release": "40 ms",
                "Glide Time|Glide": "60 ms", "Legato On": ON,   # slide only where the score overlaps two notes
            }, props={"voice_mode_index": 1},        # 0 Poly, 1 Mono, 2 Stereo, 3 Unison
                note="303 type: one saw, resonant 24 dB low-pass with envelope, mono with glide (r 1.6)"),
            EQ("ACID EQ", hp=200, note="r 1.6: low cut 200 Hz, it plays in the bass octave"),
            SAT("ACID SAT", "Hard Curve", 8, out=-4.5, note="r 1.6 sourced: Hard Curve, 8 dB, output -4.5 dB"),
            PUMP(40, "r 2.2: acid line 3 to 5 dB"),
        ],
        "mix": mix(-13, SYNTH_PEAK_DBFS, HALL=-18, DELAY=-18),
    },
    # ============================================================== MUSIC
    "LEAD": {   # v03: one saw, dry and plucked (scratchpad rave/v03/lead/lead_v3_spec.md; track B's lead, lead_b.md
                # 7.1; Anetha rec. 3). v02: two saws x 8 voices at 45 %, 6.5 kHz, chorus on, SIDECHAIN (sc_pass.py)
        "chain": [
            D("Wavetable", "LEAD SUPERSAW", {
                "Osc 1 Pos": Raw(0.667),             # Basic Shapes at the sawtooth
                "Osc 1 Detune": "0 ct",              # v02 -6 ct (sc_pass.py, against Osc 2)
                "Osc 2 On": OFF,                     # v03: one oscillator (v02: a second saw +12 st, -4 dB)
                "Unison Amount": "32 %",             # rec. 3; track B: 33-38 ct wide at -10 dB, 5 lines (measure it)
                "Flt 1 Slope": "24", "Flt 1 Freq": "4.8 kHz", "Flt 1 Res": "10 %",   # Flt 1 Freq: song.AUTOMATION
                "Env 2 Attack": MIN, "Env 2 Decay": "300 ms", "Env 2 Sustain": MIN, "Env 2 Release": "60 ms",
                "Amp Attack": "12 ms", "Amp Decay": "300 ms", "Amp Sustain": "-8 dB", "Amp Release": "60 ms",
                "Volume": "-16 dB",                  # v02 -12 dB: the +8 dB bell of LEAD EQ (lead_b 7.1: about +4 dB)
            }, props={"unison_mode": 1,              # 0 None, 1 Classic: voices panned to alternating sides
                      "unison_voice_count": 6},      # v03: one saw x 6 voices (v02: two x 8)
                note="mono line: the score never plays two LEAD notes at once. Matrix, by hand: Env 2 -> Filter 1 "
                     "Freq +10 % (about +1 octave), Velocity -> Amp 100 %, Velocity -> Filter 1 Freq 0 %"),
            EQ("LEAD EQ", hp=220, bells=[(400, -3, 1.0), (750, -4, 1.5), (1300, +8, 1.0)], shelf=(10000, 0), lp=9000,
               note="lead_b.md 7.1: track B's riff (strong h3, steep above 5 kHz); band 4 automated (song.AUTOMATION)"),
            SAT("LEAD SAT", "Analog Clip", 2),       # the v02 pass value (v01 4 dB); one note at a time
            CHORUS("LEAD CHORUS", "Chorus", 0.6, 30, 150, 25, feedback=10, on=False,
                   note="v03 off: a dry lead (rec. 3); the vocal DOUBLER runs the same chorus"),
            PUMP(45, "on again in v03 (sc_pass.py switched it off); its LFO Amount carries the default lane"),
            # Not in this chain: SIDECHAIN, the Compressor keyed by the KICK that sc_pass.py (v01) added at the end of
            # the LEAD's chain in the set. v03_pass.py switches it off (SET_ONLY) and never deletes it: no device is
            # added or removed. rig.py does not build it, and static_problems() cannot check its row against this file.
        ],
        "mix": mix(-9, SYNTH_PEAK_DBFS, HALL=-12),  # v03: DELAY only in its throw (song.AUTOMATION, MIXER lane);
                                                     # v02 (sc_pass.py) HALL -6, DELAY -12
    },
    "STAB m": {"chain": stab("stab_minor"), "mix": mix(-9, "stab_minor", HALL=-16, DELAY=-20, PLATE=-10)},
    "STAB M": {"chain": stab("stab_major"), "mix": mix(-9, "stab_major", HALL=-16, DELAY=-20, PLATE=-10)},
    "HOOVER": {
        "chain": [
            SMP("HOOVER SMP", "hoover", CLASSIC, vel=20, env=("5 ms", "400 ms", "-2 dB", "380 ms"),
                note="r 1.4 envelope; the pitch fall at the start of the file is part of the sound"),
            EQ("HOOVER EQ", hp=150),
            CHORUS("HOOVER CHORUS", "Ensemble", 0.5, 60, 150, 30, hpf=250,
                   note="the chorus is part of a hoover (r 1.4); only above 250 Hz (kit hint)"),
            SAT("HOOVER SAT", "Analog Clip", 6),
            PUMP(55),
        ],
        "mix": mix(-9, "hoover", HALL=-12, DELAY=-16),
    },
    "ARP": {
        "chain": [
            D("Drift", "ARP PLUCK", {
                "Osc 1 Wave": "Saw", "Osc 2 On": ON, "Osc 2 Wave": "Saw", "Osc 2 Oct": Raw(0, expect="0"),
                "Osc 2 Detune": 0.15, "Noise On": OFF,
                "LP Type": "II", "LP Freq": "700 Hz", "LP Res": 0.25,
                "LP Mod Amt 1": 0.6,                 # envelope 2 snaps the filter open: the pluck
                "Env 2 Attack": MIN, "Env 2 Decay": "130 ms", "Env 2 Sustain": MIN,
                "Env 1 Attack": MIN, "Env 1 Decay": "160 ms", "Env 1 Sustain": MIN, "Env 1 Release": "40 ms",
            }, note="pluck for the 16th arpeggio (r 1.3: decay 129 ms, no sustain); Drift because its filter "
                    "envelope is a plain parameter (Wavetable needs the modulation matrix)"),
            EQ("ARP EQ", hp=270, lp=11000, lp_slope=12, note="r 1.3 sourced: cut below 270 Hz, roll-off above 10.9 kHz"),
            SAT("ARP SAT", "Soft Sine", 5, wet=20),
            PUMP(50),
        ],
        "mix": mix(-16, SYNTH_PEAK_DBFS, HALL=-10, DELAY=-12),   # r 2.3: arp to the ping-pong delay
    },
    "PAD": {
        "chain": [
            D("Wavetable", "PAD STRINGS", {
                "Osc 1 Pos": Raw(0.667), "Osc 2 On": ON, "Osc 2 Pos": Raw(0.667),
                "Osc 2 Detune": 9, "Osc 2 Gain": "-3 dB", "Unison Amount": "25 %",
                "Flt 1 Slope": "24", "Flt 1 Freq": "2.5 kHz",    # r 1.10: 900 Hz, automated up to 6 kHz
                "Flt 1 Res": "10 %",
                "Amp Attack": "350 ms", "Amp Decay": "2 s", "Amp Sustain": "-2 dB", "Amp Release": "1.8 s",
                "Volume": "-12 dB",
            }, props={"unison_mode": 1, "unison_voice_count": 4}, note="wide strings pad (r 1.10)"),
            EQ("PAD EQ", hp=150),
            CHORUS("PAD CHORUS", "Ensemble", 0.26, 40, 150, 40, feedback=47, note="r 1.10 sourced rate and feedback"),
            PUMP(60, "the layer that shows the pump most: 8 to 12 dB in intro and grooves"),
            D("Utility", "PAD WIDTH", {"Stereo Width": "140 %"}, note="r 2.4: width belongs in 250 Hz - 4 kHz"),
        ],
        "mix": mix(-17, SYNTH_PEAK_DBFS, HALL=-8, DELAY=-18),
    },
    # ============================================================== FX
    "RISER": {
        "chain": [
            SMP("RISER SMP", "riser", CLASSIC, vel=0, env=("5 ms", "1 s", MAX, "30 ms"), tune=RISER_TUNE,
                start=RISER_START,
                note="classic mode as a gate: the score holds one note for the whole rise (2 or 6 beats) and the "
                     "note end cuts the riser dead on the drop. v03: playback starts RISER_PLAY_BEATS before the end "
                     "of the file (the last 6 beats into 146, beats 11-13 into 73); the 5 ms attack avoids a click "
                     "where it starts mid-file. v02: from the file start, attack 0"),
            EQ("RISER EQ", hp=250),
            PUMP(40),
        ],
        "mix": mix(-11, "riser", HALL=-12),          # r 2.1: 10 to 12 dB under the kick at its end
    },
    "IMPACT": {
        "chain": [
            SMP("IMPACT SMP", "impact", ONE_SHOT, vel=0, fade_out="200 ms"),
            EQ("IMPACT EQ", hp=30),
            PUMP(50, "stands in for the keyed compressor of r 1.12: the tail must not mask the first kicks"),
            D("Utility", "IMPACT WIDTH", {"Bass Mono": ON, "Bass Freq": "120 Hz", "Stereo Width": "140 %"}),
        ],
        "mix": mix(-6, "impact", HALL=-8),
    },
    "NOISE": {
        "chain": [
            D("Drift", "NOISE SWEEP", {
                "Osc 1 On": OFF, "Osc 2 On": OFF, "Noise On": ON, "Noise Gain": "-6 dB",
                "LP Type": "II", "LP Freq": "500 Hz",
                "LP Mod Amt 1": 0.8,                 # envelope 2 opens the filter while the note is held
                "Env 2 Attack": "2 s", "Env 2 Sustain": MAX,
                "Env 1 Attack": "2 s", "Env 1 Sustain": MAX, "Env 1 Release": "60 ms",
            }, note="white-noise swell that rises for the length of the note (4 or 8 beats in the score) and stops "
                    "on the target bar. A synth, not the kit's noise_up file: a fixed-length file cannot follow "
                    "both sweep lengths"),
            EQ("NOISE EQ", hp=300),
            PUMP(55),
            D("Utility", "NOISE WIDTH", {"Stereo Width": "140 %"}),
        ],
        "mix": mix(-12, SYNTH_PEAK_DBFS, HALL=-10),
    },
    # ============================================================== VOX
    "VOX REFRAIN": {"chain": VOX(vox_eq()),
                    "mix": mix(-9, VOX_PEAK_DBFS, HALL=-12, DELAY=-24, PLATE=-10)},   # r 3.4: 8 to 10 dB under the kick peak
    "VOX HOOK A": {"chain": VOX(vox_eq()),
                   "mix": mix(-9, VOX_PEAK_DBFS, HALL=-12, DELAY=-24, PLATE=-10)},    # delay throws are automated later
    "VOX HOOK B": {"chain": VOX(vox_eq()),
                   "mix": mix(-9, VOX_PEAK_DBFS, HALL=-12, DELAY=-24, PLATE=-10)},
    "VOX FX": {
        "chain": VOX(EQ("VOX EQ", hp=400, bells=[(1500, +2, 1.0)], lp=3500,
                        note="far, filtered double: 'radio' band 400 Hz - 3.5 kHz (r 3.1 options)"),
                     doubler_wet=40, doubler_width=150, pump=55),
        "mix": mix(-16, VOX_PEAK_DBFS, HALL=-6, DELAY=-12),
    },
    # ============================================================== RETURNS
    "HALL": {
        "chain": [
            D("Reverb", "HALL VERB", {"Predelay": "20 ms", "Decay Time": "3 s", "Room Size|Size": 100, "Dry/Wet": "100 %"},
              note="large hall shared by music and voice; 3 s sits between r 2.3's 2.5 s (drops) and 3.6 s (breakdown)"),
            EQ("HALL EQ", hp=250, lp=8000, note="r 2.3: low cut 250 Hz, high cut 8 kHz"),
            PUMP(45, "r 2.2: main reverb return ducked 4 to 6 dB"),
        ],
        "mix": mix(vol=0.0),
    },
    "DELAY": {
        "chain": [
            D("Delay", "DELAY PINGPONG", {"L 16th": "3", "R 16th": "3", "Ping Pong": ON, "Feedback": "45 %",
                                          "Dry/Wet": "100 %"},
              note="dotted 8th (3 sixteenths = 290 ms), ping-pong; filtered by the EQ behind it"),
            EQ("DELAY EQ", hp=500, lp=4000, note="r 2.3: 500 Hz - 4 kHz"),
            PUMP(40, "r 2.2: delay return ducked 3 to 5 dB"),
        ],
        "mix": mix(vol=0.0),
    },
    "PLATE": {
        "chain": [
            D("Reverb", "PLATE VERB", {"Predelay": "15 ms", "Decay Time": "1.1 s", "Room Size|Size": 40, "Dry/Wet": "100 %"},
              note="short bright reverb for the voice, the clap and the stabs (r 2.3: 1.0 to 1.2 s)"),
            EQ("PLATE EQ", hp=300, lp=12000, note="brighter than the hall"),
            PUMP(40),
        ],
        "mix": mix(vol=0.0),
    },
    # ============================================================== MASTER
    MASTER: {
        "chain": [
            D("Utility", "MASTER BASS MONO", {"Bass Mono": ON, "Bass Freq": "120 Hz"}, note="mono below 120 Hz (r 2.5 step 1)"),
            EQ("MASTER EQ", hp=25, hp_slope=12, note="only a 12 dB low cut at 25 Hz; tonal moves wait for a measurement"),
            D("Glue Compressor", "MASTER GLUE", {
                "Ratio": "2", "Attack": "30", "Release": Raw(1, expect=".2"),
                "Threshold": "-10 dB",               # start value: about 2 dB of reduction on the kick peaks
            }, note="r 2.5 step 3"),
            SAT("MASTER CLIP", "Soft Sine", 3, out=0, note="soft clip that shaves the kick peaks before the limiter"),
            D("Limiter", "MASTER LIMIT", {
                "Ceiling": "-0.3 dB", "Lookahead": "3 ms",
                "Input Gain": "+4 dB",                     # raised by the measuring pass toward -7 LUFS integrated,
            }, note="drop about -5.7 LUFS short-term; back off if it takes more than 3 to 4 dB (r 2.5 step 5)"),
        ],
        "mix": None,                                 # the master fader stays where it is
    },
}

assert list(RIG) == ORDER, "RIG must list the tracks of SPEC.md section 4 in order, then the returns and MASTER"
