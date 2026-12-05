#!/usr/bin/env python3
"""Rave Edit v02, pass on the open set: the producer's notes on v01, translated into device values.

    python3 v02_pass.py [--dry-run] [--only KICK,BASS,...]

The notes (French, from the producer): the kick is too "hard", it must be heavier but airy (hypnotic / fast techno),
dry ("sec"); the bass must be clear but powerful; the sidechain and the low end as in DJ Reynea; a "kssss" is heard
in the background; the lead still sounds artificial (LEAD_TIMBRE, filled once track B's lead is measured).

Groups (--only takes group names; default: all of them, in this order):
  TOP        the "kssss": shorter, darker open hat; darker ride; low-passed roll; lead top end and clip down
  VOX        vocal top end: low-pass 11 -> 9 kHz, a 2.5 dB dip at 7 kHz (sibilance)
  RETURNS    hall low-pass 8 -> 6 kHz, plate 12 -> 8 kHz
  MASTER     less limiting and soft clip (v01: -6.3 LUFS, true peak +0.7 dBTP), true-peak limiter at -0.5 dB
  KICK       new one-shot (warm even harmonics, short clean click), tail on Bb1, no clipper, Drum Buss Boom on Bb1
             for a long sub tail (Reynea: 20-120 Hz still within 20 dB at 0.84 beat), Drum Buss compressor off
  SIDECHAIN  short, deep duck on every device named SIDECHAIN, keyed by the kick's attack only (S/C EQ high-pass
             150 Hz: the long sub tail does not hold it). Reynea's music layers: about 10 dB down at the beat,
             back to 50 % at 109 ms (0.26 beat), -3 dB at 124 ms. v01: 5 dB, back to 50 % at 237 ms.
  BASS       the bass moves above the kick's tail (Reynea: 2nd harmonic 3.4 dB over the fundamental, bass 8.7 dB
             under the kick in 30-250 Hz; v01: 20 dB under): high-pass 90 Hz on the root layer, octave layer up,
             less clip, faders raised
  LEAD       the lead's timbre (LEAD_TIMBRE; empty until the analysis of track B's lead is in)
  ROLL       the noise heard just before the words (producer's note on v02). Measured on the v01 takes
             (measure/pre_vox.py): in the 2 beats before 4 of the 5 full choruses the 909 roll is the loudest
             4-16 kHz source (master 4-16 kHz 10-15 dB above the groove's), and it runs under the hooks of both
             builds. The four fills right before a chorus (clips GROOVE A, PEAK 1, DROP 2A and PEAK 2 of ROLL, bars
             40, 120, 161, 177) are muted with mute_clips.py, not here; this group darkens the builds' roll and
             takes it 2 dB down.

Every write is read back (live.py raises when Live shows another value). Fader values are absolute, so a second
run sets the same values again. Nothing is deleted: a device that goes is switched off. The set is not saved
(the producer presses Cmd+S). Exit 0, 2 if something failed.

Measured basis (numbers only, scratchpad runs of measure/lowend_metrics.py and kick_pick.py):
  * kick one-shots, after tuning the tail to Bb1: current "15 (2)" has its click 30 dB down only at 70 ms, a
    knock at -17 dB and odd harmonics (h3 -10 dB, h2 -44 dB): the "hard" sound, made harder by the Analog Clip.
    "37 (2)": click down at 38 ms (Reynea 42 ms), knock -42 dB, h2 -7.5 / h3 -18.6 dB (Reynea -10.5 / -17.8).
    Its sub falls fast (-13 dB at 150 ms; Reynea's sub peaks near 190 ms): the Drum Buss Boom on Bb1 adds it.
  * low end in the peaks, 120-250 Hz on the 3rd 16th (bass) against 120-250 Hz on the 1st 16th (kick):
    Reynea -4 dB, track B -23 dB, v01 -25 dB. 60-120 Hz: Reynea -5 dB, v01 -16 dB. Both references put the
    bass's fundamental at 116-140 Hz with little below 60 Hz: the kick owns the sub, the bass the 120-250 band.
    In v01 the octave layer (BASS OCT, 139-208 Hz) was 6 dB under the root layer and clipped (h2 +1.5 dB).
"""
import json
import shutil
import sys
from pathlib import Path

from live import Live, LiveError

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rig_data  # noqa: E402

