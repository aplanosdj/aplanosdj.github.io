# Les Rois du Monde · aplanos Rave Edit · programme de production

Document de pilotage pour Claude Code + AbletonMCP, Live 12 Suite (12.4.16). Il remplace le « Rituel Edit » à 145 BPM, rejeté par AMG le 4 décembre 2026. Modèle fourni : Kruise_Kontrol, « Stay Tonight », appelé ici « le track B ». Version du document : 0.2.

## 0. Constat et cap

Retour d'AMG sur la première version : « les voix ne se fondent pas avec la musique, qui est en arrière-plan. Cela n'est pas du type trance rave 90 ». Les mesures comparées des deux fichiers donnent trois causes.

1. **La musique est trop faible et la voix est posée dessus.** Dans la v1, le bus des voix sortait 10 à 11 dB au-dessus du bus musique, et le master faisait 2 LU de moins que le track B.
2. **Il manque la matière trance.** Le lead de la v1 était un Wavetable à une seule voix (unisson coupé) : pas de supersaw. Ni hoover, ni stabs rave. Le charley off-beat était 11 dB sous celui du track B.
3. **Ni relief ni pompe.** Le break de la v1 n'était que 0,7 LU sous le drop (track B : 8,4 LU). La pompe faisait 5,1 dB en rampe (track B : 8,4 dB, carrée, calée sur la croche).

Cap : un edit hard trance / rave à 155 BPM, construit sur la structure et le profil de mix du track B, où le lead joue la mélodie du refrain et où la voix passe dans les mêmes effets et la même pompe que la musique.

## 1. Profil cible (mesuré sur le track B)

| Mesure | Track B | Rituel Edit (v1) | Cible Rave Edit |
|---|---|---|---|
| Tempo | 155,00 BPM, constant | 145 | 155 |
| Tonalité | fa mineur | mi♭ mineur | mi♭ mineur, voix à la hauteur d'origine |
| Longueur | 217 mesures, 5 min 37 | 256 mesures | 217 mesures |
| Loudness intégrée | −7,0 LUFS | 2 LU de moins | −7,5 à −7 LUFS |
| Drop, court terme | −5,9 LUFS (max −5,2) | | −6,5 à −6 LUFS |
| Break principal | −13,3 LUFS, creux à −16,5 : 8,4 LU sous le drop | 0,7 LU sous le drop | 6 à 8 LU sous le drop |
| Crête vraie | +0,9 dBTP (fichier écrêté) | | −0,3 dBTP, sans écrêtage |
| Kick | 61 Hz, long d'une croche (194 ms), beaucoup de médium et de clic | plus sourd : 11 dB de moins entre 250 Hz et 2 kHz | si♭1 (58 Hz, quinte de mi♭), 190 ms, clic présent |
| Basse | off-beat, une fondamentale par mesure, 69 à 104 Hz plus l'octave, 6 dB sous le kick | roulante | comme le track B |
| Pompe (150 Hz–2 kHz) | 8,4 dB, carrée, tenue jusqu'à la croche, remontée en 10 ms | 5,1 dB, en rampe | 8 dB, carrée |
| Charley off-beat | +7,1 dB au-dessus du temps (au-dessus de 7 kHz) | 11 dB trop bas | comme le track B |
| 20–60 Hz | −9,9 dB (réf. pleine bande) | 5,2 dB de trop | −10 dB |
| 60–250 Hz | −4,3 et −6,1 dB | 3 à 3,5 dB de trop peu | comme le track B |
| Stéréo | mono sous 120 Hz ; side/mid −11,6 dB au drop, −4,1 dB au break | | comme le track B |
| Fin de bloc | kick coupé une mesure entière toutes les 16 mesures, crash au retour | coupures d'un ou deux temps | une mesure entière |
| Montées | par paliers de 8 mesures ; les charleys sont le levier principal | | paliers + roulement de caisse (signature 90) |

## 2. Décisions

