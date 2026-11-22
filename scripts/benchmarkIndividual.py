#!/usr/bin/env python3
"""Run repeated individual-map benchmarks with warmed OSRM services."""
import csv
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

from general import osrm

MAIN = ROOT / 'scripts' / 'mainIndividual.py'
OUTPUT = ROOT / 'scripts' / 'output' / 'benchmark_individual_rigorous.csv'
LOG_DIR = ROOT / 'scripts' / 'output' / 'benchmark_logs'
DESTINATIONS = (
    ('paris', 'Paris', 48.8566, 2.3522),
    ('toulouse', 'Toulouse', 43.6047, 1.4442),
    ('marseille', 'Marseille', 43.2965, 5.3698),
    ('lyon', 'Lyon', 45.7640, 4.8357),
    ('saint_veran', 'Saint-Veran', 44.7006, 6.8677),
)
STEPS = (1.0, 0.5, 0.25)
ORDERS = ((6, 4, 2), (4, 2, 6), (2, 6, 4))
FIELDS = (
    'nom', 'destination', 'latitude', 'longitude', 'pas_km', 'workers',
    'repetition', 'position', 'duree_secondes', 'stations_secondes',
    'transit_secondes', 'isochrone_secondes', 'log',
)


def run_one(name, lat, lon, step, workers):
    log_path = LOG_DIR / f'{name}.log'
    with log_path.open('w', encoding='utf-8') as log:
        started = time.perf_counter()
        subprocess.run([
            sys.executable, '-B', str(MAIN), '--nom', name,
            '--coord', f'{lat},{lon}', '--budget', '60',
            '--pas', str(step), '--workers', str(workers), '--debug',
        ], cwd=ROOT, check=True, stdout=log, stderr=subprocess.STDOUT)
        return time.perf_counter() - started, log_path


def stage_times(log_path):
    lines = log_path.read_text(encoding='utf-8', errors='replace').splitlines()
    times = [float(line.split()[1]) for line in lines if line.startswith('TIME ')]
    total = [float(line.split()[1]) for line in lines if line.startswith('SECONDS ')]
    if len(times) != 2 or len(total) != 1 or 'ERROR_COUNT 0' not in lines:
        raise RuntimeError(f'Run incomplet ou log inattendu: {log_path}')
    return times[0], times[1], total[0]


def main():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    completed = set()
    if OUTPUT.exists():
        with OUTPUT.open(encoding='utf-8', newline='') as source:
            completed = {row['nom'] for row in csv.DictReader(source)}

    runs = []
    for repetition, order in enumerate(ORDERS, 1):
        for slug, destination, lat, lon in DESTINATIONS:
            for step in STEPS:
                for position, workers in enumerate(order, 1):
                    name = (
                        f'bench_rig_r{repetition}_{slug}_'
                        f'w{workers}_p{int(step * 1000)}')
                    runs.append((
                        name, destination, lat, lon, step, workers,
                        repetition, position,
                    ))
    assert len(runs) == 135 and len({run[0] for run in runs}) == 135

    services = [
        process
        for url, profile in (
            ('http://127.0.0.1:5012', 'car'),
            ('http://127.0.0.1:5011', 'foot'),
        )
        if (process := osrm.start(
            url, osrm.profile_base(profile),
            ROOT / 'data' / 'temp' / f'osrm-{profile}.log',
        )) is not None
    ]
    try:
        print('Warm-up OSRM...', flush=True)
        _, warmup_log = run_one('bench_rig_warmup', 48.8566, 2.3522, 1.0, 6)
        stage_times(warmup_log)

        with OUTPUT.open('a', encoding='utf-8', newline='') as output:
            writer = csv.DictWriter(output, fieldnames=FIELDS)
            if output.tell() == 0:
                writer.writeheader()
            for index, (
                    name, destination, lat, lon, step, workers,
                    repetition, position) in enumerate(runs, 1):
                if name in completed:
                    print(f'[{index}/135] deja fait: {name}', flush=True)
                    continue
                print(
                    f'[{index}/135] {destination} pas={step:g}km '
                    f'workers={workers} repetition={repetition}', flush=True)
                seconds, log_path = run_one(name, lat, lon, step, workers)
                stations, transit, isochrone = stage_times(log_path)
                writer.writerow({
                    'nom': name,
                    'destination': destination,
                    'latitude': lat,
                    'longitude': lon,
                    'pas_km': step,
                    'workers': workers,
                    'repetition': repetition,
                    'position': position,
                    'duree_secondes': f'{seconds:.3f}',
                    'stations_secondes': stations,
                    'transit_secondes': transit,
                    'isochrone_secondes': isochrone,
                    'log': str(log_path.relative_to(ROOT)),
                })
                output.flush()
                os.fsync(output.fileno())
                print(f'    termine en {seconds:.1f}s', flush=True)
    except KeyboardInterrupt:
        return 130
    finally:
        for process in reversed(services):
            osrm.stop(process, quiet=True)

    print(f'CSV: {OUTPUT}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
