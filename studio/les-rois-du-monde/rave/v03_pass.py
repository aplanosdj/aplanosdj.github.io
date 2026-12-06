#!/usr/bin/env python3
"""Rave Edit v03, pass on the open set: the device and mixer changes of the v03 arrangement review (section d.2).

    python3 v03_pass.py --check [--only GROUP,...]     read only: resolves every device, parameter, fader and send
                                                       below in the open set and prints its displayed value now,
                                                       the v02 value expected there and the v03 target
    python3 v03_pass.py --dry-run [--only GROUP,...]   what a run would set (reads Live, changes nothing)
    python3 v03_pass.py [--only GROUP,...]             sets the v03 values
    options: --kit PATH  kit folder or kit.json (default rig_data.KIT_DIR); the HOOVER fader is derived from it
             --plan PATH the automation plan as song.py writes it (default build/automation_plan.json in
                         rig_data.PROJECT): LEAD PUMP is switched on for the LFO Amount lane it carries (NEEDS_LANE)
             --port N    port of Live's remote script (default 9877)

Run it on the v03 set: transplant.py gives it the devices and mixer of the producer's saved v02 set, so v03 keeps
every v02 value and this pass sets only what the review changes. Values: arrangement_review.md (scratchpad
rave/v03/arrangement, sections c.3, c.4, d.2), itself after the Reynea checklist (rave/v02/reynea/reynea_top.md
section 6.3). Every change takes top end, reverb or level away: nothing new in 4-16 kHz (the producer's "kssss"),
nothing metallic, and the FX before the words get quieter and drier.

Groups (--only takes group names; default: all but the optional ones, in this order; --check: all of them):
  ROLL     the build roll, darker and lower: ROLL EQ low-pass (12 dB since v02) 5.5 -> 4 kHz, ROLL SMP Transpose
           0 -> -5 st (a change from v02: written only from 0 st), fader -16.3 -> -18.3 dB, sends HALL -18 dB and
           PLATE -14 dB -> off
  NOISE    the sweeps: NOISE EQ low-pass 12 dB at 6 kHz (band 8, unused so far), NOISE WIDTH 140 -> 100 %, send
           HALL -10 dB -> off. The peak level "rel -12 -> -22" is the fader: rig.py derives the fader from
           rig_data.mix(rel, ...), here -6.0 -> -16.0 dB
  RISER    the drop risers play the end of the file (song.RISERS, 2 and 6 beats): RISER SMP sample.start_marker
           0 -> rig_data.RISER_START of the sample's length, in frames as rig.py writes it (0.6471: 6 beats before
           the end of the 17-beat file), Ve Attack min -> 5 ms (rig_data.py, v03), both GUARDED; send HALL -12 dB
           -> off (GUARDED_SENDS)
  IMPACT   send HALL -8 -> -24 dB, IMPACT WIDTH 140 -> 100 %
  CRASH    send HALL -10 dB -> off (the sample decays on its own)
  HALL     HALL VERB Decay Time 3 -> 2 s, HALL EQ low-pass (48 dB) 6 -> 5 kHz
  PAD      PAD WIDTH 140 -> 110 % (review: 100-120 %)
  HOOVER   fader 3 dB under its v02 value (rel -9 -> -12): the hoover is now two accents
  LEAD     the v03 lead (scratchpad rave/v03/lead/lead_v3_spec.md): LEAD SUPERSAW one saw (Osc 2 off, Osc 1
           Detune 0 ct, Unison 32 %), Flt 1 4.8 kHz / 10 %, Amp 12 ms / 300 ms / -8 dB / 60 ms, Volume -16 dB; LEAD EQ
           400 Hz -3 dB, 750 Hz -4 dB, 1.3 kHz +8 dB, low-pass 48 dB at 9 kHz; LEAD CHORUS off; PUMP on (its LFO
           Amount gets a lane, song.py AUTOMATION: NEEDS_LANE, written only when that lane is in the set or in
           the plan); SIDECHAIN off (SET_ONLY: sc_pass.py's device), written only once PUMP reads On in the same
           run (NEEDS_ON: else it stays on and still ducks the lead); sends HALL -6 -> -12 dB, DELAY -12 dB -> off
           (the throws are lanes). Env 2 0 ms / 300 ms / 0 % / 60 ms (Live's default so far); properties unison_mode 1
           (Classic, restated) and unison_voice_count 8 -> 6. Every value with a v02 value is GUARDED, the sends
           too (GUARDED_SENDS); so are the frequencies, gains and Qs of EQ bands 3, 4 and 8, which v02 never set,
           against Live's default (DEFAULT). By hand: the modulation matrix (BY_HAND: the pass prints the clicks)
  optional, run only when named in --only:
  ACID     the review wants an Auto Filter resonance of about 40 %. The ACID chain has no Auto Filter (rig_data:
           ACID 303 > ACID EQ > ACID SAT > PUMP, plus SIDECHAIN) and the chains are fixed, so this sets the
           nearest: the Drift's own low-pass, ACID 303 LP Res 0.55 -> 0.40 (the build lanes go on its LP Freq)
  VOXFX    VOX FX band-pass 300 Hz - 3 kHz: VOX EQ high-pass 400 -> 300 Hz, low-pass 3.5 -> 3 kHz
PERC is not here: rig.py builds its chain from rig_data.py.

As v02_pass.py: values are absolute and every write is read back (each device is read again once its values are
set, which also catches a value moved by a later setting), so a second run sets the same values again.
  Checked before writing: before the first write on a device, every value for it is checked against what Live
shows (parameter name, item, range and unit, automation, the guard below). If one fails, nothing is written on that
device; --dry-run and --check make the same checks.
  Items: an item (an EQ Eight band type) is found by its name, exact or case-insensitive, never by the number in it,
since "Low Pass 12dB" and "High Pass 12dB" hold the same 12. live.py and rig.py fall back to that number; this pass
writes the item's index in Live's list itself.
  Order: a band switch is written after the type and frequency of its band, and the first failed write stops the
device, so a band is never left switched on at another type.
  Changes from v02: the review gives the faders and the ROLL transpose as changes from v02, so each one has its v02
value here (FADERS, GUARDED). One that shows neither its v02 nor its v03 value was changed since v02: it is reported,
with the value the change gives from there, and not written. v03 lead and riser: every value of the LEAD and RISER
groups that has a v02 value is GUARDED the same way, their sends too (GUARDED_SENDS; the sends of the other groups
are absolute); a parameter v02 never set (LEAD SUPERSAW Env 2; LEAD EQ bands 3, 4 and 8, but for their switches and
types, which are quantized and have no default value) is guarded against Live's own default value for it (DEFAULT,
read from the set).
  A switch that needs a lane (NEEDS_LANE: LEAD PUMP Device On, whose depth per section is the lane of its LFO
Amount, song.py AUTOMATION) is written when the set holds that lane, playing (automation state 1), or, failing that,
when the plan carries it (--plan: build/automation_plan.json as song.py writes it, which resolve_plan.py turns into
the lanes that automate.py writes into the copy; the run sheet): exactly one such lane, in whole bars from bar 1 to
the end of the set (PLAN_END), joined, every value a percentage. Without either, the device would work at its static
value all through the song: the switch is reported (a PROBLEM in --check) and not written. So is a lane that the set
holds but Live overrides (automation state 2: it does not play). --check prints which case holds under the switch;
--dry-run, and a write once the switch reads back On, add a NOTE when the lane is only in the plan.
  A switch turned off for another that takes over its job (NEEDS_ON: LEAD SIDECHAIN Device On Off, for LEAD PUMP
Device On On) is written only when that other switch reads back On in the same run; in --check and --dry-run, only
when that other switch's row has no PROBLEM, so that a write would switch it on. Otherwise it is reported (exit 2)
and left as it is: the LEAD's compressor keeps ducking it while its PUMP is not on.
  Device properties (PROPS: unison_mode, unison_voice_count, the RISER start marker) are not parameters: each is
read (get), checked, written only while it reads its v02 or already its v03 value (all GUARDED), and read back. A
start marker is a fraction of the loaded sample (rig_data.StartFrac), written in frames as rig.py does
(Rig.prop_value: round(fraction x sample.length), at least 1, at most the length).
  By hand (BY_HAND, printed in every mode, not an error): Wavetable's modulation matrix. The LOM can write it
(WavetableDevice.set_modulation_value(target_index, source, value)), but neither docs.cycling74.com nor Live's API
dump gives the order of the sources or the scale of the value, so a value written there could land on another
source or another amount: the pass writes nothing in the matrix and prints where to click.
  EQ Eight's Q: Live 12.4.16 names it "N Q A" (scratchpad rave/auto/params_live_12_4.md, read from Live), as
rig_data.py and v02_pass.py do; mock_live.py (by default) names it "N Resonance A". A Q missing under one name and
present under the other is named as such by --check, and nothing is written on that device.
  Nothing automated is overridden: an automated parameter, fader or send is reported, not written. No device, track
or clip is added or deleted. The set is not saved (the producer presses Cmd+S).
  Exit 0; 2 if anything failed, did not resolve or would not be written (in every mode, --check and --dry-run too).
"""
import argparse
import contextlib
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import live  # noqa: E402
from live import Live, LiveError, number  # noqa: E402
import rig  # noqa: E402
import rig_data  # noqa: E402

