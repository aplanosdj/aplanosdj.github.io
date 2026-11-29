"""Musical checks on the generated parts. run() returns a list of problems (empty = pass).

Checks: section arithmetic; harmony coverage; every vocal section sits on the original progression
bar-for-bar and every vocal pickup (beat 4 before an entry) sits on the dominant; chord tones for
bass/pad/arp/chord map; scale and chord rules for acid, lead and bell; no semitone (or sustained
minor-9th) clash between parts; E major withheld until the Clearing; no Gb in the major sections;
chops only over Eb minor; the silent beat before the drop; kick and bass never start together.
"""
from __future__ import annotations

import bisect

import build as S
import theory as th

def _orig_bar_chords(orig_bar):
    """Chords of one bar (1-based) of the 2000 recording: intro 1-8, couplet 9-24, refrain 25-32,
    couplet 33-48, refrain 49-56, pont 57-64, final refrains 65-96 (every refrain block starts on an
    odd bar, so odd bars carry Ebm Abm7 and even bars Db Bb7/D)."""
    if 1 <= orig_bar <= 8 or 25 <= orig_bar <= 32 or 49 <= orig_bar <= 56 or 65 <= orig_bar <= 96:
        half = S.REFRAIN[0:2] if orig_bar % 2 == 1 else S.REFRAIN[2:4]
        return [(0, 2, half[0][0]), (2, 2, half[1][0])]
    if 9 <= orig_bar <= 24 or 33 <= orig_bar <= 48:
        k = (orig_bar - (9 if orig_bar <= 24 else 33)) % 8
        return [(0, 4, S.COUPLET[k][0])]
    if 57 <= orig_bar <= 64:
        return [(0, 4, S.PONT[orig_bar - 57][0])]
    raise ValueError(orig_bar)


