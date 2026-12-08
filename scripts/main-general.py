from collections import defaultdict
from threading import Event, Thread
from pathlib import Path
import numpy as np
import subprocess
import argparse
import datetime
import time
import json
import math
import sys
import os

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))

from general import osrm
from general.trainTransit import BOARDING_BUFFER_MINUTES

GENERAL = SCRIPTS / 'general'
GTFS = ROOT / 'data' / 'Export_OpenData_SNCF_GTFS_NewTripId'
DEFAULT_OSRM_URL = 'http://127.0.0.1:5010'
DATASET_FORMAT_VERSION = 6
FIGURES = ROOT / 'data' / 'figures'


def validate_inputs(step, paths):
    """Valide le pas et les entrées GTFS, prépare les dossiers de sortie.

    Le pas (km) est min 5 en raison de la méthode de calcul.
    Le multiple de 200 correspond à la résolution min de la grille INSEE.
    """
    if not math.isfinite(step) or step <= 0:
        raise ValueError('Le pas doit être un nombre fini strictement positif')
    if step < 5:
        raise ValueError('Le pas doit être au moins 5 km')
    step_m = round(step * 1000)
    if abs(step * 1000 - step_m) > 1e-6 or step_m % 200:
        raise ValueError('Le pas doit être un multiple entier de 200 m')
    gtfs_files = [
        'calendar_dates.txt', 'routes.txt', 'stops.txt',
        'stop_times.txt', 'trips.txt',
    ]
    missing = [name for name in gtfs_files if not (GTFS / name).is_file()]
    if missing:
        raise FileNotFoundError('Fichiers GTFS absents: ' + ', '.join(missing))
    paths['dataset'].mkdir(parents=True, exist_ok=True)
    paths['work'].mkdir(parents=True, exist_ok=True)


# Loading animation
def start_spinner(message):
    stop = Event()

    def animate():
        frames = '|/-\\'
        index = 0
        while not stop.wait(0.1):
            sys.stdout.write(f'\r{frames[index % len(frames)]} {message}')
            sys.stdout.flush()
            index += 1

    thread = Thread(target=animate, daemon=True)
    thread.start()
    return stop, thread

def stop_spinner(spinner):
    if spinner is None:
        return
    stop, thread = spinner
    stop.set()
    thread.join()
    sys.stdout.write('\r\033[K')
    sys.stdout.flush()


def run_stage(label, arguments, env, stage_label=None, wait_for=None):
    """Exécute une étape enfant (/individual).
    """
    command = [sys.executable, '-u', *map(str, arguments)]
    child_env = env.copy()
    if stage_label:
        child_env['ISOCHRONE_STAGE_LABEL'] = stage_label
    if stage_label and env.get('ISOCHRONE_DEBUG') == '1':
        print(f'\n{stage_label}', flush=True)
    if wait_for and env.get('ISOCHRONE_DEBUG') != '1' and sys.stdout.isatty():
        process = subprocess.Popen(
            command, cwd=ROOT, env=child_env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1)
        spinner = start_spinner('Chargement du serveur...')
        try:
            for line in process.stdout:
                line = line.rstrip()
                if not line:
                    continue
                if line == wait_for:
                    stop_spinner(spinner) # gestion visuelle du spinner
                    spinner = None
                elif spinner is not None:
                    stop_spinner(spinner)
                    spinner = None
                print(line, flush=True)
            return_code = process.wait()
        finally:
            stop_spinner(spinner)
        if return_code:
            raise subprocess.CalledProcessError(return_code, command)
        return
    # child stages print their own progress
    subprocess.run(command, cwd=ROOT, env=child_env, check=True)


def ensure_osrm(process, url, base, log_path):
    if osrm.ready(url):
        return process
    osrm.stop(process)
    return osrm.start(url, base, log_path)


def routing_base(explicit):
    return osrm.find_base(explicit) if explicit else osrm.profile_base('car')


def run_osrm_stage(label, arguments, env, process, url, base, log_path, stage_label=None):
    """Exécute une étape OSRM et retente une fois après un redémarrage.
    Fondée sur les checkpoints
    """
    process = ensure_osrm(process, url, base, log_path)
    try:
        run_stage(label, arguments, env, stage_label)
    except subprocess.CalledProcessError:
        if osrm.ready(url):
            raise
        print(f'[{label}] OSRM perdu, redémarrage et reprise', flush=True)
        process = ensure_osrm(process, url, base, log_path)
        # direct resumes from its checkpoint; roads restarts from scratch
        run_stage(label, arguments, env, stage_label)
    return process


