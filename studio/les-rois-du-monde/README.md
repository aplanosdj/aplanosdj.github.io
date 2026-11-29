# Les Rois du Monde — aplanos « Rituel Edit » (Ableton Live 12)

Edit techno hypnotique de « Les Rois du monde » (Roméo et Juliette, 2000) : 145 BPM, Eb mineur, 256 mesures (7:03,7), pensé pour les sets en une prise.

- **Commencer ici : [GUIDE.md](GUIDE.md)** (ouverture du set, préparation de la voix, sons, automations).
- Set Live 12 : `Les Rois du Monde (aplanos Rituel Edit) Project/`
- MIDI : `MIDI/` (une partie par fichier + multipiste)
- Pré-écoute sans voix : `preview/`

## Reconstruire

```
pip install -r requirements.txt
python3 build.py                # tout, avec la pré-écoute (environ 40 s)
python3 build.py --no-audio     # sans la pré-écoute
python3 build.py --transpose 4  # variante Re-Pitch en sol mineur
```

Chaque construction refait les vérifications musicales (`tools/verify.py`) et structurelles (`tools/check_set.py`) et s'arrête à la première erreur.

Le générateur de set (`tools/als.py`) est adapté d'[als-generator](https://github.com/daitomanabe/als-generator) (licence MIT, voir `LICENSES/`). Bootleg pour usage DJ : voir la section Droits du guide.
