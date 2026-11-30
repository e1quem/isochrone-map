from pathlib import Path
import subprocess
import shutil
import os
import re

ROOT = Path(__file__).resolve().parent.parent
OSM_DIR = ROOT / 'data' / 'osm'
OSRM_DIR = ROOT / 'data' / 'osrm'
PROFILES = OSRM_DIR / 'profiles'
URL = 'https://download.geofabrik.de/europe/france-latest.osm.pbf'
TOOLS = (
    'curl', 'osmium', 'osrm-extract', 'osrm-partition', 'osrm-customize',
    'osrm-routed')
FULL_OSM = re.compile(r'france-(\d{6})\.osm\.pbf')
ROUTES_OSM = re.compile(r'france-routes-(\d{6})\.osm\.pbf')
TOTAL_STEPS = 4

CAR_HIGHWAYS = ','.join((
    'busway', 'construction', 'living_street', 'motorway', 'motorway_link',
    'primary', 'primary_link', 'residential', 'road', 'secondary',
    'secondary_link', 'service', 'tertiary', 'tertiary_link', 'trunk',
    'trunk_link', 'unclassified', 'winter_road', 'ice_road'))


# Vérification des packages
missing = [tool for tool in TOOLS if shutil.which(tool) is None]
if missing:
    if shutil.which('brew'):
        subprocess.run(
            ['brew', 'install', 'curl', 'osmium-tool', 'osrm-backend'],
            check=True)
    elif shutil.which('apt-get'):
        prefix = [] if os.geteuid() == 0 else ['sudo']
        subprocess.run(
            [*prefix, 'apt-get', 'install', '-y', 'curl', 'osmium-tool',
             'osrm-backend'],
            check=True)
    else:
        raise SystemExit(
            'Installer curl, osmium-tool et osrm-backend dans le PATH')
    missing = [tool for tool in TOOLS if shutil.which(tool) is None]
    if missing:
        raise SystemExit(f'Outils toujours absents: {", ".join(missing)}')

# Réutiliser les filtres existants sans conserver le PBF complet
OSM_DIR.mkdir(parents=True, exist_ok=True)
routes = None
for path in sorted(OSM_DIR.glob('france-routes-*.osm.pbf'), reverse=True):
    match = ROUTES_OSM.fullmatch(path.name)
    if match:
        routes = path
        full = OSM_DIR / f'france-{match.group(1)}.osm.pbf'
        print(f'[1/{TOTAL_STEPS}] OSM ignoré', flush=True)
        break

if routes is None:
    full = OSM_DIR / 'france-261030.osm.pbf'
    if not full.is_file():
        full = OSM_DIR / 'france-latest.osm.pbf'
    if not full.is_file():
        dated = sorted(
            path for path in OSM_DIR.glob('france-*.osm.pbf')
            if FULL_OSM.fullmatch(path.name))
        full = dated[-1] if dated else None

    if full is None:
        print(
            f'[1/{TOTAL_STEPS}] Téléchargement des données OSM '
            'depuis geofabrik.de',
            flush=True)
        subprocess.run([
            'curl', '-L', '--fail', '--retry', '3', '--remote-name',
            '--remote-header-name', '--output-dir', OSM_DIR, URL,
        ], check=True)
        full = OSM_DIR / 'france-latest.osm.pbf'
        if not full.is_file():
            dated = sorted(
                path for path in OSM_DIR.glob('france-*.osm.pbf')
                if FULL_OSM.fullmatch(path.name))
            if not dated:
                raise SystemExit(
                    'Le téléchargement OSM ne contient aucun fichier France')
            full = dated[-1]

    match = FULL_OSM.fullmatch(full.name)
    stamp = match.group(1) if match else 'latest'
    routes = OSM_DIR / f'france-routes-{stamp}.osm.pbf'
    print(
        f'[1/{TOTAL_STEPS}] OSM présent : /{full.relative_to(ROOT)}',
        flush=True)

# Utilisation du car.lua custom, avec une réduction de 0.95 au lieu de 0.8 pour la vitesse
if routes.is_file() and routes.stat().st_size:
    print(
        f'[2/{TOTAL_STEPS}] Osmium routes présent : '
        f'/{routes.relative_to(ROOT)}',
        flush=True)
else:
    print(
        f'[2/{TOTAL_STEPS}] Extraction des routes avec Osmium',
        flush=True)
    partial = routes.with_name(f'{routes.name}.part')
    subprocess.run([
        'osmium', 'tags-filter', '-O', '-f', 'pbf', '-o', partial, full,
        f'w/highway={CAR_HIGHWAYS}',
        'w/route=ferry,shuttle_train',
        'r/type=restriction',
    ], check=True)
    os.replace(partial, routes)

if full.is_file():
    print(
        f'[3/{TOTAL_STEPS}] OSM supprimé',
        flush=True)
    full.unlink()
else:
    print(f'[3/{TOTAL_STEPS}] OSM déjà supprimé', flush=True)

car_dir = OSRM_DIR / 'car'
if next(car_dir.glob('*.osrm.mldgr'), None) is not None:
    print(
        f'[4/{TOTAL_STEPS}] OSRM voiture présent : '
        f'/{car_dir.relative_to(ROOT)}',
        flush=True)
else:
    print(f'[4/{TOTAL_STEPS}] Extraction OSRM voiture', flush=True)
    car_dir.mkdir(parents=True, exist_ok=True)
    base = car_dir / f'{routes.name.removesuffix(".osm.pbf")}.osrm'
    subprocess.run(
        ['osrm-extract', '-p', PROFILES / 'car.lua', '-o', base, routes],
        check=True)
    subprocess.run(['osrm-partition', base], check=True)
    subprocess.run(['osrm-customize', base], check=True)
    if not Path(f'{base}.mldgr').is_file():
        raise SystemExit(f'Construction OSRM incomplète: {base}')
