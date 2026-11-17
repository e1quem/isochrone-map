# IsochroneMap

## Dataset web compact

Le dataset pré-calculé est regroupé sous `data/datasets/france-5km/` :

- `manifest.json` : paramètres, dimensions et empreintes ;
- `transit.npz` : matrice train et identifiants des gares ;
- `access.npz` : matrices gare-cellule et cellule-gare ;
- `index.npz` : clés de grille et compteurs ;
- `full.npy` : matrice finale utilisée par la carte.

La matrice directe est conservée dans `.work/direct.npz`. Le serveur expose les
clés via `/api/index` et la matrice finale via `/dataset/full.npy`.

## Commandes

Construction, validation et serveur en une commande :

```bash
python3 scripts/mainGeneral.py 5
python3 scripts/mainGeneral.py 5 --serve
```

Le pipeline reprend automatiquement les étapes absentes ou incomplètes.
Il démarre OSRM si nécessaire, réutilise une instance existante et arrête
uniquement le processus qu'il a lui-même lancé.

```bash
python3 scripts/mainGeneral.py 5 --validate-only
```

Commandes détaillées :

```bash
# Carte depuis une adresse
python3 scripts/mainIndividual.py \
  --nom Paris --coord 48.8566,2.3522 --budget 240

# Dataset France entière
python3 scripts/general/trainTransit.py matrix --all
python3 scripts/general/buildDataset.py roads
python3 scripts/general/buildDataset.py direct
python3 scripts/general/buildDataset.py full

# Interface web
python3 scripts/general/server.py
```