def run(parts, transpose=0):
    P = []
    T = transpose

    def pcs(sym):
        return {(x + T) % 12 for x in th.chord_pcs(sym)}

    # 1 sections
    expect = 1
    for sid, name, start, bars, _ in S.SECTIONS:
        if start != expect:
            P.append(f"section {name} starts at {start}, expected {expect}")
        if bars % 8:
            P.append(f"section {name} is {bars} bars (not a multiple of 8)")
        expect = start + bars
    if expect - 1 != S.TOTAL_BARS:
        P.append(f"sections end at bar {expect - 1}, not {S.TOTAL_BARS}")

    # 2 harmony segments contiguous and non-overlapping
    for (s1, d1, *_), (s2, *_r) in zip(S.HARMONY, S.HARMONY[1:]):
        if s1 + d1 > s2 + 1e-9:
            P.append(f"harmony overlap at beat {s2}")
    covered = sum(d for _, d, _, _ in S.HARMONY)
    if abs(covered - (S.B(241) - S.B(17))) > 1e-6:
        P.append(f"harmony covers {covered} beats, expected bars 17-240")

    # 3 vocal plan: body and pickup
    for track, start, bars, o1, o2, label in S.VOCAL_PLAN:
        if o2 - o1 + 1 != bars:
            P.append(f"vocal {label}: {bars} bars but original span {o1}-{o2}")
        for k in range(bars):
            want = _orig_bar_chords(o1 + k)
            for off, d, sym in want:
                seg = S.chord_at(S.B(start + k) + off)
                if seg is None or seg[2] != sym or abs(seg[1] - d) > 1e-9:
                    P.append(f"vocal {label}: edit bar {start + k} beat {off + 1} has {seg and seg[2]}, original has {sym}")
        pk = S.chord_at(S.B(start) - 1)
        dominant = {(10 + T) % 12, (2 + T) % 12, (5 + T) % 12, (8 + T) % 12}
        if pk is None or not pcs(pk[2]) <= dominant:
            P.append(f"vocal {label}: pickup beat before bar {start} sits on {pk and pk[2]}, not on the dominant")

    # helpers
    def seg_at(beat):
        return S.chord_at(beat)

    # 4 chord tones
    for name in ("ROLL BASS", "PAD", "ARP", "CHORD MAP"):
        for p, b, d, v in parts[name]:
            seg = seg_at(b)
            if seg is None:
                P.append(f"{name}: note at beat {b} outside the harmony map")
                continue
            if name == "ROLL BASS":
                want = (th.parse(seg[2])[2] + T) % 12
                if p % 12 != want:
                    P.append(f"ROLL BASS: {th.name(p)} at bar {int(b // 4) + 1} is not the bass of {seg[2]}")
            elif p % 12 not in pcs(seg[2]):
                P.append(f"{name}: {th.name(p)} at bar {int(b // 4) + 1} not in {seg[2]}")
            if name != "CHORD MAP" and b + d > seg[0] + seg[1] + 1e-9 and name != "PAD":
                P.append(f"{name}: note at beat {b} rings past its chord")

    # 5 lead: chord tones on chord onsets, scale tones elsewhere
    minor = th.scale_pcs((3 + T) % 12, th.MINOR) | {(2 + T) % 12}
    major = th.scale_pcs((3 + T) % 12, th.MAJOR)
    for p, b, d, v in parts["LEAD"]:
        seg = seg_at(b)
        if seg is None:
            P.append(f"LEAD: note outside harmony at beat {b}")
            continue
        scale = major if seg[3] == "couplet" else minor
        if p % 12 not in scale:
            P.append(f"LEAD: {th.name(p)} out of scale at bar {int(b // 4) + 1}")
        if abs(b - seg[0]) < 1e-9 and p % 12 not in pcs(seg[2]):
            P.append(f"LEAD: {th.name(p)} on the onset of {seg[2]} (bar {int(b // 4) + 1}) is not a chord tone")

    # 6 acid: in E minor (natural + leading tone) or a chord tone; never in a couplet section
    for p, b, d, v in parts["ACID"]:
        seg = seg_at(b)
        if seg is None or seg[3] == "couplet":
            P.append(f"ACID: note at bar {int(b // 4) + 1} over {seg and seg[3]}")
            continue
        if p % 12 not in (minor | pcs(seg[2])):
            P.append(f"ACID: {th.name(p)} out of key at bar {int(b // 4) + 1}")

    # 7 bell: a single common tone (Bb), octave doubling allowed
    for p, b, d, v in parts["BELL"]:
        if p % 12 != (10 + T) % 12:
            P.append(f"BELL: {th.name(p)} at beat {b}")

    # 8 E major withheld: no G natural anywhere before the Clearing (bar 145)
    for name in ("ROLL BASS", "PAD", "ARP", "LEAD", "ACID", "BELL", "CHORD MAP", "RISER", "IMPACT"):
        for p, b, d, v in parts[name]:
            if b < S.B(145) and p % 12 == (7 + T) % 12:
                P.append(f"{name}: G natural before the Clearing at bar {int(b // 4) + 1}")

    # 9 major sections: no Gb, no chops, no acid
    for name in ("ROLL BASS", "PAD", "ARP", "LEAD", "ACID", "BELL"):
        for p, b, d, v in parts[name]:
            seg = seg_at(b)
            if seg and seg[3] == "couplet" and p % 12 == (6 + T) % 12:
                P.append(f"{name}: Gb in a major section at bar {int(b // 4) + 1}")

    # 10 chops only over Eb minor material
    for p, b, d, v in parts["CHANT CHOP"]:
        seg = seg_at(b)
        if seg is None or seg[2] not in ("Ebm", "Eb5"):
            P.append(f"CHANT CHOP: pad {p} at bar {int(b // 4) + 1} over {seg and seg[2]}")
        if seg and seg[3] in ("refrain",):
            P.append(f"CHANT CHOP: over a sung refrain at bar {int(b // 4) + 1}")

    # 11 silent beat before the final drop
    a, z = S.SILENT_BAR176
    for name, notes in parts.items():
        if name == "CHORD MAP":
            continue
        for p, b, d, v in notes:
            if b < z - 1e-9 and b + d > a + 1e-9:
                P.append(f"{name}: sounds in the silent beat (bar 176 beat 4) from beat {b}")

    # 12 kick and bass never start together
    kicks = {round(b, 4) for _, b, _, _ in parts["KICK"]}
    for p, b, d, v in parts["ROLL BASS"]:
        if round(b, 4) in kicks:
            P.append(f"ROLL BASS starts with the kick at beat {b}")

    # 13 sanity
    end = S.B(S.TOTAL_BARS + 1)
    for name, notes in parts.items():
        for p, b, d, v in notes:
            if not (0 <= p <= 127 and 1 <= v <= 127 and d > 0 and 0 <= b and b + d <= end + 1e-9):
                P.append(f"{name}: invalid note {(p, b, d, v)}")

    # 14 clashes between parts: semitones anywhere; minor ninths between sustained parts
    sustained = {"PAD", "LEAD", "ROLL BASS"}
    tonal = ["PAD", "LEAD", "ROLL BASS", "ARP", "ACID", "BELL"]
    events = []
    for name in tonal:
        for p, b, d, v in parts[name]:
            events.append((b, b + d, p, name))
    events.sort()
    starts = [e[0] for e in events]
    seen = set()
    for i, (b, e, p, name) in enumerate(events):
        j = bisect.bisect_left(starts, e - 1e-9)
        for k in range(i + 1, j):
            b2, e2, p2, n2 = events[k]
            if n2 == name or b2 >= e - 1e-9:
                continue
            iv = abs(p - p2)
            bad = iv == 1 or (iv in (13, 25) and name in sustained and n2 in sustained)
            if bad:
                key = (name, n2, p % 12, p2 % 12)
                if key not in seen:
                    seen.add(key)
                    P.append(f"clash {name} {th.name(p)} vs {n2} {th.name(p2)} at bar {int(max(b, b2) // 4) + 1}")
    return P
