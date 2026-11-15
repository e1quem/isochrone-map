#!/usr/bin/env python3
"""Build a per-departure-station minimum travel-time matrix from the GTFS."""
import argparse
import csv
import datetime
import heapq
import math
import os
import time
from collections import defaultdict

import trainSweep as ts

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUTPUT = os.path.join(ROOT, 'data', 'cache', 'trainmat_train.csv')


def load_network():
    exceptions = ts.read_csv(os.path.join(ts.GTFS, 'calendar_dates.txt'))
    added, removed = defaultdict(set), defaultdict(set)
    for row in exceptions:
        if row['exception_type'] == '1':
            added[row['date']].add(row['service_id'])
        elif row['exception_type'] == '2':
            removed[row['date']].add(row['service_id'])
    route_types = {r['route_id']: r['route_type']
                   for r in ts.read_csv(os.path.join(ts.GTFS, 'routes.txt'))}
    stops = {r['stop_id']: r for r in ts.read_csv(os.path.join(ts.GTFS, 'stops.txt'))}
    trip_meta = {r['trip_id']: (r['service_id'], r['route_id'])
                 for r in ts.read_csv(os.path.join(ts.GTFS, 'trips.txt'))}
    trip_rows = defaultdict(list)
    for row in ts.read_csv(os.path.join(ts.GTFS, 'stop_times.txt')):
        trip_rows[row['trip_id']].append(row)

    stop_station, station_info = {}, {}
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
            pass
    transfers = {sid: {sid: ts.SAME_STATION_TRANSFER_MINUTES * 60}
                 for sid in station_info}
    paris_ids = {sid for sid, row in station_info.items()
                 if row.get('stop_name', '').casefold().startswith('paris')}
    paris_ids = sorted(paris_ids)
    for i, left in enumerate(paris_ids):
        for right in paris_ids[i + 1:]:
            transfers[left][right] = ts.PARIS_TO_PARIS_TRANSFER_MINUTES * 60
            transfers[right][left] = ts.PARIS_TO_PARIS_TRANSFER_MINUTES * 60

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
                    distance = ts.haversine_m(lat, lon, rlat, rlon)
                    if distance < ts.NEARBY_TRANSFER_RADIUS_METERS:
                        duration = (ts.NEARBY_TRANSFER_FIXED_MINUTES * 60 +
                                    distance * ts.WALKING_DISTANCE_FACTOR /
                                    ts.WALKING_SPEED_METERS_PER_SECOND)
                        transfers[left][right] = duration
                        transfers[right][left] = duration

    days = []
    for service_date in ts.SERVICE_DATES:
        date_key = service_date.strftime('%Y%m%d')
        active = added[date_key] - removed[date_key]
        trips, departures = {}, defaultdict(list)
        active_trip_ids = {tid for tid, (service_id, _route_id) in trip_meta.items()
                           if service_id in active}
        for trip_id in active_trip_ids:
            rows = trip_rows.get(trip_id, ())
            if not rows:
                continue
            rows.sort(key=lambda row: int(row['stop_sequence']))
            sequence = [(row['stop_id'], ts.seconds(row['arrival_time']),
                         ts.seconds(row['departure_time']))
                        for row in rows if row['stop_id'] in stops]
            if not sequence:
                continue
            trips[trip_id] = (sequence, route_types.get(trip_meta[trip_id][1], ''))
            for index, (stop_id, _arrival, departure) in enumerate(sequence):
                departures[stop_station[stop_id]].append(
                    (departure, trip_id, index, stop_id))
        for options in departures.values():
            options.sort()
        days.append((service_date, trips, departures))
    return stops, stop_station, station_info, days, transfers


def one_departure_station(origin_station, stops, stop_station, trips, departures,
                          transfers):
    """Mirror trainSweep's run/Dijkstra loop for one station with zero car time."""
    runs = [(dep, dep, trip, index)
            for dep, trip, index, _sid in departures.get(origin_station, ())]
    runs.sort(reverse=True)
    day_best = {}
    distance_to, last_route_type, board_idx = {}, {}, {}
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
                old = day_best.get(stop_id)
                elapsed = arrival - home_departure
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
    return day_best


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument('--stations', help='IDs de gares séparés par des virgules')
    selection.add_argument('--all', action='store_true', help='toutes les gares location_type=1')
    parser.add_argument('--output', default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    stops, stop_station, station_info, days, transfers = load_network()
    if args.all:
        origins = [sid for sid, row in stops.items() if row.get('location_type') == '1']
    else:
        origins = [item.strip() for item in args.stations.split(',') if item.strip()]
    origins = list(dict.fromkeys(origins))
    invalid = [sid for sid in origins if sid not in stops]
    if invalid:
        parser.error('IDs absents du GTFS: ' + ','.join(invalid[:20]))
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    if os.path.exists(args.output):
        raise FileExistsError(f'Refusing to overwrite existing file: {args.output}')

    started = time.perf_counter()
    total_station_seconds = 0.0
    with open(args.output, 'x', encoding='utf-8', newline='') as out:
        writer = csv.writer(out, lineterminator='\n')
        writer.writerow(['stop_id_depart', 'stop_id_arrivee', 'minutes'])
        for number, origin_id in enumerate(origins, 1):
            origin_station = stop_station[origin_id]
            station_started = time.perf_counter()
            best = {}
            for _date, trips, departures in days:
                day_best = one_departure_station(origin_station, stops, stop_station,
                                                 trips, departures, transfers)
                for stop_id, (elapsed, _route_type) in day_best.items():
                    old = best.get(stop_id)
                    if old is None or elapsed < old:
                        best[stop_id] = elapsed
            by_station = {}
            for stop_id, elapsed in best.items():
                target = stop_station[stop_id]
                by_station[target] = min(by_station.get(target, math.inf), elapsed / 60.0)
            for target, minutes in sorted(by_station.items()):
                writer.writerow([origin_station, target, f'{minutes:.6f}'])
            # Keep an explicit origin marker when no service is reachable; this
            # lets downstream checks distinguish an empty row from a missing run.
            if not by_station:
                writer.writerow([origin_station, '', ''])
            elapsed = time.perf_counter() - station_started
            total_station_seconds += elapsed
            print(f'GARE {number}/{len(origins)} id={origin_station} '
                  f'secondes={elapsed:.3f} atteintes={len(by_station)}', flush=True)
    print('GARES', len(origins))
    print('OUTPUT', args.output)
    print('SECONDS_GARES', f'{total_station_seconds:.3f}')
    print('SECONDS_TOTAL', f'{time.perf_counter() - started:.3f}')
    if origins:
        estimate = total_station_seconds / len(origins) * 3425
        print('EXTRAPOLATION_3425_GARES_SECONDS', f'{estimate:.1f}')
        print('EXTRAPOLATION_3425_GARES_HOURS', f'{estimate / 3600:.2f}')


if __name__ == '__main__':
    main()
