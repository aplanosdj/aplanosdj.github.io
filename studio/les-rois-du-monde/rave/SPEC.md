# Rave Edit: build specification (shared by all scripts and agents)

User-facing plan: `../PROGRAMME_RAVE.md` (French). This file is the technical contract. Change it only by agreement with the orchestrator.

## 1. Constants

- Title: `Les Rois du Monde (aplanos Rave Edit)`. Tempo 155.0 BPM, 4/4, no swing. 217 bars (+2 bars of tail allowed for reverb). Key: Eb minor, vocal at natural pitch. One global `KEY_SHIFT = 0` (semitones) must transpose every tonal part and the vocal preparation together.
- Beats: bar n starts at beat `(n-1)*4`. A 16th = 0.25 beat = 96.77 ms.
- Mac (host `airdeangaillard`), paths under the user's home `~`:
  - New Live project: `~/Music/Les Rois du Monde - Rave Edit Project/` (sets `Les Rois du Monde (aplanos Rave Edit) vNN.als`, `Samples/Imported/vox/`, `Samples/Imported/kit/`, `Renders/`).
  - Scripts on the Mac: `~/Music/aplanos-studio/rave/` (same file names as in the repo folder `studio/les-rois-du-monde/rave/`). Existing helpers stay where they are: `~/Music/aplanos-studio/rois_live.py` etc.
  - Sources, read-only: `~/Downloads/VOX REF.flac` (+ `VOX FX.flac`, `VOX COUP.flac`), `~/Music/Ableton/User Library/Samples/APLANOS_RAVE_PACK/`, Core Library inside the Live app bundle.
- In scripts use `Path.home()`, never a hard-coded user name.
- Python on the Mac: `uv run --with numpy --with soundfile --with scipy [--with pedalboard --with pyloudnorm] python <script>`; plain `python3` has only the standard library.

## 2. Rules

- Never move audio from the Mac to the container or to any outside service. Numbers and text only.
- Never commit or push; the orchestrator does that. Never write audio into the repo.
- Never modify or delete anything of the user's other projects, their saved sets, `CLAUDE.md`, `AGENTS.md`, `PROGRAMME_*.md`. Sets of this build are always written as new versioned copies.
- One client at a time talks to Live (TCP 127.0.0.1:9877). Only the agent told to use Live may do so.
- Never delete a track, clip or device in a set the user saved. In sets of this build, deletion is allowed.

## 3. Sections

```python
SECTIONS = [  # (name, first bar, last bar, chord grid)
 ("INTRO", 1, 8, "R"), ("KICK", 9, 16, "R"), ("HATS", 17, 24, "R"),
 ("GROOVE A", 25, 40, "R"), ("GROOVE B", 41, 56, "R"),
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
```

- Bar 72 is near silence (bare vocal). Bar 145 is an extra bar of noise before the final drop. A crash marks the first beat after each kick-out bar (and bar 9); since v03 the impact hits only the drop downbeats 73 and 146 (`IMPACT_ONLY` in song.py).
- Chord grids restart at the first bar of each section.
  - `R` (riff, 4 bars, one chord per bar): `Ebm | Gb | Abm7 | Db`. Bass roots Eb2 (77.8 Hz), Gb2 (92.5), Ab2 (103.8), Db2 (69.3).
  - `C` (chorus, 2 bars, two chords per bar): `Ebm Abm7 | Db Bb7/D`. Bass roots Eb2, Ab2 | Db2, D2 (73.4).
- Reference energy curve to imitate (track B): see `ref_profile.md` section 3 in the scratchpad. Levers, in order: hats in/out (5 to 8 dB above 7 kHz), layers in/out, filters. Builds rise in 8-bar steps.

## 4. Tracks

Exact names. Order as listed. `kind`: `midi` or `audio`.

