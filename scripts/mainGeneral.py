from pathlib import Path
import numpy as np
import subprocess
import argparse
import datetime
from threading import Event, Thread
import shutil
import time
import json
import math
import sys
import os

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))

from general import osrm

GENERAL = SCRIPTS / 'general'
GTFS = ROOT / 'data' / 'Export_OpenData_SNCF_GTFS_NewTripId'
DEFAULT_OSRM_URL = 'http://127.0.0.1:5010'
DATASET_FORMAT_VERSION = 4


def physical_memory():
    try:
        return os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE')
    except (AttributeError, OSError, ValueError):
        return None


def validate_inputs(step, paths):
    if not math.isfinite(step) or step <= 0:
        raise ValueError('Le pas doit être un nombre fini strictement positif')
    gtfs_files = [
        'calendar_dates.txt', 'routes.txt', 'stops.txt',
        'stop_times.txt', 'trips.txt',
    ]
    missing = [name for name in gtfs_files if not (GTFS / name).is_file()]
    if missing:
        raise FileNotFoundError('Fichiers GTFS absents: ' + ', '.join(missing))

    free = shutil.disk_usage(ROOT).free
    if free < 6 * 1024 ** 3:
        raise RuntimeError(
            f'Espace disque insuffisant: {free / 1024 ** 3:.1f} Gio libres, '
            '6 Gio requis')
    memory = physical_memory()
    if memory is not None and memory < 2 * 1024 ** 3:
        raise RuntimeError('Mémoire insuffisante: 2 Gio requis')
    paths['dataset'].mkdir(parents=True, exist_ok=True)
    paths['work'].mkdir(parents=True, exist_ok=True)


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
    started = time.perf_counter()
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
                    stop_spinner(spinner)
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
    #print(f'{stage_label or label} terminé en {time.perf_counter() - started:.1f}s', flush=True)


def ensure_osrm(process, url, base, log_path):
    if osrm.ready(url):
        return process
    osrm.stop(process)
    return osrm.start(url, base, log_path)


def routing_base(explicit):
    return osrm.find_base(explicit) if explicit else osrm.profile_base('car') # on utilise car parce que foot existe également


def run_osrm_stage(label, arguments, env, process, url, base, log_path, stage_label=None):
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


def validate_dataset(step, paths):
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

    lat_step, lon_step = osrm.grid_steps(step)
    corse = (
        (routable_keys[:, 0] * lat_step < 43.1)
        & (routable_keys[:, 1] * lon_step > 8.4)
    )
    row = np.asarray(full[0])
    expected = int(np.count_nonzero(row[~corse] <= 240))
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
    # cheap file sizes help inspect the dataset without rereading it
    files = {
        str(path.relative_to(paths['dataset'])): {'bytes': path.stat().st_size}
        for path in (paths['transit'], paths['access'], paths['index'], paths['full'], paths['modes'])
        if path.is_file()
    }
    manifest = {
        'format_version': DATASET_FORMAT_VERSION,
        'dataset_id': f'france-{step:g}km',
        'status': 'validated',
        'created_at': datetime.datetime.now(datetime.UTC).isoformat(),
        'grid': {'step_km': step, **summary},
        'routing': {
            'duration_unit': 'minutes',
            'inaccessible_value': 65535, # error value
            'direct_included': True,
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


def cleanup_work(paths):
    for name in ('direct.npy', 'direct.progress', 'direct.partial.npy', 'osrm.log'):
        (paths['work'] / name).unlink(missing_ok=True)


def dataset_format_version(paths):
    try:
        return json.loads(
            paths['manifest'].read_text(encoding='utf-8')
        ).get('format_version')
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None


def pending_stages(paths):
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pas', type=float, help='pas de grille en km, par exemple 5')
    parser.add_argument('--serve', action='store_true',
                        help='démarrer la carte web après validation')
    parser.add_argument('--osrm-base', type=Path,
                        help='base OSRM sans extension .osrm')
    parser.add_argument('--debug', action='store_true',
                        help='afficher les logs détaillés de chaque étape')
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
            if 'roads' in stages:
                osrm_base = routing_base(args.osrm_base)
                osrm_process = run_osrm_stage(
                    'roads', [
                        GENERAL / 'buildDataset.py', 'roads',
                        '--pas', args.pas,
                    ], env, osrm_process, env['OSRM_URL'], osrm_base, osrm_log,
                    stage_labels['roads'])
            if 'direct' in stages:
                if osrm_base is None:
                    osrm_base = routing_base(args.osrm_base)
                osrm_process = run_osrm_stage(
                    'direct', [
                        GENERAL / 'buildDataset.py', 'direct',
                        '--pas', args.pas,
                    ], env, osrm_process, env['OSRM_URL'], osrm_base, osrm_log,
                    stage_labels['direct'])
            if 'full' in stages:
                run_stage('full', [
                    GENERAL / 'buildDataset.py', 'full',
                    '--pas', args.pas,
                ], env, stage_labels['full'])

        summary = validate_dataset(args.pas, paths)
        cleanup_work(paths)
        write_manifest(args.pas, paths, summary)
        print('DATASET', f'/{paths["dataset"].relative_to(ROOT)}')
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
