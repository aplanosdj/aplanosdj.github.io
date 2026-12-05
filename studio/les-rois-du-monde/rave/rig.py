#!/usr/bin/env python3
"""Rave Edit: builds the whole sound of the open Live set (instruments, effects, pump, returns, master,
mixer) from the table in rig_data.py, through live.py. Standard library only: plain `python3` on the Mac.

Live must have the base set open: the 24 tracks of SPEC.md section 4, the returns HALL / DELAY / PLATE and
the master, without devices. rig.py only inserts, names, sets and (with --rebuild) deletes devices and sets
mixer values on those tracks. It never saves, opens or closes a set and never touches the transport.

    python3 rig.py --list-devices            native device names of the table, one quoted name per line:
                                             python3 rig.py --list-devices | xargs python3 live.py catalogue device_catalogue.json
    python3 rig.py --check device_catalogue.json
                                             every parameter name and wanted value of the table against that
                                             catalogue, without Live; all problems at once, nearest names given
    python3 rig.py --unsure                  names and items never seen working before, and open doubts
    python3 rig.py --chains                  track: devices in order
    python3 rig.py --dry-run                 what a run would do (reads Live when it answers, changes nothing)
    python3 rig.py                           build every table track that has no device yet
    python3 rig.py --only "KICK,HAT OFF"     only these tracks (names of SPEC, HALL, DELAY, PLATE, MASTER)
    python3 rig.py --only "PAD" --rebuild    delete the devices of the NAMED tracks, then build them again
    python3 rig.py --update                  set the table again on tracks whose chain already matches it
                                             (no insert, no delete): after a correction in rig_data.py
    python3 rig.py --selftest                the whole rig against mock_live.py, in a temporary folder
    options: --kit PATH (folder or kit.json), --report PATH, --host H, --port N

Rules of a run
  * A track that already has devices is skipped (nothing is read into it, its mixer is left alone), unless
    --update (chain must match the table) or --rebuild together with --only naming it. Nothing is ever
    deleted on a track that was not named in --only.
  * A wrong parameter name, item or value does not stop the run: the error is kept, the rest is applied,
    and the complete list is printed at the end. Exit status: 0 nothing to correct, 2 something to correct
    (also when a skipped track still has open errors from an earlier run), 1 Live not reachable.
  * A kit role that kit.json lacks, or whose file is absent, is reported; that track is left as it is.
  * After each track the device list, every displayed parameter value and the mixer are read back and
    written to the report (default: <project>/Samples/Imported/rig_report.json, next to the kit folder).
"""
import argparse
import contextlib
import copy
import difflib
import io
import json
import os
import re
import sys
import tempfile
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import live as live_mod                                   # noqa: E402
from live import Live, LiveError, NUM, number             # noqa: E402
import rig_data as data                                   # noqa: E402
from rig_data import EndFrac, EndMs, Kit, Raw             # noqa: E402


class Missing(Exception):
    """A kit role, file or number that the table needs is not there."""


# ---------------------------------------------------------------------------- names, units, values
def alts(key):
    return [k.strip() for k in key.split("|") if k.strip()]


def pick_name(key, names):
    """First alternative of `key` that the device has (exact, then one case-insensitive match)."""
    for cand in alts(key):
        if cand in names:
            return cand
    for cand in alts(key):
        hits = [n for n in names if n.lower() == cand.lower()]
        if len(hits) == 1:
            return hits[0]
    return None


def nearest(key, names, n=6):
    out = []
    for cand in alts(key):
        out += difflib.get_close_matches(cand, names, n=n, cutoff=0.5)
        words = [w for w in re.split(r"[^a-z0-9]+", cand.lower()) if len(w) > 2]
        out += [x for x in names if any(w in x.lower() for w in words)]
    seen = []
    for x in out:
        if x not in seen:
            seen.append(x)
    return seen[:n]


UNITS = {"hz": "Hz", "khz": "Hz", "ms": "time", "s": "time", "sec": "time", "db": "dB", "%": "%", "st": "st",
         "ct": "ct", "cent": "ct", "°": "deg", "deg": "deg"}


def unit_of(text):
    """Unit class of a displayed value: Hz, time, dB, %, st, ct, deg or '' (none / unknown)."""
    if not isinstance(text, str):
        return ""
    t = text.strip().lower()
    m = NUM.search(t)
    if m:
        rest = t[m.end():]
    elif "inf" in t:
        rest = t.split("inf", 1)[1]
    else:
        return ""
    m = re.match(r"\s*([a-z%°]+)", rest)
    return UNITS.get(m.group(1), "") if m else ""


def close(a, b):
    return a is not None and b is not None and abs(a - b) <= max(0.03 * abs(b), 0.06)   # as live.py set_param


def show(v):
    return v if isinstance(v, (str, int, float, bool)) or v is None else repr(v)


def check_shown(shown, expect):
    """After a raw set: the display must read `expect` (number and unit)."""
    if not close(number(shown), number(expect)) or unit_of(expect) not in ("", unit_of(shown)):
        raise LiveError("set as internal value, but Live shows %r where %r was expected" % (shown, expect))


def end_number(text):
    """Number at one end of a displayed range; an 'inf' end is open ('inf : 1', '-inf dB')."""
    if isinstance(text, str) and "inf" in text.lower():
        return float("-inf") if "-inf" in text.lower().replace(" ", "") else float("inf")
    return number(text)


def check_value(row, want):
    """Problems of a wanted value against one catalogue row (same rules as live.py set_param)."""
    lo, hi = row.get("min"), row.get("max")
    if isinstance(want, bool):
        return []
    if isinstance(want, Raw):
        if want.value in ("min", "max"):
            return []
        if lo is None or hi is None or not min(lo, hi) - 1e-9 <= want.value <= max(lo, hi) + 1e-9:
            return ["internal value %r outside %r .. %r" % (want.value, lo, hi)]
        if want.expect and unit_of(want.expect) not in ("", unit_of(row.get("display_max")) or unit_of(row.get("display"))):
            return ["expected display %r, but Live shows values like %r" % (want.expect, row.get("display_max"))]
        return []
    items = [str(x) for x in (row.get("items") or [])]
    if row.get("quantized"):
        if isinstance(want, str) and want.lower() in [x.lower() for x in items]:
            return []
        if isinstance(want, (int, float)) and not items:
            return [] if min(lo, hi) <= want <= max(lo, hi) else ["%r outside %r .. %r" % (want, lo, hi)]
        w = number(want)
        if w is None or w not in [number(x) for x in items]:
            return ["%r is not one of the items %s" % (want, items)]
        return []
    w = number(want)
    span = "%r .. %r" % (row.get("display_min"), row.get("display_max"))
    if w is None:
        return ["%r holds no number and the parameter has no items (Live shows %s)" % (want, span)]
    dlo, dhi = end_number(row.get("display_min")), end_number(row.get("display_max"))
    out = []
    if dlo is None or dhi is None:
        out.append("Live shows %s: no number to search, use an item name or Raw()" % span)
    elif not min(dlo, dhi) - max(0.03 * abs(w), 0.06) <= w <= max(dlo, dhi) + max(0.03 * abs(w), 0.06):
        out.append("%r outside what Live shows: %s" % (want, span))
    wu = unit_of(want)
    du = unit_of(row.get("display_max")) or unit_of(row.get("display_min")) or unit_of(row.get("display"))
    if wu and du != wu:
        out.append("unit: wanted %r, but Live shows %s (current %r)" % (want, span, row.get("display")))
    return out


