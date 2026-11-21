#!/usr/bin/env python3
"""Serve the precomputed France map and its interactive APIs."""
import argparse
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

from general import osrm
from general import trainTransit as transit

DATASET = Path(os.environ.get(
    'ISOCHRONE_DATASET', osrm.dataset_paths()['dataset']))
LS = 5 / 111.195
LO = 5 / (111.195 * math.cos(math.radians(48.584972694523586)))
LMAX = 800
ADDOK_URL = os.environ.get('ADDOK_URL', 'http://127.0.0.1:7878').rstrip('/')
ADDOK_CONFIG = ROOT / 'scripts' / 'general' / 'addok.conf'
REDIS_CONFIG = Path(
    os.environ.get('REDIS_CONFIG', '/opt/homebrew/etc/redis.conf'))
REDIS_LOG = ROOT / 'data' / 'temp' / 'redis.log'
ADDOK_LOG = ROOT / 'data' / 'temp' / 'addok.log'

with np.load(DATASET / 'access.npz') as data:
    V = data['V']
    M = data['M']
    KEYS = data['keys']
    station_ids = [str(value) for value in data['station_ids']]
with np.load(DATASET / 'transit.npz') as data:
    if [str(value) for value in data['ids']] != station_ids:
        raise ValueError('Les gares de transit.npz et access.npz diffèrent')
    T = np.asarray(data['train'], dtype=np.float64)
with np.load(DATASET / 'index.npz') as data:
    ORIGIN_KEYS = data['origin_keys']
    DESTINATION_KEYS = data['destination_keys']
    COUNT = data['count']

OK_ORIGIN = np.isfinite(V).any(axis=1)
OK_DESTINATION = np.isfinite(M).any(axis=0)
CORSE_ORIGIN = (
    (ORIGIN_KEYS[:, 0] * LS < 43.1)
    & (ORIGIN_KEYS[:, 1] * LO > 8.4)
)
INDEX_BODY = json.dumps(
    {'o': ORIGIN_KEYS.tolist(), 'd': DESTINATION_KEYS.tolist()},
    separators=(',', ':'),
).encode()

stops, stop_station, station_info, days, transfers = transit.load_network()
headsign = {
    row['trip_id']: row['trip_headsign']
    for row in transit.read_csv(transit.GTFS / 'trips.txt')
}


def snap(mask, lat, lon):
    i0, j0 = round(lat / LS), round(lon / LO)
    indices = np.flatnonzero(mask)
    nearest = np.argmin(
        (KEYS[indices, 0] - i0) ** 2 + (KEYS[indices, 1] - j0) ** 2)
    return int(indices[nearest])


def station_coordinate(station_id):
    station = station_info[station_id]
    return float(station['stop_lat']), float(station['stop_lon'])


def redis_ready():
    try:
        with socket.create_connection(('127.0.0.1', 6379), timeout=1) as client:
            client.sendall(b'*1\r\n$4\r\nPING\r\n')
            return client.recv(32).startswith(b'+PONG')
    except OSError:
        return False


def addok_ready():
    if not redis_ready():
        return False
    try:
        with urllib.request.urlopen(
                f'{ADDOK_URL}/search/?q=Paris&limit=1', timeout=2) as response:
            return response.status == 200
    except Exception:
        return False