KIT = Path(rig_data.KIT_DIR)
KICK_SOURCE = Path.home() / ("Library/Caches/Ableton/PackDownloads/User Library/Samples/Studio Brootle Kicks/"
                             "Studio Brootle - free kicks pack 37 (2).wav")
KICK_FILE = KIT / "kick_v02.wav"              # copied into the project, like kit_prep's kit
KICK_TUNE = (7, 25)                           # +7.25 semitones puts the 150-210 ms tail on Bb1 (58.27 Hz)
HAT_END_MS = 120                              # v01: 185 ms

# (track, device name, {parameter: value}); values as Live displays them, {"raw": x} for a raw value
TOP = [
    ("HAT OFF", "HAT OFF EQ", {"7 Gain A": "-2 dB"}),              # v01 +1 dB shelf at 10 kHz
    ("HAT OFF", "HAT OFF SAT", {"Device On": "Off"}),              # its soft-sine harmonics fed the hiss
    ("RIDE", "RIDE EQ", {"7 Filter On A": "On", "7 Filter Type A": "High Shelf", "7 Frequency A": "8 kHz",
                         "7 Gain A": "-4 dB"}),
    ("ROLL", "ROLL EQ", {"8 Filter On A": "On", "8 Filter Type A": "Low Pass 12dB", "8 Frequency A": "7 kHz"}),
    ("ROLL", "ROLL SAT", {"Drive": "1 dB", "Output": "-1 dB"}),    # v01 3 dB
    ("LEAD", "LEAD SUPERSAW", {"Flt 1 Freq": "6.5 kHz"}),          # v01 11 kHz
    ("LEAD", "LEAD EQ", {"7 Gain A": "0 dB"}),                     # v01 +1.5 dB shelf at 10 kHz
    ("LEAD", "LEAD SAT", {"Drive": "2 dB", "Output": "-2 dB"}),    # v01 4 dB
]
VOX_TRACKS = ["VOX REFRAIN", "VOX HOOK A", "VOX HOOK B"]   # not VOX FX: its band is already 400 Hz - 3.5 kHz
VOX = {"4 Filter On A": "On", "4 Filter Type A": "Bell", "4 Frequency A": "7 kHz", "4 Gain A": "-2.5 dB",
       "4 Q A": 1.5, "8 Frequency A": "9 kHz"}
RETURNS = [("HALL", "HALL EQ", {"8 Frequency A": "6 kHz"}), ("PLATE", "PLATE EQ", {"8 Frequency A": "8 kHz"})]
MASTER = [
    ("MASTER", "MASTER CLIP", {"Drive": "1.5 dB"}),                # v01 3 dB, output 0
    ("MASTER", "MASTER LIMIT", {"Input Gain": "1.5 dB", "Mode": "True Peak", "Ceiling": "-0.5 dB"}),   # v01 +4 dB
]
KICK = [
    ("KICK", "KICK SMP", {"Transpose": {"raw": KICK_TUNE[0]}, "Detune": {"raw": KICK_TUNE[1]}, "Fade Out": "30 ms"}),
    ("KICK", "KICK DRIVE", {"Device On": "Off"}),                  # the Analog Clip added the odd harmonics
    ("KICK", "KICK EQ", {"2 Gain A": "1 dB", "4 Gain A": "0 dB"}), # v01 +2 dB at 150 Hz and at 3.5 kHz
    ("KICK", "KICK BUSS", {"Drive": "5 %", "Transients": -0.3,     # negative: attack kept, sustain above 100 Hz cut
                           "Compressor On": "Off",                 # Reynea's kick keeps its crest (8-9 dB)
                           "Boom Freq": "58.3 Hz", "Boom Amt": "25 %", "Boom Decay": "60 %"}),   # on the tail
]
# Key: the kick, Post FX, high-passed so that only its attack (first ~40 ms, above 150 Hz) drives the duck.
# v01: S/C EQ low-pass 150 Hz, ratio 8, threshold -16 dB, attack 0.3 ms, release 170 ms.
DUCK = {"S/C EQ On": "On", "S/C EQ Type": "High pass", "S/C EQ Freq": "150 Hz", "Ratio": 20, "Threshold": "-30 dB",
        "Attack": "1 ms", "Release": "25 ms", "Knee": "6 dB"}
