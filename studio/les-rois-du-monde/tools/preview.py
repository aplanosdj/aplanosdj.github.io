"""Render the arrangement to a rough MP3 preview (no vocal: the vocal comes from your own copy)."""
from __future__ import annotations

import gc
from pathlib import Path

import numpy as np

import render as R

GAIN = {"kick": 0.9, "rumble": 0.3, "clap": 0.32, "hats": 0.2, "ride": 0.13, "rim": 0.22, "tom": 0.28,
        "bell": 0.16, "bass": 0.5, "acid": 0.22, "pad": 0.2, "arp": 0.12, "lead": 0.2, "crash": 0.18,
        "riser": 0.28, "impact": 0.45}
REV = {"pad": 0.25, "lead": 0.35, "arp": 0.3, "bell": 0.3, "clap": 0.15, "rim": 0.1, "riser": 0.4,
       "impact": 0.3, "crash": 0.2}
DLY = {"bell": 0.3, "arp": 0.25, "acid": 0.18, "lead": 0.12}
SC = {"bass": 0.8, "pad": 0.6, "acid": 0.5, "lead": 0.4, "arp": 0.4, "bell": 0.3, "rumble": 0.9}


def B(bar, step=1):
    return (bar - 1) * 4 + (step - 1) * 0.25


def curve_value(points, beat):
    xs = [p[0] for p in points]
    ys = [np.log(p[1]) for p in points]
    return float(np.exp(np.interp(beat, xs, ys)))


ACID_CUT = [(B(1), 350), (B(41), 350), (B(63), 900), (B(65), 900), (B(105), 600), (B(113), 700), (B(141), 2000),
            (B(145), 300), (B(185), 700), (B(209), 1600), (B(225), 1000), (B(233), 300)]
PAD_LP = [(B(1), 600), (B(63), 600), (B(65), 800), (B(73), 2000), (B(81), 1200), (B(97), 2000), (B(113), 900),
          (B(144.99), 900), (B(145), 4000), (B(161), 3000), (B(176.99), 3000), (B(177), 6000), (B(209), 4000),
          (B(225), 1500), (B(241), 600)]
LEAD_LP = [(B(1), 900), (B(113), 900), (B(157), 2500), (B(176.99), 2500), (B(177), 3000), (B(193), 8000), (B(257), 8000)]
DRUM_LP = [(B(1), 18000), (B(141), 18000), (B(144.99), 300), (B(145), 18000), (B(257), 18000)]


def render_buses(parts, tempo, total_bars):
    """Render the arrangement to pre-master buses: 'beat' (kick, rumble, drums, bass), 'music' (bell, acid,
    pad, arp, lead), 'fx' (risers, impacts), 'rev' and 'dly' (return outputs). Their sum is the preview mix."""
    m = R.Mixer(tempo, B(total_bars + 1), tail_s=5.0)
    kick_beats = [b for _, b, _, _ in parts["KICK"]]
    z = lambda: np.zeros((m.n, 2), dtype=np.float32)  # noqa: E731
    bus = {"beat": z(), "music": z(), "fx": z()}
    rev_bus, dly_bus, drums = z(), z(), z()

    def add(stem, key, target="beat"):
        nonlocal rev_bus, dly_bus, drums
        if key in SC:
            stem = m.sidechain(stem, kick_beats, depth=SC[key])
        stem = stem * GAIN[key]
        if key in REV:
            rev_bus += stem * REV[key]
        if key in DLY:
            dly_bus += stem * DLY[key]
        if target == "drums":
            drums += stem
        else:
            bus[target] += stem

    add(m.render("kick", parts["KICK"]), "kick")
    # rumble only over the Eb pedal (GUIDE section 6): 9-62, 81-94, 113-142, 225-240
    rumble_ranges = [(9, 62), (81, 94), (113, 142), (225, 240)]
    rumble_notes = [(36, b, 1.0, 100) for b in kick_beats
                    if any(B(x) <= b < B(y + 1) for x, y in rumble_ranges)]
    add(m.render("rumble", rumble_notes), "rumble")
    add(m.render("clap", parts["CLAP"]), "clap", "drums")
    hats = [n for n in parts["HATS"] if n[0] == 42]
    ohats = [n for n in parts["HATS"] if n[0] == 46]
    add(m.render("hat", hats) + m.render("ohat", ohats), "hats", "drums")
    add(m.render("ride", parts["RIDE"]), "ride", "drums")
    add(m.render("rim", [n for n in parts["PERC"] if n[0] == 37]), "rim", "drums")
    add(m.render("tom", [n for n in parts["PERC"] if n[0] != 37]), "tom", "drums")
    add(m.render("crash", parts["CRASH"]), "crash", "drums")
    bus["beat"] += m.filter_curve(drums, DRUM_LP)
    del drums
    gc.collect()

    add(m.render("bell", parts["BELL"]), "bell", "music")
    add(m.render("bass", parts["ROLL BASS"], {"cutoff": 700}), "bass")
    acid = [(p, b, d, v, {"cutoff": curve_value(ACID_CUT, b)}) for p, b, d, v in parts["ACID"]]
    add(m.render("acid", acid), "acid", "music")
    pad = m.render("pad", parts["PAD"])
    pad = m.filter_curve(pad, PAD_LP)
    add(pad, "pad", "music")
    del pad
    add(m.render("pluck", parts["ARP"]), "arp", "music")
    lead = m.filter_curve(m.render("lead", parts["LEAD"]), LEAD_LP)
    add(lead, "lead", "music")
    del lead
    add(m.render("riser", [n for n in parts["RISER"] if n[0] % 12 == 3 and n[0] >= 60]) +
        m.render("down", [n for n in parts["RISER"] if n[0] < 60]), "riser", "fx")
    add(m.render("impact", parts["IMPACT"]), "impact", "fx")
    gc.collect()

    bus["rev"] = R.reverb(rev_bus.astype(np.float64), seconds=3.2).astype(np.float32) * 0.45
    del rev_bus
    bus["dly"] = R.delay(dly_bus.astype(np.float64), tempo, beats=0.75, fb=0.4).astype(np.float32) * 0.5
    del dly_bus
    gc.collect()
    return bus


def render(parts, outdir: Path, tempo, total_bars, suffix=""):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    bus = render_buses(parts, tempo, total_bars)
    mix = bus["beat"] + bus["music"] + bus["fx"] + bus["rev"] + bus["dly"]
    del bus
    out = R.master(mix.astype(np.float64))
    del mix

    base = f"Les Rois du Monde - preview{suffix}"
    wav = outdir / f"{base}.wav"
    mp3 = outdir / f"{base}.mp3"
    R.write_wav(wav, out)
    R.to_mp3(wav, mp3, title=f"Les Rois du Monde (aplanos Rituel Edit) - preview sans voix{suffix}", artist="aplanos")
    # short excerpt: Clearing -> Pont Rise -> Rois (bars 145-208)
    a, z = int(B(145) * 60 / tempo * R.SR), int(B(209) * 60 / tempo * R.SR)
    ex = out[a:z].copy()
    fade = int(0.05 * R.SR)
    ex[:fade] *= np.linspace(0, 1, fade)[:, None]
    ex[-fade * 20:] *= np.linspace(1, 0, fade * 20)[:, None]
    wav2 = outdir / f"{base} - extrait 145-208.wav"
    R.write_wav(wav2, ex)
    R.to_mp3(wav2, outdir / f"{base} - extrait 145-208.mp3",
             title="Les Rois du Monde (aplanos Rituel Edit) - extrait Clairiere > Pont > Rois", artist="aplanos")
    wav.unlink()
    wav2.unlink()
    return mp3