def run_osrm_build_stage(
        stage, pas, env, process, url, base, log_path, stage_label):
    """Exécute une étape roads/direct de buildDataset avec OSRM."""
    return run_osrm_stage(
        stage, [GENERAL / 'buildDataset.py', stage, '--pas', pas],
        env, process, url, base, log_path, stage_label)


def validate_dataset(step, paths):
    """Valide les dimensions, types et identifiants des matrices finales
    """
    required = [
        paths['access'], paths['transit'], paths['full'], paths['modes'],
        paths['index']]
    missing = [path.name for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError('Artefacts finaux absents: ' + ', '.join(missing))

    with np.load(paths['access']) as access:
        M, V = access['M'], access['V']
        keys = access['keys']
        station_ids = [str(value) for value in access['station_ids']]
    with np.load(paths['transit']) as transit:
        train_ids = [str(value) for value in transit['ids']]
        train = transit['train']
    with np.load(paths['index']) as index:
        routable_keys = index['keys']
        routable_indices = index['indices']
        count = index['count']
    full = np.load(paths['full'], mmap_mode='r')
    modes = np.load(paths['modes'], mmap_mode='r')

    # conditions
    if train_ids != station_ids:
        raise ValueError('Les identifiants de gares de transit et access diffèrent')
    if train.shape != (len(station_ids), len(station_ids)):
        raise ValueError('Dimensions de la matrice train invalides')
    if M.shape != (len(station_ids), len(keys)):
        raise ValueError('Dimensions de M invalides')
    if V.shape != (len(keys), len(station_ids)):
        raise ValueError('Dimensions de V invalides')
    if not np.array_equal(keys[routable_indices], routable_keys):
        raise ValueError('Les indices ne correspondent pas aux clés')
    if full.shape != (len(routable_keys), len(routable_keys)):
        raise ValueError('Dimensions de full.npy invalides')
    if full.dtype != np.uint16:
        raise TypeError(f'full.npy doit être en uint16, reçu {full.dtype}')
    if modes.shape != full.shape:
        raise ValueError('Dimensions de full_modes.npy invalides')
    if modes.dtype != np.uint8:
        raise TypeError(
            f'full_modes.npy doit être en uint8, reçu {modes.dtype}')
    if int(modes.max()) > 2:
        raise ValueError('full_modes.npy doit contenir uniquement 0, 1 ou 2')
    if count.shape != (len(routable_keys), 801):
        raise ValueError('Dimensions de la matrice de comptage invalides')

    row = np.asarray(full[0])
    expected = int(np.count_nonzero(row <= 240))
    if int(count[0, 240]) != expected:
        raise ValueError('Le compteur de durée ne correspond pas à full.npy')

    for name, array in (('train', train), ('M', M), ('V', V)):
        if np.isnan(array).any():
            raise ValueError(f'Valeurs NaN dans {name}')

    return {
        'stations': len(station_ids),
        'cells': len(keys),
        'routable_cells': len(routable_keys),
        'count_at_240': expected,
    }


def write_manifest(step, paths, summary):
    """Écrit le manifeste"""
    # Vérification des fichiers sans relecture via leur taille
    files = {
        str(path.relative_to(paths['dataset'])): {'bytes': path.stat().st_size}
        for path in (paths['transit'], paths['access'], paths['index'], paths['full'], paths['modes'])
        if path.is_file()
    }
    manifest = {
        'format_version': DATASET_FORMAT_VERSION,
        'dataset_id': f'france-{step:g}km-laea',
        'status': 'validated',
        'created_at': datetime.datetime.now(datetime.UTC).isoformat(),
        'grid': {
            'projection': 'EPSG:3035',
            'step_km': step,
            'step_m': round(step * 1000),
            **summary,
        },
        'routing': {
            'duration_unit': 'minutes',
            'inaccessible_value': 65535,  # Code pour une erreur
            'direct_included': True,
            'boarding_buffer_minutes': BOARDING_BUFFER_MINUTES,
            'mode_values': {'car_only': 0, 'train': 1, 'equivalent': 2},
            'mode_equivalent_below_minutes': 5,
            'mode_tie': 'train',
        },
        'files': files,
    }
    temporary = Path(f'{paths["manifest"]}.tmp')
    temporary.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )
    os.replace(temporary, paths['manifest'])


