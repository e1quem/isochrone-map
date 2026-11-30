from urllib.parse import quote, urlparse, urlsplit
from pathlib import Path
import urllib.request
import numpy as np
import subprocess
import threading
import http.client
import shutil
import json
import time
import math
import os

URL = os.environ.get('OSRM_URL', 'http://localhost:5010').rstrip('/')
ROOT = Path(__file__).resolve().parent.parent.parent
RETRY_WAITS = (2, 5, 10)
FRANCE = (41.3, 51.1, -5.2, 9.6)
FRANCE_LAT_REF = 48.584972694523586
KM_PER_DEGREE = 111.195
EARTH_RADIUS_KM = 6371.0088
WALK_KMH = 3
_CONNECTIONS = threading.local()


def _verbose():
    return os.environ.get('ISOCHRONE_DEBUG', '1') != '0'

def haversine_km(lat1, lon1, lat2, lon2, radius=EARTH_RADIUS_KM):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))

def grid_steps(step, lat=FRANCE_LAT_REF):
    return (
        step / KM_PER_DEGREE,
        step / (KM_PER_DEGREE * math.cos(math.radians(lat))))

def dataset_paths(step=5):
    dataset = ROOT / 'data' / f'france-{step:g}km'
    return {
        'dataset': dataset,
        'access': dataset / 'access.npz',
        'transit': dataset / 'transit.npz',
        'full': dataset / 'full.npy',
        'modes': dataset / 'full_modes.npy',
        'index': dataset / 'index.npz',
        'manifest': dataset / 'manifest.json',
        'work': dataset / '.work'}

def ready(url=URL, timeout=2):
    try:
        with urllib.request.urlopen(
                f'{url}/nearest/v1/driving/2.3522,48.8566?number=1',
                timeout=timeout) as response:
            return json.load(response).get('code') == 'Ok'
    except Exception:
        return False

def find_base(explicit):
    if explicit:
        base = Path(explicit)
        if base.suffix == '.mldgr':
            base = base.with_suffix('')
        if not Path(f'{base}.mldgr').is_file():
            raise FileNotFoundError(f'Fichiers OSRM MLD absents pour {base}')
        return base

    return _latest_mld(
        ROOT / 'data' / 'osrm',
        'Aucun fichier .osrm.mldgr dans data/osrm')


def _latest_mld(directory, message):
    candidates = sorted(
        directory.rglob('*.osrm.mldgr'),
        key=lambda path: path.stat().st_mtime,
        reverse=True)
    if not candidates:
        raise FileNotFoundError(message)
    return candidates[0].with_suffix('')


def profile_base(profile):
    return _latest_mld(
        ROOT / 'data' / 'osrm' / profile,
        f'Aucun fichier .mldgr pour le profil {profile}')

def start_process(label, command, ready, log_path, timeout, interval,
                  new_session=False, env=None):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open('a', encoding='utf-8') as log:
        process = subprocess.Popen(
            command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=new_session, env=env)
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                detail = (
                    log_path.read_text(encoding='utf-8')[-2000:]
                    if log_path.is_file() else 'log absent')
                raise RuntimeError(
                    f'{label} s’est arrêté avec {process.returncode}:\n{detail}')
            if ready():
                return process
            time.sleep(interval)
    except KeyboardInterrupt:
        stop_process(process)
        raise
    stop_process(process)
    raise TimeoutError(f'{label} ne répond pas après {timeout}s; voir {log_path}')


def stop_process(process, timeout=15):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=timeout)
    except KeyboardInterrupt:
        process.kill()
        process.wait()
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def start(url, base, log_path, timeout=180):
    if ready(url):
        if _verbose():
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
        '--mmap',
        '--verbosity', 'ERROR',
        '--keepalive-timeout', '600',
        '--port', str(parsed.port or 5000),
        '--max-table-size', '10000',
        str(base),
    ]
    process = start_process(
        'OSRM', command, lambda: ready(url), log_path, timeout, 1, True)
    if _verbose():
        print('OSRM pid', process.pid, flush=True)
    return process


def remove_log(log_path):
    Path(log_path).unlink(missing_ok=True)


def stop(process, quiet=False, log_path=None):
    try:
        if process is not None and process.poll() is None and _verbose() and not quiet:
            print('Arrêt OSRM', process.pid, flush=True)
        stop_process(process)
    finally:
        if log_path is not None:
            remove_log(log_path)


