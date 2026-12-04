#!/usr/bin/env python3
"""Les Rois du Monde — aplanos « Rituel Edit » — construction du projet Ableton Live 12.

    python3 build.py                 # set .als + MIDI + pré-écoute MP3 + vérifications
    python3 build.py --no-audio      # sans la pré-écoute (plus rapide)
    python3 build.py --transpose 4   # variante « Re-Pitch » : voix accélérée = sol mineur

Tout le contenu musical est défini ici : sections, carte harmonique, et les notes de chaque
partie. Les accords viennent de l'original (recherche croisée, voir GUIDE.md) :
  refrain | Ebm Abm7 | Db Bb7/D | x4   (2 accords par mesure)
  couplet | Eb | Bb | Bb7/D | Eb | Ab | Eb/G | Fm7 | Bb | x2   (mi bémol MAJEUR)
  pont    | Cb | Gb | Bb/D | Gm | Db | Bbm | Bbsus4 | Bb |
Aucune mélodie ni parole de l'original n'est reproduite : la voix vient de ta propre copie.
"""
from __future__ import annotations

import argparse
import os
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "tools"))

import als  # noqa: E402
import theory as th  # noqa: E402

TITLE = "Les Rois du Monde (aplanos Rituel Edit)"
TEMPO = 145.0
ORIG_TEMPO = 115.2
ORIG_BAR1_S = 0.99   # first downbeat of the 3:26 single (bar 9 = first vocal at 0:17.7)
TOTAL_BARS = 256


def B(bar, step=1):
    """Bar (1-based) and 16th step (1-16) -> beat (quarter notes from 0)."""
    return (bar - 1) * 4 + (step - 1) * 0.25


# ------------------------------------------------------------------ sections
# (id, short name, start bar, bars, locator text)
SECTIONS = [
    ("01", "Intro", 1, 32, "01 Intro - sol rituel (mix-in DJ, drums)"),
    ("02", "Smoke", 33, 32, "02 Smoke - drone Eb + acid + chops"),
    ("03", "Chant I", 65, 16, "03 Chant I - VOX refrain 1 (orig 25-32) x2"),
    ("04", "Procession", 81, 16, "04 Procession - instrumental, pedale Eb"),
    ("05", "Chant II", 97, 16, "05 Chant II - VOX refrain 2 (orig 49-56) x2"),
    ("06", "Fire", 113, 32, "06 Fire - acid hypnotique, sans voix"),
    ("07", "Clairiere", 145, 16, "07 Clairiere - VOX couplet 2 (orig 33-48), Eb MAJEUR"),
    ("08", "Pont Rise", 161, 16, "08 Pont Rise - pont x2, montee"),
    ("09", "Rois", 177, 32, "09 Rois - VOX refrains finaux (orig 65-96)"),
    ("10", "Embers", 209, 16, "10 Embers - VOX couplet 1 (orig 9-24), Eb majeur"),
    ("11", "Outro", 225, 16, "11 Outro - drone Eb (mix-out)"),
    ("12", "Drums", 241, 16, "12 Drums seuls (mix-out DJ)"),
]

# Where the user places the original vocal (warped to 145 BPM, Complex Pro).
# (track, edit start bar, bars, original first bar, original last bar, label)
VOCAL_PLAN = [
    ("VOX FX", 65, 8, 25, 32, "Refrain 1, passe 1 (filtree passe-bande)"),
    ("VOX REF", 73, 8, 25, 32, "Refrain 1, passe 2 (pleine)"),
    ("VOX REF", 97, 8, 49, 56, "Refrain 2, passe 1"),
    ("VOX REF", 105, 8, 49, 56, "Refrain 2, passe 2 (throws)"),
    ("VOX COUP", 145, 16, 33, 48, "Couplet 2 (clairiere, Eb majeur)"),
    ("VOX REF", 177, 32, 65, 96, "Refrains finaux"),
    ("VOX COUP", 209, 16, 9, 24, "Couplet 1 (embers)"),
]

# Region kept on each vocal track, as "bar.beat" (GUIDE 3.4), checked against the melody of the 2009
# recording (pitch tracking of the separated vocal): every section, couplets included, starts with a
# 1-beat pickup; a region stops on beat 4 of its last bar when that beat already carries the next
# section's first word (end of Chant I, both couplets); refrain 2 ends on a Bb held over the following
# bar, so Chant II pass 2 keeps bar 113 up to beat 4 (Bb over the Eb drone of Fire).
VOCAL_REGIONS = {65: ("64.4", "72.4"), 73: ("72.4", "80.4"), 97: ("96.4", "104.4"), 105: ("104.4", "113.4"),
                 145: ("144.4", "160.4"), 177: ("176.4", "209.1"), 209: ("208.4", "224.4")}

