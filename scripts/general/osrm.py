from urllib.parse import quote, urlparse, urlsplit
from functools import lru_cache
from pathlib import Path
import urllib.request
import numpy as np
import http.client
import subprocess
import threading
import shutil
import json
import time
import math
import os

# Constant, mostly geographic
URL = os.environ.get('OSRM_URL', 'http://localhost:5010').rstrip('/')
ROOT = Path(__file__).resolve().parent.parent.parent
RETRY_WAITS = (2, 5, 10)
EARTH_RADIUS_KM = 6371.0088
WALK_KMH = 3
_CONNECTIONS = threading.local()
CELL_METERS = 200
_A, _INV_F = 6378137.0, 298.257222101
_E2 = 1 - (1 - 1 / _INV_F) ** 2
_E = math.sqrt(_E2)
_LAT0, _LON0 = math.radians(52), math.radians(10)
_FALSE_E = 4321000.0
_FALSE_N = 3210000.0
_FRANCE_XY = (
    3052383.7378340513, 4292981.105159764,
    2022241.529277574, 3220260.0040992056)


# ### UTILS ###
def _verbose():
    return os.environ.get('ISOCHRONE_DEBUG', '1') != '0'

def haversine_km(lat1, lon1, lat2, lon2, radius=EARTH_RADIUS_KM):
    """Distance grand-cercle en km entre deux points en degrés."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))


def _authalic_q(latitude):
    sine = np.sin(latitude)
    return (1 - _E2) * (
        sine / (1 - _E2 * sine * sine)
        - np.log((1 - _E * sine) / (1 + _E * sine)) / (2 * _E))


def _scalar(value):
    value = np.asarray(value)
    return float(value) if value.ndim == 0 else value


_QP = float(_authalic_q(math.pi / 2))
_RQ = _A * math.sqrt(_QP / 2)
_BETA0 = math.asin(float(_authalic_q(_LAT0)) / _QP)
_D = math.cos(_LAT0) / (
    math.sqrt(1 - _E2 * math.sin(_LAT0) ** 2)
    * math.sqrt(_QP / 2) * math.cos(_BETA0))


def latlon_to_xy(latitude, longitude):
    """Conversion WGS84 vers LAEA INSEE en mètres."""
    latitude = np.asarray(latitude, dtype=float)
    delta_lon = np.radians(longitude) - _LON0
    beta = np.arcsin(np.clip(_authalic_q(np.radians(latitude)) / _QP, -1, 1))
    scale = _RQ * np.sqrt(2 / (
        1 + math.sin(_BETA0) * np.sin(beta)
        + math.cos(_BETA0) * np.cos(beta) * np.cos(delta_lon)))
    return (
        _scalar(_FALSE_E + _D * scale * np.cos(beta) * np.sin(delta_lon)),
        _scalar(_FALSE_N + scale / _D * (
            math.cos(_BETA0) * np.sin(beta)
            - math.sin(_BETA0) * np.cos(beta) * np.cos(delta_lon))))


def xy_to_latlon(x, y):
    """Convertit LAEA INSEE en mètres vers WGS84 en degrés"""
    dx = (np.asarray(x, dtype=float) - _FALSE_E) / _D
    dy = (np.asarray(y, dtype=float) - _FALSE_N) * _D
    rho = np.hypot(dx, dy)
    c = 2 * np.arcsin(np.clip(rho / (2 * _RQ), 0, 1))
    beta = np.arcsin(np.clip(
        np.cos(c) * math.sin(_BETA0)
        + dy * np.sin(c) * math.cos(_BETA0) / np.where(rho == 0, 1, rho),
        -1, 1))
    longitude = _LON0 + np.arctan2(
        dx * np.sin(c),
        rho * math.cos(_BETA0) * np.cos(c)
        - dy * math.sin(_BETA0) * np.sin(c))
    latitude = beta
    target_q = _QP * np.sin(beta)
    for _ in range(8):
        sine = np.sin(latitude)
        derivative = (
            2 * (1 - _E2) * np.cos(latitude)
            / (1 - _E2 * sine * sine) ** 2)
        latitude -= (_authalic_q(latitude) - target_q) / derivative
    return (
        _scalar(np.degrees(latitude)),
        _scalar((np.degrees(longitude) + 180) % 360 - 180))


def cell_index(latitude, longitude, step_m):
    """Retourne l'indice de cellule contenant un point."""
    x, y = latlon_to_xy(latitude, longitude)
    return math.floor(x / step_m), math.floor(y / step_m)