# ---------------------------------------------------------------------------- kit.json
class KitBox:
    """kit.json as kit_prep.py writes it: roles[role] = {file, simpler_transpose, simpler_detune_cents,
    peak_dbfs, onset_ms, sample_rate, ...}, processing[role] = text, or {..., sim: {...}} for the kicks."""

    def __init__(self, path=None):
        p = Path(path).expanduser() if path else data.KIT_DIR
        self.file = p if p.suffix.lower() == ".json" else p / "kit.json"
        self.dir = self.file.parent
        self.kit, self.problem = None, None
        try:
            self.kit = json.loads(self.file.read_text(encoding="utf-8"))
            if not isinstance(self.kit.get("roles"), dict):
                self.kit, self.problem = None, "%s has no 'roles' table" % self.file
        except OSError as e:
            self.problem = "kit.json not readable: %s (%s)" % (self.file, e.strerror or e)
        except ValueError as e:
            self.problem = "kit.json is not valid JSON: %s (%s)" % (self.file, e)

    def entry(self, role):
        e = ((self.kit or {}).get("roles") or {}).get(role)
        return e if isinstance(e, dict) else None

    def sample(self, role):
        if self.kit is None:
            raise Missing(self.problem)
        e = self.entry(role)
        if e is None or not e.get("file"):
            raise Missing("kit.json has no role %r (%s)" % (role, self.file))
        f = self.dir / str(e["file"])
        if not f.is_file():
            raise Missing("the file of role %r is absent: %s" % (role, f))
        return f

    def number(self, role, field):
        if field.startswith("sim."):
            node = ((self.kit or {}).get("processing") or {}).get(role)
            node = node.get("sim") if isinstance(node, dict) else None
            field = field[4:]
        else:
            node = self.entry(role)
        for part in field.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        return float(node) if isinstance(node, (int, float)) and not isinstance(node, bool) else None

    def value(self, k, role):
        role = k.role or role
        v = self.number(role, k.field) if role else None
        if v is None:
            if k.default is None:
                raise Missing("kit.json has no number %r for role %r" % (k.field, role))
            v = float(k.default)
        if k.lo is not None:
            v = max(float(k.lo), v)
        if k.hi is not None:
            v = min(float(k.hi), v)
        v = round(v * k.scale, k.digits)
        return int(v) if k.digits == 0 else v

    def want(self, want, role):
        """Table value -> what live.py gets (Kit values resolved)."""
        if not isinstance(want, Kit):
            return want
        v = self.value(want, role)
        text = ("%g %s" % (v, want.unit)).strip()
        if want.raw:
            return Raw(v, expect=text if want.unit else None)
        return text if want.unit else v

    def prop(self, value, role):
        if isinstance(value, Kit):
            return self.value(value, role)
        if isinstance(value, EndFrac) and isinstance(value.fraction, Kit):
            return EndFrac(self.value(value.fraction, role))
        return value

    def roles_of(self, spec):
        """Kit roles a track needs a file for."""
        return [d["role"] for d in spec["chain"] if d.get("role")]


# ---------------------------------------------------------------------------- table views
def native_devices(table):
    out = []
    for spec in table.values():
        for d in spec["chain"]:
            if d["device"] not in out:
                out.append(d["device"])
    return out


def seen_name(native, name):
    return re.sub(r"^\d ", "N ", name) in data.SEEN.get(native, [])


def unsure(table):
    """{native: {"names": {key: [example, where...]}, "items": {...}, "props": {...}}} for all that was never
    seen working on this Mac."""
    out = {}
    for track, spec in table.items():
        for d in spec["chain"]:
            box = out.setdefault(d["device"], {"names": {}, "items": {}, "props": {}})
            for key, want in d["params"].items():
                generic = "|".join(re.sub(r"^\d ", "N ", a) for a in alts(key))
                if not any(seen_name(d["device"], a) for a in alts(key)):
                    box["names"].setdefault(generic, [show(want), "%s / %s" % (track, d["name"])])
                elif isinstance(want, str) and unit_of(want) == "" and number(want) is None or \
                        (isinstance(want, str) and (d["device"], generic) in data.SEEN_ITEMS):
                    if want not in data.SEEN_ITEMS.get((d["device"], generic), []):
                        box["items"].setdefault("%s = %r" % (generic, want), "%s / %s" % (track, d["name"]))
            for key, value in d["props"].items():
                box["props"].setdefault(key, [show(value), "%s / %s" % (track, d["name"])])
    return out


def cmd_list_devices(table, say):
    for n in native_devices(table):
        say('"%s"' % n)
    return 0


def cmd_chains(table, say):
    for track, spec in table.items():
        say("%-12s %s" % (track + ":", " > ".join('%s "%s"' % (d["device"], d["name"]) for d in spec["chain"])))
    return 0


def cmd_unsure(table, say):
    u = unsure(table)
    say("Parameter names, items and properties of the table that were never seen working on this Mac")
    say("(seen = set by the earlier build, tools/live/rois_plan_*.json). 'N' = EQ Eight band number.\n")
    for native in native_devices(table):
        box = u[native]
        say("%s: %d names, %d items, %d properties unsure" % (native, len(box["names"]), len(box["items"]), len(box["props"])))
        for key, (example, where) in box["names"].items():
            say('    name  "%s"   e.g. %r on %s' % (key, example, where))
        for key, where in box["items"].items():
            say("    item  %s   on %s" % (key, where))
        for key, (example, where) in box["props"].items():
            say("    prop  %s = %r   on %s   (LOM property, not in the catalogue)" % (key, example, where))
    say("\nDoubts about what a value does:")
    for (native, key), text in data.DOUBTS.items():
        say('  %s "%s": %s' % (native, key, text))
    return 0


