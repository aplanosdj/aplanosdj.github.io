# Les Rois du Monde — aplanos « Rituel Edit » (Ableton Live 12)

Edit techno hypnotique de « Les Rois du monde » (Roméo et Juliette, 2000) : 145 BPM, Eb mineur, 256 mesures (7:03,7), avec intro et outro pensées pour le mix.

- **Commencer ici : [GUIDE.md](GUIDE.md)** (ouverture du set, préparation de la voix, sons, automations).
- Set Live 12 (Standard ou Suite, version 12.3 ou plus récente) : `Les Rois du Monde (aplanos Rituel Edit) Project/`
- Carte d'arrangement interactive : `carte.html`
- MIDI : `MIDI/` (une partie par fichier + multipiste)
- Pré-écoute sans voix : `preview/`

## Reconstruire

Il faut Python 3 et, pour la pré-écoute, **ffmpeg** (sinon, utilise `--no-audio`).

```
pip install -r requirements.txt
python3 build.py                     # tout, avec la pré-écoute (environ 40 s)
python3 build.py --no-audio          # sans la pré-écoute
python3 build.py --transpose 4       # variante Re-Pitch en sol mineur
python3 build.py --out ../essai      # écrire ailleurs que dans ce dossier
python3 tools/make_map.py            # régénérer carte.html
python3 tools/assemble.py --vocal voix.wav --bar1 1.11 --orig-bpm 115 --out ../maquette
                                     # maquette complète avec TA voix isolée (WAV 44,1 kHz)
python3 tools/export_vocal_stems.py --vocal voix.wav --bar1 1.11 --orig-bpm 115 --out ../voix-pour-live
                                     # voix déjà calées pour Live (une piste = un fichier, depuis 1.1.1)
```

`tools/assemble.py` étire la voix de l'original jusqu'à 145 BPM sans changer sa hauteur (filtre rubberband de ffmpeg), la place selon le plan du guide, ajoute les chops et mixe le tout avec l'instru. `--bar1` est l'instant (en secondes) du premier temps de la mesure 1 dans le fichier de voix : 1,11 s pour la version de 2009, environ 0,99 s pour le single de 2000. Aucun son de l'original n'est stocké dans ce dépôt : n'y ajoute pas la maquette.

**Attention** : une reconstruction dans ce dossier réécrit les deux sets générés, les MIDI et la pré-écoute. Travaille dans un set enregistré sous un autre nom (voir le guide, section 2), ou utilise `--out`.

Chaque construction refait les vérifications musicales (`tools/verify.py`) et structurelles (`tools/check_set.py`) ; elle s'arrête si l'une échoue, après avoir affiché ses erreurs, et dans ce cas ne remplace pas les sets existants.

Le générateur de set (`tools/als.py`) est adapté d'[als-generator](https://github.com/daitomanabe/als-generator) (licence MIT, voir `LICENSES/`). Bootleg pour usage DJ : voir la section Droits du guide.
