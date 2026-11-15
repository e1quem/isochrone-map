#!/usr/bin/env python3
"""Compute direct driving times for every routable grid-cell pair, resumably."""
import argparse
import hashlib
import json
import math
import os
import sys
import time
import sys

import numpy as np
import isochrone as iso

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT, 'data', 'cache')
_pas = float(sys.argv[sys.argv.index('--pas') + 1]) if '--pas' in sys.argv else 10.0
TAG = f'{_pas:g}km'
KEYS_PATH = os.path.join(CACHE_DIR, f'full_{TAG}_keys.npz')
GRID_PATH = os.path.join(CACHE_DIR, f'matrice_{TAG}.npz')
FULL_PATH = os.path.join(CACHE_DIR, f'full_{TAG}.npy')
OUTPUT_PATH = os.path.join(CACHE_DIR, f'direct_{TAG}.npy')
PARTIAL_PATH = os.path.join(CACHE_DIR, f'direct_{TAG}.partial.npy')
PROGRESS_PATH = os.path.join(CACHE_DIR, f'direct_{TAG}.progress')
SOURCE_BLOCK_SIZE = 50
DESTINATION_BATCH_SIZE = 500
SNAP_LIMIT_METERS = 5000.0
GRID_SPACING_KM = _pas
LAT_REF = 48.584972694523586


def fingerprint(*arrays):
    digest = hashlib.sha256()
    for array in arrays:
        contiguous = np.ascontiguousarray(array)
        digest.update(str(contiguous.shape).encode('ascii'))
        digest.update(contiguous.dtype.str.encode('ascii'))
        digest.update(contiguous.tobytes())
    return digest.hexdigest()


def save_progress(state):
    temporary = PROGRESS_PATH + '.tmp'
    with open(temporary, 'w', encoding='utf-8') as f:
        json.dump(state, f, separators=(',', ':'))
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporary, PROGRESS_PATH)


def read_progress(signature, block_count, shape):
    if os.path.exists(PROGRESS_PATH):
        with open(PROGRESS_PATH, encoding='utf-8') as f:
            state = json.load(f)
        if state.get('signature') != signature:
            raise ValueError('Fichier de progression incompatible avec les clés ou paramètres.')
        if state.get('shape') != list(shape):
            raise ValueError('Forme du fichier de progression incompatible.')
        if not os.path.isfile(PARTIAL_PATH):
            raise FileNotFoundError(f'Progression présente mais matrice partielle absente: {PARTIAL_PATH}')
        completed = {int(i) for i in state.get('completed_blocks', [])}
        if any(i < 0 or i >= block_count for i in completed):
            raise ValueError('La progression contient un numéro de bloc invalide.')
        state['completed_blocks'] = sorted(completed)
        state.setdefault('block_seconds', {})
        return state, False
    if os.path.exists(PARTIAL_PATH):
        raise FileExistsError(
            f'Matrice partielle présente sans progression ({PARTIAL_PATH}); '
            'elle ne sera pas écrasée automatiquement.')
    state = {
        'version': 1,
        'signature': signature,
        'shape': list(shape),
        'source_block_size': SOURCE_BLOCK_SIZE,
        'destination_batch_size': DESTINATION_BATCH_SIZE,
        'completed_blocks': [],
        'block_seconds': {},
        'complete': False,
    }
    return state, True