DUCK_VOX = {"Attack": "10 ms"}     # the voice keeps its consonants
DEPTH = {   # Dry/Wet of SIDECHAIN. With about 25 dB of reduction at the floor, dip = -20*log10(1 - w):
            # 70 % = 10.5 dB, 66 % = 9.4 dB, 60 % = 8 dB, 55 % = 6.9 dB, 40 % = 4.4 dB
    "LEAD": "70 %", "PAD": "70 %", "STAB m": "66 %", "STAB M": "66 %", "HOOVER": "66 %", "ARP": "66 %",
    "ACID": "55 %", "NOISE": "60 %", "RISER": "40 %", "IMPACT": "40 %",
    "VOX REFRAIN": "40 %", "VOX HOOK A": "40 %", "VOX HOOK B": "40 %", "VOX FX": "50 %",
    "HALL": "70 %", "DELAY": "66 %", "PLATE": "66 %",
}
BASS = [
    ("BASS OCT", "BASS OCT SAT", {"Drive": "3 dB", "Output": "-3 dB"}),     # v01 8 dB: h2 was above the fundamental
    ("BASS OCT", "BASS OCT EQ", {"8 Frequency A": "1.5 kHz"}),              # v01 3 kHz: less mid, clearer
    ("BASS OFF", "BASS SAT", {"Drive": "3 dB", "Output": "-3 dB"}),         # v01 5 dB
    ("BASS OFF", "BASS EQ", {"1 Filter Type A": "High Pass 12dB", "1 Frequency A": "90 Hz"}),   # v01 48 dB at 50 Hz
]
FADERS = {   # absolute, dB (v01: HAT OFF -20.3, RIDE -24, ROLL -12.3, BASS OFF -13.3, BASS OCT -19.3)
    "TOP": {"HAT OFF": -22.3, "RIDE": -26.0, "ROLL": -14.3},
    "BASS": {"BASS OFF": -4.5, "BASS OCT": -6.0},     # first step toward 8.7 dB under the kick; then measured
}
LEAD_TIMBRE = []   # (track, device, {parameter: value}) from the analysis of track B's lead
ROLL = [("ROLL", "ROLL EQ", {"8 Frequency A": "5.5 kHz"})]     # low-pass 12 dB, v02 7 kHz
FADERS["ROLL"] = {"ROLL": -16.3}                                # v02 -14.3 (v01 -12.3)

GROUPS = ["TOP", "VOX", "RETURNS", "MASTER", "KICK", "SIDECHAIN", "BASS", "LEAD", "ROLL"]