def addok_executable():
    candidates = [
        os.environ.get('ADDOK_EXECUTABLE'),
        ROOT / '.addok-venv' / 'bin' / 'addok',
        shutil.which('addok'),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    raise FileNotFoundError(
        'Addok absent. Crée .addok-venv et installe addok, addok-fr, addok-france.')


def start_redis():
    if redis_ready():
        return None
    executable = shutil.which('redis-server')
    if not executable:
        raise FileNotFoundError('redis-server introuvable dans le PATH')
    if not REDIS_CONFIG.is_file():
        raise FileNotFoundError(f'Configuration Redis absente: {REDIS_CONFIG}')
    log_path = REDIS_LOG
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open('a', encoding='utf-8') as log:
        process = subprocess.Popen(
            [executable, str(REDIS_CONFIG)],
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                f'Redis s’est arrêté avec {process.returncode}; voir {log_path}')
        if redis_ready():
            return process
        time.sleep(0.2)
    process.terminate()
    raise TimeoutError(f'Redis ne répond pas; voir {log_path}')


def stop_redis(process):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def start_addok():
    if addok_ready():
        return None
    log_path = ADDOK_LOG
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open('a', encoding='utf-8') as log:
        process = subprocess.Popen(
            [str(addok_executable()), '--config', str(ADDOK_CONFIG),
             'serve', '--host', '127.0.0.1', '--port', '7878'],
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                f'Addok s’est arrêté avec {process.returncode}; voir {log_path}')
        if addok_ready():
            return process
        time.sleep(0.5)
    process.terminate()
    raise TimeoutError(f'Addok ne répond pas; voir {log_path}')


def stop_addok(process):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    process.wait(timeout=5)


def addok_request(path, query):
    url = f'{ADDOK_URL}{path}' + (f'?{query}' if query else '')
    with urllib.request.urlopen(url, timeout=10) as response:
        return response.read()


def itinerary(origin_lat, origin_lon, destination_lat, destination_lon):
    origin = snap(OK_ORIGIN, origin_lat, origin_lon)
    destination = snap(OK_DESTINATION, destination_lat, destination_lon)
    candidates = V[origin].astype(np.float64)[:, None] + T
    best_start = np.argmin(candidates, axis=0)
    totals = (
        candidates[best_start, np.arange(len(station_ids))]
        + M[:, destination].astype(np.float64)
    )
    top = np.argsort(totals)[:60]
    end_stations = sorted(set(top.tolist()) | set(np.argsort(M[:, destination])[:15]))
    start_stations = sorted(
        set(best_start[top].tolist()) | set(np.argsort(V[origin])[:15]))
    start_drive = osrm.table_minutes(
        [(origin_lat, origin_lon)],
        [station_coordinate(station_ids[index]) for index in start_stations],
    )[0]
    end_drive = osrm.table_minutes(
        [station_coordinate(station_ids[index]) for index in end_stations],
        [(destination_lat, destination_lon)],
    )[:, 0]
    refined = (
        start_drive[:, None]
        + T[np.ix_(start_stations, end_stations)]
        + end_drive[None, :]
    )
    start_index, end_index = np.unravel_index(
        np.argmin(refined), refined.shape)
    start_station = start_stations[start_index]
    end_station = end_stations[end_index]
    total = float(refined[start_index, end_index])

    try:
        direct = osrm.route_leg(
            (origin_lat, origin_lon), (destination_lat, destination_lon))
    except Exception:
        direct = None
    if direct and (
            not np.isfinite(total)
            or start_station == end_station
            or direct['min'] <= total):
        return {'mode': 'car', 'total': direct['min'], 'legs': [direct]}
    if not np.isfinite(total):
        return {'error': 'Aucun trajet trouvé.'}

    start_id = station_ids[start_station]
    end_id = station_ids[end_station]
    best = transit.best_journey(
        start_id, end_id, T[start_station, end_station], days,
        transfers, stop_station)
    if best is None:
        return {'error': 'Détail du train introuvable.'}

    (elapsed, stop_id, predecessor), date, trips = best
    raw = transit.journey_legs(stop_id, predecessor)

    legs = [osrm.route_leg(
        (origin_lat, origin_lon), station_coordinate(start_id))]
    for trip, board_index, alight_index in raw:
        sequence, route_type = trips[trip]
        board = sequence[board_index]
        alight = sequence[alight_index]
        legs.append({
            'type': 'train',
            'num': headsign.get(trip, '?'),
            'rtype': route_type,
            'from': stops[board[0]]['stop_name'],
            'to': stops[alight[0]]['stop_name'],
            'dep': transit.hhmm(board[2]),
            'arr': transit.hhmm(alight[1]),
            'min': round((alight[1] - board[2]) / 60),
            'coords': [
                [float(stops[board[0]]['stop_lat']),
                 float(stops[board[0]]['stop_lon'])],
                [float(stops[alight[0]]['stop_lat']),
                 float(stops[alight[0]]['stop_lon'])],
            ],
        })
    legs.append(osrm.route_leg(
        station_coordinate(end_id), (destination_lat, destination_lon)))
    return {
        'mode': 'train',
        'total': round(total, 1),
        'jour': date.isoformat(),
        'legs': legs,
    }


class Handler(SimpleHTTPRequestHandler):
    def send_body(
            self, body, content_type='application/json; charset=utf-8',
            status=200):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, payload, status=200):
        self.send_body(
            json.dumps(payload, ensure_ascii=False).encode('utf-8'),
            status=status)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == '/api/index':
            self.send_body(INDEX_BODY)
            return
        if parsed.path == '/api/optimum':
            try:
                limit = max(
                    0, min(LMAX, int(float(parse_qs(parsed.query)['max'][0]))))
                counts = COUNT[:, limit].astype(np.int64)
                counts[CORSE_ORIGIN] = -1
                origin = int(np.argmax(counts))
                result = {
                    'lat': float(ORIGIN_KEYS[origin][0] * LS),
                    'lon': float(ORIGIN_KEYS[origin][1] * LO),
                    'count': int(counts[origin]),
                }
            except Exception as exc:
                result = {'error': str(exc)}
            self.json_response(result)
            return
        if parsed.path == '/api/itineraire':
            try:
                query = {
                    key: float(values[0])
                    for key, values in parse_qs(parsed.query).items()
                }
                result = itinerary(
                    query['olat'], query['olon'],
                    query['dlat'], query['dlon'])
            except Exception as exc:
                result = {'error': str(exc)}
            self.json_response(result)
            return
        if parsed.path in ('/api/addok/search/', '/api/addok/reverse/'):
            try:
                body = addok_request(
                    parsed.path.removeprefix('/api/addok'), parsed.query)
            except Exception as exc:
                self.json_response({'error': str(exc)}, status=502)
            else:
                self.send_body(body)
            return
        super().do_GET()

    def translate_path(self, path):
        if urlparse(path).path == '/dataset/full.npy':
            return str(DATASET / 'full.npy')
        if urlparse(path).path == '/dataset/full_modes.npy':
            return str(DATASET / 'full_modes.npy')
        return super().translate_path(path)

    def send_head(self):
        requested = self.headers.get('Range')
        path = self.translate_path(self.path)
        self._left = None
        if not requested or not os.path.isfile(path):
            return super().send_head()
        match = re.fullmatch(r'bytes=(\d+)-(\d*)', requested)
        if not match:
            self.send_error(416)
            return None
        size = os.path.getsize(path)
        start = int(match.group(1))
        end = min(
            int(match.group(2)) if match.group(2) else size - 1, size - 1)
        if start > end or start >= size:
            self.send_error(416)
            return None
        source = open(path, 'rb')
        source.seek(start)
        self.send_response(206)
        self.send_header('Content-Type', self.guess_type(path))
        self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
        self.end_headers()
        self._left = end - start + 1
        return source

    def copyfile(self, source, outputfile):
        left = self._left
        if left is None:
            super().copyfile(source, outputfile)
            return
        while left > 0:
            chunk = source.read(min(65536, left))
            if not chunk:
                break
            outputfile.write(chunk)
            left -= len(chunk)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--clean-logs', action='store_true',
        default=os.environ.get('ISOCHRONE_CLEAN_LOGS') == '1',
        help='supprimer les logs Redis et Addok après arrêt')
    args = parser.parse_args()
    os.chdir(ROOT)
    redis_process = start_redis()
    try:
        addok_process = start_addok()
        try:
            ThreadingHTTPServer(('', 8000), Handler).serve_forever()
        finally:
            stop_addok(addok_process)
    finally:
        stop_redis(redis_process)
        if args.clean_logs:
            osrm.remove_log(REDIS_LOG)
            osrm.remove_log(ADDOK_LOG)


if __name__ == '__main__':
    main()
