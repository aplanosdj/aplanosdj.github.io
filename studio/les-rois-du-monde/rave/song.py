#!/usr/bin/env python3
"""Rave Edit: the score. Constants, sections, chord grids, patterns of every MIDI track, vocal placements.

    python3 rave/song.py            (from the repo folder studio/les-rois-du-monde)
        writes build/rave_base.als   (24 tracks, 3 returns, one locator per section, tempo 155, no device)
        and    build/rave_song.json  (sections, chord per half-bar, tracks, vocal placements, who plays where)
        and    build/automation_plan.json  (AUTOMATION: lanes in displayed values, for resolve_plan.py)
    python3 rave/song.py --check    prints the notes per track and section, the arrangement review and
                                    runs every self-check (the set is written to a temporary folder only)
    options: --key-shift N (semitones, overrides KEY_SHIFT), --out DIR (default: ../build)

Contract: rave/SPEC.md. The set is written with tools/als.py (standard library only). build() does the
same from another script; importing this module only needs the standard library.

Conventions
  * A note is (pitch, start, duration, velocity), times in beats (quarter notes) from 0; bar n starts at
    (n - 1) * 4. A "step" is a 16th (0.25 beat), 16 steps per bar, counted from 0.
  * Note names are scientific (C4 = 60): Eb2 = 39 (77.8 Hz), Gb3 = 54. Live shows them one octave lower.
  * Tonal tracks carry real pitches; one-shot drum and FX tracks use note 60.
  * Velocity: 100 normal, 127 accent, 50 to 70 ghost.
  * KEY_SHIFT transposes every tonal track; the chord names written to the JSON follow it.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import tempfile
from collections import namedtuple
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
REPO = HERE.parent


def tool(name: str):
    """tools/als.py (the .als writer) or tools/check_set.py, imported when first needed: the constants,
    patterns and placements of this module stay importable where ../tools is absent."""
    if str(REPO / "tools") not in sys.path:
        sys.path.insert(0, str(REPO / "tools"))
    return __import__(name)

# =============================================================================================== constants
TITLE = "Les Rois du Monde (aplanos Rave Edit)"
TEMPO = 155.0
TOTAL_BARS = 217
TAIL_BARS = 2                    # room for the reverb tail after bar 217
KEY = "Eb minor"
KEY_SHIFT = 0                    # semitones; transposes every tonal part (and, in vox_prep.py, the vocal)

SECTIONS = [  # (name, first bar, last bar, chord grid)
    ("INTRO", 1, 8, "R"), ("KICK", 9, 16, "R"), ("HATS", 17, 24, "R"),
    ("GROOVE A", 25, 40, "R"), ("GROOVE B", 41, 56, "C"),    # v02: C, the first full chorus is at bar 41
    ("BREAK 1", 57, 64, "R"), ("BUILD 1", 65, 72, "R"),
    ("DROP 1A", 73, 80, "R"), ("DROP 1B", 81, 88, "R"), ("DROP 1C", 89, 104, "R"),
    ("THEME", 105, 112, "C"), ("PEAK 1", 113, 120, "C"),
    ("BREAKDOWN", 121, 128, "C"), ("BREAKDOWN THEME", 129, 136, "C"),
    ("BUILD 2", 137, 145, "R"),
    ("DROP 2A", 146, 161, "R"), ("PEAK 2", 162, 177, "C"),
    ("PEAK 3A", 178, 185, "C"), ("PEAK 3B", 186, 193, "R"),
    ("OUTRO A", 194, 209, "R"), ("OUTRO B", 210, 217, "R"),
]
KICK_OUT_BARS = [24, 40, 56, 72, 88, 104, 120, 145, 161, 177, 193, 209]  # whole bar without kick
NO_KICK = [(1, 8), (57, 72), (121, 145)]      # bars without any kick
NO_BASS = [(1, 24), (57, 64), (121, 140), (145, 145)]
# Not in SPEC (see the report): bar 72 is the near-silent bar, and in bar 161 the low end drops out
# completely before PEAK 2, as in the reference track (ref_profile.md, section 3, "Drop 2a").
BASS_REST_BARS = [72, 161]
SILENT_BARS = [72, 145]          # nothing but the riser, the noise (145) and the bare vocal

# Chord grids; they restart at the first bar of each section.
GRIDS = {
    "R": [["Ebm"], ["Gb"], ["Abm7"], ["Db"]],          # 4 bars, one chord per bar
    "C": [["Ebm", "Abm7"], ["Db", "Bb7/D"]],           # 2 bars, two chords per bar
}
SCALE = ("Eb", "F", "Gb", "Ab", "Bb", "Cb", "Db")      # Eb natural minor
SCALE_EXTRA = {"Bb7/D": ("D",)}                        # D natural only while Bb7/D is in force

# Per chord: chord tones, tensions a melody note may hold, bass root (SPEC section 3), stab track and
# root, pad voicing (root, fifth, third an octave up, seventh where the grid has one), hoover notes
# (degrees 1, 3 and 5 of the user's motif, kept between Db3 and Db4).
CHORDS = {
    "Ebm":   dict(tones=("Eb", "Gb", "Bb"), tensions=("F",), bass="Eb2", stab=("STAB m", "Eb3"),
                  pad=("Eb3", "Bb3", "Gb4"), hoover=("Eb3", "Gb3", "Bb3")),
    "Gb":    dict(tones=("Gb", "Bb", "Db"), tensions=("Ab", "Eb"), bass="Gb2", stab=("STAB M", "Gb3"),
                  pad=("Gb3", "Db4", "Bb4"), hoover=("Gb3", "Bb3", "Db4")),
    "Abm7":  dict(tones=("Ab", "Cb", "Eb", "Gb"), tensions=("Bb",), bass="Ab2", stab=("STAB m", "Ab3"),
                  pad=("Ab3", "Eb4", "Gb4", "Cb5"), hoover=("Ab3", "Cb4", "Eb3")),
    "Db":    dict(tones=("Db", "F", "Ab"), tensions=("Eb", "Bb"), bass="Db2", stab=("STAB M", "Db3"),
                  pad=("Db3", "Ab3", "F4"), hoover=("Db3", "F3", "Ab3")),
    "Bb7/D": dict(tones=("Bb", "D", "F", "Ab"), tensions=("Cb",), bass="D2", stab=("STAB M", "Bb3"),
                  pad=("D3", "Bb3", "F4", "Ab4"), hoover=None),
}

# =============================================================================================== tracks
# (group, name, kind, tonal, Live colour index)
TRACKS = [
    ("DRUMS", "KICK", "midi", False, 14), ("DRUMS", "CLAP", "midi", False, 14),
    ("DRUMS", "HAT OFF", "midi", False, 15), ("DRUMS", "HAT 16", "midi", False, 15),
    ("DRUMS", "RIDE", "midi", False, 15), ("DRUMS", "CRASH", "midi", False, 15),
    ("DRUMS", "ROLL", "midi", False, 14), ("DRUMS", "PERC", "midi", False, 14),    # v03: PERC, the gallop
    ("BASS", "BASS OFF", "midi", True, 2), ("BASS", "BASS OCT", "midi", True, 2),
    ("BASS", "ACID", "midi", True, 3),
    ("MUSIC", "LEAD", "midi", True, 24), ("MUSIC", "STAB m", "midi", True, 25),
    ("MUSIC", "STAB M", "midi", True, 25), ("MUSIC", "HOOVER", "midi", True, 26),
    ("MUSIC", "ARP", "midi", True, 21), ("MUSIC", "PAD", "midi", True, 22),
    ("FX", "RISER", "midi", False, 11), ("FX", "IMPACT", "midi", False, 11),
    ("FX", "NOISE", "midi", False, 11),
    ("VOX", "VOX REFRAIN", "audio", False, 18), ("VOX", "VOX HOOK A", "audio", False, 18),
    ("VOX", "VOX HOOK B", "audio", False, 19), ("VOX", "VOX FX", "audio", False, 20),
]
RETURNS = [("HALL", 40), ("DELAY", 41), ("PLATE", 42)]
TRACK_NAMES = [t[1] for t in TRACKS]
MIDI_TRACKS = [t[1] for t in TRACKS if t[2] == "midi"]
AUDIO_TRACKS = [t[1] for t in TRACKS if t[2] == "audio"]
TONAL_TRACKS = [t[1] for t in TRACKS if t[3]]
ONE_SHOT = 60                    # note of the one-shot drum and FX tracks
MID_PARTS = ("LEAD", "HOOVER", "STAB", "ARP", "ACID", "VOX")   # what the arrangement review counts
ABBREV = ["INTRO", "KICK", "HATS", "GRV A", "GRV B", "BRK 1", "BLD 1", "DRP1A", "DRP1B", "DRP1C", "THEME",
          "PEAK1", "BRKDN", "BD TH", "BLD 2", "DRP2A", "PEAK2", "PK 3A", "PK 3B", "OUT A", "OUT B"]

# =============================================================================================== vocals
# Phrase id = "<take>_<suffix>": cN_full (lines 1-8), cN_L3 / cN_L7 (the two hook lines the user chose:
# chorus line 3 and chorus line 7). vox_prep.py also cuts the halves cN_L3a/b and cN_L7a/b; version 02 no
# longer places them (the user: the voices must not be cut).
# A placement is (track, suffix, bar, shift_beats); clip position = (bar-1)*4 + shift_beats + offset_beats
# (offset_beats comes from vox_manifest.json).
# v03, the producer's option D for "sur la Terre" (scratchpad rave/v03/vox_terre/finding.md: the cut is right, "terre"
# was accelerated x1.35 and short on the kick): hook line 3 is placed as L3s, a variant file that vox_variants.py makes
# on the Mac from cN_L3 with "terre" 20 % slower. A variant keeps the line of its source (VOX_VARIANTS: suffix -> the
# suffix it replaces), hence the kind "L" for spans, masks, clear windows and the placement rule. v02/v03a: "L3".
VOX_VARIANTS = {"L3s": "L3"}
HA, HB, FX, RF = "VOX HOOK A", "VOX HOOK B", "VOX FX", "VOX REFRAIN"
VOCALS_SPEC = {      # version 02: the first full chorus at bar 41 (1:02); whole lines everywhere else. v03: L3 -> L3s
    "INTRO": [(FX, "L3s", 7, 0)],
    "HATS": [(FX, "L7", 23, 0)],
    "GROOVE A": [(HA, "L3s", 31, 0), (HB, "L7", 39, 0)],
    "GROOVE B": [(RF, "full", 41, 0)],
    "BREAK 1": [(HA, "L3s", 59, 0), (HB, "L7", 63, 0)],
    "BUILD 1": [(HB, "L7", 67, 0), (HA, "L3s", 71, 0)],
    "DROP 1B": [(HA, "L3s", 83, 0), (HB, "L7", 87, 0)],
    "DROP 1C": [(HB, "L7", 95, 0), (HA, "L3s", 99, 0), (HB, "L7", 103, 0)],
    "THEME": [(HA, "L3s", 107, 0), (HB, "L7", 111, 0)],
    "PEAK 1": [(HA, "L3s", 115, 0), (HB, "L7", 119, 0), (FX, "L3s", 115, 0), (FX, "L7", 119, 0)],
    "BREAKDOWN": [(RF, "full", 121, 0)],
    "BREAKDOWN THEME": [(RF, "full", 129, 0)],
    "BUILD 2": [(HA, "L3s", 139, 0), (HB, "L7", 143, 0)],
    "DROP 2A": [(HA, "L3s", 152, 0), (HB, "L7", 160, 0)],
    "PEAK 2": [(RF, "full", 162, 0), (RF, "full", 170, 0)],
    "PEAK 3A": [(RF, "full", 178, 0)],
    "PEAK 3B": [(HA, "L3s", 188, 0), (HB, "L7", 192, 0)],
    "OUTRO A": [(HA, "L3s", 200, 0), (HB, "L7", 208, 0)],
    "OUTRO B": [(FX, "L3s", 212, 0), (FX, "L7", 216, 0)],
}
VOCALS_EXTRA = {}
BARE_EXCEPTIONS = []
# Takes: "*" = every hook; a section entry applies to its phrases in order of placement (a tuple gives one
# take per successive placement on a track).
TAKES = {"*": "c1", "GROOVE B": "c1", "BREAKDOWN": "c1", "BREAKDOWN THEME": "c2", "PEAK 2": ("c3", "c5"), "PEAK 3A": "c6"}
# Nominal extent of a phrase in beats from the bar line of its bar (vox_prep.py cut points: a line starts an
# 8th after its bar line, the halves split at 2.5 beats, the last syllable ends 0.6 beat into the next bar).
VOX_SPAN = {"a": (0.5, 2.5), "b": (2.5, 4.75), "L": (0.5, 4.75), "full": (-0.5, 33.0)}
# Where the riff of the LEAD and the HOOVER keep quiet around a phrase, in beats from the bar line of its
# bar (the theme of the LEAD on grid C is never masked: there it doubles the voice).
# v03: "a" and "L" start half a beat earlier (v02: 0.0), so the last attack before a line comes at least one beat
# before its first syllable (0.5 beat after the bar line): the lead answers in the gaps.
VOX_MASK = {"a": (-0.5, 2.5), "b": (2.5, 5.25), "L": (-0.5, 5.25), "full": (-0.5, 33.0)}
# v03: where no ROLL, NOISE, RISER or IMPACT may sound around a phrase, in beats from the bar line of its bar:
# from 2 beats before the first syllable (VOX_SPAN start - 2) to half a beat after the nominal end; a full chorus
# from 2.5 beats before its bar line. ROLL skips the notes that would start inside; NOISE, RISER and IMPACT are
# dropped where they would sound inside (check 11). New in v03: in v02, 16 of the 33 entries had FX in the 2 beats
# before them (101 ROLL notes, 16 NOISE sweeps, 4 RISERs and 5 IMPACTs started inside these windows), the noise
# the producer heard "just before the words".
VOX_CLEAR = {"a": (-1.5, 3.0), "b": (0.5, 5.25), "L": (-1.5, 5.25), "full": (-2.5, 33.5)}
# v03: L3s (c1) in beats from the bar line of its bar, worked out from the numbers of the preview the producer chose
# (terre_preview.py "B" on c1_L3: the 4.5-beat file 0.25 beat after the bar line, its last sample at 4.5985; the split
# 352 ms before the file end, at the level minimum of the closure of the t; the tail from the split to the last sample
# 293 -> 367 ms). Up to the split L3s is L3; after it a time t of L3 moves to split + (t - split) / 0.8. Times of
# "te" and "rr" from finding.md (L3: "te" voiced from 330 ms, "rr" until 110 ms before the file end). vox_variants.py
# measures the split and the last sample on the Mac and compares them with these.
#   L3:  "te" 3.898, "rr" ends 4.466, last sample 4.599, file 0.25-4.75
#   L3s: "te" 3.912, "rr" ends 4.622, last sample 4.788, file 0.25-5.0 (padded to the 16th)
# The kind "L" holds it (check 6): VOX_SPAN "L" ends 4.75, after every syllable ("rr" 4.622); only the last 14 ms of
# the 80 ms fade-out lie past it (the dip after "rr", about -37 dBFS before L3's 50 ms and L3s's 80 ms fade-outs, so
# below -70 dBFS there). VOX_MASK and VOX_CLEAR "L" end at 5.25, past the end of the file (5.0).
L3S_TIMING = {"split": 3.841, "te": 3.912, "rr_end": 4.622, "audio_end": 4.788, "file_end": 5.0}

# =============================================================================================== melodies
# CHORUS_MELODY: the sung chorus, 8 bars on grid C, at the pitch of the voice (the LEAD plays it one octave
# higher). Derived from the vocal pitch analysis of the six chorus takes (scratchpad rave/vocal:
# vocal_phrases.md section 6, melody_meas_c*.json, ridges3.txt, ridges_avg.txt), quantised to 16ths.
# The singers start each syllable about a 32nd ahead of the grid; onsets are rounded up to the next 16th.
# Entries: (step, note, length in steps[, "p" = soft pick-up]).
CHORUS_MELODY = [
    # 1  Ebm | Abm7    line 1
    [(0, "Gb3", 2), (2, "Eb3", 2, "p"), (4, "Eb3", 2), (6, "Gb3", 2), (8, "Bb3", 4), (12, "Bb3", 1),
     (13, "Gb3", 1), (14, "Ab3", 2)],
    # 2  Db | Bb7/D    line 2
    [(0, "Ab3", 3), (4, "Gb3", 1), (5, "Eb3", 1), (6, "F3", 2), (8, "F3", 2), (10, "Ab3", 2), (12, "Bb3", 2),
     (14, "Cb4", 2)],
    # 3  Ebm | Abm7    line 3, HOOK A
    [(0, "Bb3", 2), (2, "Gb3", 2, "p"), (4, "Gb3", 2), (6, "Gb3", 2), (8, "Gb3", 2), (10, "Gb3", 1),
     (11, "Gb3", 1), (12, "Gb3", 2), (14, "Ab3", 2)],
    # 4  Db | Bb7/D    line 4
    [(0, "F3", 3), (4, "Gb3", 2), (6, "F3", 2), (8, "F3", 2), (10, "F3", 2), (12, "Bb3", 2)],
    # 5  Ebm | Abm7    line 5
    [(2, "Eb3", 2, "p"), (4, "Gb3", 2), (6, "Gb3", 1), (7, "Gb3", 1), (8, "Gb3", 2), (10, "Gb3", 2),
     (12, "Gb3", 2), (14, "Ab3", 2)],
    # 6  Db | Bb7/D    line 6
    [(0, "F3", 2), (4, "Eb3", 2), (6, "F3", 2), (8, "F3", 1), (9, "F3", 1), (10, "F3", 2), (12, "Bb3", 2),
     (14, "Cb4", 2)],
    # 7  Ebm | Abm7    line 7, HOOK B
    [(0, "Bb3", 2), (2, "Gb3", 2, "p"), (4, "Gb3", 2), (6, "Gb3", 2), (8, "Gb3", 2), (10, "Gb3", 1),
     (11, "Gb3", 1), (12, "Gb3", 2), (14, "Ab3", 2)],
    # 8  Db | Bb7/D    line 8
    [(0, "F3", 2), (2, "F3", 2, "p"), (4, "F3", 2), (6, "F3", 2), (8, "Ab3", 2), (10, "Ab3", 2),
     (12, "Bb3", 2), (14, "F3", 2)],
]
LEAD_OCTAVE = 12                 # the lead plays the chorus one octave above the voice

# RIFF: 4 bars on grid R (Ebm | Gb | Abm7 | Db), at the pitch of the LEAD. Two cells of the chorus: the leap
# Gb -> Bb of line 1 (bars 1-2, pushed onto the 4th 16th of the beat) and the hook cell Gb Gb Gb Ab | F
# (bar 3 into bar 4, in the rhythm of the end of line 3). Gb is common to the first three chords. A
# bar gives way to the hoover where the hoover plays (second half of bar 4 in most phrases).
RIFF = [
    [(0, "Gb4", 2), (2, "Gb4", 1), (3, "Bb4", 3), (6, "Gb4", 2), (8, "Gb4", 2), (10, "Gb4", 1), (11, "Bb4", 3),
     (14, "Gb4", 2)],
    [(0, "Gb4", 2), (2, "Gb4", 1), (3, "Bb4", 3), (6, "Gb4", 2), (8, "Gb4", 2), (10, "Gb4", 1), (11, "Db5", 3),
     (14, "Bb4", 2)],
    [(0, "Gb4", 2), (2, "Gb4", 1), (3, "Ab4", 3), (6, "Gb4", 2), (8, "Gb4", 2), (10, "Gb4", 1), (11, "Gb4", 1),
     (12, "Gb4", 2), (14, "Ab4", 2)],
    [(0, "F4", 2), (2, "F4", 1), (3, "Ab4", 3), (6, "F4", 2), (8, "F4", 2), (10, "F4", 1), (11, "Db5", 3),
     (14, "Ab4", 2)],
]

# LEAD per section. Grid C: (mode, velocity scale, octave doubling). Grid R: one letter per bar:
#   R = the riff bar of that grid bar, U = the same one octave up (second phrase of a build),
#   t = teaser (first half of the bar only, soft), . = silent.
# Around every vocal phrase the riff is masked (VOX_MASK), so that lead, hoover and voice alternate.
LEAD_THEME = {
    "THEME": (1.0, False), "PEAK 1": (1.0, True), "BREAKDOWN THEME": (0.76, False),
    "PEAK 2": (1.0, True), "PEAK 3A": (1.0, True),
}
LEAD_RIFF = {
    "BUILD 1":  "RRR.UUU.",
    "DROP 1A":  "RRRRRRRR",
    "DROP 1B":  "RRR.R.R.",
    "DROP 1C":  "RRRRRRR.R.R.RRR.",
    "BUILD 2":  "RRR.UUU..",
    "DROP 2A":  "RRRRRRR.RRRRR.R.",
    "PEAK 3B":  "RRR.R.R.",
}
LEAD_RISE = {"BUILD 1": (0.70, 1.08), "BUILD 2": (0.70, 1.08)}   # velocity scale, first to last bar

# HOOVER: the user's motif in 8ths, "1 . 1 . b3 . 1 / 5 . 1 . b3 . 1" (16th grid), on the degrees of the chord
# in force (the third follows the chord). One letter per bar: H = the whole bar, h = second half only
# ("5 1 3 1"), . = silent. It answers in the second half of the phrases.
HOOVER_MOTIF = [(0, 0), (2, 0), (4, 1), (6, 0), (8, 2), (10, 0), (12, 1), (14, 0)]   # (step, index in chord "hoover")
# Where the riff of the LEAD gives way to the hoover: lead_riff() reads this table for its gaps. It keeps its v02
# value (the v02 hoover answers) while the LEAD is redesigned elsewhere: until then the lead changes only through
# VOX_MASK. What the hoover plays is HOOVER_PLAY below.
HOOVER_BARS = {
    "GROOVE B": "..........HH.H.h",   # v02: silent under the chorus (41-48)
    "DROP 1B":  "...h.H.h",
    "DROP 1C":  "...h...h.H.h...h",
    "DROP 2A":  "...h...h...h.H.h",
    "PEAK 3B":  "...h.H.h",
}
# v03: what the HOOVER plays (v02: HOOVER_BARS, which the riff still reads). The arrangement review kept two
# half-bar accents in PEAK 3B (95 notes -> 8); the producer's listening test removed the hoover entirely.
HOOVER_PLAY = {}     # v03: no hoover at all. The producer heard it as the parasitic noise before the words
                     # (listening test on the v02 set, bars 84-88: muting HOOVER removed it). Review value:
                     # {"PEAK 3B": "...h...h"}; v02: HOOVER_BARS.

# ACID: (step, L = bass octave / H = one octave up[, a = accent 127, s = slide: overlaps the next note by a
# 32nd]). Never on the beat (the kick), never below the bass root.
ACID_PATTERNS = {
    "full": [
        [(1, "L"), (2, "H", "a"), (3, "L"), (5, "L"), (6, "H", "s"), (7, "L"), (9, "L"), (10, "H", "a"), (11, "L"),
         (13, "H"), (14, "L", "s"), (15, "H")],
        [(1, "L"), (2, "H", "a"), (3, "L"), (5, "L", "s"), (6, "H"), (7, "L"), (9, "L"), (10, "H", "a"), (11, "L"),
         (13, "L", "s"), (14, "H", "a"), (15, "H")],
    ],
    "sparse": [
        [(1, "L"), (3, "L"), (6, "H", "a"), (9, "L"), (10, "H", "s"), (11, "L"), (14, "H")],
        [(1, "L"), (3, "L", "s"), (6, "H"), (9, "L"), (11, "L"), (14, "H", "a"), (15, "H")],
    ],
}
# v03: gated modes, {mode: pattern}. "rise" is the acid of the builds, under its filter ramp (AUTOMATION): the sparse
# pattern without the notes that would sound inside a clear window (VOX_CLEAR), as the roll. The acid answers the
# build lines in their gaps; it never plays in the 2 beats before a line or under it, where its opening filter and
# ACID SAT would add 4-16 kHz before the words (check 11). v02: no acid in the builds.
ACID_GATED = {"rise": "sparse"}

# ARP: 16ths through the six lowest chord tones from Db4 up (octaves 4 and 5), in broken thirds.
ARP_FLOOR = "Db4"
ARP_UP = [0, 2, 1, 3, 2, 4, 3, 5]
ARP_DOWN = [4, 2, 3, 1, 2, 0, 1, 3]
ARP_VEL = [72, 96, 104, 88]      # per 16th of the beat (the first one sits under the kick)

# STABS: syncopated 16ths, with a syncopated pair at the end of every second bar. v03: full and soft on steps
# 3, 6, 11, 14 / 3, 6, 10, 13, 15 (v02: the off-beat 8ths 2, 6, 10, 14 / 2, 6, 10, 13, 15, which the open hat and
# the bass's third 16th already hold). Sparse unchanged.
STAB_PATTERNS = {
    "full":   ([3, 6, 11, 14], [3, 6, 10, 13, 15], 100),
    "soft":   ([3, 6, 11, 14], [3, 6, 10, 13, 15], 84),
    "sparse": ([6, 14], [6, 13, 15], 88),
}

# PERC (new in v03, DRUMS): a non-metallic one-shot (909 low tom, or 808 low conga) on the "gallop" slots, the 16th
# after each kick, free of the kick (steps 0, 4, 8, 12) and of the bass (2-3, 6-7, 10-11, 14-15).
# (bar A, bar B) of (step, velocity), alternating from the first bar of the section; ARR "on" plays "gallop".
PERC_PATTERNS = {"gallop": ([(5, 100), (13, 100)], [(1, 64), (5, 100), (9, 64), (13, 100)])}

HAT16_VEL = [92, 58, 100, 64, 92, 58, 100, 70, 92, 58, 100, 64, 92, 62, 100, 80]
# v03: in the last bar of every 8-bar phrase (counted from the section start) HAT 16 rests on steps 12-15, room before
# the crash on the next downbeat; the bar keeps steps 0-11, so check 9 still sees hats in a kick-out bar. v02: none.
HAT16_REST_LAST = (12, 15)
# ROLL in a kick-out bar: 4 notes on beat 4 only, at most 96. v02: [(8, 70), (10, 82), (12, 92), (13, 102),
# (14, 112), (15, 124)] (beats 3-4, up to 124).
FILL = [(12, 64), (13, 72), (14, 84), (15, 96)]
# v03: no fill in the kick-out bar right before a full chorus. The producer heard noise "just before the words";
# on the v01 recordings (measure/pre_vox.py) that fill was the loudest 4-16 kHz source in the 2 beats before
# the choruses at bars 41, 121, 162 and 178, with the master's 4-16 kHz level 10-15 dB above the groove's.
# v03 review: fills only where they announce DROP 1C (88), THEME (104) and the outro (193); none in the DJ windows
# (24, 209) nor before the break (56). v02: the rule below gave [24, 56, 88, 104, 193, 209]; it stays as an assert.
CHORUS_BARS = sorted(bar for spec in VOCALS_SPEC.values() for _, part, bar, _ in spec if part == "full")
FILL_BARS = [88, 104, 193]
assert all(b in KICK_OUT_BARS and b not in SILENT_BARS and b + 1 not in CHORUS_BARS for b in FILL_BARS), \
    "a fill only in a kick-out bar that is not silent and not right before a full chorus"
# Build rolls: (first bar, last bar, notes per beat), velocity rising over the whole roll; the notes inside
# VOX_CLEAR are skipped. v03: shorter, darker, lower, only in the gaps between the lines: 69-70.625 in 16ths
# (26 notes) and 141-142.625 in 16ths, 144.3125-145 in 32nds (48 notes). v02: "BUILD 1" [(65, 68, 2), (69, 70, 4),
# (71, 71, 8)] and "BUILD 2" [(137, 140, 2), (141, 143, 4), (144, 144, 8)] (96 + 112 notes, under lines 7/67, 3/71,
# 3/139 and 7/143).
ROLLS = {
    "BUILD 1": [(69, 70, 4)],                    # bar 72 is the silence
    "BUILD 2": [(141, 142, 4), (144, 144, 8)],   # bar 145 is noise only
}
# Roll velocity: (start, end, exponent, accent on the beat), capped at the end value. v03: (34, 100, 1.6, 8), lower in
# the score rather than only on the fader. v02: 34 -> 127 with exponent 1.3, +10 on the beat.
ROLL_VEL = (34, 100, 1.6, 8)
# (target bar, beats before it). v03: only the drop risers, each starting after the last line of its build (lines
# end at 72.19 and 144.19); v02 [(73, 17), (146, 17), (25, 8), (41, 8), (105, 8), (162, 8)] sounded over the lines at
# 23, 39, 41, 71, 103, 143, 160 and 162. The riser file lasts 17 beats: RISER SMP starts playback
# rig_data.RISER_PLAY_BEATS (6) before its end, so the riser into 146 plays the loud last 6 beats, as in v02, and the
# one into 73 beats 11-13 (check 10: the longest riser = RISER_PLAY_BEATS).
RISERS = [(73, 2), (146, 6)]
IMPACT_BARS = [9] + [b + 1 for b in KICK_OUT_BARS]                     # crash on these section starts
# v03: the impact only on the two drop downbeats (v02: on every IMPACT_BARS bar, so under the first word of the
# choruses at 41, 121, 162 and 178).
IMPACT_ONLY = [73, 146]
# Crash only, softer (8-bar steps). v03: without 49 (the last syllable of the chorus at 41), 170 (the first word of
# the chorus at 170) and 186 (the last syllable of the chorus at 178, the same case as 49); none sounds in a line or
# in the 2 beats before it (check 10). v02: [33, 49, 81, 97, 113, 154, 170, 186].
CRASH_EXTRA = [33, 81, 97, 113, 154]
# Target bar: length in beats of the sweep that ends on its first beat. v03: into BREAK 1 (no line before 59.125)
# and the noise bar 145 into DROP 2A, as in track B. v02: 19 sweeps (9: 8, 17: 4, 25: 4, 41: 4, 57: 8, 65: 4, 81: 4,
# 89: 4, 105: 4, 113: 4, 121: 8, 129: 4, 137: 4, 146: 4, 162: 4, 178: 4, 186: 4, 194: 8, 210: 4), ending on the
# full-chorus entries 41, 121, 129, 162 and 178 and sounding over 17 sung lines.
NOISE_SWEEPS = {57: 8, 146: 4}

# v03: the ACID's filter opens through the builds, the "rising synth" that takes over most of the roll's job.
# Lanes for resolve_plan.py, written to build/automation_plan.json: (track, device, parameter, curve, value held
# outside the ramps = its static value in rig_data.py, [(first bar, last bar, value at the start, value at the end)]),
# values as Live displays them. The ACID chain has no Auto Filter (rig_data.py: ACID 303 > ACID EQ > ACID SAT >
# PUMP): the lanes go on the Drift's own low-pass, before the saturator, which adds harmonics above the cutoff that
# an Auto Filter at the end of the chain (the review's wording) would have removed. So both ramps top at 3 kHz
# (review: 4 kHz into 145; the recipe r 1.6 stops at 2.5 kHz). The build acid keeps out of the clear windows
# (ACID_GATED), so what is heard of the ramps is 0.4-2 kHz in BUILD 1 and 0.6-2.9 kHz in BUILD 2. v02: no lane.
AUTOMATION = [
    ("ACID", "ACID 303", "LP Freq", "log", "600 Hz", [(65, 71, "400 Hz", "3 kHz"), (141, 144, "600 Hz", "3 kHz")]),
]
ACID_LP_MAX = "3 kHz"            # check 1: no ACID LP Freq ramp goes higher (the lane sits before ACID SAT)
# v03: a ramp bound may also be At(bar, beats), the point `beats` after the bar line of `bar` (a whole bar, an int,
# starts at its bar line and, as the end of a ramp, includes that bar; an At end is exclusive), and a lane may be a
# mixer lane: device "MIXER", parameter "volume" or "send <RETURN>", held at the track's mix value in rig_data.py,
# values in dB as Live displays them ("-6 dB", "-inf dB"). automation_plan() writes such bounds as fractional bars,
# which resolve_plan.py passes on and automate.py's points() turns into beats.
At = namedtuple("At", "bar beats")
# v03, option D for "sur la Terre": echo throws, compiled into mixer lanes by throw_rows() (automation() = AUTOMATION
# + those lanes). Rows: (track, return, send level held = the track's mix in rig_data.py, send level of a throw,
# (start, end) in beats from the bar line of each placement of a listed part, parts). The send jumps up at the start
# and back at the end; the return repeats what came in meanwhile (DELAY PINGPONG: 3 16ths = 0.75 beat, feedback 45 %,
# each repeat 6.9 dB under the one before; DELAY EQ 500 Hz-4 kHz, so the echoes add nothing at 4-16 kHz). For L3s
# (L3S_TIMING) both jumps fall in near silence: the window opens in the closure of the t, 11 ms before the split and
# 38 ms before "te", and closes 34 ms after the last sample, so the echo carries "terre" alone. finding.md gave 3.9-4.6
# for L3, whose "terre" ends 0.19 beat earlier. A throw's echoes (THROW_REPEATS of 0.75 beat after its end; the 5th is
# 27.7 dB under the first) end 2 beats before the next vocal entry (automation_problems()).
THROWS = [("VOX HOOK A", "DELAY", "-24 dB", "-6 dB", (3.8125, 4.875), ("L3s",))]
THROW_REPEATS = 5

# v03, held by check 14: the DJ windows of the review (a.3). DJ_INTRO holds drums only (a DJ cues bar 9). The
# DJ_WINDOWS (sections KICK and HATS, and 202-217) hold no synth and no transition FX, hence no fill: the review
# dropped the fills of 24 and 209 for that reason. OUTRO_BARE (OUTRO B) holds only kick, bass and the crash on 210
# under the VOX FX lines at 212 and 216: in v02 they sat over the pad alone, and a clap or a hat there would be new
# 4-16 kHz right before the words.
DJ_INTRO = (9, 22)
DJ_WINDOWS = [(9, 24), (202, 217)]
OUTRO_BARE = (210, 217)
OUTRO_BARE_TRACKS = ("KICK", "BASS OFF", "BASS OCT", "CRASH")    # a clap there needs the producer's OK, and "CLAP" here
SYNTHS = ("ACID", "LEAD", "STAB m", "STAB M", "HOOVER", "ARP", "PAD")
TRANSITION_FX = ("ROLL", "NOISE", "RISER", "IMPACT")
# v03 review d.1 targets, held by check 10: ROLL notes (v02 244; 26 + 48 in the builds and 3 fills of 4) and bars
# where a transition FX sounds (v02 56, 25.8 %; at most 12 %).
ROLL_MAX_NOTES = 86
FX_MAX_BARS = 26

# Who plays where. A value is a mode, or a list of (first bar, last bar, mode). KICK, BASS OFF, CRASH,
# IMPACT, RISER, NOISE and ROLL follow the constants above; LEAD and HOOVER the tables above.
# v03 (arrangement review, section e), with the v02 value in the comments:
#   KICK      no PAD (v02 "full"): bars 9-22 are drums only, a window for the DJ
#   HATS      no ARP (v02 "teaser"), for the same window
#   BUILD 1/2 ACID "rise" through the builds (v02 none): the sparse pattern in the gaps of the lines (ACID_GATED),
#             its filter opening (AUTOMATION)
#   DROP 1A   no STAB (v02 "full"), DROP 2A STAB from 154 only (v02 "full"): the riff's statements stand over kick
#             and bass alone (and the acid in DROP 2A), as in track B's riff drop
#   PEAK 1    no ARP in 117-120 (v02 on), PEAK 3A and PEAK 3B no ARP (v02 "on"): room for the lead's climax
#   OUTRO A   STAB sparse in 194-201, none from 202 (v02 full 194-201, sparse 202-209): 202-217 without synth
#   OUTRO B   nothing but kick and bass (v02 {"PAD": "full"}), as Reynea's 16-bar outro. The review's item 15 gave
#             it CLAP and HAT OFF: that puts a clap at 211+3.0 and open hats at 211+2.5 and 211+3.5 (215 the same)
#             right before the VOX FX lines at 212 and 216, where v02 had only the pad: new 4-16 kHz before the
#             words. {"CLAP": "on"} alone still lands one beat before each line: only with the producer's OK
#   PERC      new: DROP 1B, DROP 1C, DROP 2A 154-161, PEAK 2, PEAK 3A, PEAK 3B
ARR = {
    "INTRO":    {"PAD": "full"},
    "KICK":     {},
    "HATS":     {"CLAP": "on", "HAT OFF": "on"},
    "GROOVE A": {"CLAP": "on", "HAT OFF": "on", "HAT 16": [(33, 40, "on")], "STAB": "sparse"},
    "GROOVE B": {"CLAP": "on", "HAT OFF": "on", "HAT 16": "on", "BASS OCT": "on", "STAB": "soft"},
    "BREAK 1":  {"HAT OFF": "soft", "ARP": "on", "PAD": "full"},
    "BUILD 1":  {"HAT OFF": "on", "HAT 16": [(69, 71, "rise")], "ARP": "on", "PAD": "full",
                 "ACID": [(65, 71, "rise")]},
    "DROP 1A":  {"BASS OCT": "on"},
    "DROP 1B":  {"CLAP": "on", "HAT OFF": "on", "BASS OCT": "on", "STAB": "full", "PERC": "on"},
    "DROP 1C":  {"CLAP": "on", "HAT OFF": "on", "HAT 16": "on", "BASS OCT": "on", "STAB": "full",
                 "ACID": "full", "ARP": [(101, 104, "on")], "PERC": "on"},
    "THEME":    {"CLAP": "on", "BASS OCT": "on", "ARP": "soft", "PAD": "full"},
    "PEAK 1":   {"CLAP": "on", "HAT OFF": "on", "HAT 16": "on", "RIDE": [(117, 120, "on")], "BASS OCT": "on",
                 "STAB": "full", "PAD": "soft"},
    "BREAKDOWN": {"PAD": "full"},
    "BREAKDOWN THEME": {"ARP": "on", "PAD": "full"},
    "BUILD 2":  {"HAT OFF": "on", "HAT 16": [(141, 144, "rise")], "ARP": "on", "PAD": "full",
                 "ACID": [(141, 144, "rise")]},
    "DROP 2A":  {"CLAP": [(154, 161, "on")], "HAT OFF": "low", "BASS OCT": "on", "STAB": [(154, 161, "full")],
                 "ACID": "sparse", "PERC": [(154, 161, "on")]},
    "PEAK 2":   {"CLAP": "on", "HAT OFF": "on", "HAT 16": "on", "RIDE": "on", "BASS OCT": "on", "STAB": "full",
                 "ARP": [(162, 169, "on")], "ACID": [(170, 177, "full")], "PAD": "soft", "PERC": "on"},
    "PEAK 3A":  {"CLAP": "on", "HAT OFF": "on", "HAT 16": "on", "RIDE": "on", "BASS OCT": "on", "STAB": "full",
                 "ACID": "full", "PAD": "soft", "PERC": "on"},
    "PEAK 3B":  {"CLAP": "on", "HAT OFF": "on", "HAT 16": "on", "RIDE": "on", "BASS OCT": "on", "STAB": "full",
                 "ACID": "full", "PERC": "on"},
    "OUTRO A":  {"CLAP": "on", "HAT OFF": "on", "HAT 16": [(194, 201, "on")], "BASS OCT": [(194, 201, "on")],
                 "STAB": [(194, 201, "sparse")]},
    "OUTRO B":  {},
}

# =============================================================================================== helpers
Sec = namedtuple("Sec", "name first last grid")
SECS = [Sec(*s) for s in SECTIONS]
SEC = {s.name: s for s in SECS}
LETTER = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "Cb"]
EPS = 1e-9


def pc(name: str) -> int:
    """Pitch class of a note name without octave ('Cb' -> 11)."""
    v = LETTER[name[0]]
    for ch in name[1:]:
        v += {"#": 1, "b": -1}[ch]
    return v % 12


def midi(name: str) -> int:
    """'Eb3' -> 51 (scientific: C4 = 60). 'Cb4' = 59."""
    m = re.fullmatch(r"([A-G])([#b]*)(-?\d)", name)
    if not m:
        raise ValueError(f"bad note name {name!r}")
    v = LETTER[m.group(1)] + sum({"#": 1, "b": -1}[c] for c in m.group(2))
    return 12 * (int(m.group(3)) + 1) + v


def note_name(p: int) -> str:
    n = FLAT_NAMES[p % 12]
    return f"{n}{(p + (1 if n == 'Cb' else 0)) // 12 - 1}"


def shift_symbol(sym: str, k: int) -> str:
    """Chord symbol transposed by k semitones ('Bb7/D', 2 -> 'C7/E')."""
    def sh(m):
        return FLAT_NAMES[(pc(m.group(0)) + k) % 12]
    return sym if k % 12 == 0 else re.sub(r"[A-G][#b]?", sh, sym)


def beat(bar: int, step: float = 0) -> float:
    return (bar - 1) * 4.0 + step * 0.25


def in_ranges(bar: int, ranges) -> bool:
    return any(a <= bar <= b for a, b in ranges)


def sec_of_bar(bar: int) -> Sec:
    for s in SECS:
        if s.first <= bar <= s.last:
            return s
    raise ValueError(f"bar {bar} outside the song")


def chord_of(bar: int, half: int) -> str:
    """Chord in force in half 0 or 1 of a bar."""
    s = sec_of_bar(bar)
    grid = GRIDS[s.grid]
    cell = grid[(bar - s.first) % len(grid)]
    return cell[half if len(cell) > 1 else 0]


def chord_at(t: float) -> str:
    bar = int(t // 4 + EPS) + 1
    return chord_of(bar, 1 if (t - (bar - 1) * 4) >= 2 - EPS else 0)


def mode(section: str, track: str, bar: int):
    spec = ARR[section].get(track)
    if spec is None or isinstance(spec, str):
        return spec
    for a, b, m in spec:
        if a <= bar <= b:
            return m
    return None


def has_kick(bar: int) -> bool:
    return not in_ranges(bar, NO_KICK) and bar not in KICK_OUT_BARS


def has_bass(bar: int) -> bool:
    return not in_ranges(bar, NO_BASS) and bar not in BASS_REST_BARS


def vel(v: float) -> int:
    return max(1, min(127, int(round(v))))


def phrase_kind(suffix: str) -> str:
    line = VOX_VARIANTS.get(suffix, suffix)      # v03: a variant (L3s) has the kind of the line it comes from
    return "full" if line == "full" else ("L" if line in ("L3", "L7") else line[-1])


# =============================================================================================== vocals
def placements():
    """Every vocal placement, with its take and nominal extent."""
    out = []
    for s in SECS:
        rows = VOCALS_SPEC.get(s.name, []) + VOCALS_EXTRA.get(s.name, [])
        count = {}
        for track, suffix, bar, shift in sorted(rows, key=lambda r: (r[2], TRACK_NAMES.index(r[0]))):
            take = TAKES.get(s.name, TAKES["*"]) if suffix == "full" else TAKES["*"]
            if isinstance(take, tuple):
                take = take[min(count.get(track, 0), len(take) - 1)]
            count[track] = count.get(track, 0) + 1
            kind = phrase_kind(suffix)
            a, b = VOX_SPAN[kind]
            out.append(dict(track=track, phrase_id=f"{take}_{suffix}", take=take, part=suffix, kind=kind, bar=bar,
                            shift_beats=shift, section=s.name, grid=s.grid, grid_bar=(bar - s.first) % 4 + 1,
                            nominal_start_beat=beat(bar) + shift + a, nominal_end_beat=beat(bar) + shift + b,
                            extra=(track, suffix, bar, shift) in VOCALS_EXTRA.get(s.name, [])))
    return out


def vox_masks(pl):
    """Spans in beats where the riff of the LEAD and the HOOVER keep quiet."""
    return [(beat(p["bar"]) + p["shift_beats"] + VOX_MASK[p["kind"]][0],
             beat(p["bar"]) + p["shift_beats"] + VOX_MASK[p["kind"]][1]) for p in pl]


def masked(t: float, masks) -> bool:
    return any(a - EPS <= t < b - EPS for a, b in masks)


def vox_clear(pl=None):
    """Spans in beats (start, end, placement) where no ROLL, NOISE, RISER or IMPACT may sound (VOX_CLEAR)."""
    return [(beat(p["bar"]) + p["shift_beats"] + VOX_CLEAR[p["kind"]][0],
             beat(p["bar"]) + p["shift_beats"] + VOX_CLEAR[p["kind"]][1], p)
            for p in (pl if pl is not None else placements())]


def starts_in(t: float, clear):
    """Placements whose clear window holds an onset at beat t."""
    return [p for a, b, p in clear if a - EPS <= t < b - EPS]


def sounds_in(t: float, d: float, clear):
    """Placements whose clear window a note from beat t, d beats long, overlaps."""
    return [p for a, b, p in clear if t < b - EPS and t + d > a + EPS]


# =============================================================================================== parts
def p_kick():
    return [(ONE_SHOT, beat(bar, 4 * q), 0.25, 100) for bar in range(1, TOTAL_BARS + 1) if has_kick(bar)
            for q in range(4)]


def p_clap():
    out = []
    for s in SECS:
        for bar in range(s.first, s.last + 1):
            if mode(s.name, "CLAP", bar) and has_kick(bar):
                out += [(ONE_SHOT, beat(bar, 4), 0.25, 100), (ONE_SHOT, beat(bar, 12), 0.25, 100)]
    return out


def p_hat_off():
    v = {"on": 100, "low": 72, "soft": 76}
    out = []
    for s in SECS:
        for bar in range(s.first, s.last + 1):
            m = mode(s.name, "HAT OFF", bar)
            if m and bar not in SILENT_BARS:
                out += [(ONE_SHOT, beat(bar, st), 0.25, v[m]) for st in (2, 6, 10, 14)]
    return out


def p_hat_16():
    out = []
    lo, hi = HAT16_REST_LAST
    for s in SECS:
        bars = [b for b in range(s.first, s.last + 1) if mode(s.name, "HAT 16", b) and b not in SILENT_BARS]
        rise = [b for b in bars if mode(s.name, "HAT 16", b) == "rise"]
        for bar in bars:
            k = 1.0
            if bar in rise:                      # builds: from 60 % up to full over the rising bars
                k = 0.6 + 0.4 * (rise.index(bar) + 1) / len(rise)
            last = (bar - s.first) % 8 == 7      # v03: last bar of an 8-bar phrase, rest on steps 12-15
            out += [(ONE_SHOT, beat(bar, st), 0.2, vel(HAT16_VEL[st] * k)) for st in range(16)
                    if not (last and lo <= st <= hi)]
    return out


def p_ride():
    out = []
    for s in SECS:
        for bar in range(s.first, s.last + 1):
            if mode(s.name, "RIDE", bar):
                out += [(ONE_SHOT, beat(bar, st), 0.25, 100 if st % 4 == 2 else 70) for st in range(0, 16, 2)]
    return out


def p_crash():
    return ([(ONE_SHOT, beat(b), 2.0, 110) for b in IMPACT_BARS]
            + [(ONE_SHOT, beat(b), 2.0, 88) for b in CRASH_EXTRA])


def p_impact(pl=None):
    clear = vox_clear(pl)                        # v03: only IMPACT_ONLY (v02: every IMPACT_BARS bar)
    return [(ONE_SHOT, beat(b), 4.0, 110) for b in IMPACT_ONLY if not sounds_in(beat(b), 4.0, clear)]


def p_roll(pl=None):
    clear = vox_clear(pl)                        # v03: no note starts inside a clear window
    out = []
    for bar in FILL_BARS:                        # short fill on beat 4 of a kick-out bar
        out += [(ONE_SHOT, beat(bar, st), 0.2, v) for st, v in FILL if not starts_in(beat(bar, st), clear)]
    lo, hi, ex, acc = ROLL_VEL
    for stages in ROLLS.values():                # velocity lo -> hi over the whole roll
        t0, t1 = beat(stages[0][0]), beat(stages[-1][1] + 1)
        for a, b, per_beat in stages:
            n = (b - a + 1) * 4 * per_beat
            for i in range(n):
                t = beat(a) + i / per_beat
                if starts_in(t, clear):
                    continue
                v = lo + (hi - lo) * ((t - t0) / (t1 - t0)) ** ex
                if i % per_beat == 0:
                    v += acc                     # the note on the beat a little harder
                out.append((ONE_SHOT, t, min(0.2, 0.8 / per_beat), vel(min(v, hi))))
    return out


def p_riser(pl=None):
    clear = vox_clear(pl)                        # v03: a riser never sounds inside a clear window
    return [(ONE_SHOT, beat(bar) - n, float(n), 100) for bar, n in RISERS if not sounds_in(beat(bar) - n, n, clear)]


def p_noise(pl=None):
    clear = vox_clear(pl)                        # v03: nor does a noise sweep
    return [(ONE_SHOT, beat(bar) - n, float(n), 100) for bar, n in NOISE_SWEEPS.items()
            if not sounds_in(beat(bar) - n, n, clear)]


def p_perc():
    """v03: the gallop, the 16th after each kick (PERC_PATTERNS), only in bars with a kick, as the clap."""
    figure = {"on": "gallop"}                    # ARR mode -> PERC_PATTERNS entry
    out = []
    for s in SECS:
        for bar in range(s.first, s.last + 1):
            m = mode(s.name, "PERC", bar)
            if not m or not has_kick(bar):
                continue
            a, b = PERC_PATTERNS[figure.get(m, m)]
            out += [(ONE_SHOT, beat(bar, st), 0.25, v) for st, v in (b if (bar - s.first) % 2 else a)]
    return out


def bass_notes(octave_up: bool):
    out = []
    for s in SECS:
        for bar in range(s.first, s.last + 1):
            if not has_bass(bar) or (octave_up and not mode(s.name, "BASS OCT", bar)):
                continue
            for q in range(4):
                root = midi(CHORDS[chord_of(bar, q // 2)]["bass"]) + (12 if octave_up else 0)
                out += [(root, beat(bar, 4 * q + 2), 0.23, 100), (root, beat(bar, 4 * q + 3), 0.23, 92)]
    return out


def p_bass_off():
    return bass_notes(False)


def p_bass_oct():
    return bass_notes(True)


def p_acid(pl=None):
    clear = vox_clear(pl)                        # v03: a gated mode (ACID_GATED) never sounds inside a clear window
    out = []
    for s in SECS:
        for bar in range(s.first, s.last + 1):
            m = mode(s.name, "ACID", bar)
            if not m or not has_bass(bar):
                continue
            pat = ACID_PATTERNS[ACID_GATED.get(m, m)][(bar - s.first) % 2]
            for st, octv, *flag in pat:
                root = midi(CHORDS[chord_of(bar, st // 8)]["bass"])
                f = flag[0] if flag else ""
                note = (root + (12 if octv == "H" else 0), beat(bar, st), 0.375 if f == "s" else 0.15,
                        127 if f == "a" else 96)
                if m in ACID_GATED and sounds_in(note[1], note[2], clear):
                    continue
                out.append(note)
    return out


def lead_theme(s: Sec, scale: float, double: bool):
    out = []
    for bar in range(s.first, s.last + 1):
        for st, name, length, *flag in CHORUS_MELODY[(bar - s.first) % 8]:
            p = midi(name) + LEAD_OCTAVE
            v = (78 if flag else 104) * scale
            d = length * 0.25 - 0.02
            out.append((p, beat(bar, st), d, vel(v)))
            if double:
                out.append((p + 12, beat(bar, st), d, vel(v * 0.8)))
    return out


def lead_riff(s: Sec, letters: str, masks):
    out = []
    n = s.last - s.first + 1
    lo, hi = LEAD_RISE.get(s.name, (1.0, 1.0))
    hoover = HOOVER_BARS.get(s.name, "." * n)
    for i, bar in enumerate(range(s.first, s.last + 1)):
        tok = letters[i]
        if tok == "." or hoover[i] == "H":
            continue
        k = lo + (hi - lo) * i / max(1, n - 2)
        for st, name, length in RIFF[i % 4]:
            if st >= 8 and (tok == "t" or hoover[i] == "h"):
                continue
            t = beat(bar, st)
            if masked(t, masks):
                continue
            v = (116 if length == 3 else 104) * k * (0.8 if tok == "t" else 1.0)
            out.append((midi(name) + (12 if tok == "U" else 0), t, length * 0.25 - 0.04, vel(v)))
    return out


def p_lead(pl=None):
    masks = vox_masks(pl if pl is not None else placements())
    out = []
    for s in SECS:
        if s.name in LEAD_THEME:
            out += lead_theme(s, *LEAD_THEME[s.name])
        if s.name in LEAD_RIFF:
            out += lead_riff(s, LEAD_RIFF[s.name], masks)
    return out


def p_hoover(pl=None):
    masks = vox_masks(pl if pl is not None else placements())
    out = []
    for name, letters in HOOVER_PLAY.items():    # v03: HOOVER_PLAY (v02: HOOVER_BARS, which the riff still reads)
        s = SEC[name]
        for i, bar in enumerate(range(s.first, s.last + 1)):
            if letters[i] == ".":
                continue
            for st, idx in HOOVER_MOTIF:
                notes = CHORDS[chord_of(bar, st // 8)]["hoover"]    # per half bar: grid C changes chord there
                if notes is None or (letters[i] == "h" and st < 8) or masked(beat(bar, st), masks):
                    continue
                out.append((midi(notes[idx]), beat(bar, st), 0.45, 112 if idx == 2 else 100))
    return out


def stab_notes(track: str):
    out = []
    for s in SECS:
        for bar in range(s.first, s.last + 1):
            m = mode(s.name, "STAB", bar)
            if not m or bar in SILENT_BARS:
                continue
            a, b, v = STAB_PATTERNS[m]
            for st in (b if (bar - s.first) % 2 else a):
                trk, root = CHORDS[chord_of(bar, st // 8)]["stab"]
                if trk == track:
                    out.append((midi(root), beat(bar, st), 0.22, v + (12 if st in (13, 15) else 0)))
    return out


def p_stab_minor():
    return stab_notes("STAB m")


def p_stab_major():
    return stab_notes("STAB M")


def arp_ladder(chord: str):
    """The six lowest chord tones from ARP_FLOOR up."""
    pcs = {pc(n) for n in CHORDS[chord]["tones"]}
    return [p for p in range(midi(ARP_FLOOR), midi(ARP_FLOOR) + 36) if p % 12 in pcs][:6]


def p_arp():
    scale = {"on": 1.0, "soft": 0.72, "teaser": 0.76}
    out = []
    for s in SECS:
        for bar in range(s.first, s.last + 1):
            m = mode(s.name, "ARP", bar)
            if not m or bar in SILENT_BARS:
                continue
            for half in (0, 1):
                ladder = arp_ladder(chord_of(bar, half))
                for i, idx in enumerate(ARP_DOWN if half else ARP_UP):
                    out.append((ladder[idx], beat(bar, half * 8 + i), 0.2, vel(ARP_VEL[i % 4] * scale[m])))
    return out


def p_pad():
    v = {"full": 84, "soft": 62}
    out = []
    for s in SECS:
        for bar in range(s.first, s.last + 1):
            m = mode(s.name, "PAD", bar)
            if not m or bar in SILENT_BARS:
                continue
            halves = [(0, 4.0)] if chord_of(bar, 0) == chord_of(bar, 1) else [(0, 2.0), (1, 2.0)]
            for half, length in halves:
                out += [(midi(n), beat(bar, half * 8), length, v[m]) for n in CHORDS[chord_of(bar, half)]["pad"]]
    return out


GENERATORS = {
    "KICK": p_kick, "CLAP": p_clap, "HAT OFF": p_hat_off, "HAT 16": p_hat_16, "RIDE": p_ride, "CRASH": p_crash,
    "ROLL": p_roll, "PERC": p_perc, "BASS OFF": p_bass_off, "BASS OCT": p_bass_oct, "ACID": p_acid, "LEAD": p_lead,
    "STAB m": p_stab_minor, "STAB M": p_stab_major, "HOOVER": p_hoover, "ARP": p_arp, "PAD": p_pad,
    "RISER": p_riser, "IMPACT": p_impact, "NOISE": p_noise,
}


def generate(key_shift: int = KEY_SHIFT):
    """{track: sorted notes}; every tonal track transposed by key_shift."""
    parts = {}
    for name in MIDI_TRACKS:
        notes = GENERATORS[name]()
        if name in TONAL_TRACKS and key_shift:
            notes = [(p + key_shift, t, d, v) for p, t, d, v in notes]
        parts[name] = sorted(notes, key=lambda n: (n[1], n[0]))
    return parts


# =============================================================================================== clips
def clips_of(track: str, notes):
    """One clip per section that has notes, as long as the section, named '<SECTION> <TRACK>'. A note that
    would run past the end of its section is cut there."""
    als, clips = tool("als"), []
    for s in SECS:
        a, b = beat(s.first), beat(s.last + 1)
        inside = [(p, t - a, min(d, b - t), v) for p, t, d, v in notes if a - EPS <= t < b - EPS]
        if inside:
            clips.append(als.Clip(start=a, length=b - a, name=f"{s.name} {track}", notes=inside))
    return clips


def build_tracks(parts):
    als = tool("als")
    return [als.Track(name=name, color=colour, kind=kind, clips=clips_of(name, parts[name]) if kind == "midi" else [])
            for group, name, kind, tonal, colour in TRACKS]


def locators():
    return [(beat(s.first), s.name) for s in SECS]


LENGTH_BEATS = (TOTAL_BARS + TAIL_BARS) * 4.0


def write_als(path, parts):
    """The set, built by tools/als.py; gzip without a time stamp, so that the same score gives the same file."""
    als = tool("als")
    xml = als.build_set_xml(tempo=TEMPO, tracks=build_tracks(parts),
                            returns=[als.ReturnTrack(n, c) for n, c in RETURNS], locators=locators(),
                            length_beats=LENGTH_BEATS, creator="aplanos rave/song.py (tools/als.py)")
    ET.fromstring(xml)
    with open(path, "wb") as f, gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as z:
        z.write(xml.encode("utf-8"))


# =============================================================================================== review
def section_counts(parts, pl):
    """{section: {track: notes, or placements for an audio track}} (only tracks that play)."""
    table = {}
    for s in SECS:
        a, b = beat(s.first), beat(s.last + 1)
        row = {}
        for name in TRACK_NAMES:
            if name in parts:
                n = sum(1 for x in parts[name] if a - EPS <= x[1] < b - EPS)
            else:
                n = sum(1 for p in pl if p["track"] == name and p["section"] == s.name)
            if n:
                row[name] = n
        table[s.name] = row
    return table


def mid_parts_at(parts, pl, a: float, b: float):
    """Mid-range parts sounding between beats a and b (a note or a phrase overlaps the span)."""
    on = set()
    for part in MID_PARTS:
        if part == "VOX":
            hit = any(p["nominal_start_beat"] < b - EPS and p["nominal_end_beat"] > a + EPS for p in pl)
        else:
            names = ["STAB m", "STAB M"] if part == "STAB" else [part]
            hit = any(t < b - EPS and t + d > a + EPS for n in names for _, t, d, _ in parts[n])
        if hit:
            on.add(part)
    return on


def review(parts, pl):
    """Per section: tracks playing, hat notes per bar, and the mid-range parts that sound together, counted
    in every 8th of the section (average and maximum)."""
    rows = []
    counts = section_counts(parts, pl)
    for s in SECS:
        n = s.last - s.first + 1
        a, b = beat(s.first), beat(s.last + 1)
        hats = sum(1 for name in ("HAT OFF", "HAT 16", "RIDE") for x in parts[name] if a - EPS <= x[1] < b - EPS)
        per_8th = [mid_parts_at(parts, pl, a + 0.5 * i, a + 0.5 * i + 0.5) for i in range(8 * n)]
        halves = [per_8th[: 4 * n], per_8th[4 * n:]]
        seen = sorted(set().union(*per_8th), key=MID_PARTS.index)
        rows.append(dict(section=s.name, bars=f"{s.first}-{s.last}", tracks=len(counts[s.name]),
                         kick=sum(1 for bar in range(s.first, s.last + 1) if has_kick(bar)),
                         bass=sum(1 for bar in range(s.first, s.last + 1) if has_bass(bar)),
                         hats_per_bar=round(hats / n, 1),
                         mid_avg=round(sum(len(x) for x in per_8th) / len(per_8th), 1),
                         mid_avg_halves=[round(sum(len(x) for x in h) / len(h), 1) for h in halves],
                         mid_max=max(len(x) for x in per_8th), mid_parts=seen,
                         pad="PAD" in counts[s.name]))
    return rows


# =============================================================================================== checks
SPEC_TRACK_ORDER = [
    "KICK", "CLAP", "HAT OFF", "HAT 16", "RIDE", "CRASH", "ROLL", "PERC", "BASS OFF", "BASS OCT", "ACID", "LEAD",
    "STAB m", "STAB M", "HOOVER", "ARP", "PAD", "RISER", "IMPACT", "NOISE", "VOX REFRAIN", "VOX HOOK A",
    "VOX HOOK B", "VOX FX"]
SPEC_RETURNS = ["HALL", "DELAY", "PLATE"]


def melody_fit(bars, grid: str, label: str, transpose: int = 0):
    """Every note of a melody table is a chord tone or a listed tension of the chord in force; any other
    scale note may only last an 8th at most and must reach a chord tone a step away within the next two
    notes (passing note, appoggiatura or enclosure such as Gb Eb F on Db)."""
    bad = []
    flat = [(i * 16 + st, midi(name) + transpose, length) for i, bar in enumerate(bars)
            for st, name, length, *_ in bar]
    for j, (st, p, length) in enumerate(flat):
        cell = GRIDS[grid][(st // 16) % len(GRIDS[grid])]
        chord = cell[(st % 16) // 8 if len(cell) > 1 else 0]
        end_chord = cell[((st + length - 1) % 16) // 8 if len(cell) > 1 else 0]
        c = CHORDS[chord]
        where = f"{label} bar {st // 16 + 1} step {st % 16} {note_name(p)} on {chord}"
        if (st % 16) + length > 16 or chord != end_chord:
            bad.append(f"{where}: runs into the next chord")
        if p % 12 not in {pc(n) for n in SCALE + SCALE_EXTRA.get(chord, ())}:
            bad.append(f"{where}: outside the scale")
        elif p % 12 not in {pc(n) for n in c["tones"] + c["tensions"]}:
            ok = False
            for nst, np_, _ in flat[j + 1: j + 3]:
                ncell = GRIDS[grid][(nst // 16) % len(GRIDS[grid])]
                nchord = ncell[(nst % 16) // 8 if len(ncell) > 1 else 0]
                if length <= 2 and abs(np_ - p) <= 2 and np_ % 12 in {pc(n) for n in CHORDS[nchord]["tones"]}:
                    ok = True
            if not ok:
                bad.append(f"{where}: does not fit the chord")
    return bad


def self_checks(parts, pl, key_shift: int):
    """Checks on the score itself. Returns the list of problems (empty = pass)."""
    bad = []

    # 1. sections: contiguous, 217 bars; ARR and the pattern tables only name real sections and tracks
    if SECS[0].first != 1 or SECS[-1].last != TOTAL_BARS or TOTAL_BARS != 217:
        bad.append("sections do not run from bar 1 to bar 217")
    for x, y in zip(SECS, SECS[1:]):
        if y.first != x.last + 1:
            bad.append(f"gap or overlap between {x.name} and {y.name}")
    if TRACK_NAMES != SPEC_TRACK_ORDER or [r[0] for r in RETURNS] != SPEC_RETURNS:
        bad.append("track list differs from SPEC section 4")
    for table in (ARR, LEAD_THEME, LEAD_RIFF, HOOVER_BARS, HOOVER_PLAY, VOCALS_SPEC, VOCALS_EXTRA, ROLLS):
        bad += [f"unknown section {k!r} in a table" for k in table if k not in SEC]
    for name, row in ARR.items():
        bad += [f"ARR[{name}]: unknown part {k!r}" for k in row if k != "STAB" and k not in MIDI_TRACKS]
    for table, grids in ((LEAD_RIFF, "R"), (HOOVER_BARS, "RC"), (HOOVER_PLAY, "RC")):   # the hoover: chord per half bar
        for name, letters in table.items():
            s = SEC[name]
            if len(letters) != s.last - s.first + 1 or s.grid not in grids:
                bad.append(f"{name}: one letter per bar on a grid {' or '.join(grids)} section expected")
    bad += [f"{name}: the theme needs grid C and a multiple of 8 bars" for name in LEAD_THEME
            if SEC[name].grid != "C" or (SEC[name].last - SEC[name].first + 1) % 8]
    bad += automation_problems(pl)

    # 2. clips: names, one per section and track, no note past the end of its section
    for name in MIDI_TRACKS:
        clips = clips_of(name, parts[name])
        if sum(len(c.notes) for c in clips) != len(parts[name]):
            bad.append(f"{name}: notes outside every section")
        for c in clips:
            s = next(x for x in SECS if abs(beat(x.first) - c.start) < EPS)
            if c.name != f"{s.name} {name}" or abs(c.length - (beat(s.last + 1) - beat(s.first))) > EPS:
                bad.append(f"clip {c.name!r}: wrong name or length")
            bad += [f"{c.name}: note at {t} crosses the section end" for p, t, d, v in c.notes
                    if t < -EPS or d <= 0 or t + d > c.length + EPS]
        last = {}
        for p, t, d, v in parts[name]:                   # sorted by time
            if p in last and t < last[p] - EPS:
                bad.append(f"{name}: two overlapping notes of pitch {p} at beat {t}")
            last[p] = t + d
            if not 1 <= v <= 127:
                bad.append(f"{name}: velocity {v} at beat {t}")

    # 3. kick: absent in the kick-out bars and the no-kick ranges, on every beat elsewhere
    kick_t = {round(t, 4) for _, t, _, _ in parts["KICK"]}
    for bar in range(1, TOTAL_BARS + 1):
        beats = {round(beat(bar, 4 * q), 4) for q in range(4)}
        want = bar not in KICK_OUT_BARS and not in_ranges(bar, NO_KICK)
        if (want and not beats <= kick_t) or (not want and any(int(t // 4) + 1 == bar for t in kick_t)):
            bad.append(f"KICK: bar {bar} {'misses beats' if want else 'must be empty'}")
    if any(t % 1 for t in kick_t):
        bad.append("KICK: a kick off the beat")

    # 4. bass: 16ths 3 and 4 of every beat, chord root, silent in NO_BASS; never starts with the kick
    for name, up in (("BASS OFF", 0), ("BASS OCT", 12)):
        for p, t, d, v in parts[name]:
            bar = int(t // 4) + 1
            if in_ranges(bar, NO_BASS):
                bad.append(f"{name}: note in bar {bar} (NO_BASS)")
            if round(t % 1, 4) not in (0.5, 0.75):
                bad.append(f"{name}: note at beat {t} is not on the 3rd or 4th 16th")
            if p != midi(CHORDS[chord_at(t)]["bass"]) + up + key_shift:
                bad.append(f"{name}: {note_name(p)} at beat {t} is not the root of {chord_at(t)}")
    want = sum(8 for bar in range(1, TOTAL_BARS + 1) if has_bass(bar))
    if len(parts["BASS OFF"]) != want:
        bad.append(f"BASS OFF: {len(parts['BASS OFF'])} notes, {want} expected")
    for name in ("BASS OFF", "BASS OCT", "ACID", "PERC"):
        clash = sorted(kick_t & {round(t, 4) for _, t, _, _ in parts[name]})
        if clash:
            bad.append(f"{name}: starts together with the kick at beats {clash[:4]}")
    bass_t = {round(t, 4) for name in ("BASS OFF", "BASS OCT") for _, t, _, _ in parts[name]}
    clash = sorted(bass_t & {round(t, 4) for _, t, _, _ in parts["PERC"]})
    if clash:                                    # v03: the gallop sits between the kick and the bass
        bad.append(f"PERC: starts together with the bass at beats {clash[:4]}")
    lone = sorted({int(t // 4) + 1 for _, t, _, _ in parts["PERC"] if not has_kick(int(t // 4) + 1)})
    if lone:                                     # the gallop answers the kick: never in a kick-out or kick-less bar
        bad.append(f"PERC: plays in bars without kick {lone[:6]}")
    floor = midi("Db2") + key_shift
    bad += [f"ACID: {note_name(p)} at beat {t} is below Db2" for p, t, d, v in parts["ACID"] if p < floor]

    # 5. scale: Eb natural minor (+ key shift); D natural only inside a Bb7/D half-bar
    scale = {(pc(n) + key_shift) % 12 for n in SCALE}
    for name in TONAL_TRACKS:
        for p, t, d, v in parts[name]:
            if p % 12 in scale:
                continue
            extra = {(pc(n) + key_shift) % 12 for n in SCALE_EXTRA.get(chord_at(t), ())}
            same = chord_at(t) == chord_at(t + d - 0.01) and int(t // 2 + EPS) == int((t + d - 0.01) // 2 + EPS)
            if p % 12 not in extra or not same:
                bad.append(f"{name}: {note_name(p)} at beat {t} (bar {int(t // 4) + 1}) is outside the scale "
                           f"(chord {chord_at(t)})")
    for name in MIDI_TRACKS:
        if name not in TONAL_TRACKS:
            bad += [f"{name}: note {p} (one-shot tracks use {ONE_SHOT})" for p, *_ in parts[name] if p != ONE_SHOT]
    for name, trk in (("STAB m", "STAB m"), ("STAB M", "STAB M")):
        for p, t, d, v in parts[name]:
            if (trk, p - key_shift) != (CHORDS[chord_at(t)]["stab"][0], midi(CHORDS[chord_at(t)]["stab"][1])):
                bad.append(f"{name}: {note_name(p)} at beat {t} is not the stab of {chord_at(t)}")
    bad += melody_fit(CHORUS_MELODY, "C", "CHORUS_MELODY")
    bad += melody_fit(RIFF, "R", "RIFF")
    lo, hi = min(midi(n) for b in CHORUS_MELODY for _, n, *_ in b), max(midi(n) for b in CHORUS_MELODY for _, n, *_ in b)
    if (lo, hi) != (midi("Eb3"), midi("Cb4")):
        bad.append(f"CHORUS_MELODY spans {note_name(lo)} to {note_name(hi)}, Eb3 to Cb4 expected")
    for hook in (2, 6):                          # lines 3 and 7: Gb repeated, Ab, then F on the next bar line
        seq = [midi(n) for _, n, *_ in CHORUS_MELODY[hook]][2:] + [midi(CHORUS_MELODY[hook + 1][0][1])]
        if seq[:-2] != [54] * (len(seq) - 2) or seq[-2:] != [56, 53] or CHORUS_MELODY[hook + 1][0][0] != 0:
            bad.append(f"CHORUS_MELODY bar {hook + 1}: the hook must be Gb3 repeated, Ab3, then F3 on the bar line")

    # 6. vocals: every SPEC placement present, placement rule, tracks and takes
    have = {(p["track"], p["part"], p["bar"], p["shift_beats"]) for p in pl}
    for name, rows in VOCALS_SPEC.items():
        bad += [f"vocal placement missing: {r}" for r in rows if r not in have]
    if len(have) != len(pl):
        bad.append("the same vocal placement twice")
    for p in pl:
        tag = f"vocal {p['track']} {p['phrase_id']} at bar {p['bar']}"
        s = sec_of_bar(p["bar"])
        if s.name != p["section"] or p["track"] not in AUDIO_TRACKS or not re.fullmatch(r"c[1-6]", p["take"]):
            bad.append(f"{tag}: wrong section, track or take")
        if (p["track"] == RF) != (p["kind"] == "full"):
            bad.append(f"{tag}: whole choruses go to VOX REFRAIN, and only they")
        line = VOX_VARIANTS.get(p["part"], p["part"])     # v03: L3s is line 3 (L3)
        if p["track"] in (HA, HB) and line[:2] != {HA: "L3", HB: "L7"}[p["track"]]:
            bad.append(f"{tag}: wrong hook track")
        if (p["shift_beats"] * 4) % 1:
            bad.append(f"{tag}: shift_beats is not a multiple of a 16th")
        if (p["track"], p["part"], p["bar"]) in BARE_EXCEPTIONS:
            continue
        if s.grid == "R":
            ok = p["grid_bar"] == 3 if p["kind"] in ("b", "L") else p["kind"] == "a" and p["grid_bar"] in (1, 2)
        else:
            ok = (p["bar"] - s.first) % 2 == 0 and p["kind"] in ("L", "full")
            ok = ok and (p["kind"] == "full" or (p["bar"] - s.first) % 8 == {"L3": 2, "L7": 6}[line])
        if not ok:
            bad.append(f"{tag}: breaks the placement rule (grid {s.grid}, grid bar {p['grid_bar']})")
    #    v03: a variant keeps its line's kind (VOX_VARIANTS). L3s's syllables end inside VOX_SPAN "L" and its file
    #    inside VOX_MASK and VOX_CLEAR "L" (L3S_TIMING), so the kind "L" protects it as it protects L3
    bad += [f"VOX_VARIANTS: {v} -> {line} is not a whole line of kind 'L'" for v, line in VOX_VARIANTS.items()
            if phrase_kind(v) != "L" or line not in ("L3", "L7")]
    t = L3S_TIMING
    if not VOX_SPAN["L"][0] <= t["te"] < t["rr_end"] <= VOX_SPAN["L"][1] or \
            max(t["audio_end"], t["file_end"]) > min(VOX_MASK["L"][1], VOX_CLEAR["L"][1]):
        bad.append(f"L3s: its syllables must end inside VOX_SPAN 'L' {VOX_SPAN['L']} and its file inside VOX_MASK and "
                   f"VOX_CLEAR 'L' (L3S_TIMING {t})")

    # 7. lead, hoover and voice alternate on grid R; lead and hoover never together
    riff_secs = [SEC[n] for n in LEAD_RIFF]
    for name in ("LEAD", "HOOVER"):
        for p, t, d, v in parts[name]:
            s = sec_of_bar(int(t // 4) + 1)
            if s.grid != "R":
                continue
            for q in pl:
                if q["nominal_start_beat"] - EPS <= t < q["nominal_end_beat"] - EPS:
                    bad.append(f"{name}: note at bar {int(t // 4) + 1} starts inside {q['phrase_id']} (bar {q['bar']})")
    for p, t, d, v in parts["HOOVER"]:
        if any(t2 < t + d - EPS and t2 + d2 > t + EPS for _, t2, d2, _ in parts["LEAD"]):
            bad.append(f"HOOVER and LEAD overlap at bar {int(t // 4) + 1}")
    for s in SECS:
        got = any(beat(s.first) - EPS <= t < beat(s.last + 1) for _, t, _, _ in parts["LEAD"])
        if got != (s.name in LEAD_THEME or s in riff_secs):
            bad.append(f"LEAD in {s.name}: {'unexpected' if got else 'missing'}")

    # 8. the silent bars hold nothing but the riser and, in bar 145, the noise
    for bar in SILENT_BARS:
        for name in MIDI_TRACKS:
            if name == "RISER" or (name == "NOISE" and bar == 145):
                continue
            if any(t < beat(bar + 1) - EPS and t + d > beat(bar) + EPS for _, t, d, _ in parts[name]):
                bad.append(f"{name}: sounds in the silent bar {bar}")

    # 9. hats, ride, bass and stabs run on through a kick-out bar (the fill of the ROLL sits on top, except
    #    before a full chorus, where the roll keeps quiet for the 2 beats before the pick-up). v03: a fill or roll
    #    stage holds every note of its table that does not start inside a clear window (VOX_CLEAR)
    clear = vox_clear(pl)
    for bar in [b for b in KICK_OUT_BARS if b not in SILENT_BARS]:
        for names in (["HAT OFF"], ["HAT 16"], ["RIDE"], ["BASS OCT"], ["ACID"], ["STAB m", "STAB M"]):
            n0, n1 = (sum(1 for name in names for _, t, _, _ in parts[name] if beat(b) <= t < beat(b + 1))
                      for b in (bar - 1, bar))
            if bool(n0) != bool(n1) and bar not in BASS_REST_BARS:
                bad.append(f"{names[0]}: {'stops' if n0 else 'starts'} in the kick-out bar {bar}")
        want = sum(1 for st, _ in FILL if not starts_in(beat(bar, st), clear)) if bar in FILL_BARS else 0
        if sum(1 for _, t, _, _ in parts["ROLL"] if beat(bar) <= t < beat(bar + 1)) != want:
            bad.append(f"ROLL: the kick-out bar {bar} should hold {want} fill notes")
    for bar in CHORUS_BARS:
        if any(beat(bar) - 2.5 - EPS <= t < beat(bar) for _, t, _, _ in parts["ROLL"]):
            bad.append(f"ROLL: sounds in the 2 beats before the pick-up of the chorus at bar {bar}")
    for (a, b, n) in [x for stages in ROLLS.values() for x in stages]:
        got = sum(1 for _, t, _, _ in parts["ROLL"] if beat(a) <= t < beat(b + 1))
        want = sum(1 for i in range((b - a + 1) * 4 * n) if not starts_in(beat(a) + i / n, clear))
        if got != want:
            bad.append(f"ROLL: bars {a}-{b} hold {got} notes, {want} expected (the notes outside VOX_CLEAR)")
    bad += [f"FILL_BARS: a fill at {b}, inside the DJ window {w[0]}-{w[1]}" for b in FILL_BARS for w in DJ_WINDOWS
            if w[0] <= b <= w[1]]
    #    v03: HAT 16 plays all 16 steps of a bar, except steps HAT16_REST_LAST in the last bar of each 8-bar phrase
    lo, hi = HAT16_REST_LAST
    steps = {}
    for _, t, _, _ in parts["HAT 16"]:
        steps.setdefault(int(t // 4 + EPS) + 1, set()).add(int(round((t % 4) * 4)))
    for bar, got in sorted(steps.items()):
        rest = set(range(lo, hi + 1)) if (bar - sec_of_bar(bar).first) % 8 == 7 else set()
        if got != set(range(16)) - rest:
            bad.append(f"HAT 16: bar {bar} plays steps {sorted(got)}, {sorted(set(range(16)) - rest)} expected")

    # 10. FX: the drop risers, the crash after every kick-out bar and at bar 9, the impact on IMPACT_ONLY (v03; v02:
    #     with the crash)
    riser = {(round(t, 4), d) for _, t, d, _ in parts["RISER"]}
    for bar, n in RISERS:
        if (round(beat(bar) - n, 4), float(n)) not in riser:
            bad.append(f"RISER into bar {bar} missing (inside a clear window?)")
    for name, bars in (("CRASH", [9] + [k + 1 for k in KICK_OUT_BARS]), ("IMPACT", IMPACT_ONLY)):
        starts = {round(t, 4) for _, t, _, _ in parts[name]}
        bad += [f"{name} missing at bar {b}" for b in bars if beat(b) not in starts]
    if len(parts["IMPACT"]) != len(IMPACT_ONLY) or not set(IMPACT_ONLY) <= set(IMPACT_BARS):
        bad.append("IMPACT: only on IMPACT_ONLY, which takes bars of IMPACT_BARS (with a crash)")
    #     v03: the riser notes play the end of the riser file: RISER SMP starts RISER_PLAY_BEATS before its end
    #     (rig_data.py), the length of the longest riser
    play = rig_data().RISER_PLAY_BEATS
    if RISERS and max(n for _, n in RISERS) != play:
        bad.append(f"RISERS: the longest riser lasts {max(n for _, n in RISERS)} beats, rig_data.RISER_PLAY_BEATS is "
                   f"{play}: the start marker of RISER SMP must sit that many beats before the end of the file")

    def near_line(t, d):
        """Placements whose line, or the 2 beats before its first syllable, a note from beat t, d beats long,
        overlaps: [nominal start - 2, nominal end), from VOX_SPAN only (independent of VOX_CLEAR)."""
        return [p for p in pl if t < p["nominal_end_beat"] - EPS and t + d > p["nominal_start_beat"] - 2.0 + EPS]

    for b in CRASH_EXTRA:                        # v03: the extra crashes keep off the words (49, 170 and 186 did not)
        for _, t, d, _ in [n for n in parts["CRASH"] if abs(n[1] - beat(b)) < EPS]:
            bad += [f"CRASH_EXTRA: the crash at bar {b} sounds in {p['phrase_id']} (bar {p['bar']}) or in the 2 beats "
                    f"before it" for p in near_line(t, d)]
    #     v03 review d.1: at most ROLL_MAX_NOTES roll notes, transition FX in at most FX_MAX_BARS bars
    if len(parts["ROLL"]) > ROLL_MAX_NOTES:
        bad.append(f"ROLL: {len(parts['ROLL'])} notes, at most {ROLL_MAX_NOTES} (review d.1: shorter, lower rolls)")
    fx_bars = {bar for name in TRANSITION_FX for _, t, d, _ in parts[name]
               for bar in range(int(t // 4 + EPS) + 1, int((t + d - EPS) // 4 + EPS) + 2)}
    if len(fx_bars) > FX_MAX_BARS:
        bad.append(f"transition FX sound in {len(fx_bars)} bars, at most {FX_MAX_BARS} (review d.1)")

    # 11. v03: the noise before the words is gone. No ROLL note starts, and no NOISE, RISER or IMPACT sounds, inside
    #     a clear window (VOX_CLEAR), nor does the acid of a gated mode (ACID_GATED); every NOISE_SWEEPS entry is
    #     there (the generators drop what would be inside). Then, independent of VOX_CLEAR and of the mode names:
    #     none of them, and no ACID note in the bars of an AUTOMATION ramp (its filter opens there), sounds in a line
    #     or in the 2 beats before it
    def bar_of(t):
        return int(t // 4 + EPS) + 1

    gated = [n for n in parts["ACID"] if mode(sec_of_bar(bar_of(n[1])).name, "ACID", bar_of(n[1])) in ACID_GATED]
    ramped = {bar for track, *_, ramps in AUTOMATION if track == "ACID" for a, b, *_ in ramps    # v03: At bounds too
              for bar in range(int(bar_pos(a)), int(-(-bar_pos(b, True) // 1)))}
    opened = [n for n in parts["ACID"] if bar_of(n[1]) in ramped]
    for name, notes in [(x, parts[x]) for x in TRANSITION_FX] + [("ACID", gated)]:
        for _, t, d, _ in notes:
            hit = starts_in(t, clear) if name == "ROLL" else sounds_in(t, d, clear)
            bad += [f"{name}: note at bar {t / 4 + 1:g} inside the clear window of {p['phrase_id']} (bar {p['bar']})"
                    for p in hit]
    for name, notes in [(x, parts[x]) for x in TRANSITION_FX] + [("ACID", sorted(set(gated) | set(opened)))]:
        for _, t, d, _ in notes:
            bad += [f"{name}: note at bar {t / 4 + 1:g} sounds in {p['phrase_id']} (bar {p['bar']}) or in the 2 beats "
                    f"before it" for p in near_line(t, d)]
    noise = {(round(t, 4), d) for _, t, d, _ in parts["NOISE"]}
    bad += [f"NOISE into bar {bar} missing (inside a clear window?)" for bar, n in NOISE_SWEEPS.items()
            if (round(beat(bar) - n, 4), float(n)) not in noise]

    # 14. v03: the DJ windows (review a.3; checks 12 and 13 are left to the LEAD). DJ_INTRO: drums only, no voice.
    #     DJ_WINDOWS: no synth, no transition FX (so no fill). OUTRO_BARE: kick, bass and crash only
    def sounding(name, a, b):
        lo, hi = beat(a), beat(b + 1)
        return sorted({max(int(t // 4 + EPS) + 1, a) for _, t, d, _ in parts[name] if t < hi - EPS and t + d > lo + EPS})

    a, b = DJ_INTRO
    drums = [t[1] for t in TRACKS if t[0] == "DRUMS"]
    bad += [f"{name}: sounds in the drums-only DJ intro {a}-{b} (bars {sounding(name, a, b)[:4]})"
            for name in MIDI_TRACKS if name not in drums and sounding(name, a, b)]
    bad += [f"vocal {p['phrase_id']} at bar {p['bar']}: inside the drums-only DJ intro {a}-{b}" for p in pl
            if p["nominal_start_beat"] < beat(b + 1) - EPS and p["nominal_end_beat"] > beat(a) + EPS]
    for a, b in DJ_WINDOWS:
        bad += [f"{name}: sounds in the DJ window {a}-{b} (bars {sounding(name, a, b)[:4]})"
                for name in SYNTHS + TRANSITION_FX if sounding(name, a, b)]
    a, b = OUTRO_BARE
    bad += [f"{name}: sounds in {a}-{b}, which hold only kick, bass and crash under the VOX FX lines "
            f"(bars {sounding(name, a, b)[:4]})" for name in MIDI_TRACKS
            if name not in OUTRO_BARE_TRACKS and sounding(name, a, b)]
    return bad


def rig_data():
    """rave/rig_data.py (the sound of the set: devices and their static values), imported when first needed."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    return __import__("rig_data")