class Pass:
    def __init__(self, lv, dry):
        self.lv, self.dry, self.errs = lv, dry, []

    def device(self, track, name):
        tpath = self.lv.track(track)
        hits = [d for d in self.lv.devices(tpath) if d["name"] == name]
        if len(hits) != 1:
            raise LiveError(f"{track}: {len(hits)} devices named {name!r}")
        return f"{tpath}.devices[{hits[0]['index']}]"

    def params(self, rows, label):
        for track, name, settings in rows:
            try:
                dev = self.device(track, name)
                if self.dry:
                    print(f"{label:9s} {track:12s} {name:14s} would set {settings}", flush=True)
                    continue
                shown = self.lv.set_params(dev, settings)
                print(f"{label:9s} {track:12s} {name:14s} " + ", ".join(f"{k} {v}" for k, v in shown.items()),
                      flush=True)
                for k, want in settings.items():      # raw values are not checked by live.py: check them here
                    if isinstance(want, dict) and "raw" in want:
                        got = self.lv.get(self.lv.param_path(dev, k) + ".value")
                        if abs(float(got) - float(want["raw"])) > 1e-6:
                            self.errs.append(f"{track} {name} {k}: raw {got}, wanted {want['raw']}")
            except LiveError as e:
                self.errs.append(f"{track} {name}: {e}")

    def prop(self, dev, key, value, label):
        if self.dry:
            print(f"{label:9s} {dev}.{key} would be {value}", flush=True)
            return
        ok, err = self.lv.try_({"set": f"{dev}.{key}", "value": value})
        got = self.lv.get(f"{dev}.{key}")
        print(f"{label:9s} {dev}.{key} = {got}", flush=True)
        if not ok or got != value:
            self.errs.append(f"{dev}.{key}: wanted {value}, got {got} ({'' if ok else err})")

    def faders(self, label):
        for track, want in FADERS.get(label, {}).items():
            try:
                tpath = self.lv.track(track)
                p = f"{tpath}.mixer_device.volume"
                before = self.lv.call(p + ".str_for_value", self.lv.get(p + ".value"))
                if self.dry:
                    print(f"{label:9s} {track:12s} fader {before} would be {want:+.1f} dB", flush=True)
                    continue
                self.lv.mixer(tpath, volume_db=want)
                after = self.lv.call(p + ".str_for_value", self.lv.get(p + ".value"))
                print(f"{label:9s} {track:12s} fader {before} -> {after}", flush=True)
                got = float(str(after).split()[0])
                if abs(got - want) > 0.15:
                    self.errs.append(f"{track}: fader shows {after}, wanted {want:+.1f} dB")
            except (LiveError, ValueError) as e:
                self.errs.append(f"{track} fader: {e}")

    # ------------------------------------------------------------------ groups
    def top(self):
        try:
            dev = self.device("HAT OFF", "HAT OFF SMP")
            kit = json.loads((KIT / "kit.json").read_text(encoding="utf-8"))
            onset = float(kit["roles"]["hat_open"].get("onset_ms") or 0.0)
            rate, length = self.lv.get(dev + ".sample.sample_rate"), self.lv.get(dev + ".sample.length")
            self.prop(dev, "sample.end_marker", int(min(length, round((onset + HAT_END_MS) / 1000.0 * rate))), "TOP")
        except (LiveError, OSError, KeyError, ValueError) as e:
            self.errs.append(f"HAT OFF end marker: {e}")
        self.params(TOP, "TOP")
        self.faders("TOP")

    def vox(self):
        self.params([(t, "VOX EQ", VOX) for t in VOX_TRACKS], "VOX")

    def returns(self):
        self.params(RETURNS, "RETURNS")

    def master(self):
        self.params(MASTER, "MASTER")

    def kick(self):
        try:
            dev = self.device("KICK", "KICK SMP")
            if not self.dry:
                if not KICK_FILE.is_file():
                    shutil.copy2(KICK_SOURCE, KICK_FILE)
                got = self.lv.load_sample(dev, KICK_FILE)
                print(f"KICK      sample {got}", flush=True)
            else:
                print(f"KICK      would load {KICK_SOURCE.name} (copied to {KICK_FILE})", flush=True)
            self.prop(dev, "sample.warping", 0, "KICK")
            self.prop(dev, "playback_mode", 1, "KICK")                  # One-Shot
            if not self.dry:
                length = self.lv.get(dev + ".sample.length")
                self.prop(dev, "sample.start_marker", 0, "KICK")
                self.prop(dev, "sample.end_marker", int(length), "KICK")   # the whole hit: -40 dB at 223 ms
        except (LiveError, OSError) as e:
            self.errs.append(f"KICK sample: {e}")
        self.params(KICK, "KICK")

    def sidechain(self):
        for track, depth in DEPTH.items():
            try:
                self.device(track, "SIDECHAIN")
            except LiveError as e:
                self.errs.append(str(e))
                continue
            duck = dict(DUCK, **(DUCK_VOX if track.startswith("VOX") else {}))
            self.params([(track, "SIDECHAIN", dict(duck, **{"Dry/Wet": depth}))], "SIDECHAIN")

    def bass(self):
        self.params(BASS, "BASS")
        self.faders("BASS")

    def lead(self):
        if not LEAD_TIMBRE:
            print("LEAD      nothing yet (LEAD_TIMBRE is empty)")
        self.params(LEAD_TIMBRE, "LEAD")

    def roll(self):
        self.params(ROLL, "ROLL")
        self.faders("ROLL")


def main():
    a = sys.argv[1:]
    if "-h" in a or "--help" in a:
        print(__doc__)
        return 0
    only = [x.strip().upper() for x in a[a.index("--only") + 1].split(",")] if "--only" in a else GROUPS
    bad = [g for g in only if g not in GROUPS]
    if bad:
        print(f"unknown groups {bad}; groups: {GROUPS}")
        return 2
    lv = Live()
    if lv.dialog():
        print("Live shows a dialog:", lv.dialog())
        return 2
    p = Pass(lv, "--dry-run" in a)
    for g in GROUPS:
        if g in only:
            getattr(p, g.lower())()
    for e in p.errs:
        print("ERROR", e)
    print(f"{len(p.errs)} errors")
    return 2 if p.errs else 0


if __name__ == "__main__":
    sys.exit(main())
