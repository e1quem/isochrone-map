#!/usr/bin/env python3
"""Build the all-origins min-plus matrix in bounded origin blocks."""
import argparse
import math
import os
import time

import numpy as np
from numba import njit, prange

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_V = os.path.join(ROOT, 'data', 'cache', 'matrice_inv_10km.npz')
DEFAULT_TRAIN = os.path.join(ROOT, 'data', 'cache', 'trainmat.npz')
DEFAULT_M = os.path.join(ROOT, 'data', 'cache', 'matrice_10km.npz')
DEFAULT_OUT = os.path.join(ROOT, 'data', 'cache', 'full_10km.npy')
DEFAULT_KEYS_OUT = os.path.join(ROOT, 'data', 'cache', 'full_10km_keys.npz')
BLOCK_SIZE = 500
INF_U16 = 65535


@njit(parallel=True)
def minplus_block(v_block, train, matrix, direct_block, include_direct, output):
    """Evaluate min_h(min_g(V[o,g] + train[g,h]) + M[h,c]) per origin."""
    origin_count, station_count = v_block.shape
    case_count = matrix.shape[1]
    for oi in prange(origin_count):
        best_at_h = np.full(station_count, np.inf, dtype=np.float64)
        for g in range(station_count):
            car_to_g = v_block[oi, g]
            if not math.isfinite(car_to_g):
                continue
            for h in range(station_count):
                train_time = train[g, h]
                if math.isfinite(train_time):
                    candidate = car_to_g + train_time
                    if candidate < best_at_h[h]:
                        best_at_h[h] = candidate

        best_at_c = np.full(case_count, np.inf, dtype=np.float64)
        for h in range(station_count):
            to_h = best_at_h[h]
            if not math.isfinite(to_h):
                continue
            for c in range(case_count):
                car_time = matrix[h, c]
                if math.isfinite(car_time):
                    candidate = to_h + car_time
                    if candidate < best_at_c[c]:
                        best_at_c[c] = candidate

        for c in range(case_count):
            best = best_at_c[c]
            if include_direct:
                direct = direct_block[oi, c]
                if direct < best:
                    best = direct
            if not math.isfinite(best):
                output[oi, c] = INF_U16
            else:
                rounded = int(math.floor(best + 0.5))
                if rounded >= INF_U16:
                    rounded = INF_U16 - 1
                output[oi, c] = rounded


