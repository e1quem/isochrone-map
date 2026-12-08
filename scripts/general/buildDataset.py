from numba import njit, prange
from pathlib import Path
import numpy as np
import argparse
import hashlib
import json
import time
import math
import csv
import sys
import os

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

from general import console, osrm
from general.trainTransit import BOARDING_BUFFER_MINUTES

ROOT = SCRIPTS.parent
STOPS = ROOT / 'data' / 'Export_OpenData_SNCF_GTFS_NewTripId' / 'stops.txt'

STATION_BATCH, CELL_BATCH, REVERSE_BATCH = 300, 500, 250
SOURCE_BLOCK, INF16, COUNT_MAX_MINUTES = 50, 65535, 800
MODE_EQUIVALENT_MINUTES = 5


# ### UTILS ###
def points(keys, step_m):
    """Convertit des clés de cellules en points OSRM (centres en degrés)"""
    return [
        {'name': f'{int(i)},{int(j)}', 'lat': lat, 'lon': lon}
        for i, j in keys
        for lat, lon in [osrm.cell_center(int(i), int(j), step_m)]
    ]


def load_access(path):
    """Charge access.npz en convertissant les IDs de gares en str"""
    with np.load(path) as data:
        return {
            'M': data['M'],
            'V': data['V'],
            'keys': data['keys'],
            'station_ids': [str(value) for value in data['station_ids']]}


def routable_cells(access):
    """Retourne les indices des cellules ayant au moins un accès routier."""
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


# ### CORE ###
def load_inputs(step):
    """Charge les gares GTFS et les centres de cellules pour un pas en km.

    Retourne aussi la liste `cells` et les clés numpy utilisées dans access.npz.
    """
    stations = []
    with STOPS.open(encoding='utf-8-sig', newline='') as source:
        for row in csv.DictReader(source):
            if row.get('location_type') == '1':
                stations.append((
                    row['stop_id'], float(row['stop_lat']), float(row['stop_lon'])))

    step_m = round(step * 1000)
    cells = osrm.cells(step_m)
    sources = [
        {'name': f'{i},{j}', 'lat': lat, 'lon': lon}
        for (i, j), lat, lon in cells]

    keys = np.asarray([cell[0] for cell in cells], dtype=np.int64)
    return stations, sources, cells, keys


def road_minutes(sources, destinations, label):
    """Retourne les durées routières en min, avec inf pour les cas invalides.

    Un point snappé à plus de 5 km est inaccessible.
    """
    errors = []
    payload = osrm.table_matrix(sources, destinations, errors, label)
    if payload is None:
        raise RuntimeError(f'{label}: {errors[-1]}')
    durations = np.asarray(payload['durations'], dtype=float)
    durations[np.isnan(durations)] = np.inf
    durations[osrm.waypoint_snaps(payload['sources']) > 5000, :] = np.inf # en mètres
    durations[:, osrm.waypoint_snaps(payload['destinations']) > 5000] = np.inf
    return durations / 60


def fill_road_matrix(matrix, sources, destinations, row_batch, column_batch, label, progress):
    """Remplit une matrice par blocs et avance la barre après chaque bloc."""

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
            progress.update()
        if console.DEBUG:
            print(f'{label} {row_end}/{len(sources)}', flush=True)


def command_roads(args):
    """Produit access.npz avec les accès gare-cellule et cellule-gare.

    M est gare x cellule, V cellule x gare, durées en minutes. inf pour les accès absents.
    """
    output = osrm.dataset_paths(args.pas)['access']
    stations, sources, cells, keys = load_inputs(args.pas)
    station_ids = np.asarray([station[0] for station in stations])
    station_points = list(stations)
    if console.DEBUG:
        print('STATIONS', len(stations), 'CASES', len(cells), flush=True)

    started = time.perf_counter()
    to_cells = np.full(
        (len(stations), len(cells)), np.inf, dtype=np.float32)
    station_sources = [
        {'name': station_id, 'lat': lat, 'lon': lon}
        for station_id, lat, lon in stations]

    table_count = (math.ceil(len(station_sources) / STATION_BATCH) * math.ceil(len(cells) / CELL_BATCH) + math.ceil(len(sources) / REVERSE_BATCH) * math.ceil(len(station_points) / len(stations)))
    stage_label = os.environ.get('ISOCHRONE_STAGE_LABEL', 'roads')
    progress = console.progress(total=table_count, desc=stage_label, unit='table')

    try:
        fill_road_matrix(
            to_cells, station_sources, cells, STATION_BATCH, CELL_BATCH,
            'GARE_CASES', progress)
        to_stations = np.full(
            (len(cells), len(stations)), np.inf, dtype=np.float32)
        fill_road_matrix(
            to_stations, sources, station_points, REVERSE_BATCH, len(stations),
            'CASES_GARES', progress)
    finally:
        progress.close()

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(f'{output}.tmp.npz')
    np.savez_compressed(temporary, M=to_cells, V=to_stations, keys=keys, station_ids=station_ids)
    os.replace(temporary, output)
    if console.DEBUG:
        print('OUTPUT', output)
        print('SECONDS_TOTAL', f'{time.perf_counter() - started:.1f}')


