#!/usr/bin/env python3
"""Rave Edit: client for the running Live (AbletonMCP remote script, command `aplanos_lom`).

Standard library only, so plain `python3` runs it on the Mac.

    python3 live.py info                         # tempo, tracks, returns, devices, open dialog
    python3 live.py params "song.tracks{KICK}.devices[0]"
    python3 live.py catalogue OUT.json "Simpler" "Wavetable" ...   # parameters of native devices: each one is
                                                 # inserted on the track named SCRATCH, read, then removed
    python3 live.py save                         # Cmd+S in Live (Live has no save call)

As a module:
    from live import Live
    lv = Live()
    dev = lv.insert_device("song.tracks{KICK}", "Simpler")
    lv.load_sample(dev, "/path/kick.wav")
    lv.set_param(dev, "Transpose", "-2 st")      # by displayed value, units understood
    lv.set_param(dev, "Filter Type", "Lowpass")  # quantized parameters by item name

Paths: `song...` or `app...`, attributes joined by dots, sequence items by `[n]` or `{NAME}` (name, then
display name). Every write is read back; a failed op raises LiveError with the op in the message.
"""
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

HOST, PORT = "127.0.0.1", 9877
# Internal values found by _search, so that a second run sets each value in one call instead of ~200 display
# lookups (they freeze Live's screen). Key: parameter name, range and wanted number; an entry is used only if
# Live still displays exactly the same text for it.
CACHE = Path(__file__).resolve().parent / "param_cache.json"
NUM = re.compile(r"[-+]?\d*\.?\d+(?:e[-+]?\d+)?", re.I)


class LiveError(RuntimeError):
    pass


def number(s):
    """Displayed value -> number in base units: Hz, ms, dB, %, semitones. 'inf' -> -1000. None when no number."""
    if isinstance(s, (int, float)):
        return float(s)
    t = (s or "").strip()
    low = t.lower()
    if "inf" in low:
        return -1000.0
    m = NUM.search(t)
    if not m:
        return None
    x = float(m.group())
    unit = low[m.end():].strip()
    if unit.startswith("khz") or unit == "k":
        return x * 1000.0
    if unit == "s" or unit.startswith("s ") or unit.startswith("sec"):
        return x * 1000.0
    return x


