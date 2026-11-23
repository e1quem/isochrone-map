from pathlib import Path
import subprocess
import argparse
from threading import Event, Thread
import signal
import time
import math
import sys
import os

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))

from individual.isochrone import cleanup_temporary_files, paths as individual_paths
from general import osrm

CAR_URL, FOOT_URL = os.environ.get('OSRM_CAR_URL', 'http://127.0.0.1:5012'), os.environ.get('OSRM_FOOT_URL', 'http://127.0.0.1:5011')


def start_spinner(message):
    stop = Event()

    def animate():
        frames = '|/-\\'
        index = 0
        while not stop.is_set():
            sys.stdout.write(f'\r{frames[index % len(frames)]} {message}')
            sys.stdout.flush()
            index += 1
            if stop.wait(0.1):
                break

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


def parse_coord(value):
    try: lat, lon = map(float, value.split(','))
    except ValueError:
        raise argparse.ArgumentTypeError('coordonnées attendues: LAT,LON') from None

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise argparse.ArgumentTypeError('coordonnées hors limites')
    return lat, lon


def run_script(script_name, arguments, env, spinner=None, ready_path=None):
    script_path = SCRIPTS / script_name

    if not script_path.is_file(): raise FileNotFoundError(f'Script introuvable: {script_path}')

    process = subprocess.Popen(
        [sys.executable, '-B', str(script_path), *arguments],
        cwd=ROOT, env=env, start_new_session=True)

    try:
        while process.poll() is None:
            if (
                    spinner is not None and ready_path is not None
                    and ready_path.is_file()):
                stop_spinner(spinner)
                spinner = None
                ready_path.unlink(missing_ok=True)
            time.sleep(0.05)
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
    return spinner


def main():
    parser = argparse.ArgumentParser(
        description='Lance les étapes gares, trains et carte isochrone dans l’ordre.')
    parser.add_argument('--nom', required=True, help='nom utilisé dans les fichiers de sortie')
    parser.add_argument('--coord', type=parse_coord, metavar='LAT,LON', required=True, help='coordonnées de l’origine, latitude puis longitude')
    parser.add_argument('--budget', type=int, default=60, help='budget en minutes, maximum 60 (défaut : 60)')
    parser.add_argument('--pas', type=float, default=0.25, help='pas de la grille en km (défaut : 0.25)')
    parser.add_argument('--workers', type=int, default=6, help='requêtes OSRM parallèles, ou blocs si plusieurs (défaut : 6)')
    parser.add_argument('--debug', action='store_true', help='afficher les journaux détaillés')
    args = parser.parse_args()

    lat, lon = args.coord

    if not 1 <= args.budget <= 60: parser.error('--budget doit être compris entre 1 et 60 minutes')
    if not math.isfinite(args.pas) or args.pas <= 0: parser.error('--pas doit être strictement positif')
    if args.workers < 1: parser.error('--workers doit être supérieur ou égal à 1')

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
    spinner = None
    try:
        if not args.debug and sys.stdout.isatty():
            spinner = start_spinner('')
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
        stop_spinner(spinner)
        spinner = None
        if not args.debug:
            print(
                f'Stations ({stations_seconds:.1f}s) & '
                f'Jours ({jours_seconds:.1f}s)',
                flush=True)
        progress_marker = ROOT / 'data' / 'temp' / f'progress-{os.getpid()}'
        progress_marker.unlink(missing_ok=True)
        if not args.debug and sys.stdout.isatty():
            spinner = start_spinner('')
            env['ISOCHRONE_PROGRESS_MARKER'] = str(progress_marker)
        try:
            spinner = run_script('individual/isochrone.py', [
                *common, '--pas', str(args.pas),
                '--workers', str(args.workers),
            ], env, spinner, progress_marker)
        finally:
            stop_spinner(spinner)
            spinner = None
            progress_marker.unlink(missing_ok=True)

    except KeyboardInterrupt:
        interrupted = True
        return 130

    finally:
        stop_spinner(spinner)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        for process, log_path in reversed(services):
            osrm.stop(process, quiet=True, log_path=log_path)
        if interrupted:
            cleanup_temporary_files(
                individual_paths(args.nom, args.budget, args.pas), quiet=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