def cell_center(i, j, step_m):
    """Centre d'une cellule en latitude, longitude."""
    return xy_to_latlon((i + 0.5) * step_m, (j + 0.5) * step_m)


def cell_corners(i, j, step_m):
    """Quatre coins d'une cellule."""
    x0, y0 = i * step_m, j * step_m
    x1, y1 = x0 + step_m, y0 + step_m
    return [
        xy_to_latlon(x0, y0), xy_to_latlon(x1, y0),
        xy_to_latlon(x1, y1), xy_to_latlon(x0, y1)]


def index_bounds(step_m):
    """Bornes de cellules couvrant l'aire métropolitaine codée dans osrm."""
    x0, x1, y0, y1 = _FRANCE_XY
    return (
        math.floor(x0 / step_m), math.ceil(x1 / step_m),
        math.floor(y0 / step_m), math.ceil(y1 / step_m))


def _in_ring(longitude, latitude, ring):
    """Teste des points contre un anneau GeoJSON par ray casting."""
    inside = np.zeros(longitude.shape, dtype=bool)
    previous_x, previous_y = ring[-1]
    for current_x, current_y in ring:
        with np.errstate(divide="ignore", invalid="ignore"):
            inside ^= (
                ((current_y > latitude) != (previous_y > latitude))
                & (longitude < (
                    (previous_x - current_x) * (latitude - current_y)
                    / (previous_y - current_y) + current_x)))
        previous_x, previous_y = current_x, current_y
    return inside


@lru_cache(maxsize=1)
def _metropolitan_polygons():
    """Charge une fois les polygones métropolitains hors Corse et DOM."""
    path = ROOT / "maps" / "contents" / "departements.geojson"
    with path.open(encoding="utf-8") as source:
        features = json.load(source)["features"]
    polygons = []
    for feature in features:
        code = feature["properties"]["code"]
        if len(code) != 2 or code in {"2A", "2B"}:
            continue
        geometry = feature["geometry"]
        components = (
            [geometry["coordinates"]]
            if geometry["type"] == "Polygon"
            else geometry["coordinates"])
        for rings in components:
            outer = np.asarray(rings[0], dtype=float)
            polygons.append((
                outer,
                [np.asarray(ring, dtype=float) for ring in rings[1:]],
                (outer[:, 0].min(), outer[:, 1].min(),
                 outer[:, 0].max(), outer[:, 1].max())))
    return tuple(polygons)


def in_scope(latitude, longitude):
    """Vrai pour les points dans la métropole hors Corse."""
    latitude = np.asarray(latitude, dtype=float)
    longitude = np.asarray(longitude, dtype=float)
    included = np.zeros(np.broadcast(latitude, longitude).shape, dtype=bool)
    for outer, holes, (west, south, east, north) in _metropolitan_polygons():
        candidates = (
            (latitude >= south) & (latitude <= north)
            & (longitude >= west) & (longitude <= east) & ~included)
        if not candidates.any():
            continue
        inside = _in_ring(longitude[candidates], latitude[candidates], outer)
        for hole in holes:
            inside &= ~_in_ring(
                longitude[candidates], latitude[candidates], hole)
        included[candidates] |= inside
    return bool(included) if included.ndim == 0 else included


def cells(step_m):
    """Liste les centres de cellules dans le périmètre, avec leur clé."""
    i0, i1, j0, j1 = index_bounds(step_m)
    ii, jj = np.meshgrid(
        np.arange(i0, i1, dtype=np.int64),
        np.arange(j0, j1, dtype=np.int64),
        indexing="ij")
    latitude, longitude = xy_to_latlon(
        (ii + 0.5) * step_m, (jj + 0.5) * step_m)
    mask = in_scope(latitude, longitude)
    return [
        ((int(i), int(j)), float(lat), float(lon))
        for (i, j), lat, lon in zip(
            np.stack((ii[mask], jj[mask]), axis=1),
            latitude[mask], longitude[mask])]


