#!/usr/bin/env python3
"""Build the aggregate road matrices and final France-wide dataset."""
import argparse
import csv
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
from numba import njit, prange

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))
from general import osrm

ROOT = SCRIPTS.parent
DATA_PATHS = osrm.dataset_paths()
DATASET, ACCESS = DATA_PATHS['dataset'], DATA_PATHS['access']
STOPS = ROOT / 'data' / 'Export_OpenData_SNCF_GTFS_NewTripId' / 'stops.txt'

LAT_REF = 48.584972694523586
FRANCE = (41.3, 51.1, -5.2, 9.6)
STATION_BATCH = 300
CELL_BATCH = 500
REVERSE_BATCH = 250
SOURCE_BLOCK = 50
INF16 = 65535
COUNT_MAX_MINUTES = 800
MODE_EQUIVALENT_MINUTES = 5


def load_inputs(step):
    lat_step = step / 111.195
    lon_step = step / (
        111.195 * math.cos(math.radians(LAT_REF)))
    stations = []
    with STOPS.open(encoding='utf-8-sig', newline='') as source:
        for row in csv.DictReader(source):
            if row.get('location_type') == '1':
                stations.append((
                    row['stop_id'], float(row['stop_lat']), float(row['stop_lon'])))

    lat_min, lat_max, lon_min, lon_max = FRANCE
    i0, i1 = math.ceil(lat_min / lat_step), math.floor(lat_max / lat_step)
    j0, j1 = math.ceil(lon_min / lon_step), math.floor(lon_max / lon_step)
    cells = [
        ((i, j), i * lat_step, j * lon_step)
        for i in range(i0, i1 + 1)
        for j in range(j0, j1 + 1)
    ]
    sources = [
        {'name': f'{i},{j}', 'lat': lat, 'lon': lon, 'minutes': 0.0}
        for (i, j), lat, lon in cells
    ]
    keys = np.asarray([cell[0] for cell in cells], dtype=np.int64)
    return stations, sources, cells, keys


def table_for(sources, destinations, label):
    errors = []
    payload = osrm.table_matrix(sources, destinations, errors, label)
    if payload is None:
        detail = errors[-1] if errors else 'réponse OSRM absente'
        raise RuntimeError(f'{label}: {detail}')
    durations = payload.get('durations')
    source_points = payload.get('sources')
    destination_points = payload.get('destinations')
    if (not isinstance(durations, list) or len(durations) != len(sources) or
            any(not isinstance(row, list) or len(row) != len(destinations)
                for row in durations) or
            not isinstance(source_points, list) or len(source_points) != len(sources) or
            not isinstance(destination_points, list) or
            len(destination_points) != len(destinations)):
        raise RuntimeError(f'{label}: réponse OSRM incomplète')
    return np.asarray(durations, dtype=float), source_points, destination_points


def road_minutes(sources, destinations, label):
    durations, source_points, destination_points = table_for(
        sources, destinations, label)
    durations[np.isnan(durations)] = np.inf
    durations[osrm.waypoint_snaps(source_points) > 5000, :] = np.inf
    durations[:, osrm.waypoint_snaps(destination_points) > 5000] = np.inf
    return durations / 60


def fill_road_matrix(matrix, sources, destinations, row_batch, column_batch,
                     label):
    for row_start in range(0, len(sources), row_batch):
        row_end = min(row_start + row_batch, len(sources))
        for column_start in range(0, len(destinations), column_batch):
            column_end = min(
                column_start + column_batch, len(destinations))
            matrix[row_start:row_end, column_start:column_end] = road_minutes(
                sources[row_start:row_end],
                destinations[column_start:column_end],
                f'{label}-{row_start // row_batch + 1}-'
                f'{column_start // column_batch + 1}',
            )
        print(f'{label} {row_end}/{len(sources)}', flush=True)


def command_roads(args):
    if args.output.exists() and not args.force:
        raise FileExistsError(f'Dataset déjà présent: {args.output}')
    stations, sources, cells, keys = load_inputs(args.pas)
    station_ids = np.asarray([station[0] for station in stations])
    station_points = list(stations)
    print('STATIONS', len(stations), 'CASES', len(cells), flush=True)

    started = time.perf_counter()
    to_cells = np.full(
        (len(stations), len(cells)), np.inf, dtype=np.float32)
    station_sources = [
        {'name': station_id, 'lat': lat, 'lon': lon, 'minutes': 0.0}
        for station_id, lat, lon in stations
    ]
    fill_road_matrix(
        to_cells, station_sources, cells, STATION_BATCH, CELL_BATCH,
        'GARE_CASES')
    to_stations = np.full(
        (len(cells), len(stations)), np.inf, dtype=np.float32)
    fill_road_matrix(
        to_stations, sources, station_points, REVERSE_BATCH, len(stations),
        'CASES_GARES')

    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(f'{args.output}.tmp.npz')
    np.savez_compressed(
        temporary,
        M=to_cells,
        V=to_stations,
        keys=keys,
        station_ids=station_ids,
    )
    os.replace(temporary, args.output)
    print('OUTPUT', args.output)
    print('SECONDS_TOTAL', f'{time.perf_counter() - started:.1f}')


