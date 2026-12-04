#!/usr/bin/env python3
"""Add a generic Live Object Model command, `aplanos_lom`, to the AbletonMCP remote script.

    python3 rois_patch_lom.py "<path to AbletonMCP/__init__.py>" [...]

Idempotent: a script that already has the command is left as is. A backup is written next to
the script (`.bak-claude-20261204-c`) before the first change. Live loads the new command at
its next start.

The command takes {"ops": [...]} and runs each op on Live's main thread:
    {"get": "song.tracks{VOX REF}.mixer_device.volume.value"}
    {"set": "song.record_mode", "value": true}
    {"call": "song.create_audio_track", "args": [-1]}
    {"route": "song.tracks[25]", "kind": "input", "type": "VOX", "channel": "Post FX"}
    {"dir": "song.tracks[0]"}
Paths start at `song` or `app`; `[n]` indexes a list, `{NAME}` picks the item with that name.
"""
import shutil
import sys

MARK = "aplanos-rois-20261204-lom"

BRANCH = '''        if command_type == "aplanos_lom":  # %s
            return {"results": [self._aplanos_lom_op(op) for op in params.get("ops", [])]}
''' % MARK

HELPERS = '''    def _aplanos_lom_split(self, path):  # %s
        parts, cur, depth = [], "", 0
        for ch in path:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            if ch == "." and depth == 0:
                parts.append(cur)
                cur = ""
            else:
                cur += ch
        parts.append(cur)
        return parts

    def _aplanos_lom_step(self, obj, part):
        import re
        m = re.match(r"^([A-Za-z][A-Za-z_0-9]*)(.*)$", part)
        if not m:
            raise ValueError("bad path element: " + part)
        obj = getattr(obj, m.group(1))
        for sel in re.findall(r"\\[-?\\d+\\]|\\{[^}]*\\}", m.group(2)):
            seq = list(obj)
            if sel[0] == "[":
                obj = seq[int(sel[1:-1])]
            else:
                key = sel[1:-1]
                hits = [x for x in seq if getattr(x, "name", None) == key]
                if not hits:
                    hits = [x for x in seq if getattr(x, "display_name", None) == key]
                if len(hits) != 1:
                    raise ValueError("%%d matches for {%%s}" %% (len(hits), key))
                obj = hits[0]
        return obj

    def _aplanos_lom_resolve(self, path):
        parts = self._aplanos_lom_split(path)
        if parts[0] == "song":
            obj = self._song
        elif parts[0] == "app":
            obj = self.application()
        else:
            raise ValueError("path must start with song or app")
        for part in parts[1:]:
            obj = self._aplanos_lom_step(obj, part)
        return obj

    def _aplanos_lom_json(self, v, depth=0):
        if v is None or isinstance(v, (bool, int, float, str)):
            return v
        if hasattr(v, "__len__") and hasattr(v, "__getitem__"):
            try:
                if depth >= 1:
                    return "<seq %%d>" %% len(v)
                return [self._aplanos_lom_json(x, depth + 1) for x in v]
            except Exception:
                pass
        for a in ("display_name", "name"):
            try:
                n = getattr(v, a)
                if isinstance(n, str):
                    return "%%s<%%s>" %% (type(v).__name__, n)
            except Exception:
                pass
        return str(v)

    def _aplanos_lom_op(self, op):
        try:
            if "get" in op:
                return {"ok": True, "value": self._aplanos_lom_json(self._aplanos_lom_resolve(op["get"]))}
            if "set" in op:
                parts = self._aplanos_lom_split(op["set"])
                parent = self._aplanos_lom_resolve(".".join(parts[:-1]))
                attr = parts[-1]
                if not attr.replace("_", "").isalnum():
                    raise ValueError("bad attribute: " + attr)
                setattr(parent, attr, op["value"])
                return {"ok": True, "value": self._aplanos_lom_json(getattr(parent, attr))}
            if "call" in op:
                fn = self._aplanos_lom_resolve(op["call"])
                return {"ok": True, "value": self._aplanos_lom_json(fn(*op.get("args", [])))}
            if "dir" in op:
                obj = self._aplanos_lom_resolve(op["dir"])
                return {"ok": True, "value": [a for a in dir(obj) if not a.startswith("_")]}
            if "route" in op:
                obj = self._aplanos_lom_resolve(op["route"])
                kind = op.get("kind", "input")
                types = list(getattr(obj, "available_%%s_routing_types" %% kind))
                hit = [t for t in types if t.display_name == op["type"]]
                if not hit:
                    raise ValueError("routing type %%r not in %%s" %% (op["type"], [t.display_name for t in types]))
                setattr(obj, "%%s_routing_type" %% kind, hit[0])
                if op.get("channel"):
                    chs = list(getattr(obj, "available_%%s_routing_channels" %% kind))
                    hit = [c for c in chs if c.display_name == op["channel"]]
                    if not hit:
                        raise ValueError("channel %%r not in %%s" %% (op["channel"], [c.display_name for c in chs]))
                    setattr(obj, "%%s_routing_channel" %% kind, hit[0])
                return {"ok": True, "value": [getattr(obj, "%%s_routing_type" %% kind).display_name,
                                              getattr(obj, "%%s_routing_channel" %% kind).display_name]}
            raise ValueError("unknown op: %%s" %% list(op))
        except Exception as e:
            return {"ok": False, "error": "%%s: %%s" %% (type(e).__name__, e)}

''' % MARK


def patch(path):
    src = open(path, encoding="utf-8").read()
    if MARK in src:
        print("already patched:", path)
        return
    old_tuple = '"aplanos_device_props"):  # aplanos-rois-20261204'
    old_raise = '        raise Exception("unknown aplanos command: " + command_type)\n'
    anchor = "    # Command implementations\n"
    for needle in (old_tuple, old_raise, anchor):
        if src.count(needle) != 1:
            raise SystemExit("anchor not found exactly once in %s: %r" % (path, needle))
    src = src.replace(old_tuple, '"aplanos_device_props", "aplanos_lom"):  # aplanos-rois-20261204')
    src = src.replace(old_raise, BRANCH + old_raise)
    src = src.replace(anchor, HELPERS + anchor)
    compile(src, path, "exec")
    shutil.copy2(path, path + ".bak-claude-20261204-c")
    open(path, "w", encoding="utf-8").write(src)
    print("patched:", path)


if __name__ == "__main__":
    for p in sys.argv[1:]:
        patch(p)