# ------------------------------------------------------------------ harmony
REFRAIN = [("Ebm", 2), ("Abm7", 2), ("Db", 2), ("Bb7/D", 2)]                          # 2 bars
COUPLET = [("Eb", 4), ("Bb", 4), ("Bb7/D", 4), ("Eb", 4), ("Ab", 4), ("Eb/G", 4), ("Fm7", 4), ("Bb", 4)]
PONT = [("Cb", 4), ("Gb", 4), ("Bb/D", 4), ("Gm", 4), ("Db", 4), ("Bbm", 4), ("Bbsus4", 4), ("Bb", 4)]
PROC_CYCLE = [("Ebm", 4), ("Ebm", 4), ("Cb/Eb", 4), ("Db/Eb", 4)]
FIRE_CYCLE = [("Ebm", 4), ("Ebm", 4), ("Cb/Eb", 4), ("Cb/Eb", 4)]


def build_harmony():
    """List of segments (start_beat, dur_beats, symbol, kind)."""
    segs = []

    def put(bar, pattern, kind, bars):
        t, end = B(bar), B(bar + bars)
        while t < end - 1e-9:
            for sym, d in pattern:
                if t >= end - 1e-9:
                    break
                segs.append((t, d, sym, kind))
                t += d

    put(17, [("Eb5", 4)], "pedal", 16)
    put(33, [("Ebm", 4)], "drone", 30)
    put(63, REFRAIN, "turn", 2)
    put(65, REFRAIN, "refrain", 16)
    put(81, PROC_CYCLE, "colour", 12)
    put(93, [("Ebm", 4)], "colour", 2)
    put(95, REFRAIN, "turn", 2)
    put(97, REFRAIN, "refrain", 16)
    put(113, [("Ebm", 4)], "drone", 16)
    put(129, FIRE_CYCLE, "colour", 12)
    put(141, [("Ebm", 4)], "colour", 2)
    put(143, REFRAIN, "turn", 2)
    put(145, COUPLET, "couplet", 16)
    put(161, PONT, "pont", 16)
    put(177, REFRAIN, "refrain", 32)
    put(209, COUPLET, "couplet", 16)
    put(225, [("Ebm", 4)], "drone", 16)
    segs.sort()
    return segs


HARMONY = build_harmony()


def chord_at(beat):
    for s, d, sym, kind in HARMONY:
        if s - 1e-9 <= beat < s + d - 1e-9:
            return s, d, sym, kind
    return None


# Pad voicings (Ableton names: 60 = C3). Drone = open fifth, no third.
DRONE_V = [51, 58, 63]
COLOUR_V = {"Ebm": DRONE_V, "Cb/Eb": [51, 59, 63, 66], "Db/Eb": [51, 61, 65, 68]}
# Abm7 is voiced without its third (Cb): the third is unclear on the record (Cb vs C), and a Cb3 in the
# pad would rub a semitone against the Bb3 bell. Lead, acid and the vocal carry the colour.
REFRAIN_V = {"Ebm": [63, 66, 70], "Abm7": [63, 66, 68], "Db": [61, 65, 68], "Bb7/D": [62, 65, 68, 70]}
COUPLET_V = {"Eb": [63, 67, 70], "Bb": [62, 65, 70], "Bb7/D": [62, 65, 68, 70], "Ab": [63, 68, 72],
             "Eb/G": [63, 67, 70], "Fm7": [63, 65, 68, 72]}
PONT_V = {"Cb": [59, 63, 66], "Gb": [58, 61, 66], "Bb/D": [58, 62, 65], "Gm": [58, 62, 67], "Db": [56, 61, 65],
          "Bbm": [58, 61, 65], "Bbsus4": [58, 63, 65], "Bb": [58, 62, 65]}


def pad_voicing(sym, kind):
    if kind in ("drone", "pedal"):
        return DRONE_V
    if kind == "colour":
        return COLOUR_V[sym]
    if kind in ("refrain", "turn"):
        return REFRAIN_V[sym]
    if kind == "couplet":
        return COUPLET_V[sym]
    if kind == "pont":
        return PONT_V[sym]
    raise KeyError(kind)


def bass_root(beat):
    seg = chord_at(beat)
    return th.bass_note(seg[2], 34, 45)


# ------------------------------------------------------------------ parts
SILENT_BAR176 = (B(176, 13), B(177))   # the one beat of silence before the final drop


