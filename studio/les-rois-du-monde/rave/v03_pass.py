#!/usr/bin/env python3
"""Rave Edit v03, pass on the open set: the device and mixer changes of the v03 arrangement review (section d.2).

    python3 v03_pass.py --check [--only GROUP,...]     read only: resolves every device, parameter, fader and send
                                                       below in the open set and prints its displayed value now,
                                                       the v02 value expected there and the v03 target
    python3 v03_pass.py --dry-run [--only GROUP,...]   what a run would set (reads Live, changes nothing)
    python3 v03_pass.py [--only GROUP,...]             sets the v03 values
    options: --kit PATH  kit folder or kit.json (default rig_data.KIT_DIR); the HOOVER fader is derived from it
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
  RISER    send HALL -12 dB -> off
  IMPACT   send HALL -8 -> -24 dB, IMPACT WIDTH 140 -> 100 %
  CRASH    send HALL -10 dB -> off (the sample decays on its own)
  HALL     HALL VERB Decay Time 3 -> 2 s, HALL EQ low-pass (48 dB) 6 -> 5 kHz
  PAD      PAD WIDTH 140 -> 110 % (review: 100-120 %)
  HOOVER   fader 3 dB under its v02 value (rel -9 -> -12): the hoover is now two accents
  LEAD     nothing yet: the lead is redesigned from the producer's fragment; its values come with that work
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
with the value the change gives from there, and not written.
  Nothing automated is overridden: an automated parameter, fader or send is reported, not written. No device, track
or clip is added or deleted. The set is not saved (the producer presses Cmd+S).
  Exit 0; 2 if anything failed, did not resolve or would not be written (in every mode, --check and --dry-run too).
"""
import argparse
import contextlib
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
LEAD = []          # the lead's values: designed elsewhere, from the producer's fragment (lead_b section 7.1)
ACID = [("ACID", "ACID 303", {"LP Res": 0.40})]                            # v02 0.55; nearest to "resonance 40 %"
VOXFX = [("VOX FX", "VOX EQ", {"1 Frequency A": "300 Hz", "8 Frequency A": "3 kHz"})]   # v02 400 Hz, 3.5 kHz
PARAMS = {"ROLL": ROLL, "NOISE": NOISE, "RISER": [], "IMPACT": IMPACT, "CRASH": [], "HALL": HALL, "PAD": PAD,
          "HOOVER": [], "LEAD": LEAD, "ACID": ACID, "VOXFX": VOXFX}

# Sends, absolute: {group: {track: {return: (v02, v03)}}}. v02: rig_data.mix (no later pass changed these sends).
SENDS = {
    "ROLL": {"ROLL": {"HALL": ("-18 dB", SEND_OFF), "PLATE": ("-14 dB", SEND_OFF)}},
    "NOISE": {"NOISE": {"HALL": ("-10 dB", SEND_OFF)}},
    "RISER": {"RISER": {"HALL": ("-12 dB", SEND_OFF)}},
    "IMPACT": {"IMPACT": {"HALL": ("-8 dB", "-24 dB")}},
    "CRASH": {"CRASH": {"HALL": ("-10 dB", SEND_OFF)}},
}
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
}
# Parameters whose change the review gives relative to v02 ("Simpler transpose -5 st", a 4th lower). As the faders,
# each is written only while it shows its v02 value (V02) or already its v03 value. Any other value was changed
# since v02: it is reported, with the value the change gives from it, and not written (exit 2).
GUARDED = {("ROLL", "ROLL SMP", "Transpose")}

GROUPS = ["ROLL", "NOISE", "RISER", "IMPACT", "CRASH", "HALL", "PAD", "HOOVER", "LEAD", "ACID", "VOXFX"]
OPTIONAL = ["ACID", "VOXFX"]


# ---------------------------------------------------------------------------- helpers
def fmt(v):
    if isinstance(v, bool):
        return "On" if v else "Off"
    if isinstance(v, dict):
        return "raw %g (%s)" % (v["raw"], v.get("expect", "?"))
    return str(v)


def generic(name):
    return re.sub(r"^\d ", "N ", name)        # EQ Eight band number, as rig_data.SEEN writes it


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
    keys = {(t, n, k) for g in GROUPS for t, n, settings in PARAMS[g] for k in settings}
    for key in sorted(GUARDED):
        if key not in keys:
            out.append(f"GUARDED: {' / '.join(key)} is in no table")
        elif key not in V02:
            out.append(f"GUARDED: {' / '.join(key)} has no v02 value in V02, so it cannot be guarded")
    return out