def bar_pos(x, end=False):
    """A ramp bound as a position in bars from 1 (from_bar / to_bar of the plan). A whole bar (an int) starts at its
    bar line and, as the end of a ramp, includes that bar; At(bar, beats) is the point `beats` after the bar line of
    `bar`, an exclusive end. Ints stay ints, so the whole-bar lanes are written as before."""
    if isinstance(x, At):
        return x.bar + x.beats / 4.0
    return x + 1 if end else x


def bound_text(x):
    return f"{x.bar}+{x.beats:g} beats" if isinstance(x, At) else str(x)


def throw_rows(pl=None):
    """v03: THROWS as AUTOMATION rows, one mixer lane per (track, return) with a throw on every placement of a listed
    part on that track, in time order."""
    pl = pl if pl is not None else placements()
    rows = []
    for track, ret, hold, level, (w0, w1), parts in THROWS:
        on = sorted((p for p in pl if p["track"] == track and p["part"] in parts),
                    key=lambda p: beat(p["bar"]) + p["shift_beats"])
        rows.append((track, "MIXER", f"send {ret}", "lin", hold,
                     [(At(p["bar"], p["shift_beats"] + w0), At(p["bar"], p["shift_beats"] + w1), level, level)
                      for p in on]))
    return rows


def automation(pl=None):
    """Every lane: the rows of AUTOMATION, then the throws (v03)."""
    return AUTOMATION + throw_rows(pl)