def in_ranges(bar, ranges):
    return any(a <= bar <= b for a, b in ranges)


def p_kick():
    out = []
    for bar in range(1, TOTAL_BARS + 1):
        if 145 <= bar <= 160 or bar in (175, 176):
            continue
        steps = [1, 5, 9, 13]
        if bar in (32, 64, 96, 112, 208, 224):
            steps = [1, 5, 9]
        if bar == 144:
            steps = [1, 5]
        for s in steps:
            out.append((36, B(bar, s), 0.25, 115 if s in (5, 13) else 120))
    return out


def p_clap():
    out = []
    for bar in range(25, 249):
        if 65 <= bar <= 72 or 145 <= bar <= 160:
            continue
        if bar == 96:
            for i, s in enumerate((9, 11, 13, 15)):
                out.append((39, B(bar, s), 0.25, 60 + i * 13))
            out.append((39, B(bar, 5), 0.25, 110))
            continue
        if bar in (173, 174):
            for i, s in enumerate(range(1, 17, 2)):
                k = (bar - 173) * 8 + i
                out.append((39, B(bar, s), 0.25, 60 + int(40 * k / 15)))
            continue
        if bar == 175:
            for s in range(1, 17):
                out.append((39, B(bar, s), 0.25, 70 + int(40 * (s - 1) / 15)))
            continue
        if bar == 176:
            for s in range(1, 13):
                out.append((39, B(bar, s), 0.25, 100 + int(27 * (s - 1) / 11)))
            continue
        out.append((39, B(bar, 5), 0.25, 110))
        if bar == 192:
            for s in range(9, 17):
                out.append((39, B(bar, s), 0.25, 70 + int(45 * (s - 9) / 7)))
            continue
        out.append((39, B(bar, 13), 0.25, 110))
        if 113 <= bar <= 144 and bar % 2 == 0:
            out.append((39, B(bar, 16), 0.25, 55))
    return out


def hat_mode(bar):
    if 9 <= bar <= 16:
        return "16"
    if 17 <= bar <= 80 or 93 <= bar <= 144 or 169 <= bar <= 176 or 177 <= bar <= 255:
        return "full"
    if 81 <= bar <= 92 or 161 <= bar <= 168:
        return "16"
    if 153 <= bar <= 160:
        return "16soft"
    return None