def find_row(rows, name):
    """The parameter row, found as live.py finds it: exact name, else one case-insensitive match."""
    hits = [r for r in rows if r["name"] == name] or [r for r in rows if str(r["name"]).lower() == name.lower()]
    return hits[0] if len(hits) == 1 else None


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
    def __init__(self, lv, mode, kit):
        self.lv, self.mode, self.kit = lv, mode, kit         # mode: "write", "dry" or "check"
        self.errs, self.notes = [], []
        self.rets = None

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
        if key in GUARDED and not holds(row, want) and not holds(row, V02[key]):
            out.append(self.guard_text(row, want, V02[key]))
        return out

    @staticmethod
    def guard_text(row, want, v02):
        """A GUARDED parameter shows neither its v02 nor its v03 value: what it shows and what the review's change,
        made from there, would give (for units that live.number does not scale: st, dB, %, ct, none)."""
        now, v03 = str(row["display"]), str(want.get("expect") if isinstance(want, dict) else want)
        text = (f"shows {now}, neither its v02 value {fmt(v02)} nor the v03 value {v03}: changed since v02? "
                "Not written")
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
                near = rig.nearest(k, [r["name"] for r in rows])
                self.errs.append(f"{track} {name}: no parameter {k!r} (nearest: {near})")
                print(f"    {k:16s} NOT FOUND; nearest {near}", flush=True)
                continue
            problems = self.problems(dev, (track, name, k), want, row)
            v02 = V02.get((track, name, k))
            at = "= v03" if holds(row, want) else "v02 ?" if v02 is None else "= v02" if holds(row, v02) else "OTHER"
            print(f"    {k:16s} now {str(row['display']):12s} v02 {fmt(v02) if v02 is not None else '?':9s} "
                  f"v03 {fmt(want):18s} {at}" + (f"  PROBLEM: {'; '.join(problems)}" if problems else ""), flush=True)
            self.errs += [f"{track} {name} {k}: {p}" for p in problems]
            if at == "OTHER" and (track, name, k) not in GUARDED:      # a GUARDED one is already a PROBLEM
                self.notes.append(f"{track} {name} {k} shows {row['display']}, not its v02 value {fmt(v02)} "
                                  f"(changed since v02?); the pass sets {fmt(want)}")

    def set_params(self, head, track, name, dev, settings):
        """--dry-run or write of one device. Every value is checked first (problems()); if one fails, nothing is
        written on the device. An item is written as its index in the list read here, a switch turned on after the
        rest of its band (write_rank), and the first failed write stops the device. Then every value written is
        read back."""
        rows = self.lv.params(dev)
        plan, bad = [], []
        for k, want in settings.items():
            row = find_row(rows, k)
            if row is None:
                bad.append(f"{k}: no parameter {k!r} (nearest: {rig.nearest(k, [r['name'] for r in rows])})")
                continue
            found = self.problems(dev, (track, name, k), want, row)
            bad += [f"{k}: {p}" for p in found]
            if not found:
                plan.append((k, want, {"raw": float(row["min"]) + item_index(row, want)} if named(want) else want))
        if bad:
            self.errs += [f"{track} {name} {b}" for b in bad]
            print(f"{head} " + ("would write nothing on this device" if self.mode == "dry" else
                                "NOT WRITTEN (nothing on this device)") + ": " + "; ".join(bad), flush=True)
            return
        plan.sort(key=lambda x: write_rank(x[1]))
        if self.mode == "dry":
            print(f"{head} would set " + ", ".join(f"{k} {fmt(want)}" for k, want, _ in plan), flush=True)
            return
        before = {r["name"]: r["display"] for r in rows}
        tried, left = [], []
        for i, (k, want, value) in enumerate(plan):
            tried.append((k, want))
            try:
                self.lv.set_param(dev, k, value)
            except LiveError as e:
                left = [x[0] for x in plan[i + 1:]]
                self.errs.append(f"{track} {name} {k}: {e}" + (f" (so not written: {', '.join(left)})" if left else ""))
                tried[-1] = (k, None)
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
        print(f"{head} " + (", ".join(done) or "nothing set") + (f"; NOT WRITTEN: {', '.join(left)}" if left else ""),
              flush=True)

    # ------------------------------------------------------------------ mixer
    def shown(self, p):
        return str(self.lv.call(p + ".str_for_value", self.lv.get(p + ".value")))

    def mixer_one(self, label, track, what, p, v02, want, write, guard, how=""):
        """One fader or send: --check, --dry-run or write with read-back. `guard`: refuse a value moved since v02."""
        head = f"{label:7s} {track:12s} {what:14s}"
        now = self.shown(p)
        state = self.lv.get(p + ".automation_state")
        at = "= v03" if near_db(now, want) else "= v02" if near_db(now, v02) else "OTHER"
        problems = [f"automated (state {state}): not overridden"] if state else []
        if guard and at == "OTHER":
            problems.append(f"shows {now}, neither its v02 value {v02} nor the v03 value {want}: moved since v02? "
                            f"Not written. If {now} is the producer's level, give it as the v02 value in FADERS")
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
                    self.mixer_one(label, track, "send " + ret, p, v02, want, guard=False,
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
        self.params(PARAMS[g], g)
        self.sends(g)
        self.faders(g)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="v03_pass.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", help="comma-separated group names (%s)" % ", ".join(GROUPS))
    ap.add_argument("--dry-run", action="store_true", help="print what would be set, change nothing")
    ap.add_argument("--check", action="store_true", help="read only: resolve and print every value now")
    ap.add_argument("--kit", help="kit folder or kit.json (default %s)" % rig_data.KIT_DIR)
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
        p = Pass(lv, mode, kit)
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
    for e in p.errs:
        print("ERROR", e)
    print(f"{len(p.errs)} errors" + (" (check: read only, nothing written)" if mode == "check" else ""))
    return 2 if p.errs else 0


if __name__ == "__main__":
    sys.exit(main())