def station_coordinates(station_ids, station_info):
    """Projection selon le grid INSEE (EPSG:3035)

    Retourne les identifiants conservés et leurs coordonnées XY en mètres.
    """
    rows = []
    for station_id in station_ids:
        row = station_info.get(station_id)
        try:
            rows.append((station_id, float(row['stop_lat']), float(row['stop_lon'])))
        except (KeyError, TypeError, ValueError):
            raise ValueError(f'Coordonnées absentes pour la gare {station_id}') from None
    latitudes = np.asarray([row[1] for row in rows])
    longitudes = np.asarray([row[2] for row in rows])
    rows = [
        row for row, keep in zip(rows, osrm.in_scope(latitudes, longitudes))
        if keep]
    station_ids = [row[0] for row in rows]
    coordinates = np.asarray([row[1:] for row in rows])
    x, y = osrm.latlon_to_xy(coordinates[:, 0], coordinates[:, 1])
    return station_ids, np.column_stack((x, y))


def france_boundary():
    """Construit le contour métropolitain à partir des départements GeoJSON.

    Actuellement, exclusion de la Corse et des DOM-TOM.
    """
    path = ROOT / 'maps' / 'contents' / 'departements.geojson'
    with path.open(encoding='utf-8') as source:
        features = json.load(source)['features']
    segments = {}
    for feature in features:
        code = feature['properties']['code']
        if len(code) != 2 or code in {'2A', '2B'}:
            continue
        geometry = feature['geometry']
        polygons = (
            [geometry['coordinates']]
            if geometry['type'] == 'Polygon'
            else geometry['coordinates'])
        for rings in polygons:
            outer = rings[0]
            for start, end in zip(outer, outer[1:]):
                start_key = tuple(round(value, 7) for value in start)
                end_key = tuple(round(value, 7) for value in end)
                key = tuple(sorted((start_key, end_key)))
                if key in segments:
                    segments[key] = None
                else:
                    segments[key] = (start, end)
    boundary = np.asarray(
        [segment for segment in segments.values() if segment is not None],
        dtype=float)
    x, y = osrm.latlon_to_xy(boundary[:, :, 1], boundary[:, :, 0])
    return np.stack((x, y), axis=-1)


def direct_edge_averages(station_ids, stop_station, days):
    """Calcule la durée moyenne des liaisons GTFS directes, en minutes.

    Liaisons dédupliquées par paire de gares. Seuls les tronçons de type 2 avec une durée positive sont retenus.
    """
    station_index = {station_id: index for index, station_id in enumerate(station_ids)}
    averages = defaultdict(lambda: [0.0, 0])
    for _date, trips, _departures in days:
        for sequence, route_type in trips.values():
            if route_type != '2':
                continue
            for current, following in zip(sequence, sequence[1:]):
                start = station_index.get(stop_station.get(current[0]))
                end = station_index.get(stop_station.get(following[0]))
                duration = following[1] - current[2]
                if start is None or end is None or start == end or duration <= 0:
                    continue
                key = (start, end) if start < end else (end, start)
                averages[key][0] += duration
                averages[key][1] += 1
    if not averages:
        raise ValueError('Aucun lien ferroviaire direct trouvé')
    keys = sorted(averages)
    edges = np.asarray(keys, dtype=np.int32)
    durations = np.asarray(
        [averages[key][0] / averages[key][1] / 60 for key in keys], dtype=float)
    return edges, durations


def draw_graph(path, positions, edges, boundary):
    """Illustration : réseau de gares"""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection

    figure, axes = plt.subplots(figsize=(12, 10), dpi=250)
    figure.patch.set_facecolor('white')
    axes.set_facecolor('white')
    axes.add_collection(LineCollection(
        boundary, colors='#333333', linewidths=0.45, alpha=0.75, zorder=0))
    if len(edges):
        segments = np.stack((positions[edges[:, 0]], positions[edges[:, 1]]), axis=1)
        axes.add_collection(LineCollection(
            segments, colors='#555555', linewidths=0.25, alpha=0.35, zorder=1))
    axes.scatter(
        positions[:, 0], positions[:, 1], s=20, c='#888888',
        alpha=0.65, linewidths=0, zorder=2)
    axes.set_aspect('equal', adjustable='box')
    axes.autoscale()
    axes.axis('off')

    figure.subplots_adjust(left=0, right=1, bottom=0, top=1)
    temporary = path.with_name(f'{path.stem}.tmp.png')
    figure.savefig(
        temporary, format='png', dpi=250, facecolor='white',
        bbox_inches='tight', pad_inches=0)

    plt.close(figure)
    os.replace(temporary, path)