def waypoint_snaps(waypoints):
    """Distances de snap; force inf quand OSRM ne donne pas de distance."""
    return np.asarray([
        np.inf if point.get('distance') is None else float(point['distance'])
        for point in waypoints
    ], dtype=float)


# ### CORE ###
def dataset_paths(step=5):
    """Chemins pour un jeu france-{step}km-laea."""
    dataset = ROOT / 'data' / f'france-{step:g}km-laea'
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
    """Teste OSRM avec un nearest sur Paris."""
    try:
        with urllib.request.urlopen(
                f'{url}/nearest/v1/driving/2.3522,48.8566?number=1',
                timeout=timeout) as response:
            return json.load(response).get('code') == 'Ok'
    except Exception:
        return False

def find_base(explicit):
    """Résout un chemin MLD explicite ou prend le dernier fichier trouvé."""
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
    """Retourne le MLD le plus récent, sans suffixe `.mldgr`."""
    candidates = sorted(
        directory.rglob('*.osrm.mldgr'),
        key=lambda path: path.stat().st_mtime,
        reverse=True)
    if not candidates:
        raise FileNotFoundError(message)
    return candidates[0].with_suffix('')


def profile_base(profile):
    """Retourne le dernier MLD d'un profil, `car` en usage courant."""
    return _latest_mld(
        ROOT / 'data' / 'osrm' / profile,
        f'Aucun fichier .mldgr pour le profil {profile}')

def start_process(label, command, ready, log_path, timeout, interval, new_session=False, env=None):
    """Démarre un process loggé
    """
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
    """Termine puis tue le process"""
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
    """Réutilise OSRM s'il répond, sinon le démarre en MLD local.

    Retourne None quand le service existant est réutilisé. Une URL non locale est refusée.
    """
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
    """Supprime le log OSRM s'il existe."""
    Path(log_path).unlink(missing_ok=True)


def stop(process, quiet=False, log_path=None):
    """Arrête OSRM puis supprime son log éventuel."""
    try:
        if process is not None and process.poll() is None and _verbose() and not quiet:
            print('Arrêt OSRM', process.pid, flush=True)
        stop_process(process)
    finally:
        if log_path is not None:
            remove_log(log_path)


def _request_json_once(url, timeout):
    """Fait une requête JSON keep-alive par hôte et port du thread courant."""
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
    """Ferme et oublie la connexion keep-alive associée à l'URL."""
    parsed = urlsplit(url)
    connections = getattr(_CONNECTIONS, 'values', None)
    if connections is None:
        return
    connection = connections.pop((parsed.scheme, parsed.hostname, parsed.port), None)
    if connection is not None:
        connection.close()


def request_json(url, timeout, label, errors, validator=None):
    """Requête JSON avec 4 tentatives et backoff réseau.

    Chaque échec est ajouté à `errors`. Retourne None si aucune réponse valide.
    """
    for attempt in range(4):
        try:
            payload = _request_json_once(url, timeout)
            if payload.get('code') != 'Ok':
                raise RuntimeError(json.dumps(payload, ensure_ascii=False))
            problem = validator(payload) if validator else None
            if problem:
                raise RuntimeError(problem)
            return payload
        except (
                OSError,
                TimeoutError,
                http.client.HTTPException,
                json.JSONDecodeError,
                RuntimeError) as exc:
            _drop_connection(url)
            errors.append(
                f'{label} tentative {attempt + 1}/4: {type(exc).__name__}: {exc}')
            if isinstance(exc, (ConnectionError, TimeoutError, http.client.HTTPException)):
                continue
            if attempt < len(RETRY_WAITS):
                time.sleep(RETRY_WAITS[attempt])
    return None


def nearest_distance(source, errors, url):
    """Distance de snap OSRM au point source, None si la requête échoue."""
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
    """Matrice OSRM source-destination, durée brute en secondes.

    Valide les dimensions de la réponse avant de la retourner.
    """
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


def table_minutes(sources, destinations, url=URL):
    """Matrice OSRM en minutes, None converti en inf."""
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
    """Détail d'un trajet voiture pour l'affichage serveur.

    Les points sont `(lat, lon)` et le retour utilise km, min et km/h.
    """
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