def load_matrices(v_path, train_path, m_path):
    v_data = np.load(v_path)
    train_data = np.load(train_path)
    m_data = np.load(m_path)
    v_full = np.asarray(v_data['matrix'], dtype=np.float32)
    v_keys = np.asarray(v_data['keys'], dtype=np.int64)
    v_station_ids = [str(x) for x in v_data['station_ids']]
    train_full = np.asarray(train_data['train'], dtype=np.float32)
    train_ids = [str(x) for x in train_data['ids']]
    m_full = np.asarray(m_data['matrix'], dtype=np.float32)
    m_keys = np.asarray(m_data['keys'], dtype=np.int64)
    m_station_ids = [str(x) for x in m_data['station_ids']]

    if v_full.ndim != 2 or m_full.ndim != 2 or train_full.ndim != 2:
        raise ValueError('Les trois matrices doivent être bidimensionnelles')
    if v_keys.ndim != 2 or v_keys.shape[1] != 2 or v_full.shape[0] != len(v_keys):
        raise ValueError('Dimensions de V incohérentes avec keys')
    if m_keys.ndim != 2 or m_keys.shape[1] != 2:
        raise ValueError('Format de keys invalide dans M')
    if v_full.shape[1] != len(v_station_ids):
        raise ValueError('Dimensions de V incohérentes avec station_ids')
    if train_full.shape != (len(train_ids), len(train_ids)):
        raise ValueError('Dimensions de train incohérentes avec ids')
    if m_full.shape != (len(m_station_ids), len(m_keys)):
        raise ValueError('Dimensions de M incohérentes avec station_ids et keys')
    if not np.array_equal(v_keys, m_keys):
        raise ValueError('Les keys des matrices V et M ne sont pas identiques et ordonnées pareil')

    v_index = {sid: i for i, sid in enumerate(v_station_ids)}
    train_index = {sid: i for i, sid in enumerate(train_ids)}
    m_index = {sid: i for i, sid in enumerate(m_station_ids)}
    common_ids = [sid for sid in v_station_ids
                  if sid in train_index and sid in m_index]
    if (len(common_ids) != len(v_station_ids) or
            len(common_ids) != len(train_ids) or
            len(common_ids) != len(m_station_ids)):
        raise ValueError('Les trois matrices ne contiennent pas le même ensemble de gares')
    if (len(set(v_station_ids)) != len(v_station_ids) or
            len(set(train_ids)) != len(train_ids) or
            len(set(m_station_ids)) != len(m_station_ids)):
        raise ValueError('IDs de gares dupliqués dans une matrice')

    vi = np.asarray([v_index[sid] for sid in common_ids], dtype=np.int64)
    ti = np.asarray([train_index[sid] for sid in common_ids], dtype=np.int64)
    mi = np.asarray([m_index[sid] for sid in common_ids], dtype=np.int64)
    v_full = v_full[:, vi]
    train_full = train_full[np.ix_(ti, ti)]
    m_full = m_full[mi, :]
    v_full[np.isnan(v_full)] = np.inf
    train_full[np.isnan(train_full)] = np.inf
    m_full[np.isnan(m_full)] = np.inf

    origin_indices = np.flatnonzero(np.isfinite(v_full).any(axis=1))
    destination_indices = np.flatnonzero(np.isfinite(m_full).any(axis=0))
    return (v_full, train_full, m_full, v_keys, origin_indices,
            destination_indices)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--v', default=DEFAULT_V, help='cases x gares, NPZ')
    parser.add_argument('--train', default=DEFAULT_TRAIN, help='gares x gares, NPZ')
    parser.add_argument('--m', default=DEFAULT_M, help='gares x cases, NPZ')
    parser.add_argument('--output', default=DEFAULT_OUT)
    parser.add_argument('--keys-output', default=DEFAULT_KEYS_OUT)
    parser.add_argument('--direct-npy', default=None,
                        help='optionnel : matrice directe cases x cases en minutes; désactivée par défaut')
    args = parser.parse_args()
    for path in (args.v, args.train, args.m):
        if not os.path.isfile(path):
            parser.error(f'fichier absent: {path}')

    started = time.perf_counter()
    v, train, matrix, keys, origin_indices, destination_indices = load_matrices(
        args.v, args.train, args.m)
    origin_keys = keys[origin_indices]
    destination_keys = keys[destination_indices]
    matrix_routable = np.ascontiguousarray(matrix[:, destination_indices])
    origin_count, destination_count = len(origin_indices), len(destination_indices)
    if origin_count == 0 or destination_count == 0:
        raise ValueError('Aucune origine ou destination routable')

    direct = None
    if args.direct_npy:
        direct = np.load(args.direct_npy, mmap_mode='r')
        if direct.shape != (origin_count, destination_count):
            raise ValueError(f'Matrice directe attendue {(origin_count, destination_count)}, '
                             f'reçue {direct.shape}')
        if direct.dtype != np.uint16:
            raise ValueError(f'Matrice directe attendue en uint16, reçue {direct.dtype}')

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(args.keys_output)), exist_ok=True)
    output = np.lib.format.open_memmap(
        args.output, mode='w+', dtype=np.uint16,
        shape=(origin_count, destination_count))
    dummy_direct = np.zeros((1, 1), dtype=np.float32)

    block_count = (origin_count + BLOCK_SIZE - 1) // BLOCK_SIZE
    for block_number, start in enumerate(range(0, origin_count, BLOCK_SIZE), 1):
        end = min(start + BLOCK_SIZE, origin_count)
        source_rows = origin_indices[start:end]
        v_block = np.ascontiguousarray(v[source_rows, :])
        out_block = output[start:end, :]
        if direct is None:
            direct_block = dummy_direct
        else:
            direct_block = np.asarray(direct[start:end, :], dtype=np.float32)
            direct_block[direct_block == INF_U16] = np.inf
        block_started = time.perf_counter()
        minplus_block(v_block, train, matrix_routable, direct_block,
                      direct is not None, out_block)
        output.flush()
        print(f'BLOC {block_number}/{block_count} origines={end - start} '
              f'secondes={time.perf_counter() - block_started:.3f}', flush=True)

    np.savez_compressed(args.keys_output,
                        origin_keys=origin_keys,
                        destination_keys=destination_keys,
                        origin_indices=origin_indices,
                        destination_indices=destination_indices)
    output.flush()
    del output
    print('ORIGINES_ROUTABLES', origin_count, '/', len(keys))
    print('DESTINATIONS_ROUTABLES', destination_count, '/', len(keys))
    print('DIRECT_INCLUDED', direct is not None)
    print('OUTPUT', args.output)
    print('KEYS_OUTPUT', args.keys_output)
    print('OUTPUT_SIZE_BYTES', os.path.getsize(args.output))
    print('SECONDS_TOTAL', f'{time.perf_counter() - started:.3f}')


if __name__ == '__main__':
    main()
