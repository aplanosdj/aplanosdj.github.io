#!/usr/bin/env python3
"""Extend the `aplanos_lom` command of the AbletonMCP remote script (rave build, 2026-12-04).

    python3 patch_lom_ref.py                      # patches every copy found (see default_paths)
    python3 patch_lom_ref.py "<.../AbletonMCP/__init__.py>" [...]

Needs the earlier patches (rois_patch_mcp.py, rois_patch_lom.py). Idempotent: a script that
already carries the mark is left as is. Before the first change a backup is written next to
the script (`__init__.py.bak-claude-<YYYYMMDD-HHMMSS>`); the patched text is first written to
a temporary copy and checked with `python3 -m py_compile`. Live loads the change at its next
start (the copy Live loads is the one under the User Library folder set in its preferences,
`Library.cfg`; the copy under ~/Music/Ableton/User Library is kept identical).

What it adds to `aplanos_lom` ops:
  * object references: in "args" (call) and "value" (set), `{"ref": "<path>"}` is replaced by
    the Live object at that path (same resolver as every other path), also inside lists:
        {"call": "app.browser.load_item", "args": [{"ref": "app.browser.packs.children{Core Library}.children{Racks}"}]}
        {"set": "song.view.selected_track", "value": {"ref": "song.tracks{LEAD}"}}
  * `{"each": "<path to a sequence>", "attrs": [...], "str": true}`: one row per item with the
    listed attributes (null when an attribute raises); with "str" the rows also get `display`,
    `display_min`, `display_max`, `display_default` from `str_for_value` (device parameters).
  * `{"tree": "<path to a browser item>", "depth": 2, "max": 2000}`: names of a browser
    subtree (`name`, `is_folder`, `is_loadable`, `is_device`, `uri`, `children`).
  * `"deep": n` on get / call: n more levels of nested sequences instead of "<seq n>".
"""
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MARK = "aplanos-rave-20261204-ref"
NEEDS = "aplanos-rois-20261204-lom"

OLD_HEAD = '''    def _aplanos_lom_op(self, op):
        try:
            if "get" in op:
                return {"ok": True, "value": self._aplanos_lom_json(self._aplanos_lom_resolve(op["get"]))}
'''
NEW_HEAD = '''    def _aplanos_lom_deref(self, v):  # %s
        if isinstance(v, dict) and list(v.keys()) == ["ref"]:
            return self._aplanos_lom_resolve(v["ref"])
        if isinstance(v, list):
            return [self._aplanos_lom_deref(x) for x in v]
        return v

    def _aplanos_lom_each(self, op):
        out = []
        for x in list(self._aplanos_lom_resolve(op["each"])):
            row = {}
            for a in op.get("attrs", ["name"]):
                try:
                    row[a] = self._aplanos_lom_json(getattr(x, a))
                except Exception:
                    row[a] = None
            if op.get("str"):
                for key, src in (("display", "value"), ("display_min", "min"),
                                 ("display_max", "max"), ("display_default", "default_value")):
                    try:
                        row[key] = x.str_for_value(getattr(x, src))
                    except Exception:
                        row[key] = None
            out.append(row)
        return out

    def _aplanos_lom_tree(self, item, depth, budget):
        row = {}
        for a in ("name", "is_folder", "is_loadable", "is_device", "uri"):
            try:
                row[a] = self._aplanos_lom_json(getattr(item, a))
            except Exception:
                pass
        if depth > 0 and budget[0] > 0:
            try:
                kids = list(item.children)
            except Exception:
                kids = []
            if kids:
                row["children"] = []
                for k in kids:
                    if budget[0] <= 0:
                        row["truncated"] = True
                        break
                    budget[0] -= 1
                    row["children"].append(self._aplanos_lom_tree(k, depth - 1, budget))
        return row

    def _aplanos_lom_op(self, op):
        try:
            op = dict(op)
            if "args" in op:
                op["args"] = self._aplanos_lom_deref(op["args"])
            if "value" in op:
                op["value"] = self._aplanos_lom_deref(op["value"])
            deep = -int(op.get("deep", 0))
            if "each" in op:
                return {"ok": True, "value": self._aplanos_lom_each(op)}
            if "tree" in op:
                return {"ok": True, "value": self._aplanos_lom_tree(
                    self._aplanos_lom_resolve(op["tree"]), int(op.get("depth", 1)), [int(op.get("max", 2000))])}
            if "get" in op:
                return {"ok": True, "value": self._aplanos_lom_json(self._aplanos_lom_resolve(op["get"]), deep)}
''' % MARK

OLD_CALL = '''                return {"ok": True, "value": self._aplanos_lom_json(fn(*op.get("args", [])))}
'''
NEW_CALL = '''                return {"ok": True, "value": self._aplanos_lom_json(fn(*op.get("args", [])), deep)}
'''


def default_paths():
    """Every AbletonMCP/__init__.py Live may load: the default User Library and the User Library
    folder named in each Live version's Library.cfg."""
    home = Path.home()
    rel = Path("Remote Scripts") / "AbletonMCP" / "__init__.py"
    found = [home / "Music" / "Ableton" / "User Library" / rel]
    for cfg in sorted((home / "Library" / "Preferences" / "Ableton").glob("Live */Library.cfg")):
        txt = cfg.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"<UserLibrary>.*?<ProjectPath Value=\"([^\"]*)\"", txt, re.S)
        if m:
            found.append(Path(m.group(1)) / "User Library" / rel)
    out = []
    for p in found:
        if p.is_file() and p not in out:
            out.append(p)
    return out


def md5(path):
    return hashlib.md5(Path(path).read_bytes()).hexdigest()


def patch(path):
    path = Path(path)
    src = path.read_text(encoding="utf-8")
    if MARK in src:
        print("already patched:", path, md5(path))
        return
    if NEEDS not in src:
        raise SystemExit("%s: the aplanos_lom patch (rois_patch_lom.py) is missing" % path)
    for needle in (OLD_HEAD, OLD_CALL):
        if src.count(needle) != 1:
            raise SystemExit("anchor not found exactly once in %s: %r" % (path, needle[:70]))
    new = src.replace(OLD_HEAD, NEW_HEAD).replace(OLD_CALL, NEW_CALL)
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "abletonmcp_patched.py"
        probe.write_text(new, encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "py_compile", str(probe)], capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit("patched text does not compile, nothing written:\n" + r.stderr)
    backup = Path(str(path) + ".bak-claude-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(path, backup)
    path.write_text(new, encoding="utf-8")
    print("patched:", path, md5(path))
    print("backup :", backup)


if __name__ == "__main__":
    paths = [Path(p) for p in sys.argv[1:]] or default_paths()
    if not paths:
        raise SystemExit("no AbletonMCP/__init__.py found")
    for p in paths:
        patch(p)
    sums = {md5(p) for p in paths}
    print("copies identical" if len(sums) == 1 else "WARNING: the copies differ: %s" % sums)
