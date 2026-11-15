#!/usr/bin/env python3
"""Precompute car durations station -> grid cell once, independent of origin."""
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
CHUNK = 300
DEST_BATCH = 500


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pas', type=float, required=True)
    args = parser.parse_args()
    iso.BUDGET_MINUTES = 100000
    iso.GRID_SPACING_KM = args.pas
    iso.GRID_LAT_STEP = args.pas / 111.195
    iso.GRID_LON_STEP = args.pas / (111.195 * math.cos(math.radians(48.584972694523586)))
    os.makedirs(CACHE_DIR, exist_ok=True)
    out = os.path.join(CACHE_DIR, f'matrice_{iso.compact_number(args.pas)}km.npz')
    if os.path.exists(out):
        raise FileExistsError(out)

    stations = []
    with open(STOPS_CSV, encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            if row.get('location_type') == '1':
                stations.append({'name': row['stop_id'], 'lat': float(row['stop_lat']),
                                 'lon': float(row['stop_lon']), 'minutes': 0.0})
    i0, i1 = math.ceil(41.3 / iso.GRID_LAT_STEP), math.floor(51.1 / iso.GRID_LAT_STEP)
    j0, j1 = math.ceil(-5.2 / iso.GRID_LON_STEP), math.floor(9.6 / iso.GRID_LON_STEP)
    cells = [((i, j), i * iso.GRID_LAT_STEP, j * iso.GRID_LON_STEP)
             for i in range(i0, i1 + 1) for j in range(j0, j1 + 1)]
    keys = np.array([c[0] for c in cells])
    print('STATIONS', len(stations), 'CASES', len(cells), flush=True)

    matrix = np.full((len(stations), len(cells)), np.inf, dtype=np.float32)
    errors = []
    started = time.perf_counter()
    for s0 in range(0, len(stations), CHUNK):
        block = stations[s0:s0 + CHUNK]
        for d0 in range(0, len(cells), DEST_BATCH):
            batch = cells[d0:d0 + DEST_BATCH]
            result = iso.table_matrix(block, batch, errors, s0 // CHUNK + 1, d0 // DEST_BATCH + 1)
            if result is None:
                raise RuntimeError(f'Bloc {s0 // CHUNK + 1} en echec: {errors[-1]}')
            d = np.array(result['durations'], dtype=float)
            d[np.isnan(d)] = np.inf
            snaps = np.array([np.inf if w.get('distance') is None else float(w['distance'])
                              for w in result['destinations']])
            d[:, snaps > 5000] = np.inf
            src_snaps = np.array([np.inf if w.get('distance') is None else float(w['distance'])
                                  for w in result['sources']])
            d[src_snaps > 5000, :] = np.inf
            matrix[s0:s0 + len(block), d0:d0 + len(batch)] = d / 60.0
        print(f'BLOC {s0 // CHUNK + 1} ok, {time.perf_counter() - started:.1f}s', flush=True)
    np.savez_compressed(out, matrix=matrix, keys=keys,
                        station_ids=np.array([s['name'] for s in stations]))
    print('SAUVE', out)


if __name__ == '__main__':
    main()