def load_access(path):
    with np.load(path) as data:
        return {
            'M': data['M'],
            'V': data['V'],
            'keys': data['keys'],
            'station_ids': [str(value) for value in data['station_ids']],
        }


def routable_cells(access):
    origins = np.flatnonzero(np.isfinite(access['V']).any(axis=1))
    destinations = np.flatnonzero(np.isfinite(access['M']).any(axis=0))
    return origins, destinations


def fingerprint(*arrays):
    digest = hashlib.sha256()
    for array in arrays:
        contiguous = np.ascontiguousarray(array)
        digest.update(str(contiguous.shape).encode('ascii'))
        digest.update(contiguous.dtype.str.encode('ascii'))
        digest.update(contiguous.tobytes())
    return digest.hexdigest()


def command_direct(args):
    work = args.access.parent / '.work'
    work.mkdir(parents=True, exist_ok=True)
    direct_path = work / 'direct.npy'
    partial_path = work / 'direct.partial.npy'
    progress_path = work / 'direct.progress'
    if direct_path.exists():
        raise FileExistsError(f'Matrice directe déjà présente: {direct_path}')
    access = load_access(args.access)
    origins, destinations = routable_cells(access)
    origin_keys = access['keys'][origins]
    destination_keys = access['keys'][destinations]
    shape = (len(origin_keys), len(destination_keys))
    signature = fingerprint(
        origin_keys, destination_keys, origins, destinations,
        np.asarray([args.pas, SOURCE_BLOCK, CELL_BATCH], dtype=np.float64),
    )
    block_count = (len(origin_keys) + SOURCE_BLOCK - 1) // SOURCE_BLOCK

    if progress_path.exists():
        state = json.loads(progress_path.read_text(encoding='utf-8'))
        if state.get('signature') != signature or state.get('shape') != list(shape):
            raise ValueError('Progression incompatible avec le dataset')
        if not partial_path.exists():
            raise FileNotFoundError(
                f'Progression présente mais matrice partielle absente: {partial_path}')
    else:
        state = {
            'signature': signature,
            'shape': list(shape),
            'completed_blocks': [],
            'block_seconds': {},
        }
    if partial_path.exists():
        result = np.lib.format.open_memmap(partial_path, mode='r+')
    else:
        result = np.lib.format.open_memmap(
            partial_path, mode='w+', dtype=np.uint16, shape=shape)
        result[:] = INF16
        result.flush()
        progress_path.write_text(
            json.dumps(state, separators=(',', ':')) + '\n', encoding='utf-8')

    completed = set(state['completed_blocks'])
    lat_step = args.pas / 111.195
    lon_step = args.pas / (
        111.195 * math.cos(math.radians(LAT_REF)))
    sources = [
        {
            'name': f'{int(i)},{int(j)}',
            'lat': int(i) * lat_step,
            'lon': int(j) * lon_step,
            'minutes': 0.0,
        }
        for i, j in origin_keys
    ]
    destinations = [
        ((int(i), int(j)), int(i) * lat_step, int(j) * lon_step)
        for i, j in destination_keys
    ]

    started = time.perf_counter()
    for block_number in range(block_count):
        if block_number in completed:
            continue
        start = block_number * SOURCE_BLOCK
        end = min(start + SOURCE_BLOCK, len(sources))
        block_sources = sources[start:end]
        block_started = time.perf_counter()
        for destination_start in range(0, len(destinations), CELL_BATCH):
            destination_end = min(
                destination_start + CELL_BATCH, len(destinations))
            destination_batch = destinations[
                destination_start:destination_end]
            minutes = road_minutes(
                block_sources, destination_batch,
                f'direct-{block_number + 1}-'
                f'{destination_start // CELL_BATCH + 1}',
            )
            finite = np.isfinite(minutes)
            encoded = np.full(minutes.shape, INF16, dtype=np.uint16)
            encoded[finite] = np.minimum(
                np.floor(minutes[finite] + 0.5), INF16 - 1).astype(np.uint16)
            result[start:end, destination_start:destination_end] = encoded
        result.flush()
        completed.add(block_number)
        state['completed_blocks'] = sorted(completed)
        state['block_seconds'][str(block_number)] = (
            time.perf_counter() - block_started)
        temporary = Path(f'{progress_path}.tmp')
        temporary.write_text(
            json.dumps(state, separators=(',', ':')) + '\n', encoding='utf-8')
        os.replace(temporary, progress_path)
        print(
            f'DIRECT {block_number + 1}/{block_count} '
            f'{time.perf_counter() - started:.1f}s',
            flush=True,
        )

    del result
    os.replace(partial_path, direct_path)
    print('OUTPUT', direct_path)
    print('SECONDS_TOTAL', f'{time.perf_counter() - started:.1f}')


