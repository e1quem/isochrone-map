from pathlib import Path
import zipfile
import subprocess
import shutil
import sys
import os
import re

ROOT = Path(__file__).resolve().parent.parent
OSM_DIR = ROOT / 'data' / 'osm'
OSRM_DIR = ROOT / 'data' / 'osrm'
PROFILES = OSRM_DIR / 'profiles'
REDIS_DIR = ROOT / 'data' / 'redis'
REDIS_DUMP_SOURCE = (
    Path(os.environ['REDIS_DUMP']) if 'REDIS_DUMP' in os.environ else None)
URL = 'https://download.geofabrik.de/europe/france-latest.osm.pbf'
ADDOK_URL = 'https://adresse.data.gouv.fr/data/ban/adresses/latest/addok/addok-france-bundle.zip'
TOOLS = (
    'curl', 'osmium', 'osrm-extract', 'osrm-partition', 'osrm-customize',
    'osrm-routed')
FULL_OSM = re.compile(r'france-(\d{6})\.osm\.pbf')
ROUTES_OSM = re.compile(r'france-routes-(\d{6})\.osm\.pbf')
WAYS_OSM = re.compile(r'france-ways-(\d{6})\.osm\.pbf')
TOTAL_STEPS = 8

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
ways = None
for path in sorted(OSM_DIR.glob('france-routes-*.osm.pbf'), reverse=True):
    match = ROUTES_OSM.fullmatch(path.name)
    if match:
        candidate = OSM_DIR / f'france-ways-{match.group(1)}.osm.pbf'
        if candidate.is_file():
            routes, ways = path, candidate
            stamp = match.group(1)
            full = OSM_DIR / f'france-{stamp}.osm.pbf'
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
    ways = OSM_DIR / f'france-ways-{stamp}.osm.pbf'
    print(
        f'[1/{TOTAL_STEPS}] OSM présent : /{full.relative_to(ROOT)}',
        flush=True)

# Utilisation du car.lua custom, avec une réduction de 0.95 au lieu de 0.8 pour la vitesse
for step, (target, label, filters) in enumerate((
        (routes, 'routes', (
            f'w/highway={CAR_HIGHWAYS}',
            'w/route=ferry,shuttle_train',
            'r/type=restriction')),
        (ways, 'voies piétonnes', (
            'nw/highway',
            'w/route=ferry',
            'r/type=restriction'))), start=2):
    if target.is_file() and target.stat().st_size:
        print(
            f'[{step}/{TOTAL_STEPS}] Osmium {label} présent : '
            f'/{target.relative_to(ROOT)}',
            flush=True)
        continue
    print(
        f'[{step}/{TOTAL_STEPS}] Extraction des {label} avec Osmium',
        flush=True)
    partial = target.with_name(f'{target.name}.part')
    subprocess.run([
        'osmium', 'tags-filter', '-O', '-f', 'pbf', '-o', partial, full, *filters,
    ], check=True)
    os.replace(partial, target)

if full.is_file():
    print(
        f'[4/{TOTAL_STEPS}] OSM supprimé',
        flush=True)
    full.unlink()
else:
    print(f'[4/{TOTAL_STEPS}] OSM déjà supprimé', flush=True)

# Séquentiel, les extractions consomment beaucoup de RAM
for step, label, source, profile, output_dir in (
        (5, 'Voiture', routes, PROFILES / 'car.lua', OSRM_DIR / 'car'),
        (6, 'Piéton', ways, PROFILES / 'foot.lua', OSRM_DIR / 'foot')):
    completed = next(output_dir.glob('*.osrm.mldgr'), None)
    if completed is not None:
        print(
            f'[{step}/{TOTAL_STEPS}] OSRM {label} présent : '
            f'/{output_dir.relative_to(ROOT)}',
            flush=True)
    else:
        print(
            f'[{step}/{TOTAL_STEPS}] Extraction OSRM {label.lower()}',
            flush=True)
        output_dir.mkdir(parents=True, exist_ok=True)
        base = output_dir / f'{source.name.removesuffix(".osm.pbf")}.osrm'
        subprocess.run(
            ['osrm-extract', '-p', profile, '-o', base, source], check=True)
        subprocess.run(['osrm-partition', base], check=True)
        subprocess.run(['osrm-customize', base], check=True)
        if not Path(f'{base}.mldgr').is_file():
            raise SystemExit(f'Construction OSRM incomplète: {base}')

if shutil.which('redis-server'):
    print(f'[7/{TOTAL_STEPS}] Redis présent', flush=True)
else:
    print(f'[7/{TOTAL_STEPS}] Installation de Redis', flush=True)
    if shutil.which('brew'):
        subprocess.run(['brew', 'install', 'redis'], check=True)
    elif shutil.which('apt-get'):
        prefix = [] if os.geteuid() == 0 else ['sudo']
        subprocess.run(
            [*prefix, 'apt-get', 'install', '-y', 'redis-server'], check=True)
    else:
        raise SystemExit('Installer Redis avec Homebrew ou APT')
    if not shutil.which('redis-server'):
        raise SystemExit('Redis installé mais redis-server reste absent du PATH')

addok = ROOT / '.addok-venv' / 'bin' / 'addok'
addok_db = ROOT / 'data' / 'addok.db'
redis_dump = REDIS_DIR / 'dump.rdb'
if (
        not redis_dump.is_file()
        and REDIS_DUMP_SOURCE is not None
        and REDIS_DUMP_SOURCE.is_file()):
    REDIS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.link(REDIS_DUMP_SOURCE, redis_dump)
    except OSError:
        shutil.copy2(REDIS_DUMP_SOURCE, redis_dump)
if (
        (addok.is_file() or shutil.which('addok'))
        and addok_db.is_file() and redis_dump.is_file()):
    print(f'[8/{TOTAL_STEPS}] Addok présent', flush=True)
else:
    print(f'[8/{TOTAL_STEPS}] Installation de Addok', flush=True)
    if not addok.is_file() and not shutil.which('addok'):
        venv = ROOT / '.addok-venv'
        subprocess.run([sys.executable, '-m', 'venv', venv], check=True)
        subprocess.run([
            venv / 'bin' / 'pip', 'install', 'addok[perf]', 'addok-fr',
            'addok-france', 'addok-sqlite-store',
        ], check=True)
        if not addok.is_file():
            raise SystemExit('Addok installé mais commande absente de .addok-venv')
    if not addok_db.is_file() or not redis_dump.is_file():
        archive = ROOT / 'data' / 'addok-france-bundle.zip'
        subprocess.run([
            'curl', '-L', '--fail', '--retry', '3', '-o', archive, ADDOK_URL,
        ], check=True)
        REDIS_DIR.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive) as bundle:
            for member, target in (
                    ('addok.db', addok_db),
                    ('dump.rdb', redis_dump)):
                if target.is_file():
                    continue
                partial = target.with_name(f'{target.name}.part')
                with bundle.open(member) as source:
                    with partial.open('wb') as output:
                        shutil.copyfileobj(source, output)
                os.replace(partial, target)
        archive.unlink()
        if not addok_db.is_file() or not redis_dump.is_file():
            raise SystemExit('Données Addok absentes après installation')
