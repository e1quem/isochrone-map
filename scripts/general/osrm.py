"""Small shared client for the local OSRM service."""
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote
from urllib.parse import urlparse

import numpy as np

URL = os.environ.get('OSRM_URL', 'http://localhost:5010').rstrip('/')
ROOT = Path(__file__).resolve().parent.parent.parent
RETRY_WAITS = (2, 5, 10)


def dataset_paths(step=5):
    dataset = ROOT / 'data' / 'datasets' / f'france-{step:g}km'
    return {
        'dataset': dataset,
        'access': dataset / 'access.npz',
        'transit': dataset / 'transit.npz',
        'full': dataset / 'full.npy',
        'index': dataset / 'index.npz',
        'manifest': dataset / 'manifest.json',
        'work': dataset / '.work',
    }


def ready(url=URL, timeout=2):
    try:
        with urllib.request.urlopen(
                f'{url}/nearest/v1/driving/2.3522,48.8566?number=1',
                timeout=timeout) as response:
            return json.load(response).get('code') == 'Ok'
    except Exception:
        return False


def find_base(explicit=None):
    if explicit:
        base = Path(explicit)
        if base.suffix == '.mldgr':
            base = base.with_suffix('')
        if not Path(f'{base}.mldgr').is_file():
            raise FileNotFoundError(f'Fichiers OSRM MLD absents pour {base}')
        return base
    candidates = sorted(
        (ROOT / 'data' / 'osrm').rglob('*.osrm.mldgr'),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError('Aucun fichier .osrm.mldgr dans data/osrm')
    return candidates[0].with_suffix('')


def start(url, base, log_path, timeout=180):
    if ready(url):
        print('OSRM réutilisé', url, flush=True)
        return None
    parsed = urlparse(url)
    if parsed.hostname not in ('127.0.0.1', 'localhost'):
        raise RuntimeError(f'Gestion locale impossible pour OSRM: {url}')
    executable = shutil.which('osrm-routed')
    if not executable:
        raise FileNotFoundError('osrm-routed introuvable dans le PATH')
    command = [
        executable,
        '--algorithm', 'mld',
        '--port', str(parsed.port or 5000),
        '--max-table-size', '10000',
        str(base),
    ]
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open('a', encoding='utf-8') as log:
        process = subprocess.Popen(
            command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    print('OSRM démarré pid', process.pid, 'log', log_path, flush=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            detail = log_path.read_text(encoding='utf-8')[-2000:]
            raise RuntimeError(
                f'OSRM s’est arrêté avec {process.returncode}:\n{detail}')
        if ready(url):
            return process
        time.sleep(1)
    process.terminate()
    raise TimeoutError(f'OSRM ne répond pas après {timeout}s; voir {log_path}')


def stop(process):
    if process is None or process.poll() is not None:
        return
    print('Arrêt OSRM', process.pid, flush=True)
    process.terminate()
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def request_json(url, timeout, label, errors, validator=None):
    for attempt in range(4):
        try:
            request = urllib.request.Request(
                url, headers={'User-Agent': 'IsochroneMap/7.0'})
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    payload = json.load(response)
            except urllib.error.HTTPError as exc:
                body = exc.read().decode('utf-8', errors='replace')
                raise RuntimeError(f'HTTP {exc.code} {exc.reason}: {body}') from exc
            if payload.get('code') != 'Ok':
                raise RuntimeError(json.dumps(payload, ensure_ascii=False))
            problem = validator(payload) if validator else None
            if problem:
                raise RuntimeError(problem)
            return payload
        except Exception as exc:
            errors.append(
                f'{label} tentative {attempt + 1}/4: {type(exc).__name__}: {exc}')
            if attempt < len(RETRY_WAITS):
                time.sleep(RETRY_WAITS[attempt])
    return None


def nearest_distance(source, errors):
    point = quote(
        f'{source["lon"]:.6f},{source["lat"]:.6f}', safe=',.-')

    def valid(payload):
        waypoints = payload.get('waypoints')
        if not waypoints or waypoints[0].get('distance') is None:
            return 'nearest response has no waypoint distance'
        return None

    payload = request_json(
        f'{URL}/nearest/v1/driving/{point}?number=1',
        120, f'nearest source={source["name"]!r}', errors, valid)
    return None if payload is None else float(payload['waypoints'][0]['distance'])


def table_matrix(sources, destinations, errors, label):
    coordinates = [(source['lon'], source['lat']) for source in sources]
    coordinates.extend((lon, lat) for _key, lat, lon in destinations)
    path = quote(
        ';'.join(f'{lon:.6f},{lat:.6f}' for lon, lat in coordinates),
        safe=',;.-')
    source_ids = ';'.join(map(str, range(len(sources))))
    first_destination = len(sources)
    destination_ids = ';'.join(map(
        str, range(first_destination, first_destination + len(destinations))))
    url = (f'{URL}/table/v1/driving/{path}?sources={source_ids}'
           f'&destinations={destination_ids}&annotations=duration')

    def valid(payload):
        durations = payload.get('durations')
        waypoints = payload.get('destinations')
        if (not isinstance(durations, list) or len(durations) != len(sources) or
                any(not isinstance(row, list) or len(row) != len(destinations)
                    for row in durations) or
                not isinstance(waypoints, list) or len(waypoints) != len(destinations)):
            return 'table dimensions or destination waypoints are unexpected'
        return None

    return request_json(url, 600, label, errors, valid)


def waypoint_snaps(waypoints):
    return np.asarray([
        np.inf if point.get('distance') is None else float(point['distance'])
        for point in waypoints
    ], dtype=float)


def table_minutes(sources, destinations):
    points = sources + destinations
    path = ';'.join(f'{lon:.6f},{lat:.6f}' for lat, lon in points)
    source_ids = ';'.join(map(str, range(len(sources))))
    destination_ids = ';'.join(
        map(str, range(len(sources), len(points))))
    payload = request_json(
        f'{URL}/table/v1/driving/{path}?sources={source_ids}'
        f'&destinations={destination_ids}&annotations=duration',
        60, 'table_minutes', [])
    if payload is None:
        raise RuntimeError('OSRM table request failed')
    return np.asarray([
        [np.inf if value is None else value / 60 for value in row]
        for row in payload['durations']
    ], dtype=float)


def route_leg(start, end):
    url = (f'{URL}/route/v1/driving/'
           f'{start[1]:.6f},{start[0]:.6f};{end[1]:.6f},{end[0]:.6f}'
           '?overview=simplified&geometries=geojson')
    payload = request_json(url, 60, 'route', [])
    if payload is None:
        raise RuntimeError('OSRM route request failed')
    route = payload['routes'][0]
    kilometers = route['distance'] / 1000
    minutes = route['duration'] / 60
    return {
        'type': 'car',
        'coords': [[lat, lon] for lon, lat in route['geometry']['coordinates']],
        'km': round(kilometers, 1),
        'min': round(minutes, 1),
        'kmh': round(kilometers / minutes * 60) if minutes else 0,
    }