def cmd_check(table, cat_file, kit, say):
    try:
        cat = json.loads(Path(cat_file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        say("cannot read the catalogue %s: %s" % (cat_file, e))
        return 1
    found = {}          # native -> {problem text: [where]}
    checked = confirmed = 0
    still_unsure, props = {}, {}

    def add(native, text, where):
        found.setdefault(native, {}).setdefault(text, []).append(where)

    for track, spec in table.items():
        for d in spec["chain"]:
            native, where = d["device"], "%s / %s" % (track, d["name"])
            for key, value in d["props"].items():
                props.setdefault("%s.%s" % (native, key), where)
            entry = cat.get(native)
            if not isinstance(entry, dict):
                add(native, "the device is not in the catalogue (run live.py catalogue with it)", where)
                continue
            if "error" in entry or not isinstance(entry.get("parameters"), list):
                add(native, "Live could not insert or read it: %s" % entry.get("error", "no parameters"), where)
                continue
            rows = {r["name"]: r for r in entry["parameters"]}
            for key, want in d["params"].items():
                checked += 1
                name = pick_name(key, list(rows))
                if name is None:
                    near = nearest(key, list(rows))
                    add(native, 'parameter "%s": not on the device. Nearest: %s' % (
                        key, ", ".join('"%s"' % x for x in near) or "none"), where)
                    continue
                if not any(seen_name(native, a) for a in alts(key)):
                    confirmed += 1
                try:
                    w = kit.want(want, d.get("role"))
                except Missing as e:
                    add(native, 'parameter "%s": %s' % (name, e), where)
                    continue
                for msg in check_value(rows[name], w):
                    add(native, 'parameter "%s" = %r: %s' % (name, show(w), msg), where)
    n = sum(len(v) for v in found.values())
    say("rig.py --check %s" % cat_file)
    say("kit values: %s" % ("from %s" % kit.file if kit.kit else "defaults of the table (%s)" % kit.problem))
    say("%d parameter entries of the table checked, %d distinct problems.\n" % (checked, n))
    for native in native_devices(table):
        for text, where in found.get(native, {}).items():
            more = "" if len(where) <= 3 else " and %d more" % (len(where) - 3)
            say("  %s: %s\n      used on %s%s" % (native, text, "; ".join(where[:3]), more))
    if not n:
        say("  no problem: every parameter name exists and every wanted value fits what Live displays.")
    say("\n%d entries use names that were unsure and are now found in the catalogue." % confirmed)
    say("Not checkable here (LOM properties, only tried when applied): %s" % ", ".join(sorted(props)))
    return 2 if n else 0


# ---------------------------------------------------------------------------- Live client
class RigLive(Live):
    """live.py reads all parameter names of a device again for every set_param. This keeps them per device
    path until the device list of a track changes (forget())."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._pnames = {}

    def names(self, seq_path):
        if seq_path.endswith(".parameters"):
            if seq_path not in self._pnames:
                self._pnames[seq_path] = super().names(seq_path)
            return self._pnames[seq_path]
        return super().names(seq_path)

    def forget(self):
        self._pnames.clear()


def is_name(found, wanted):
    """Live shows the return HALL as "A-HALL"."""
    return found == wanted or bool(re.fullmatch(r"[A-Z]-" + re.escape(wanted), found or ""))


def fmt_problem(p):
    head = "[%s]" % p["track"]
    if p.get("device"):
        head += " %s (%s)" % (p["device"], p.get("native", "?"))
    what = {"param": "parameter", "value": "parameter", "prop": "property", "sample": "sample", "insert": "insert",
            "mixer": "mixer", "kit": "kit", "track": "track", "chain": "chain", "readback": "read-back",
            "device": "device", "delete": "delete"}.get(p["kind"], p["kind"])
    if p.get("name") is not None:
        what += ' "%s"' % p["name"]
        if p.get("want") is not None:
            what += " = %r" % (p["want"],)
    text = "%s %s: %s" % (head, what, p["message"])
    if p.get("near"):
        text += " Nearest: %s" % ", ".join('"%s"' % x for x in p["near"])
    return text


def describe(d, kit):
    """Lines that say what a device entry does (dry run)."""
    lines = ['+ %s "%s"' % (d["device"], d["name"])]
    if d.get("role"):
        try:
            lines[0] += "   sample %s" % kit.sample(d["role"])
        except Missing as e:
            lines[0] += "   sample of role %r MISSING (%s)" % (d["role"], e)
    for label, pairs in (("props ", [(k, kit.prop(v, d.get("role"))) for k, v in d["props"].items()]),
                         ("params", [(k, _safe(kit, v, d.get("role"))) for k, v in d["params"].items()])):
        text = ", ".join("%s=%s" % (k, show(v)) for k, v in pairs)
        while text:
            cut = text if len(text) <= 104 else text[:text.rfind(", ", 0, 104) + 1]
            lines.append("    %s %s" % (label, cut.strip()))
            text, label = text[len(cut):].strip(), "      "
    return lines


def _safe(kit, want, role):
    try:
        return kit.want(want, role)
    except Missing:
        return want


class Rig:
    def __init__(self, lv, table, kit, opts, say):
        self.lv, self.table, self.kit, self.o, self.say = lv, table, kit, opts, say
        self.problems, self.open = [], []
        self.counts = {}
        self.cur = None
        self.report = {"written_by": "rave/rig.py", "kit": str(kit.file), "tracks": {}}
        self.report_file = Path(opts.report).expanduser() if opts.report else data.REPORT
        if not opts.dry_run:
            try:
                old = json.loads(self.report_file.read_text(encoding="utf-8"))
                if isinstance(old.get("tracks"), dict):
                    self.report["tracks"] = old["tracks"]
            except (OSError, ValueError, AttributeError):
                pass
        self.tnames = self.rnames = None

    # ------------------------------------------------------------------ helpers
    def problem(self, track, kind, message, **more):
        p = {"track": track, "kind": kind, "message": str(message)}
        p.update({k: v for k, v in more.items() if v is not None})
        self.problems.append(p)
        if self.cur is not None:
            self.cur["errors"].append(p)
        self.say("      ! " + fmt_problem(p))
        return p

    def path_of(self, name):
        if name == data.MASTER:
            return "song.master_track"
        if self.tnames is None:
            self.tnames = self.lv.names("song.tracks")
            self.rnames = self.lv.names("song.return_tracks")
        seq, names = ("song.return_tracks", self.rnames) if name in data.RETURNS else ("song.tracks", self.tnames)
        hits = [i for i, n in enumerate(names) if is_name(n, name)] if name in data.RETURNS else \
            [i for i, n in enumerate(names) if n == name]
        if len(hits) != 1:
            raise LiveError("%d %s named %r in the set (it has: %s)" % (
                len(hits), "return tracks" if name in data.RETURNS else "tracks", name, ", ".join(names)))
        return "%s[%d]" % (seq, hits[0])

    def send_index(self, ret):
        hits = [i for i, n in enumerate(self.rnames) if is_name(n, ret)]
        if len(hits) != 1:
            raise LiveError("%d return tracks named %r (the set has: %s)" % (len(hits), ret, ", ".join(self.rnames)))
        return hits[0]

    def fader(self, m):
        """Fader in dB and how it was derived."""
        if m.get("vol") is not None:
            return float(m["vol"]), "given"
        src = m["src"]
        if isinstance(src, str):
            peak, note = self.kit.number(src, "peak_dbfs"), "peak of the %s file" % src
            if peak is None:
                peak, note = -1.0, "no peak_dbfs for %r in kit.json, -1 dBFS assumed" % src
        else:
            peak, note = float(src), "assumed peak of the chain"
        vol = max(-60.0, min(6.0, round(data.KICK_PEAK_DBFS + m["rel"] - peak, 1)))
        return vol, "kick peak %+.1f dBFS %+g dB, %s %+.1f dBFS" % (data.KICK_PEAK_DBFS, m["rel"], note, peak)

    def write_report(self):
        if self.o.dry_run:
            return
        self.report["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        try:
            self.report_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.report_file.with_name(self.report_file.name + ".tmp")
            tmp.write_text(json.dumps(self.report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            os.replace(tmp, self.report_file)
        except OSError as e:
            self.say("   (report not written: %s)" % e)

    # ------------------------------------------------------------------ one device
    def set_one(self, dev, name, want, row):
        if isinstance(want, Raw):
            x = row["min"] if want.value == "min" else row["max"] if want.value == "max" else want.value
            shown = self.lv.set_param(dev, name, {"raw": x})
            if want.expect is not None:
                check_shown(shown, want.expect)
            return shown, x
        shown = self.lv.set_param(dev, name, want)
        if isinstance(want, str) and unit_of(want) and unit_of(shown) != unit_of(want):
            raise LiveError("set, but Live shows %r: not the unit of the wanted %r, check the scale" % (shown, want))
        return shown, None

    def prop_value(self, dev, d, value):
        value = self.kit.prop(value, d.get("role"))
        if isinstance(value, (EndFrac, EndMs)):
            length = self.lv.get(dev + ".sample.length")
            if isinstance(value, EndFrac):
                frames = float(value.fraction) * length
            else:
                rate = self.lv.get(dev + ".sample.sample_rate")
                onset = self.kit.number(d.get("role"), "onset_ms") or 0.0
                frames = (onset + float(value.ms)) / 1000.0 * rate
            return int(max(1, min(length, round(frames))))
        return value

    def apply_device(self, track, dev, d, done, sets, keep_sample=False):
        lv, native, label = self.lv, d["device"], d["name"]
        ok = dict(device=label, native=native)
        if d.get("role"):
            try:
                file = self.kit.sample(d["role"])
                have = lv.try_({"get": dev + ".sample.file_path"}) if keep_sample else (False, None)
                if have[0] and Path(str(have[1])) == file:
                    done["sample"] = have[1]
                else:
                    done["sample"] = lv.load_sample(dev, file)
            except (LiveError, Missing) as e:
                self.problem(track, "sample", e, name=d["role"], **ok)
        for key, value in d["props"].items():
            try:
                v = self.prop_value(dev, d, value)
                lv.set(dev + "." + key, v)
                got = lv.get(dev + "." + key)
                if got != v and not (isinstance(got, float) and abs(got - v) < 1e-6):
                    raise LiveError("reads back %r" % (got,))
                done["property " + key] = got
            except (LiveError, Missing) as e:
                self.problem(track, "prop", e, name=key, want=show(value), **ok)
        try:
            rows = lv.params(dev)
        except LiveError as e:
            self.problem(track, "device", "cannot read its parameters: %s" % e, **ok)
            return
        names = [r["name"] for r in rows]
        by = {r["name"]: r for r in rows}
        lv._pnames[dev + ".parameters"] = names
        for key, want in d["params"].items():
            name = pick_name(key, names)
            if name is None:
                self.problem(track, "param", "no such parameter.", name=key, want=show(want),
                             near=nearest(key, names), **ok)
                continue
            w = want
            try:
                w = self.kit.want(want, d.get("role"))
                shown, raw = self.set_one(dev, name, w, by[name])
                done[name] = shown
                sets.append((dev, name, shown, raw))
            except (LiveError, Missing) as e:
                self.problem(track, "value", e, name=name, want=show(w), **ok)

    # ------------------------------------------------------------------ mixer and read-back
    def apply_mixer(self, name, path, m, done):
        if m is None:
            return
        lv, mp = self.lv, path + ".mixer_device"

        def shown(p):
            return lv.call(p + ".str_for_value", lv.get(p + ".value"))

        def one(label, p, want_db):
            try:
                lv.mixer(path, **({"volume_db": want_db} if label == "volume" else {"sends": {p: want_db}}))
                pp = mp + ".volume" if label == "volume" else "%s.sends[%d]" % (mp, p)
                got = shown(pp)
                if abs((number(got) if number(got) is not None else 1e9) - number(want_db)) > 0.15:
                    raise LiveError("shows %r, wanted %s" % (got, want_db))
                done[label] = got
            except LiveError as e:
                self.problem(name, "mixer", e, name=label, want=show(want_db))

        vol, how = self.fader(m)
        done["volume from"] = how
        one("volume", None, vol)
        try:
            lv.mixer(path, pan=m["pan"])
            got = lv.get(mp + ".panning.value")
            if abs(got - m["pan"]) > 1e-6:
                raise LiveError("reads back %r" % got)
            done["pan"] = got
        except LiveError as e:
            self.problem(name, "mixer", e, name="pan", want=m["pan"])
        if name in data.TRACKS:
            for ret, dbv in m["sends"].items():
                try:
                    i = self.send_index(ret)
                except LiveError as e:
                    self.problem(name, "mixer", e, name="send " + ret, want=dbv)
                    continue
                want = "-inf dB" if dbv is None else dbv
                try:
                    lv.mixer(path, sends={i: want})
                    got = shown("%s.sends[%d]" % (mp, i))
                    if abs((number(got) if number(got) is not None else 1e9) - number(want)) > 0.15:
                        raise LiveError("shows %r, wanted %s" % (got, want))
                    done["send " + ret] = got
                except LiveError as e:
                    self.problem(name, "mixer", e, name="send " + ret, want=show(want))

    def read_back(self, name, path):
        """Device list, every displayed parameter value and the mixer, as Live has them now."""
        lv = self.lv
        lv.forget()
        devices, rows_of = [], {}
        for d in lv.devices(path):
            dp = "%s.devices[%d]" % (path, d["index"])
            item = {"index": d["index"], "name": d["name"], "class": d["class"]}
            try:
                rows = lv.params(dp)
                rows_of[dp] = {r["name"]: r for r in rows}
                item["parameters"] = {r["name"]: r["display"] for r in rows}
            except LiveError as e:
                item["parameters"], item["error"] = {}, str(e)
            if d["class"] == "OriginalSimpler":
                ok, v = lv.try_({"get": dp + ".sample.file_path"})
                item["sample"] = v if ok else None
            devices.append(item)
        mp = path + ".mixer_device"
        mixer = {}
        try:
            mixer["volume"] = lv.call(mp + ".volume.str_for_value", lv.get(mp + ".volume.value"))
            mixer["pan"] = lv.get(mp + ".panning.value")
            if name in data.TRACKS:
                n = len(lv.get(mp + ".sends"))
                for ret in data.RETURNS:
                    i = self.send_index(ret)
                    if i < n:
                        p = "%s.sends[%d]" % (mp, i)
                        mixer["send " + ret] = lv.call(p + ".str_for_value", lv.get(p + ".value"))
        except LiveError as e:
            mixer["error"] = str(e)
        return devices, mixer, rows_of

    # ------------------------------------------------------------------ one track
    def process(self, name):
        spec, o, lv = self.table[name], self.o, self.lv
        prev = self.report["tracks"].get(name) or {}
        self.cur = cur = {"status": "", "when": time.strftime("%Y-%m-%dT%H:%M:%S"), "errors": [], "applied": {}}
        want_names = [d["name"] for d in spec["chain"]]
        path, have = None, []
        if lv is not None:
            try:
                path = self.path_of(name)
                have = lv.devices(path)
            except LiveError as e:
                self.say("%-12s" % name)
                self.problem(name, "track", e)
                return self.finish(name, "track not found", "failed")
        have_names = [d["name"] for d in have]
        named = name in (o.only or [])
        if have and o.rebuild and named:
            action = "rebuild"
        elif have and o.update:
            action = "update" if have_names == want_names else "differs"
        elif have:
            action = "skip"
        else:
            action = "build"
        self.say("%-12s %s: %s" % (name, path or "(Live not read)", {
            "build": "empty, build %d devices" % len(want_names),
            "rebuild": "delete %d devices (%s), then build %d" % (len(have), ", ".join(have_names), len(want_names)),
            "update": "chain matches the table, set its values again",
            "differs": "has devices that are not the chain of the table",
            "skip": "has %d devices, skipped" % len(have)}[action]))

        if action == "skip":
            same = have_names == want_names
            cur["applied"] = prev.get("applied", {})
            cur["errors"] = [e for e in prev.get("errors", []) if isinstance(e, dict)]
            cur["built"] = prev.get("built", prev.get("when") if prev.get("status", "").startswith(("built", "rebuilt", "updated")) else None)
            if not same:
                self.say("      note: the chain differs from the table: has [%s], table [%s]" % (
                    ", ".join(have_names), ", ".join(want_names)))
            if cur["errors"]:
                self.open += cur["errors"]
                self.say("      %d error(s) of an earlier run are still open on this track" % len(cur["errors"]))
            if o.dry_run:
                return self.finish(name, "", "skipped")
            cur["devices"], cur["mixer"], _ = self.read_back(name, path)
            return self.finish(name, "skipped: has devices (%s)" % ("chain as in the table" if same else "chain differs from the table"), "skipped")
        if action == "differs":
            self.problem(name, "chain", "has [%s], the table wants [%s]: nothing changed. Use --only \"%s\" --rebuild." % (
                ", ".join(have_names), ", ".join(want_names), name))
            if not o.dry_run:
                cur["devices"], cur["mixer"], _ = self.read_back(name, path)
            return self.finish(name, "chain differs from the table", "failed")

        lacking = []
        for role in self.kit.roles_of(spec):
            try:
                self.kit.sample(role)
            except Missing as e:
                if str(e) not in lacking:
                    lacking.append(str(e))
        if lacking:
            for text in lacking:
                self.problem(name, "kit", text + ". Track left as it is.")
            if not o.dry_run and lv is not None:
                cur["devices"], cur["mixer"], _ = self.read_back(name, path)
            return self.finish(name, "not built: missing sample", "failed")

        if o.dry_run:
            if action == "rebuild":
                self.say("   would delete: %s" % ", ".join(have_names))
            for d in spec["chain"]:
                for line in describe(d, self.kit):
                    self.say("   " + line if action != "update" else "   " + line.replace("+ ", "= ", 1))
            if spec["mix"] is not None:
                vol, how = self.fader(spec["mix"])
                sends = ", ".join("%s %s" % (r, "off" if v is None else "%g dB" % v) for r, v in spec["mix"]["sends"].items()) \
                    if name in data.TRACKS else "untouched"
                self.say("   mixer: volume %+.1f dB (%s), pan %g, sends: %s" % (vol, how, spec["mix"]["pan"], sends))
            return self.finish(name, "", {"build": "would build", "rebuild": "would rebuild", "update": "would update"}[action])

        sets = []
        lv.forget()
        if action == "rebuild":
            try:
                for i in reversed(range(len(have))):
                    lv.call(path + ".delete_device", i)
                left = len(lv.get(path + ".devices"))
                if left:
                    raise LiveError("%d devices left after deleting" % left)
            except LiveError as e:
                self.problem(name, "delete", e)
                cur["devices"], cur["mixer"], _ = self.read_back(name, path)
                return self.finish(name, "not rebuilt: delete failed", "failed")
        for i, d in enumerate(spec["chain"]):
            done = cur["applied"].setdefault(d["name"], {})
            before = len(self.problems)
            if action == "update":
                dev = "%s.devices[%d]" % (path, i)
            else:
                lv.forget()
                try:
                    dev = lv.insert_device(path, d["device"], name=d["name"])
                except LiveError as e:
                    self.problem(name, "insert", e, device=d["name"], native=d["device"])
                    continue
            self.apply_device(name, dev, d, done, sets, keep_sample=action == "update")
            bad = len(self.problems) - before
            self.say("   %s %-16s %-18s %d set%s" % ("=" if action == "update" else "+", d["device"], '"%s"' % d["name"],
                                                len(done), ", %d ERROR(S)" % bad if bad else ""))
        self.apply_mixer(name, path, spec["mix"], cur["applied"].setdefault("mixer", {}))
        cur["devices"], cur["mixer"], rows_of = self.read_back(name, path)
        for dev, pname, shown, raw in sets:          # did a later setting move an earlier one?
            row = rows_of.get(dev, {}).get(pname)
            label = next((x["name"] for x in cur["devices"] if dev.endswith("devices[%d]" % x["index"])), dev)
            if row is None:
                self.problem(name, "readback", "the parameter is gone at read-back", device=label, name=pname)
            elif raw is not None and abs(row["value"] - raw) > 1e-4 * max(1.0, abs(row["max"] - row["min"])):
                self.problem(name, "readback", "internal value is %r, %r was set" % (row["value"], raw), device=label, name=pname)
            elif raw is None and row["display"] != shown:
                self.problem(name, "readback", "showed %r when set, shows %r now (moved by a later setting?)" % (
                    shown, row["display"]), device=label, name=pname)
        got_names = [x["name"] for x in cur["devices"]]
        if got_names != want_names and not any(e["kind"] == "insert" for e in cur["errors"]):
            self.problem(name, "chain", "after the run the track has [%s], the table wants [%s]" % (
                ", ".join(got_names), ", ".join(want_names)))
        word = {"build": "built", "rebuild": "rebuilt", "update": "updated"}[action]
        cur["built"] = cur["when"]
        return self.finish(name, word + (" with %d error(s)" % len(cur["errors"]) if cur["errors"] else ""), word)

    def finish(self, name, status, bucket):
        self.counts[bucket] = self.counts.get(bucket, 0) + 1
        if not self.o.dry_run:
            self.cur["status"] = status
            self.report["tracks"][name] = self.cur
            self.write_report()
        self.cur = None

    # ------------------------------------------------------------------ run
    def run(self, scope):
        t0 = time.time()
        for name in scope:
            self.process(name)
        say = self.say
        say("")
        say("rig: %d tracks in scope: %s. %.0f s." % (
            len(scope), ", ".join("%s %d" % (k, v) for k, v in self.counts.items()) or "nothing done", time.time() - t0))
        if not self.o.dry_run:
            self.report["last_run"] = {"when": time.strftime("%Y-%m-%dT%H:%M:%S"), "scope": list(scope),
                                       "counts": self.counts, "problems": self.problems}
            self.write_report()
            say("report: %s" % self.report_file)
        if self.problems:
            say("\nTO CORRECT, from this run (%d):" % len(self.problems))
            for p in self.problems:
                say("  " + fmt_problem(p))
        if self.open:
            say("\nSTILL OPEN from earlier runs on skipped tracks (%d):" % len(self.open))
            for p in self.open:
                say("  " + fmt_problem(p))
        if self.problems or self.open:
            say("\nAfter correcting rig_data.py (or the kit): python3 rig.py --update   sets the table again on "
                "tracks whose chain matches;\n  python3 rig.py --only \"TRACK\" --rebuild   for a track whose chain "
                "differs. Exit status 2.")
            return 2
        return 0


# ---------------------------------------------------------------------------- command line
def parse(argv):
    ap = argparse.ArgumentParser(description="Rave Edit: devices and mixer of the open Live set from rig_data.py.",
                                 epilog="See the top of rig.py for the full description.")
    ap.add_argument("--only", help='comma-separated track names, e.g. "KICK,HAT OFF,HALL,MASTER"')
    ap.add_argument("--rebuild", action="store_true", help="with --only: delete the devices of the named tracks first")
    ap.add_argument("--update", action="store_true", help="set the table again where the chain already matches")
    ap.add_argument("--dry-run", action="store_true", help="print what would be done, change nothing")
    ap.add_argument("--kit", help="kit folder or kit.json (default: %s)" % data.KIT_DIR)
    ap.add_argument("--report", help="report file (default: %s)" % data.REPORT)
    ap.add_argument("--host", default=live_mod.HOST)
    ap.add_argument("--port", type=int, default=live_mod.PORT)
    ap.add_argument("--list-devices", action="store_true", help="native device names of the table")
    ap.add_argument("--chains", action="store_true", help="track: devices in order")
    ap.add_argument("--unsure", action="store_true", help="names never seen working before")
    ap.add_argument("--check", metavar="CATALOGUE", help="validate the table against a live.py catalogue")
    ap.add_argument("--selftest", action="store_true", help="run against mock_live.py")
    return ap.parse_args(argv)


def main(argv=None, table=None, say=None):
    o = parse(sys.argv[1:] if argv is None else argv)
    table = data.RIG if table is None else table
    say = say or (lambda *a: print(*a, flush=True))
    if o.selftest:
        return selftest()
    if o.list_devices:
        return cmd_list_devices(table, say)
    if o.chains:
        return cmd_chains(table, say)
    if o.unsure:
        return cmd_unsure(table, say)
    kit = KitBox(o.kit)
    if o.check:
        return cmd_check(table, o.check, kit, say)

    scope = list(table)
    if o.only is not None:
        o.only = [x.strip() for x in o.only.split(",") if x.strip()]
        bad = [x for x in o.only if x not in table]
        if bad or not o.only:
            say("--only: unknown track name(s) %s. Known: %s" % (bad, ", ".join(table)))
            return 2
        scope = [n for n in table if n in o.only]
    if o.rebuild and not o.only:
        say("--rebuild deletes devices, so it needs --only with the tracks named explicitly. Nothing done.")
        return 2
    if o.rebuild and o.update:
        say("--rebuild and --update exclude each other. Nothing done.")
        return 2
    if kit.problem:
        say("kit: %s" % kit.problem)
    lv = None
    try:
        lv = RigLive(o.host, o.port, log=say)
        lv.get("song.tempo")
    except (OSError, LiveError) as e:
        if not o.dry_run:
            say("Live does not answer on %s:%d (%s). Nothing done." % (o.host, o.port, e))
            return 1
        say("Live does not answer on %s:%d: dry run from the table alone, every track taken as empty." % (o.host, o.port))
        lv = None
    try:
        return Rig(lv, table, kit, o, say).run(scope)
    finally:
        if lv is not None:
            with contextlib.suppress(OSError):
                lv.sock.close()


# ---------------------------------------------------------------------------- self-test against mock_live.py
def fake_kit(folder, without_role=(), without_file=()):
    """A made-up kit.json in the shape kit_prep.py writes, with tiny WAV files. Numbers are invented."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    tune = {"kick": (2, -13.0), "kick_alt": (-1, 20.0), "bass": (27, -8.5), "hoover": (15, 12.0),
            "stab_minor": (3, -4.0), "stab_major": (-5, 31.0)}
    roles = {}
    for i, role in enumerate(["kick", "kick_alt", "clap", "snare", "perc", "hat_open", "hat_closed", "ride", "crash",
                              "bass", "hoover", "stab_minor", "stab_major", "riser", "impact", "noise_up", "noise_down"]):
        if role in without_role:
            continue
        if role not in without_file:
            with wave.open(str(folder / (role + ".wav")), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(44100)
                w.writeframes(b"\0\0" * 64)
        tr, ct = tune.get(role, (0, 0))
        roles[role] = {"file": role + ".wav", "source_path": "/made/up/%s.wav" % role, "sample_rate": 44100,
                       "channels": 1, "duration_s": 2.0, "peak_dbfs": round(-0.3 - 0.4 * i, 2), "rms_dbfs": -14.0,
                       "simpler_transpose": tr, "simpler_detune_cents": ct, "onset_ms": 1.5, "len20_ms": 300.0,
                       "collected": "self-test", "notes": "made up"}
    sim = {"transpose_st_exact": 1.87, "fade_start_ms": 165.0, "fade_len_ms": 40.0, "drive_db": 6.0,
           "end_fraction_of_file": 0.4321, "eq_gap_db": {"20-60": 0.5}}
    kit = {"meta": {"title": "self-test kit", "tempo_bpm": 155.0}, "roles": roles,
           "processing": {"kick": {"simpler": "made up", "sim": sim}, "kick_alt": {"sim": sim}, "clap": "text hint"},
           "warnings": []}
    (folder / "kit.json").write_text(json.dumps(kit, indent=1) + "\n", encoding="utf-8")
    return folder


def mock_matches(p, want):
    """Does the mock parameter hold what the table wants? Read from the mock object, not through rig.py."""
    if isinstance(want, Raw):
        x = p.min if want.value == "min" else p.max if want.value == "max" else want.value
        return abs(p.value - x) < 1e-6
    if isinstance(want, bool):
        return p.value == (p.max if want else p.min)
    if p.is_quantized:
        item = p.value_items[int(round(p.value - p.min))]
        return item.lower() == str(want).lower() or (number(want) is not None and number(item) == number(want))
    return close(number(p.str_for_value(p.value)), number(want))


def audit(mock, table, kit, report):
    """Walk the table: every entry is either in the mock as wanted, or listed in the report's errors.
    Returns (entries, applied, reported, unaccounted list)."""
    total = applied = reported = 0
    loose = []
    for track, spec in table.items():
        t = mock.track(track)
        errs = (report["tracks"].get(track) or {}).get("errors", [])

        def told(device=None, name=None, kinds=None):
            return any((device is None or e.get("device") == device) and (name is None or e.get("name") == name)
                       and (kinds is None or e.get("kind") in kinds) for e in errs)

        whole_track = told(kinds=("kit", "track", "chain", "delete"))
        devs = {d.name: d for d in t.devices}
        for d in spec["chain"]:
            dev = devs.get(d["name"])
            entries = [("device", None, None)] + [("prop", k, v) for k, v in d["props"].items()] + \
                      [("param", k, v) for k, v in d["params"].items()] + ([("sample", d["role"], None)] if d.get("role") else [])
            for kind, key, want in entries:
                total += 1
                good = False
                if dev is not None:
                    if kind == "device":
                        good = dev.class_display_name == d["device"]
                    elif kind == "sample":
                        good = dev._sample is not None and Path(dev._sample.file_path) == kit.dir / (d["role"] + ".wav")
                    elif kind == "prop":
                        v = kit.prop(want, d.get("role"))
                        if isinstance(v, EndFrac) and dev._sample:
                            v = int(round(v.fraction * dev._sample.length))
                        elif isinstance(v, EndMs) and dev._sample:
                            v = int(round((1.5 + v.ms) / 1000.0 * dev._sample.sample_rate))
                        obj, attr = (dev._sample, key.split(".", 1)[1]) if key.startswith("sample.") else (dev, key)
                        good = obj is not None and getattr(obj, attr, None) == v
                    else:
                        p = next((q for a in alts(key) for q in dev.parameters if q.name == a), None)
                        good = p is not None and mock_matches(p, kit.want(want, d.get("role")))
                if good:
                    applied += 1
                elif whole_track or told(d["name"], None, ("insert", "device")) or \
                        (kind == "sample" and told(d["name"], None, ("sample",))) or \
                        (kind in ("prop", "param") and (told(d["name"], key) or any(told(d["name"], a) for a in alts(key)))):
                    reported += 1
                else:
                    loose.append("%s / %s %s %s = %r" % (track, d["name"], kind, key, show(want)))
        if spec["mix"] is not None and not whole_track:
            total += 1
            vol = spec["mix"]["vol"]
            if vol is None:
                src = spec["mix"]["src"]
                peak = kit.number(src, "peak_dbfs") if isinstance(src, str) else float(src)
                vol = max(-60.0, min(6.0, round(data.KICK_PEAK_DBFS + spec["mix"]["rel"] - (peak if peak is not None else -1.0), 1)))
            m = t.mixer_device
            good = abs((number(m.volume.str_for_value(m.volume.value)) or 0) - vol) <= 0.15
            if track in data.TRACKS:
                for i, ret in enumerate(data.RETURNS):
                    want = spec["mix"]["sends"][ret]
                    got = number(m.sends[i].str_for_value(m.sends[i].value))
                    good = good and abs(got - (-1000.0 if want is None else want)) <= 0.15
            if good:
                applied += 1
            elif told(kinds=("mixer",)):
                reported += 1
            else:
                loose.append("%s mixer" % track)
    return total, applied, reported, loose


def selftest():
    from mock_live import MockLive

    results = []

    def check(label, ok, detail=""):
        results.append(bool(ok))
        print("  %s  %s%s" % ("PASS" if ok else "FAIL", label, ("   [%s]" % detail) if detail and not ok else ""), flush=True)

    def cli(mock, args, table=None):
        buf = io.StringIO()
        code = main(["--port", str(mock.port)] + args, table=table, say=lambda *a: print(*a, file=buf))
        return code, buf.getvalue()

    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8"))

    def ids(mock):
        return {t.name: [id(d) for d in t.devices] for t in mock.song.tracks + mock.song.return_tracks + [mock.song.master_track]}

    print("rig.py self-test against mock_live.py (logic only: the mock's parameter names are not Live's)")
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="rig_selftest_") as tmp:
        tmp = Path(tmp)
        kit_dir = fake_kit(tmp / "kit")
        kit = KitBox(kit_dir)
        base = ["--kit", str(kit_dir)]
        n_tracks = len(data.RIG)

        print("1. catalogue through live.py, then --check")
        with MockLive(scratch=True) as m:
            cat = tmp / "device_catalogue.json"
            argv, cls = sys.argv, live_mod.Live
            try:
                live_mod.Live = lambda *a, **k: cls(port=m.port, log=lambda *x: None)
                sys.argv = ["live.py", "catalogue", str(cat)] + native_devices(data.RIG)
                with contextlib.redirect_stdout(io.StringIO()):
                    live_mod.main()
            finally:
                sys.argv, live_mod.Live = argv, cls
            check("live.py catalogue wrote %d devices and left SCRATCH empty" % len(read(cat)),
                  len(read(cat)) == len(native_devices(data.RIG)) and not m.track("SCRATCH").devices)
            code, out = cli(m, ["--check", str(cat)] + base)
            check("--check: the table fits the mock catalogue (exit 0)", code == 0 and "no problem" in out, out[-600:])
            bad = copy.deepcopy(data.RIG)
            bad["CLAP"]["chain"][1]["params"]["1 Filter Typ A"] = "High Pass 48dB"      # wrong name
            bad["RIDE"]["chain"][1]["params"]["1 Frequency A"] = "99 kHz"               # out of range
            bad["KICK"]["chain"][1]["params"]["Type"] = "Fuzzy"                         # wrong item
            bad["KICK"]["chain"][3]["params"]["Transients"] = "0.5 %"                   # wrong unit
            bad["PAD"]["chain"].append(data.D("Granulator IX", "NOPE"))                 # not in the catalogue
            mutations = len(m.mutations)
            code, out = cli(m, ["--check", str(cat)] + base, table=bad)
            check("--check: lists wrong name with nearest names, range, item, unit, unknown device (exit 2)",
                  code == 2 and '"1 Filter Type A"' in out and "99 kHz" in out and "Fuzzy" in out and "unit" in out
                  and "Granulator IX" in out and "5 distinct problems" in out, out[-1500:])
            check("--check does not touch Live", len(m.mutations) == mutations)

        print("2. first run on the empty set, second run, --only, --rebuild")
        with MockLive() as m:
            rep = tmp / "rep_a.json"
            code, out = cli(m, ["--dry-run"] + base + ["--report", str(rep)])
            check("--dry-run: exit 0, nothing changed in Live, no report written",
                  code == 0 and not m.mutations and not rep.exists() and "would build %d" % n_tracks in out, out[-400:])
            code, out = cli(m, base + ["--report", str(rep)])
            total, applied, reported, loose = audit(m, data.RIG, kit, read(rep))
            check("first run: exit 0, %d tracks built" % n_tracks, code == 0 and "built %d" % n_tracks in out, out[-1500:])
            check("every table entry is in the mock as wanted (%d of %d, %d reported)" % (applied, total, reported),
                  applied == total and not loose, "; ".join(loose[:5]))
            r = read(rep)
            check("report: device list, displayed values and mixer of all %d tracks" % n_tracks,
                  len(r["tracks"]) == n_tracks and all(t["devices"] and t["devices"][0]["parameters"] and "volume" in t["mixer"]
                                                       for t in r["tracks"].values()))
            check("every pump is an Auto Pan-Tremolo named PUMP, on %d tracks" % sum(
                any(d["name"] == "PUMP" for d in s["chain"]) for s in data.RIG.values()),
                all(d.class_name == "AutoPan2" for t in m.song.tracks + m.song.return_tracks for d in t.devices if d.name == "PUMP"))
            check("nothing outside devices and mixer was touched", not m.violations, "; ".join(m.violations[:3]))
            n = len(m.mutations)
            before = ids(m)
            code, out = cli(m, base + ["--report", str(rep)])
            check("second run: no-op (exit 0, 0 changes in Live, %d skipped)" % n_tracks,
                  code == 0 and len(m.mutations) == n and "skipped %d" % n_tracks in out and ids(m) == before, out[-400:])
            code, out = cli(m, base + ["--report", str(rep), "--only", "PAD,VOX FX"])
            check("--only on built tracks: skipped, 0 changes", code == 0 and len(m.mutations) == n and "skipped 2" in out)
            code, out = cli(m, base + ["--report", str(rep), "--rebuild"])
            check("--rebuild without --only: refused, 0 changes", code == 2 and len(m.mutations) == n)
            code, out = cli(m, base + ["--report", str(rep), "--only", "NOPE"])
            check("--only with an unknown name: refused, 0 changes", code == 2 and len(m.mutations) == n)
            code, out = cli(m, base + ["--report", str(rep), "--only", "PAD,HALL", "--rebuild", "--dry-run"])
            check("--rebuild --dry-run: says what it would delete, 0 changes",
                  code == 0 and len(m.mutations) == n and "would delete" in out)
            code, out = cli(m, base + ["--report", str(rep), "--only", "PAD,HALL", "--rebuild"])
            after = ids(m)
            changed = sorted(k for k in after if after[k] != before[k])
            check("--rebuild --only PAD,HALL: only these two tracks were deleted and rebuilt",
                  code == 0 and changed == ["A-HALL", "PAD"] and m.changed_tracks(n) == ["A-HALL", "PAD"], "%s %s" % (changed, m.changed_tracks(n)))
            total, applied, reported, loose = audit(m, data.RIG, kit, read(rep))
            check("after the rebuild every entry is again as wanted", applied == total, "; ".join(loose[:5]))
            holed = fake_kit(tmp / "kit_no_ride", without_role=("ride",))
            n = len(m.mutations)
            code, out = cli(m, ["--kit", str(holed), "--report", str(rep), "--only", "RIDE", "--rebuild"])
            check("--rebuild of a track whose sample is missing: nothing deleted, reported (exit 2)",
                  code == 2 and len(m.mutations) == n and len(m.track("RIDE").devices) == 2 and "no role 'ride'" in out, out[-500:])
            check("still nothing outside devices and mixer", not m.violations)

        print("3. wrong names and values do not stop the run; --update applies the correction")
        with MockLive() as m:
            rep = tmp / "rep_b.json"
            bad = copy.deepcopy(data.RIG)
            bad["CLAP"]["chain"][1]["params"]["1 Filter Typ A"] = "High Pass 48dB"      # wrong parameter name
            bad["RIDE"]["chain"][1]["params"]["1 Frequency A"] = "99 kHz"               # out of range
            bad["KICK"]["chain"][1]["params"]["Type"] = "Fuzzy"                         # wrong item
            bad["KICK"]["chain"][3]["params"]["Transients"] = "0.5 %"                   # wrong unit
            bad["HAT OFF"]["chain"][0]["props"]["playbak_mode"] = 1                     # wrong property
            bad["CRASH"]["chain"].append(data.D("Granulator IX", "NOPE", {"Grain": 1}))  # wrong device name
            code, out = cli(m, base + ["--report", str(rep)], table=bad)
            r = read(rep)
            kinds = sorted(p["kind"] for p in r["last_run"]["problems"])
            check("run with 6 planted faults: exit 2, all %d tracks still processed" % n_tracks,
                  code == 2 and all(t.devices for t in m.song.tracks + m.song.return_tracks + [m.song.master_track]), out[-800:])
            check("the 6 faults are listed at the end, with nearest names for the wrong one",
                  kinds == ["insert", "param", "prop", "value", "value", "value"] and "TO CORRECT, from this run (6)" in out
                  and 'Nearest: "1 Filter Type A"' in out, "%s" % kinds)
            total, applied, reported, loose = audit(m, bad, kit, r)
            check("every entry was applied or reported (%d applied + %d reported = %d)" % (applied, reported, total),
                  applied + reported == total and not loose and reported >= 6, "; ".join(loose[:5]))
            n = len(m.mutations)
            code, out = cli(m, base + ["--report", str(rep)])
            check("plain re-run: no change, the open errors are repeated (exit 2)",
                  code == 2 and len(m.mutations) == n and "STILL OPEN from earlier runs" in out)
            before = ids(m)
            code, out = cli(m, base + ["--report", str(rep), "--update"])
            total, applied, reported, loose = audit(m, data.RIG, kit, read(rep))
            check("corrected table + --update: exit 0, no device inserted or deleted, every entry as wanted",
                  code == 0 and ids(m) == before and applied == total, out[-800:] + "; ".join(loose[:5]))
            m.track("LEAD").insert_device("Utility")
            code, out = cli(m, base + ["--report", str(rep), "--update", "--only", "LEAD"])
            check("--update on a track with a foreign device: refused for that track (exit 2)",
                  code == 2 and "nothing changed" in out and len(m.track("LEAD").devices) == 6)
            check("nothing outside devices and mixer was touched", not m.violations, "; ".join(m.violations[:3]))

        print("4. missing kit roles, missing kit.json")
        with MockLive() as m:
            rep = tmp / "rep_c.json"
            holed = fake_kit(tmp / "kit_holes", without_role=("ride",), without_file=("crash",))
            code, out = cli(m, ["--kit", str(holed), "--report", str(rep)])
            r = read(rep)
            check("kit without 'ride' and without crash.wav: RIDE and CRASH left empty, reported, %d others built (exit 2)" % (n_tracks - 2),
                  code == 2 and not m.track("RIDE").devices and not m.track("CRASH").devices
                  and "built %d" % (n_tracks - 2) in out and "no role 'ride'" in out and "crash.wav" in out, out[-800:])
            total, applied, reported, loose = audit(m, data.RIG, KitBox(holed), r)
            check("every entry applied or reported", applied + reported == total and not loose, "; ".join(loose[:5]))
        with MockLive() as m:
            code, out = cli(m, ["--kit", str(tmp / "nowhere"), "--report", str(tmp / "rep_d.json")])
            built = sum(1 for t in m.song.tracks + m.song.return_tracks + [m.song.master_track] if t.devices)
            sample_tracks = sum(1 for s in data.RIG.values() if any(d.get("role") for d in s["chain"]))
            check("no kit.json: %d sample tracks reported, the %d others built (exit 2)" % (sample_tracks, n_tracks - sample_tracks),
                  code == 2 and built == n_tracks - sample_tracks, "built %d" % built)

        print("5. remote script without the `each` patch, returns without letter prefix")
        with MockLive(each=False, plain_returns=True) as m:
            rep = tmp / "rep_e.json"
            code, out = cli(m, base + ["--report", str(rep), "--only", "KICK,VOX FX,HALL,MASTER"])
            total, applied, reported, loose = audit(m, {k: data.RIG[k] for k in ("KICK", "VOX FX", "HALL", "MASTER")}, kit, read(rep))
            check("four tracks built and as wanted", code == 0 and applied == total and not m.violations, out[-600:])

        print("6. Live not reachable")
        with MockLive() as m:
            port = m.port
        buf = io.StringIO()
        code = main(["--port", str(port)] + base + ["--report", str(tmp / "rep_f.json")], say=lambda *a: print(*a, file=buf))
        check("no Live: exit 1, nothing written", code == 1 and not (tmp / "rep_f.json").exists())
        buf = io.StringIO()
        code = main(["--port", str(port), "--dry-run"] + base, say=lambda *a: print(*a, file=buf))
        check("no Live, --dry-run: prints the plan from the table (exit 0)", code == 0 and "would build %d" % n_tracks in buf.getvalue())

    ok = all(results)
    print("%s: %d of %d checks passed in %.1f s" % ("SELF-TEST PASSED" if ok else "SELF-TEST FAILED", sum(results), len(results), time.time() - t0))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
