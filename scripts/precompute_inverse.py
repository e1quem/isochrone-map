#!/usr/bin/env python3
"""Precompute driving durations from grid cells to SNCF stations."""
import argparse
import csv
import math
import os
import time

import numpy as np
import isochrone as iso

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STOPS_CSV = os.path.join(ROOT, 'data', 'Export_OpenData_SNCF_GTFS_NewTripId', 'stops.txt')
CACHE_DIR = os.path.join(ROOT, 'data', 'cache')
LAT_REF = 48.584972694523586
BENCHMARK_CHUNKS = (250, 500)


def load_inputs(pas):
    iso.BUDGET_MINUTES = 100000
    iso.GRID_SPACING_KM = pas
    iso.GRID_LAT_STEP = pas / 111.195
    iso.GRID_LON_STEP = pas / (111.195 * math.cos(math.radians(LAT_REF)))

    stations = []
    with open(STOPS_CSV, encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            if row.get('location_type') == '1':
                stations.append({'name': row['stop_id'], 'lat': float(row['stop_lat']),
                                 'lon': float(row['stop_lon']), 'minutes': 0.0})
    # precompute.py's 100000-minute circle is only used to enumerate every
    # cell surviving iter_circle_points' fixed rectangular France mask. Build
    # that masked rectangle directly to avoid materializing the enormous
    # off-mask meshgrid at 10 km (or finer).
    lat_min, lat_max, lon_min, lon_max = 41.3, 51.1, -5.2, 9.6
    i0, i1 = math.ceil(lat_min / iso.GRID_LAT_STEP), math.floor(lat_max / iso.GRID_LAT_STEP)
    j0, j1 = math.ceil(lon_min / iso.GRID_LON_STEP), math.floor(lon_max / iso.GRID_LON_STEP)
    ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing='ij')
    latitudes = ii * iso.GRID_LAT_STEP
    longitudes = jj * iso.GRID_LON_STEP
    p1 = math.radians(46.5)
    p2 = np.radians(latitudes)
    dp = p2 - p1
    dl = np.radians(longitudes - 2.5)
    haversine = (2 * 6371.0088 * np.arcsin(np.minimum(
        1.0, np.sqrt(np.sin(dp / 2) ** 2 +
                     math.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2))))
    full_radius_km = 100000 * 100 / 60.0
    keep = haversine < full_radius_km
    cells = [((int(i), int(j)), float(lat), float(lon))
             for i, j, lat, lon in zip(ii[keep], jj[keep],
                                       latitudes[keep], longitudes[keep])]
    cells.sort()
    keys = np.array([cell[0] for cell in cells], dtype=np.int64)
    sources = [{'name': f'{i},{j}', 'lat': lat, 'lon': lon, 'minutes': 0.0}
               for (i, j), lat, lon in cells]
    station_points = [(station['name'], station['lat'], station['lon'])
                      for station in stations]
    return stations, station_points, cells, sources, keys


def table_for(sources, station_points, errors, label):
    result = iso.table_matrix(sources, station_points, errors, label, 1)
    if result is None:
        detail = errors[-1] if errors else 'réponse OSRM absente'
        raise RuntimeError(f'Requête {label} en échec: {detail}')
    durations = result.get('durations')
    source_waypoints = result.get('sources')
    destination_waypoints = result.get('destinations')
    if (not isinstance(durations, list) or len(durations) != len(sources) or
            any(not isinstance(row, list) or len(row) != len(station_points) for row in durations) or
            not isinstance(source_waypoints, list) or len(source_waypoints) != len(sources) or
            not isinstance(destination_waypoints, list) or
            len(destination_waypoints) != len(station_points)):
        raise RuntimeError(f'Réponse OSRM incomplète ou dimensions inattendues pour {label}')
    return result


def waypoint_snaps(waypoints):
    return np.asarray([np.inf if point.get('distance') is None else float(point['distance'])
                       for point in waypoints], dtype=float)


def benchmark(sources, station_points):
    results = {}
    for chunk in BENCHMARK_CHUNKS:
        sample = sources[:min(chunk, len(sources))]
        elapsed_trials = []
        failure = None
        # Repeat once to reduce the effect of a transient OSRM response.
        for trial in range(2):
            errors = []
            started = time.perf_counter()
            try:
                table_for(sample, station_points, errors, f'benchmark-{chunk}-{trial + 1}')
            except Exception as exc:
                failure = f'{type(exc).__name__}: {exc}'
                break
            elapsed_trials.append(time.perf_counter() - started)
        if elapsed_trials:
            mean_seconds = sum(elapsed_trials) / len(elapsed_trials)
            results[chunk] = mean_seconds
            print(f'BENCHMARK sources={len(sample)} essais={len(elapsed_trials)} '
                  f'temps_s={mean_seconds:.3f} '
                  f'temps_par_source_ms={1000 * mean_seconds / len(sample):.3f}', flush=True)
        else:
            print(f'BENCHMARK sources={len(sample)} echec={failure}', flush=True)
    if not results:
        raise RuntimeError('Aucune taille de lot benchmarkée ne fonctionne.')
    fastest = min(results, key=results.get)
    print('CHUNK_RETENU', fastest, 'temps_moyen_s', f'{results[fastest]:.3f}', flush=True)
    return fastest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pas', type=float, required=True)
    args = parser.parse_args()
    if not math.isfinite(args.pas) or args.pas <= 0:
        parser.error('--pas doit être un nombre fini strictement positif')
    os.makedirs(CACHE_DIR, exist_ok=True)
    out = os.path.join(CACHE_DIR,
                       f'matrice_inv_{iso.compact_number(args.pas)}km.npz')
    if os.path.exists(out):
        raise FileExistsError(out)

    stations, station_points, cells, sources, keys = load_inputs(args.pas)
    print('CASES', len(cells), 'STATIONS', len(stations), flush=True)
    chunk_size = benchmark(sources, station_points)

    matrix = np.full((len(sources), len(station_points)), np.inf, dtype=np.float32)
    started = time.perf_counter()
    for s0 in range(0, len(sources), chunk_size):
        block_number = s0 // chunk_size + 1
        block = sources[s0:s0 + chunk_size]
        errors = []
        request_started = time.perf_counter()
        result = table_for(block, station_points, errors, f'bloc-{block_number}')
        request_seconds = time.perf_counter() - request_started

        durations = np.asarray(result['durations'], dtype=float)
        durations[np.isnan(durations)] = np.inf
        source_snaps = waypoint_snaps(result['sources'])
        destination_snaps = waypoint_snaps(result['destinations'])
        durations[source_snaps > 5000, :] = np.inf
        durations[:, destination_snaps > 5000] = np.inf
        matrix[s0:s0 + len(block)] = (durations / 60.0).astype(np.float32)
        print(f'BLOC {block_number} sources={len(block)} secondes={request_seconds:.3f} '
              f'cumul_s={time.perf_counter() - started:.1f}', flush=True)

    np.savez_compressed(out, matrix=matrix, keys=keys,
                        station_ids=np.asarray([station['name'] for station in stations]))
    print('SAUVE', out)
    print('MATRIX_SHAPE', matrix.shape, 'DTYPE', matrix.dtype)
    print('SECONDS_TOTAL', f'{time.perf_counter() - started:.3f}')


if __name__ == '__main__':
    main()
