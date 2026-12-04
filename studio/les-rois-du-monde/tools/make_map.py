"""Write the arrangement map (one HTML page) from the same data as the Live set.

    python3 tools/make_map.py [out.html]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tools"))

import build as S  # noqa: E402

KIND_FR = {"pedal": "pédale", "drone": "drone", "turn": "transition", "refrain": "refrain", "colour": "couleur",
           "couplet": "couplet (majeur)", "pont": "pont"}

RECIPES = [
    ("KICK", "Drum Rack, pad C1", "kick court (909, Decay bas), accordé sur Eb ; Saturator → EQ Eight ; source des sidechains et du rumble"),
    ("CLAP", "Drum Rack, pad D#1", "clap 909 ; roulements en 96, 173–176 (Transpose du Simpler 0 → +7) et 192"),
    ("HATS", "Drum Rack, F#1 / A#1", "909 fermée / ouverte, même Choke Group ; EQ HP 300 Hz"),
    ("RIDE", "Drum Rack, pad D#2", "ride 909 ; EQ HP 500 Hz"),
    ("PERC", "Drum Rack, C#1 + A1 B1 G#1", "rim en cycle de 5, toms accordés vers Eb"),
    ("BELL", "Operator (Suite) / Simpler", "une seule note Bb3, cycle de 3 ; Operator Coarse 2 / 7, Transpose −12 ; passe-bande 2 kHz → Delay 3/16"),
    ("ROLL BASS", "Drift, Mono", "Triangle + Saw −1 oct, LP ≈ 380 Hz ; Saturator Analog Clip ; sidechain KICK ; Bass Mono 120 Hz"),
    ("ACID", "Drift, Mono, Legato + Glide", "Saw, LP Type II, Res ≈ 70 %, Freq Mod Env 2 + Velocity ; Saturator → Auto Filter automatisé → Delay"),
    ("PAD", "Wavetable (Suite) / Drift Poly", "drones en quinte à vide, accords tenus ; Chorus-Ensemble → Auto Filter → sidechain"),
    ("ARP", "Drift", "Pulse + Saw +1 oct, LP ≈ 1,2 kHz ; Delay 3/16 ping-pong"),
    ("LEAD", "Wavetable (Suite) / Drift Unison", "supersaw en Poly, sans octave en dessous, LP ≈ 5 kHz ; −2 dB vers 3 kHz pour la voix"),
    ("CHANT CHOP", "Drum Rack C1 / C#1 / D1", "chop de la mesure 25 (temps 1–2), version inversée, note finale de l'original"),
    ("CRASH", "Drum Rack, pad C#2", "crash 909"),
    ("RISER", "Drift, Noise seul", "enveloppe de clip sur le cutoff : montée (Eb3) ou descente (Eb2)"),
    ("IMPACT", "Drift, sinus", "Pitch Mod par Env 2 (≈ deux octaves → 0 en ≈ 600 ms) ; réverb 3 s"),
    ("CHORD MAP", "piste désactivée", "la grille exacte en accords plaqués, pour vérifier un calage de voix"),
]


def data():
    parts = S.generate(0)
    bars = S.TOTAL_BARS
    act = {}
    for name, *_r in S.PARTS:
        counts = [0] * bars
        for p, b, d, v in parts[name]:
            first = int(b // 4)
            last = int((b + d - 1e-6) // 4)
            for k in range(first, min(last, bars - 1) + 1):
                counts[k] += 1 if k == first else 0.25
        act[name] = [round(c, 2) for c in counts]
    harmony = [{"s": s, "d": d, "c": sym, "k": k} for s, d, sym, k in S.HARMONY]
    vocals = [{"t": t, "a": a, "n": n, "o1": o1, "o2": o2, "l": lab, "shift": a - o1,
               "r0": S.VOCAL_REGIONS[a][0], "r1": S.VOCAL_REGIONS[a][1]}
              for t, a, n, o1, o2, lab in S.VOCAL_PLAN]
    sections = [{"id": sid, "n": n, "a": a, "b": b, "loc": loc} for sid, n, a, b, loc in S.SECTIONS]
    return {"tempo": S.TEMPO, "orig": S.ORIG_TEMPO, "bar1": S.ORIG_BAR1_S, "bars": bars, "act": act,
            "harmony": harmony, "vocals": vocals, "sections": sections,
            "tracks": [p[0] for p in S.PARTS], "kinds": KIND_FR}


HTML = r"""<title>Les Rois du Monde Rituel Edit</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Lato:ital,wght@0,400;0,700;0,900;1,400&family=JetBrains+Mono:wght@400;600&display=swap">
<style>
/* Layout: one long arrangement strip (the Live timeline) under a compact header; detail below. Colours from the aplanos press kit. */
:root {
  --bg: #121313; --panel: #181919; --line: #262727; --muted: #7a7a77; --soft: #b0b1aa; --fg: #f0efe8; --accent: #d5f86b;
  --drone: #3b4a52; --colour: #55606a; --turn: #a7b56a; --refrain: #d5f86b; --couplet: #f2c66d; --pont: #e58f6a; --pedal: #2c3438;
  --vox: #f0efe8;
  --font: "Lato", "Helvetica Neue", Arial, sans-serif; --mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  color-scheme: dark;
}
body { background: var(--bg); color: var(--fg); font-family: var(--font); font-size: 15px; line-height: 1.5; margin: 0; }
.wrap { padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); padding-block: 28px 56px; max-width: 1400px; margin: 0 auto; display: grid; gap: 36px; }
.wrap > * { min-width: 0; }
header { display: grid; gap: 10px; }
.eyebrow { font-family: var(--mono); font-size: 12px; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
h1 { font-size: clamp(28px, 5vw, 46px); line-height: 1.05; margin: 0; font-weight: 900; letter-spacing: -.01em; text-wrap: balance; }
h1 em { font-style: italic; font-weight: 400; color: var(--accent); }
h2 { font-size: 20px; margin: 0 0 12px; font-weight: 900; text-wrap: balance; }
.facts { display: flex; flex-wrap: wrap; gap: 8px 22px; font-family: var(--mono); font-size: 13px; color: var(--soft); }
.facts b { color: var(--fg); font-weight: 600; }
p { margin: 0; max-width: 68ch; color: var(--soft); }
.strip { overflow-x: auto; border: 1px solid var(--line); border-radius: 6px; background: var(--panel); }
.strip svg { display: block; }
.strip text { font-family: var(--mono); fill: var(--soft); }
.cell:hover, .col:hover { opacity: .85; }
.legend { display: flex; flex-wrap: wrap; gap: 8px 16px; font-size: 13px; color: var(--soft); }
.legend span::before { content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: -1px; background: var(--c); }
.info { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px 24px; padding: 14px 16px; border: 1px solid var(--line); border-radius: 6px; background: var(--panel); min-height: 92px; }
.info div { min-width: 0; }
.info .k { font-family: var(--mono); font-size: 11px; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
.info .v { font-size: 15px; color: var(--fg); overflow-wrap: anywhere; }
.info .v.acc { color: var(--accent); font-weight: 700; }
.tablewrap { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; font-size: 14px; }
th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { font-family: var(--mono); font-size: 11px; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); font-weight: 400; }
td.num, th.num { font-variant-numeric: tabular-nums; font-family: var(--mono); white-space: nowrap; }
td.track { font-family: var(--mono); color: var(--accent); white-space: nowrap; }
.two { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 36px; }
@media (max-width: 860px) { .two { grid-template-columns: minmax(0, 1fr); } }
.note { font-size: 13px; color: var(--muted); }
button.bar-btn { all: unset; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>

<div class="wrap">
  <header>
    <div class="eyebrow">aplanos · Ableton Live 12 · carte d'arrangement</div>
    <h1>Les Rois du Monde <em>Rituel Edit</em></h1>
    <div class="facts" id="facts"></div>
    <p>Chaque colonne est une mesure du set. Touche ou survole une mesure pour voir son accord, la voix qui doit y sonner et les pistes actives. Les repères (01 à 12) sont ceux du set.</p>
  </header>

  <section aria-label="Arrangement">
    <div class="strip" id="strip"></div>
    <div class="legend" id="legend" style="margin-top:10px"></div>
  </section>

  <section aria-live="polite">
    <div class="info" id="info"></div>
  </section>

  <section>
    <h2>Placer la voix</h2>
    <p style="margin-bottom:12px">Cale d'abord la voix sur sa grille d'origine : Warp en Complex Pro, <b>Warp From Here (Straight)</b> puis <b>Set 1.1.1 Here</b> sur le premier temps fort (0:00,99), BPM <b>115.2</b>. Colle ensuite une copie du clip entier sur une piste de travail, avec son début à la mesure « copie à », découpe la région, puis glisse-la verticalement sur sa piste VOX. Ne pose jamais une copie entière sur une piste VOX : elle écraserait les régions déjà posées. « 64.4 » se lit mesure 64, temps 4.</p>
    <div class="tablewrap"><table id="vox"></table></div>
  </section>

  <section class="two">
    <div>
      <h2>Sections</h2>
      <div class="tablewrap"><table id="secs"></table></div>
    </div>
    <div>
      <h2>Pistes et sons</h2>
      <div class="tablewrap"><table id="recipes"></table></div>
    </div>
  </section>
  <p class="note">Bootleg pour usage DJ. Aucune mélodie ni parole de l'original n'est contenue ici : la voix vient de ta copie. Accords : refrain | Ebm Abm7 | Db Bb7/D |, couplet en Eb majeur | Eb | Bb | Bb7/D | Eb | Ab | Eb/G | Fm7 | Bb |.</p>
</div>

<script>
const D = __DATA__;
const RECIPES = __RECIPES__;
const BAR_W = 6, LABEL_W = 96, ROW_H = 14, GAP = 3;
const css = getComputedStyle(document.documentElement);
const col = n => css.getPropertyValue("--" + n).trim();
const KIND_COL = k => col({pedal:"pedal", drone:"drone", colour:"colour", turn:"turn", refrain:"refrain", couplet:"couplet", pont:"pont"}[k] || "line");
const secOfBar = b => D.sections.find(s => b >= s.a && b < s.a + s.b);
const t145 = b => { const s = (b - 1) * 240 / D.tempo; return `${Math.floor(s/60)}:${(s%60).toFixed(1).padStart(4,"0")}`; };
const tOrig = b => { const s = D.bar1 + (b - 1) * 240 / D.orig; return `${Math.floor(s/60)}:${(s%60).toFixed(1).padStart(4,"0")}`; };
const chordsOfBar = b => D.harmony.filter(h => Math.floor(h.s / 4) + 1 === b);
const vocalOfBar = b => D.vocals.find(v => b >= v.a && b < v.a + v.n);

document.getElementById("facts").innerHTML =
  `<span><b>${D.tempo}</b> BPM</span><span><b>Eb</b> mineur · 2A</span><span><b>${D.bars}</b> mesures</span>` +
  `<span><b>${t145(D.bars + 1)}</b></span><span>original <b>${D.orig}</b> BPM</span>`;

// ---- strip
const lanes = [{name: "REPÈRES", h: 22}, {name: "ACCORDS", h: 16}, {name: "VOIX", h: 16}, ...D.tracks.map(t => ({name: t, h: ROW_H, track: t}))];
const W = LABEL_W + D.bars * BAR_W + 8;
let y = 6; lanes.forEach(l => { l.y = y; y += l.h + GAP; });
const H = y + 18;
let s = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Arrangement de ${D.bars} mesures">`;
const X = b => LABEL_W + (b - 1) * BAR_W;
lanes.forEach(l => { s += `<text x="8" y="${l.y + l.h - 4}" font-size="10">${l.name}</text>`; });
// section bands
D.sections.forEach((sec, i) => {
  s += `<rect x="${X(sec.a)}" y="0" width="${sec.b * BAR_W}" height="${H}" fill="${i % 2 ? col("panel") : col("bg")}"/>`;
  s += `<text x="${X(sec.a) + 3}" y="${lanes[0].y + 10}" font-size="10" fill="${col("fg")}">${sec.id}</text>`;
  s += `<text x="${X(sec.a) + 3}" y="${lanes[0].y + 20}" font-size="9">${sec.n}</text>`;
});
// chords
D.harmony.forEach(h => {
  const b0 = h.s / 4 + 1, w = h.d / 4 * BAR_W;
  s += `<rect x="${X(b0)}" y="${lanes[1].y}" width="${Math.max(w - .5, .5)}" height="${lanes[1].h}" fill="${KIND_COL(h.k)}"><title>${h.c}</title></rect>`;
});
// vocals
D.vocals.forEach(v => {
  s += `<rect x="${X(v.a)}" y="${lanes[2].y}" width="${v.n * BAR_W - 1}" height="${lanes[2].h}" fill="${col("vox")}" rx="2"><title>${v.t} : ${v.l}</title></rect>`;
});
// tracks
const maxc = Math.max(...Object.values(D.act).flat());
lanes.slice(3).forEach(l => {
  const a = D.act[l.track];
  for (let b = 1; b <= D.bars; b++) {
    const c = a[b - 1];
    if (!c) continue;
    const o = Math.min(1, .35 + .65 * Math.sqrt(c / 16));
    const muted = l.track === "CHORD MAP";
    s += `<rect class="cell" x="${X(b)}" y="${l.y}" width="${BAR_W - 1}" height="${l.h}" fill="${muted ? col("muted") : col("soft")}" fill-opacity="${o.toFixed(2)}"/>`;
  }
});
// bar ruler
for (let b = 1; b <= D.bars; b += 16) s += `<text x="${X(b)}" y="${H - 5}" font-size="9">${b}</text>`;
// hover columns
for (let b = 1; b <= D.bars; b++) s += `<rect class="col" data-bar="${b}" x="${X(b)}" y="0" width="${BAR_W}" height="${H}" fill="transparent" tabindex="-1"/>`;
s += `<rect id="cursor" x="${X(1)}" y="0" width="${BAR_W}" height="${H}" fill="none" stroke="${col("fg")}" stroke-width="1"/>`;
s += "</svg>";
const strip = document.getElementById("strip");
strip.innerHTML = s;

const legend = [["refrain","refrain (Ebm Abm7 | Db Bb7/D)"],["couplet","couplet, Eb majeur"],["pont","pont"],["turn","transition (grille du refrain)"],["colour","couleurs sur pédale Eb"],["drone","drone Eb"],["vox","voix de l'original"],["soft","notes MIDI (densité)"]];
document.getElementById("legend").innerHTML = legend.map(([c, l]) => `<span style="--c:var(--${c})">${l}</span>`).join("");

function show(b) {
  b = Math.max(1, Math.min(D.bars, b));
  document.getElementById("cursor").setAttribute("x", X(b));
  const sec = secOfBar(b), ch = chordsOfBar(b), v = vocalOfBar(b);
  const active = D.tracks.filter(t => t !== "CHORD MAP" && D.act[t][b - 1] > 0);
  const voice = v ? `${v.t} · original mesure ${v.o1 + (b - v.a)} (${tOrig(v.o1 + (b - v.a))})` : "aucune";
  const chordTxt = ch.length ? ch.map(h => h.c).join("  ") : "—";
  const kind = ch.length ? D.kinds[ch[0].k] : "sans harmonie";
  document.getElementById("info").innerHTML =
    `<div><div class="k">Mesure</div><div class="v acc">${b} · ${t145(b)}</div></div>` +
    `<div><div class="k">Section</div><div class="v">${sec.loc}</div></div>` +
    `<div><div class="k">Accords</div><div class="v acc">${chordTxt}</div><div class="note">${kind}</div></div>` +
    `<div><div class="k">Voix</div><div class="v">${voice}</div></div>` +
    `<div style="grid-column:1/-1"><div class="k">Pistes actives</div><div class="v">${active.join(" · ") || "—"}</div></div>`;
}
strip.addEventListener("mousemove", e => { const r = e.target.closest(".col"); if (r) show(+r.dataset.bar); });
strip.addEventListener("click", e => { const r = e.target.closest(".col"); if (r) show(+r.dataset.bar); });
strip.tabIndex = 0;
let cur = 177;
strip.addEventListener("keydown", e => {
  if (e.key === "ArrowRight") { cur = Math.min(D.bars, cur + (e.shiftKey ? 8 : 1)); show(cur); e.preventDefault(); }
  if (e.key === "ArrowLeft") { cur = Math.max(1, cur - (e.shiftKey ? 8 : 1)); show(cur); e.preventDefault(); }
});
show(cur);

// ---- tables
const vox = document.getElementById("vox");
vox.innerHTML = `<tr><th>Piste</th><th class="num">Région (edit)</th><th class="num">Original</th><th class="num">Temps original</th><th class="num">Copie à</th><th>Rôle</th></tr>` +
  D.vocals.map(v => `<tr><td class="track">${v.t}</td><td class="num">${v.r0} → ${v.r1}</td><td class="num">${v.o1}–${v.o2}</td>` +
  `<td class="num">${tOrig(v.o1)} → ${tOrig(v.o2 + 1)}</td><td class="num">mesure ${v.shift + 1}</td><td>${v.l}</td></tr>`).join("");
document.getElementById("secs").innerHTML = `<tr><th>Repère</th><th class="num">Mesures</th><th class="num">Début</th></tr>` +
  D.sections.map(s => `<tr><td>${s.loc}</td><td class="num">${s.a}–${s.a + s.b - 1}</td><td class="num">${t145(s.a)}</td></tr>`).join("");
document.getElementById("recipes").innerHTML = `<tr><th>Piste</th><th>Instrument</th><th>Réglages clés</th></tr>` +
  RECIPES.map(([t, i, r]) => `<tr><td class="track">${t}</td><td>${i}</td><td>${r}</td></tr>`).join("");
</script>
"""


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "carte.html"
    html = HTML.replace("__DATA__", json.dumps(data(), ensure_ascii=False, separators=(",", ":")))
    html = html.replace("__RECIPES__", json.dumps(RECIPES, ensure_ascii=False))
    out.write_text(html, encoding="utf-8")
    print(out, len(html))


if __name__ == "__main__":
    main()
