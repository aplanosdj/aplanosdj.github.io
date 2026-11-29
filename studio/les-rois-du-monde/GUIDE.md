# Les Rois du Monde — aplanos « Rituel Edit »

Guide de construction dans **Ableton Live 12**. Le set, les fichiers MIDI et la pré-écoute de ce dossier sont générés par `build.py`. Ce guide dit quoi charger sur chaque piste, comment poser la voix et quoi automatiser.

| | |
|---|---|
| Tempo | **145 BPM**, 4/4 (original : 115,2 BPM) |
| Tonalité | **Eb mineur** (Camelot 2A). Les couplets passent en **Eb majeur**, même tonique |
| Durée | **256 mesures = 7:03,7** |
| Voix | ta propre copie de l'original, étirée à 145 en **Complex Pro**, sans changer la hauteur |
| Version de Live | **12.3 ou plus récent** (le set est un document Live 12.3 ; 12.4 et Live 13 l'ouvrent) |

> Le set ne contient **aucun instrument ni effet** : les pistes, les clips MIDI, les repères, les retours et les volumes de départ sont prêts. Tu charges les sons (section 4). C'est voulu : écrire des devices Ableton sans les lire depuis ta propre installation fait planter Live.

---

## 1. Contenu du dossier

| Chemin | Rôle |
|---|---|
| `Les Rois du Monde (aplanos Rituel Edit) Project/Les Rois du Monde (aplanos Rituel Edit).als` | **Le set principal** : 16 pistes MIDI, 4 pistes audio vides (voix et référence), 3 retours, 12 repères de section |
| `… (secours, MIDI seul).als` | Version minimale : les 16 pistes MIDI seulement, sans retours, sans pistes audio, sans repères. À ouvrir si le set principal refuse de s'ouvrir |
| `MIDI/00 MULTIPISTE (toutes les parties).mid` | Toutes les parties dans un fichier MIDI type 1, avec tempo et marqueurs |
| `MIDI/01 KICK.mid` … `MIDI/16 CHORD MAP.mid` | Une partie par fichier, toutes calées sur la mesure 1 |
| `preview/Les Rois du Monde - preview.mp3` | Pré-écoute **sans voix**, sons de synthèse bruts : pour entendre la structure, pas le son final |
| `preview/… extrait 145-208.mp3` | Extrait Clairière, Pont Rise, Rois (1:46) |
| `build/song_map.json` | Carte complète (sections, accords mesure par mesure, plan des voix) |
| `build.py`, `tools/` | Le générateur. `python3 build.py` reconstruit tout et refait toutes les vérifications |

---

## 2. Ouvrir le set

1. **Enregistre et ferme ton set en cours** : un fichier mal formé peut faire planter Live au lieu d'afficher un message.
2. Ouvre `Les Rois du Monde (aplanos Rituel Edit).als`. Live 12.4 te proposera **Enregistrer sous** pour mettre le set à jour : accepte, dans le même dossier Project.
3. Vérifie : 145 BPM, 12 repères dans la barre des repères (01 Intro … 12 Drums), et la piste `CHORD MAP` est désactivée (bouton d'activation éteint) : c'est voulu.

**Si le set ne s'ouvre pas** (message « corrupt » ou plantage) :
- note le message exact. Ouvre ensuite `… (secours, MIDI seul).als`. Il utilise uniquement des éléments déjà ouverts avec succès dans Live 12.4 par le projet dont le générateur est adapté ;
- si celui-ci échoue aussi : nouveau set, tempo **145**, puis glisse `MIDI/00 MULTIPISTE (toutes les parties).mid` dans l'Arrangement à la mesure 1. Live crée normalement une piste par partie (comportement documenté pour les fichiers MIDI type 1 ; à vérifier sur ta version). À défaut, glisse les fichiers `01` à `16` un par un sur 16 pistes MIDI, tous à la mesure 1.

Dans les trois cas, les notes sont identiques : `build.py` relit le MIDI et le compare note à note.

---

## 3. Préparer la voix

### 3.1 Obtenir la voix seule
- **Live 12.3+ Suite** : glisse l'original (single de 3:26) sur la piste `REF ORIGINAL`. Clic droit sur le clip, **Separate Stems to New Audio Tracks**, coche **Vocals** seulement, mode **High Quality**. La séparation n'est pas disponible dans Standard et Intro.
- **Standard / Intro** : utilise un a cappella propre, ou sépare la voix avec un autre outil.
- Attention à la version : l'original de 2000 (single 3:26) n'est pas l'enregistrement de 2010 « Les Enfants de Vérone ». Les minutages ci-dessous valent pour le single 3:26 ; la version numérique « L'intégrale » (3:22) place la voix environ 2 s plus tôt.

### 3.2 Caler la voix sur sa propre grille (115,2 BPM)
1. Clip de voix sélectionné, **Warp** activé, mode **Complex Pro** (Formants 100 %, Envelope 128 ; essaie 64 si les consonnes bavent).
2. Trouve le premier temps fort de l'original, à environ **0:00,99** (le premier mot du couplet tombe sur la mesure 9, à **0:17,7**). Clic droit sur ce transitoire, **Set 1.1.1 Here**.
3. Dans le champ **Seg. BPM** du clip, tape **115.2**. La mesure N de l'original coïncide alors avec la mesure N du clip.
4. Contrôle : la mesure 25 du clip doit tomber sur le début du refrain 1 (0:51,0), la 65 sur les refrains finaux (2:14,3), la 89 sur le dernier refrain (3:04,3). Si ça glisse, ajoute un warp marker sur ces débuts de section.

### 3.3 Accordage (à faire une fois)
Mets **Tuner** sur la voix séparée. Une mesure directe donne A = 440 Hz ; une base de données d'analyse audio donne 434 Hz. Si Tuner lit environ **−24 cents** de façon stable, règle le **Detune** des clips de voix à **+24 ct** pour les aligner sur les synthés (accordés à 440).

### 3.4 Placer les voix : la méthode des copies décalées
Le tempo du set (145) et la grille de 115,2 du clip gardent les mesures intactes : il suffit de **décaler une copie du clip entier** pour que la mesure de l'original tombe sur la bonne mesure de l'edit, puis de ne garder que la région utile.

« Décalage +40 » veut dire : poser le début (1.1.1) de la copie sur la mesure 41 de l'edit. Chaque région **commence 1 temps avant** la mesure d'entrée (temps 4 de la mesure précédente) pour garder les levées chantées. Toutes ces levées tombent sur l'accord de dominante (Bb ou Bb7/D), comme dans l'original : c'est vérifié par `build.py`.

| Piste | Régions à garder (mesures de l'edit) | Source (mesures de l'original) | Décalage | Rôle |
|---|---|---|---|---|
| `VOX FX` | 64.4 → 72.4 | refrain 1 (25–32) | **+40** | Chant I, passe 1 : passe-bande, comme une autre pièce |
| `VOX REF` | 72.4 → 81.1 | refrain 1 (25–32) | **+48** | Chant I, passe 2 : pleine |
| `VOX REF` | 96.4 → 104.4 | refrain 2 (49–56) | **+48** (même copie) | Chant II, passe 1 |
| `VOX REF` | 104.4 → 113.1 | refrain 2 (49–56) | **+56** | Chant II, passe 2 : throws de delay |
| `VOX COUP` | 144.4 → 161.1 | couplet 2 (33–48) | **+112** | Clairière, le premier Eb majeur du morceau |
| `VOX REF` | 176.4 → 209.1 | refrains finaux (65–96) | **+112** (même copie) | Rois, le sommet |
| `VOX COUP` | 208.4 → 225.1 | couplet 1 (9–24) | **+200** | Embers |

Points d'attention :
- Entre deux passes sur la même piste, la passe 1 s'arrête au **temps 4** de sa dernière mesure et la passe 2 démarre à ce même temps 4, sur une région à elle. Ajoute un fondu de 10 ms à la jonction.
- **Supprime tout le reste** de chaque copie. En particulier : rien entre 81 et 96 (Procession instrumentale), rien entre 161 et 176 (sous le pont de l'edit, la voix du refrain 2 de l'original jurerait), et coupe les refrains finaux **à la fin de la mesure 208** (la note finale de l'original sert plus loin, voir 3.5).
- **En cas de doute sur une levée**, écoute en solo `VOX` + `CHORD MAP` (réactive la piste) : la carte d'accords joue la grille exacte sous la voix.

### 3.5 Les chops (piste `CHANT CHOP`, Drum Rack)
Charge un **Drum Rack vide** et glisse trois petits clips audio, après Consolidate (Ctrl/Cmd+J), sur ces pads :
- **C1** : le **chop**, soit l'original mesure **25**, temps 1–2 (≈ 0:51,0 → 0:52,0) : la moitié Ebm de la première mesure du refrain. Simpler en Warp, Complex Pro, même Detune que la voix ;
- **C#1** : le même chop **inversé** (bouton **Rev** du clip avant de consolider), pour les montées des mesures 32 et 128 ;
- **D1** : la **note finale** de l'original (mesure 97, ≈ 3:21), 2 à 4 mesures. Elle sonne à la mesure 225 sur le drone Eb : gèle-la dans une réverb longue. Si cette note n'est pas un Eb ou un Bb, déplace-la ou supprime-la.

Les chops ne tombent que sur des mesures Ebm ou sur le drone : c'est vérifié par `build.py`.

---

## 4. Les pistes une par une

Notation des notes : celle de Live (**C3 = 60**). Les volumes de départ sont dans le set : ce sont des points de départ, à rééquilibrer une fois les sons chargés. **Suite seulement** : Wavetable, Operator, Meld, Echo, Hybrid Reverb, Roar. Une alternative Standard est donnée à chaque fois.

### Batterie (un Drum Rack par piste)
Charge sur chaque piste un kit 909 de la Core Library, ou un Drum Rack vide avec tes samples sur les pads indiqués. Les notes suivent le placement standard (kick C1, clap D#1, charleston fermée F#1, ouverte A#1…). Si ton kit diffère, glisse le son voulu sur le pad indiqué.

| Piste | Pads | Son | Traitement |
|---|---|---|---|
| `KICK` | C1 | kick 909 ou kick techno long, accordé pour que le corps sonne Eb (≈ 39/78 Hz) | Saturator (Analog Clip, Drive ≈ 4 dB) → EQ Eight (HP 28 Hz, +2 dB à 60 Hz, −3 dB à 300 Hz). Envoi C (Rumble) déjà à −6 dB. C'est la source de tous les sidechains |
| `CLAP` | D#1 | clap 909 + une couche courte | Envoi A déjà à −16 dB. Pont 173–176 : Transpose du pad de 0 à +7 demi-tons |
| `HATS` | F#1 fermée, A#1 ouverte | 909 CH / OH, **même Choke Group** | CH : EQ HP 300 Hz, un peu de Redux à partir de Fire. OH : Saturator léger |
| `RIDE` | D#2 | ride 909 | EQ HP 500 Hz, Auto Pan-Tremolo lent et léger |
| `PERC` | C#1 rim, A1 / B1 / D2 toms | rim + toms 808/909, toms accordés vers Eb | Toms : Saturator 3 dB → Delay 3/16 ping-pong 12 %. Rim : EQ HP 400 Hz |
| `CRASH` | C#2 | crash 909 | Envoi A −14 dB |

Le **rim** tourne en cycle de 5 doubles-croches et la **cloche** en cycle de 3, en continu sur toute la durée. Ces polyrythmes donnent la texture hypnotique : ne quantifie pas ces pistes.

### Basses et acid
**`ROLL BASS`** (mono, Eb1 à Ab1) : roulement sur les doubles 2-3-4 de chaque temps, jamais en même temps que le kick.
- **Drift** : Osc 1 Triangle (Shape ≈ 30 %), Osc 2 Saw une octave en dessous (≈ 25 %), filtre LP Type II ≈ 380 Hz, Res ≈ 15 %, Env 2 → cutoff (decay ≈ 160 ms), Env 1 decay ≈ 200 ms, sustain ≈ 30 %, voix **Mono**.
- Saturator (Warm Tube, ≈ 6 dB) → EQ Eight (HP 30 Hz) → **Compressor en sidechain depuis KICK** (4:1, attaque 1 ms, release ≈ 90 ms, environ 6 dB de réduction) → Utility (Bass Mono 120 Hz).

**`ACID`** (ligne 303) : les notes « slide » durent un peu plus d'une double-croche et chevauchent la suivante : c'est ce chevauchement qui déclenche le glissé.
- **Drift** : Osc 1 Saw seul, LP Type II, cutoff ≈ 450 Hz, **Res ≈ 70 %**, Env 2 → cutoff (decay ≈ 140 ms), vélocité → quantité d'Env 2 (accents à 127), voix **Mono**, Glide ≈ 55 ms. Suite : Wavetable (Basic Shapes, saw), même enveloppe.
- Saturator (Digital Clip, Drive ≈ 12 dB, Dry/Wet 70 %). Suite : Roar. → **Auto Filter** (LP 24, le cutoff s'automatise, section 6) → Delay 3/16 ping-pong 35 % (Suite : Echo) → Compressor en sidechain depuis KICK (≈ 3 dB).

### Harmonie
**`PAD`** : drones en quinte à vide (Eb-Bb-Eb, sans tierce) et accords tenus.
- Suite : **Wavetable**, unisson 4 voix, LP 24 ≈ 1,5 kHz, attaque ≈ 900 ms, release ≈ 2,5 s.
- Standard : **Drift** en Poly, Osc 1 et Osc 2 Saw légèrement désaccordés, LP ≈ 1,5 kHz, LFO lent → cutoff, Env 1 avec attaque ≈ 900 ms et release ≈ 2,5 s.
- Chorus-Ensemble (Ensemble, 50 %) → Auto Filter (cutoffs par section, section 6) → Compressor en sidechain depuis KICK (3:1, ≈ 5 dB, **à couper dans la Clairière**) → Utility (Width 140 %).

**`ARP`** : arpège en doubles-croches. Dans la Clairière et le Pont, il tourne en cycle de 3 contre la mesure ; il se « verrouille » en motifs de 8 à partir de la mesure 193.
- **Drift** : Osc 1 Pulse (Shape ≈ 40 %), Osc 2 Saw une octave au-dessus (≈ 30 %), LP Type II ≈ 1,2 kHz, Env 2 → cutoff (decay ≈ 220 ms, sustain 0), Poly.
- Delay 3/16 ping-pong 40 % → EQ HP 250 Hz. Envois A et B déjà ouverts.

**`LEAD`** : contre-chant en supersaw, écrit sur la grille du refrain. Teaser filtré aux mesures 109–112, quatre notes tenues en fin de Clairière (Eb5 puis D5), réponses sur les mesures 5–8 de chaque phrase de 8 entre 177 et 192, puis la phrase entière doublée à l'octave entre 193 et 208.
- Suite : **Wavetable**, Saw, unisson 8 voix ≈ 35 %, Osc 2 Saw une octave en dessous, LP 24 ≈ 5 kHz, attaque 20 ms, release 600 ms, Glide 30 ms.
- Standard : **Drift** en mode **Unison**, Saw, LP ≈ 5 kHz, mêmes enveloppes, puis Chorus-Ensemble et Utility (Width 150 %).
- EQ (HP 200 Hz, −2 dB vers 3 kHz pour laisser la place à la voix) → Compressor en sidechain depuis KICK (≈ 4 dB) → Delay 1/4 pointée 20 %.

**`BELL`** : une seule note, **Bb3**, commune à tous les accords du morceau, en cycle de 3 doubles-croches ; doublée à l'octave dans Rois.
- Suite : **Operator**, porteuse sinus, modulateur au rapport 3,5 (Coarse 3, Fine 500), decay court. Standard : Simpler avec un one-shot métallique court, ou Drift avec deux sinus et une enveloppe courte.
- Auto Filter passe-bande ≈ 2 kHz, LFO très lent sur la fréquence → Delay 3/16 ping-pong.

### Effets
**`RISER`** : **Drift** avec **Noise** seul (oscillateurs coupés), LP. Dans chaque clip, dessine une **enveloppe de clip** sur le cutoff :
- montées (Eb3) : 200 Hz → 12 kHz ;
- descente des mesures 141–143 (Eb2) : 12 kHz → 200 Hz.

Ajoute un Auto Filter HP qui monte en parallèle et un Utility dont la Width passe de 0 à 150 %.

**`IMPACT`** (mesures 145 et 177) : **Drift**, sinus, Env 2 → **pitch** très court (+24 demi-tons vers 0 en ≈ 600 ms), queue de réverb de 3 s.

**`CHORD MAP`** (désactivée) : la grille exacte, en accords plaqués. Mets-y n'importe quel piano et réactive-la pour vérifier un calage de voix. Elle reste coupée à l'export.

### Pistes audio
- **`VOX REF`** (refrains), **`VOX COUP`** (couplets), **`VOX FX`** (passe filtrée) :
  - EQ Eight (HP 150 Hz, −3 dB à 350 Hz, +2 dB au-dessus de 8 kHz) → Compressor (4:1, attaque 5 ms, release 60 ms, 4 à 6 dB) → Saturator (Warm Tube, 2 dB, 30 % de mix) ;
  - sur `VOX FX`, ajoute un Auto Filter **passe-bande** à ≈ 1,2 kHz (Q ≈ 0,8) qui s'ouvre sur les mesures 65–72 ;
  - si le stem laisse passer l'orchestre sous 200 Hz, ajoute un Gate ou monte le HP.
- **`REF ORIGINAL`** : l'original entier, calé comme la voix (section 3.2), pour vérifier les alignements. Coupe-le avant l'export.

---

## 5. Retours, groupes et sidechains

| Retour | Chaîne |
|---|---|
| `A REVERB` | Reverb ≈ 1,8 à 3 s, Hi Cut ≈ 8 kHz, EQ HP 250 Hz (Suite : Hybrid Reverb) |
| `B DELAY` | Delay 3/16 ping-pong, feedback ≈ 40 %, EQ HP 300 Hz, LP 5 kHz (Suite : Echo) |
| `C RUMBLE` | Reverb (Decay ≈ 3,5 s, Size 60, **Dry/Wet 100 %**) → EQ Eight (LP 160 Hz pente raide, HP 30 Hz) → Saturator (≈ 8 dB) → Compressor **en sidechain depuis KICK** (10:1, attaque 0,1 ms, release 120 ms, environ 12 dB) → Utility (mono) |

Les envois de départ sont déjà réglés dans le set. Le kick n'envoie que vers C, les autres pistes vers A et B.

**Groupes** (sélectionner, puis Ctrl/Cmd+G) :
- `DRUMS` = CLAP, HATS, RIDE, PERC, CRASH (le kick reste à part). Glue Compressor (attaque 10 ms, release 0,2 s, 4:1, ≈ 2 dB, Soft Clip) → Auto Filter (pour la fermeture de Fire) ;
- `MUSIC` = BELL, ACID, PAD, ARP, LEAD. Glue Compressor 1 à 2 dB. Optionnel : un **Compressor en sidechain depuis le groupe VOX**, avec l'EQ de sidechain sur 1 à 4 kHz et 2 à 3 dB de réduction, pour que la musique s'efface derrière la voix ;
- `VOX` = VOX REF, VOX COUP, VOX FX, CHANT CHOP.

**Sidechain** : sur chaque Compressor concerné, ouvre la section Sidechain, choisis **Audio From : KICK**, puis règle le seuil pour la réduction indiquée.

**Option « Memory »** : sur `MUSIC`, un Audio Effect Rack avec un macro qui pilote ensemble Redux, Erosion, un Auto Filter LP et un Chorus-Ensemble lent. Le son est usé dans l'Intro, Smoke et l'Outro, revient à **0 %** (hi-fi) exactement au drop de la mesure 177, puis se réabîme dans Embers et l'Outro. Le morceau fait alors le point, puis s'estompe.

---

## 6. Automations à dessiner

| Mesures | Piste | Automation |
|---|---|---|
| 1–8 | C RUMBLE (envoi du KICK) | coupé, puis −6 dB à partir de 9 |
| 9–16 | HATS | Auto Filter HP 600 Hz → 200 Hz |
| 33–41 | PAD | fondu d'entrée (le volume monte sur 8 mesures) |
| 41–64 | ACID | cutoff 15 % → 40 % |
| 65–72 | VOX FX | passe-bande qui s'ouvre progressivement |
| 105–112 | ACID | cutoff ≈ 20 % (teaser) |
| 109–112 | LEAD | filtre fermé (LP ≈ 900 Hz) : on devine la mélodie |
| 112, temps 4 | VOX REF → B DELAY | throw de la dernière syllabe (envoi ouvert d'un coup, feedback ≈ 70 %), puis feedback ramené sous 30 % avant 113.2 pour que la traîne ne déborde pas sur le drone |
| 113–140 | ACID | cutoff 30 % → 70 % (une variation de motif toutes les 8 mesures est déjà écrite) |
| 113–144 | C RUMBLE | envoi à −3 dB |
| 141–144 | DRUMS | Auto Filter LP 20 kHz → 300 Hz ; ACID cutoff → 10 % |
| 145–160 | PAD | ouvert (LP ≈ 4 kHz), sidechain coupé |
| 161–176 | C RUMBLE | envoi coupé (pont sans rumble) |
| 173–176 | CLAP | Transpose du pad 0 → +7 demi-tons, Auto Filter HP 200 Hz → 1,5 kHz |
| 176, temps 4 | tout | **silence** (déjà dans le MIDI) : seules les queues de réverb sonnent avant le drop |
| 177–192 | LEAD | cutoff 50 % → 100 % |
| 177–208 | C RUMBLE | envoi à −3 dB |
| 185–208 | ACID | cutoff 25 % → 60 % |
| 225–232 | ACID | cutoff → 0 % (puis plus d'acid) |
| 225–240 | PAD | descente de ≈ −1 dB par mesure à partir de 233 |

Les premières et dernières 32 mesures restent **sans automation de volume**, pour un mix-in et un mix-out stables.

---

## 7. Mix, master, export

- La voix est 2 à 3 dB au-dessus du groupe MUSIC. Utility par section : Chant I passe 1 à −4 dB, Rois à 0 dB.
- Tout ce qui est sous 120 Hz reste mono. Le kick et la basse ne se chevauchent jamais : la basse joue entre les coups.
- **Master** : EQ Eight (HP 25 Hz, +1 dB vers 10 kHz) → Glue Compressor (2:1, attaque 30 ms, release auto, 1 à 2 dB) → Saturator (Soft Sine, 1,5 dB, 50 %) → **Limiter** (mode True Peak, plafond −0,5 dB).
- Cibles : environ **−8 LUFS** intégrés, Rois vers −6,5 LUFS à court terme. Garde le contraste : Clairière vers −14 LUFS, Fire vers −7.
- **Export** : File > Export Audio/Video, WAV 24 bits, 44,1 ou 48 kHz. Fais aussi une version sans limiteur à −6 dBFS pour un mastering ultérieur. Tag : 145 BPM, 2A.

---

## 8. Carte de l'arrangement

| Repère | Mesures | Long. | Début | Ce qui se passe |
|---|---|---|---|---|
| 01 Intro | 1–32 | 32 | 0:00,0 | Mix-in DJ. Kick et rumble seuls (1–8), puis CH en doubles (9), OH, rim en 5, basse en contretemps sur Eb (17), clap et cloche en 3 (25). Mesure 32 : trou de kick et chop inversé |
| 02 Smoke | 33–64 | 32 | 0:53,0 | Drone Eb en quinte à vide. La basse roule, l'acid entre en 41, les chops lointains en 49, 53, 57, 59, 61, 63, la ride en 57. **63–64 : premier aperçu de la grille du refrain** |
| 03 Chant I | 65–80 | 16 | 1:45,9 | Refrain 1, deux fois : filtré « depuis une autre pièce », puis plein en 73. Pas d'acid, pas de clap jusqu'à 73 |
| 04 Procession | 81–96 | 16 | 2:12,4 | Respiration instrumentale : pédale Eb, couleurs Cb/Eb et Db/Eb, chops en 81, 85, 89, 93. Roulement de clap en 96 |
| 05 Chant II | 97–112 | 16 | 2:38,9 | Refrain 2, deux fois. La ride et les toms reviennent ; l'acid sur les accords dès 105 ; teaser du lead en 109 |
| 06 Fire | 113–144 | 32 | 3:05,4 | 32 mesures sans voix : l'acid change de motif toutes les 8 mesures sur Ebm / Cb-sur-Eb. Fermeture du filtre en 141–144, **grille du refrain en 143–144** pour amener la levée du couplet |
| 07 Clairière | 145–160 | 16 | 3:58,3 | **Le premier Eb majeur du morceau.** Plus de kick ; couplet 2 intime, nappe ouverte, arpège en 3, rim très bas, CH à partir de 153 |
| 08 Pont Rise | 161–176 | 16 | 4:24,8 | Pont joué deux fois : kick en noires, basse en contretemps, puis roulement, riser de 8 mesures, clap qui monte de +7, **un temps de silence** en 176.4 |
| 09 Rois | 177–208 | 32 | 4:51,3 | Le sommet : refrains finaux, tout l'orchestre, réponses du lead, puis à partir de 193 la phrase entière à l'octave, arpège verrouillé, acid sur les accords |
| 10 Embers | 209–224 | 16 | 5:44,3 | Couplet 1 en Eb majeur, kick présent : l'apaisement entre deux feux |
| 11 Outro | 225–240 | 16 | 6:10,8 | Retour au drone Eb, note finale de l'original gelée, chops qui s'éloignent. L'acid se ferme, la basse repasse en contretemps |
| 12 Drums | 241–256 | 16 | 6:37,2 | Mix-out DJ : batterie seule, kick seul sur la dernière mesure |

### Grille harmonique
| Passage | Accords |
|---|---|
| Refrain (Chant I, Chant II, Rois, et les mesures 63–64, 95–96, 143–144) | \| Ebm Abm7 \| Db Bb7/D \| × 4, deux accords par mesure |
| Couplet (Clairière, Embers) | \| Eb \| Bb \| Bb7/D \| Eb \| Ab \| Eb/G \| Fm7 \| Bb \| × 2 |
| Pont Rise | \| Cb \| Gb \| Bb/D \| Gm \| Db \| Bbm \| Bbsus4 \| Bb \| × 2 |
| Procession 81–92 | \| Ebm \| Ebm \| Cb/Eb \| Db/Eb \| × 3, puis Ebm Ebm, puis la grille du refrain |
| Fire 129–140 | \| Ebm \| Ebm \| Cb/Eb \| Cb/Eb \| × 3, puis Ebm Ebm, puis la grille du refrain |
| Drones (Smoke, Fire 113–128, Outro) | Eb en quinte à vide, sur la pédale Eb1 |

Abm7 est joué **sans sa tierce** dans la nappe : sur le disque, la tierce (Cb ou C) n'est pas nette, et un Cb3 frotterait d'un demi-ton contre la cloche en Bb3. La voix, le lead et l'acid portent la couleur.

---

## 9. Variante « Re-Pitch » (sol mineur)
Accélérer la voix en mode **Re-Pitch** de 115,2 à 145 BPM la monte presque exactement de **+4 demi-tons** (Eb mineur devient **sol mineur**). C'est le son « sped-up » des bootlegs. Pour cette version :

```
python3 build.py --transpose 4
```

Le script crée un second projet `… [Gm] Project` et `MIDI [Gm]/` : toutes les parties tonales sont transposées, la batterie ne bouge pas. Les voix se placent de la même façon, avec le mode Re-Pitch au lieu de Complex Pro.

---

## 10. Ce qui a été vérifié, et ce qui ne l'a pas été
**Vérifié automatiquement à chaque `python3 build.py`** :
- les sections se suivent, en multiples de 8, sur 256 mesures ;
- sous chaque passage chanté, la grille de l'edit est **celle de l'original, mesure pour mesure**, et chaque levée tombe sur la dominante ;
- la basse joue la basse de l'accord, la nappe, l'arpège et la carte d'accords ne jouent que des notes de l'accord ;
- le lead a des notes de l'accord sur chaque changement d'accord ; l'acid reste dans la gamme ;
- **aucun demi-ton ne frotte entre deux parties**, et aucune neuvième mineure entre parties tenues ;
- le sol naturel est absent avant la Clairière (le majeur est gardé en réserve), le sol bémol est absent des passages en majeur ;
- les chops ne tombent que sur Ebm ;
- le silence de 176.4 est respecté, et basse et kick ne partent jamais ensemble ;
- côté set : sept contrôles structurels Live 12 (gzip, XML, identifiants, références, version), plus la cohérence des clips et des notes ;
- côté MIDI : relecture note à note.

**Non vérifié** :
- l'ouverture dans Live lui-même : aucun Live ici. Le set reprend des formes XML déjà ouvertes dans Live 12.4, mais seul ton Live peut le confirmer ;
- les accords du **pont** : moins sûrs, mais le pont est instrumental, donc une erreur ne toucherait que les synthés ;
- l'accordage 440 ou 434 Hz (voir 3.3) ;
- la fin de l'original (mesures 93–96) : si le disque ralentit ou conclut plus tôt, cale la fin de Rois à l'oreille.

---

## 11. Droits
Cet edit est un **bootleg pour usage DJ**. Les paroles et la musique sont de Gérard Presgurvic, l'enregistrement de 2000 appartient à Mercury / Universal Music France (Baxter / Double 6), et l'œuvre est déposée à la SACEM. Le jouer en club est couvert par la licence SACEM du lieu. Le **diffuser ou le vendre** (plateformes, téléchargement, label) demande l'accord de l'éditeur pour l'adaptation et du producteur pour l'utilisation de la voix. Aucune mélodie ni parole de l'original n'est contenue dans ce dossier : la voix vient de ta copie.