def generate_station_figure(transit_path):
    """Génère Fig3 seulement si elle est absente."""
    path = FIGURES / 'Fig3.png'
    if path.is_file():
        return

    from general.trainTransit import load_network

    with np.load(transit_path, allow_pickle=False) as transit:
        station_ids = [str(value) for value in transit['ids']]
    _stops, stop_station, station_info, days, _transfers = load_network()
    station_ids, coordinates = station_coordinates(station_ids, station_info)
    boundary = france_boundary()
    edges, _durations = direct_edge_averages(station_ids, stop_station, days)
    FIGURES.mkdir(parents=True, exist_ok=True)
    draw_graph(path, coordinates, edges, boundary)


def cleanup_work(paths):
    """Supprime les fichiers temp"""
    for name in ('direct.npy', 'direct.progress', 'direct.partial.npy', 'osrm.log'):
        (paths['work'] / name).unlink(missing_ok=True)


def dataset_format_version(paths):
    """Retourne la version du manifeste existant, ou None"""
    try:
        return json.loads(paths['manifest'].read_text(encoding='utf-8')).get('format_version')

    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None


def pending_stages(paths):
    """Liste les étapes absentes ou incompatibles dans leur ordre d'exécution.
    """
    stages = []
    if not paths['transit'].is_file():
        stages.append('transit')
    if not paths['access'].is_file():
        stages.append('roads')
    if not (paths['work'] / 'direct.npy').is_file():
        stages.append('direct')
    if (
            stages
            or not paths['full'].is_file()
            or not paths['modes'].is_file()
            or not paths['index'].is_file()
            or dataset_format_version(paths) != DATASET_FORMAT_VERSION):
        stages.append('full')
    return stages


def main():
    """Construit le jeu national, le valide, puis démarre le serveur si --serve
    """
    parser = argparse.ArgumentParser(description='Builds and starts national isochrones')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pas', type=float, help='Granularity, minimum and default is 5')
    parser.add_argument('--serve', action='store_true',
                        help='starts the map server once the map files are ready')
    parser.add_argument('--osrm-base', type=Path,
                        help='OSRM')
    parser.add_argument('--debug', action='store_true',
                        help='Prints detailed logs for debugging purposes')
    args = parser.parse_args()
    paths = osrm.dataset_paths(args.pas)
    validate_inputs(args.pas, paths)

    complete = all(
        paths[key].is_file()
        for key in ('transit', 'access', 'index', 'full', 'modes')
    ) and dataset_format_version(paths) == DATASET_FORMAT_VERSION
    osrm_process = None
    osrm_log = None
    env = os.environ.copy()
    env['OSRM_URL'] = os.environ.get('OSRM_URL', DEFAULT_OSRM_URL).rstrip('/')
    env['ISOCHRONE_DATASET'] = str(paths['dataset'])
    env['ISOCHRONE_DEBUG'] = '1' if args.debug else '0'
    env['PYTHONUNBUFFERED'] = '1'
    try:
        if not complete:
            stages = pending_stages(paths)
            stage_total = len(stages)
            stage_labels = {
                stage: f'[{index}/{stage_total}] {stage}'
                for index, stage in enumerate(stages, 1)
            }
            osrm_base = None
            osrm_log = paths['work'] / 'osrm.log'
            if 'transit' in stages:
                run_stage('transit', [
                    GENERAL / 'trainTransit.py', 'matrix', '--output', paths['transit'],
                ], env, stage_labels['transit'])
            for stage in ('roads', 'direct'):
                if stage not in stages:
                    continue
                if osrm_base is None:
                    osrm_base = routing_base(args.osrm_base)
                osrm_process = run_osrm_build_stage(
                    stage, args.pas, env, osrm_process, env['OSRM_URL'],
                    osrm_base, osrm_log, stage_labels[stage])
            if 'full' in stages:
                run_stage('full', [
                    GENERAL / 'buildDataset.py', 'full',
                    '--pas', args.pas,
                ], env, stage_labels['full'])

        summary = validate_dataset(args.pas, paths)
        cleanup_work(paths)
        write_manifest(args.pas, paths, summary)
        print('DATASET', f'/{paths["dataset"].relative_to(ROOT)}')
        if not (FIGURES / 'Fig3.png').is_file():
            generate_station_figure(paths['transit'])
        if args.debug:
            print('VALIDATION', summary)

        if args.serve:
            if osrm_process is None:
                osrm_log = paths['work'] / 'osrm.log'
                osrm_process = osrm.start(
                    env['OSRM_URL'], routing_base(args.osrm_base),
                    osrm_log)
            run_stage(
                'serve', [GENERAL / 'server.py'], env,
                wait_for='Serveur actif')
    finally:
        osrm.stop(osrm_process, log_path=osrm_log)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130)