@njit(parallel=True)
def minplus_block(to_stations, transit, to_cells, direct, output, modes):
    origin_count, station_count = to_stations.shape
    destination_count = to_cells.shape[1]
    for origin_index in prange(origin_count):
        car_at_station = np.full(station_count, np.inf, dtype=np.float64)
        train_at_station = np.full(station_count, np.inf, dtype=np.float64)
        for start_station in range(station_count):
            car_minutes = to_stations[origin_index, start_station]
            if not math.isfinite(car_minutes):
                continue
            for end_station in range(station_count):
                train_minutes = transit[start_station, end_station]
                if math.isfinite(train_minutes):
                    candidate = car_minutes + train_minutes
                    if train_minutes > 0:
                        if candidate < train_at_station[end_station]:
                            train_at_station[end_station] = candidate
                    elif candidate < car_at_station[end_station]:
                        car_at_station[end_station] = candidate
        car_at_destination = np.full(
            destination_count, np.inf, dtype=np.float64)
        train_at_destination = np.full(
            destination_count, np.inf, dtype=np.float64)
        for end_station in range(station_count):
            car_station_minutes = car_at_station[end_station]
            train_station_minutes = train_at_station[end_station]
            for destination in range(destination_count):
                car_minutes = to_cells[end_station, destination]
                if math.isfinite(car_minutes):
                    if math.isfinite(car_station_minutes):
                        candidate = car_station_minutes + car_minutes
                        if candidate < car_at_destination[destination]:
                            car_at_destination[destination] = candidate
                    if math.isfinite(train_station_minutes):
                        candidate = train_station_minutes + car_minutes
                        if candidate < train_at_destination[destination]:
                            train_at_destination[destination] = candidate
        for destination in range(destination_count):
            car_minutes = min(
                direct[origin_index, destination],
                car_at_destination[destination])
            train_minutes = train_at_destination[destination]
            if not math.isfinite(car_minutes) and not math.isfinite(train_minutes):
                output[origin_index, destination] = INF16
                modes[origin_index, destination] = 0
                continue
            if math.isfinite(car_minutes):
                car_minutes = min(
                    int(math.floor(car_minutes + 0.5)), INF16 - 1)
            else:
                car_minutes = math.inf
            if math.isfinite(train_minutes):
                train_minutes = min(
                    int(math.floor(train_minutes + 0.5)), INF16 - 1)
            else:
                train_minutes = math.inf
            output[origin_index, destination] = min(
                car_minutes, train_minutes)
            if (
                    math.isfinite(car_minutes)
                    and math.isfinite(train_minutes)
                    and abs(car_minutes - train_minutes)
                    < MODE_EQUIVALENT_MINUTES):
                modes[origin_index, destination] = 2
            elif train_minutes <= car_minutes:
                modes[origin_index, destination] = 1
            else:
                modes[origin_index, destination] = 0


def count_destinations(matrix, destination_keys, step):
    lat_step = step / 111.195
    lon_step = step / (
        111.195 * math.cos(math.radians(LAT_REF)))
    corse = (
        (destination_keys[:, 0] * lat_step < 43.1)
        & (destination_keys[:, 1] * lon_step > 8.4)
    )
    destination_indices = np.flatnonzero(~corse)
    count = np.zeros(
        (matrix.shape[0], COUNT_MAX_MINUTES + 1), dtype=np.uint16)
    for start in range(0, matrix.shape[0], CELL_BATCH):
        end = min(start + CELL_BATCH, matrix.shape[0])
        block = np.asarray(
            matrix[start:end][:, destination_indices], dtype=np.int32)
        block = np.minimum(block, COUNT_MAX_MINUTES + 1)
        flat = (
            np.arange(end - start)[:, None] * (COUNT_MAX_MINUTES + 2)
            + block
        ).ravel()
        histogram = np.bincount(
            flat, minlength=(end - start) * (COUNT_MAX_MINUTES + 2)
        ).reshape(end - start, COUNT_MAX_MINUTES + 2)
        count[start:end] = np.cumsum(
            histogram[:, :COUNT_MAX_MINUTES + 1], axis=1)
    return count