SEND_OFF = "-inf dB"     # a send that goes: Live's lowest value
ON = rig_data.ON         # a switch, as rig_data.py writes it: True sets the parameter's maximum (live.py set_param),
                         # whatever names Live gives its two states
OFF = rig_data.OFF       # False: the parameter's minimum
MIN = rig_data.MIN       # the parameter's lowest internal value (rig_data.Raw("min"))
DB_TOL = 0.15            # faders and sends, as v02_pass.py and rig.py
# A number with an optional unit ("4 kHz", "-5 st", "2 s", "-inf dB"): any other text with a letter is an item name.
QUANTITY = re.compile(r"\s*[-+]?\s*(?:\d*\.?\d+(?:e[-+]?\d+)?|inf)\s*(?:khz|hz|ms|sec|s|db|%|st|ct|cents?|°|deg)?\s*",
                      re.I)


class Rel:
    """A fader as rig_data.mix() gives it: the track peaks `rel` dB re the kick peak; `src` is the peak of the
    source, in dBFS or as a kit role whose peak_dbfs kit.json holds. Resolved by rig.py's own formula."""

    def __init__(self, rel, src):
        self.rel, self.src = rel, src

    def __repr__(self):
        return "Rel(%g, %r)" % (self.rel, self.src)


class Default:
    """The v02 value of a parameter that v02 never set: Live's default value for it (DeviceParameter.default_value,
    which Live gives for every non-quantized parameter), read from the set at run time."""

    def __repr__(self):
        return "default"


DEFAULT = Default()


# (track, device display name, {parameter as Live shows it: value as Live displays it}); {"raw": x, "expect": text}
# sets an internal value (whole semitones, as v02_pass.py) whose display must then read `expect`. Where a frequency
# is a low-pass of an EQ Eight band, the band's switch and type are restated with their v02 values: the values stay
# absolute, and --check shows that band 8 really is that low-pass before its frequency is moved (the type is
# compared by its name). Inside a device the writes go: switches turned off, the rest in this order, switches
# turned on (write_rank).
ROLL = [
    ("ROLL", "ROLL EQ", {"8 Filter On A": ON, "8 Filter Type A": "Low Pass 12dB",     # both as v02_pass.py TOP
                         "8 Frequency A": "4 kHz"}),                                  # v02 5.5 kHz
    ("ROLL", "ROLL SMP", {"Transpose": {"raw": -5, "expect": "-5 st"}}),   # v02 0 st: a 4th lower, darker (GUARDED)
]
NOISE = [
    ("NOISE", "NOISE EQ", {"8 Filter On A": ON, "8 Filter Type A": "Low Pass 12dB", "8 Frequency A": "6 kHz"}),
    ("NOISE", "NOISE WIDTH", {"Stereo Width": "100 %"}),                   # v02 140 %
]
IMPACT = [("IMPACT", "IMPACT WIDTH", {"Stereo Width": "100 %"})]          # v02 140 %
HALL = [
    ("HALL", "HALL VERB", {"Decay Time": "2 s"}),                          # v02 3 s
    ("HALL", "HALL EQ", {"8 Filter On A": ON, "8 Filter Type A": "Low Pass 48dB",     # both as rig_data.py
                         "8 Frequency A": "5 kHz"}),                                  # v02 6 kHz (v02_pass.py)
]
PAD = [("PAD", "PAD WIDTH", {"Stereo Width": "110 %"})]                   # v02 140 %
# v03 lead (scratchpad rave/v03/lead/lead_v3_spec.md; track B's lead, lead_b.md 7.1; Anetha rec. 3): one saw, dry,
# plucked; rig_data.py holds the same values. Not here: the LFO Amount of PUMP (its lane, song.py AUTOMATION: the
# depth per section; NEEDS_LANE) and the modulation matrix (by hand: BY_HAND). The unison properties are in PROPS. The
# switches and types of EQ bands 3, 4 and 8 are restated (absolute values). Flt 1 Freq and 4 Gain A get lanes
# afterwards (song.AUTOMATION): run this pass before automate.py, not on its copy. LEAD SUPERSAW has two rows, each
# checked as a whole before its first write: the sound, then Env 2 (lead_v3_spec.md section 4.3), which acts only
# through the matrix (Env 2 -> Filter 1 Freq), so a doubt about it does not hold the sound back.
LEAD = [
    ("LEAD", "LEAD SUPERSAW", {"Osc 1 Detune": "0 ct", "Osc 2 On": OFF, "Unison Amount": "32 %",
                               "Flt 1 Slope": "24", "Flt 1 Freq": "4.8 kHz", "Flt 1 Res": "10 %",
                               "Amp Attack": "12 ms", "Amp Decay": "300 ms", "Amp Sustain": "-8 dB",
                               "Amp Release": "60 ms", "Volume": "-16 dB"}),
    ("LEAD", "LEAD SUPERSAW", {"Env 2 Attack": MIN, "Env 2 Decay": "300 ms", "Env 2 Sustain": MIN,
                               "Env 2 Release": "60 ms"}),             # the pluck of the filter: 0 ms / 300 ms / 0 %
    ("LEAD", "LEAD EQ", {"2 Frequency A": "400 Hz", "2 Gain A": "-3 dB", "2 Q A": 1.0,
                         "3 Filter On A": ON, "3 Filter Type A": "Bell", "3 Frequency A": "750 Hz",
                         "3 Gain A": "-4 dB", "3 Q A": 1.5,
                         "4 Filter On A": ON, "4 Filter Type A": "Bell", "4 Frequency A": "1.3 kHz",
                         "4 Gain A": "8 dB", "4 Q A": 1.0,
                         "8 Filter On A": ON, "8 Filter Type A": "Low Pass 48dB", "8 Frequency A": "9 kHz"}),
    ("LEAD", "LEAD CHORUS", {"Device On": OFF}),                            # v02 on: a dry lead
    ("LEAD", "PUMP", {"Device On": ON}),                                   # off since sc_pass.py
]
# v03 riser (rig_data.py): the 2- and 6-beat drop risers play the loud end of the file; a 5 ms attack instead of the
# minimum, so the late start in the file does not click. The start marker is a property (PROPS).
RISER = [("RISER", "RISER SMP", {"Ve Attack": "5 ms"})]                   # v02 min (GUARDED)
ACID = [("ACID", "ACID 303", {"LP Res": 0.40})]                            # v02 0.55; nearest to "resonance 40 %"
VOXFX = [("VOX FX", "VOX EQ", {"1 Frequency A": "300 Hz", "8 Frequency A": "3 kHz"})]   # v02 400 Hz, 3.5 kHz
PARAMS = {"ROLL": ROLL, "NOISE": NOISE, "RISER": RISER, "IMPACT": IMPACT, "CRASH": [], "HALL": HALL, "PAD": PAD,
          "HOOVER": [], "LEAD": LEAD, "ACID": ACID, "VOXFX": VOXFX}
# Rows on devices that rig_data.py does not hold: sc_pass.py (v01) added a Compressor named SIDECHAIN to 17 tracks.
# static_problems() cannot check them against rig_data.py; --check and --dry-run resolve them as any other row.
SET_ONLY = {"LEAD": [("LEAD", "SIDECHAIN", {"Device On": OFF})]}   # v03: the PUMP ducks the lead, not the compressor
                                                                   # (only once PUMP reads On: NEEDS_ON)
# Device properties (not parameters), absolute, as rig_data.py's props (static_problems() checks that they agree):
# {group: [(track, device, {property path: value})]}. A StartFrac becomes frames of the loaded sample (Rig.prop_value).
PROPS = {
    "RISER": [("RISER", "RISER SMP", {"sample.start_marker": rig_data.RISER_START})],
    "LEAD": [("LEAD", "LEAD SUPERSAW", {"unison_mode": 1,           # 1 Classic (restated: v02 already 1)
                                        "unison_voice_count": 6})],  # one saw x 6 voices (track B's lead)
}