def _request_json_once(url, timeout):
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError(f'URL OSRM invalide: {url}')
    key = (parsed.scheme, parsed.hostname, parsed.port)
    connections = getattr(_CONNECTIONS, 'values', None)
    if connections is None:
        connections = _CONNECTIONS.values = {}
    connection = connections.get(key)
    if connection is None:
        connection_class = (
            http.client.HTTPSConnection if parsed.scheme == 'https'
            else http.client.HTTPConnection)
        connection = connection_class(
            parsed.hostname, parsed.port, timeout=timeout)
        connections[key] = connection
    connection.timeout = timeout
    path = parsed.path or '/'
    if parsed.query:
        path += '?' + parsed.query
    connection.request('GET', path, headers={
        'User-Agent': 'isochrone-map/7.0',
        'Accept': 'application/json',
        'Connection': 'keep-alive',
    })
    response = connection.getresponse()
    body = response.read()
    if response.status >= 400:
        detail = body.decode('utf-8', errors='replace')
        raise RuntimeError(f'HTTP {response.status} {response.reason}: {detail}')
    return json.loads(body)


def _drop_connection(url):
    parsed = urlsplit(url)
    connections = getattr(_CONNECTIONS, 'values', None)
    if connections is None:
        return
    connection = connections.pop((parsed.scheme, parsed.hostname, parsed.port), None)
    if connection is not None:
        connection.close()


def request_json(url, timeout, label, errors, validator=None):
    for attempt in range(4):
        try:
            payload = _request_json_once(url, timeout)
            if payload.get('code') != 'Ok':
                raise RuntimeError(json.dumps(payload, ensure_ascii=False))
            problem = validator(payload) if validator else None
            if problem:
                raise RuntimeError(problem)
            return payload
        except Exception as exc:
            _drop_connection(url)
            errors.append(
                f'{label} tentative {attempt + 1}/4: {type(exc).__name__}: {exc}')
            if isinstance(exc, (ConnectionError, TimeoutError, http.client.HTTPException)):
                continue
            if attempt < len(RETRY_WAITS):
                time.sleep(RETRY_WAITS[attempt])
    return None


def nearest_distance(source, errors, url):
    point = quote(
        f'{source["lon"]:.6f},{source["lat"]:.6f}', safe=',.-')

    def valid(payload):
        waypoints = payload.get('waypoints')
        if not waypoints or waypoints[0].get('distance') is None:
            return 'nearest response has no waypoint distance'
        return None

    payload = request_json(
        f'{url}/nearest/v1/driving/{point}?number=1',
        120, f'nearest source={source["name"]!r}', errors, valid)
    return None if payload is None else float(payload['waypoints'][0]['distance'])


def table_matrix(sources, destinations, errors, label, url=URL):
    coordinates = [(source['lon'], source['lat']) for source in sources]
    coordinates.extend((lon, lat) for _key, lat, lon in destinations)
    path = quote(
        ';'.join(f'{lon:.6f},{lat:.6f}' for lon, lat in coordinates),
        safe=',;.-')
    source_ids = ';'.join(map(str, range(len(sources))))
    first_destination = len(sources)
    destination_ids = ';'.join(map(
        str, range(first_destination, first_destination + len(destinations))))
    request_url = (f'{url}/table/v1/driving/{path}?sources={source_ids}'
                   f'&destinations={destination_ids}&annotations=duration'
                   '&generate_hints=false')

    def valid(payload):
        durations = payload.get('durations')
        source_waypoints = payload.get('sources')
        destination_waypoints = payload.get('destinations')
        if (not isinstance(durations, list) or len(durations) != len(sources) or
                any(not isinstance(row, list) or len(row) != len(destinations)
                    for row in durations) or
                not isinstance(source_waypoints, list) or
                len(source_waypoints) != len(sources) or
                not isinstance(destination_waypoints, list) or
                len(destination_waypoints) != len(destinations)):
            return 'table dimensions or waypoints are unexpected'
        return None

    return request_json(request_url, 600, label, errors, valid)


def waypoint_snaps(waypoints):
    return np.asarray([
        np.inf if point.get('distance') is None else float(point['distance'])
        for point in waypoints
    ], dtype=float)


def table_minutes(sources, destinations, url=URL):
    points = sources + destinations
    path = ';'.join(f'{lon:.6f},{lat:.6f}' for lat, lon in points)
    source_ids = ';'.join(map(str, range(len(sources))))
    destination_ids = ';'.join(
        map(str, range(len(sources), len(points))))
    payload = request_json(
        f'{url}/table/v1/driving/{path}?sources={source_ids}'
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
        'kmh': round(kilometers / minutes * 60) if minutes else 0}
