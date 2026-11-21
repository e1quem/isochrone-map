#!/usr/bin/env python3
"""Build, validate, and serve the France-wide precomputed dataset."""
import argparse
import datetime
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from tqdm import tqdm

from general import osrm

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
GENERAL = SCRIPTS / 'general'
GTFS = ROOT / 'data' / 'Export_OpenData_SNCF_GTFS_NewTripId'
DEFAULT_OSRM_URL = 'http://127.0.0.1:5010'
INF16 = 65535
DATASET_FORMAT_VERSION = 4
STAGE_WEIGHTS = {
    'transit': 3,
    'roads': 12,
    'direct': 80,
    'full': 5,
}


class StageProgress:
    def __init__(self, stages):
        total_weight = sum(STAGE_WEIGHTS[stage] for stage in stages)
        self.weights = {
            stage: 100 * STAGE_WEIGHTS[stage] / total_weight
            for stage in stages
        }
        self.offsets = {}
        offset = 0.0
        for stage in stages:
            self.offsets[stage] = offset
            offset += self.weights[stage]
        self.current = 0.0
        self.bar = tqdm(
            total=100,
            desc='France',
            unit='%',
            bar_format=(
                '{desc}: {percentage:3.0f}%|{bar}| '
                '{elapsed}<{remaining}, {rate_fmt} {postfix}'
            ),
        )

    def update(self, stage, fraction):
        fraction = min(1.0, max(0.0, fraction))
        target = self.offsets[stage] + self.weights[stage] * fraction
        if target > self.current:
            self.bar.update(target - self.current)
            self.current = target
        self.bar.set_postfix_str(stage)

    def reset_stage(self, stage):
        difference = self.offsets[stage] - self.current
        if difference:
            self.bar.update(difference)
        self.current = self.offsets[stage]
        self.bar.set_postfix_str(stage)

    def write(self, message):
        self.bar.write(message)

    def close(self):
        self.bar.close()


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


def stage_fraction(label, line):
    if label == 'transit':
        match = re.search(r'^GARE (\d+)/(\d+)', line)
        return int(match.group(1)) / int(match.group(2)) if match else None
    if label == 'direct':
        match = re.search(r'^DIRECT (\d+)/(\d+)', line)
        return int(match.group(1)) / int(match.group(2)) if match else None
    if label == 'full':
        match = re.search(r'^FULL (\d+)/(\d+)', line)
        return int(match.group(1)) / int(match.group(2)) if match else None
    if label == 'roads':
        match = re.search(r'^GARE_CASES (\d+)/(\d+)', line)
        if match:
            return 0.5 * int(match.group(1)) / int(match.group(2))
        match = re.search(r'^CASES_GARES (\d+)/(\d+)', line)
        if match:
            return 0.5 + 0.5 * int(match.group(1)) / int(match.group(2))
    return None


