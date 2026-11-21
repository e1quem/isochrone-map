#!/usr/bin/env python3
"""Build GTFS transit data, sweep reachable stations, or inspect a journey."""
import argparse
import csv
import datetime
import heapq
import json
import math
import os
import sys
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = ROOT / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from general import console

TEMP_DIR = ROOT / 'data' / 'temp'
GTFS = ROOT / 'data' / 'Export_OpenData_SNCF_GTFS_NewTripId'
DEFAULT_TRANSIT = ROOT / 'data' / 'france-5km' / 'transit.npz'

SERVICE_DATES = tuple(
    datetime.date(2027, 1, 11) + datetime.timedelta(days=i) for i in range(7))
SAME_STATION_TRANSFER_MINUTES = 5
NEARBY_TRANSFER_RADIUS_METERS = 1500
NEARBY_TRANSFER_FIXED_MINUTES = 5
WALKING_DISTANCE_FACTOR = 1.3
WALKING_SPEED_METERS_PER_SECOND = 1.25
PARIS_STATION_IDS = {
    'stlazare': 'StopArea:OCE87384008',
    'nord': 'StopArea:OCE87271007',
    'est': 'StopArea:OCE87113001',
    'montparnasse': 'StopArea:OCE87391003',
    'austerlitz': 'StopArea:OCE87547000',
    'lyon': 'StopArea:OCE87686006',
    'bercy': 'StopArea:OCE87686667',
}
PARIS_TRANSFER_BUFFER_MINUTES = 10
PARIS_TRANSFER_MINUTES = {
    'stlazare': {'nord': 7, 'est': 11, 'montparnasse': 17,
                 'austerlitz': 20, 'lyon': 13, 'bercy': 14},
    'nord': {'stlazare': 7, 'est': 2, 'montparnasse': 24,
             'austerlitz': 16, 'lyon': 15, 'bercy': 17},
    'est': {'stlazare': 12, 'nord': 2, 'montparnasse': 23,
            'austerlitz': 17, 'lyon': 22, 'bercy': 17},
    'montparnasse': {'stlazare': 17, 'nord': 25, 'est': 24,
                     'austerlitz': 22, 'lyon': 31, 'bercy': 17},
    'austerlitz': {'stlazare': 19, 'nord': 22, 'est': 18,
                   'montparnasse': 29, 'lyon': 7, 'bercy': 12},
    'lyon': {'stlazare': 13, 'nord': 17, 'est': 25,
             'montparnasse': 26, 'austerlitz': 8, 'bercy': 6},
    'bercy': {'stlazare': 12, 'nord': 24, 'est': 19,
              'montparnasse': 19, 'austerlitz': 14, 'lyon': 6},
}
OUTPUT_FIELDS = [
    'stop_id', 'stop_name', 'stop_lat', 'stop_lon',
    'seconds_totales', 'route_type', 'access_mode', 'jour',
]
WEEKDAYS_FR = (
    'lundi', 'mardi', 'mercredi', 'jeudi',
    'vendredi', 'samedi', 'dimanche',
)


def read_csv(path):
    with open(path, encoding='utf-8-sig', newline='') as source:
        return list(csv.DictReader(source))


def seconds(value):
    hours, minutes, secs = (int(part) for part in value.split(':'))
    return hours * 3600 + minutes * 60 + secs