| Group | Track | Kind | Source | Part |
|---|---|---|---|---|
| DRUMS | KICK | midi | Simpler, one-shot kick | four on the floor |
| DRUMS | CLAP | midi | Simpler, clap | beats 2 and 4 |
| DRUMS | HAT OFF | midi | Simpler, open hat | every off-beat 8th |
| DRUMS | HAT 16 | midi | Simpler, closed hat | 16ths, accented velocities |
| DRUMS | RIDE | midi | Simpler, 909 ride | peaks |
| DRUMS | CRASH | midi | Simpler, 909 crash | after kick-outs |
| DRUMS | ROLL | midi | Simpler, 909 snare | build rolls, fills in kick-out bars |
| DRUMS | PERC | midi | Simpler, 909 low tom (else 808 low conga); non-metallic | gallop: the 16th after each kick, in drops and peaks (v03) |
| BASS | BASS OFF | midi | Simpler, off-beat bass sample | off-beat 8th (16ths 3-4 of each beat), chord root |
| BASS | BASS OCT | midi | synth, same rhythm one octave up | octave layer |
| BASS | ACID | midi | mono synth with glide | 16th line |
| MUSIC | LEAD | midi | supersaw | theme |
| MUSIC | STAB m | midi | Simpler, minor stab sample | minor chords (root note only) |
| MUSIC | STAB M | midi | Simpler, major stab sample | major chords (root note only) |
| MUSIC | HOOVER | midi | Simpler, hoover sample | answer riff |
| MUSIC | ARP | midi | pluck | 16th arpeggio |
| MUSIC | PAD | midi | wide strings pad | chords |
| FX | RISER | midi | Simpler, riser sample | one note per rise |
| FX | IMPACT | midi | Simpler, impact sample | one note per drop |
| FX | NOISE | midi | synth noise | sweeps |
| VOX | VOX REFRAIN | audio | full chorus files | |
| VOX | VOX HOOK A | audio | "A quoi ca sert" / "d'etre sur la terre" | |
| VOX | VOX HOOK B | audio | "On s'fout pas mal" / "de la morale" | |
| VOX | VOX FX | audio | far / filtered doubles | |

Returns: `HALL`, `DELAY`, `PLATE` (no letter prefix in the name).

MIDI conventions:
- Tonal tracks carry real pitches (middle C = 60 = C3 in Live). The rig tunes each Simpler (Transpose and Detune) so that a MIDI note plays its real pitch. One-shot drum and FX tracks use note 60.
- `STAB m` / `STAB M`: one note = the chord root; the sample contains the whole chord.
- Velocity: 100 normal, 127 accent, ghost notes 50 to 70.
- One arrangement clip per section and track, named `<SECTION> <TRACK>`; no note crosses a section end.

## 5. Vocals

Chorus lines (one bar each; line n nominally belongs to bar n of the chorus; each line starts about an 8th after its bar line and ends just after the next bar line):
1 Nous on fait l'amour, on vit la vie · 2 Jour apres jour, nuit apres nuit · 3 A quoi ca sert d'etre sur la terre · 4 Si c'est pour faire nos vies a genoux · 5 On sait que le temps c'est comme le vent · 6 De vivre y a que ca d'important · 7 On se fout pas mal de la morale · 8 On sait bien qu'on fait pas de mal.

Six takes in the original: c1 (orig bar 25), c2 (49), c3 (65), c4 (73), c5 (81), c6 (89). Line timings: `vocal/analysis.json` in the scratchpad.

Phrase ids (files `Samples/Imported/vox/<id>.wav`, already at 155 BPM, unwarped in Live):
- `cN_full`: lines 1 to 8 of take N in one file. `cN_L3`, `cN_L7`: whole hook lines. `cN_L3a`, `cN_L3b`, `cN_L7a`, `cN_L7b`: hook halves ("A quoi ca sert" / "d'etre sur la terre"; "On s'fout pas mal" / "de la morale").
- v03: `cN_L3s` is `cN_L3` with "terre" 20 % slower (its tail from the closure of the t stretched x0.8; same `offset_beats`, file 0.25 beat longer), made by `vox_variants.py` on the Mac (manifest backed up to `vox_manifest_v02.json`, entry with `split_beats`, `tail_stretch`, `source`); song.py places it wherever v02 placed `cN_L3` (kind "L") and throws "terre" into the DELAY (`THROWS`). Off for v03 (the producer, 6 Dec: "les voix qui étaient présentes" in v02): `VOX_OPTION_D = False` places `cN_L3` as v02 did, with no throw, and v03 keeps the v02 set's vocal clips (transplant `--keep-vox` from v03a, whose 37 vocal clips equal v02.als's).
- Manifest `vox_manifest.json` (next to the files and copied as text into the repo folder `rave/`): per id `{file, take, lines, offset_beats, length_beats, peak_dbfs, rms_dbfs}`. `offset_beats` (multiple of 0.25, usually negative or small) is where the file starts relative to the bar line of its nominal bar (bar 1 of the chorus for `cN_full`; the line's own bar for the others; halves keep their line's bar).
- A placement is `(track, phrase_id, bar, shift_beats=0)`; clip position in beats = `(bar-1)*4 + shift_beats + offset_beats`.

