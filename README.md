# IsochroneMap

## Dataset web compact

Le dataset pré-calculé est regroupé sous `data/france-5km/` :

- `manifest.json` : paramètres, dimensions et empreintes ;
- `transit.npz` : matrice train et identifiants des gares ;
- `access.npz` : matrices gare-cellule et cellule-gare ;
- `index.npz` : clés de grille et compteurs ;
- `full.npy` : matrice finale utilisée par la carte ;
- `full_modes.npy` : mode du meilleur trajet (`0` voiture, `1` train, `2` écart inférieur à 5 minutes).

La matrice directe est conservée dans `.work/direct.npz`. Le serveur expose les
clés via `/api/index` et la matrice finale via `/dataset/full.npy`.

## Commandes

Construction, validation et serveur en une commande :

```bash
python3 scripts/mainGeneral.py 5
python3 scripts/mainGeneral.py 5 --serve
```

Le serveur démarre Redis, Addok sur `127.0.0.1:7878` et la bibliothèque BAN
`data/addok.db`; l'installation locale est dans `.addok-venv`.
Redis et Addok s'arrêtent avec le serveur.
Sur une nouvelle machine, l'archive BAN et le dump Redis ne sont pas versionnés :

```bash
brew install redis
python3 -m venv .addok-venv
.addok-venv/bin/pip install 'addok[perf]' addok-fr addok-france addok-sqlite-store
curl -L --fail -o /tmp/addok-france-bundle.zip \
  https://adresse.data.gouv.fr/data/ban/adresses/latest/addok/addok-france-bundle.zip
unzip -jo /tmp/addok-france-bundle.zip addok.db dump.rdb -d data
cp data/dump.rdb "$(brew --prefix)/var/db/redis/dump.rdb"
rm /tmp/addok-france-bundle.zip data/dump.rdb
```

Si Redis a déjà été configuré comme service permanent, exécuter une fois
`brew services stop redis`. Pour mettre à jour la BAN, télécharger à nouveau
l'archive et remplacer `data/addok.db` et le dump Redis.

Le pipeline reprend automatiquement les étapes absentes ou incomplètes.
Il démarre OSRM si nécessaire, réutilise une instance existante et arrête
uniquement le processus qu'il a lui-même lancé.
L'option `--clean-logs` supprime les logs OSRM, Redis et Addok après l'arrêt.

```bash
python3 scripts/mainGeneral.py 5 --validate-only
```

Commandes détaillées :

```bash
# Carte depuis une adresse
python3 scripts/mainIndividual.py \
  --nom Paris --coord 48.8566,2.3522 --budget 60

# Dataset France entière
python3 scripts/general/trainTransit.py matrix --all
python3 scripts/general/buildDataset.py roads
python3 scripts/general/buildDataset.py direct
python3 scripts/general/buildDataset.py full

# Interface web
python3 scripts/general/server.py
```

