# Les Rois du Monde — aplanos « Rituel Edit »

Guide de construction dans **Ableton Live 12**. Le set, les fichiers MIDI et la pré-écoute de ce dossier sont générés par `build.py`. Ce guide dit quoi charger sur chaque piste, comment poser la voix et quoi automatiser. Les noms de menus et de paramètres sont ceux de Live en anglais.

| | |
|---|---|
| Tempo | **145 BPM**, 4/4 (original : 115,2 BPM) |
| Tonalité | **Eb mineur** (Camelot 2A). Les couplets sont en **Eb majeur**, sur la même tonique |
| Durée | **256 mesures = 7:03,7** |
| Voix | ta propre copie de l'original, étirée à 145 en **Complex Pro**, sans changer sa hauteur |
| Version de Live | **12.3 ou plus récente** (le set est un document Live 12.3 ; 12.4 l'ouvre). Live 13 n'est qu'en bêta publique : un set enregistré dans Live 13 ne se rouvre plus dans Live 12, garde une copie |
| Édition | **Standard ou Suite.** Intro est limité à 16 pistes audio/MIDI et 2 retours, sans EQ Eight ni Glue Compressor : le set principal (20 pistes, 3 retours) dépasse ces limites |

> Le set ne contient **aucun instrument ni effet**. Les pistes, les clips MIDI, les repères, les retours et les volumes de départ sont prêts ; tu charges les sons (section 4). C'est voulu : des devices Ableton écrits sans les lire depuis ta propre installation font planter Live.

---

## 1. Contenu du dossier

| Chemin | Rôle |
|---|---|
| `Les Rois du Monde (aplanos Rituel Edit) Project/Les Rois du Monde (aplanos Rituel Edit).als` | **Le set principal** : 16 pistes MIDI, 4 pistes audio vides (voix et référence), 3 retours, 12 repères de section |
| `… (secours, MIDI seul).als` | Version minimale : les 16 pistes MIDI seulement, sans retours, sans envois, sans pistes audio, sans repères. À ouvrir si le set principal refuse de s'ouvrir |
| `MIDI/00 MULTIPISTE (toutes les parties).mid` | Toutes les parties dans un fichier MIDI type 1, avec tempo et marqueurs |
| `MIDI/01 KICK.mid` … `MIDI/16 CHORD MAP.mid` | Une partie par fichier, toutes calées sur la mesure 1 |
| `preview/Les Rois du Monde - preview.mp3` | Pré-écoute **sans voix**, en sons de synthèse bruts : pour entendre la structure, pas le son final |
| `preview/… extrait 145-208.mp3` | Extrait Clairière, Pont Rise et Rois (1:46) |
| `carte.html` | Carte d'arrangement interactive (mesure par mesure : accords, voix, pistes actives) |
| `build/song_map.json` | Carte complète au format JSON (sections, accords mesure par mesure, plan des voix) |
| `build.py`, `tools/` | Le générateur. `python3 build.py` reconstruit tout et refait toutes les vérifications |

---

## 2. Ouvrir le set

1. **Enregistre et ferme ton set en cours** : un fichier mal formé peut faire planter Live au lieu d'afficher un message.
2. Ouvre `Les Rois du Monde (aplanos Rituel Edit).als`. Si Live 12.4 propose de l'enregistrer sous un autre nom pour le mettre à jour, fais-le, et **donne-lui un nouveau nom**, par exemple `Les Rois du Monde - mix.als`, dans le même dossier Project. Travaille toujours dans ce fichier : relancer `build.py` réécrit les deux sets générés.
3. Vérifie : 145 BPM, 12 repères dans la barre des repères (01 Intro … 12 Drums), et la piste `CHORD MAP` désactivée (bouton d'activation éteint) : c'est voulu.

**Si le set ne s'ouvre pas** (message « corrupt » ou plantage), note le message exact, puis :
- ouvre `… (secours, MIDI seul).als`. Il retire tout ce que le set principal ajoute aux formes du générateur de référence (retours, envois, pistes audio, repères, piste désactivée) et numérote ses identifiants exactement comme lui. Ensuite : désactive `CHORD MAP` à la main, crée 3 pistes de retour et 4 pistes audio (section 4), règle les volumes indiqués plus bas ;
- si celui-ci échoue aussi : nouveau set, tempo **145**, puis glisse `MIDI/00 MULTIPISTE (toutes les parties).mid` dans l'Arrangement à la mesure 1. Live crée normalement une piste par partie : c'est le comportement documenté pour les fichiers MIDI type 1, à vérifier sur ta version. À défaut, glisse les fichiers `01` à `16` un par un sur 16 pistes MIDI, tous à la mesure 1.

Volumes de départ (en dB), à reprendre dans ces deux cas : KICK −2, CLAP −8, HATS −12, RIDE −16, PERC −13, BELL −17, ROLL BASS −6, ACID −12, PAD −14, ARP −16, LEAD −12, CHANT CHOP −8, CRASH −14, RISER −16, IMPACT −9. Les envois sont listés en section 5.

Dans les trois cas, les notes sont identiques : `build.py` relit le MIDI et le compare note à note.

---

## 3. Préparer la voix

### 3.1 Obtenir la voix seule
- **Suite (12.3+)** : glisse l'original (le single de 3:26) sur la piste `REF ORIGINAL`. Clic droit sur le clip, **Separate Stems to New Audio Tracks**, coche **Vocals** seulement, mode **High Quality**. La voix arrive sur une **nouvelle piste** : c'est ta piste de travail pour les étapes 3.2 à 3.5.
- **Standard** : la séparation n'existe pas. Utilise un a cappella propre, ou sépare la voix avec un autre outil.
- Vérifie la version. Les minutages ci-dessous valent pour le single de 2000 (3:26) ; la version numérique « L'intégrale » (3:22) place la voix environ 2 s plus tôt.
- **Version de 2009 « Les Enfants de Vérone »** (Sargue, Niccolaï, Eyzen, 3:25), mesurée sur le fichier : **même structure mesure pour mesure** (intro 1–8, couplets 9–24 et 33–48, refrains 25–32 et 49–56, pont 57–64, refrains finaux 65–96, accord final en 97), **115,0 BPM** stables, accordée à **440 Hz** (pas de correction de cents). Sa mesure 1 commence à **1,11 s** : utilise ce point pour Set 1.1.1 Here et tape **115** dans le champ BPM. Le plan de placement (3.4) s'applique tel quel.

### 3.2 Caler la voix sur sa propre grille (115,2 BPM)
1. Clip de voix sélectionné, **Warp** activé, mode **Complex Pro** (Formants 100 %, Envelope 128 ; essaie 64 si les consonnes bavent).
2. Trouve le premier temps fort de l'original, vers **0:00,99** (le premier mot du couplet tombe sur la mesure 9, à **0:17,7**). Clic droit sur ce transitoire, **Warp From Here (Straight)** : il ne reste qu'un seul warp marker.
3. Clic droit sur ce même marqueur, **Set 1.1.1 Here**.
4. Tape **115.2** dans le champ **BPM** (Seg. BPM) du panneau Audio du clip. La mesure N de l'original tombe alors sur la mesure N du clip.
5. Contrôle : la mesure 25 du clip doit tomber au début du refrain 1 (0:51,0), la 65 sur les refrains finaux (2:14,3), la 89 sur le dernier refrain (3:04,3). Si ça glisse, ajoute un warp marker au début de ces sections.

### 3.3 Accordage (à faire une fois)
Mets **Tuner** sur la voix séparée. Une mesure directe donne A = 440 Hz ; une base de données d'analyse audio donne 434 Hz. Si Tuner lit environ **−24 cents** de façon stable, règle les **cents** du clip de voix à **+24 ct** : c'est le champ à droite des demi-tons, sous le bouton Pitch du panneau Audio. Les synthés sont accordés à 440.

### 3.4 Placer les voix : la méthode des copies décalées
Le tempo du set (145) et la grille de 115,2 du clip conservent les mesures : une copie du clip entier, décalée du bon nombre de mesures, fait tomber chaque mesure de l'original sur la bonne mesure de l'edit. On n'en garde ensuite que la région utile.

**Raccourci** : `tools/export_vocal_stems.py` produit directement `VOX REF.flac`, `VOX COUP.flac` et `VOX FX.flac`, déjà étirés à 145 BPM et posés aux mesures du tableau ci-dessous, ainsi que les deux chops (`CHOP C1.flac`, `CHOP C#1 (inverse).flac`). Glisse chaque fichier VOX sur sa piste à **1.1.1**, puis **désactive Warp** dans la vue Clip : le fichier est déjà au bon tempo, et l'auto-warp de Live pourrait le décaler. Glisse les deux chops sur les pads C1 et C#1 du Drum Rack de `CHANT CHOP`. Tu peux alors sauter la procédure manuelle ci-dessous.

```
python3 tools/export_vocal_stems.py --vocal voix.wav --bar1 1.11 --orig-bpm 115 --out ../voix-pour-live
```

**Procédure pour chaque ligne du tableau :**
1. Crée une piste audio de travail, `TEMP`.
2. Copie le clip de voix calé (Ctrl/Cmd+C), clique dans `TEMP` à la mesure indiquée dans la colonne « Copie posée à », colle (Ctrl/Cmd+V).
3. Sélectionne la région à garder (bornes du tableau ; la grille aimantée aide), coupe-la à ses deux bornes avec **Split** (Ctrl/Cmd+E), puis supprime tout le reste de la copie.
4. Glisse la région restante **verticalement** sur sa piste VOX, sans la décaler dans le temps.

**Ne pose jamais une copie entière directement sur une piste VOX qui contient déjà des régions** : dans l'Arrangement, un clip posé sur un autre l'écrase.

| Piste | Région à garder (mesures de l'edit) | Source (mesures de l'original) | Décalage | Copie posée à | Rôle |
|---|---|---|---|---|---|
| `VOX FX` | 64.4 → 72.4 | refrain 1 (25–32) | +40 | mesure 41 | Chant I, passe 1 : filtrée en passe-bande, comme venue d'une autre pièce |
| `VOX REF` | 72.4 → 80.4 | refrain 1 (25–32) | +48 | mesure 49 | Chant I, passe 2 : pleine |
| `VOX REF` | 96.4 → 104.4 | refrain 2 (49–56) | +48 | mesure 49 | Chant II, passe 1 |
| `VOX REF` | 104.4 → 113.4 | refrain 2 (49–56) | +56 | mesure 57 | Chant II, passe 2, avec throws de delay ; finit sur le Bb tenu de la mesure 113 |
| `VOX COUP` | 144.4 → 160.4 | couplet 2 (33–48) | +112 | mesure 113 | Clairière : le premier Eb majeur du morceau |
| `VOX REF` | 176.4 → 209.1 | refrains finaux (65–96) | +112 | mesure 113 | Rois, le sommet |
| `VOX COUP` | 208.4 → 224.4 | couplet 1 (9–24) | +200 | mesure 201 | Embers |

« 64.4 » se lit « mesure 64, temps 4 ». Une même copie peut servir à deux lignes (les deux lignes « +48 », ou les deux « +112 ») : découpe ses deux régions avant de les déplacer.

Points d'attention :
- Chaque région commence **un temps avant** sa mesure d'entrée, pour garder la levée chantée : sur la version de 2009, le premier mot de chaque couplet attaque juste avant le temps fort (mesure 8, temps 4). Toutes ces levées tombent sur l'accord de dominante (Bb ou Bb7/D), comme dans l'original : `build.py` le vérifie.
- Une région s'arrête au **temps 4** de sa dernière mesure quand ce temps porte déjà le premier mot de la section suivante de l'original (fin de Chant I, fin des deux couplets). Le refrain 2 finit au contraire sur un **Bb tenu** qui déborde sur la mesure suivante : Chant II passe 2 garde donc la mesure 113 jusqu'au temps 4, un Bb qui sonne juste sur le drone Eb de Fire.
- Entre deux passes d'un même refrain, la passe 1 s'arrête au temps 4 de sa dernière mesure et la passe 2 démarre sur ce temps. Mets un fondu de 10 ms à la jonction.
- Il ne doit rester **aucune voix entre 81 et 96** (Procession instrumentale) ni **entre 161 et 176** : sous le pont de l'edit, la copie +112 contient le refrain 2 de l'original, qui jurerait. Les refrains finaux s'arrêtent **à la fin de la mesure 208** ; la note finale de l'original sert plus loin (3.5).
- **En cas de doute sur une levée**, écoute en solo les pistes VOX avec `CHORD MAP` réactivée : la carte d'accords joue la grille exacte sous la voix.
- `REF ORIGINAL` : pose l'original entier, calé comme en 3.2, avec son 1.1.1 à la **mesure 113**. Sa mesure 33 tombe alors sur la 145 (Clairière) et sa mesure 65 sur la 177 (Rois). Il sert à vérifier les alignements : **désactive cette piste** avant l'export.

### 3.5 Les chops (piste `CHANT CHOP`, Drum Rack)
Prends les chops dans le **stem de voix calé (3.2) et accordé (3.3)**, sur une copie posée dans `TEMP`, puis consolide-les (Ctrl/Cmd+J) : la correction de cents est alors intégrée au sample. Charge un **Drum Rack vide** sur `CHANT CHOP` et glisse :
- sur **C1** : le **chop**, soit la mesure **25** de l'original, temps 1–2 (≈ 0:51,0 → 0:52,0), la moitié Ebm de la première mesure du refrain. Dans le Simpler du pad : Warp activé, Complex Pro, cents à 0 ;
- sur **C#1** : le même chop **inversé** (bouton **Reverse** du clip, ou touche R dans l'Arrangement, avant de consolider), pour les montées des mesures 32 et 128 ;
- sur **D1** : la **dernière note tenue** de l'original (mesure 97, vers 3:21), aussi longue que le disque la donne. Elle sonne à la mesure 225 sur le drone Eb : gèle-la dans une réverb longue. Si cette note n'est ni un Eb ni un Bb, ne l'utilise pas : sur la version de 2009, c'est un F court et faible, donc à laisser de côté.

Les chops ne tombent que sur des mesures Ebm ou sur le drone : `build.py` le vérifie.

---

## 4. Les pistes une par une

Notation des notes : celle de Live (**C3 = 60**). Les volumes de départ sont dans le set : ce sont des points de départ, à rééquilibrer une fois les sons chargés. **Suite seulement** : Wavetable, Operator, Meld, Echo, Hybrid Reverb, Roar. Une alternative Standard est donnée à chaque fois.

### Batterie (un Drum Rack par piste)
Charge sur chaque piste un kit 909 de la Core Library, ou un Drum Rack vide avec tes samples sur les pads indiqués. Les notes suivent le placement standard (kick C1, clap D#1, charleston fermée F#1, ouverte A#1…). Si ton kit diffère, glisse le son voulu sur le pad indiqué.

| Piste | Pads | Son | Traitement |
|---|---|---|---|
| `KICK` | C1 | **kick court** (909, Decay bas) : le corps doit être fini avant la double-croche suivante (≈ 100 ms à 145 BPM), car la basse roule juste derrière. Accorde-le pour que le corps sonne Eb (≈ 39 ou 78 Hz) | Saturator (Analog Clip, Drive ≈ 4 dB) → EQ Eight (HP 28 Hz, +2 dB à 60 Hz, −3 dB à 300 Hz). C'est la source de tous les sidechains et du rumble |
| `CLAP` | D#1 | clap 909 + une couche courte | Auto Filter (HP, pour le roulement du pont). Pont 173–176 : Transpose du Simpler du pad D#1, de 0 à +7 demi-tons |
| `HATS` | F#1 fermée, A#1 ouverte | 909 fermée / ouverte, **même Choke Group** | Fermée : EQ HP 300 Hz, un peu de Redux à partir de Fire. Ouverte : Saturator léger |
| `RIDE` | D#2 | ride 909 | EQ HP 500 Hz, Auto Pan-Tremolo lent et léger |
| `PERC` | C#1 rim, A1 / B1 / G#1 toms (Mid, Hi, Low Tom du 909 Core Kit) | rim + toms 808/909, toms accordés vers Eb | Toms : Saturator 3 dB → Delay 3/16 ping-pong 12 %. Rim : EQ HP 400 Hz |
| `CRASH` | C#2 | crash 909 | — |

Le **rim** tourne en cycle de 5 doubles-croches (mesures 17–255) et la **cloche** en cycle de 3 (25–144 et 161–240), sans jamais perdre la phase. Ces polyrythmes font la texture hypnotique : ne quantifie pas ces pistes.

### Basses et acid
**`ROLL BASS`** (mono, de Bb0 à Ab1, avec des sauts à Eb2 dans Fire) : roulement sur les doubles-croches 2-3-4 de chaque temps, jamais en même temps que le kick. La double-croche juste après le kick est la plus douce.
- **Drift** : Osc 1 Triangle (Shape ≈ 30 %), Osc 2 Saw une octave en dessous, à ≈ −12 dB ; filtre LP Type II ≈ 380 Hz, Res ≈ 15 % ; Env 2 → cutoff (decay ≈ 160 ms) ; Env 1 decay ≈ 200 ms, sustain ≈ 30 % ; voix **Mono**.
- Saturator (Analog Clip ou Soft Sine, Drive ≈ 6 dB) → EQ Eight (HP 30 Hz) → **Compressor en sidechain depuis KICK** (4:1, attaque 1 ms, release ≈ 90 ms, environ 6 dB de réduction) → Utility (Bass Mono à 120 Hz).

**`ACID`** (ligne 303, toujours au-dessus de la basse) : les notes « slide » durent un peu plus d'une double-croche et chevauchent la suivante, et c'est ce chevauchement qui fait glisser la hauteur.
- **Drift** : Osc 1 Saw seul ; LP Type II, cutoff ≈ 450 Hz, **Res ≈ 70 %** ; dans **Freq Mod**, source 1 = Env 2 (≈ +60 %, decay ≈ 140 ms), source 2 = Velocity (≈ +30 %) : les accents à 127 ouvrent le filtre plus haut ; voix **Mono**, **Legato** activé, **Glide** ≈ 55 ms. Suite : Wavetable (Basic Shapes, saw), même enveloppe.
- Saturator (Digital Clip, Drive ≈ 12 dB, Dry/Wet 70 %) (Suite : Roar) → **Auto Filter** (LP 24 ; son cutoff s'automatise, section 6) → Delay 3/16 ping-pong 35 %, avec le filtre du Delay activé (≈ 200 Hz – 5 kHz) (Suite : Echo) → Compressor en sidechain depuis KICK (≈ 3 dB).

### Harmonie
**`PAD`** : drones en quinte à vide (Eb-Bb-Eb, sans tierce) et accords tenus.
- Suite : **Wavetable**, unisson 4 voix, LP 24 ≈ 1,5 kHz, attaque ≈ 900 ms, release ≈ 2,5 s.
- Standard : **Drift** en Poly, Osc 1 et Osc 2 Saw légèrement désaccordés, LP ≈ 1,5 kHz, LFO lent → cutoff, Env 1 avec attaque ≈ 900 ms et release ≈ 2,5 s.
- Chorus-Ensemble (Ensemble, 50 %) → Auto Filter (cutoff par section, section 6) → Compressor en sidechain depuis KICK (3:1, ≈ 5 dB ; il n'agit pas dans la Clairière, où il n'y a pas de kick) → Utility (Width 140 %).

**`ARP`** : arpège en doubles-croches, joué de 145 à 176 puis de 193 à 224 (silencieux de 177 à 192). Dans la Clairière et le Pont, il tourne en cycle de 3 contre la mesure ; il se « verrouille » en motifs de 8 à partir de la mesure 193.
- **Drift** : Osc 1 Pulse (Shape ≈ 40 %), Osc 2 Saw une octave au-dessus, à ≈ −10 dB ; LP Type II ≈ 1,2 kHz ; Env 2 → cutoff (decay ≈ 220 ms, sustain 0) ; Poly.
- Delay 3/16 ping-pong 40 % → EQ HP 250 Hz.

**`LEAD`** : contre-chant en supersaw, écrit sur la grille du refrain :
- teaser filtré aux mesures 109–112 ;
- quatre notes tenues en fin de Clairière (Eb5, Eb5, Eb5 puis D5) ;
- réponses sur les mesures 5–8 de chaque phrase de 8 entre 177 et 192 ;
- la phrase entière doublée à l'octave entre 193 et 208.

Réglages :
- **Poly**, indispensable pour le doublage à l'octave. Pas de Glide : il n'agit qu'en Mono.
- Suite : **Wavetable**, Saw, unisson 8 voix ≈ 35 %, Osc 2 Saw à l'unisson (ou une octave au-dessus), légèrement désaccordé, LP 24 ≈ 5 kHz, attaque 20 ms, release 600 ms.
- Standard : **Drift** en mode **Unison**, Saw, LP ≈ 5 kHz, mêmes enveloppes, puis Chorus-Ensemble et Utility (Width 150 %).
- **Pas d'oscillateur une octave en dessous** : il retomberait juste à côté de la cloche.
- EQ (HP 200 Hz, −2 dB vers 3 kHz pour laisser la place à la voix) → Compressor en sidechain depuis KICK (≈ 4 dB) → Delay 1/4 pointée 20 %.

**`BELL`** : une seule note, **Bb3**, en cycle de 3 doubles-croches, doublée à l'octave dans Rois. Bb est une note de l'accord sur Ebm, Eb, Eb/G, Bb, Bb/D, Bb7/D, Bbm, Bbsus4, Gb et Gm ; c'est une couleur sur les autres accords (9e sur Abm7 et Ab, 6te sur Db et Db/Eb, 7e majeure sur Cb et Cb/Eb, 11e sur Fm7). Elle se tait pendant que le lead tient un Cb.
- Suite : **Operator**, porteuse sinus en Coarse 2, modulateur en Coarse 7 (rapport 7/2 = 3,5), Transpose −12 pour garder Bb3, decay court. Standard : Simpler avec un one-shot métallique court, ou Drift avec deux sinus et une enveloppe courte.
- Auto Filter passe-bande ≈ 2 kHz, LFO très lent sur la fréquence → Delay 3/16 ping-pong.

### Effets
**`RISER`** : **Drift** avec **Noise** seul (Osc 1 et Osc 2 éteints, filtrage du Noise activé), LP. Dans chaque clip, dessine une **enveloppe de clip** sur le cutoff, **sur la durée de la note seulement** (le clip couvre toute la section) :
- montées (note Eb3) : 200 Hz → 12 kHz, en 61–64, 109–112, 169–176 (jusqu'au temps 3 de 176) et 205–208 ;
- descente (note Eb2), en 141–143 : 12 kHz → 200 Hz.

Ajoute un Auto Filter HP qui monte en parallèle et un Utility dont la Width passe de 0 à 150 %.

**`IMPACT`** (mesures 145 et 177) : **Drift**, sinus, **Pitch Mod** de l'oscillateur avec Env 2 comme source, quantité positive réglée à l'oreille (environ deux octaves au départ), Env 2 attaque 0, decay ≈ 600 ms, sustain 0 ; queue de réverb de 3 s.

**`CHORD MAP`** : la grille exacte en accords plaqués. Mets-y n'importe quel piano et réactive-la pour vérifier un calage de voix, puis **éteins de nouveau son bouton d'activation** avant d'exporter.

### Pistes audio
- **`VOX REF`** (refrains), **`VOX COUP`** (couplets), **`VOX FX`** (passe filtrée) :
  - EQ Eight (HP 150 Hz, −3 dB à 350 Hz, +2 dB au-dessus de 8 kHz) → Compressor (4:1, attaque 5 ms, release 60 ms, 4 à 6 dB) → Saturator (Soft Sine, Drive 2 dB, Dry/Wet 30 %) ;
  - sur `VOX FX`, ajoute un Auto Filter **passe-bande** à ≈ 1,2 kHz (Q ≈ 0,8). Sur 65–72, automatise sa fréquence ou son Dry/Wet pour l'ouvrir progressivement ;
  - sur `VOX REF`, ajoute un **Delay** (ou Echo) en insert, Dry/Wet à 0 % : il sert au throw de la mesure 113 (section 6) ;
  - si le stem laisse passer l'orchestre sous 200 Hz, ajoute un Gate ou monte le HP.
- **`REF ORIGINAL`** : voir 3.4. Désactive-la avant l'export.

---

## 5. Retours, groupes et sidechains

| Retour | Chaîne |
|---|---|
| `A REVERB` | Reverb ≈ 1,8 à 3 s, Hi Cut ≈ 8 kHz, **Dry/Wet 100 %**, EQ HP 250 Hz (Suite : Hybrid Reverb, Dry/Wet 100 %) |
| `B DELAY` | Delay 3/16 ping-pong, feedback ≈ 40 %, **Dry/Wet 100 %**, EQ HP 300 Hz, LP 5 kHz (Suite : Echo, Dry/Wet 100 %) |
| `C RUMBLE` | Reverb (Decay ≈ 3,5 s, Size 60, **Dry/Wet 100 %**) → EQ Eight (LP 160 Hz pente raide, HP 30 Hz) → Saturator (Drive ≈ 8 dB) → Compressor **en sidechain depuis KICK** (10:1, attaque 0,1 ms, release 120 ms, environ 12 dB) → Utility (mono) |

Envois réglés dans le set :
- seul le **kick** envoie vers C (−6 dB) ;
- vers **A** : CLAP −16, PERC −20, BELL −14, PAD −12, ARP −10, LEAD −9, CHANT CHOP −10, CRASH −14, RISER −8, IMPACT −10, VOX REF −14, VOX COUP −12, VOX FX −10 ;
- vers **B** : PERC −24, BELL −12, ACID −16, ARP −12, LEAD −14, CHANT CHOP −9, VOX REF −18, VOX COUP −18, VOX FX −10.

Le rumble est un Eb grave : il ne doit sonner que **sur la pédale Eb** (section 6), sinon il frotte contre la basse (le D de Bb7/D bat à environ 4 Hz contre l'Eb).

**Groupes** (sélectionner, puis Ctrl/Cmd+G) :
- `DRUMS` = CLAP, HATS, RIDE, PERC, CRASH (le kick reste à part). Glue Compressor (attaque 10 ms, release 0,2 s, 4:1, ≈ 2 dB, Soft Clip) → Auto Filter (pour la fermeture de Fire) ;
- `MUSIC` = BELL, ACID, PAD, ARP, LEAD. Glue Compressor 1 à 2 dB. Recommandé : un **Compressor en sidechain depuis le groupe VOX**, avec l'EQ de sidechain sur 1 à 4 kHz et 2 à 3 dB de réduction, pour que la musique s'efface derrière la voix ;
- `VOX` = VOX REF, VOX COUP, VOX FX, CHANT CHOP.

**Sidechain** : sur chaque Compressor concerné, déplie la section Sidechain (bouton ▸ de la barre de titre), active le bouton **Sidechain**, choisis **Audio From : KICK** (Post FX), puis règle le seuil pour la réduction indiquée.

**Option « Memory »** : sur `MUSIC`, un Audio Effect Rack avec **une** macro qui pilote ensemble Redux, Erosion, un Auto Filter LP et un Chorus-Ensemble lent. La macro est haute (son usé) dans l'Intro et Smoke, descend progressivement jusqu'à **0 %** (hi-fi) exactement au drop de la mesure 177, puis remonte dans Embers et l'Outro. Le morceau fait le point au sommet, puis s'estompe.

---

## 6. Automations à dessiner

| Mesures | Piste | Automation |
|---|---|---|
| 1–8 | KICK, envoi C (rumble) | coupé |
| 9–62 | KICK, envoi C | −6 dB (pédale Eb) |
| 63–80 | KICK, envoi C | coupé : la basse quitte Eb |
| 81–94 | KICK, envoi C | −6 dB |
| 95–112 | KICK, envoi C | coupé |
| 113–142 | KICK, envoi C | −3 dB (Fire) |
| 143–224 | KICK, envoi C | coupé |
| 225–240 | KICK, envoi C | −6 dB |
| 241–256 | KICK, envoi C | coupé (mix-out propre) |
| 9–16 | HATS | Auto Filter HP 600 Hz → 200 Hz |
| 33–41 | PAD | fondu d'entrée (le volume monte sur 8 mesures) |
| 33–64 | PAD | cutoff ≈ 600 Hz (drone) |
| 65–80 | PAD | cutoff 800 Hz → 2 kHz (ouvert à partir de 73) |
| 81–112 | PAD | cutoff ≈ 1,2 kHz (Procession), ≈ 2 kHz (Chant II) |
| 113–144 | PAD | cutoff ≈ 900 Hz |
| 145–160 | PAD | cutoff ≈ 4 kHz |
| 161–176 | PAD | cutoff ≈ 3 kHz |
| 177–208 | PAD | cutoff ≈ 6 kHz |
| 209–240 | PAD | cutoff ≈ 4 kHz, puis ≈ 1,5 kHz à partir de 225 |
| 41–64 | ACID | cutoff 15 % → 40 % |
| 65–72 | VOX FX | passe-bande qui s'ouvre progressivement |
| 105–112 | ACID | cutoff ≈ 20 % (teaser) |
| 109–112 | LEAD | filtre fermé (LP ≈ 900 Hz) : on devine la mélodie |
| 113, temps 1–2 | VOX REF | throw du Bb tenu qui finit le refrain 2 : Dry/Wet du Delay en insert de 0 à 100 % (feedback ≈ 60 %), puis retour à 0 % avant 114.1. Le retour B DELAY ne bouge pas |
| 113–140 | ACID | cutoff 30 % → 70 % (une variation de motif toutes les 8 mesures est déjà écrite) |
| 141–144 | DRUMS | Auto Filter LP 20 kHz → 300 Hz ; ACID cutoff → 10 % |
| 173–176 | CLAP | Transpose du Simpler du pad D#1 0 → +7 demi-tons, Auto Filter HP 200 Hz → 1,5 kHz |
| 176, temps 4 | instruments | **silence** (déjà dans le MIDI) : seules la levée de la voix (VOX REF, 176.4) et les queues de réverb sonnent avant le drop |
| 177–192 | LEAD | cutoff 50 % → 100 % |
| 185–208 | ACID | cutoff 25 % → 60 % |
| 225–232 | ACID | cutoff → 0 % (puis plus d'acid) |

Le PAD de l'Outro descend déjà tout seul (vélocité 80, puis 55 à partir de 233). Les 32 premières mesures et la section Drums (241–256) restent **sans automation de volume**, pour un mix-in et un mix-out stables.

---

## 7. Mix, master, export

- Garde la voix 2 à 3 dB au-dessus du groupe MUSIC. Les volumes de départ mettent déjà la passe filtrée de Chant I (VOX FX, −10 dB) environ 6 dB sous les refrains pleins (VOX REF, −4 dB) ; ajuste à l'oreille.
- Tout ce qui est sous 120 Hz reste mono. Le kick et la basse ne partent jamais ensemble ; avec un kick court, ils ne se chevauchent pas non plus.
- **Master** : EQ Eight (HP 25 Hz, +1 dB vers 10 kHz) → Glue Compressor (2:1, attaque 30 ms, release auto, 1 à 2 dB) → Saturator (Soft Sine, Drive 1,5 dB, Dry/Wet 50 %) → **Limiter** (mode True Peak, plafond −0,5 dB).
- Cibles : environ **−8 LUFS** intégrés, Rois vers −6,5 LUFS à court terme. Garde le contraste : Clairière vers −14 LUFS, Fire vers −7.
- **Export** : File > Export Audio/Video, WAV 24 bits, 44,1 ou 48 kHz. Avant : `CHORD MAP` et `REF ORIGINAL` désactivées, `TEMP` supprimée. Fais aussi une version sans limiteur, crêtes à −6 dBFS, pour un mastering ultérieur. Tag : 145 BPM, 2A.

---

## 8. Carte de l'arrangement

La même carte existe en version interactive : `carte.html`.

| Repère | Mesures | Long. | Début | Ce qui se passe |
|---|---|---|---|---|
| 01 Intro | 1–32 | 32 | 0:00,0 | Mix-in DJ. Kick seul (1–8), puis rumble et charleston en doubles (9), ouverte, rim en 5 et basse en contretemps sur Eb (17), clap et cloche en 3 (25). Mesure 32 : trou de kick et chop inversé |
| 02 Smoke | 33–64 | 32 | 0:53,0 | Drone Eb en quinte à vide. La basse roule, l'acid entre en 41, les toms en 49, les chops lointains en 49, 53, 57, 59, 61, 63, la ride en 57. **63–64 : premier aperçu de la grille du refrain** |
| 03 Chant I | 65–80 | 16 | 1:45,9 | Refrain 1, deux fois : filtré « depuis une autre pièce », puis plein en 73. Pas d'acid sur toute la section (il revient en 105), pas de clap avant 73 |
| 04 Procession | 81–96 | 16 | 2:12,4 | Respiration instrumentale : pédale Eb, couleurs Cb/Eb et Db/Eb, chops en 81, 85, 89, 93. Roulement de clap en 96 |
| 05 Chant II | 97–112 | 16 | 2:38,9 | Refrain 2, deux fois. La ride et les toms reviennent ; l'acid joue les accords dès 105 ; teaser du lead en 109 |
| 06 Fire | 113–144 | 32 | 3:05,4 | 32 mesures sans voix : l'acid change de motif toutes les 8 mesures sur Ebm et Cb/Eb, le Bb tenu du refrain 2 et son écho en 113, chops en 117, 121, 129, 137, chop inversé en 128. Fermeture du filtre en 141–144, **grille du refrain en 143–144** pour amener le couplet |
| 07 Clairière | 145–160 | 16 | 3:58,3 | **Le premier Eb majeur du morceau.** Plus de kick ; couplet 2 intime, nappe ouverte, arpège en 3, rim très bas, charleston à partir de 153, lead tenu en 157–160 |
| 08 Pont Rise | 161–176 | 16 | 4:24,8 | Pont joué deux fois : kick en noires (161–174, coupé en 175–176), basse en contretemps puis roulement (169), riser de 8 mesures, clap qui monte de +7, **un temps de silence** en 176.4 sous la levée de la voix |
| 09 Rois | 177–208 | 32 | 4:51,3 | Le sommet : refrains finaux, tout l'orchestre, réponses du lead (177–192) ; acid sur les accords à partir de 185 ; à partir de 193, phrase entière du lead à l'octave et arpège verrouillé |
| 10 Embers | 209–224 | 16 | 5:44,3 | Couplet 1 en Eb majeur, kick présent : l'apaisement entre deux feux |
| 11 Outro | 225–240 | 16 | 6:10,8 | Retour au drone Eb, dernière note de l'original gelée (225), chops qui s'éloignent (229, 233, 237). L'acid se ferme, la basse repasse en contretemps (233) |
| 12 Drums | 241–256 | 16 | 6:37,2 | Mix-out DJ : batterie seule, clap coupé à partir de 249, kick seul sur la dernière mesure |

### Grille harmonique
| Passage | Accords |
|---|---|
| Refrain (Chant I, Chant II, Rois, et les mesures 63–64, 95–96, 143–144) | \| Ebm Abm7 \| Db Bb7/D \| × 4, deux accords par mesure |
| Couplet (Clairière, Embers) | \| Eb \| Bb \| Bb7/D \| Eb \| Ab \| Eb/G \| Fm7 \| Bb \| × 2 |
| Pont Rise | \| Cb \| Gb \| Bb/D \| Gm \| Db \| Bbm \| Bbsus4 \| Bb \| × 2 |
| Procession 81–92 | \| Ebm \| Ebm \| Cb/Eb \| Db/Eb \| × 3, puis Ebm Ebm, puis la grille du refrain |
| Fire 129–140 | \| Ebm \| Ebm \| Cb/Eb \| Cb/Eb \| × 3, puis Ebm Ebm, puis la grille du refrain |
| Drones (Smoke, Fire 113–128, Outro) | Eb en quinte à vide, sur la pédale Eb1 |

Abm7 est joué **sans sa tierce** dans la nappe. Sur le disque, la tierce (Cb ou C) n'est pas nette, et un Cb juste au-dessus du Bb3 de la cloche (B3, MIDI 71) frotterait d'un demi-ton. La voix, le lead et l'acid portent la couleur.

---

## 9. Maquette complète avec ta voix
`tools/assemble.py` assemble une maquette complète : l'instru de la pré-écoute et ta voix isolée, étirée à 145 BPM sans changer sa hauteur, posée selon le tableau de 3.4, avec chops, throws et ducking de la musique sous la voix. C'est une référence d'écoute, pas le son final.

```
python3 tools/assemble.py --vocal voix.wav --bar1 1.11 --orig-bpm 115 --out ../maquette --skip-final-note
```

`--bar1` est l'instant du premier temps de la mesure 1 dans le fichier de voix (1,11 s pour la version de 2009). `--skip-final-note` écarte la dernière note de l'original quand ce n'est ni un Eb ni un Bb. Ne mets jamais la maquette ni la voix dans ce dépôt : elles contiennent l'enregistrement original.

---

## 10. Variante « Re-Pitch » (sol mineur)
Accélérer la voix en mode **Re-Pitch** de 115,2 à 145 BPM la monte de **+3,98 demi-tons** (Eb mineur devient **sol mineur**) : c'est le son « sped-up » des bootlegs. Pour cette version :

```
python3 build.py --transpose 4
```

Le script crée un second projet `… [Gm] Project` et `MIDI [Gm]/`. Toutes les parties tonales sont transposées ; les notes de batterie ne bougent pas. Les voix se placent de la même façon, avec le mode Re-Pitch au lieu de Complex Pro. Trois réglages changent :
- **accordage** : en Re-Pitch, Live désactive le réglage de hauteur du clip, donc la correction de 3.3 est impossible. Si Tuner a lu environ −24 ct, mets un **Shifter** (mode Pitch, Fine +24 ct) sur les pistes VOX ; ou reste en Complex Pro avec Pitch +4 et +24 ct, Formants à 0 % pour le timbre « sped-up » ;
- **chops** : Transpose +4 demi-tons dans chaque Simpler. La dernière note (D1) doit être un G ou un D ;
- **kick et toms** : réaccorde-les de +4 demi-tons (corps en G, ≈ 49 ou 98 Hz) ; le rumble suit le kick.

---

## 11. Ce qui a été vérifié, et ce qui ne l'a pas été
**Vérifié automatiquement à chaque `python3 build.py`** :
- les sections se suivent, en multiples de 8, sur 256 mesures ;
- sous chaque passage chanté, la grille de l'edit est **celle de l'original, mesure pour mesure**, et chaque levée tombe sur la dominante ;
- la basse joue la basse de l'accord ; la nappe, l'arpège et la carte d'accords ne jouent que des notes de l'accord ;
- le lead a une note de l'accord sur chaque changement d'accord ; l'acid reste dans la gamme ;
- **aucun demi-ton ne frotte entre deux parties**, et aucune neuvième mineure entre parties tenues ;
- le sol naturel est absent avant la Clairière (le majeur est gardé en réserve) et le sol bémol est absent des passages en majeur ;
- les chops ne tombent que sur Ebm ;
- le silence de 176.4 est respecté ; basse et kick ne partent jamais ensemble ;
- côté set : sept contrôles structurels Live 12 (gzip, XML, identifiants, références, version), plus la cohérence des clips et des notes. Un set qui échoue ne remplace pas le précédent ;
- côté MIDI : relecture note à note.

**Relu par des vérificateurs indépendants** : les faits Live 12 de ce guide (contrôlés dans le manuel d'Ableton), l'arrangement, la structure XML du set et le texte.

**Non vérifié** :
- **l'ouverture dans Live lui-même** : aucun Live ici. Les pistes MIDI et les clips reprennent les formes du générateur de référence (sets signalés comme s'ouvrant dans Live 12) ; les pistes audio, retours, envois et repères reprennent celles de son second script (sets ouverts dans Live 12.4.16). Cinq formes n'ont encore jamais été ouvertes par personne : la piste désactivée (CHORD MAP), les envois sur des pistes MIDI, les retours sans device, les pistes audio vides mêlées aux pistes MIDI, et la numérotation unique des identifiants. Le set de secours n'en garde aucune ;
- les accords du **pont** : moins sûrs, mais le pont est instrumental, donc une erreur ne toucherait que les synthés ;
- l'accordage 440 ou 434 Hz pour le single de 2000 (voir 3.3) ; la version de 2009 mesure 440 Hz ;
- la fin de l'original (mesures 93–96) : si le disque ralentit ou conclut plus tôt, cale la fin de Rois à l'oreille.

---

## 12. Droits
Cet edit est un **bootleg pour usage DJ**. Paroles et musique sont de Gérard Presgurvic. L'enregistrement de 2000 appartient à Mercury / Universal Music France (Baxter / Double 6), et l'œuvre est déposée à la SACEM.
- **Le jouer en club** est couvert par la licence SACEM du lieu.
- **Le diffuser ou le vendre** (plateformes, téléchargement, label) demande l'accord de l'éditeur pour l'adaptation et du producteur pour l'utilisation de la voix.

Ce dossier ne contient aucune mélodie ni parole de l'original : la voix vient de ta copie.