def command_direct(args):
    """Calcule les trajets voiture directs par blocs de sources.
    Durées arrondies en minutes, 65535 pour inaccessible
    """
    paths = osrm.dataset_paths(args.pas)
    work = paths['work']
    work.mkdir(parents=True, exist_ok=True)
    direct_path = work / 'direct.npy'
    partial_path = work / 'direct.partial.npy'
    progress_path = work / 'direct.progress'
    if direct_path.exists():
        raise FileExistsError(f'Matrice directe déjà présente: {direct_path}')
    access = load_access(paths['access'])
    origins, destinations = routable_cells(access)
    if not np.array_equal(origins, destinations):
        raise ValueError('Les cellules d’origine et de destination diffèrent')
    origin_keys = access['keys'][origins]
    destination_keys = origin_keys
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
            'block_seconds': {}}

    if partial_path.exists():
        # Reprise sur le même memmap; une progression absente repart de zéro.
        result = np.lib.format.open_memmap(partial_path, mode='r+')
    else:
        result = np.lib.format.open_memmap(
            partial_path, mode='w+', dtype=np.uint16, shape=shape)
        result[:] = INF16
        result.flush()
        progress_path.write_text(
            json.dumps(state, separators=(',', ':')) + '\n', encoding='utf-8')

    completed = set(state['completed_blocks'])
    step_m = round(args.pas * 1000)
    sources = points(origin_keys, step_m)
    destinations = [
        ((int(i), int(j)), lat, lon)
        for i, j in destination_keys
        for lat, lon in [osrm.cell_center(int(i), int(j), step_m)]
    ]

    started = time.perf_counter()
    stage_label = os.environ.get('ISOCHRONE_STAGE_LABEL', 'direct')
    progress = console.progress(total=block_count, desc=stage_label, unit='bloc')
    progress.update(len(completed))
    try:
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
                # Arrondi demi-supérieur avant conversion en minutes entières.
                encoded[finite] = np.minimum(
                    np.floor(minutes[finite] + 0.5), INF16 - 1).astype(np.uint16)
                result[start:end, destination_start:destination_end] = encoded
            result.flush()
            completed.add(block_number)
            state['completed_blocks'] = sorted(completed)
            state['block_seconds'][str(block_number)] = (
                time.perf_counter() - block_started)
            # Le JSON de progression est remplacé atomiquement après le flush.
            temporary = Path(f'{progress_path}.tmp')
            temporary.write_text(
                json.dumps(state, separators=(',', ':')) + '\n', encoding='utf-8')
            os.replace(temporary, progress_path)
            progress.update()
            if console.DEBUG:
                print(
                    f'DIRECT {block_number + 1}/{block_count} '
                    f'{time.perf_counter() - started:.1f}s',
                    flush=True,
                )
    finally:
        progress.close()

    del result
    os.replace(partial_path, direct_path)
    if console.DEBUG:
        print('OUTPUT', direct_path)
        print('SECONDS_TOTAL', f'{time.perf_counter() - started:.1f}')


@njit(inline='always')
def _accumulate_station(
        car_minutes, train_minutes, car_at_station, train_at_station,
        end_station):
    if train_minutes > 0:
        candidate = car_minutes + train_minutes + BOARDING_BUFFER_MINUTES
        train_at_station[end_station] = min(
            train_at_station[end_station], candidate)
    else:
        candidate = car_minutes + train_minutes
        car_at_station[end_station] = min(
            car_at_station[end_station], candidate)


@njit(inline='always')
def _accumulate_destination(
        car_minutes, car_station_minutes, train_station_minutes,
        car_at_destination, train_at_destination, destination):
    if not math.isfinite(car_minutes):
        return
    if math.isfinite(car_station_minutes):
        car_at_destination[destination] = min(
            car_at_destination[destination],
            car_station_minutes + car_minutes)
    if math.isfinite(train_station_minutes):
        train_at_destination[destination] = min(
            train_at_destination[destination],
            train_station_minutes + car_minutes)