def db_of(text):
    """'-6 dB', '-24.0 dB' or '-inf dB' (a value as Live displays it) -> dB, -inf for '-inf dB'; None for anything else."""
    t = str(text).strip()
    if t == "-inf dB":
        return float("-inf")
    m = re.fullmatch(r"([-+]?\d+(?:\.\d+)?) dB", t)
    return float(m.group(1)) if m else None


def delay_repeat_beats():
    """Beats between two repeats of the DELAY return: the longer of DELAY PINGPONG's L and R times, in 16ths in
    rig_data.py ("3" = 0.75 beat). None when the device or the values are missing."""
    dev = next((d for d in rig_data().RIG.get("DELAY", {}).get("chain", []) if d["name"] == "DELAY PINGPONG"), None)
    try:
        return max(int(dev["params"][k]) for k in ("L 16th", "R 16th")) * 0.25
    except (TypeError, KeyError, ValueError):
        return None


def automation_problems(pl=None):
    """Every lane of automation(), AUTOMATION and the throws. A device lane names a device and parameter of
    rig_data.py's chain for that track and holds its static value outside the ramps. A mixer lane (v03) names a
    track and "volume" or "send <RETURN>", holds the track's mix value in rig_data.py and has every value in dB. The
    ramps of a lane lie in the song, in order, each with a length, without overlap. v03: a throw on a send to the DELAY
    (a ramp above the held level) and its THROW_REPEATS echoes end 2 beats before the next vocal entry on any vocal
    track; a THROWS window on L3s opens in the closure of its t and closes after its last sample (L3S_TIMING)."""
    bad = []
    rig = rig_data().RIG
    pl = pl if pl is not None else placements()
    entries = sorted(p["nominal_start_beat"] for p in pl)
    repeat = delay_repeat_beats()
    for track, device, param, curve, hold, ramps in automation(pl):
        label = f"AUTOMATION {track} / {device} / {param}"
        if device == "MIXER":                            # v03: mixer lanes
            mix = (rig.get(track) or {}).get("mix") or {}
            ret = param[5:] if param.startswith("send ") else None
            if track not in TRACK_NAMES or not mix or not (param == "volume" or ret in (mix.get("sends") or {})):
                bad.append(f"{label}: no such track, fader or send in rig_data.py")
            elif param == "volume" and mix.get("vol") is None:
                bad.append(f"{label}: rig_data.py gives this fader no fixed value to hold (rig.py derives it)")
            else:
                want = mix["vol"] if param == "volume" else mix["sends"][ret]
                if db_of(hold) != (float("-inf") if want is None else float(want)):
                    bad.append(f"{label}: holds {hold}, rig_data.py's mix sets {want} dB")
            if any(db_of(v) is None for v in [hold] + [v for *_, v0, v1 in ramps for v in (v0, v1)]):
                bad.append(f"{label}: a value is not in dB as Live displays it ('-6 dB', '-inf dB')")
        else:
            dev = next((d for d in rig.get(track, {}).get("chain", []) if d["name"] == device), None)
            key = next((k for k in (dev or {}).get("params", {}) if param in k.split("|")), None)
            if track not in MIDI_TRACKS or dev is None or key is None:
                bad.append(f"{label}: no such track, device or parameter in rig_data.py")
            elif dev["params"][key] != hold:
                bad.append(f"{label}: holds {hold}, rig_data.py sets {dev['params'][key]}")
        if curve not in ("lin", "log"):
            bad.append(f"{label}: curve {curve!r}")
        spans = [(bar_pos(a), bar_pos(b, True)) for a, b, *_ in ramps]
        ends = [1] + [x for s in spans for x in s] + [TOTAL_BARS + 1]
        if any(y < x for x, y in zip(ends, ends[1:])) or any(b <= a for a, b in spans):
            bad.append(f"{label}: ramps out of order, overlapping, empty or outside bars 1-{TOTAL_BARS}")
        if (track, param) == ("ACID", "LP Freq"):        # v03: the cap of the build ramps
            vals = [hz_of(v) for *_, v0, v1 in ramps for v in (v0, v1)]
            if None in vals or max(vals, default=0) > hz_of(ACID_LP_MAX):
                bad.append(f"{label}: a ramp value is not a frequency or goes above {ACID_LP_MAX}")
        if device == "MIXER" and param == "send DELAY":  # v03: a throw's echoes keep off the next vocal entry
            for (a, b, v0, v1), (x0, x1) in zip(ramps, spans):
                vals = [db_of(v) for v in (v0, v1, hold)]
                if None in vals or max(vals[:2]) <= vals[2]:
                    continue                             # not a throw (or not in dB: reported above)
                if repeat is None:
                    bad.append(f"{label}: no delay time for DELAY PINGPONG in rig_data.py (L 16th, R 16th)")
                    break
                t0, echo = (x0 - 1) * 4.0, (x1 - 1) * 4.0 + THROW_REPEATS * repeat
                nxt = next((e for e in entries if e >= t0 - EPS), None)
                if nxt is not None and echo > nxt - 2.0 + EPS:
                    bad.append(f"{label}: the throw at {bound_text(a)} echoes until beat {echo:g}, into the 2 beats "
                               f"before the vocal entry at beat {nxt:g}")
    t = L3S_TIMING
    for track, ret, hold, level, (w0, w1), parts in THROWS:
        label = f"THROWS {track} / send {ret}"
        if db_of(level) is None or db_of(hold) is None or db_of(level) <= db_of(hold):
            bad.append(f"{label}: a throw ({level}) must raise the send above its held level ({hold})")
        if "L3s" in parts and not (t["split"] - 0.1 <= w0 <= t["te"] - 0.05 and w1 >= t["audio_end"]):
            bad.append(f"{label}: the window {w0}-{w1} must open in the closure of the t of L3s (from 0.1 beat before "
                       f"its split {t['split']} to 0.05 beat before 'te' {t['te']}) and close after its last sample "
                       f"{t['audio_end']} (L3S_TIMING)")
    return bad


