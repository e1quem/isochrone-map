from collections import defaultdict
from contextlib import suppress
from bisect import bisect_left
from pathlib import Path
import numpy as np
import argparse
import datetime
import heapq
import json
import math
import time
import csv
import sys
import os

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = ROOT / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from general import console, osrm

TEMP_DIR = ROOT / 'data' / 'temp'
GTFS = ROOT / 'data' / 'Export_OpenData_SNCF_GTFS_NewTripId'

SERVICE_DATES = tuple(datetime.date(2027, 1, 11) + datetime.timedelta(days=i) for i in range(7)) # On considère la 2ème semaine de janvier comme semaine lambda d'horaires de trains
SAME_STATION_TRANSFER_MINUTES, NEARBY_TRANSFER_RADIUS_METERS, NEARBY_TRANSFER_FIXED_MINUTES = 5, 1500, 5
WALKING_DISTANCE_FACTOR, PARIS_TRANSFER_BUFFER_MINUTES = 1.3, 10
BOARDING_BUFFER_MINUTES = 5

# Correspondances entre les gares parisiennes
PARIS_STATION_IDS = {'stlazare': 'StopArea:OCE87384008', 'nord': 'StopArea:OCE87271007', 'est': 'StopArea:OCE87113001',
    'montparnasse': 'StopArea:OCE87391003', 'austerlitz': 'StopArea:OCE87547000', 'lyon': 'StopArea:OCE87686006', 'bercy': 'StopArea:OCE87686667'}
PARIS_TRANSFER_MINUTES = {
    'stlazare': {'nord': 7, 'est': 11, 'montparnasse': 17, 'austerlitz': 20, 'lyon': 13, 'bercy': 14},
    'nord': {'stlazare': 7, 'est': 2, 'montparnasse': 24, 'austerlitz': 16, 'lyon': 15, 'bercy': 17},
    'est': {'stlazare': 12, 'nord': 2, 'montparnasse': 23, 'austerlitz': 17, 'lyon': 22, 'bercy': 17},
    'montparnasse': {'stlazare': 17, 'nord': 25, 'est': 24, 'austerlitz': 22, 'lyon': 31, 'bercy': 17},
    'austerlitz': {'stlazare': 19, 'nord': 22, 'est': 18, 'montparnasse': 29, 'lyon': 7, 'bercy': 12},
    'lyon': {'stlazare': 13, 'nord': 17, 'est': 25, 'montparnasse': 26, 'austerlitz': 8, 'bercy': 6},
    'bercy': {'stlazare': 12, 'nord': 24, 'est': 19, 'montparnasse': 19, 'austerlitz': 14, 'lyon': 6},}

OUTPUT_FIELDS = [
    'stop_id', 'stop_name', 'stop_lat', 'stop_lon',
    'seconds_totales', 'route_type', 'access_mode', 'jour',]
WEEKDAYS_FR = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche',)


# ### UTILS ###
def read_csv(path):
    """Lit un CSV GTFS en UTF-8 avec BOM."""
    with open(path, encoding='utf-8-sig', newline='') as source:
        return list(csv.DictReader(source))

def seconds(value):
    """GTFS HH:MM:SS vers secondes depuis le début du service."""
    hours, minutes, secs = (int(part) for part in value.split(':'))
    return hours * 3600 + minutes * 60 + secs

def budget_tag(minutes):
    """Tag court du budget, `2h` ou `90min`."""
    return f'{minutes // 60}h' if minutes % 60 == 0 else f'{minutes}min'