class Live:
    def __init__(self, host=HOST, port=PORT, timeout=60.0, log=None):
        self.sock = socket.create_connection((host, port), timeout=10)
        self.timeout = timeout
        self.log = log or (lambda *a: print(*a, flush=True))
        self._ref = None
        self._pc = None

    # ------------------------------------------------------------------ transport
    def send(self, cmd_type, params=None):
        self.sock.settimeout(self.timeout)
        self.sock.sendall(json.dumps({"type": cmd_type, "params": params or {}}).encode("utf-8"))
        buf = b""
        while True:
            chunk = self.sock.recv(1 << 16)
            if not chunk:
                raise ConnectionError("connection closed by Live")
            buf += chunk
            try:
                return json.loads(buf.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue

    def lom_raw(self, ops):
        r = self.send("aplanos_lom", {"ops": ops})
        if r.get("status") != "success":
            raise LiveError(f"aplanos_lom failed: {r.get('message') or r}")
        return r["result"]["results"]

    def lom(self, ops):
        out = []
        for i in range(0, len(ops), 60):          # keep each main-thread job short (10 s limit in the script)
            part = ops[i:i + 60]
            for op, r in zip(part, self.lom_raw(part)):
                if not r["ok"]:
                    raise LiveError(f"{json.dumps(op, ensure_ascii=False)}: {r['error']}")
                out.append(r["value"])
        return out

    def get(self, path, deep=0):
        op = {"get": path}
        if deep:
            op["deep"] = deep
        return self.lom([op])[0]

    def set(self, path, value):
        return self.lom([{"set": path, "value": value}])[0]

    def call(self, path, *args):
        return self.lom([{"call": path, "args": list(args)}])[0]

    def try_(self, op):
        r = self.lom_raw([op])[0]
        return (True, r["value"]) if r["ok"] else (False, r["error"])

    def has_ref(self):
        """True when the remote script carries the object-reference patch (patch_lom_ref.py)."""
        if self._ref is None:
            ok, _ = self.try_({"each": "song.return_tracks", "attrs": ["name"]})
            self._ref = ok
        return self._ref

    # ------------------------------------------------------------------ song
    def names(self, seq_path):
        n = len(self.get(seq_path))
        return self.lom([{"get": f"{seq_path}[{i}].name"} for i in range(n)]) if n else []

    def track(self, name):
        """Path of a track, return track or the master by exact name ('MASTER' = master track)."""
        if name == "MASTER":
            return "song.master_track"
        for seq in ("song.tracks", "song.return_tracks"):
            # Live shows return tracks with a letter prefix ("A-HALL"): accept the bare name too
            pat = re.compile(r"(?:[A-L]-)?" + re.escape(name)) if seq.endswith("return_tracks") else None
            hits = [i for i, n in enumerate(self.names(seq)) if n == name or (pat and pat.fullmatch(n))]
            if len(hits) == 1:
                return f"{seq}[{hits[0]}]"
            if len(hits) > 1:
                raise LiveError(f"{len(hits)} tracks named {name!r}")
        raise LiveError(f"no track named {name!r}")

    def devices(self, track_path):
        n = len(self.get(track_path + ".devices"))
        ops = []
        for i in range(n):
            ops += [{"get": f"{track_path}.devices[{i}].name"}, {"get": f"{track_path}.devices[{i}].class_name"}]
        v = self.lom(ops) if ops else []
        return [{"index": i, "name": v[2 * i], "class": v[2 * i + 1]} for i in range(n)]

    def dialog(self):
        ok, msg = self.try_({"get": "app.current_dialog_message"})
        return msg if ok and msg else ""

    # ------------------------------------------------------------------ devices
    def insert_device(self, parent_path, device_name, index=None, name=None):
        """Insert a native device at the end (or at `index`) of a track or chain. Returns the device path."""
        before = len(self.get(parent_path + ".devices"))
        args = [device_name] if index is None else [device_name, int(index)]
        ok, err = self.try_({"call": parent_path + ".insert_device", "args": args})
        if not ok and index is None:
            ok, err = self.try_({"call": parent_path + ".insert_device", "args": [device_name, before]})
        if not ok:
            raise LiveError(f"insert_device({device_name!r}) on {parent_path}: {err}")
        after = len(self.get(parent_path + ".devices"))
        if after != before + 1:
            raise LiveError(f"insert_device({device_name!r}) on {parent_path}: {before} -> {after} devices")
        path = f"{parent_path}.devices[{before if index is None else int(index)}]"
        if name:
            self.set(path + ".name", name)
        return path

    def load_sample(self, simpler_path, file):
        file = str(file)
        if not Path(file).is_file():
            raise LiveError(f"sample not found: {file}")
        self.call(simpler_path + ".replace_sample", file)
        got = self.get(simpler_path + ".sample.file_path")
        if Path(str(got)).name != Path(file).name:
            raise LiveError(f"{simpler_path}: sample is {got!r}, wanted {file!r}")
        return got

    def params(self, dev_path):
        """Rows {index, name, value, min, max, quantized, items, display}."""
        base = dev_path + ".parameters"
        if self.has_ref():
            rows = self.lom([{"each": base, "str": True,
                              "attrs": ["name", "value", "min", "max", "is_quantized", "value_items", "is_enabled"]}])[0]
            return [{"index": i, "name": r.get("name"), "value": r.get("value"), "min": r.get("min"),
                     "max": r.get("max"), "quantized": bool(r.get("is_quantized")),
                     "items": r.get("value_items") if isinstance(r.get("value_items"), list) else [],
                     "display": r.get("display"), "display_min": r.get("display_min"),
                     "display_max": r.get("display_max"), "enabled": r.get("is_enabled")}
                    for i, r in enumerate(rows)]
        n = len(self.get(base))
        out = []
        for i in range(n):
            p = f"{base}[{i}]"
            name, v, lo, hi, q = self.lom([{"get": p + ".name"}, {"get": p + ".value"}, {"get": p + ".min"},
                                           {"get": p + ".max"}, {"get": p + ".is_quantized"}])
            items = self.get(p + ".value_items") if q else []
            d, dlo, dhi = self.lom([{"call": p + ".str_for_value", "args": [x]} for x in (v, lo, hi)])
            out.append({"index": i, "name": name, "value": v, "min": lo, "max": hi, "quantized": bool(q),
                        "items": items if isinstance(items, list) else [], "display": d,
                        "display_min": dlo, "display_max": dhi})
        return out

    def param_path(self, dev_path, name):
        names = self.names(dev_path + ".parameters")
        hits = [i for i, n in enumerate(names) if n == name]
        if not hits:
            hits = [i for i, n in enumerate(names) if n.lower() == name.lower()]
        if len(hits) != 1:
            near = [n for n in names if name.lower().split()[0] in n.lower()][:12]
            raise LiveError(f"{dev_path}: {len(hits)} parameters named {name!r}; near: {near}; all: {names}")
        return f"{dev_path}.parameters[{hits[0]}]"

    def set_param(self, dev_path, name, want, tol=None):
        """Set a parameter by what Live displays. `want`: number or text with unit ('1.2 kHz', '30 ms',
        '-12 dB'), an item name for quantized parameters, True/False, or {'raw': x}. Returns the display."""
        p = self.param_path(dev_path, name)
        lo, hi, quant, state = self.lom([{"get": p + ".min"}, {"get": p + ".max"}, {"get": p + ".is_quantized"},
                                         {"get": p + ".automation_state"}])
        if state != 0:
            raise LiveError(f"{p} ({name}) is automated")
        if isinstance(want, dict) and "raw" in want:
            raw = float(want["raw"])
        elif isinstance(want, bool):
            raw = hi if want else lo
        elif quant:
            items = [str(x) for x in self.get(p + ".value_items")]
            if isinstance(want, str) and want in items:
                raw = lo + items.index(want)
            elif isinstance(want, str) and [x for x in items if x.lower() == want.lower()]:
                raw = lo + [x.lower() for x in items].index(want.lower())
            elif isinstance(want, (int, float)) and not items:
                raw = float(want)
            else:
                nums = [number(x) for x in items]
                w = number(want)
                if w is None or w not in nums:
                    raise LiveError(f"{p} ({name}): {want!r} not in {items}")
                raw = lo + nums.index(w)
        else:
            w = number(want)
            if w is None:
                raise LiveError(f"{p} ({name}): no number in {want!r}")
            raw = self._search(p, name, lo, hi, w)
        self.set(p + ".value", raw)
        v = self.get(p + ".value")
        shown = self.call(p + ".str_for_value", v)
        if not isinstance(want, (dict, bool)) and not quant:
            got, w = number(shown), number(want)
            lim = tol if tol is not None else max(0.03 * abs(w), 0.06)
            if got is None or abs(got - w) > lim:
                raise LiveError(f"{p} ({name}): shows {shown!r}, wanted {want!r}")
        return shown

    def _cache(self):
        if self._pc is None:
            try:
                self._pc = json.loads(CACHE.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._pc = {}
        return self._pc

    def _search(self, p, name, lo, hi, w):
        """Internal value whose display is closest to `w`, from the cache when Live confirms it."""
        key = "%s|%.9g|%.9g|%.9g" % (name, lo, hi, w)
        pc = self._cache()
        hit = pc.get(key)
        if hit and self.call(p + ".str_for_value", hit[0]) == hit[1]:
            return hit[0]
        best = self._search_live(p, name, lo, hi, w)
        pc[key] = [best, self.call(p + ".str_for_value", best)]
        try:
            tmp = CACHE.with_name(CACHE.name + ".tmp")
            tmp.write_text(json.dumps(pc, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, CACHE)
        except OSError:
            pass
        return best

    def _search_live(self, p, name, lo, hi, w):
        best = None
        for rnd in range(4):
            vs = [lo + (hi - lo) * i / 50.0 for i in range(51)]
            fs = [number(x) for x in self.lom([{"call": p + ".str_for_value", "args": [v]} for v in vs])]
            if any(f is None for f in fs):
                raise LiveError(f"{p} ({name}): display without number, use an item name or {{'raw': x}}")
            if rnd == 0 and not min(fs) - 1e-6 <= w <= max(fs) + 1e-6:
                raise LiveError(f"{p} ({name}): {w} outside [{min(fs)}, {max(fs)}]")
            i = min(range(51), key=lambda k: (abs(fs[k] - w), k))
            best = vs[i]
            j = [k for k in range(50) if min(fs[k], fs[k + 1]) - 1e-9 <= w <= max(fs[k], fs[k + 1]) + 1e-9]
            if not j:
                break
            k = min(j, key=lambda k: abs(fs[k] - w) + abs(fs[k + 1] - w))
            lo, hi = vs[k], vs[k + 1]
        return best

    def set_params(self, dev_path, settings):
        """settings: {name: want}. Returns {name: display}; collects every error and raises once."""
        done, errors = {}, []
        for name, want in settings.items():
            try:
                done[name] = self.set_param(dev_path, name, want)
            except LiveError as e:
                errors.append(str(e))
        if errors:
            raise LiveError("\n".join(errors))
        return done

    def mixer(self, track_path, volume_db=None, pan=None, sends=None):
        m = track_path + ".mixer_device"
        if volume_db is not None:
            self._set_shown(m + ".volume", volume_db)
        if pan is not None:
            self.set(m + ".panning.value", float(pan))
        for i, db in (sends or {}).items():
            self._set_shown(f"{m}.sends[{int(i)}]", db)

    def _set_shown(self, p, want):
        lo, hi = self.lom([{"get": p + ".min"}, {"get": p + ".max"}])
        self.set(p + ".value", self._search(p, p, lo, hi, number(want)))


# ---------------------------------------------------------------------- outside Live's API
def frontmost():
    """Name of the application process in front (System Events)."""
    r = subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of first application '
                        'process whose frontmost is true'], capture_output=True, text=True)
    return r.stdout.strip()


def save_set(path=None, wait=6.0):
    """Cmd+S in Live, sent only if Live really is in front after being activated: otherwise the keystroke would
    go to another application (macOS may refuse to bring Live forward while the person works elsewhere), and
    LiveError is raised instead. With `path` (the set file), checks that the file was written. A set that was
    never saved, or lies outside a Live Project, opens a dialog instead: the person answers it."""
    before = Path(path).stat().st_mtime if path and Path(path).is_file() else None
    subprocess.run(["osascript", "-e", 'tell application "Ableton Live 12 Suite" to activate'], check=True)
    time.sleep(1.0)
    front = frontmost()
    if front not in ("Live", "Ableton Live 12 Suite"):
        raise LiveError(f"Live is not in front ({front!r}): nothing sent; press Cmd+S in Live")
    subprocess.run(["osascript", "-e", 'tell application "System Events" to keystroke "s" using command down'],
                   check=True)
    time.sleep(wait)
    if path:
        after = Path(path).stat().st_mtime if Path(path).is_file() else None
        if after is None or after == before:
            raise LiveError(f"Cmd+S sent but {path} was not written (a dialog may be open in Live)")
    return True


def open_set(path):
    subprocess.run(["open", "-a", "Ableton Live 12 Suite", str(path)], check=True)


def wait_for_live(seconds=120):
    end = time.time() + seconds
    while time.time() < end:
        try:
            lv = Live()
            lv.get("song.tempo")
            return lv
        except (OSError, LiveError, ConnectionError):
            time.sleep(2)
    raise LiveError(f"Live did not answer on {HOST}:{PORT} within {seconds} s")


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if a[0] == "save":
        lv = Live()
        f = lv.try_({"get": "song.file_path"})[1]
        save_set(f if isinstance(f, str) and f.endswith(".als") else None)
        print("saved:", f)
        return 0
    lv = Live()
    if a[0] == "info":
        info = {"tempo": lv.get("song.tempo"), "file": lv.try_({"get": "song.file_path"})[1],
                "ref_patch": lv.has_ref(), "dialog": lv.dialog(), "tracks": [], "returns": []}
        for key, seq in (("tracks", "song.tracks"), ("returns", "song.return_tracks")):
            for i, n in enumerate(lv.names(seq)):
                info[key].append({"name": n, "devices": [d["name"] for d in lv.devices(f"{seq}[{i}]")]})
        info["master"] = [d["name"] for d in lv.devices("song.master_track")]
        print(json.dumps(info, ensure_ascii=False, indent=1))
    elif a[0] == "params":
        for r in lv.params(a[1]):
            extra = f"  items {r['items']}" if r["items"] else f"  [{r.get('display_min')} .. {r.get('display_max')}]"
            print(f"{r['index']:3d} {r['name']:28s} {str(r['display']):>14s}{extra}")
    elif a[0] == "catalogue":
        out, names = a[1], a[2:]
        tp = lv.track("SCRATCH")
        if lv.devices(tp):
            raise LiveError("the SCRATCH track must be empty")
        cat = {}
        for n in names:
            try:
                dev = lv.insert_device(tp, n)
                cat[n] = {"class": lv.get(dev + ".class_name"), "parameters": lv.params(dev)}
                idx = int(dev.rsplit("[", 1)[1][:-1])
                lv.call(tp + ".delete_device", idx)
                print(f"{n}: {len(cat[n]['parameters'])} parameters", flush=True)
            except LiveError as e:
                cat[n] = {"error": str(e)}
                print(f"{n}: ERROR {e}", flush=True)
        Path(out).write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
