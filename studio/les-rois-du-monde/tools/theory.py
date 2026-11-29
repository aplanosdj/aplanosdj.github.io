"""Chord symbols, scales and voice leading."""
from __future__ import annotations

import re

NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
NAMES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
NAMES_FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

QUALITIES = {
    "": (0, 4, 7), "maj": (0, 4, 7), "m": (0, 3, 7), "min": (0, 3, 7),
    "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11), "m7": (0, 3, 7, 10),
    "sus2": (0, 2, 7), "sus4": (0, 5, 7), "dim": (0, 3, 6), "add9": (0, 4, 7, 14), "madd9": (0, 3, 7, 14),
    "5": (0, 7),
}
MAJOR = (0, 2, 4, 5, 7, 9, 11)
MINOR = (0, 2, 3, 5, 7, 8, 10)        # natural minor
HARMONIC_MINOR = (0, 2, 3, 5, 7, 8, 11)

CHORD_RE = re.compile(r"^([A-G])([#b]?)(maj7|madd9|maj|min|m7|m|7|sus2|sus4|dim|add9|5)?(?:/([A-G])([#b]?))?$")


def pc(name: str) -> int:
    base = NOTE[name[0]]
    for ch in name[1:]:
        base += 1 if ch == "#" else -1 if ch == "b" else 0
    return base % 12


def parse(sym: str):
    """'Am' -> (root_pc, intervals, bass_pc)."""
    m = CHORD_RE.match(sym.strip())
    if not m:
        raise ValueError(f"unknown chord symbol {sym!r}")
    root = pc(m.group(1) + m.group(2))
    ivs = QUALITIES[m.group(3) or ""]
    bass = pc(m.group(4) + (m.group(5) or "")) if m.group(4) else root
    return root, ivs, bass


def chord_pcs(sym: str) -> set:
    r, ivs, b = parse(sym)
    return {(r + i) % 12 for i in ivs} | {b}


def scale_pcs(root_pc: int, mode=MINOR) -> set:
    return {(root_pc + i) % 12 for i in mode}


def nearest(pitch_class: int, target: int) -> int:
    """MIDI note of pitch_class closest to target."""
    base = target - ((target - pitch_class) % 12)
    cands = [base, base + 12, base - 12]
    return min(cands, key=lambda p: (abs(p - target), p))


def voice(sym: str, prev=None, center=62, n_voices=4, spread_max=14):
    """Close voicing of the chord near `center`, moving minimally from `prev`."""
    from itertools import product
    r, ivs, _ = parse(sym)
    base = sorted({(r + i) % 12 for i in ivs})
    pc_sets = [base]
    if n_voices > len(base):          # double any chord tone
        pc_sets = [base + [d] for d in base]
    combos = []
    for pcs in pc_sets:
        options = [[p for p in range(center - 12, center + 13) if p % 12 == q] for q in pcs]
        combos.extend(product(*options))
    best, best_cost = None, None
    for combo in combos:
        notes = sorted(combo)
        if len(set(notes)) != len(notes) or notes[-1] - notes[0] > spread_max:
            continue
        if any(b - a < 2 for a, b in zip(notes, notes[1:])) and len(notes) > 3:
            continue                  # avoid semitone/unison clusters in 4-voice pads
        mean = sum(notes) / len(notes)
        cost = abs(mean - center) * 0.6
        if prev:
            cost += sum(min(abs(a - b) for b in prev) for a in notes) / len(notes)
        if best_cost is None or cost < best_cost:
            best, best_cost = notes, cost
    if best is None:
        raise ValueError(f"no voicing for {sym}")
    return best


def bass_note(sym: str, low=31, high=43) -> int:
    """Chord bass (root or slash bass) in [low, high]."""
    _, _, b = parse(sym)
    n = low + ((b - low) % 12)
    return n if n <= high else n - 12


def name(p: int, flats=False) -> str:
    """MIDI -> name with Ableton octave numbering (60 = C3)."""
    return (NAMES_FLAT if flats else NAMES_SHARP)[p % 12] + str(p // 12 - 2)
