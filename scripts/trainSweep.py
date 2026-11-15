#!/usr/bin/env python3
"""Calculate best car-plus-transit journeys over seven specified GTFS days."""
import argparse
import csv
import datetime
import heapq
import json
import math
import os
import time
import unicodedata
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMP_DIR = os.path.join(ROOT, 'data', 'temp')
GTFS = os.path.join(ROOT, 'data', 'Export_OpenData_SNCF_GTFS_NewTripId')
DEFAULT_BUDGET_MINUTES = 240
SERVICE_DATES = tuple(datetime.date(2027, 1, 11) + datetime.timedelta(days=i)
                      for i in range(7))

SAME_STATION_TRANSFER_MINUTES = 5
NEARBY_TRANSFER_RADIUS_METERS = 1500
NEARBY_TRANSFER_FIXED_MINUTES = 5
WALKING_DISTANCE_FACTOR = 1.3
WALKING_SPEED_METERS_PER_SECOND = 1.25
PARIS_TO_PARIS_TRANSFER_MINUTES = 45
OUTPUT_FIELDS = ['stop_id', 'stop_name', 'stop_lat', 'stop_lon',
                 'minutes_totales', 'route_type', 'jour']
WEEKDAYS_FR = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')


def read_csv(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def seconds(value):
    h, m, s = (int(x) for x in value.split(':'))
    return h * 3600 + m * 60 + s


def haversine_m(lat1, lon1, lat2, lon2):
    radius = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))


def normalized(text):
    text = unicodedata.normalize('NFKD', text.casefold())
    return ''.join(c for c in text if c.isalnum())