# Sends: {group: {track: {return: (v02, v03)}}}. v02: rig_data.mix, but LEAD's, which sc_pass.py set (HALL -6 dB, DELAY
# -12 dB). Absolute, but the LEAD and RISER sends (GUARDED_SENDS).
SENDS = {
    "ROLL": {"ROLL": {"HALL": ("-18 dB", SEND_OFF), "PLATE": ("-14 dB", SEND_OFF)}},
    "NOISE": {"NOISE": {"HALL": ("-10 dB", SEND_OFF)}},
    "RISER": {"RISER": {"HALL": ("-12 dB", SEND_OFF)}},
    "IMPACT": {"IMPACT": {"HALL": ("-8 dB", "-24 dB")}},
    "CRASH": {"CRASH": {"HALL": ("-10 dB", SEND_OFF)}},
    "LEAD": {"LEAD": {"HALL": ("-6 dB", "-12 dB"), "DELAY": ("-12 dB", SEND_OFF)}},   # v02: sc_pass.py
}
# v03 review of the lead (verify_devices D2): the LEAD and RISER sends are guarded as their parameters are, written only
# while they show their v02 or already their v03 value (a level the producer moved since v02 is reported, not lost).
GUARDED_SENDS = {(track, ret) for g in ("LEAD", "RISER") for track, rows in SENDS[g].items() for ret in rows}
# Faders: {group: {track: (v02, change in dB)}}, v03 = v02 + change. v02 in dB, or Rel = what rig.py set.
FADERS = {
    "ROLL": {"ROLL": (-16.3, -2.0)},                                # v02_pass.py ROLL (v01 -12.3)
    "NOISE": {"NOISE": (Rel(-12, rig_data.SYNTH_PEAK_DBFS), -10.0)},  # rel -12 -> -22: -6.0 -> -16.0 dB
    "HOOVER": {"HOOVER": (Rel(-9, "hoover"), -3.0)},                 # rel -9 -> -12, from the hoover file's peak
}
# What v02 left in the parameters above (rig_data.py, or v02_pass.py where it changed them); read by --check, and in
# every mode for the GUARDED ones. NOISE EQ band 8 has no v02 value here: rig_data.py leaves that band at Live's
# default.
V02 = {
    ("ROLL", "ROLL EQ", "8 Filter On A"): ON,
    ("ROLL", "ROLL EQ", "8 Filter Type A"): "Low Pass 12dB",
    ("ROLL", "ROLL EQ", "8 Frequency A"): "5.5 kHz",
    ("ROLL", "ROLL SMP", "Transpose"): "0 st",                     # kit_prep: drums play untransposed
    ("NOISE", "NOISE WIDTH", "Stereo Width"): "140 %",
    ("IMPACT", "IMPACT WIDTH", "Stereo Width"): "140 %",
    ("HALL", "HALL VERB", "Decay Time"): "3 s",
    ("HALL", "HALL EQ", "8 Filter On A"): ON,
    ("HALL", "HALL EQ", "8 Filter Type A"): "Low Pass 48dB",
    ("HALL", "HALL EQ", "8 Frequency A"): "6 kHz",
    ("PAD", "PAD WIDTH", "Stereo Width"): "140 %",
    ("ACID", "ACID 303", "LP Res"): 0.55,
    ("VOX FX", "VOX EQ", "1 Frequency A"): "400 Hz",
    ("VOX FX", "VOX EQ", "8 Frequency A"): "3.5 kHz",
    # LEAD: rig_data.py, then sc_pass.py (unison, detune, Osc 2 gain, sustain, release, sends, PUMP off, SIDECHAIN)
    # and v02_pass.py (Flt 1 Freq, band 7, saturator)
    ("LEAD", "LEAD SUPERSAW", "Osc 1 Detune"): "-6 ct",
    ("LEAD", "LEAD SUPERSAW", "Osc 2 On"): ON,
    ("LEAD", "LEAD SUPERSAW", "Unison Amount"): "45 %",
    ("LEAD", "LEAD SUPERSAW", "Flt 1 Slope"): "24",
    ("LEAD", "LEAD SUPERSAW", "Flt 1 Freq"): "6.5 kHz",
    ("LEAD", "LEAD SUPERSAW", "Flt 1 Res"): "8 %",
    ("LEAD", "LEAD SUPERSAW", "Amp Attack"): "3 ms",
    ("LEAD", "LEAD SUPERSAW", "Amp Decay"): "600 ms",
    ("LEAD", "LEAD SUPERSAW", "Amp Sustain"): "0 dB",
    ("LEAD", "LEAD SUPERSAW", "Amp Release"): "350 ms",
    ("LEAD", "LEAD SUPERSAW", "Volume"): "-12 dB",
    ("LEAD", "LEAD EQ", "2 Frequency A"): "2.8 kHz",
    ("LEAD", "LEAD EQ", "2 Gain A"): "2 dB",
    ("LEAD", "LEAD EQ", "2 Q A"): 0.9,
    ("LEAD", "LEAD CHORUS", "Device On"): ON,
    ("LEAD", "PUMP", "Device On"): OFF,
    ("LEAD", "SIDECHAIN", "Device On"): ON,
    # LEAD SUPERSAW Env 2: no table set it before v03 (rig_data.py v02, sc_pass.py, v02_pass.py), so Live's default
    ("LEAD", "LEAD SUPERSAW", "Env 2 Attack"): DEFAULT,
    ("LEAD", "LEAD SUPERSAW", "Env 2 Decay"): DEFAULT,
    ("LEAD", "LEAD SUPERSAW", "Env 2 Sustain"): DEFAULT,
    ("LEAD", "LEAD SUPERSAW", "Env 2 Release"): DEFAULT,
    # LEAD EQ bands 3, 4 and 8: v02 set bands 1, 2 and 7 only (rig_data.py f05d4bc; v02_pass.py 7 Gain A), so Live's
    # default, as Env 2 (v03 review of the lead, verify_devices D5). Their switches and types are quantized and have no
    # default value: they stay absolute.
    # The frequencies of bands 3 and 4 are not Live's default_value (100 Hz, 500 Hz): the producer's v02.als holds
    # 1000 Hz and 5000 Hz there, as v03a.als and v03.als do (read on the Mac, 6 Dec), the band's initial value in
    # the device rig.py inserted.
    ("LEAD", "LEAD EQ", "3 Frequency A"): "1 kHz",
    ("LEAD", "LEAD EQ", "3 Gain A"): DEFAULT,
    ("LEAD", "LEAD EQ", "3 Q A"): DEFAULT,
    ("LEAD", "LEAD EQ", "4 Frequency A"): "5 kHz",
    ("LEAD", "LEAD EQ", "4 Gain A"): DEFAULT,
    ("LEAD", "LEAD EQ", "4 Q A"): DEFAULT,
    ("LEAD", "LEAD EQ", "8 Frequency A"): DEFAULT,
    # properties (PROPS): rig_data.py v02 props, unison_voice_count then 8 by sc_pass.py
    ("LEAD", "LEAD SUPERSAW", "unison_mode"): 1,
    ("LEAD", "LEAD SUPERSAW", "unison_voice_count"): 8,
    # RISER: rig_data.py v02 (git show f05d4bc): SMP env (MIN, "1 s", MAX, "30 ms") and no start marker
    ("RISER", "RISER SMP", "Ve Attack"): MIN,
    ("RISER", "RISER SMP", "sample.start_marker"): 0,
}
# Parameters whose change the review gives relative to v02 ("Simpler transpose -5 st", a 4th lower). As the faders,
# each is written only while it shows its v02 value (V02) or already its v03 value. Any other value was changed
# since v02: it is reported, with the value the change gives from it, and not written (exit 2). v03 lead and riser:
# every value of theirs that has a v02 value above (parameters of PARAMS and SET_ONLY, properties of PROPS).
GUARDED = {("ROLL", "ROLL SMP", "Transpose")} | {k for k in V02 if k[0] in ("LEAD", "RISER")}
# v03 review of the lead (verify_devices D3), then lead_final: a switch written only for a lane of another parameter of
# its device. LEAD PUMP is switched on for the depth per section that its LFO Amount lane gives (lead_v3_spec.md
# section 2.1, automate.PUMP_DB: the AUTOMATION row LEAD / PUMP / LFO Amount of song.py). No set has held that lane so
# far (the producer's saved v03a set holds no automation envelope at all): song.py writes it into the plan,
# resolve_plan.py (--no-default-pump) resolves it and automate.py writes it into a copy of the set saved after this
# pass. So the switch is written when the set holds the lane, playing (automation state 1), OR the plan carries it
# (plan_lane(): --plan, default PLAN). The plan file and not song.py's AUTOMATION: it is the very file that
# resolve_plan.py turns into the lanes that automate.py writes, so a build not made yet (v03a's plan holds no LEAD
# lane) holds the switch back; and song.py, of which the Mac has two copies, is not imported here. Neither: the LEAD
# would pump at the static 45 % (about 5 dB) all through the song, BREAKDOWN THEME (0 dB there) included, so the switch
# is reported and not written. lead_final fixes (verify_pump 3): a lane the set holds but Live overrides (automation
# state 2, after a hand move: it does not play) is refused as well, with what to do in Live.
NEEDS_LANE = {("LEAD", "PUMP", "Device On"): "LFO Amount"}
PLAN = rig_data.PROJECT / "build" / "automation_plan.json"   # song.py --out build (run sheet A); resolve_plan.py (C)
# plan_lane(), lead_final fixes (verify_pump 2): the lane must run to the end of the set, to_bar exclusive: song.py
# TOTAL_BARS + TAIL_BARS + 1, where automation_plan(), resolve_plan.default_pump_lanes() and automate.py end a lane.
PLAN_END = 220
# lead_final fixes (verify_pump 1, verify_score-sheet D3): {switch: the switch it waits on}. The switch (set Off by
# SET_ONLY) is written only when the one it waits on reads back On in the same run, after its own row; in --check and
# --dry-run, only when that row has no PROBLEM (a write would switch it on). The LEAD's SIDECHAIN, sc_pass.py's
# KICK-keyed compressor (v02's duck, approved with the kick and the bass), goes off only once the PUMP that replaces
# it is on: a PUMP that is refused (no lane in the set or the plan, no 'LFO Amount', automated, a device missing or
# doubled) or that does not take the write (read back Off) leaves SIDECHAIN as it is, and the pass says so (exit 2).
# Without this the LEAD would neither pump nor duck. static_problems() checks that the row waited on comes first.
NEEDS_ON = {("LEAD", "SIDECHAIN", "Device On"): ("LEAD", "PUMP", "Device On")}
WAITED = set(NEEDS_ON.values())