def command_full(args):
    access = load_access(args.access)
    dataset = args.access.parent
    transit_path = args.transit or dataset / 'transit.npz'
    direct_path = args.direct or dataset / '.work' / 'direct.npy'
    output_path = args.output or dataset / 'full.npy'
    modes_path = args.modes or dataset / 'full_modes.npy'
    index_path = args.index or dataset / 'index.npz'
    for path in (output_path, modes_path):
        if path.exists() and not args.force:
            raise FileExistsError(f'Matrice finale déjà présente: {path}')
    with np.load(transit_path) as transit:
        train_ids = [str(value) for value in transit['ids']]
        transit_matrix = np.asarray(transit['train'], dtype=np.float32)
    if train_ids != access['station_ids']:
        raise ValueError('Les gares de transit.npz et access.npz diffèrent')
    origins, destinations = routable_cells(access)
    origin_keys = access['keys'][origins]
    destination_keys = access['keys'][destinations]
    to_stations = np.ascontiguousarray(access['V'][origins])
    to_cells = np.ascontiguousarray(access['M'][:, destinations])
    if direct_path.suffix == '.npz':
        with np.load(direct_path) as archive:
            direct = archive['direct.npy'] if 'direct.npy' in archive else archive['direct']
    else:
        direct = np.load(direct_path, mmap_mode='r')
    expected = (len(origins), len(destinations))
    if direct.shape != expected or direct.dtype != np.uint16:
        raise ValueError(f'Matrice directe attendue {expected} en uint16')

    output_path.parent.mkdir(parents=True, exist_ok=True)
    modes_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(f'{output_path}.tmp.npy')
    output = np.lib.format.open_memmap(
        temporary, mode='w+', dtype=np.uint16, shape=expected)
    modes_temporary = Path(f'{modes_path}.tmp.npy')
    modes = np.lib.format.open_memmap(
        modes_temporary, mode='w+', dtype=np.uint8, shape=expected)
    block_size = 500
    started = time.perf_counter()
    for start in range(0, len(origins), block_size):
        end = min(start + block_size, len(origins))
        direct_block = np.asarray(direct[start:end], dtype=np.float32)
        direct_block[direct_block == INF16] = np.inf
        minplus_block(
            to_stations[start:end],
            transit_matrix,
            to_cells,
            direct_block,
            output[start:end],
            modes[start:end],
        )
        output.flush()
        modes.flush()
        print(
            f'FULL {end}/{len(origins)} '
            f'{time.perf_counter() - started:.1f}s',
            flush=True,
        )

    count = count_destinations(output, destination_keys, args.pas)
    index_temporary = Path(f'{index_path}.tmp.npz')
    np.savez_compressed(
        index_temporary,
        origin_keys=origin_keys,
        destination_keys=destination_keys,
        origin_indices=origins,
        destination_indices=destinations,
        count=count,
    )
    output.flush()
    modes.flush()
    del output
    del modes
    os.replace(temporary, output_path)
    os.replace(modes_temporary, modes_path)
    os.replace(index_temporary, index_path)
    print('OUTPUT', output_path)
    print('MODES', modes_path)
    print('INDEX', index_path)
    print('SECONDS_TOTAL', f'{time.perf_counter() - started:.1f}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)

    roads = commands.add_parser(
        'roads', help='calculer les matrices gare-cellule et cellule-gare')
    roads.add_argument('--pas', type=float, default=5.0)
    roads.add_argument('--output', type=Path, default=ACCESS)
    roads.add_argument('--force', action='store_true')
    roads.set_defaults(function=command_roads)

    direct = commands.add_parser(
        'direct', help='calculer les trajets automobiles directs')
    direct.add_argument('--pas', type=float, default=5.0)
    direct.add_argument('--access', type=Path, default=ACCESS)
    direct.set_defaults(function=command_direct)

    full = commands.add_parser(
        'full', help='combiner train, accès routier et trajets directs')
    full.add_argument('--pas', type=float, default=5.0)
    full.add_argument('--access', type=Path, default=ACCESS)
    full.add_argument('--transit', type=Path)
    full.add_argument('--direct', type=Path)
    full.add_argument('--output', type=Path)
    full.add_argument('--modes', type=Path)
    full.add_argument('--index', type=Path)
    full.add_argument('--force', action='store_true')
    full.set_defaults(function=command_full)

    args = parser.parse_args()
    if not math.isfinite(args.pas) or args.pas <= 0:
        parser.error('--pas doit être un nombre fini strictement positif')
    args.function(args)


if __name__ == '__main__':
    main()