def budget_tag(minutes):
    return f'{minutes // 60}h' if minutes % 60 == 0 else f'{minutes}min'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--nom', required=True)
    parser.add_argument('--lat', required=True, type=float)
    parser.add_argument('--lon', required=True, type=float)
    parser.add_argument('--budget', type=int, default=DEFAULT_BUDGET_MINUTES,
                        help='plafond du temps total en minutes (défaut : 240)')
    args = parser.parse_args()
    if args.budget <= 0:
        parser.error('--budget doit être un entier strictement positif')
    tag = budget_tag(args.budget)
    os.makedirs(TEMP_DIR, exist_ok=True)
    origins_path = os.path.join(TEMP_DIR, f'stations{args.nom}_{tag}.csv')
    origins_meta_path = origins_path + '.meta.json'
    output_path = os.path.join(
        TEMP_DIR, f'resultat_voiture_transports_{args.nom}_{tag}_20270111-20270117.csv')
    output_meta_path = output_path + '.meta.json'
    for path in (output_path, output_meta_path):
        if os.path.exists(path):
            raise FileExistsError(f'Refusing to overwrite existing file: {path}')
    if not os.path.isfile(origins_meta_path):
        raise FileNotFoundError(
            f'Métadonnées gares absentes: {origins_meta_path}; relancez stations.py '
            f'avec --budget {args.budget}.')
    with open(origins_meta_path, encoding='utf-8') as metadata_file:
        origins_metadata = json.load(metadata_file)
    if origins_metadata.get('budget_minutes') != args.budget:
        raise ValueError(
            f'Budget incompatible: gares calculées avec {origins_metadata.get("budget_minutes")} min, '
            f'mais --budget {args.budget} min a été demandé.')
    origin_metadata = origins_metadata.get('origin', {})
    if (origin_metadata.get('name') != args.nom or
            float(origin_metadata.get('lat', float('nan'))) != args.lat or
            float(origin_metadata.get('lon', float('nan'))) != args.lon):
        raise ValueError('Les coordonnées ou le nom de l’origine ne correspondent pas au CSV de gares.')
    started = time.perf_counter()

    exceptions = read_csv(os.path.join(GTFS, 'calendar_dates.txt'))
    added = defaultdict(set)
    removed = defaultdict(set)
    for row in exceptions:
        if row['exception_type'] == '1':
            added[row['date']].add(row['service_id'])
        elif row['exception_type'] == '2':
            removed[row['date']].add(row['service_id'])

    route_types = {r['route_id']: r['route_type']
                   for r in read_csv(os.path.join(GTFS, 'routes.txt'))}
    stops = {r['stop_id']: r for r in read_csv(os.path.join(GTFS, 'stops.txt'))}
    origins = read_csv(origins_path)
    trip_meta = {r['trip_id']: (r['service_id'], r['route_id'])
                 for r in read_csv(os.path.join(GTFS, 'trips.txt'))}
    trip_rows = defaultdict(list)
    for row in read_csv(os.path.join(GTFS, 'stop_times.txt')):
        trip_rows[row['trip_id']].append(row)

    stop_station = {}
    station_info = {}
    for sid, stop in stops.items():
        station_id = stop.get('parent_station') or sid
        stop_station[sid] = station_id
        if station_id not in station_info or sid == station_id:
            station_info[station_id] = stops.get(station_id, stop)

    station_coords = {}
    for station_id, row in station_info.items():
        try:
            station_coords[station_id] = (float(row['stop_lat']), float(row['stop_lon']))
        except (KeyError, TypeError, ValueError):
            continue
    transfers = {sid: {sid: SAME_STATION_TRANSFER_MINUTES * 60} for sid in station_info}
    paris_ids = [sid for sid, row in station_info.items()
                 if row.get('stop_name', '').casefold().startswith('paris')]
    for i, left in enumerate(paris_ids):
        for right in paris_ids[i + 1:]:
            transfers[left][right] = PARIS_TO_PARIS_TRANSFER_MINUTES * 60
            transfers[right][left] = PARIS_TO_PARIS_TRANSFER_MINUTES * 60

    cell_size = 0.01
    coord_grid = defaultdict(list)
    for sid, (lat, lon) in station_coords.items():
        coord_grid[(math.floor(lat / cell_size), math.floor(lon / cell_size))].append(sid)
    for left, (lat, lon) in station_coords.items():
        gx, gy = math.floor(lat / cell_size), math.floor(lon / cell_size)
        for x in range(gx - 3, gx + 4):
            for y in range(gy - 3, gy + 4):
                for right in coord_grid.get((x, y), ()):
                    if right <= left or (left in paris_ids and right in paris_ids):
                        continue
                    rlat, rlon = station_coords[right]
                    distance = haversine_m(lat, lon, rlat, rlon)
                    if distance < NEARBY_TRANSFER_RADIUS_METERS:
                        duration = (NEARBY_TRANSFER_FIXED_MINUTES * 60 +
                                    distance * WALKING_DISTANCE_FACTOR /
                                    WALKING_SPEED_METERS_PER_SECOND)
                        transfers[left][right] = duration
                        transfers[right][left] = duration

    # Best record: stop_id -> (elapsed seconds, final route_type, weekday).
    best = {}
    for service_date in SERVICE_DATES:
        day_started = time.perf_counter()
        date_key = service_date.strftime('%Y%m%d')
        active = added[date_key] - removed[date_key]
        active_trip_ids = {tid for tid, (service_id, _route_id) in trip_meta.items()
                           if service_id in active}
        trips = {}
        departures = defaultdict(list)
        for trip_id in active_trip_ids:
            rows = trip_rows.get(trip_id, ())
            if not rows:
                continue
            rows.sort(key=lambda row: int(row['stop_sequence']))
            sequence = []
            for row in rows:
                if row['stop_id'] not in stops:
                    continue
                sequence.append((row['stop_id'], seconds(row['arrival_time']),
                                 seconds(row['departure_time'])))
            if not sequence:
                continue
            route_type = route_types.get(trip_meta[trip_id][1], '')
            trips[trip_id] = (sequence, route_type)
            for index, (stop_id, _arrival, departure) in enumerate(sequence):
                departures[stop_station[stop_id]].append(
                    (departure, trip_id, index, stop_id))
        for options in departures.values():
            options.sort()

        day_best = {}
        distance_to = {}
        last_route_type = {}
        board_idx = {}
        runs = []
        for origin in origins:
            origin_id = origin['stop_id']
            if origin_id not in stops:
                continue
            car_seconds = int(float(origin['minutes_voiture']) * 60 + 0.5)
            origin_station = stop_station[origin_id]
            for first_departure, first_trip, first_index, _first_stop in departures.get(origin_station, ()):
                runs.append((first_departure - car_seconds, first_departure, first_trip, first_index))
        runs.sort(reverse=True)
        for home_departure, first_departure, first_trip, first_index in runs:
            heap = []
            first_sequence, first_type = trips[first_trip]
            first_stop_id = first_sequence[first_index][0]
            if first_stop_id not in distance_to or first_departure < distance_to[first_stop_id]:
                distance_to[first_stop_id] = first_departure
                last_route_type[first_stop_id] = first_type
                heapq.heappush(heap, (first_departure, first_stop_id))
                limit = board_idx.get(first_trip, len(first_sequence))
                board_idx[first_trip] = min(limit, first_index)
                for stop_id, arrival, _departure in first_sequence[first_index + 1:limit + 1]:
                    if stop_id not in distance_to or arrival < distance_to[stop_id]:
                        distance_to[stop_id] = arrival
                        last_route_type[stop_id] = first_type
                        heapq.heappush(heap, (arrival, stop_id))

                while heap:
                    arrival, stop_id = heapq.heappop(heap)
                    if arrival != distance_to.get(stop_id):
                        continue
                    elapsed = arrival - home_departure
                    if elapsed > args.budget * 60:
                        break
                    old = day_best.get(stop_id)
                    if old is None or elapsed < old[0]:
                        day_best[stop_id] = (elapsed, last_route_type[stop_id])
                    station_key = stop_station[stop_id]
                    for next_station, transfer_seconds in transfers.get(station_key, {}).items():
                        ready = arrival + transfer_seconds
                        options = departures.get(next_station, ())
                        low, high = 0, len(options)
                        while low < high:
                            middle = (low + high) // 2
                            if options[middle][0] < ready:
                                low = middle + 1
                            else:
                                high = middle
                        for option_index in range(low, len(options)):
                            _departure, next_trip, index, _board_stop = options[option_index]
                            sequence, next_type = trips[next_trip]
                            limit = board_idx.get(next_trip, len(sequence))
                            if index >= limit:
                                continue
                            board_idx[next_trip] = index
                            for next_stop, next_arrival, _next_departure in sequence[index + 1:limit + 1]:
                                if (next_stop not in distance_to or
                                        next_arrival < distance_to[next_stop]):
                                    distance_to[next_stop] = next_arrival
                                    last_route_type[next_stop] = next_type
                                    heapq.heappush(heap, (next_arrival, next_stop))

        weekday = WEEKDAYS_FR[service_date.weekday()]
        for stop_id, (elapsed, route_type) in day_best.items():
            old = best.get(stop_id)
            if old is None or elapsed < old[0]:
                best[stop_id] = (elapsed, route_type, weekday)
        print(f'JOUR {service_date.isoformat()} {weekday}: services={len(active)}, '
              f'arrets_atteints={len(day_best)}, secondes={time.perf_counter() - day_started:.3f}',
              flush=True)

    with open(output_path, 'x', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS, lineterminator='\n')
        writer.writeheader()
        output_rows = []
        for stop_id, (elapsed, route_type, weekday) in best.items():
            stop = stops[stop_id]
            output_rows.append({
                'stop_id': stop_id, 'stop_name': stop.get('stop_name', ''),
                'stop_lat': stop.get('stop_lat', ''), 'stop_lon': stop.get('stop_lon', ''),
                'minutes_totales': int((elapsed + 30) // 60),
                'route_type': route_type, 'jour': weekday,
            })
        output_rows.sort(key=lambda row: row['minutes_totales'])
        writer.writerows(output_rows)
    with open(output_meta_path, 'x', encoding='utf-8') as metadata_file:
        json.dump({
            'budget_minutes': args.budget,
            'origin': {'name': args.nom, 'lat': args.lat, 'lon': args.lon},
            'service_dates': [day.isoformat() for day in SERVICE_DATES],
            'trains_csv': os.path.basename(output_path),
            'station_csv': os.path.basename(origins_path),
        }, metadata_file, ensure_ascii=False, indent=2)

    counts = defaultdict(int)
    for row in output_rows:
        counts[row['route_type']] += 1
    print('TIME', f'{time.perf_counter() - started:.3f}')


if __name__ == '__main__':
    main()