# Not reachable by this pass (lead_v3_spec.md section 4.3): Wavetable's modulation matrix (see the top of the file).
# Printed in every mode as clicks for the producer, from Live 12's manual (Wavetable: the Matrix tab holds the
# envelopes and LFOs as columns, the MIDI tab holds Velocity, Note, Pitch Bend, Aftertouch, Mod Wheel and Random;
# both tabs share the same rows; a parameter clicked in the device shows as a row and stays once it holds an amount).
BY_HAND = {
    "LEAD": [
        "LEAD SUPERSAW (Wavetable on LEAD), modulation section, tab Matrix: click Filter 1's Freq knob, so that "
        "its row shows; in that row, column Env 2: drag to 10 (%) (about +1 octave at each attack, 4.8 -> "
        "9.6 kHz, back to 4.8 kHz within 0.3 s)",
        "LEAD SUPERSAW, tab MIDI, the same Filter 1 Freq row, column Velocity: 0 (empty; set it to 0 if it holds "
        "anything)",
        "LEAD SUPERSAW, tab MIDI, the amplitude row (Amp; if no such row shows, click the Volume knob of the "
        "global section and use its row), column Velocity: 100 (%) (gain = velocity / 127)",
    ],
}

GROUPS = ["ROLL", "NOISE", "RISER", "IMPACT", "CRASH", "HALL", "PAD", "HOOVER", "LEAD", "ACID", "VOXFX"]
OPTIONAL = ["ACID", "VOXFX"]


# ---------------------------------------------------------------------------- helpers
def fmt(v):
    if isinstance(v, bool):
        return "On" if v else "Off"
    if isinstance(v, rig_data.Raw):
        return str(v.value) if v.value in ("min", "max") else "raw %g (%s)" % (v.value, v.expect or "?")
    if isinstance(v, rig_data.EndFrac):
        return "%g of the file" % float(v.fraction)
    if isinstance(v, dict):
        if v.get("label"):                    # DEFAULT, read from the set: "default 600 ms"
            return "%s %s" % (v["label"], v.get("expect", "?"))
        return "raw %g (%s)" % (v["raw"], v.get("expect", "?"))
    return str(v)


def q_hint(key, names):
    """For a missing EQ Eight Q: the name Live uses here instead ("N Q A" in Live 12.4.16, "N Resonance A" in
    mock_live.py), so that --check says why nothing is written on the device."""
    m = re.fullmatch(r"(\d) (Q|Resonance) A", key)
    if not m:
        return ""
    other = "%s %s A" % (m.group(1), "Resonance" if m.group(2) == "Q" else "Q")
    if other not in names:
        return ""
    return (f"; this set names the band's Q {other!r}, not {key!r} (Live 12.4.16 names it 'N Q A': "
            "scratchpad rave/auto/params_live_12_4.md): nothing is written on this device until the name in "
            "v03_pass.py and rig_data.py is the one Live shows")


def prop_same(a, b):
    return a == b or (isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool)
                      and not isinstance(b, bool) and abs(float(a) - float(b)) < 1e-6)


def generic(name):
    return re.sub(r"^\d ", "N ", name)        # EQ Eight band number, as rig_data.SEEN writes it


def brief(problems):
    """The first sentence of each problem: the reason quoted by another row (NEEDS_ON)."""
    return "; ".join(re.split(r"\.\s", str(p), maxsplit=1)[0] for p in problems)


def static_problems():
    """Names of the tables that rig_data.py lacks (no Live needed): tracks, devices on those tracks, parameter
    names that rig_data.py never sets on that kind of device and rig_data.SEEN does not list, returns."""
    used = {}
    for spec in rig_data.RIG.values():
        for d in spec["chain"]:
            for key in d["params"]:
                used.setdefault(d["device"], set()).update(generic(a) for a in rig.alts(key))
    out = []
    for g in GROUPS:
        for track, name, settings in PARAMS[g]:
            chain = {d["name"]: d["device"] for d in rig_data.RIG.get(track, {}).get("chain", [])}
            if name not in chain:
                out.append(f"{g}: rig_data.py has no device {name!r} on {track!r}")
                continue
            for k in settings:
                if generic(k) not in rig_data.SEEN.get(chain[name], []) and generic(k) not in used.get(chain[name], ()):
                    out.append(f"{g}: {track} / {name}: {k!r} is neither set on a {chain[name]} by rig_data.py "
                               f"nor in rig_data.SEEN")
        for track, rows in SENDS.get(g, {}).items():
            if track not in rig_data.TRACKS:
                out.append(f"{g}: {track!r} is not a track of rig_data.py")
            out += [f"{g}: {track}: no return {r!r} in rig_data.py" for r in rows if r not in rig_data.RETURNS]
        out += [f"{g}: {t!r} is not a track of rig_data.py" for t in FADERS.get(g, {}) if t not in rig_data.TRACKS]
        out += [f"{g}: SET_ONLY names {t!r}, not a track of rig_data.py" for t, _, _ in SET_ONLY.get(g, [])
                if t not in rig_data.TRACKS]
        for track, name, settings in PROPS.get(g, []):   # a property must be the one rig_data.py writes
            d = next((x for x in rig_data.RIG.get(track, {}).get("chain", []) if x["name"] == name), None)
            if d is None:
                out.append(f"{g}: rig_data.py has no device {name!r} on {track!r}")
                continue
            for k, v in settings.items():
                have = d["props"].get(k, "missing")
                same = (type(have) is type(v) and float(have.fraction) == float(v.fraction)) \
                    if isinstance(v, rig_data.EndFrac) else prop_same(have, v) and type(have) is type(v)
                if not same:
                    out.append(f"{g}: {track} / {name}: property {k} = {v!r} here, {have!r} in rig_data.py")
    keys = {(t, n, k) for g in GROUPS for t, n, settings in PARAMS[g] + SET_ONLY.get(g, []) + PROPS.get(g, [])
            for k in settings}
    for key in sorted(GUARDED):
        if key not in keys:
            out.append(f"GUARDED: {' / '.join(key)} is in no table")
        elif key not in V02:
            out.append(f"GUARDED: {' / '.join(key)} has no v02 value in V02, so it cannot be guarded")
    for (track, name, k), lane in NEEDS_LANE.items():
        d = next((x for x in rig_data.RIG.get(track, {}).get("chain", []) if x["name"] == name), None)
        if (track, name, k) not in keys:
            out.append(f"NEEDS_LANE: {track} / {name} / {k} is in no table")
        elif d is None or not any(lane in rig.alts(x) for x in d["params"]):
            out.append(f"NEEDS_LANE: rig_data.py sets no {lane!r} on {track} / {name}")
    values = {(t, n, k): v for g in GROUPS for t, n, settings in PARAMS[g] + SET_ONLY.get(g, []) for k, v in
              settings.items()}
    for key, dep in NEEDS_ON.items():       # the row waited on runs first, in the same group, on another device
        at = [(i, j) for g in GROUPS for rows in [PARAMS[g] + SET_ONLY.get(g, [])]
              for i, (t, n, settings) in enumerate(rows) if (t, n) == key[:2] and key[2] in settings
              for j, (u, m, other) in enumerate(rows) if (u, m) == dep[:2] and dep[2] in other]
        if len(at) != 1 or not at[0][1] < at[0][0]:
            out.append(f"NEEDS_ON: {' / '.join(key)} must be in a row after the row of {' / '.join(dep)}, in one "
                       "group")
        elif values.get(key) is not OFF or values.get(dep) is not ON:
            out.append(f"NEEDS_ON: {' / '.join(key)} must be set Off and {' / '.join(dep)} On")
    sends = {(t, r) for g in GROUPS for t, rows in SENDS.get(g, {}).items() for r in rows}
    out += [f"GUARDED_SENDS: {t} / {r} is in no SENDS row" for t, r in sorted(GUARDED_SENDS - sends)]
    return out


