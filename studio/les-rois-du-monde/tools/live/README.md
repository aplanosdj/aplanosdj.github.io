# Pilotage de Live (AbletonMCP)

Outils utilisés pour monter le set dans Live 12 à travers le script de contrôle AbletonMCP
(serveur local 127.0.0.1:9877, déjà installé et sélectionné comme Control Surface dans Live).

- `rois_live.py` : client minimal (une commande ou un lot JSON).
- `rois_set.py` : règle des paramètres d'appareils par valeur affichée (Hz, ms, dB, %), par choix de liste ou par valeur interne.
- `rois_plan_b.json` : seconde passe de réglages (lead, riser, impact, voix, retours, master).

Indices des pistes dans le set : 0 KICK … 15 CHORD MAP, 16 VOX REF, 17 VOX COUP, 18 VOX FX, 19 REF ORIGINAL,
20 à 22 les retours A/B/C, 23 le master.