def hhmm(value):
    """Secondes vers HH:MM, avec suffixe `(+Nj)` après 24h."""
    hours, minutes = divmod(int(value) // 60, 60)
    suffix = f' (+{hours // 24}j)' if hours >= 24 else ''
    return f'{hours % 24:02d}:{minutes:02d}{suffix}'


def departures_after(options, ready):
    """Premier départ dont l'heure est >= `ready`."""
    return options[bisect_left(options, (ready,)):]


# ### CORE ###
def load_network():
    """Charge les 7 jours GTFS et construit arrêts, gares et correspondances.

    Retourne `stops`, `stop_station`, `station_info`, `days` et `transfers`.
    Tous les temps de transfert et de trajet sont en secondes.
    """
    exceptions = read_csv(GTFS / 'calendar_dates.txt')
    added, removed = defaultdict(set), defaultdict(set)
    for row in exceptions:
        if row['exception_type'] == '1':
            added[row['date']].add(row['service_id'])
        elif row['exception_type'] == '2':
            removed[row['date']].add(row['service_id'])

    route_types = {
        row['route_id']: row['route_type']
        for row in read_csv(GTFS / 'routes.txt')}

    stops = {
        row['stop_id']: row
        for row in read_csv(GTFS / 'stops.txt')}

    trip_meta = {
        row['trip_id']: (row['service_id'], row['route_id'])
        for row in read_csv(GTFS / 'trips.txt')}

    trip_rows = defaultdict(list)
    for row in read_csv(GTFS / 'stop_times.txt'):
        trip_rows[row['trip_id']].append(row)

    # Les arrêts enfants pointent vers leur gare parente quand elle existe.
    stop_station, station_info = {}, {}
    for stop_id, stop in stops.items():
        station_id = stop.get('parent_station') or stop_id
        stop_station[stop_id] = station_id
        if station_id not in station_info or stop_id == station_id:
            station_info[station_id] = stops.get(station_id, stop)

    station_coords = {}
    for station_id, row in station_info.items():
        with suppress(KeyError, TypeError, ValueError):
            station_coords[station_id] = (
                float(row['stop_lat']), float(row['stop_lon']))

    transfers = {
        station_id: {
            station_id: SAME_STATION_TRANSFER_MINUTES * 60}
        for station_id in station_info}

    # Les correspondances parisiennes écrasent l'estimation locale.
    paris_pairs = {
        (PARIS_STATION_IDS[a], PARIS_STATION_IDS[b]):
            (minutes + PARIS_TRANSFER_BUFFER_MINUTES) * 60
        for a, row in PARIS_TRANSFER_MINUTES.items()
        for b, minutes in row.items()}

    # Grille de 0.01° pour limiter les paires de gares proches à tester.
    cell_size = 0.01
    coord_grid = defaultdict(list)
    for station_id, (lat, lon) in station_coords.items():
        coord_grid[(math.floor(lat / cell_size), math.floor(lon / cell_size))].append(
            station_id)
    for left, (lat, lon) in station_coords.items():
        gx, gy = math.floor(lat / cell_size), math.floor(lon / cell_size)
        for x in range(gx - 3, gx + 4):
            for y in range(gy - 3, gy + 4):
                for right in coord_grid.get((x, y), ()):
                    if right <= left:
                        continue
                    right_lat, right_lon = station_coords[right]
                    distance = 1000 * osrm.haversine_km(
                        lat, lon, right_lat, right_lon, radius=6371.0)
                    if distance < NEARBY_TRANSFER_RADIUS_METERS:
                        duration = (
                            NEARBY_TRANSFER_FIXED_MINUTES * 60
                            + distance * WALKING_DISTANCE_FACTOR
                            / (osrm.WALK_KMH * 1000 / 3600)
                        )
                        transfers[left][right] = duration
                        transfers[right][left] = duration

    for (left, right), duration in paris_pairs.items():
        if left in transfers and right in transfers:
            transfers[left][right] = min(
                transfers[left].get(right, math.inf), duration)

    days = []

    for service_date in SERVICE_DATES:
        date_key = service_date.strftime('%Y%m%d')
        # Seules les exceptions de calendar_dates déterminent le service actif.
        active = added[date_key] - removed[date_key]
        active_trips = {
            trip_id
            for trip_id, (service_id, _route_id) in trip_meta.items()
            if service_id in active}

        trips = {}
        departures = defaultdict(list)
        for trip_id in active_trips:
            rows = trip_rows.get(trip_id, ())
            if not rows:
                continue
            rows.sort(key=lambda row: int(row['stop_sequence']))
            sequence = [
                (
                    row['stop_id'],
                    seconds(row['arrival_time']),
                    seconds(row['departure_time']),
                    int(row.get('pickup_type') or 0),
                    int(row.get('drop_off_type') or 0),)
                for row in rows if row['stop_id'] in stops]

            if not sequence:
                continue
            trips[trip_id] = (
                sequence,
                route_types.get(trip_meta[trip_id][1], ''))

            for index, (
                    stop_id, _arrival, departure,
                    _pickup_type, _drop_off_type) in enumerate(sequence):
                departures[stop_station[stop_id]].append(
                    (departure, trip_id, index, stop_id))
        # Départs triés pour utiliser bisect sur l'heure de disponibilité.
        for options in departures.values():
            options.sort()
        days.append((service_date, trips, departures))
    return stops, stop_station, station_info, days, transfers


def add_stops(heap, distance, sequence, start, stop, route_type=None,
              last_route=None, predecessor=None, trip=None, board_index=None,
              previous=None, deadline=None):
    """Ajoute au heap les arrêts descendables d'un segment de train.

    S'arrête au deadline, ignore les arrêts sans descente et ne remplace pas
    une arrivée égale ou plus tardive. Met à jour predecessor quand demandé.
    """
    stop = min(stop, len(sequence))
    for position in range(start, stop):
        stop_id, arrival, _departure, _pickup_type, drop_off_type = (
            sequence[position])
        if deadline is not None and arrival > deadline:
            break
        if drop_off_type == 1:
            continue
        if stop_id in distance and arrival >= distance[stop_id]:
            continue
        distance[stop_id] = arrival
        if last_route is not None:
            last_route[stop_id] = route_type
        if predecessor is not None:
            predecessor[stop_id] = (trip, board_index, position, previous)
        heapq.heappush(heap, (arrival, stop_id))


# Original implementation, kept for reference:
#
# def one_departure_station(origin_station, stop_station, trips, departures,
#                           transfers, limit_seconds=None):
#     runs = [
#         (departure, departure, trip, index)
#         for departure, trip, index, _stop_id
#         in departures.get(origin_station, ())
#     ]
#     runs.sort(reverse=True)
#     day_best = {}
#     distance_to, last_route_type, board_index = {}, {}, {}
#     for home_departure, first_departure, first_trip, first_index in runs:
#         deadline = (
#             home_departure + limit_seconds if limit_seconds is not None else None)
#         heap = []
#         first_sequence, first_type = trips[first_trip]
#         first_stop = first_sequence[first_index][0]
#         if first_stop not in distance_to or first_departure < distance_to[first_stop]:
#             distance_to[first_stop] = first_departure
#             last_route_type[first_stop] = first_type
#             heapq.heappush(heap, (first_departure, first_stop))
#             limit = board_index.get(first_trip, len(first_sequence))
#             board_index[first_trip] = min(limit, first_index)
#             add_stops(
#                 heap, distance_to, first_sequence, first_index + 1,
#                 limit + 1, first_type, last_route_type, deadline=deadline)
#
#             while heap:
#                 arrival, stop_id = heapq.heappop(heap)
#                 if arrival != distance_to.get(stop_id):
#                     continue
#                 elapsed = arrival - home_departure
#                 old = day_best.get(stop_id)
#                 if old is None or elapsed < old[0]:
#                     day_best[stop_id] = (elapsed, last_route_type[stop_id])
#                 station_id = stop_station[stop_id]
#                 for next_station, transfer_seconds in transfers.get(
#                         station_id, {}).items():
#                     ready = arrival + transfer_seconds
#                     if deadline is not None and ready > deadline:
#                         continue
#                     options = departures_after(
#                         departures.get(next_station, ()), ready)
#                     for departure, next_trip, index, _board_stop in options:
#                         if deadline is not None and departure > deadline:
#                             break
#                         sequence, next_type = trips[next_trip]
#                         limit = board_index.get(next_trip, len(sequence))
#                         if index >= limit:
#                             continue
#                         board_index[next_trip] = index
#                         add_stops(
#                             heap, distance_to, sequence, index + 1,
#                             limit + 1, next_type, last_route_type,
#                             deadline=deadline)
#     return day_best


# The isolated state is about 4x slower on random stations than the former
# shared-state implementation, but matched RAPTOR exactly on validation.
# Dense hubs can be slower than that.
def one_departure_station(origin_station, stop_station, trips, departures,
                          transfers, limit_seconds=None):
    """Meilleur temps depuis une gare pour chaque gare atteinte.

    Les valeurs sont `(secondes écoulées, route_type)`. Chaque départ garde un
    état isolé: plus lent que l'ancien partage mais identique à la validation
    RAPTOR.
    """
    runs = [
        (departure, trip, index)
        for departure, trip, index, _stop_id
        in departures.get(origin_station, ())
    ]
    runs.sort(reverse=True)
    day_best = {}

    for home_departure, first_trip, first_index in runs:
        deadline = (
            home_departure + limit_seconds if limit_seconds is not None else None)
        distance_to, last_route_type, board_index = {}, {}, {}
        heap = []
        first_sequence, first_type = trips[first_trip]
        if first_sequence[first_index][3] == 1:
            continue
        first_stop = first_sequence[first_index][0]
        distance_to[first_stop] = home_departure
        last_route_type[first_stop] = first_type
        heapq.heappush(heap, (home_departure, first_stop))
        board_index[first_trip] = first_index
        add_stops(
            heap, distance_to, first_sequence, first_index + 1,
            len(first_sequence) + 1, first_type, last_route_type,
            deadline=deadline)

        while heap:
            arrival, stop_id = heapq.heappop(heap)
            if arrival != distance_to.get(stop_id):
                continue
            elapsed = arrival - home_departure
            old = day_best.get(stop_id)
            if old is None or elapsed < old[0]:
                day_best[stop_id] = (elapsed, last_route_type[stop_id])

            station_id = stop_station[stop_id]
            for next_station, transfer_seconds in transfers.get(
                    station_id, {}).items():
                ready = arrival + transfer_seconds
                if deadline is not None and ready > deadline:
                    continue
                options = departures_after(
                    departures.get(next_station, ()), ready)
                for departure, next_trip, index, _board_stop in options:
                    if deadline is not None and departure > deadline:
                        break
                    sequence, next_type = trips[next_trip]
                    if sequence[index][3] == 1:
                        continue
                    limit = board_index.get(next_trip, len(sequence))
                    if index >= limit:
                        continue
                    board_index[next_trip] = index
                    add_stops(
                        heap, distance_to, sequence, index + 1,
                        min(limit, len(sequence) - 1) + 1,
                        next_type, last_route_type, deadline=deadline)
    return day_best


def find_journey(origin_station, destination_station, departure, first_trip,
                 first_index, trips, departures, transfers, stop_station,
                 limit_seconds):
    """Reconstruit un trajet unique vers la gare cible sous le deadline.

    Retourne `(secondes, stop final, predecessor)` ou None si aucun trajet.
    """
    deadline = departure + limit_seconds
    sequence = trips[first_trip][0]
    if sequence[first_index][3] == 1:
        return None
    start = sequence[first_index][0]
    distance, predecessor = {start: departure}, {start: None}
    board = {first_trip: first_index}
    heap = [(departure, start)]
    add_stops(
        heap, distance, sequence, first_index + 1, len(sequence),
        predecessor=predecessor, trip=first_trip, board_index=first_index,
        deadline=deadline)

    while heap:
        arrival, stop_id = heapq.heappop(heap)
        if arrival != distance.get(stop_id):
            continue
        if arrival - departure >= limit_seconds:
            return None
        if stop_station[stop_id] == destination_station and predecessor[stop_id]:
            return arrival - departure, stop_id, predecessor
        for next_station, transfer_seconds in transfers.get(
                stop_station[stop_id], {}).items():
            ready = arrival + transfer_seconds
            if ready > deadline:
                continue
            options = departures_after(
                departures.get(next_station, ()), ready)
            for next_departure, next_trip, index, _board_stop in options:
                if next_departure > deadline:
                    break
                sequence = trips[next_trip][0]
                if sequence[index][3] == 1:
                    continue
                limit = board.get(next_trip, len(sequence))
                if index >= limit:
                    continue
                board[next_trip] = index
                add_stops(
                    heap, distance, sequence, index + 1,
                    min(limit, len(sequence) - 1) + 1,
                    predecessor=predecessor, trip=next_trip,
                    board_index=index, previous=stop_id, deadline=deadline)
    return None


def journey_legs(stop_id, predecessor):
    """Remonte predecessor et retourne les legs train dans l'ordre du trajet."""
    legs = []
    while predecessor[stop_id] is not None:
        trip, board_index, alight_index, previous = predecessor[stop_id]
        legs.append((trip, board_index, alight_index))
        if previous is None:
            break
        stop_id = previous
    legs.reverse()
    return legs


def best_journey(origin, destination, expected_minutes, days, transfers,
                 stop_station):
    """Cherche le trajet le plus rapide dans la semaine de service.

    `expected_minutes` borne la première recherche; le meilleur résultat
    resserre ensuite cette borne.
    """
    limit = expected_minutes * 60 + 1 if math.isfinite(expected_minutes) else 86400
    best = None
    for date, trips, day_departures in days:
        for departure, trip, index, _stop_id in day_departures.get(origin, ()):
            result = find_journey(
                origin, destination, departure, trip, index, trips,
                day_departures, transfers, stop_station, limit)
            if result is not None and result[0] < limit:
                limit = result[0]
                best = (result, date, trips)
    return best


def command_sweep(args):
    """Écrit les gares atteignables pour une origine et un budget.

    Produit le CSV train et ses métadonnées dans data/temp. Une origine peut
    être plus rapide un autre jour; le CSV garde le meilleur jour et le mode
    d'accès associé.
    """
    tag = budget_tag(args.budget)
    origins_path = TEMP_DIR / f'stations{args.nom}_{tag}.csv'
    origins_meta_path = Path(f'{origins_path}.meta.json')
    output_path = TEMP_DIR / (
        f'resultat_voiture_transports_{args.nom}_{tag}_20270111-20270117.csv')
    output_meta_path = Path(f'{output_path}.meta.json')
    if not origins_meta_path.is_file():
        raise FileNotFoundError(
            f'Métadonnées gares absentes: {origins_meta_path}; '
            'relancez individual/stations.py.')

    origins_metadata = json.loads(origins_meta_path.read_text(encoding='utf-8'))
    if origins_metadata.get('budget_minutes') != args.budget:
        raise ValueError('Le budget des gares ne correspond pas à celui demandé.')
    recorded = origins_metadata.get('origin', {})
    if (recorded.get('name') != args.nom
            or recorded.get('lat') != args.lat
            or recorded.get('lon') != args.lon):
        raise ValueError('Les coordonnées ou le nom de l’origine ne correspondent pas.')

    started = time.perf_counter()
    stops, stop_station, _station_info, days, transfers = load_network()
    origins = read_csv(origins_path)
    best = {}
    for service_date, trips, departures in days:
        day_started = time.perf_counter()
        day_best = {}
        for origin in origins:
            origin_id = origin['stop_id']
            if origin_id not in stops:
                continue
            car_seconds = float(origin.get('seconds_voiture') or 'inf')
            foot_seconds = float(origin.get('seconds_pied') or 'inf')
            access_seconds, access_mode = (
                (car_seconds, 'voiture')
                if car_seconds <= foot_seconds
                else (foot_seconds, 'pied')
            )
            if not math.isfinite(access_seconds):
                continue
            max_train_seconds = (
                args.budget * 60 - access_seconds
                - BOARDING_BUFFER_MINUTES * 60)
            if max_train_seconds <= 0:
                continue
            station_best = one_departure_station(
                stop_station[origin_id], stop_station, trips,
                departures, transfers, max_train_seconds)
            for stop_id, (train_seconds, route_type) in station_best.items():
                elapsed = (
                    train_seconds + access_seconds
                    + BOARDING_BUFFER_MINUTES * 60)
                if elapsed > args.budget * 60:
                    continue
                old = day_best.get(stop_id)
                if old is None or elapsed < old[0]:
                    day_best[stop_id] = (elapsed, route_type, access_mode)

        weekday = WEEKDAYS_FR[service_date.weekday()]
        for stop_id, (elapsed, route_type, access_mode) in day_best.items():
            old = best.get(stop_id)
            if old is None or elapsed < old[0]:
                best[stop_id] = (elapsed, route_type, access_mode, weekday)
        console.debug(
            f'JOUR {service_date.isoformat()} {weekday}: '
            f'services={len(trips)}, arrets_atteints={len(day_best)}, '
            f'secondes={time.perf_counter() - day_started:.3f}',
            flush=True,
        )

    # CSV et metadata sont remplacés seulement après écriture complète.
    output_tmp = Path(f'{output_path}.tmp')
    with output_tmp.open('w', encoding='utf-8', newline='') as output:
        writer = csv.DictWriter(
            output, fieldnames=OUTPUT_FIELDS, lineterminator='\n')
        writer.writeheader()
        rows = []
        for stop_id, (elapsed, route_type, access_mode, weekday) in best.items():
            stop = stops[stop_id]
            rows.append({
                'stop_id': stop_id,
                'stop_name': stop.get('stop_name', ''),
                'stop_lat': stop.get('stop_lat', ''),
                'stop_lon': stop.get('stop_lon', ''),
                'seconds_totales': f'{float(elapsed):.3f}',
                'route_type': route_type,
                'access_mode': access_mode,
                'jour': weekday,
            })
        rows.sort(key=lambda row: float(row['seconds_totales']))
        writer.writerows(rows)
    metadata_tmp = Path(f'{output_meta_path}.tmp')
    metadata_tmp.write_text(json.dumps({
        'budget_minutes': args.budget,
        'origin': {'name': args.nom, 'lat': args.lat, 'lon': args.lon},
        'service_dates': [day.isoformat() for day in SERVICE_DATES],
        'trains_csv': output_path.name,
        'station_csv': origins_path.name,
        'duration_unit': 'seconds',
    }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(output_tmp, output_path)
    os.replace(metadata_tmp, output_meta_path)
    console.debug('OUTPUT', output_path)
    console.debug('TIME', f'{time.perf_counter() - started:.3f}')
    if not console.DEBUG and not os.environ.get('ISOCHRONE_PIPELINE'):
        print(
            f'Jours : {len(days)} analysés ({time.perf_counter() - started:.1f}s)',
            flush=True)


def command_matrix(args):
    """Produit transit.npz, matrice gare-gare en minutes.

    Chaque ligne correspond à une gare parente GTFS. Le fichier est écrit
    atomiquement et ne peut pas écraser une sortie existante.
    """
    output = Path(args.output)
    if output.exists():
        raise FileExistsError(f'Refusing to overwrite existing file: {output}')
    stops, stop_station, station_info, days, transfers = load_network()
    # matrix is always built for every parent station
    origins = [
        stop_id for stop_id, stop in stops.items()
        if stop.get('location_type') == '1'
    ]

    station_ids = list(station_info)
    index = {station_id: position for position, station_id in enumerate(station_ids)}
    matrix = np.full(
        (len(station_ids), len(station_ids)), np.inf, dtype=np.float32)
    started = time.perf_counter()
    stage_label = os.environ.get('ISOCHRONE_STAGE_LABEL', 'transit')
    progress = console.progress(origins, total=len(origins), desc=stage_label, unit='gare')
    try:
        for number, origin_id in enumerate(progress, 1):
            origin_station = stop_station[origin_id]
            station_started = time.perf_counter()
            best = {}
            for _date, trips, departures in days:
                day_best = one_departure_station(
                    origin_station, stop_station, trips, departures, transfers)
                for stop_id, (elapsed, _route_type) in day_best.items():
                    target = stop_station[stop_id]
                    best[target] = min(best.get(target, math.inf), elapsed)
            row = index[origin_station]
            for target, elapsed in best.items():
                matrix[row, index[target]] = elapsed / 60
            if console.DEBUG:
                print(
                    f'GARE {number}/{len(origins)} id={origin_station} '
                    f'secondes={time.perf_counter() - station_started:.3f} '
                    f'atteintes={len(best)}',
                    flush=True,
                )
    finally:
        progress.close()

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(f'{output}.tmp.npz')
    np.savez_compressed(
        temporary, train=matrix, ids=np.asarray(station_ids))
    os.replace(temporary, output)
    if console.DEBUG:
        print('STATIONS', len(station_ids))
        print('ORIGINS', len(origins))
        print('OUTPUT', output)
        print('SECONDS_TOTAL', f'{time.perf_counter() - started:.3f}')


def main():
    """Point d'entrée CLI pour sweep et matrix."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)

    sweep = commands.add_parser('sweep', help='calculer les gares atteignables')
    sweep.add_argument('--nom', required=True)
    sweep.add_argument('--lat', required=True, type=float)
    sweep.add_argument('--lon', required=True, type=float)
    sweep.add_argument('--budget', type=int, required=True)
    sweep.set_defaults(function=command_sweep)

    matrix = commands.add_parser('matrix', help='produire transit.npz')
    matrix.add_argument('--output', required=True)
    matrix.set_defaults(function=command_matrix)

    args = parser.parse_args()
    if args.command == 'sweep' and args.budget <= 0:
        parser.error('--budget doit être strictement positif')
    args.function(args)


if __name__ == '__main__':
    console.install_silent_exit()
    main()
