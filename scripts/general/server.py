from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from pathlib import Path
import urllib.request
import numpy as np
import json
import sys
import os
import re

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

from general import osrm, trainTransit as transit

DATASET = Path(os.environ.get('ISOCHRONE_DATASET', osrm.dataset_paths()['dataset']))
LMAX = 800
GEOCODER_URL = 'https://data.geopf.fr/geocodage'
DEBUG = os.environ.get('ISOCHRONE_DEBUG') == '1'
with (DATASET / 'manifest.json').open(encoding='utf-8') as manifest_file: STEP_M = int(json.load(manifest_file)['grid']['step_m'])


with np.load(DATASET / 'access.npz') as data:
    # V va cellule -> gare, M va gare -> cellule; durées en minutes.
    V = data['V']
    M = data['M']
    KEYS = data['keys']
    station_ids = [str(value) for value in data['station_ids']]
with np.load(DATASET / 'transit.npz') as data:
    if [str(value) for value in data['ids']] != station_ids:
        raise ValueError('Les gares de transit.npz et access.npz diffèrent')
    T = np.asarray(data['train'], dtype=np.float32)
with np.load(DATASET / 'index.npz') as data:
    ORIGIN_KEYS = data['keys']
    COUNT = data['count']

OK_ORIGIN = np.isfinite(V).any(axis=1)
OK_DESTINATION = np.isfinite(M).any(axis=0)
INDEX_BODY = json.dumps(
    {'k': ORIGIN_KEYS.tolist(), 'step_m': STEP_M},
    separators=(',', ':'),
).encode()

stops, stop_station, station_info, days, transfers = transit.load_network()
# Headsign par trip_id pour afficher le libellé/destination du train.
headsign = {
    row['trip_id']: row['trip_headsign']
    for row in transit.read_csv(transit.GTFS / 'trips.txt')}


# ### UTILS ###
def snap(mask, lat, lon):
    """Trouve la cellule routable la plus proche en indices de grille."""
    i0, j0 = osrm.cell_index(lat, lon, STEP_M)
    indices = np.flatnonzero(mask)
    nearest = np.argmin(
        (KEYS[indices, 0] - i0) ** 2 + (KEYS[indices, 1] - j0) ** 2)
    return int(indices[nearest])

def station_coordinate(station_id):
    """Latitude, longitude d'une gare GTFS."""
    station = station_info[station_id]
    return float(station['stop_lat']), float(station['stop_lon'])

def geocode_request(operation, query):
    """search/reverse via l'API Géocodage."""
    url = f'{GEOCODER_URL}/{operation}' + (f'?{query}' if query else '')
    request = urllib.request.Request(
        url, headers={'User-Agent': 'isochrone-map/7.0'})
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.read()


# ### CORE ###
def itinerary(origin_lat, origin_lon, destination_lat, destination_lon):
    """Construit un itinéraire voiture ou train pour la carte.

    Le préfiltre train combine accès, matrice de train et sortie station. Les
    meilleurs candidats sont ensuite recalculés avec les durées voiture OSRM.
    """
    origin = snap(OK_ORIGIN, origin_lat, origin_lon)
    destination = snap(OK_DESTINATION, destination_lat, destination_lon)
    # Préfiltre pas cher: accès voiture + train + sortie vers la cellule.
    candidates = V[origin].astype(np.float32)[:, None] + T
    best_start = np.argmin(candidates, axis=0)
    totals = (
        candidates[best_start, np.arange(len(station_ids))]
        + M[:, destination].astype(np.float32)
    )
    top = np.argsort(totals)[:60]
    # Ajoute les meilleurs accès indépendants pour corriger le préfiltre grossier.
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
    total = (
        float(refined[start_index, end_index])
        + transit.BOARDING_BUFFER_MINUTES)

    try:
        direct = osrm.route_leg(
            (origin_lat, origin_lon), (destination_lat, destination_lon))
    except RuntimeError:
        direct = None
    # La voiture directe gagne si elle est au moins aussi rapide que le train.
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

    (_elapsed, stop_id, predecessor), date, trips = best
    raw = transit.journey_legs(stop_id, predecessor)

    first_car = osrm.route_leg(
        (origin_lat, origin_lon), station_coordinate(start_id))
    first_car['min'] = round(
        first_car['min'] + transit.BOARDING_BUFFER_MINUTES, 1)
    first_car['kmh'] = (
        round(first_car['km'] / first_car['min'] * 60)
        if first_car['min'] else 0)
    legs = [first_car]
    # Un leg par trip effectivement emprunté dans le meilleur journey.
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
    """Sert les cartes statiques et les endpoints JSON locaux."""
    def log_message(self, format, *args):
        if DEBUG:
            super().log_message(format, *args)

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
        """Route index, optimum, itinéraire et géocodage avant les fichiers."""
        parsed = urlparse(self.path)
        if parsed.path == '/api/index':
            self.send_body(INDEX_BODY)
            return
        if parsed.path == '/api/optimum':
            try:
                limit = max(
                    0, min(LMAX, int(float(parse_qs(parsed.query)['max'][0]))))
                counts = COUNT[:, limit].astype(np.int64)
                origin = int(np.argmax(counts))
                lat, lon = osrm.cell_center(
                    int(ORIGIN_KEYS[origin, 0]),
                    int(ORIGIN_KEYS[origin, 1]),
                    STEP_M,
                )
                result = {
                    'lat': float(lat),
                    'lon': float(lon),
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
        if parsed.path in ('/api/geocode/search/', '/api/geocode/reverse/'):
            try:
                operation = parsed.path.rsplit('/', 2)[-2]
                body = geocode_request(operation, parsed.query)
            except Exception as exc:
                self.json_response({'error': str(exc)}, status=502)
            else:
                self.send_body(body)
            return
        super().do_GET()

    def translate_path(self, path):
        """N'expose que les deux grosses matrices dataset demandées par la carte."""
        if urlparse(path).path == '/dataset/full.npy':
            return str(DATASET / 'full.npy')
        if urlparse(path).path == '/dataset/full_modes.npy':
            return str(DATASET / 'full_modes.npy')
        return super().translate_path(path)

    def send_head(self):
        """Ajoute le support d'un range HTTP simple pour les matrices."""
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
        """Limite la copie au range annoncé dans `_left`."""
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
    """Lance le serveur local"""
    os.chdir(ROOT)
    server = ThreadingHTTPServer(('127.0.0.1', 8000), Handler)
    if not DEBUG:
        print('Serveur actif : http://127.0.0.1:8000/maps/map.html', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