def run_stage(label, arguments, env, progress=None):
    started = time.perf_counter()
    command = [sys.executable, '-u', *map(str, arguments)]
    if progress is None:
        subprocess.run(command, cwd=ROOT, env=env, check=True)
        return
    progress.write(f'\n[{label}]')
    progress.update(label, 0)
    process = subprocess.Popen(
        command,
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    if process.stdout is None:
        raise RuntimeError(f'Impossible de lire la progression de {label}')
    for line in process.stdout:
        fraction = stage_fraction(label, line)
        if fraction is None:
            progress.write(line.rstrip())
        else:
            progress.update(label, fraction)
    return_code = process.wait()
    if return_code:
        raise subprocess.CalledProcessError(return_code, command)
    progress.update(label, 1.0)
    progress.write(
        f'[{label}] terminé en {time.perf_counter() - started:.1f}s')


def ensure_osrm(process, url, base, log_path):
    if osrm.ready(url):
        return process
    osrm.stop(process)
    return osrm.start(url, base, log_path)


def run_osrm_stage(label, arguments, env, progress, process, url, base,
                   log_path):
    process = ensure_osrm(process, url, base, log_path)
    try:
        run_stage(label, arguments, env, progress)
    except subprocess.CalledProcessError:
        if osrm.ready(url):
            raise
        progress.write(f'[{label}] OSRM perdu, redémarrage et reprise')
        process = ensure_osrm(process, url, base, log_path)
        progress.reset_stage(label)
        run_stage(label, arguments, env, progress)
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
        origin_keys = index['origin_keys']
        destination_keys = index['destination_keys']
        origin_indices = index['origin_indices']
        destination_indices = index['destination_indices']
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
    if not np.array_equal(keys[origin_indices], origin_keys):
        raise ValueError('Les indices d’origine ne correspondent pas aux clés')
    if not np.array_equal(keys[destination_indices], destination_keys):
        raise ValueError('Les indices de destination ne correspondent pas aux clés')
    if full.shape != (len(origin_keys), len(destination_keys)):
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
    if count.shape != (len(origin_keys), 801):
        raise ValueError('Dimensions de la matrice de comptage invalides')

    lat_step = step / 111.195
    lon_step = step / (
        111.195 * math.cos(math.radians(48.584972694523586)))
    corse = (
        (destination_keys[:, 0] * lat_step < 43.1)
        & (destination_keys[:, 1] * lon_step > 8.4)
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
        'routable_cells': len(origin_keys),
        'count_at_240': expected,
    }


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def write_manifest(step, paths, summary):
    direct = paths['work'] / 'direct.npy'
    if not direct.exists():
        direct = paths['work'] / 'direct.npz'
    files = {}
    for path in (
            paths['transit'], paths['access'], paths['index'],
            paths['full'], paths['modes'], direct):
        if path.is_file():
            files[str(path.relative_to(paths['dataset']))] = {
                'bytes': path.stat().st_size,
                'sha256': sha256(path),
            }
    manifest = {
        'format_version': DATASET_FORMAT_VERSION,
        'dataset_id': f'france-{step:g}km',
        'status': 'validated',
        'created_at': datetime.datetime.now(datetime.UTC).isoformat(),
        'grid': {'step_km': step, **summary},
        'routing': {
            'duration_unit': 'minutes',
            'inaccessible_value': INF16,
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
    for name in ('direct.progress', 'direct.partial.npy'):
        try:
            (paths['work'] / name).unlink()
        except FileNotFoundError:
            pass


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
    direct_exists = (
        (paths['work'] / 'direct.npy').is_file()
        or (paths['work'] / 'direct.npz').is_file()
    )
    if not direct_exists:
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
    parser.add_argument('--validate-only', action='store_true',
                        help='valider un dataset existant sans rien recalculer')
    parser.add_argument('--osrm-base', type=Path,
                        help='base OSRM sans extension .osrm')
    parser.add_argument('--clean-logs', action='store_true',
                        help='supprimer les logs OSRM, Redis et Addok après arrêt')
    args = parser.parse_args()
    if args.validate_only and args.serve:
        parser.error('--validate-only et --serve sont incompatibles')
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
    env['ISOCHRONE_CLEAN_LOGS'] = '1' if args.clean_logs else '0'
    env['PYTHONUNBUFFERED'] = '1'
    try:
        if complete:
            summary = validate_dataset(args.pas, paths)
            cleanup_work(paths)
            write_manifest(args.pas, paths, summary)
            print('DATASET_COMPLET', paths['dataset'])
            print('VALIDATION', summary)
        elif args.validate_only:
            raise FileNotFoundError('Le dataset n’est pas complet')
        else:
            stages = pending_stages(paths)
            progress = StageProgress(stages)
            osrm_base = None
            osrm_log = paths['work'] / 'osrm.log'
            try:
                if 'transit' in stages:
                    run_stage('transit', [
                        GENERAL / 'trainTransit.py', 'matrix', '--all',
                        '--output', paths['transit'],
                    ], env, progress)
                if 'roads' in stages:
                    osrm_base = osrm.find_base(args.osrm_base)
                    osrm_process = run_osrm_stage(
                        'roads', [
                            GENERAL / 'buildDataset.py', 'roads',
                            '--pas', args.pas,
                            '--output', paths['access'],
                        ], env, progress, osrm_process,
                        env['OSRM_URL'], osrm_base, osrm_log)
                direct = paths['work'] / 'direct.npy'
                if 'direct' in stages:
                    if osrm_base is None:
                        osrm_base = osrm.find_base(args.osrm_base)
                    osrm_process = run_osrm_stage(
                        'direct', [
                            GENERAL / 'buildDataset.py', 'direct',
                            '--pas', args.pas,
                            '--access', paths['access'],
                        ], env, progress, osrm_process,
                        env['OSRM_URL'], osrm_base, osrm_log)
                elif not direct.exists():
                    direct = paths['work'] / 'direct.npz'
                if 'full' in stages:
                    run_stage('full', [
                        GENERAL / 'buildDataset.py', 'full',
                        '--pas', args.pas, '--access', paths['access'],
                        '--transit', paths['transit'], '--direct', direct,
                        '--output', paths['full'], '--modes', paths['modes'],
                        '--index', paths['index'],
                        '--force',
                    ], env, progress)
            finally:
                progress.close()
            summary = validate_dataset(args.pas, paths)
            cleanup_work(paths)
            write_manifest(args.pas, paths, summary)
            print('DATASET_COMPLET', paths['dataset'])
            print('VALIDATION', summary)

        if args.serve:
            if osrm_process is None:
                osrm_log = paths['work'] / 'osrm.log'
                osrm_process = osrm.start(
                    env['OSRM_URL'], osrm.find_base(args.osrm_base),
                    osrm_log)
            run_stage('serve', [GENERAL / 'server.py'], env)
    finally:
        osrm.stop(
            osrm_process,
            log_path=osrm_log if args.clean_logs else None)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130)