def snap_distances(waypoints, expected, label):
    if not isinstance(waypoints, list) or len(waypoints) != expected:
        raise RuntimeError(f'{label}: nombre de waypoints inattendu')
    return np.asarray([
        np.inf if waypoint.get('distance') is None else float(waypoint['distance'])
        for waypoint in waypoints
    ], dtype=float)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--pas', type=float, default=10.0)
    ap.parse_args()
    if os.path.exists(OUTPUT_PATH):
        raise FileExistsError(f'Refusing to overwrite existing result: {OUTPUT_PATH}')
    for path in (KEYS_PATH, GRID_PATH, FULL_PATH):
        if not os.path.isfile(path):
            raise FileNotFoundError(path)

    key_data = np.load(KEYS_PATH)
    grid_data = np.load(GRID_PATH)
    origin_keys = np.asarray(key_data['origin_keys'], dtype=np.int64)
    destination_keys = np.asarray(key_data['destination_keys'], dtype=np.int64)
    origin_indices = np.asarray(key_data['origin_indices'], dtype=np.int64)
    destination_indices = np.asarray(key_data['destination_indices'], dtype=np.int64)
    all_keys = np.asarray(grid_data['keys'], dtype=np.int64)
    full = np.load(FULL_PATH, mmap_mode='r')

    if origin_keys.shape != (len(origin_indices), 2):
        raise ValueError('origin_keys et origin_indices ont des dimensions incompatibles')
    if destination_keys.shape != (len(destination_indices), 2):
        raise ValueError('destination_keys et destination_indices ont des dimensions incompatibles')
    if (not np.array_equal(origin_keys, all_keys[origin_indices]) or
            not np.array_equal(destination_keys, all_keys[destination_indices])):
        raise ValueError('Les clés routables ne correspondent pas aux indices de matrice_10km')
    expected_shape = (len(origin_keys), len(destination_keys))
    if full.shape != expected_shape:
        raise ValueError(f'full_10km.npy a la forme {full.shape}, attendu {expected_shape}')

    signature = fingerprint(origin_keys, destination_keys, origin_indices,
                            destination_indices,
                            np.asarray([SOURCE_BLOCK_SIZE, DESTINATION_BATCH_SIZE,
                                        SNAP_LIMIT_METERS, GRID_SPACING_KM, LAT_REF],
                                       dtype=np.float64))
    block_count = (len(origin_keys) + SOURCE_BLOCK_SIZE - 1) // SOURCE_BLOCK_SIZE
    state, create = read_progress(signature, block_count, expected_shape)
    if create:
        result = np.lib.format.open_memmap(
            PARTIAL_PATH, mode='w+', dtype=np.uint16, shape=expected_shape)
        result[:] = np.uint16(65535)
        result.flush()
        save_progress(state)
    else:
        result = np.lib.format.open_memmap(PARTIAL_PATH, mode='r+', dtype=np.uint16)
        if result.shape != expected_shape or result.dtype != np.uint16:
            raise ValueError('La matrice partielle existante a une forme ou un type incompatible.')

    iso.GRID_SPACING_KM = GRID_SPACING_KM
    iso.GRID_LAT_STEP = GRID_SPACING_KM / 111.195
    iso.GRID_LON_STEP = GRID_SPACING_KM / (
        111.195 * math.cos(math.radians(LAT_REF)))
    sources = [
        {'name': f'{int(i)},{int(j)}',
         'lat': int(i) * iso.GRID_LAT_STEP,
         'lon': int(j) * iso.GRID_LON_STEP,
         'minutes': 0.0}
        for i, j in origin_keys
    ]
    destinations = [
        ((int(i), int(j)), int(i) * iso.GRID_LAT_STEP, int(j) * iso.GRID_LON_STEP)
        for i, j in destination_keys
    ]

    completed = set(state['completed_blocks'])
    started = time.perf_counter()
    for block_number in range(block_count):
        if block_number in completed:
            continue
        start = block_number * SOURCE_BLOCK_SIZE
        end = min(start + SOURCE_BLOCK_SIZE, len(sources))
        source_block = sources[start:end]
        block_started = time.perf_counter()
        errors = []
        for d0 in range(0, len(destinations), DESTINATION_BATCH_SIZE):
            d1 = min(d0 + DESTINATION_BATCH_SIZE, len(destinations))
            destination_batch = destinations[d0:d1]
            response = iso.table_matrix(source_block, destination_batch, errors,
                                        block_number + 1, d0 // DESTINATION_BATCH_SIZE + 1)
            if response is None:
                detail = errors[-1] if errors else 'réponse OSRM absente'
                raise RuntimeError(f'Bloc sources {block_number + 1}/{block_count}, '
                                   f'destinations {d0}:{d1} en échec: {detail}')
            durations = response.get('durations')
            if (not isinstance(durations, list) or len(durations) != len(source_block) or
                    any(not isinstance(row, list) or len(row) != len(destination_batch)
                        for row in durations)):
                raise RuntimeError(f'Bloc {block_number + 1}: dimensions OSRM inattendues')
            current_source_snaps = snap_distances(
                response.get('sources'), len(source_block), 'sources')
            destination_snaps = snap_distances(
                response.get('destinations'), len(destination_batch), 'destinations')
            values = np.asarray(durations, dtype=float)
            values[np.isnan(values)] = np.inf
            values[current_source_snaps > SNAP_LIMIT_METERS, :] = np.inf
            values[:, destination_snaps > SNAP_LIMIT_METERS] = np.inf
            minutes = values / 60.0
            finite = np.isfinite(minutes)
            encoded = np.full(minutes.shape, 65535, dtype=np.uint16)
            rounded = np.floor(minutes[finite] + 0.5)
            rounded = np.minimum(rounded, 65534).astype(np.uint16)
            encoded[finite] = rounded
            result[start:end, d0:d1] = encoded

        result.flush()
        finished_seconds = time.perf_counter() - block_started
        completed.add(block_number)
        state['completed_blocks'] = sorted(completed)
        state['block_seconds'][str(block_number)] = finished_seconds
        save_progress(state)
        remaining_blocks = block_count - len(completed)
        block_times = [float(value) for value in state['block_seconds'].values()]
        average = sum(block_times) / len(block_times)
        remaining_seconds = average * remaining_blocks
        print(f'BLOC_SOURCES {block_number + 1}/{block_count} lignes={end - start} '
              f'secondes={finished_seconds:.2f} '
              f'restant_estime={remaining_seconds:.1f}s', flush=True)

    result.flush()
    del result
    os.replace(PARTIAL_PATH, OUTPUT_PATH)
    state['complete'] = True
    state['completed_blocks'] = list(range(block_count))
    save_progress(state)
    print('SAUVE', OUTPUT_PATH)
    print('PROGRESSION', PROGRESS_PATH)
    print('TAILLE_OCTETS', os.path.getsize(OUTPUT_PATH))
    print('SECONDS_TOTAL', f'{time.perf_counter() - started:.2f}')


if __name__ == '__main__':
    main()