Placement rule: on grid `R`, a whole hook line or a `b` half sits on grid bar 3 (Abm7) so that it resolves on grid bar 4 (Db); an `a` half sits on grid bar 1 or 2. On grid `C`, lines sit on odd bars of the section.

Initial placements (bars):
- INTRO: VOX FX `L3a` 5, `L3b` 7. HATS: VOX FX `L3b` 23.
- GROOVE A: HOOK A `L3a` 29, `L3b` 31, `L3a` 37, `L3b` 39. GROOVE B: HOOK B `L7a` 45, `L7b` 47, `L7a` 53, `L7b` 55.
- BREAK 1: HOOK A `L3` 59; HOOK B `L7` 63. BUILD 1: HOOK B `L7a` 65, `L7b` 67, `L7a` 69, `L7b` 71; HOOK A `L3a` 72 (bare).
- DROP 1B: HOOK A `L3a` 81, `L3b` 83, `L3a` 85, `L3b` 87. DROP 1C: HOOK B `L7a` 93, `L7b` 95; HOOK A `L3a` 97, `L3b` 99; HOOK B `L7a` 101, `L7b` 103.
- THEME: HOOK A `L3` 107; HOOK B `L7` 111. PEAK 1: HOOK A `L3` 115; HOOK B `L7` 119 (each doubled on VOX FX).
- BREAKDOWN: REFRAIN `full` 121. BREAKDOWN THEME: REFRAIN `full` 129 (another take).
- BUILD 2: HOOK A `L3a` 137, `L3b` 139; HOOK B `L7a` 141, `L7b` 143; denser repeats in 143 to 145 (free).
- DROP 2A: HOOK A `L3a` 150, `L3b` 152; HOOK B `L7a` 158, `L7b` 160.
- PEAK 2: REFRAIN `full` 162 and 170. PEAK 3A: REFRAIN `full` 178. PEAK 3B: HOOK A `L3a` 186, `L3b` 188; HOOK B `L7a` 190, `L7b` 192.
- OUTRO A: HOOK A `L3a` 198, `L3b` 200; HOOK B `L7a` 206, `L7b` 208. OUTRO B: VOX FX `L3` 212, `L3b` 216.

Takes are chosen in one table `TAKES` (section -> take), default c1 for hooks, c1 then c2 for the breakdown, c3 to c6 for the final peaks.

## 6. Mix targets (from track B)

Integrated -7.5 to -7 LUFS; drop short-term -6.5 to -6; main breakdown 6 to 8 LU below the drop; true peak -0.3 dBTP. Drop bands re full band (20-60 Hz ... 8-16 kHz): -10.0, -4.3, -6.2, -9.3, -11.7, -12.2, -15.4, -19.8, -21.6 dB. Mono below 120 Hz; side/mid about -6 dB above 250 Hz in the drop, -4 dB whole band in the breakdown. Mid layers pulse on the off-beat 8th: square shape, floor 64 ms after the beat, back at the off-beat (193 ms), depth 7 dB in the drop and up to 13-16 dB when only riff or groove plays. Kick: click on the grid, body peak 61 Hz in the reference (here tuned near Bb1, 58 Hz), about one 8th long, -20 dB at 220 ms. Bass about 6 dB under the kick. Off-beat open hat 7 dB above the on-beat level above 7 kHz. Vocals 2 to 4 LU under the music bus in drops, in front in the breakdown.

## 7. Files of this build (repo folder `studio/les-rois-du-monde/rave/`)

| File | Owner | Purpose |
|---|---|---|
| `song.py` | score | constants, sections, grids, patterns, vocal placements; `build()` writes `build/rave_base.als`, `build/rave_song.json` and `build/automation_plan.json` (lanes for `resolve_plan.py`) using `../tools/als.py` |
| `vox_prep.py` | vocals (runs on the Mac) | cuts and stretches phrases, writes the files and `vox_manifest.json` |
| `kit_prep.py` | samples (runs on the Mac) | copies chosen samples into the project, measures them, writes `kit.json` |
| `live.py` | Live toolkit (runs on the Mac) | open / save / quit, LOM helpers, device insertion, sample loading, parameters by display value |
| `analyze.py` | analysis (runs on the Mac) | measures a recording against `ref_profile.json` targets |
| later: `rig.py`, `finalize.py`, `place_vox.py` | | devices, groups and automation, vocal clips |
