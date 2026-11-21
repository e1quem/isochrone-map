#!/usr/bin/env python3
"""Single entry point for the car, transit, and isochrone pipeline."""
import argparse
import math
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from general import osrm
from individual.isochrone import cleanup_temporary_files, paths as individual_paths

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
CAR_URL = os.environ.get('OSRM_CAR_URL', 'http://127.0.0.1:5012')
FOOT_URL = os.environ.get('OSRM_FOOT_URL', 'http://127.0.0.1:5011')


def parse_coord(value):
    try:
        lat_text, lon_text = value.split(',', 1)
        lat, lon = float(lat_text.strip()), float(lon_text.strip())
    except (ValueError, AttributeError):
        raise argparse.ArgumentTypeError('coordonnées attendues au format LAT,LON')
    if not math.isfinite(lat) or not -90 <= lat <= 90:
        raise argparse.ArgumentTypeError('latitude invalide')
    if not math.isfinite(lon) or not -180 <= lon <= 180:
        raise argparse.ArgumentTypeError('longitude invalide')
    return lat, lon


def run_script(script_name, arguments, env):
    script_path = SCRIPTS / script_name
    if not script_path.is_file():
        raise FileNotFoundError(f'Script introuvable: {script_path}')
    process = subprocess.Popen(
        [sys.executable, '-B', str(script_path), *arguments],
        cwd=ROOT, env=env, start_new_session=True)
    try:
        returncode = process.wait()
    except KeyboardInterrupt:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        raise
    if returncode in (130, -signal.SIGINT, -signal.SIGTERM):
        raise KeyboardInterrupt
    if returncode:
        raise subprocess.CalledProcessError(returncode, process.args)


def main():
    parser = argparse.ArgumentParser(
        description='Lance les étapes gares, trains et carte isochrone dans l’ordre.')
    parser.add_argument('--nom', required=True, help='nom utilisé dans les fichiers de sortie')
    parser.add_argument('--coord', type=parse_coord, metavar='LAT,LON',
                        help='coordonnées de l’origine, latitude puis longitude')
    parser.add_argument('--lat', type=float, help='latitude (alternative à --coord)')
    parser.add_argument('--lon', type=float, help='longitude (alternative à --coord)')
    parser.add_argument('--budget', type=int, default=60,
                        help='budget en minutes, maximum 60 (défaut : 60)')
    parser.add_argument('--pas', type=float, default=0.25,
                        help='pas de la grille en km (défaut : 0.25)')
    parser.add_argument('--workers', type=int, default=6,
                        help='requêtes OSRM parallèles, ou blocs si plusieurs (défaut : 6)')
    parser.add_argument('--mode', choices=('full', 'estimation'), default='full',
                        help='mode isochrone (défaut : full)')
    parser.add_argument('--debug', action='store_true',
                        help='afficher les journaux détaillés')
    parser.add_argument('--clean-logs', action='store_true',
                        help='supprimer les logs OSRM après arrêt')
    args = parser.parse_args()

    if args.coord is not None:
        if args.lat is not None or args.lon is not None:
            parser.error('utilisez --coord ou bien --lat avec --lon, pas les deux')
        lat, lon = args.coord
    else:
        if args.lat is None or args.lon is None:
            parser.error('indiquez --coord LAT,LON ou les deux options --lat et --lon')
        lat, lon = args.lat, args.lon
        if not math.isfinite(lat) or not -90 <= lat <= 90:
            parser.error('--lat invalide')
        if not math.isfinite(lon) or not -180 <= lon <= 180:
            parser.error('--lon invalide')

    if not 1 <= args.budget <= 60:
        parser.error('--budget doit être compris entre 1 et 60 minutes')
    if not math.isfinite(args.pas) or args.pas <= 0:
        parser.error('--pas doit être strictement positif')
    if args.workers < 1:
        parser.error('--workers doit être supérieur ou égal à 1')

    os.environ['ISOCHRONE_DEBUG'] = '1' if args.debug else '0'
    common = ['--nom', args.nom, '--lat', repr(lat), '--lon', repr(lon),
              '--budget', str(args.budget)]
    env = os.environ | {
        'OSRM_CAR_URL': CAR_URL,
        'OSRM_FOOT_URL': FOOT_URL,
        'ISOCHRONE_PIPELINE': '1',
    }
    services = []
    interrupted = False
    try:
        car_log = ROOT / 'data' / 'temp' / 'osrm-car.log'
        foot_log = ROOT / 'data' / 'temp' / 'osrm-foot.log'
        car_process = osrm.start(
            CAR_URL, osrm.profile_base('car'), car_log)
        services.append(
            (car_process, car_log if car_process is not None else None))
        foot_process = osrm.start(
            FOOT_URL, osrm.profile_base('foot'), foot_log)
        services.append(
            (foot_process, foot_log if foot_process is not None else None))
        stations_started = time.perf_counter()
        run_script('individual/stations.py', [
            *common, '--pas', str(args.pas),
        ], env)
        stations_seconds = time.perf_counter() - stations_started
        jours_started = time.perf_counter()
        run_script('general/trainTransit.py', ['sweep', *common], env)
        jours_seconds = time.perf_counter() - jours_started
        if not args.debug:
            print(
                f'Stations ({stations_seconds:.1f}s) & '
                f'Jours ({jours_seconds:.1f}s)',
                flush=True)
        run_script('individual/isochrone.py', [
            *common, '--mode', args.mode, '--pas', str(args.pas),
            '--workers', str(args.workers),
        ], env)
    except KeyboardInterrupt:
        interrupted = True
        return 130
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        for process, log_path in reversed(services):
            osrm.stop(
                process, quiet=True,
                log_path=log_path if args.clean_logs else None)
        if interrupted:
            cleanup_temporary_files(
                individual_paths(args.nom, args.budget, args.pas), quiet=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