def find_row(rows, name):
    """The parameter row, found as live.py finds it: exact name, else one case-insensitive match."""
    hits = [r for r in rows if r["name"] == name] or [r for r in rows if str(r["name"]).lower() == name.lower()]
    return hits[0] if len(hits) == 1 else None


def plan_lane(path, track, device, param):
    """NEEDS_LANE, the lane in the plan: the lane for track / device / param in an automation plan as song.py writes
    it (build/automation_plan.json: {"lanes": [{track, device, param, curve, segments: [{from_bar, to_bar, a, b}]}]},
    values as Live displays them). Returns (summary, "") when the plan carries exactly one such lane whose segments run
    in whole bars (JSON integers, as song.py writes this lane: not text, not true / false) from bar 1 to PLAN_END, the
    end of the set, in order and joined, every value a percentage of 0-100 % (summary: "21 segments, bars 1-220,
    0 % .. 68.4 %"); ("", why not) otherwise. A form check: the values are song.py's check 1 (run sheet A2) and the
    plan's sha1 (A3)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return "", f"there is no plan {path}"
    except (OSError, UnicodeError, ValueError) as e:
        return "", f"the plan {path} does not read ({type(e).__name__}: {e})"
    lanes = data.get("lanes") if isinstance(data, dict) else None
    if not isinstance(lanes, list) or not all(isinstance(x, dict) for x in lanes):
        return "", f"{path} is not an automation plan (no list of lanes)"
    label = f"{track} / {device} / {param}"
    hits = [x for x in lanes if (x.get("track"), x.get("device"), x.get("param")) == (track, device, param)]
    if len(hits) != 1:
        have = "; ".join(f"{x.get('track')} / {x.get('device')} / {x.get('param')}" for x in lanes)
        return "", (f"the plan {path} holds {len(hits)} {label} lanes, not one (its {len(lanes)} lane(s): "
                    f"{have or 'none'}; a plan built before the v03 lead holds none)")
    segs = hits[0].get("segments")
    try:
        spans = [(x["from_bar"], x["to_bar"]) for x in segs]
        vals = [str(x[k]) for x in segs for k in ("a", "b")]
    except (TypeError, KeyError, ValueError) as e:
        return "", f"the {label} lane of the plan {path} has a malformed segment ({type(e).__name__}: {e})"
    loose = [b for s in spans for b in s if isinstance(b, bool) or not isinstance(b, int)]
    if loose:                # lead_final fixes (verify_pump 2): float("1") passed here; resolve_plan / automate fail
        return "", (f"the {label} lane of the plan {path} has the bound {loose[0]!r}, not a whole bar number (song.py "
                    "writes this lane in whole bars, and resolve_plan.py and automate.py compute with them)")
    if not spans or spans[0][0] != 1 or any(b <= a for a, b in spans) \
            or any(x[1] != y[0] for x, y in zip(spans, spans[1:])):
        return "", f"the {label} lane of the plan {path} does not run from bar 1 on in joined segments, in order"
    if spans[-1][1] != PLAN_END:     # lead_final fixes (verify_pump 2): a lane of bars 1-9 passed here
        return "", (f"the {label} lane of the plan {path} ends at bar {spans[-1][1]}, not at bar {PLAN_END}, the end "
                    "of the set (to_bar exclusive): it does not cover the whole song")
    pct = [number(v) if v.strip().endswith("%") else None for v in vals]
    bad = [v for v, x in zip(vals, pct) if x is None or not 0 <= x <= 100]
    if bad:
        return "", f"the {label} lane of the plan {path} holds {bad[0]!r}, not a percentage of 0-100 %"
    return f"{len(segs)} segments, bars 1-{spans[-1][1]:g}, {min(pct):g} % .. {max(pct):g} %", ""


def named(want):
    """True for an item name ("Low Pass 12dB", "Bell", "On"), False for a number with or without a unit ("4 kHz",
    "-5 st", "100 %", "-inf dB", 0.4). A name is matched by name only, never by the number in it."""
    return isinstance(want, str) and bool(re.search(r"[A-Za-z]", want)) and not QUANTITY.fullmatch(want)


def item_index(row, want):
    """Index of the item named `want` in a row of Live.params: the exact name, else the one case-insensitive match.
    None when Live lists no such item, or no items at all."""
    items = [str(x) for x in (row.get("items") or [])] if row.get("quantized") else []
    if want in items:
        return items.index(want)
    hits = [i for i, x in enumerate(items) if x.lower() == want.lower()]
    return hits[0] if len(hits) == 1 else None


def item_now(row):
    """The item a quantized parameter holds now; its display when Live lists no items."""
    items = [str(x) for x in (row.get("items") or [])]
    if row.get("quantized") and items:
        i = int(round(float(row["value"]) - float(row["min"])))
        return items[i] if 0 <= i < len(items) else ""
    return str(row.get("display") or "")


def holds(row, want):
    """Does the parameter (a row of Live.params) hold `want`? Same tolerance as live.py set_param, except for an item
    name: the parameter must show that item, compared by name (case-insensitive), never by the number in it."""
    if isinstance(want, bool):          # a switch: live.py sets True as the maximum, False as the minimum
        return abs(float(row["value"]) - float(row["max"] if want else row["min"])) < 1e-6
    if isinstance(want, rig_data.Raw):  # MIN / MAX: the lowest / highest internal value; else as {"raw": x}
        if want.value in ("min", "max"):
            return abs(float(row["value"]) - float(row[want.value])) <= \
                1e-6 * max(1.0, abs(float(row["max"]) - float(row["min"])))
        want = {"raw": want.value, "expect": want.expect}
    if isinstance(want, dict):
        if abs(float(row["value"]) - float(want["raw"])) > 1e-6 * max(1.0, abs(float(row["max"]) - float(row["min"]))):
            return False
        exp = want.get("expect")
        return exp is None or (rig.close(number(row["display"]), number(exp))
                                and rig.unit_of(exp) in ("", rig.unit_of(row["display"])))
    if named(want):
        return item_now(row).strip().lower() == want.strip().lower()
    if row.get("quantized") and row.get("items"):       # a number among items ("3" of a Delay's 16ths)
        item = item_now(row)
        return item.lower() == str(want).lower() or (not named(item) and number(want) is not None
                                                     and number(item) == number(want))
    return rig.close(number(row["display"]), number(want))


def write_rank(want):
    """Order of the writes on one device (stable sort): a switch turned off first, a switch turned on last, after the
    type and frequency of its band, everything else in table order."""
    on = want if isinstance(want, bool) else {"on": True, "off": False}.get(want.strip().lower()) \
        if isinstance(want, str) else None
    return 1 if on is None else 2 if on else 0


def near_db(shown, want):
    a, b = number(shown), number(want)
    return a is not None and b is not None and abs(a - b) <= DB_TOL


# ---------------------------------------------------------------------------- the pass
class Pass:
    def __init__(self, lv, mode, kit, plan=None):
        self.lv, self.mode, self.kit = lv, mode, kit         # mode: "write", "dry" or "check"
        self.errs, self.notes, self.hand = [], [], []
        self.rets = None
        self.plan = Path(plan) if plan else PLAN             # NEEDS_LANE: the automation plan (plan_lane)
        self.lanes = {}                     # NEEDS_LANE key -> (case "set", "plan" or "", --check text, NOTE text)
        self.switched = {}                  # NEEDS_ON: a switch waited on -> (it reads On after this run's write, or
                                            # a write would switch it on; why not; it shows On now: True, False, None)

    def device(self, track, name):
        tpath = self.lv.track(track)
        devs = self.lv.devices(tpath)
        hits = [d for d in devs if d["name"] == name]
        if len(hits) != 1:
            raise LiveError(f"{track}: {len(hits)} devices named {name!r} (it has {[d['name'] for d in devs]})")
        return f"{tpath}.devices[{hits[0]['index']}]", hits[0]["class"]

    # ------------------------------------------------------------------ device parameters
    def params(self, rows, label):
        for track, name, settings in rows:
            head = f"{label:7s} {track:12s} {name:14s}"
            try:
                dev, cls = self.device(track, name)
                if self.mode == "check":
                    self.check_params(head, track, name, dev, cls, settings)
                else:
                    self.set_params(head, track, name, dev, settings)
            except LiveError as e:
                self.errs.append(f"{track} {name}: {e}")
                print(f"{head} ERROR {e}", flush=True)
                for k in settings:            # NEEDS_ON: a device missing or doubled is not switched on
                    if (track, name, k) in WAITED and (track, name, k) not in self.switched:
                        self.switched[(track, name, k)] = (False, str(e), None)

    def problems(self, dev, key, want, row):
        """Why `want` cannot or must not be written to this parameter now (empty: it can). The same checks run in
        --check, in --dry-run and, in a write, for every value of a device before its first write."""
        out = []
        if named(want):            # an item, by its name only: rig.check_value would also take a number match
            items = [str(x) for x in (row.get("items") or [])]
            if not (row.get("quantized") and items):
                out.append(f"{want!r} is an item name, but Live lists no items for this parameter (it shows "
                           f"{row.get('display')!r})")
            elif item_index(row, want) is None:
                out.append(f"{want!r} is not one of the items Live lists: {items} (an item is matched by its name, "
                           "never by the number in it)")
        else:
            out += rig.check_value(row, rig_data.Raw(want["raw"], expect=want.get("expect"))
                                   if isinstance(want, dict) else want)
        state = self.lv.get(f"{dev}.parameters[{row['index']}].automation_state")
        if state:
            out.append(f"automated (state {state}): the pass does not override automation")
        if key in NEEDS_LANE:      # v03 review of the lead (verify_devices D3); lead_final: or in the plan
            out += self.lane_problems(dev, key, NEEDS_LANE[key])
        if key in NEEDS_ON:        # lead_final fixes: only once the switch it waits on is on
            out += self.on_problems(key, want, row)
        if key in GUARDED:
            v02 = self.v02_value(dev, key, row)
            if not holds(row, want) and not holds(row, v02):
                out.append(self.guard_text(row, want, v02))
        return out

    def lane_problems(self, dev, key, lane):
        """NEEDS_LANE: the switch `key` relies on a lane of the parameter `lane` of its device. It may be written when
        the set holds that lane, playing (automation state 1), or, failing that, when the plan carries it
        (plan_lane()). A lane that Live overrides (state 2: it does not play) refuses the switch. The case goes to
        self.lanes, for --check and the NOTE; returns the problems (none: it may be written)."""
        other = find_row(self.lv.params(dev), lane)
        if other is None:
            self.lanes[key] = ("", f"this device has no parameter {lane!r}: the switch is refused", "")
            return [f"this device has no parameter {lane!r}, whose lane the switch relies on"]
        state = self.lv.get(f"{dev}.parameters[{other['index']}].automation_state")
        if state == 1:
            self.lanes[key] = ("set", f"in this set (automation state {state}): the switch may be written", "")
            return []
        if state:                  # lead_final fixes (verify_pump 3): Live's AutomationState 2, overridden
            self.lanes[key] = ("", f"in this set but overridden (automation state {state}): the switch is refused",
                               "")
            return [f"the {lane} lane is overridden (automation state {state}): it does not play, and the device "
                    f"works at {other['display']} all through the song. Not written: Re-Enable Automation in Live "
                    "(its button lights up in the Control Bar), then run again"]
        summary, why = plan_lane(self.plan, key[0], key[1], lane)
        if summary:
            self.lanes[key] = ("plan", f"not in this set (state 0), in the plan {self.plan} ({summary}): the switch "
                                       "may be written",
                               f"the {lane} lane is not in this set; the plan {self.plan} carries it ({summary}) and "
                               "automate.py writes it into the copy (run sheet C). Until then this set works at "
                               f"{other['display']} all through the song: listen to the copy")
            return []
        self.lanes[key] = ("", f"neither in this set (state 0) nor in the plan ({why}): the switch is refused", "")
        return [f"{lane} has no automation lane (state 0), and the plan does not carry one: {why}. Without the lane "
                f"(song.py AUTOMATION: the depth per section) the device works at {other['display']} all through the "
                "song. Not written: the build first (song.py writes the plan), then this switch"]

    def on_problems(self, key, want, row):
        """NEEDS_ON: the switch `key` (set to `want`, Off) waits on the switch NEEDS_ON[key], whose row ran before in
        this run. It may be written when that switch read back On after this run's write; in --check and --dry-run,
        when that switch's row had no problem, so a write would switch it on. Returns the problems (none: it may be
        written); they say what the set has now."""
        dep = NEEDS_ON[key]
        ok, why, dep_on = self.switched.get(dep, (False, "its row did not run before this one", None))
        if ok:
            return []
        now, other = item_now(row) or str(row.get("display")), dep[1] if dep[2] == "Device On" else " ".join(dep[1:])
        will = self.mode != "write"
        not_on = f"{other} would not be switched on" if will else f"{other} was not switched on in this run"
        if not holds(row, want):                 # the usual case: SIDECHAIN still on, and it stays on
            lead = f"would keep {key[1]} {now}" if self.mode == "dry" else f"would be kept {now}" if will \
                else f"kept {now}"
            return [f"{lead}: {not_on} ({why})"]
        if dep_on:                               # both already at their v03 values, from an earlier run
            return [f"{'would not be' if will else 'not'} written ({key[1]} shows {now} and {other} shows On "
                    f"already): {not_on} ({why})"]
        return [f"shows {now} while {other} is not on ({why}): the {key[0]} neither pumps nor ducks. Switch {key[1]} "
                f"{key[2]} back on by hand (this pass writes only v03 values), then run again"]

    def v02_value(self, dev, key, row):
        """V02[key]; DEFAULT becomes Live's default value of that parameter, read from the set, as
        {"raw": default_value, "expect": its display, "label": "default"}."""
        v = V02.get(key)
        if not isinstance(v, Default):
            return v
        p = f"{dev}.parameters[{row['index']}]"
        d = self.lv.get(p + ".default_value")
        if isinstance(d, bool) or not isinstance(d, (int, float)):
            raise LiveError(f"{key[2]}: Live gives no default value ({d!r}) to guard it against")
        return {"raw": float(d), "expect": str(self.lv.call(p + ".str_for_value", d)), "label": "default"}

    @staticmethod
    def guard_text(row, want, v02):
        """A GUARDED parameter shows neither its v02 nor its v03 value: what it shows and what the review's change,
        made from there, would give (for units that live.number does not scale: st, dB, %, ct, none)."""
        now, v03 = str(row["display"]), str(want.get("expect")) if isinstance(want, dict) else fmt(want)
        text = (f"shows {now}, neither its v02 value {fmt(v02)} nor the v03 value {v03}: changed since v02? "
                "Not written")
        if isinstance(v02, bool) or not isinstance(v02, (str, int, float)):
            return text                       # a switch, MIN / MAX or Live's default: no relative change to give
        a, b, c, m = number(now), number(v02), number(v03), live.NUM.search(v03)
        if None not in (a, b, c) and m and rig.unit_of(v03) in ("st", "dB", "%", "ct", ""):
            unit, x = v03[m.end():], a + c - b
            text += (f". The review's change is relative ({c - b:+g}{unit}), so from {now} it gives {x:g}{unit}: if "
                     f"{now} is the producer's value, write {x:g}{unit} in the table and {now} in V02")
        return text

    def check_params(self, head, track, name, dev, cls, settings):
        rows = self.lv.params(dev)
        print(f"{head} {dev} ({cls})", flush=True)
        for k, want in settings.items():
            row = find_row(rows, k)
            if row is None:
                names = [r["name"] for r in rows]
                near = rig.nearest(k, names)
                self.errs.append(f"{track} {name}: no parameter {k!r} (nearest: {near}){q_hint(k, names)}")
                print(f"    {k:16s} NOT FOUND; nearest {near}{q_hint(k, names)}", flush=True)
                if (track, name, k) in WAITED:                         # NEEDS_ON
                    self.switched[(track, name, k)] = (False, f"no parameter {k!r}", None)
                continue
            problems = self.problems(dev, (track, name, k), want, row)
            if (track, name, k) in WAITED:      # NEEDS_ON: a write would switch it on when its row has no problem
                self.switched[(track, name, k)] = (not problems, brief(problems), holds(row, ON))
            v02 = self.v02_value(dev, (track, name, k), row)
            at = "= v03" if holds(row, want) else "v02 ?" if v02 is None else "= v02" if holds(row, v02) else "OTHER"
            print(f"    {k:16s} now {str(row['display']):12s} v02 {fmt(v02) if v02 is not None else '?':9s} "
                  f"v03 {fmt(want):18s} {at}" + (f"  PROBLEM: {'; '.join(problems)}" if problems else ""), flush=True)
            self.errs += [f"{track} {name} {k}: {p}" for p in problems]
            if (track, name, k) in self.lanes:                         # NEEDS_LANE: which case holds
                print(f"    {k:16s} {NEEDS_LANE[(track, name, k)]} lane: {self.lanes[(track, name, k)][1]}", flush=True)
            if at == "OTHER" and (track, name, k) not in GUARDED:      # a GUARDED one is already a PROBLEM
                self.notes.append(f"{track} {name} {k} shows {row['display']}, not its v02 value {fmt(v02)} "
                                  f"(changed since v02?); the pass sets {fmt(want)}")

    def set_params(self, head, track, name, dev, settings):
        """--dry-run or write of one device. Every value is checked first (problems()); if one fails, nothing is
        written on the device. An item is written as its index in the list read here, a switch turned on after the
        rest of its band (write_rank), and the first failed write stops the device. Then every value written is
        read back."""
        rows = self.lv.params(dev)
        names = [r["name"] for r in rows]
        plan, bad, why = [], [], {}
        waited = [k for k in settings if (track, name, k) in WAITED]      # NEEDS_ON: recorded below
        for k, want in settings.items():
            row = find_row(rows, k)
            if row is None:
                bad.append(f"{k}: no parameter {k!r} (nearest: {rig.nearest(k, names)}){q_hint(k, names)}")
                why[k] = f"no parameter {k!r}"
                continue
            found = self.problems(dev, (track, name, k), want, row)
            bad += [f"{k}: {p}" for p in found]
            if found:
                why[k] = brief(found)
            else:
                plan.append((k, want, {"raw": float(row["min"]) + item_index(row, want)} if named(want) else
                             {"raw": float(row[want.value] if want.value in ("min", "max") else want.value)}
                             if isinstance(want, rig_data.Raw) else want))
        if bad:
            for k in waited:
                row = find_row(rows, k)
                self.switched[(track, name, k)] = (False, why.get(k) or "nothing is written on its device: "
                                                   + brief(bad[:1]), None if row is None else holds(row, ON))
            self.errs += [f"{track} {name} {b}" for b in bad]
            print(f"{head} " + ("would write nothing on this device" if self.mode == "dry" else
                                "NOT WRITTEN (nothing on this device)") + ": " + "; ".join(bad), flush=True)
            return
        plan.sort(key=lambda x: write_rank(x[1]))
        noted = [(k, want) for k, want, _ in plan if self.lanes.get((track, name, k), ("",))[0] == "plan"]
        if self.mode == "dry":
            for k, want in noted:                   # NEEDS_LANE: the lane is only in the plan
                self.notes.append(f"{track} {name} {k} = {fmt(want)}: {self.lanes[(track, name, k)][2]}")
            for k in waited:                        # NEEDS_ON: a write would switch it on
                self.switched[(track, name, k)] = (True, "", holds(find_row(rows, k), ON))
            print(f"{head} would set " + ", ".join(f"{k} {fmt(want)}" for k, want, _ in plan), flush=True)
            return
        before = {r["name"]: r["display"] for r in rows}
        tried, left, failed = [], [], {}
        for i, (k, want, value) in enumerate(plan):
            tried.append((k, want))
            try:
                self.lv.set_param(dev, k, value)
            except LiveError as e:
                left = [x[0] for x in plan[i + 1:]]
                self.errs.append(f"{track} {name} {k}: {e}" + (f" (so not written: {', '.join(left)})" if left else ""))
                tried[-1] = (k, None)
                failed[k] = str(e)
                break
        rows = self.lv.params(dev)           # read back once all are set: a value moved by a later one shows too
        done = []
        for k, want in tried:
            row = find_row(rows, k)
            if row is None:
                self.errs.append(f"{track} {name} {k}: not found on reading back")
                continue
            done.append(f"{k} {before.get(row['name'])} -> {row['display']}" + (" (FAILED)" if want is None else ""))
            if want is not None and not holds(row, want):
                self.errs.append(f"{track} {name} {k}: reads back {row['display']!r}, wanted {fmt(want)}")
            elif want is not None and (k, want) in noted:      # NEEDS_LANE: the lane is only in the plan; the NOTE
                self.notes.append(f"{track} {name} {k} = {fmt(want)}: {self.lanes[(track, name, k)][2]}")  # once set
        for k in waited:                     # NEEDS_ON: written in this run, and read back On
            row, wrote = find_row(rows, k), dict(tried).get(k, "not tried")
            shows = None if row is None else holds(row, ON)
            self.switched[(track, name, k)] = (
                (True, "", True) if shows and wrote is ON else
                (False, "not found on reading back", None) if row is None else
                (False, f"its write failed: {failed.get(k, '')}", shows) if wrote is None else
                (False, "not written: an earlier write on its device failed", shows) if wrote == "not tried" else
                (False, f"it reads back {item_now(row) or row['display']!r}", shows))
        print(f"{head} " + (", ".join(done) or "nothing set") + (f"; NOT WRITTEN: {', '.join(left)}" if left else ""),
              flush=True)

    # ------------------------------------------------------------------ device properties
    def props(self, rows, label):
        for track, name, settings in rows:
            head = f"{label:7s} {track:12s} {name:14s}"
            try:
                dev, cls = self.device(track, name)
                self.one_props(head, track, name, dev, cls, settings)
            except LiveError as e:
                self.errs.append(f"{track} {name}: {e}")
                print(f"{head} ERROR {e}", flush=True)

    def prop_target(self, track, name, dev, value):
        """The value written: a StartFrac / EndFrac in frames of the loaded sample, exactly as rig.py writes it
        (Rig.prop_value: round(fraction x sample.length), at least 1, at most the length); anything else as is."""
        d = next(x for x in rig_data.RIG[track]["chain"] if x["name"] == name)
        try:
            return rig.Rig.prop_value(SimpleNamespace(kit=self.kit, lv=self.lv), dev, d, value)
        except rig.Missing as e:
            raise LiveError(f"{fmt(value)}: {e}") from None

    def one_props(self, head, track, name, dev, cls, settings):
        """--check, --dry-run or write of the properties of one device. Every property is read and checked first
        (it exists, the guard); if one fails, none is written on the device. Then each is written and read back."""
        if self.mode == "check":
            print(f"{head} {dev} ({cls}), properties", flush=True)
        plan, bad = [], []
        for k, value in settings.items():
            ok, now = self.lv.try_({"get": f"{dev}.{k}"})
            if not ok:
                bad.append(f"{k}: cannot be read ({now})")
                if self.mode == "check":
                    print(f"    {k:16s} NOT READABLE: {now}", flush=True)
                continue
            want = self.prop_target(track, name, dev, value)
            how = (f"   ({float(value.fraction):g} x {self.lv.get(dev + '.sample.length')} frames)"
                   if isinstance(value, rig_data.EndFrac) else "")
            key, v02 = (track, name, k), V02.get((track, name, k))
            at = "= v03" if prop_same(now, want) else "v02 ?" if v02 is None else "= v02" if prop_same(now, v02) \
                else "OTHER"
            problems = []
            if key in GUARDED and at == "OTHER":
                problems.append(f"reads {now!r}, neither its v02 value {v02!r} nor the v03 value {want!r}: changed "
                                "since v02? Not written")
            if self.mode == "check":
                print(f"    {k:16s} now {str(now):12s} v02 {str(v02) if v02 is not None else '?':9s} "
                      f"v03 {str(want):18s} {at}{how}" + (f"  PROBLEM: {'; '.join(problems)}" if problems else ""),
                      flush=True)
                if at == "OTHER" and key not in GUARDED:
                    self.notes.append(f"{track} {name} {k} reads {now!r}, not its v02 value {v02!r}; the pass sets "
                                      f"{want!r}")
            bad += [f"{k}: {p}" for p in problems]
            plan.append((k, now, want, how))
        if self.mode == "check":
            self.errs += [f"{track} {name} {b}" for b in bad]
            return
        if bad:
            self.errs += [f"{track} {name} {b}" for b in bad]
            print(f"{head} " + ("would write nothing on this device" if self.mode == "dry" else
                                "NOT WRITTEN (nothing on this device)") + ": " + "; ".join(bad), flush=True)
            return
        if self.mode == "dry":
            print(f"{head} would set " + ", ".join(f"{k} {now} -> {want}{how}" for k, now, want, how in plan),
                  flush=True)
            return
        done = []
        for k, now, want, how in plan:
            ok, err = self.lv.try_({"set": f"{dev}.{k}", "value": want})
            got = self.lv.get(f"{dev}.{k}")
            done.append(f"{k} {now} -> {got}")
            if not ok:
                self.errs.append(f"{track} {name} {k}: not written ({err}); reads {got!r}")
                break                          # as for parameters: the first failed write stops the device
            if not prop_same(got, want):
                self.errs.append(f"{track} {name} {k}: reads back {got!r}, wanted {want!r}")
        print(f"{head} " + ", ".join(done), flush=True)

    # ------------------------------------------------------------------ mixer
    def shown(self, p):
        return str(self.lv.call(p + ".str_for_value", self.lv.get(p + ".value")))

    def mixer_one(self, label, track, what, p, v02, want, write, guard, how=""):
        """One fader or send: --check, --dry-run or write with read-back. `guard`: refuse a value moved since v02."""
        table = "FADERS" if what == "fader" else "SENDS"
        head = f"{label:7s} {track:12s} {what:14s}"
        now = self.shown(p)
        state = self.lv.get(p + ".automation_state")
        at = "= v03" if near_db(now, want) else "= v02" if near_db(now, v02) else "OTHER"
        problems = [f"automated (state {state}): not overridden"] if state else []
        if guard and at == "OTHER":
            problems.append(f"shows {now}, neither its v02 value {v02} nor the v03 value {want}: moved since v02? "
                            f"Not written. If {now} is the producer's level, give it as the v02 value in {table}")
        if self.mode == "check":
            lo, hi = (str(self.lv.call(p + ".str_for_value", self.lv.get(p + x))) for x in (".min", ".max"))
            if not min(number(lo), number(hi)) - DB_TOL <= number(want) <= max(number(lo), number(hi)) + DB_TOL:
                problems.append(f"{want} is outside {lo} .. {hi}")
            print(f"{head} now {now:12s} v02 {v02:9s} v03 {want:18s} {at}{how}"
                  + (f"  PROBLEM: {'; '.join(problems)}" if problems else ""), flush=True)
            if at == "OTHER" and not guard:
                self.notes.append(f"{track} {what} shows {now}, not its v02 value {v02}; the pass sets {want}")
        elif self.mode == "dry":
            print(f"{head} {now} would be {want}{how}" + (f"  PROBLEM: {'; '.join(problems)}" if problems else ""),
                  flush=True)
        self.errs += [f"{track} {what}: {x}" for x in problems]
        if self.mode != "write":
            return
        if problems:
            print(f"{head} {now}: NOT WRITTEN", flush=True)
            return
        write()
        after = self.shown(p)
        print(f"{head} {now} -> {after}{how}", flush=True)
        if not near_db(after, want):
            self.errs.append(f"{track} {what}: shows {after}, wanted {want}")

    def send_path(self, tpath, ret):
        if self.rets is None:
            self.rets = self.lv.names("song.return_tracks")
        hits = [i for i, n in enumerate(self.rets) if rig.is_name(n, ret)]
        if len(hits) != 1:
            raise LiveError(f"{len(hits)} return tracks named {ret!r} (the set has {self.rets})")
        if hits[0] >= len(self.lv.get(tpath + ".mixer_device.sends")):
            raise LiveError(f"{tpath} has no send to {ret}")
        return f"{tpath}.mixer_device.sends[{hits[0]}]", hits[0]

    def write_send(self, tpath, p, i, want):
        if number(want) <= -1000:            # off: the lowest internal value, which Live shows as -inf dB
            self.lv.set(p + ".value", self.lv.get(p + ".min"))
        else:
            self.lv.mixer(tpath, sends={i: want})

    def sends(self, label):
        for track, rows in SENDS.get(label, {}).items():
            for ret, (v02, want) in rows.items():
                try:
                    tpath = self.lv.track(track)
                    p, i = self.send_path(tpath, ret)
                    self.mixer_one(label, track, "send " + ret, p, v02, want, guard=(track, ret) in GUARDED_SENDS,
                                   write=lambda: self.write_send(tpath, p, i, want))
                except (LiveError, ValueError, TypeError) as e:
                    self.errs.append(f"{track} send {ret}: {e}")
                    print(f"{label:7s} {track:12s} send {ret} ERROR {e}", flush=True)

    def v02_fader(self, base):
        """(dB, how) of a FADERS v02 entry; a Rel is computed the way rig.py set it."""
        if not isinstance(base, Rel):
            return float(base), "v02 value"
        if isinstance(base.src, str) and self.kit.number(base.src, "peak_dbfs") is None:
            raise LiveError(f"no peak_dbfs for {base.src!r} in kit.json ({self.kit.problem or self.kit.file}): "
                            "its v02 fader cannot be derived, nothing written")
        vol, how = rig.Rig.fader(SimpleNamespace(kit=self.kit), {"vol": None, "rel": base.rel, "src": base.src})
        return vol, f"rig.py, rel {base.rel:+g}: {how}"

    def faders(self, label):
        for track, (base, change) in FADERS.get(label, {}).items():
            try:
                v02, how = self.v02_fader(base)
                want = round(v02 + change, 1)
                tpath = self.lv.track(track)
                self.mixer_one(label, track, "fader", tpath + ".mixer_device.volume", "%+.1f dB" % v02,
                               "%+.1f dB" % want, guard=True, write=lambda: self.lv.mixer(tpath, volume_db=want),
                               how=f"   (v02 from {how}; {change:+g} dB)")
            except (LiveError, ValueError, TypeError) as e:
                self.errs.append(f"{track} fader: {e}")
                print(f"{label:7s} {track:12s} fader ERROR {e}", flush=True)

    # ------------------------------------------------------------------ groups
    def group(self, g):
        if g == "LEAD" and not LEAD:
            print("LEAD    nothing yet: the lead is redesigned from the producer's fragment, its values come with it",
                  flush=True)
        self.params(PARAMS[g] + SET_ONLY.get(g, []), g)
        self.props(PROPS.get(g, []), g)
        self.sends(g)
        self.faders(g)
        for x in BY_HAND.get(g, []):
            print(f"{g:7s} BY HAND {x}", flush=True)
            self.hand.append(f"{g}: {x}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="v03_pass.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", help="comma-separated group names (%s)" % ", ".join(GROUPS))
    ap.add_argument("--dry-run", action="store_true", help="print what would be set, change nothing")
    ap.add_argument("--check", action="store_true", help="read only: resolve and print every value now")
    ap.add_argument("--kit", help="kit folder or kit.json (default %s)" % rig_data.KIT_DIR)
    ap.add_argument("--plan", help="the automation plan as song.py writes it (default %s): LEAD PUMP is switched on "
                                   "for the LFO Amount lane it carries, when the set holds none" % PLAN)
    ap.add_argument("--port", type=int, default=live.PORT)
    o = ap.parse_args(argv)
    mode = "check" if o.check else "dry" if o.dry_run else "write"
    if o.only is not None:
        only = [x.strip().upper().replace(" ", "") for x in o.only.split(",") if x.strip()]
        bad = [g for g in only if g not in GROUPS]
        if bad or not only:
            print(f"unknown groups {bad}; groups: {GROUPS} (optional: {OPTIONAL})")
            return 2
    else:
        only = GROUPS if mode == "check" else [g for g in GROUPS if g not in OPTIONAL]
    bad = static_problems()
    if bad:
        print("names that rig_data.py does not have (nothing done):\n  " + "\n  ".join(bad))
        return 2
    kit = rig.KitBox(o.kit)
    try:
        lv = Live(port=o.port)
    except OSError as e:
        print(f"Live does not answer on {live.HOST}:{o.port} ({e}): nothing done")
        return 2
    try:
        if lv.dialog():
            print("Live shows a dialog:", lv.dialog())
            return 2
        print(f"v03_pass {mode}: {', '.join(g for g in GROUPS if g in only)}", flush=True)
        p = Pass(lv, mode, kit, plan=o.plan)
        for g in GROUPS:
            if g in only:
                p.group(g)
    except (OSError, LiveError) as e:
        print(f"ERROR talking to Live: {e}")
        return 2
    finally:
        with contextlib.suppress(OSError):
            lv.sock.close()
    for n in p.notes:
        print("NOTE ", n)
    for h in p.hand:
        print("BY HAND", h)
    for e in p.errs:
        print("ERROR", e)
    print(f"{len(p.errs)} errors" + (" (check: read only, nothing written)" if mode == "check" else ""))
    return 2 if p.errs else 0


if __name__ == "__main__":
    sys.exit(main())