def haversine_m(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = (
        math.sin(dp / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    )
    return 2 * 6371000.0 * math.asin(min(1.0, math.sqrt(a)))


def normalized(text):
    text = unicodedata.normalize('NFKD', text.casefold())
    return ''.join(char for char in text if char.isalnum())


def budget_tag(minutes):
    return f'{minutes // 60}h' if minutes % 60 == 0 else f'{minutes}min'


def hhmm(value):
    hours, minutes = divmod(int(value) // 60, 60)
    suffix = f' (+{hours // 24}j)' if hours >= 24 else ''
    return f'{hours % 24:02d}:{minutes:02d}{suffix}'


def load_network():
    exceptions = read_csv(GTFS / 'calendar_dates.txt')
    added, removed = defaultdict(set), defaultdict(set)
    for row in exceptions:
        if row['exception_type'] == '1':
            added[row['date']].add(row['service_id'])
        elif row['exception_type'] == '2':
            removed[row['date']].add(row['service_id'])

    route_types = {
        row['route_id']: row['route_type']
        for row in read_csv(GTFS / 'routes.txt')
    }
    stops = {
        row['stop_id']: row
        for row in read_csv(GTFS / 'stops.txt')
    }
    trip_meta = {
        row['trip_id']: (row['service_id'], row['route_id'])
        for row in read_csv(GTFS / 'trips.txt')
    }
    trip_rows = defaultdict(list)
    for row in read_csv(GTFS / 'stop_times.txt'):
        trip_rows[row['trip_id']].append(row)

    stop_station, station_info = {}, {}
    for stop_id, stop in stops.items():
        station_id = stop.get('parent_station') or stop_id
        stop_station[stop_id] = station_id
        if station_id not in station_info or stop_id == station_id:
            station_info[station_id] = stops.get(station_id, stop)

    station_coords = {}
    for station_id, row in station_info.items():
        try:
            station_coords[station_id] = (
                float(row['stop_lat']), float(row['stop_lon']))
        except (KeyError, TypeError, ValueError):
            pass

    transfers = {
        station_id: {
            station_id: SAME_STATION_TRANSFER_MINUTES * 60,
        }
        for station_id in station_info
    }
    paris_pairs = {
        (PARIS_STATION_IDS[a], PARIS_STATION_IDS[b]):
            (minutes + PARIS_TRANSFER_BUFFER_MINUTES) * 60
        for a, row in PARIS_TRANSFER_MINUTES.items()
        for b, minutes in row.items()
    }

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
                    distance = haversine_m(lat, lon, right_lat, right_lon)
                    if distance < NEARBY_TRANSFER_RADIUS_METERS:
                        duration = (
                            NEARBY_TRANSFER_FIXED_MINUTES * 60
                            + distance * WALKING_DISTANCE_FACTOR
                            / WALKING_SPEED_METERS_PER_SECOND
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
        active = added[date_key] - removed[date_key]
        active_trips = {
            trip_id
            for trip_id, (service_id, _route_id) in trip_meta.items()
            if service_id in active
        }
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
                )
                for row in rows if row['stop_id'] in stops
            ]
            if not sequence:
                continue
            trips[trip_id] = (
                sequence,
                route_types.get(trip_meta[trip_id][1], ''),
            )
            for index, (stop_id, _arrival, departure) in enumerate(sequence):
                departures[stop_station[stop_id]].append(
                    (departure, trip_id, index, stop_id))
        for options in departures.values():
            options.sort()
        days.append((service_date, trips, departures))
    return stops, stop_station, station_info, days, transfers


def departures_after(options, ready):
    low, high = 0, len(options)
    while low < high:
        middle = (low + high) // 2
        if options[middle][0] < ready:
            low = middle + 1
        else:
            high = middle
    return options[low:]


def add_stops(heap, distance, sequence, start, stop, route_type=None,
              last_route=None, predecessor=None, trip=None, board_index=None,
              previous=None, deadline=None):
    stop = min(stop, len(sequence))
    for position in range(start, stop):
        stop_id, arrival, _departure = sequence[position]
        if deadline is not None and arrival > deadline:
            break
        if stop_id in distance and arrival >= distance[stop_id]:
            continue
        distance[stop_id] = arrival
        if last_route is not None:
            last_route[stop_id] = route_type
        if predecessor is not None:
            predecessor[stop_id] = (trip, board_index, position, previous)
        heapq.heappush(heap, (arrival, stop_id))


def one_departure_station(origin_station, stop_station, trips, departures,
                          transfers, limit_seconds=None):
    runs = [
        (departure, departure, trip, index)
        for departure, trip, index, _stop_id
        in departures.get(origin_station, ())
    ]
    runs.sort(reverse=True)
    day_best = {}
    distance_to, last_route_type, board_index = {}, {}, {}
    for home_departure, first_departure, first_trip, first_index in runs:
        deadline = (
            home_departure + limit_seconds if limit_seconds is not None else None)
        heap = []
        first_sequence, first_type = trips[first_trip]
        first_stop = first_sequence[first_index][0]
        if first_stop not in distance_to or first_departure < distance_to[first_stop]:
            distance_to[first_stop] = first_departure
            last_route_type[first_stop] = first_type
            heapq.heappush(heap, (first_departure, first_stop))
            limit = board_index.get(first_trip, len(first_sequence))
            board_index[first_trip] = min(limit, first_index)
            add_stops(
                heap, distance_to, first_sequence, first_index + 1,
                limit + 1, first_type, last_route_type, deadline=deadline)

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
                        limit = board_index.get(next_trip, len(sequence))
                        if index >= limit:
                            continue
                        board_index[next_trip] = index
                        add_stops(
                            heap, distance_to, sequence, index + 1,
                            limit + 1, next_type, last_route_type,
                            deadline=deadline)
    return day_best


def find_journey(origin_station, destination_station, departure, first_trip,
                 first_index, trips, departures, transfers, stop_station,
                 limit_seconds):
    deadline = departure + limit_seconds
    sequence = trips[first_trip][0]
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
            max_train_seconds = args.budget * 60 - access_seconds
            if max_train_seconds <= 0:
                continue
            station_best = one_departure_station(
                stop_station[origin_id], stop_station, trips,
                departures, transfers, max_train_seconds)
            for stop_id, (train_seconds, route_type) in station_best.items():
                elapsed = train_seconds + access_seconds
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
    output = Path(args.output)
    if output.exists():
        raise FileExistsError(f'Refusing to overwrite existing file: {output}')
    stops, stop_station, station_info, days, transfers = load_network()
    if args.all:
        origins = [
            stop_id for stop_id, stop in stops.items()
            if stop.get('location_type') == '1'
        ]
    else:
        origins = [
            item.strip() for item in args.stations.split(',') if item.strip()
        ]
        invalid = [stop_id for stop_id in origins if stop_id not in stops]
        if invalid:
            raise ValueError('IDs absents du GTFS: ' + ','.join(invalid[:20]))
    origins = list(dict.fromkeys(origins))

    station_ids = list(station_info)
    index = {station_id: position for position, station_id in enumerate(station_ids)}
    matrix = np.full(
        (len(station_ids), len(station_ids)), np.inf, dtype=np.float32)
    started = time.perf_counter()
    for number, origin_id in enumerate(origins, 1):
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
        print(
            f'GARE {number}/{len(origins)} id={origin_station} '
            f'secondes={time.perf_counter() - station_started:.3f} '
            f'atteintes={len(best)}',
            flush=True,
        )

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(f'{output}.tmp.npz')
    np.savez_compressed(
        temporary, train=matrix, ids=np.asarray(station_ids))
    os.replace(temporary, output)
    print('STATIONS', len(station_ids))
    print('ORIGINS', len(origins))
    print('OUTPUT', output)
    print('SECONDS_TOTAL', f'{time.perf_counter() - started:.3f}')


def command_detail(args):
    data = np.load(args.transit)
    ids = [str(value) for value in data['ids']]
    stops, stop_station, station_info, days, transfers = load_network()
    candidates = []
    for label, query in (('départ', args.depart), ('arrivée', args.arrivee)):
        normalized_query = normalized(query)
        names = {
            station_id: normalized(
                station_info.get(station_id, {}).get('stop_name', ''))
            for station_id in ids
        }
        matches = [
            station_id for station_id in ids
            if names[station_id] == normalized_query
        ] or [
            station_id for station_id in ids
            if normalized_query in names[station_id]
        ]
        if len(matches) != 1:
            options = [
                (station_id, station_info[station_id].get('stop_name'))
                for station_id in matches
            ]
            raise ValueError(f'{label}: précisez le nom; candidats={options[:15]}')
        candidates.append(matches[0])
    origin, destination = candidates
    expected = float(data['train'][ids.index(origin), ids.index(destination)])
    headsign = {
        row['trip_id']: row['trip_headsign']
        for row in read_csv(GTFS / 'trips.txt')
    }
    best = best_journey(
        origin, destination, expected, days, transfers, stop_station)
    if best is None:
        raise RuntimeError('Aucun trajet trouvé sous la durée de la matrice.')
    (elapsed, stop_id, predecessor), date, trips = best
    legs = journey_legs(stop_id, predecessor)
    print('DEPART', station_info[origin].get('stop_name'))
    print('ARRIVEE', station_info[destination].get('stop_name'))
    print('MATRICE_MIN', expected)
    print('TROUVE_MIN', round(elapsed / 60, 2), 'jour', date.isoformat())
    for trip, board_index, alight_index in legs:
        sequence, route_type = trips[trip]
        departure = sequence[board_index]
        arrival = sequence[alight_index]
        print(
            f"train {headsign.get(trip, '?')} (type {route_type}) | "
            f"{stops[departure[0]]['stop_name']} {hhmm(departure[2])} -> "
            f"{stops[arrival[0]]['stop_name']} {hhmm(arrival[1])} | "
            f"{round((arrival[1] - departure[2]) / 60)} min"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)

    sweep = commands.add_parser('sweep', help='calculer les gares atteignables')
    sweep.add_argument('--nom', required=True)
    sweep.add_argument('--lat', required=True, type=float)
    sweep.add_argument('--lon', required=True, type=float)
    sweep.add_argument('--budget', type=int, required=True)
    sweep.set_defaults(function=command_sweep)

    matrix = commands.add_parser('matrix', help='produire transit.npz')
    selection = matrix.add_mutually_exclusive_group(required=True)
    selection.add_argument('--stations', help='IDs de gares séparés par des virgules')
    selection.add_argument('--all', action='store_true')
    matrix.add_argument('--output', default=DEFAULT_TRANSIT)
    matrix.set_defaults(function=command_matrix)

    detail = commands.add_parser('detail', help='afficher le détail d’un trajet')
    detail.add_argument('--depart', required=True)
    detail.add_argument('--arrivee', required=True)
    detail.add_argument('--transit', default=DEFAULT_TRANSIT)
    detail.set_defaults(function=command_detail)

    args = parser.parse_args()
    if getattr(args, 'budget', 1) <= 0:
        parser.error('--budget doit être strictement positif')
    args.function(args)


if __name__ == '__main__':
    console.install_silent_exit()
    main()
