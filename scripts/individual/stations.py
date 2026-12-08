import argparse
import json
import time
import csv
import sys
import os

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)

from general.trainTransit import budget_tag
from general import console, osrm


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMP_DIR = os.path.join(ROOT, 'data/temp')
STOPS_CSV = os.path.join(ROOT, 'data', 'Export_OpenData_SNCF_GTFS_NewTripId', 'stops.txt')
MAX_DESTINATIONS, MAX_CAR_KMH = 500, 150
CAR_URL = os.environ.get('OSRM_CAR_URL', osrm.URL)


def access_times(origin, stations, snap_limit_m, budget_seconds, url):
    """Retourne les temps voiture en secondes pour les gares sous le budget.

    L'origine et chaque destination doivent être snappées à `snap_limit_m` ou
    moins. Les gares sont demandées par paquets de 500.
    """
    errors = []
    snap = osrm.nearest_distance(origin, errors, url)

    if snap is None:
        raise RuntimeError(errors[-1])

    if snap > snap_limit_m:
        return {}

    times = {}

    for offset in range(0, len(stations), MAX_DESTINATIONS):
        batch = stations[offset:offset + MAX_DESTINATIONS]
        destinations = [(row['stop_id'], row['_lat'], row['_lon']) for row in batch]
        payload = osrm.table_matrix(
            [origin], destinations, errors,
            f'stations {offset // MAX_DESTINATIONS + 1}', url)

        if payload is None:
            raise RuntimeError(errors[-1])

        for station, duration, waypoint in zip(
                batch, payload['durations'][0], payload['destinations']):
            snap = waypoint.get('distance')

            if snap is None or float(snap) > snap_limit_m or duration is None:
                continue

            seconds = float(duration)

            if seconds <= budget_seconds:
                times[station['stop_id']] = seconds

    return times


def main():
    """Écrit les accès voiture et piéton aux gares pour une origine.

    Le piéton est estimé en ligne droite à `osrm.WALK_KMH`. Le CSV final garde
    l'union des gares accessibles en voiture ou à pied.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument('--nom', required=True)
    parser.add_argument('--lat', required=True, type=float)
    parser.add_argument('--lon', required=True, type=float)
    parser.add_argument('--budget', type=int, required=True, help='plafond de conduite en minutes')
    parser.add_argument('--pas', type=float, required=True, help='pas de la grille en km; seuil de snap associé')
    args = parser.parse_args()

    if args.budget <= 0:
        parser.error('--budget doit être un entier strictement positif')

    if args.pas <= 0:
        parser.error('--pas doit être strictement positif')

    snap_limit_m = args.pas * 2000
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

    origin = {'name': args.nom, 'lat': args.lat, 'lon': args.lon}
    mode_times = {}

    car_candidates = [
        station for station in stations
        if osrm.haversine_km(
            args.lat, args.lon, station['_lat'], station['_lon'])
        <= args.budget / 60 * MAX_CAR_KMH]
    mode_times['voiture'] = access_times(
        origin, car_candidates, snap_limit_m, args.budget * 60, CAR_URL)

    budget_seconds = args.budget * 60
    mode_times['pied'] = {}
    # shortcut: marche à vol d'oiseau, sans barrières; passer à un routage piéton
    # si l'accessibilité locale doit être opérationnelle.
    for station in stations:
        seconds = osrm.haversine_km(
            args.lat, args.lon, station['_lat'], station['_lon']
        ) / osrm.WALK_KMH * 3600
        if seconds <= budget_seconds:
            mode_times['pied'][station['stop_id']] = seconds

    if not any(mode_times.values()):
        print('Coordonnées trop isolées', file=sys.stderr, flush=True)
        return 2

    kept = []
    for station in stations:
        car = mode_times['voiture'].get(station['stop_id'])
        foot = mode_times['pied'].get(station['stop_id'])
        if car is None and foot is None:
            continue

        kept.append({
            **{k: station[k] for k in (
                'stop_id', 'stop_name', 'stop_lat', 'stop_lon')},
            'seconds_voiture': '' if car is None else f'{car:.3f}',
            'seconds_pied': '' if foot is None else f'{foot:.3f}'})

    csv_tmp = f'{output_csv}.tmp'
    with open(csv_tmp, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['stop_id', 'stop_name', 'stop_lat', 'stop_lon', 'seconds_voiture', 'seconds_pied'], lineterminator='\n')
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
            'modes': ['voiture', 'pied'],
        }, metadata_file, ensure_ascii=False, indent=2)
    # CSV et métadonnées ne sont visibles qu'une fois les deux fichiers prêts.
    os.replace(csv_tmp, output_csv)
    os.replace(metadata_tmp, metadata_path)
    console.debug('ORIGIN', args.nom, args.lat, args.lon)
    console.debug('BUDGET', args.budget)
    console.debug('STATIONS INPUT', len(stations))
    console.debug('STATIONS KEPT', len(kept))
    console.debug('TIME', f'{time.perf_counter() - started:.3f}')
    if not console.DEBUG and not os.environ.get('ISOCHRONE_PIPELINE'):
        print(
            f'Stations : {len(stations)} analysées, {len(kept)} conservées '
            f'({time.perf_counter() - started:.1f}s)',
            flush=True)


if __name__ == '__main__':
    console.install_silent_exit()
    sys.exit(main())