def hz_of(text):
    """'600 Hz' or '2.5 kHz' (a value as Live displays it) -> Hz; None for anything else."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?) (k?)Hz", str(text))
    return float(m.group(1)) * (1000 if m.group(2) else 1) if m else None


def als_checks(path):
    """The written set: gzip XML, the 24 tracks of SPEC in order with exact names, 3 returns, tempo 155, one
    locator per section, clips named '<SECTION> <TRACK>' with every note inside. Returns problems."""
    bad = []
    try:
        root = ET.fromstring(gzip.open(path).read())
    except Exception as e:  # noqa: BLE001
        return [f"{path}: not a gzip XML set ({e})"]
    ls = root.find("LiveSet")
    tracks = list(ls.find("Tracks"))
    players = [t for t in tracks if t.tag in ("MidiTrack", "AudioTrack")]
    names = [t.find("Name/EffectiveName").get("Value") for t in players]
    if names != SPEC_TRACK_ORDER:
        bad.append(f"set: tracks {names}")
    kinds = ["midi" if t.tag == "MidiTrack" else "audio" for t in players]
    if kinds != [t[2] for t in TRACKS]:
        bad.append("set: track kinds differ from SPEC")
    rets = [t.find("Name/EffectiveName").get("Value") for t in tracks if t.tag == "ReturnTrack"]
    if rets != SPEC_RETURNS or len(tracks) != len(SPEC_TRACK_ORDER) + 3:
        bad.append(f"set: returns {rets}, {len(tracks)} tracks in all")
    tempo = float(ls.find("MainTrack/DeviceChain/Mixer/Tempo/Manual").get("Value"))
    if tempo != 155.0:
        bad.append(f"set: tempo {tempo}")
    locs = [(float(x.find("Time").get("Value")), x.find("Name").get("Value")) for x in ls.findall("Locators/Locators/Locator")]
    if locs != [(beat(s.first), s.name) for s in SECS]:
        bad.append("set: locators differ from the sections")
    for t in players:
        name = t.find("Name/EffectiveName").get("Value")
        clips = list(t.iter("MidiClip"))
        if t.tag == "AudioTrack" and (clips or list(t.iter("AudioClip"))):
            bad.append(f"set: audio track {name} is not empty")
        for c in clips:
            start, end = float(c.find("CurrentStart").get("Value")), float(c.find("CurrentEnd").get("Value"))
            s = next((x for x in SECS if beat(x.first) == start and beat(x.last + 1) == end), None)
            if s is None or c.find("Name").get("Value") != f"{s.name} {name}":
                bad.append(f"set: clip {c.find('Name').get('Value')!r} on {name} at beat {start}")
            for ev in c.iter("MidiNoteEvent"):
                if float(ev.get("Time")) + float(ev.get("Duration")) > end - start + EPS:
                    bad.append(f"set: a note of {c.find('Name').get('Value')} crosses the section end")
    if not tool("check_set").check(str(path), expect_tracks=len(SPEC_TRACK_ORDER) + 3, expect_locators=len(SECS), verbose=False):
        bad.append("set: tools/check_set.py gates fail")
    return bad


# =============================================================================================== outputs
def song_json(parts, pl, key_shift: int):
    counts = section_counts(parts, pl)
    arrangement = {}
    for s in SECS:
        row = dict(ARR[s.name])
        if s.name in LEAD_THEME:
            row["LEAD"] = "theme+octave" if LEAD_THEME[s.name][1] else ("theme soft" if LEAD_THEME[s.name][0] < 1 else "theme")
        if s.name in LEAD_RIFF:
            row["LEAD"] = "riff " + LEAD_RIFF[s.name]
        if s.name in HOOVER_PLAY:                # v03: what the hoover plays (v02: HOOVER_BARS)
            row["HOOVER"] = HOOVER_PLAY[s.name]
        if s.name in ROLLS:
            row["ROLL"] = [[a, b, f"{n} per beat"] for a, b, n in ROLLS[s.name]]
        arrangement[s.name] = row
    return {
        "title": TITLE, "tempo": TEMPO, "time_signature": "4/4", "key": KEY, "key_shift": key_shift,
        "total_bars": TOTAL_BARS, "tail_bars": TAIL_BARS, "length_beats": LENGTH_BEATS,
        "duration_s": round(TOTAL_BARS * 4 * 60 / TEMPO, 2),
        "conventions": "bar n starts at beat (n-1)*4; a step is a 16th; note names scientific (C4 = 60, Eb2 = 39); "
                       "one-shot tracks use note 60; clips are named '<SECTION> <TRACK>' and last the whole section",
        "sections": [dict(name=s.name, first_bar=s.first, last_bar=s.last, bars=s.last - s.first + 1, grid=s.grid,
                          start_beat=beat(s.first), end_beat=beat(s.last + 1)) for s in SECS],
        "grids": {k: [[shift_symbol(c, key_shift) for c in bar] for bar in g] for k, g in GRIDS.items()},
        "chords": [dict(bar=bar, half=h + 1, beat=beat(bar, 8 * h), chord=shift_symbol(chord_of(bar, h), key_shift),
                        bass_midi=midi(CHORDS[chord_of(bar, h)]["bass"]) + key_shift, section=sec_of_bar(bar).name)
                   for bar in range(1, TOTAL_BARS + 1) for h in (0, 1)],
        "kick_out_bars": KICK_OUT_BARS, "no_kick": NO_KICK, "no_bass": NO_BASS,
        "bass_rest_bars": BASS_REST_BARS, "silent_bars": SILENT_BARS,
        "impact_bars": IMPACT_BARS, "crash_extra_bars": CRASH_EXTRA, "impact_only_bars": IMPACT_ONLY,
        "risers": [dict(target_bar=b, start_beat=beat(b) - n, beats=n) for b, n in RISERS],
        "noise_sweeps": [dict(target_bar=b, start_beat=beat(b) - n, beats=n) for b, n in NOISE_SWEEPS.items()],
        "fill_bars": FILL_BARS,
        "vox_clear": {k: list(v) for k, v in VOX_CLEAR.items()},
        "tracks": [dict(index=i, name=name, group=group, kind=kind, tonal=tonal)
                   for i, (group, name, kind, tonal, _) in enumerate(TRACKS)],
        "returns": [r[0] for r in RETURNS],
        "takes": {k: list(v) if isinstance(v, tuple) else v for k, v in TAKES.items()},
        "vocal_position": "clip position in beats = (bar-1)*4 + shift_beats + offset_beats (offset_beats: vox_manifest.json)",
        "vocals": [{k: p[k] for k in ("track", "phrase_id", "take", "part", "bar", "shift_beats", "section", "grid",
                                      "grid_bar", "nominal_start_beat", "nominal_end_beat", "extra")} for p in pl],
        "section_tracks": {name: dict(plays=list(row), notes=row) for name, row in counts.items()},
        "arrangement": arrangement,
        "review": review(parts, pl),
        "chorus_melody": dict(grid="C", pitch="voice; LEAD plays it %d semitones higher" % LEAD_OCTAVE,
                              bars=[[dict(step=st, note=note_name(midi(n) + key_shift), midi=midi(n) + key_shift,
                                          steps=length, pickup=bool(f)) for st, n, length, *f in bar]
                                    for bar in CHORUS_MELODY]),
        "riff": dict(grid="R", pitch="LEAD",
                     bars=[[dict(step=st, note=note_name(midi(n) + key_shift), midi=midi(n) + key_shift, steps=length)
                            for st, n, length in bar] for bar in RIFF]),
    }


def automation_plan(pl=None):
    """automation() in the plan format of resolve_plan.py: one lane per row, segments from bar 1 to bar 220 (to_bar
    exclusive, the end of the set with its tail), the static value held between the ramps, values as Live displays
    them ("400 Hz", "-6 dB"). A whole-bar bound stays an int; an At bound (v03: the throws) is a fractional bar.
    resolve_plan.py turns it into internal values on the Mac, automate.py writes it into a copy."""
    end = TOTAL_BARS + TAIL_BARS + 1

    def segments(hold, ramps):
        segs, at = [], 1
        for a, b, v0, v1 in ramps:
            x0, x1 = bar_pos(a), bar_pos(b, True)
            if x0 > at:
                segs.append({"from_bar": at, "to_bar": x0, "a": hold, "b": hold})
            segs.append({"from_bar": x0, "to_bar": x1, "a": v0, "b": v1})
            at = x1
        segs.append({"from_bar": at, "to_bar": end, "a": hold, "b": hold})
        return segs

    lanes = []
    for track, device, param, curve, hold, ramps in AUTOMATION:
        why = "; ".join(f"{v0} -> {v1} over bars {bound_text(a)}-{bound_text(b)}" for a, b, v0, v1 in ramps)
        lanes.append({"track": track, "device": device, "param": param, "curve": curve,
                      "segments": segments(hold, ramps),
                      "why": f"song.py AUTOMATION (v03 review c.2, e.17): {why}; {hold} elsewhere"})
    for (track, ret, hold, level, (w0, w1), parts), row in zip(THROWS, throw_rows(pl)):    # v03: the throws
        _, device, param, curve, _, ramps = row
        bars = ", ".join(str(a.bar) for a, *_ in ramps)
        lanes.append({"track": track, "device": device, "param": param, "curve": curve,
                      "segments": segments(hold, ramps),
                      "why": f"song.py THROWS (v03, option D for 'sur la Terre'): {level} from {w0:g} to {w1:g} "
                             f"beats after the bar line of each {'/'.join(parts)} placement (bars {bars}); {hold} "
                             f"elsewhere (rig_data.py mix)"})
    return {"lanes": lanes, "static_changes": []}


def print_summary(parts, pl):
    counts = section_counts(parts, pl)
    w = 6
    print("Notes per track and section (audio tracks: vocal placements)")
    print(" " * 12 + "".join(f"{a:>{w}}" for a in ABBREV) + f"{'total':>7}")
    print(" " * 12 + "".join(f"{s.first:>{w}}" for s in SECS))
    for name in TRACK_NAMES:
        row = [counts[s.name].get(name, 0) for s in SECS]
        print(f"{name:<12}" + "".join(f"{(n or '.'):>{w}}" for n in row) + f"{sum(row):>7}")
    print(f"{'tracks':<12}" + "".join(f"{len(counts[s.name]):>{w}}" for s in SECS))
    print()
    print("Arrangement review (mid-range parts: LEAD, HOOVER, STAB, ARP, ACID, VOX; PAD apart)")
    print(f"{'section':<16}{'bars':>8}{'tracks':>7}{'kick':>5}{'bass':>5}{'hats/bar':>9}{'mid avg':>8}{'halves':>10}{'max':>4}  parts")
    for r in review(parts, pl):
        print(f"{r['section']:<16}{r['bars']:>8}{r['tracks']:>7}{r['kick']:>5}{r['bass']:>5}{r['hats_per_bar']:>9}"
              f"{r['mid_avg']:>8}{'{} {}'.format(*r['mid_avg_halves']):>10}{r['mid_max']:>4}  {' '.join(r['mid_parts'])}"
              f"{' +PAD' if r['pad'] else ''}")
    print("  kick / bass = bars with kick / with bass; hats = HAT OFF + HAT 16 + RIDE notes; mid = parts sounding in the")
    print("  same 8th (average over the section, over its first and second half, maximum)")
    print()


def build(out_dir=None, key_shift: int = KEY_SHIFT, check_only: bool = False):
    """Run every self-check, then write rave_base.als, rave_song.json and automation_plan.json into out_dir
    (default ../build). With check_only the summary is printed and the set only goes to a temporary folder. Any
    problem stops the build before a file is replaced (exit status 1)."""
    pl = placements()
    parts = generate(key_shift)
    if check_only:
        print_summary(parts, pl)
    problems = self_checks(parts, pl, key_shift)
    plan = automation_plan(pl)

    out = Path(tempfile.mkdtemp(prefix="rave_song_")) if check_only else Path(out_dir or REPO / "build")
    out.mkdir(parents=True, exist_ok=True)
    set_path, json_path, plan_path = out / "rave_base.als", out / "rave_song.json", out / "automation_plan.json"
    tmp = out / "rave_base.als.tmp"
    if not problems:
        write_als(tmp, parts)
        problems += als_checks(tmp)
    if problems or check_only:
        if tmp.exists():
            tmp.unlink()
        if check_only:
            out.rmdir()
    if problems:
        print(f"FAIL: {len(problems)} problem(s)", file=sys.stderr)
        for p in problems[:60]:
            print("  - " + p, file=sys.stderr)
        sys.exit(1)
    n_notes = sum(len(v) for v in parts.values())
    n_clips = sum(len(clips_of(n, parts[n])) for n in MIDI_TRACKS)
    if check_only:
        print(f"PASS: all self-checks ({TOTAL_BARS} bars, {len(TRACKS)} tracks + {len(RETURNS)} returns, {n_clips} clips, "
              f"{n_notes} notes, {len(pl)} vocal placements, key shift {key_shift:+d})")
        return None
    os.replace(tmp, set_path)
    json_path.write_text(json.dumps(song_json(parts, pl, key_shift), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    plan_path.write_text(json.dumps(plan, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {set_path}  ({n_clips} clips, {n_notes} notes, tempo {TEMPO:g}, {TOTAL_BARS} + {TAIL_BARS} bars)")
    print(f"wrote {json_path}  ({len(pl)} vocal placements)")
    print(f"wrote {plan_path}  ({len(plan['lanes'])} lane(s), displayed values: run resolve_plan.py on the Mac)")
    return set_path, json_path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="print the summary and run the self-checks; write nothing")
    ap.add_argument("--key-shift", type=int, default=KEY_SHIFT, help="semitones (default: KEY_SHIFT)")
    ap.add_argument("--out", default=str(REPO / "build"), help="output folder")
    a = ap.parse_args()
    build(a.out, a.key_shift, a.check)


if __name__ == "__main__":
    main()
