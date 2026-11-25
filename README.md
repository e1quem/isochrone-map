# isochrone-map

## Dataset web compact

Le dataset pré-calculé est regroupé sous `data/france-5km/` :

- `manifest.json` : paramètres, dimensions et tailles de fichiers ;
- `transit.npz` : matrice train et identifiants des gares ;
- `access.npz` : matrices gare-cellule et cellule-gare ;
- `index.npz` : clés de grille et compteurs ;
- `full.npy` : matrice finale utilisée par la carte ;
- `full_modes.npy` : mode du meilleur trajet (`0` voiture, `1` train, `2` écart inférieur à 5 minutes).

La matrice directe temporaire est supprimée après construction.
Le serveur expose les clés via `/api/index` et la matrice finale via `/dataset/full.npy`.

## Données OSM et OSRM

Installer les outils externes :

```bash
# macOS
brew install osmium-tool osrm-backend

# Debian / Ubuntu
sudo apt install osmium-tool osrm-backend
```

`data/build.py` tente cette installation automatiquement avec Homebrew ou APT
si un outil manque.

Construire les réseaux voiture et piéton, dans cet ordre :

```bash
python3 data/build.py
```

Le script télécharge le dernier extrait Geofabrik France s'il n'y a pas déjà
un PBF France dans `data/osm`, crée les extraits `routes` et `ways` avec
Osmium, puis construit `data/osrm/car` et `data/osrm/foot`. Il réutilise les
étapes déjà terminées. Le profil `foot.lua` est versionné avec le projet et
correspond à `osrm-backend` 26.10.0 ; construction et lancement doivent utiliser
cette même version.

## Commandes

Construction, validation et serveur en une commande :

```bash
python3 scripts/main-general.py 5
python3 scripts/main-general.py 5 --serve
python3 scripts/main-general.py 5 --debug
```

Par défaut, chaque étape affiche une barre de progression. `--debug` affiche
les journaux détaillés à la place des barres. En mode serveur, les requêtes HTTP
ne sont affichées qu'avec `--debug`.

Le serveur utilise l'API de géocodage de la Géoplateforme pour rechercher une
adresse ou convertir des coordonnées en adresse. Aucun service local
supplémentaire n'est nécessaire ; seules les limites d'usage de l'IGN
s'appliquent.

Le pipeline détecte les étapes absentes et la version du format.
Il démarre OSRM si nécessaire, réutilise une instance existante et arrête
uniquement le processus qu'il a lui-même lancé.
Les logs OSRM sont supprimés après l'arrêt.

Carte depuis un point :

```bash
python3 scripts/main-individual.py --nom DijonTest --coord 47.329858,5.040441
```

