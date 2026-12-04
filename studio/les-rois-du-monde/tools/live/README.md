# Pilotage de Live (AbletonMCP)

Outils utilisés pour monter le set dans Live 12 à travers le script de contrôle AbletonMCP
(serveur local 127.0.0.1:9877, déjà installé et sélectionné comme Control Surface dans Live).

- `rois_live.py` : client minimal (une commande ou un lot JSON).
- `rois_set.py` : règle des paramètres d'appareils par valeur affichée (Hz, ms, dB, %), par choix de liste ou par valeur interne.
- `rois_plan_b.json` : seconde passe de réglages (lead, riser, impact, voix, retours, master).
- `rois_step6_fix.json`, `rois_plan_c_sidechain.json` : warp coupé sur les trois pistes de voix, sidechains depuis KICK.
- `rois_step7_chops.json`, `rois_plan_d_chops.json` : piste audio CHOPS (19 chops) avec son EQ et son Delay.
- `rois_automation.py` : écrit les automations de l'arrangement (section 6 du guide, montées du RISER de la
  section 4) et le mode de voix des Drift (Mono pour ROLL BASS et ACID, Stereo pour RISER) dans une **copie**
  du set enregistré. L'original n'est jamais modifié. `--dry-run` résout chaque cible sans rien écrire.
- `rois_verify_automation.py` : dans Live, déplace la tête de lecture et relit la valeur affichée de chaque
  paramètre automatisé (83 sondes).

## Commandes ajoutées au script AbletonMCP

Préfixées `aplanos_` : `set_clip_warping`, `create_arrangement_audio_clip`, `routing_info`, `set_sidechain`,
`device_props` (lecture seule). Attention : Live lit sa bibliothèque utilisateur à l'emplacement réglé dans
Préférences > Bibliothèque, pas forcément dans `~/Music/Ableton/User Library`.

## Choix faits pour les automations

- « cutoff % » de la section 6 : échelle logarithmique 0 % = 200 Hz, 50 % ≈ 1,26 kHz, 100 % = 8 kHz.
- Le set n'a pas de groupe DRUMS : la fermeture 141–144 est faite piste par piste (bande 8 de l'EQ Eight en
  LP 48 sur HATS, RIDE et PERC, Auto Filter du CLAP passé en passe-bas), réouverte à 147 (PERC à 145).
- HATS 9–16 : passe-haut 600 Hz vers la valeur du set (≈ 300 Hz) plutôt que 200 Hz.
- VOX FX : ouverture par le Dry/Wet de l'Auto Filter (100 % → 0 % sur 64.4–72.4).
- Throw de VOX REF : Delay à 100 % de 113.2 à 113.4.75, retour à 0 % avant 114.1.
- RISER : après chaque note, le passe-haut reste à 1,5 kHz au-dessus du passe-bas à 200 Hz, ce qui coupe la
  queue de release (le temps 176.4 reste silencieux).
- Balayages de fréquence : un point par temps sur une courbe logarithmique.

Indices des pistes dans le set : 0 KICK … 15 CHORD MAP, 16 VOX REF, 17 VOX COUP, 18 VOX FX, 19 REF ORIGINAL,
20 CHOPS, 21 à 23 les retours A/B/C, 24 le master.