@njit(parallel=True)
def minplus_block(to_stations, transit, to_cells, direct, output, modes):
    """Combine accès voiture, train et trajets directs pour chaque origine.

    `modes` est 0 pour voiture, 1 pour train et 2 quand l'écart voiture/train
    est strictement inférieur à 5 min.
    """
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
                if not math.isfinite(train_minutes):
                    continue
                _accumulate_station(
                    car_minutes, train_minutes, car_at_station,
                    train_at_station, end_station)
        car_at_destination = np.full(
            destination_count, np.inf, dtype=np.float64)
        train_at_destination = np.full(
            destination_count, np.inf, dtype=np.float64)
        for end_station in range(station_count):
            car_station_minutes = car_at_station[end_station]
            train_station_minutes = train_at_station[end_station]
            for destination in range(destination_count):
                car_minutes = to_cells[end_station, destination]
                _accumulate_destination(
                    car_minutes, car_station_minutes, train_station_minutes,
                    car_at_destination, train_at_destination, destination)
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
                    math.floor(car_minutes + 0.5), INF16 - 1)
            else:
                car_minutes = math.inf
            if math.isfinite(train_minutes):
                train_minutes = min(
                    math.floor(train_minutes + 0.5), INF16 - 1)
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


def count_destinations(matrix):
    """Compte par origine les destinations sous chaque seuil 0..800 min."""
    count = np.zeros(
        (matrix.shape[0], COUNT_MAX_MINUTES + 1), dtype=np.uint16)
    for start in range(0, matrix.shape[0], CELL_BATCH):
        end = min(start + CELL_BATCH, matrix.shape[0])
        block = np.asarray(
            matrix[start:end], dtype=np.int32)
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
    """Produit full.npy, full_modes.npy et index.npz.

    Les matrices finales sont écrites en temporaires puis promues ensemble après
    calcul complet des blocs et du compteur cumulé.
    """
    paths = osrm.dataset_paths(args.pas)
    access = load_access(paths['access'])
    transit_path = paths['transit']
    direct_path = paths['work'] / 'direct.npy'
    output_path = paths['full']
    modes_path = paths['modes']
    index_path = paths['index']
    with np.load(transit_path) as transit:
        train_ids = [str(value) for value in transit['ids']]
        transit_matrix = np.asarray(transit['train'], dtype=np.float32)
    if train_ids != access['station_ids']:
        raise ValueError('Les gares de transit.npz et access.npz diffèrent')
    origins, destinations = routable_cells(access)
    origin_keys = access['keys'][origins]
    to_stations = np.ascontiguousarray(access['V'][origins])
    to_cells = np.ascontiguousarray(access['M'][:, destinations])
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
    started = time.perf_counter()
    stage_label = os.environ.get('ISOCHRONE_STAGE_LABEL', 'full')
    progress = console.progress(
        total=math.ceil(len(origins) / CELL_BATCH), desc=stage_label, unit='bloc')
    try:
        for start in range(0, len(origins), CELL_BATCH):
            end = min(start + CELL_BATCH, len(origins))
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
            progress.update()
            if console.DEBUG:
                print(
                    f'FULL {end}/{len(origins)} '
                    f'{time.perf_counter() - started:.1f}s',
                    flush=True,
                )
    finally:
        progress.close()

    count = count_destinations(output)
    index_temporary = Path(f'{index_path}.tmp.npz')
    np.savez_compressed(
        index_temporary,
        keys=origin_keys,
        indices=origins,
        count=count,
    )
    output.flush()
    modes.flush()
    del output
    del modes
    os.replace(temporary, output_path)
    os.replace(modes_temporary, modes_path)
    os.replace(index_temporary, index_path)
    if console.DEBUG:
        print('OUTPUT', output_path)
        print('MODES', modes_path)
        print('INDEX', index_path)
        print('SECONDS_TOTAL', f'{time.perf_counter() - started:.1f}')


def main():
    """Point d'entrée CLI pour les étapes roads, direct et full."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)

    roads = commands.add_parser(
        'roads', help='calculer les matrices gare-cellule et cellule-gare')
    roads.add_argument('--pas', type=float, required=True)
    roads.set_defaults(function=command_roads)

    direct = commands.add_parser(
        'direct', help='calculer les trajets automobiles directs')
    direct.add_argument('--pas', type=float, required=True)
    direct.set_defaults(function=command_direct)

    full = commands.add_parser(
        'full', help='combiner train, accès routier et trajets directs')
    full.add_argument('--pas', type=float, required=True)
    full.set_defaults(function=command_full)

    args = parser.parse_args()
    if not math.isfinite(args.pas) or args.pas <= 0:
        parser.error('--pas doit être un nombre fini strictement positif')
    args.function(args)


if __name__ == '__main__':
    main()