1. **155 BPM**, sans swing. Une mesure dure 1,548 s ; croche 194 ms ; croche pointée 290 ms.
2. **Mi♭ mineur, voix à sa hauteur d'origine.** La voix passe de 115,2 à 155 BPM (×1,35) sans changer de hauteur. Variante « sped-up » possible plus tard : +2 demi-tons, donc fa mineur, la tonalité du track B. Tout le set suit un seul paramètre.
3. **Deux grilles d'accords.**
   - Grille refrain, sous le refrain chanté (2 accords par mesure, comme l'original) : `| Mi♭m  La♭m7 | Ré♭  Si♭7/Ré |`.
   - Grille riff, pour les parties instrumentales et les hooks (1 accord par mesure) : `| Mi♭m | Sol♭ | La♭m7 | Ré♭ |`. Ses basses (mi♭2, sol♭2, la♭2, ré♭2 : 69 à 104 Hz) tombent dans le registre exact de la basse du track B.
4. **Le thème du lead est la mélodie du refrain.** Voix et supersaw chantent la même ligne : c'est le premier facteur de fusion.
5. **Structure calquée sur le track B** : 217 mesures, intro sans kick de 8 mesures, kick à la mesure 9, basse à la 25, break à la 57, drop à la 73, break principal de 25 mesures à la 121, drop final à la 146.
6. **Sons** : ton APLANOS RAVE PACK en signature (kick, clap, charleys, basse off-beat, hoover, stabs, riser, impact), transposé de la mineur vers mi♭ mineur, plus les instruments natifs de Live 12 Suite. Aucun plug-in tiers.
7. **Rien n'est écrasé.** Nouveau dossier de projet ; le Rituel Edit et tes autres projets restent intacts. Chaque passe écrit une copie versionnée (v01, v02…).

## 3. Session Live

| Groupe | Piste | Source | Rôle |
|---|---|---|---|
| DRUMS | KICK | Simpler, `APL_Kick_*` choisi par mesure contre le kick du track B ; Saturator, EQ Eight | 4 temps ; coupé une mesure en fin de bloc |
| | CLAP | Simpler, `APL_Clap_Rave` | temps 2 et 4 |
| | HAT OFF | Simpler, `APL_HatOpen` | charley ouvert sur chaque contretemps |
| | HAT 16 | Simpler, `APL_HatClosed` | doubles croches, vélocités accentuées |
| | RIDE | 909 (Core Library) | pics 2 et 3 |
| | CRASH | 909 (Core Library) | retour après chaque coupure |
| | ROLL | Simpler, `APL_Snare_909` | roulements des montées, fills des coupures |
| BASS | BASS OFF | Simpler, `APL_Bass_Offbeat_*` + couche à l'octave | croche de contretemps, fondamentale de l'accord |
| | ACID | synthé mono avec glide, Roar « Acid Distortion », Auto Filter | ligne en doubles croches, drops 1c, 2 et 3 |
| MUSIC | LEAD | supersaw : Wavetable en unisson (ou rack « Mega Saw »), Chorus-Ensemble, OTT, EQ | le thème |
| | STAB m / STAB M | Simpler, `APL_Stab_Am` et `APL_Stab_F` (mineur et majeur, transposés par la note) | stabs rave sur les contretemps |
| | HOOVER | Simpler, `APL_Hoover_*` | ton motif « la . la . do . la / mi . la . do . la », en réponse au lead |
| | ARP | pluck en doubles croches, Echo ping-pong | arpège du thème, breaks et drops |
| | PAD | cordes synthétiques larges, gate trance en montée | intro, breaks |
| FX | RISER, IMPACT, NOISE | `APL_Riser_4bars`, `APL_Impact_Down`, bruit blanc | transitions |
| VOX | VOX REFRAIN | refrain entier | breaks, pics 2 et 3 |
| | VOX HOOK A | « À quoi ça sert » / « d'être sur la terre » | appel et réponse |
| | VOX HOOK B | « On s'fout pas mal » / « de la morale » | appel et réponse |
| | VOX FX | doubles lointains, filtrés, gatés | intro, montées, sortie |

Retours : `A HALL` (réverbe longue, 3 s, passe-haut 250 Hz), `B DELAY` (Echo croche pointée en ping-pong, filtré), `C PLATE` (réverbe courte pour clap et voix dans les drops).
Master : EQ Eight (côtés coupés sous 120 Hz), Glue Compressor léger, Saturator en soft clip, Limiter.
Pompe : un trémolo calé au temps (« ghost pump ») sur MUSIC, plus léger sur VOX ; forme réglée par mesure jusqu'à retrouver celle du track B.

## 4. Voix

Matière retenue, selon ta demande : le refrain de l'original et deux hooks.

| Vers | Texte | Emploi |
|---|---|---|
| 1 | Nous on fait l'amour, on vit la vie | refrain |
| 2 | Jour après jour, nuit après nuit | refrain |
| 3 | **À quoi ça sert / d'être sur la terre** | refrain + hook A, coupé en deux moitiés |
| 4 | Si c'est pour faire nos vies à genoux | refrain |
| 5 | On sait que le temps c'est comme le vent | refrain |
| 6 | De vivre y'a que ça d'important | refrain |
| 7 | **On s'fout pas mal / de la morale** | refrain + hook B, coupé en deux moitiés |
| 8 | On sait bien qu'on fait pas de mal | refrain |

- **Source** : les stems vocaux déjà sur le Mac (six passages du refrain repérés, mesures 25, 49, 65, 73, 81 et 89 de l'original). Découpe par vers et par moitié de hook, étirement à 155 BPM, fichiers rangés dans le projet. Prises retenues : tout vient du refrain 1 (chœur d'hommes harmonisé, sans voix solo par-dessus, pauses les plus propres). Les refrains 3 à 6 (chœur ajouté, ad-lib du soliste) restent en réserve pour épaissir les peaks. L'original est à 115,000 BPM constant ; le stem à 145 BPM de la première version est en réalité vers 144,75 BPM et 33 ms en retard : le découpage mesure, il ne suppose pas.
- **Placement des hooks sur la grille riff** : l'appel (« À quoi ça sert », « On s'fout pas mal ») sur la mesure 1 ou 2 ; la réponse (« d'être sur la terre », « de la morale ») à cheval sur les mesures 3 et 4, où elle retombe sur Ré♭ comme dans l'original. Le delay remplit le vide entre les deux.
- **Chaîne de fusion**, par piste : passe-haut 180 Hz, creux vers 400 Hz, présence vers 4 kHz ; compression 4:1 ; saturation douce pour passer à travers les saws ; doubleur pour la largeur. Sur le groupe : Glue Compressor, la même pompe que la musique, les mêmes retours (`A HALL`, `B DELAY`). Throws de delay automatisés sur les fins de phrase.
- **Niveau** : dans les drops, la voix sort 2 à 4 LU sous le bus musique (v1 : 10 à 11 dB au-dessus) ; dans le break principal, elle est devant.

## 5. Arrangement, 217 mesures

| Mesures | Section | Batterie et basse | Musique | Voix |
|---|---|---|---|---|
| 1–8 | Intro | rien | nappe filtrée, bruit | hook A lointain, noyé (5–8) |
| 9–16 | Kick | kick seul | nappe qui se ferme, stab filtré | échos |
| 17–24 | Charley | + charley off-beat, clap ; coupure 24 | arpège filtré, annonce du thème | « d'être sur la terre » sur la coupure |
| 25–40 | Groove A | + basse off-beat ; doubles croches dès 33 ; coupure 40 | stabs filtrés qui s'ouvrent | hook A en appel et réponse |
| 41–56 | Groove B | idem ; coupure 56 | + riff hoover, acid en fond ; filtre ouvert 52–55 | hook B en appel et réponse |
| 57–64 | Break 1 | ni kick ni basse | nappe, arpège du thème | les deux hooks entiers, larges |
| 65–72 | Montée 1 | basse, roulement ; silence 72 | thème filtré qui monte, riser | « de la morale » répété ; « À quoi ça sert ? » seul dans le silence |
| 73–80 | Drop 1a | kick et basse, sans charleys | thème au supersaw, stabs | aucune |
| 81–88 | Drop 1b | + charleys, clap ; coupure 88 | + hoover en réponse | chops du hook A, en réponse au lead |
| 89–104 | Drop 1c | + ride ; coupure 104 | + acid ouvert, arpège | chops du hook B |
| 105–112 | Thème | sans charleys | mélodie du refrain entière au lead | hook A puis hook B, entiers |
| 113–120 | Pic 1 | tout ; coupure 120 | tout | idem, doublés |
| 121–128 | Break principal | rien | nappe très large | **refrain entier**, presque a cappella |
| 129–136 | Thème sans batterie | rien | thème, arpège, nappe | **refrain entier**, le lead double la voix |
| 137–145 | Montée 2 | roulement, basse dès 141 ; 145 = mesure de bruit | thème et aigus, riser | les quatre moitiés de hooks en alternance, de plus en plus serrées |
| 146–161 | Drop 2a | kick et basse, charleys bas ; coupure 161 | thème plein, hoover | chops |
| 162–177 | Pic 2 | tout, ride ; coupure 177 | thème, stabs | **refrain entier, deux fois**, par-dessus le drop |
| 178–193 | Pic 3 | tout ; coupure 193 | + acid, hoover | refrain entier puis hooks en boucle |
| 194–209 | Sortie A | kick, basse, charleys ; coupure 209 | stabs qui se referment | hooks espacés, longs delays |
| 210–217 | Sortie B | kick, basse filtrée | nappe | dernier « À quoi ça sert… d'être sur la terre » |

Le refrain entier n'arrive qu'au break principal : avant, on ne donne que les hooks et le thème instrumental, pour que la mesure 121 soit une révélation.

## 6. Mix et master

- Équilibre par bandes et image stéréo : ceux du track B (tableau du §1), contrôlés section par section.
- Tout ce qui est sous 120 Hz en mono ; kick et basse ne jouent jamais en même temps (kick sur le temps, basse sur le contretemps).
- Saturation par élément (kick, basse, lead), pas sur l'ensemble.
- Deux rendus : master à −7 LUFS environ, crête −0,3 dBTP ; version sans limiteur pour un mastering extérieur.

## 7. Packs Ableton

| Pack | État | Emploi |
|---|---|---|
| Core Library | installé | instruments, effets, 909, presets (supersaw, pluck, cordes, OTT, Echo, Roar, Drum Buss) |
| Build and Drop | installé | leads, montées, sirènes (en réserve) |
| Generators by Iftah (Sting, Patterns) | installé | seul pack du site Ableton étiqueté trance, acid et 90s ; idées de lignes acid |
| Voice Box | installé | racks de voix (en réserve) |
| **Punch and Tilt** | **à installer, inclus dans ta licence Suite** (397 Mo) | le seul pack d'usine décrit pour la techno : gros kicks, charleys secs, basses et lignes acid |
| Tape and Saturation, Singularities | facultatifs, inclus ou gratuits | colle de bus, delays de voix ; nappes Juno et Polysix |
| House Racks | payant (47 USD), non nécessaire | orgues et pianos M1 |

Installation : navigateur de Live, Places > Packs > Available Packs, icône de téléchargement. Aucun pack n'est indispensable : supersaw, hoover et pluck se construisent avec les synthés natifs, et ton RAVE PACK couvre la batterie et les stabs.

## 8. Repères labels et droits

- Le track B est sur l'EP « Millennium Anthems », autoproduit sur Bandcamp (28 juillet 2023), étiqueté hardtrance, eurotrance, rave.
- Kulør ne sort plus de nouveautés depuis janvier 2024 ; HATE est une chaîne de premières (YouTube, SoundCloud) ; ARTS est d'abord techno (133 à 145 BPM). « Sortable sur ces labels » se lit donc comme un niveau de qualité et une couleur, pas comme un plan de sortie.
- Mama Told Ya (Anetha, fondé en 2019) : label de vinyles et de compilations (série des quatre éléments, dernière en date MTY-FEU, avril 2025), décrit comme techno rapide, acid, trance, hard groove, rave et textures expérimentales ; chaque sortie d'artiste porte une collaboration avec Anetha. Pas d'appel à démos public trouvé. Ce que cela impose au track : une idée forte et personnelle (ici le refrain français traité comme un chant de rave), un groove qui tient sans la voix, de l'acid et du grain plutôt qu'une trance propre et lisse. Le BPM et les tonalités du catalogue n'ont pas été mesurés.
- **Droits** : un edit bâti sur l'enregistrement original ne peut pas sortir commercialement sans autorisation (voix et composition). La voie normale de la scène est le téléchargement gratuit ou une première SoundCloud ; une sortie label demanderait des voix rechantées et une licence.

## 9. Phases

| Phase | Contenu | Critère de sortie |
|---|---|---|
| 0. Préparation | nouveau dossier de projet sur le Mac ; copie des samples utilisés ; voix découpées et étirées à 155 BPM | chaque fichier vocal tombe sur la grille à moins de 10 ms |
| 1. Partition | générateur : pistes, clips MIDI de toutes les parties, repères de sections | 217 mesures ; notes dans la tonalité ; kick et basse jamais superposés |
| 2. Instruments | chargement par script dans Live : samples, synthés, effets, retours, master | relecture de chaque appareil et de chaque sample |
| 3. Voix | clips audio posés, chaîne de fusion | attaques alignées, niveaux relus |
| 4. Finition | groupes, pompe, automations (filtres, envois, montées) | le set s'ouvre sans erreur ; relecture des automations |
| 5. Mesure | enregistrement en temps réel, comparaison au profil du track B, corrections ; deux à trois passes | écarts sous 1,5 dB par bande et 1 LU par section |
| 6. Rendu | WAV 24 bits, m4a, version sans limiteur, sur le Mac | fichiers contrôlés (durée, crête, loudness) |

Repères de pilotage par l'IA, vérifiés sur ta machine : Live 12.4 accepte par script l'insertion d'appareils natifs, le chargement d'un sample dans Simpler, la création de clips MIDI et audio dans l'Arrangement ; les groupes et les automations s'écrivent hors ligne sur une copie du set. Mes mesures ne remplacent pas ton oreille : chaque passe produit un fichier à écouter.

## 10. Journal

- 4 décembre 2026 : Rituel Edit rejeté. Profil du track B mesuré (tempo, structure, bandes, pompe, kick, basse). Inventaire des sons du Mac et du catalogue de packs. Programme 0.1 rédigé ; construction lancée.
- 4 décembre 2026 (soir) : analyse de la voix terminée (six refrains, mélodie, points de coupe). Outil de mesure `rave/analyze.py` vérifié : le track B mesuré contre lui-même donne des écarts nuls, le Rituel Edit ressort avec 117 écarts sur 155 (basses trop fortes dans les montées, aigus et largeur absents, pompe en rampe au lieu d'un créneau). Recherche Mama Told Ya ajoutée. Travail interrompu deux fois par la limite d'utilisation du compte ; le Mac s'est déconnecté, la construction dans Live reprend dès qu'il se reconnecte.
