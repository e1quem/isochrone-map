#!/usr/bin/env python3
"""Find GTFS stations reachable by car from a supplied origin using OSRM."""
import argparse
import csv
import json
import os
import sys
import time

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
from general import osrm
from general.trainTransit import budget_tag

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMP_DIR = os.path.join(ROOT, 'data/temp')
STOPS_CSV = os.path.join(ROOT, 'data', 'Export_OpenData_SNCF_GTFS_NewTripId', 'stops.txt')
MAX_DESTINATIONS = 500


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--nom', required=True)
    parser.add_argument('--lat', required=True, type=float)
    parser.add_argument('--lon', required=True, type=float)
    parser.add_argument('--budget', type=int, default=240,
                        help='plafond de conduite en minutes (défaut : 240)')
    parser.add_argument('--pas', type=float, default=0.1,
                        help='pas de la grille en km; seuil de snap associé')
    args = parser.parse_args()
    if args.budget <= 0:
        parser.error('--budget doit être un entier strictement positif')
    if args.pas <= 0:
        parser.error('--pas doit être strictement positif')
    snap_limit_m = args.pas * 1000
    started = time.perf_counter()
    os.makedirs(TEMP_DIR, exist_ok=True)
    output_csv = os.path.join(TEMP_DIR, f'stations{args.nom}_{budget_tag(args.budget)}.csv')
    metadata_path = output_csv + '.meta.json'
    stations = []
    with open(STOPS_CSV, encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            if row.get('location_type') != '1':
                continue
            try:
                lat, lon = float(row['stop_lat']), float(row['stop_lon'])
            except (KeyError, TypeError, ValueError):
                continue
            stations.append({'stop_id': row['stop_id'], 'stop_name': row.get('stop_name', ''),
                             'stop_lat': row['stop_lat'], 'stop_lon': row['stop_lon'],
                             '_lat': lat, '_lon': lon})

    errors = []
    origin = {'name': args.nom, 'lat': args.lat, 'lon': args.lon}
    origin_snap = osrm.nearest_distance(origin, errors)
    if origin_snap is None:
        raise RuntimeError(errors[-1])
    if origin_snap > snap_limit_m:
        raise RuntimeError(
            f'L’origine est à {origin_snap:.0f} m du réseau, '
            f'au-delà du seuil de {snap_limit_m:.0f} m')

    kept = []
    for offset in range(0, len(stations), MAX_DESTINATIONS):
        batch = stations[offset:offset + MAX_DESTINATIONS]
        destinations = [
            (row['stop_id'], row['_lat'], row['_lon']) for row in batch
        ]
        payload = osrm.table_matrix(
            [origin], destinations, errors,
            f'stations {offset // MAX_DESTINATIONS + 1}')
        if payload is None:
            raise RuntimeError(errors[-1])
        for station, duration, waypoint in zip(
                batch, payload['durations'][0], payload['destinations']):
            snap = waypoint.get('distance')
            if snap is None or float(snap) > snap_limit_m or duration is None:
                continue
            seconds = float(duration)
            if seconds > args.budget * 60:
                continue
            kept.append({k: station[k] for k in ('stop_id', 'stop_name', 'stop_lat', 'stop_lon')} |
                        {'seconds_voiture': f'{seconds:.3f}'})

    csv_tmp = f'{output_csv}.tmp'
    with open(csv_tmp, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['stop_id', 'stop_name', 'stop_lat', 'stop_lon',
                                               'seconds_voiture'], lineterminator='\n')
        writer.writeheader()
        writer.writerows(kept)
    metadata_tmp = f'{metadata_path}.tmp'
    with open(metadata_tmp, 'w', encoding='utf-8') as metadata_file:
        json.dump({
            'budget_minutes': args.budget,
            'origin': {'name': args.nom, 'lat': args.lat, 'lon': args.lon},
            'stations_csv': os.path.basename(output_csv),
            'pas_km': args.pas,
            'snap_limit_m': snap_limit_m,
        }, metadata_file, ensure_ascii=False, indent=2)
    os.replace(csv_tmp, output_csv)
    os.replace(metadata_tmp, metadata_path)
    print('ORIGIN', args.nom, args.lat, args.lon)
    print('BUDGET', args.budget)
    print('STATIONS INPUT', len(stations))
    print('STATIONS KEPT', len(kept))
    print('TIME', f'{time.perf_counter() - started:.3f}')


if __name__ == '__main__':
    main()