def p_hats():
    out = []
    for bar in range(1, TOTAL_BARS + 1):
        m = hat_mode(bar)
        if not m:
            continue
        for s in range(1, 17):
            if bar == 176 and s >= 13:
                continue
            pos = (s - 1) % 4
            if m == "full":
                if pos == 2:
                    out.append((46, B(bar, s), 0.25, 105))
                else:
                    out.append((42, B(bar, s), 0.25, (60, 45, 0, 50)[pos]))
            else:
                v = (70, 50, 95, 50)[pos]
                out.append((42, B(bar, s), 0.25, v if m == "16" else max(1, v // 2)))
    return out


def p_ride():
    out = []
    for bar in range(1, TOTAL_BARS + 1):
        if not in_ranges(bar, [(57, 64), (97, 144), (177, 216)]):
            continue
        for s in range(1, 17, 2):
            out.append((51, B(bar, s), 0.25, 60 if (s - 1) % 4 == 0 else 100))
    return out


def p_perc():
    out = []
    # rim 5-over-16, continuous from bar 17
    hit = 0
    for bar in range(17, TOTAL_BARS):
        for s in range(1, 17):
            g = (bar - 17) * 16 + (s - 1)
            if g % 5:
                continue
            v = (95, 70, 80, 70)[hit % 4]
            hit += 1
            if bar == 176 and s >= 13:
                continue
            if 145 <= bar <= 160:
                v = max(1, int(v * 0.45))
            out.append((37, B(bar, s), 0.25, v))
    # toms
    for bar in range(1, TOTAL_BARS + 1):
        if not in_ranges(bar, [(49, 64), (97, 144), (177, 216)]):
            continue
        # 909 Core Kit pads: A1 (45) Mid Tom, B1 (47) Hi Tom, G#1 (44) Low Tom (D2 is a ride in that kit)
        for s, p, v in ((4, 45, 90), (7, 47, 80), (12, 45, 70), (15, 44, 85)):
            out.append((p, B(bar, s), 0.25, v))
        if bar % 4 == 0:
            out.append((47, B(bar, 16), 0.25, 60))
    return out


def lead_cb_spans():
    return [(b, b + d) for p, b, d, v in p_lead() if p % 12 == 11]


def p_bell():
    """Bb3 every 3 sixteenths. Bb is a chord tone of Ebm, Bb, Bb7/D, Gb, Gm, Eb... and a colour on the
    others (9th on Abm7/Ab, 6th on Db, major 7th on Cb). It rests while the lead holds a Cb (minor 9th)."""
    out = []
    hit = 0
    cb = lead_cb_spans()
    for bar in range(25, 241):
        for s in range(1, 17):
            g = (bar - 25) * 16 + (s - 1)
            if g % 3:
                continue
            v = (100, 70, 85)[hit % 3]
            k = hit
            hit += 1
            if 145 <= bar <= 160 or (bar == 176 and s >= 13):
                continue
            if any(a - 1e-9 <= B(bar, s) < z - 1e-9 for a, z in cb):
                continue
            out.append((70, B(bar, s), 0.25, v))
            if 177 <= bar <= 208 and k % 4 == 0 and chord_at(B(bar, s))[2] != "Abm7":
                out.append((82, B(bar, s), 0.25, 70))   # octave, except under the lead's Cb5
    return out


def bass_mode(bar):
    if 17 <= bar <= 32 or 161 <= bar <= 168 or 233 <= bar <= 240:
        return "off"
    if 33 <= bar <= 144 or 169 <= bar <= 176 or 177 <= bar <= 232:
        return "roll"
    if 145 <= bar <= 160:
        return "whole"
    return None


ROLL_STEPS = [s for s in range(1, 17) if (s - 1) % 4]          # 2,3,4,6,7,8,...
ROLL_VEL = {1: 80, 2: 90, 3: 100}    # the 16th right after the kick is the softest


def p_bass():
    out = []
    for bar in range(1, TOTAL_BARS + 1):
        m = bass_mode(bar)
        if m == "off":
            for s in (3, 7, 11, 15):
                if bar == 176 and s >= 13:
                    continue
                out.append((bass_root(B(bar, s)), B(bar, s), 0.225, 100))
        elif m == "roll":
            for s in ROLL_STEPS:
                if bar == 176 and s >= 13:
                    continue
                p = bass_root(B(bar, s))
                v = ROLL_VEL[(s - 1) % 4]
                if 113 <= bar <= 142 and s == 16:
                    p, v = p + 12, 80
                out.append((p, B(bar, s), 0.2, v))
        elif m == "whole":
            if bar == 145:   # the impact carries the Eb sub for the first half-bar
                out.append((bass_root(B(bar)), B(bar, 9), 2.0, 80))
            else:
                out.append((bass_root(B(bar)), B(bar), 4.0, 80))
    return out


# ACID: 303-style. (pitch, velocity, slide)
VAR_A = {1: (51, 127, False), 2: (51, 80, False), 3: (63, 100, True), 4: (51, 80, False), 6: (54, 100, False),
         7: (51, 127, False), 8: (58, 90, True), 9: (56, 80, False), 10: (51, 80, False), 12: (61, 127, False),
         13: (51, 80, False), 14: (63, 100, True), 15: (58, 80, False), 16: (54, 90, False)}
PLAIN, SLIDE = 0.125, 0.3125


def var_rot(var, k):
    return {((s - 1 - k) % 16) + 1: v for s, v in var.items()}


def var_b(var):
    out = dict(var)
    out[3] = (75, 100, True)
    out[14] = (75, 100, True)
    out[4] = (out[4][0], 127, False)
    out[12] = (out[12][0], 127, False)
    return out


def acid_template(sym):
    r, ivs, _ = th.parse(sym)
    R = 49 + ((r - 49) % 12)        # Db2..C3: always above the ROLL BASS (no unison, nothing under 120 Hz)
    third, fifth = R + ivs[1], R + 7
    return [(R, 127, False), (R, 80, False), (R + 12, 100, True), (R, 80, False), (third, 100, False), None,
            (R + 12, 127, True), (fifth, 90, False)]


def acid_bar_free(bar, var):
    out = []
    seg = chord_at(B(bar))
    cflat = seg and seg[2] == "Cb/Eb"
    for s in range(1, 17):
        if s not in var:
            continue
        p, v, sl = var[s]
        if cflat and p == 58:
            p = 59
        out.append((p, B(bar, s), SLIDE if sl else PLAIN, v))
    return out


def acid_bar_template(bar):
    out = []
    for half in (0, 1):
        seg = chord_at(B(bar, 1 + 8 * half))
        cell = acid_template(seg[2])
        for i, c in enumerate(cell):
            if c is None:
                continue
            p, v, sl = c
            out.append((p, B(bar, 1 + 8 * half + i), SLIDE if sl else PLAIN, v))
    return out


def p_acid():
    out = []
    for bar in range(1, TOTAL_BARS + 1):
        if 41 <= bar <= 62 or 225 <= bar <= 232 or 113 <= bar <= 120 or 137 <= bar <= 142:
            out += acid_bar_free(bar, VAR_A)
        elif 121 <= bar <= 128:
            out += acid_bar_free(bar, var_rot(VAR_A, 3))
        elif 129 <= bar <= 136:
            vb = var_b(VAR_A)
            seg = chord_at(B(bar))
            if seg[2] == "Cb/Eb":
                vb[12] = (59, 127, False)
            out += acid_bar_free(bar, vb)
        elif bar in (63, 64, 143, 144) or 105 <= bar <= 112 or 185 <= bar <= 208:
            out += acid_bar_template(bar)
    return out


def p_pad():
    out = []
    for s, d, sym, kind in HARMONY:
        if kind == "pedal":
            continue
        bar = int(s // 4) + 1
        if kind == "drone":
            continue          # drones are written below as long held notes
        notes = list(pad_voicing(sym, kind))
        dur = d
        if bar == 176:
            dur = min(dur, SILENT_BAR176[0] - s)
        if kind == "couplet" and sym == "Eb/G" and 145 <= bar <= 160:
            notes = [55] + notes
        if kind == "refrain" and 177 <= bar <= 208:
            r = th.parse(sym)[0]
            top = max(notes)
            notes.append(top + 1 + ((r - top - 1) % 12))
        v = 90
        for p in notes:
            out.append((p, s, dur, v))
    # drones: held 8 bars max, velocity shaping for fades
    for a, b, vel in ((33, 40, 60), (41, 48, 90), (49, 56, 90), (57, 62, 90),
                      (113, 120, 90), (121, 128, 90), (225, 232, 80), (233, 240, 55)):
        for p in DRONE_V:
            out.append((p, B(a), B(b + 1) - B(a), vel))
    return out


def arp_notes_for(sym, kind):
    """The four lowest chord tones from C4 (72) up, taken from the pad voicing's pitch classes.
    Starting at C4 keeps the arp clear of the Bb3 bell (no Cb3/B3 next to it)."""
    pcs = {p % 12 for p in pad_voicing(sym, kind)}
    return [p for p in range(72, 100) if p % 12 in pcs][:4]


STRAIGHT_SEQ = [0, 1, 2, 1, 3, 2, 1, 2]


def arp_vel(s):
    return 110 if s in (1, 9) else (85 if s % 2 else 65)


def p_arp():
    out = []
    g = 0
    for bar in range(145, 225):
        straight = bar >= 193
        if 177 <= bar <= 192:
            continue
        for s in range(1, 17):
            if bar == 176 and s >= 13:
                continue
            seg = chord_at(B(bar, s))
            N = arp_notes_for(seg[2], seg[3])
            if straight:
                idx = STRAIGHT_SEQ[(s - 1) % 8]
            else:
                idx = 3 if s == 1 else (g % 3)
                g += 1
            out.append((N[idx], B(bar, s), 0.125, arp_vel(s)))
    return out


# LEAD countermelody over the refrain: per phrase bar, (pitch, first step, last step)
LEAD_PHRASE = {
    1: [(82, 1, 8), (83, 9, 14), (82, 15, 16)],
    2: [(80, 1, 8), (77, 9, 16)],
    3: [(82, 1, 8), (83, 9, 14), (85, 15, 16)],
    4: [(85, 1, 8), (86, 9, 16)],
    5: [(87, 1, 8), (83, 9, 16)],
    6: [(85, 1, 8), (86, 9, 16)],
    7: [(87, 1, 8), (90, 9, 16)],
    8: [(89, 1, 8), (86, 9, 16)],
}


def lead_bar(bar, phrase_bar, vel, octave_double=None):
    out = []
    for p, a, b in LEAD_PHRASE[phrase_bar]:
        out.append((p, B(bar, a), (b - a + 1) * 0.25, vel))
        if octave_double:
            out.append((p + 12, B(bar, a), (b - a + 1) * 0.25, octave_double))
    return out


def p_lead():
    out = []
    for bar in range(109, 113):                      # tease under a closed filter
        out += lead_bar(bar, bar - 104, 55)
    for bar, p in ((157, 87), (158, 87), (159, 87), (160, 86)):   # clearing: soft keys Eb5 Eb5 Eb5 D5
        out.append((p, B(bar), 4.0, 70))
    for bar in range(177, 193):
        pb = (bar - 177) % 8 + 1
        if pb >= 5:
            out += lead_bar(bar, pb, 100)
    for bar in range(193, 209):
        out += lead_bar(bar, (bar - 193) % 8 + 1, 100, octave_double=70)
    return out


def p_chop():
    """Drum Rack: C1 = chop (refrain bar 1, beats 1-2), C#1 = chop reversed, D1 = last sung note."""
    out = []
    smoke = [49, 53, 57, 59, 61, 63]
    for i, bar in enumerate(smoke):
        out.append((36, B(bar), 2.0, 70 + int(40 * i / (len(smoke) - 1))))
    for bar in (81, 85, 89, 93):
        out.append((36, B(bar), 2.0, 95))
    for bar in (117, 121, 129, 137):     # not 113: the held Bb of refrain 2 rings there
        out.append((36, B(bar), 2.0, 105))
    for bar, v in ((229, 100), (233, 80), (237, 60)):
        out.append((36, B(bar), 2.0, v))
    for bar in (32, 128):
        out.append((37, B(bar, 9), 2.0, 90))
    out.append((38, B(225), 16.0, 100))
    return out


def p_crash():
    return [(49, B(bar), 0.25, 110) for bar in (33, 65, 97, 113, 161, 177, 193, 209)]


def p_riser():
    out = [(63, B(a), B(b + 1) - B(a), 100) for a, b in ((61, 64), (109, 112), (205, 208))]
    out.append((63, B(169), SILENT_BAR176[0] - B(169), 100))
    out.append((51, B(141), B(144) - B(141), 100))   # downlifter (E2 note, falling cutoff)
    return out


def p_impact():
    return [(39, B(bar), 2.0, 120) for bar in (145, 177)]


def p_chordmap():
    out = []
    for s, d, sym, kind in HARMONY:
        r, ivs, b = th.parse(sym)
        upper = th.voice(sym, None, 62, 4 if len(ivs) > 3 else 3)
        bass = 36 + ((b - 36) % 12)
        for p in sorted(set(upper + [bass])):
            out.append((p, s, d, 80))
    return out


# name, generator, Live colour, kind, volume dB, sends dB (A reverb, B delay, C rumble), tonal?, preview instrument
PARTS = [
    ("KICK", p_kick, 14, -2.0, (-70, -70, -6), False, "kick"),
    ("CLAP", p_clap, 12, -8.0, (-16, -70, -70), False, "clap"),
    ("HATS", p_hats, 16, -12.0, (-70, -70, -70), False, "hats"),
    ("RIDE", p_ride, 17, -16.0, (-70, -70, -70), False, "ride"),
    ("PERC", p_perc, 18, -13.0, (-20, -24, -70), False, "perc"),
    ("BELL", p_bell, 3, -17.0, (-14, -12, -70), True, "bell"),
    ("ROLL BASS", p_bass, 9, -6.0, (-70, -70, -70), True, "bass"),
    ("ACID", p_acid, 2, -12.0, (-70, -16, -70), True, "acid"),
    ("PAD", p_pad, 24, -14.0, (-12, -70, -70), True, "pad"),
    ("ARP", p_arp, 22, -16.0, (-10, -12, -70), True, "pluck"),
    ("LEAD", p_lead, 26, -12.0, (-9, -14, -70), True, "lead"),
    ("CHANT CHOP", p_chop, 25, -8.0, (-10, -9, -70), False, None),
    ("CRASH", p_crash, 15, -14.0, (-14, -70, -70), False, "crash"),
    ("RISER", p_riser, 20, -16.0, (-8, -70, -70), True, "riser"),
    ("IMPACT", p_impact, 13, -9.0, (-10, -70, -70), True, "impact"),
    ("CHORD MAP", p_chordmap, 58, -70.0, (-70, -70, -70), True, None),
]
AUDIO_TRACKS = [("VOX REF", 27, -4.0, (-14, -18, -70)), ("VOX COUP", 28, -4.0, (-12, -18, -70)),
                ("VOX FX", 29, -10.0, (-10, -10, -70)), ("REF ORIGINAL", 59, -12.0, (-70, -70, -70))]
RETURNS = [("A REVERB", 1), ("B DELAY", 14), ("C RUMBLE", 11)]


def section_of(beat):
    for sid, name, start, bars, _ in SECTIONS:
        if B(start) - 1e-9 <= beat < B(start + bars) - 1e-9:
            return sid, name, start, bars
    raise ValueError(beat)


def generate(transpose=0):
    parts = {}
    for name, fn, color, vol, sends, tonal, inst in PARTS:
        notes = sorted(fn(), key=lambda n: (n[1], n[0]))
        if transpose and tonal:
            notes = [(p + transpose, b, d, v) for p, b, d, v in notes]
        parts[name] = notes
    return parts


def transpose_symbol(sym, n):
    if not n:
        return sym
    r, _, b = th.parse(sym)
    m = th.CHORD_RE.match(sym)
    out = th.NAMES_FLAT[(r + n) % 12] + (m.group(3) or "")
    if m.group(4):
        out += "/" + th.NAMES_FLAT[(b + n) % 12]
    return out


def progression_label(syms):
    """'Ebm Abm7 Db Bb7/D' x16 -> '(Ebm Abm7 Db Bb7/D) x16'; whole symbols only."""
    out, i = [], 0
    while i < len(syms):
        best = (1, 1)
        for size in range(1, 9):
            cell = syms[i:i + size]
            if len(cell) < size:
                break
            n = 1
            while syms[i + n * size:i + (n + 1) * size] == cell:
                n += 1
            if n > 1 and size * n > best[0] * best[1]:
                best = (size, n)
        size, n = best
        cell = " ".join(syms[i:i + size])
        out.append(f"({cell}) x{n}" if n > 1 and size > 1 else (f"{cell} x{n}" if n > 1 else cell))
        i += size * n
    text, keep = "", []
    for part in out:
        if len(text) + len(part) + 1 > 196:
            keep.append("...")
            break
        keep.append(part)
        text = " ".join(keep)
    return " ".join(keep)


def clips_for(name, notes, transpose=0):
    """One clip per section that has notes; times relative to the clip."""
    clips = []
    for sid, sname, start, bars, _ in SECTIONS:
        a, b = B(start), B(start + bars)
        inside = [n for n in notes if a - 1e-9 <= n[1] < b - 1e-9]
        if not inside:
            continue
        for p, t, d, v in inside:
            if t + d > b + 1e-9:
                raise ValueError(f"{name}: note at beat {t} runs past the end of section {sname}")
        label = f"{sid} {sname}"
        if name == "CHORD MAP":
            label += " | " + progression_label([transpose_symbol(sym, transpose) for s, d, sym, k in HARMONY if a <= s < b])
        clips.append(als.Clip(start=a, length=b - a, name=label,
                              notes=[(p, t - a, d, v) for p, t, d, v in inside]))
    return clips


def build_tracks(parts, transpose=0, with_audio=True):
    tracks = []
    for name, fn, color, vol, sends, tonal, inst in PARTS:
        t = als.Track(name=name, color=color, volume_db=0.0 if name == "CHORD MAP" else vol,
                      sends_db=list(sends) if with_audio else [], muted=(name == "CHORD MAP" and with_audio),
                      clips=clips_for(name, parts[name], transpose))
        tracks.append(t)
    if with_audio:
        for name, color, vol, sends in AUDIO_TRACKS:
            tracks.append(als.Track(name=name, color=color, kind="audio", volume_db=vol, sends_db=list(sends)))
    return tracks


def locators(transpose=0):
    locs = [(B(start), text) for _, _, start, _, text in SECTIONS]
    if transpose:
        key = th.NAMES_FLAT[(3 + transpose) % 12] + "m"
        locs = [(b, t.replace("Eb", key[:-1])) for b, t in locs]
    return locs


def song_map(transpose=0):
    return {
        "title": TITLE,
        "tempo": TEMPO,
        "original_tempo": ORIG_TEMPO,
        "transpose": transpose,
        "total_bars": TOTAL_BARS,
        "duration_s": round(TOTAL_BARS * 4 * 60 / TEMPO, 1),
        "sections": [{"id": sid, "name": n, "start_bar": s, "bars": b, "locator": loc} for sid, n, s, b, loc in SECTIONS],
        "vocal_plan": [{"track": t, "edit_start_bar": s, "bars": n, "orig_bars": [o1, o2], "label": lab,
                        "shift_bars": s - o1, "copy_at_bar": s - o1 + 1, "region": list(VOCAL_REGIONS[s]),
                        "orig_time_s": [round(ORIG_BAR1_S + (o1 - 1) * 240 / ORIG_TEMPO, 2),
                                        round(ORIG_BAR1_S + o2 * 240 / ORIG_TEMPO, 2)]}
                       for t, s, n, o1, o2, lab in VOCAL_PLAN],
        "harmony": [{"bar": int(s // 4) + 1, "beat_in_bar": round(s % 4 + 1, 3), "beats": d,
                     "chord": transpose_symbol(sym, transpose), "kind": k} for s, d, sym, k in HARMONY],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--transpose", type=int, default=0, help="demi-tons (4 = variante Re-Pitch en sol mineur)")
    ap.add_argument("--no-audio", action="store_true", help="ne pas rendre la pre-ecoute")
    ap.add_argument("--out", default=str(HERE), help="dossier de sortie")
    a = ap.parse_args()

    import midi_out
    from check_set import check
    import verify

    out = Path(a.out)
    suffix = "" if not a.transpose else f" [{th.NAMES_FLAT[(3 + a.transpose) % 12]}m]"
    project = out / f"{TITLE}{suffix} Project"
    project.mkdir(parents=True, exist_ok=True)
    parts = generate(a.transpose)

    # 1. musical verification (fails the build on any error)
    problems = verify.run(parts, a.transpose)
    if problems:
        print("\n".join("VERIFY FAIL " + p for p in problems))
        sys.exit(1)
    print(f"musique : {sum(len(v) for v in parts.values())} notes, toutes les verifications passent")

    # 2. Live sets
    # Both sets are written to temporary files and only replace the previous ones once they pass.
    main_set = project / f"{TITLE}{suffix}.als"
    safe_set = project / f"{TITLE}{suffix} (secours, MIDI seul).als"
    exp_main = dict(expect_tracks=len(PARTS) + len(AUDIO_TRACKS) + len(RETURNS), expect_locators=len(SECTIONS))
    exp_safe = dict(expect_tracks=len(PARTS), expect_locators=0)
    tmp_main, tmp_safe = main_set.with_name(main_set.name + ".tmp"), safe_set.with_name(safe_set.name + ".tmp")
    creator = "aplanos studio build.py (als-generator forms)"
    als.write_set(tmp_main, tempo=TEMPO, tracks=build_tracks(parts, a.transpose, True),
                  returns=[als.ReturnTrack(n, c) for n, c in RETURNS], locators=locators(a.transpose),
                  length_beats=B(TOTAL_BARS + 1), creator=creator)
    # the backup set keeps the reference generator's layout: no returns, sends, audio tracks or locators,
    # every track active, Pointee elements numbered from 19700 as in als_generator.py
    als.write_set(tmp_safe, tempo=TEMPO, tracks=build_tracks(parts, a.transpose, False), returns=[], locators=[],
                  length_beats=B(TOTAL_BARS + 1), creator=creator, pointee_start=19700)
    ok1 = check(str(tmp_main), verbose=False, **exp_main)
    ok2 = check(str(tmp_safe), verbose=False, **exp_safe)
    if not (ok1 and ok2):
        check(str(tmp_main), verbose=True, **exp_main)
        check(str(tmp_safe), verbose=True, **exp_safe)
        tmp_main.unlink(missing_ok=True)
        tmp_safe.unlink(missing_ok=True)
        sys.exit(1)
    os.replace(tmp_main, main_set)
    os.replace(tmp_safe, safe_set)
    print(f"sets Live : {main_set.name} + version de secours, controles structurels OK")

    # 3. MIDI files
    mdir = out / ("MIDI" + suffix)
    mdir.mkdir(exist_ok=True)
    end = B(TOTAL_BARS + 1)
    markers = [(b, t) for b, t in locators(a.transpose)]
    for i, (name, *_r) in enumerate(PARTS, 1):
        midi_out.write_part(mdir / f"{i:02d} {name}.mid", name, parts[name], TEMPO, end)
    midi_out.write_multitrack(mdir / "00 MULTIPISTE (toutes les parties).mid", TITLE,
                              [(n, parts[n], 0) for n, *_r in PARTS], TEMPO, markers, end)
    back, _ = midi_out.read_back(mdir / "00 MULTIPISTE (toutes les parties).mid")
    for name, *_r in PARTS:
        want = sorted((p, round(b, 4), v) for p, b, d, v in parts[name])
        got = sorted((p, round(b, 4), v) for p, b, d, v in back[name])
        if want != got:
            print(f"MIDI read-back mismatch on {name}")
            sys.exit(1)
    print(f"MIDI : {len(PARTS)} fichiers + multipiste, relecture identique")

    # 4. song map
    bdir = out / "build"
    bdir.mkdir(exist_ok=True)
    (bdir / f"song_map{suffix}.json").write_text(json.dumps(song_map(a.transpose), ensure_ascii=False, indent=1))

    # 5. preview
    if not a.no_audio:
        import preview
        mp3 = preview.render(parts, out / "preview", TEMPO, TOTAL_BARS, suffix)
        print(f"pre-ecoute : {mp3}")


if __name__ == "__main__":
    main()
