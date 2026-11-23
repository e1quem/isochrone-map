from concurrent.futures import (ThreadPoolExecutor, as_completed)
from html import escape
import numpy as np
import argparse
import base64
import time
import json
import math
import heapq
import csv
import sys
import os

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)

from general.trainTransit import GTFS, budget_tag, read_csv
from individual.stations import MAX_CAR_KMH
from general import console, osrm


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMP_DIR = os.path.join(ROOT, 'data', 'temp')
BUDGET_MINUTES, GRID_SPACING_KM, GRID_LAT_STEP, GRID_LON_STEP, COARSE_SPACING_KM, CAR_ACCESS = None, None, None, None, None, None
ACCESS_KEYS, STATION_ACCESS_ROWS, STOP_TO_STATION = None, {}, {}
CAR_URL = os.environ.get('OSRM_CAR_URL', osrm.URL)
FOOT_URL = os.environ.get('OSRM_FOOT_URL', 'http://127.0.0.1:5011')
MODE_SPEED_KMH = {'voiture': MAX_CAR_KMH, 'pied': 6}
MODE_BITS = {'voiture': 1, 'pied': 2}
MODE_CODES = {1: 0, 2: 1, 5: 2, 6: 3, 7: 4, 3: 5} # Code pour les différentes combinaisons multimodales possibles
MODE_LABELS = ('Voiture', 'Piéton', 'Voiture & Train', 'Piéton & Train', 'Piéton & Voiture & Train', 'Voiture & Piéton (estimation)')
MODE_TIE_MASKS = (2, 6, 7, 3, 5, 1)
MODE_RANK_BY_MASK = np.full(256, 255, dtype=np.uint8)
MODE_RANK_BY_CODE = np.full(len(MODE_LABELS), 255, dtype=np.uint8)
ACCESS_SPACING_KM = 5.0
ACCESS_LAT_STEP, ACCESS_LON_STEP = osrm.grid_steps(ACCESS_SPACING_KM)
for _rank, _mask in enumerate(MODE_TIE_MASKS):
    MODE_RANK_BY_MASK[_mask] = _rank
    MODE_RANK_BY_CODE[MODE_CODES[_mask]] = _rank


def paths(name, budget, step):
    suffix = f'{budget_tag(budget)}_{step:g}km'
    train_path = os.path.join(
        TEMP_DIR, f'resultat_voiture_transports_{name}_{budget_tag(budget)}_20270111-20270117.csv')
    station_path = os.path.join(
        TEMP_DIR, f'stations{name}_{budget_tag(budget)}.csv')

    return {
        'input': train_path,
        'input_metadata': train_path + '.meta.json',
        'stations': station_path,
        'stations_metadata': station_path + '.meta.json',
        'csv': os.path.join(TEMP_DIR, f'grille_resultat_{name}_{suffix}.csv'),
        'html': os.path.join(ROOT, 'scripts/output', f'MAP_{name}_{suffix}.html'),
        'checkpoint': os.path.join(TEMP_DIR, f'checkpoint_{name}_{suffix}.json'),
    }


def read_sources(input_path, name, lat, lon):
    grouped = {}

    with open(input_path, encoding='utf-8-sig', newline='') as source_file:
        for row in csv.DictReader(source_file):
            try:
                row_lat = float(row['stop_lat'])
                row_lon = float(row['stop_lon'])
                seconds = float(row['seconds_totales'])
            except (KeyError, TypeError, ValueError): continue

            stop_id = row.get('stop_id', '')
            stop_name = row.get('stop_name', '')
            access_mode = row.get('access_mode', '')

            if not access_mode: raise ValueError('access_mode absent du CSV trains')

            if access_mode not in MODE_BITS: raise ValueError(f'access_mode inconnu: {access_mode!r}')

            station_id = STOP_TO_STATION.get(stop_id, stop_id)

            if station_id not in grouped or seconds < grouped[station_id]['seconds']:
                grouped[station_id] = {
                    'stop_id': station_id, 'name': stop_name,
                    'lat': row_lat, 'lon': row_lon,
                    'seconds': seconds, 'access_mode': access_mode,}
    return [{'stop_id': None, 'name': name, 'lat': lat, 'lon': lon,'seconds': 0.0, 'is_origin': True,},*grouped.values()]


def validate_train_input(output_paths, name, lat, lon, budget):
    input_path = output_paths['input']
    metadata_path = output_paths['input_metadata']
    if not os.path.isfile(input_path):
        raise FileNotFoundError(f'CSV trains absent: {input_path}')
    if not os.path.isfile(metadata_path):
        raise ValueError(f'Métadonnées absentes: {metadata_path}')
    with open(metadata_path, encoding='utf-8') as metadata_file:
        metadata = json.load(metadata_file)
    recorded_budget = metadata.get('budget_minutes')
    if recorded_budget != budget:
        raise ValueError(
            f'Budget du CSV trains incompatible: {recorded_budget} min dans les métadonnées, '
            f'{budget} min demandé. Fichier: {input_path}')
    if metadata.get('trains_csv') != os.path.basename(input_path):
        raise ValueError(f'Les métadonnées ne correspondent pas au CSV trains: {input_path}')
    recorded_origin = metadata.get('origin', {})
    if (recorded_origin.get('name') != name or
            recorded_origin.get('lat') != lat or recorded_origin.get('lon') != lon):
        raise ValueError(f'L’origine du CSV trains ne correspond pas à celle demandée: {input_path}')


def remaining_seconds(source):
    return BUDGET_MINUTES * 60 - source['seconds']


def iter_circle_points(source, lat_step, lon_step, speed_kmh):
    remaining = remaining_seconds(source)

    if remaining <= 0:
        return

    radius = remaining * speed_kmh / 3600.0
    dlat = radius / osrm.KM_PER_DEGREE
    dlon = radius / (osrm.KM_PER_DEGREE * max(0.01, math.cos(math.radians(source['lat']))))
    i0 = math.ceil((source['lat'] - dlat) / lat_step)
    i1 = math.floor((source['lat'] + dlat) / lat_step)
    j0 = math.ceil((source['lon'] - dlon) / lon_step)
    j1 = math.floor((source['lon'] + dlon) / lon_step)
    ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing='ij')
    p1 = math.radians(source['lat'])
    p2 = np.radians(ii * lat_step)
    dp = p2 - p1
    dl = np.radians(jj * lon_step - source['lon'])
    a = np.sin(dp / 2) ** 2 + math.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    mask = (2 * osrm.EARTH_RADIUS_KM * np.arcsin(np.minimum(1.0, np.sqrt(a))) < radius) \
        & (ii * lat_step >= osrm.FRANCE[0]) & (ii * lat_step <= osrm.FRANCE[1]) \
        & (jj * lon_step >= osrm.FRANCE[2]) & (jj * lon_step <= osrm.FRANCE[3])

    for i, j in zip(ii[mask].tolist(), jj[mask].tolist()):
        yield (i, j), i * lat_step, j * lon_step


def source_key(source):
    return (
        f'{source["name"]}|{source["lat"]:.7f}|{source["lon"]:.7f}|'
        f'{source["seconds"]:.6f}|{source.get("access_mode", "")}')


def source_path_mask(source):
    return 0 if source.get('is_origin') else 4 | MODE_BITS.get(source.get('access_mode'), 0)


def with_halo(keys):
    return {(i + di, j + dj)
        for i, j in keys
        for di in (-1, 0, 1)
        for dj in (-1, 0, 1)}


def source_blocks(sources):
    active = sorted(
        (source for source in sources if remaining_seconds(source) > 0),
        key=lambda source: source['seconds'])

    return [active[offset:offset + 300] for offset in range(0, len(active), 300)]


def build_destinations(sources, lat_step, lon_step, speed_kmh):
    destinations = {}

    for source in sources:
        for key, point_lat, point_lon in iter_circle_points(
                source, lat_step, lon_step, speed_kmh):
            destinations[key] = (key, point_lat, point_lon)

    return destinations


def fine_destinations(coarse_keys, coarse_lat_step, coarse_lon_step):
    if not coarse_keys: return []
    rows, cols = zip(*coarse_keys)
    half_lat, half_lon = coarse_lat_step / 2, coarse_lon_step / 2
    i0 = math.ceil((min(rows) * coarse_lat_step - half_lat) / GRID_LAT_STEP)
    i1 = math.floor((max(rows) * coarse_lat_step + half_lat) / GRID_LAT_STEP)
    j0 = math.ceil((min(cols) * coarse_lon_step - half_lon) / GRID_LON_STEP)
    j1 = math.floor((max(cols) * coarse_lon_step + half_lon) / GRID_LON_STEP)
    ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing='ij')
    latitudes, longitudes = ii * GRID_LAT_STEP, jj * GRID_LON_STEP

    mask = (
        (latitudes >= osrm.FRANCE[0]) & (latitudes <= osrm.FRANCE[1])
        & (longitudes >= osrm.FRANCE[2]) & (longitudes <= osrm.FRANCE[3]))

    reached_codes = np.fromiter(
        (int(i) * 1_000_003 + int(j) for i, j in coarse_keys),
        dtype=np.int64, count=len(coarse_keys))

    fine_codes = (
        np.rint(latitudes / coarse_lat_step).astype(np.int64) * 1_000_003
        + np.rint(longitudes / coarse_lon_step).astype(np.int64))
    mask &= np.isin(fine_codes, reached_codes)

    return [((int(i), int(j)), float(lat), float(lon))
        for i, j, lat, lon in zip(ii[mask], jj[mask], latitudes[mask], longitudes[mask])]


def origin_coarse_keys(source, errors):
    coarse = build_destinations(
        [source], ACCESS_LAT_STEP, ACCESS_LON_STEP,MODE_SPEED_KMH['voiture'])
    keys = sorted(coarse)

    if not keys:return None

    destinations = [coarse[key] for key in keys]
    payload = osrm.table_matrix([source], destinations, errors, 'access origine', CAR_URL)

    if payload is None: return None

    remaining = remaining_seconds(source)
    snap_limit_m = GRID_SPACING_KM * 2000
    margin = (
        ACCESS_SPACING_KM * 3600 / MODE_SPEED_KMH['voiture']
        + 2 * snap_limit_m * 3.6 / MODE_SPEED_KMH['voiture'])

    reached = {
        key
        for key, duration, destination in zip(keys, payload['durations'][0], payload['destinations'])
        if destination.get('distance') is not None
        and float(destination['distance']) <= snap_limit_m
        and duration is not None
        and float(duration) <= remaining + margin}

    if not reached: return None
    return with_halo(reached)


def access_coarse_keys(source):
    row = STATION_ACCESS_ROWS.get(source.get('stop_id'))
    if row is None: return None
    remaining_minutes = (BUDGET_MINUTES * 60 - source['seconds']) / 60

    if remaining_minutes <= 0:return set()
    reached = {
        (int(ACCESS_KEYS[index, 0]), int(ACCESS_KEYS[index, 1]))
        for index in np.flatnonzero(CAR_ACCESS[row] <= remaining_minutes)}

    return with_halo(reached)


def relevant_source_indices(sources, destinations, speed_kmh, snap_limit_m):
    if not sources or not destinations: return []

    source_lat = np.radians([source['lat'] for source in sources])[:, None]
    source_lon = np.radians([source['lon'] for source in sources])[:, None]
    destination_lat = np.radians([point[1] for point in destinations])[None, :]
    destination_lon = np.radians([point[2] for point in destinations])[None, :]
    dlat = destination_lat - source_lat
    dlon = destination_lon - source_lon
    a = (np.sin(dlat / 2) ** 2 + np.cos(source_lat) * np.cos(destination_lat) * np.sin(dlon / 2) ** 2)
    distances = 2 * osrm.EARTH_RADIUS_KM * np.arcsin(np.minimum(1.0, np.sqrt(a)))

    reach = np.asarray([
        max(0.0, BUDGET_MINUTES * 60 - source['seconds']) * speed_kmh / 3600
        for source in sources
    ])[:, None]

    reach += COARSE_SPACING_KM + 2 * snap_limit_m / 1000

    return np.flatnonzero((distances <= reach).any(axis=1)).tolist()


def query_tasks(mode, sources, destinations, snap_limit_m, url, speed_kmh):
    base = np.array([source['seconds'] for source in sources])
    tiles = {}
    packet_number = 0

    if len(sources) < 8: # 8 source filter min sources
        tiles[None] = list(range(len(destinations)))

    else:
        for index, (_key, lat, lon) in enumerate(destinations):
            tile = (math.floor(lat / 0.1), # 0.1 is source tiles degrees
                math.floor(lon / 0.1),)
            tiles.setdefault(tile, []).append(index)

    for tile, indices in sorted(tiles.items()):
        tile_destinations = [destinations[index] for index in indices]
        if tile is None: relevant = list(range(len(sources)))

        else:
            relevant = relevant_source_indices(
                sources, tile_destinations, speed_kmh, snap_limit_m)
            relevant = relevant or list(range(len(sources)))
        tile_sources = [sources[index] for index in relevant]
        tile_base = base[relevant]

        for source_offset in range(0, len(tile_sources), 1000): # 1000 is source batch size
            batch_sources = tile_sources[source_offset:source_offset + 1000]
            batch_base = tile_base[source_offset:source_offset + 1000]
            capacity = 9000 - len(batch_sources)

            for offset in range(0, len(tile_destinations), capacity):
                batch = tile_destinations[offset:offset + capacity]
                packet_number += 1
                yield {
                    'mode': mode, 'number': packet_number,
                    'sources': batch_sources, 'base': batch_base, 'tile': tile,
                    'destinations': batch, 'url': url,
                    'indices': np.asarray(
                        indices)[offset:offset + len(batch)],}


def run_query(task, block_number, snap_limit_m):
    errors, started = [], time.perf_counter()

    matrix = osrm.table_matrix(
        task['sources'], task['destinations'], errors,
        f'table fin-{task["mode"]} bloc={block_number} '
        f'tuile={task["tile"]} paquet={task["number"]}',
        task['url'])

    packet = {
        'stage': f'fin-{task["mode"]}', 'number': task['number'],
        'sources': len(task['sources']),
        'destinations': len(task['destinations']),
        'seconds': time.perf_counter() - started,
        'ok': matrix is not None,}

    if matrix is None: return task, None, None, packet, errors

    totals = task['base'][:, None] + np.array(
        matrix['durations'], dtype=float)
    source_snaps = osrm.waypoint_snaps(matrix.get('sources', []))

    if len(source_snaps) == len(task['sources']):
        totals[source_snaps > snap_limit_m, :] = np.inf

    snaps = osrm.waypoint_snaps(matrix['destinations'])
    totals[:, snaps > snap_limit_m] = np.inf
    totals[np.isnan(totals)] = np.inf

    source_masks = np.asarray([
        source_path_mask(source) | MODE_BITS[task['mode']]
        for source in task['sources']
    ], dtype=np.uint8)

    best = np.full(len(task['destinations']), np.inf)
    masks = np.full(len(task['destinations']), 255, dtype=np.uint8)

    for mask in MODE_TIE_MASKS:
        rows = np.flatnonzero(source_masks == mask)
        if not len(rows):continue
        candidate = totals[rows].min(axis=0)
        better = candidate < best
        best[better] = candidate[better]
        masks[better] = mask

    return task, best, masks, packet, errors


def query_results(tasks, block_number, snap_limit_m, workers):

    if workers == 1:
        for task in tasks:
            yield run_query(task, block_number, snap_limit_m)
        return

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(run_query, task, block_number, snap_limit_m)
            for task in tasks]

        for future in as_completed(futures):
            yield future.result()


def new_mode_state(fine):
    return {
        'fine': fine, 'best': np.full(len(fine), np.inf),
        'masks': np.full(len(fine), 255, dtype=np.uint8),
        'packets': [], 'errors': [], 'complete': True,}


def run_task_batch(tasks, mode_states, block_number, snap_limit_m, workers, progress):

    for task, totals, masks, packet, errors in query_results(tasks, block_number, snap_limit_m, workers):
        state = mode_states[task['mode']]

        console.debug(
            f'BLOC_REQUETE bloc={block_number} '
            f'etape={packet["stage"]} paquet={packet["number"]} '
            f'sources={packet["sources"]} '
            f'destinations={packet["destinations"]} '
            f'secondes={packet["seconds"]:.3f} ok={packet["ok"]}')

        state['packets'].append(packet)
        progress.update(1)
        state['errors'].extend(errors)
        state['complete'] &= packet['ok']

        if totals is not None:
            indices = task['indices']
            previous = state['best'][indices]
            better = ((totals < previous)
                | (
                    (totals == previous)
                    & (MODE_RANK_BY_MASK[masks]
                       < MODE_RANK_BY_MASK[state['masks'][indices]])))
            state['best'][indices[better]] = totals[better]
            state['masks'][indices[better]] = masks[better]


def merge_state_results(result, state):
    result['packets'].extend(state['packets'])
    result['errors'].extend(state['errors'])
    result['complete'] &= state['complete']

    for d in np.flatnonzero(state['best'] <= BUDGET_MINUTES * 60):
        grid_key, point_lat, point_lon = state['fine'][d]
        key = f'{grid_key[0]},{grid_key[1]}'
        total = float(state['best'][d])
        mode = MODE_CODES.get(int(state['masks'][d]))

        if mode is None:continue

        old = result['best'].get(key)
        old_mode = result['modes'].get(key)
        if (old is None
            or total < old[0]
            or (
                total == old[0]
                and MODE_RANK_BY_MASK[state['masks'][d]]
                < MODE_RANK_BY_CODE[old_mode])):
            result['best'][key] = (total, point_lat, point_lon)
            result['modes'][key] = mode


def car_boundary_sources(state):
    reached = {state['fine'][d][0] for d in np.flatnonzero(state['best'] <= BUDGET_MINUTES * 60)}
    sources = []

    for d in np.flatnonzero(state['best'] < BUDGET_MINUTES * 60):
        key, point_lat, point_lon = state['fine'][d]
        i, j = key
        if all((i + di, j + dj) in reached for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1))): continue

        sources.append({
            'name': f'contour-{i},{j}',
            'key': key,
            'lat': point_lat,
            'lon': point_lon,
            'seconds': float(state['best'][d]),
            'path_mask': int(state['masks'][d]),
            'is_boundary': True,})

    return sources


def estimate_walk_from_contour(result, sources):
    step_seconds = GRID_SPACING_KM / 3 * 3600  # Walking speed, set to 3kmh
    diagonal_seconds = step_seconds * math.sqrt(2)
    neighbors = (
        (1, 0, step_seconds), (-1, 0, step_seconds),
        (0, 1, step_seconds), (0, -1, step_seconds),
        (1, 1, diagonal_seconds), (1, -1, diagonal_seconds),
        (-1, 1, diagonal_seconds), (-1, -1, diagonal_seconds),
    )
    budget = BUDGET_MINUTES * 60
    bounds = (
        math.ceil(41.3 / GRID_LAT_STEP),
        math.floor(51.1 / GRID_LAT_STEP),
        math.ceil(-5.2 / GRID_LON_STEP),
        math.floor(9.6 / GRID_LON_STEP),
    )
    best = {}
    heap = []

    for source in sources:
        key = source['key']
        mask = source['path_mask'] | MODE_BITS['pied']
        best[key] = (source['seconds'], mask)
        heapq.heappush(heap, (source['seconds'], key[0], key[1], mask))

    while heap:
        total, i, j, mask = heapq.heappop(heap)
        if best.get((i, j)) != (total, mask): continue

        for di, dj, cost in neighbors:
            ni, nj = i + di, j + dj
            if not (
                    bounds[0] <= ni <= bounds[1]
                    and bounds[2] <= nj <= bounds[3]):
                continue

            candidate = total + cost
            if candidate > budget:continue
            key = (ni, nj)
            old = best.get(key)
            if (old is None
                or candidate < old[0]
                or (
                    candidate == old[0]
                    and MODE_RANK_BY_MASK[mask]
                    < MODE_RANK_BY_MASK[old[1]])):
                best[key] = (candidate, mask)
                heapq.heappush(heap, (candidate, ni, nj, mask))

    for (i, j), (total, mask) in best.items():
        mode = MODE_CODES.get(mask)
        if mode is None: continue

        key = f'{i},{j}'
        points = (total, i * GRID_LAT_STEP, j * GRID_LON_STEP)
        old = result['best'].get(key)
        old_mode = result['modes'].get(key)
        if (old is None
            or total < old[0]
            or (
                total == old[0]
                and MODE_RANK_BY_MASK[mask] < MODE_RANK_BY_CODE[old_mode])):
            result['best'][key] = points
            result['modes'][key] = mode

    return len(best)


def process_block(block_number, sources, workers):
    started = time.perf_counter()
    result = {
        'number': block_number, 'source_count': len(sources), 'destinations': 0,
        'valid_source_count': 0, 'packets': [], 'errors': [],
        'best': {}, 'modes': {},
        'complete': True,}
    snap_limit_m = GRID_SPACING_KM * 2000
    valid_sources = []

    for source in sources:
        source['profiles'] = []
        for mode, url in (('voiture', CAR_URL), ('pied', FOOT_URL)):
            snap = osrm.nearest_distance(source, result['errors'], url)
            if snap is None:
                result['complete'] = False
            elif snap <= snap_limit_m:
                source['profiles'].append(mode)
        if source['profiles']:
            valid_sources.append(source)
    result['valid_source_count'] = len(valid_sources)

    result['coarse_destinations'] = 0
    urls = dict((('voiture', CAR_URL), ('pied', FOOT_URL)))
    car_sources = [
        source for source in valid_sources if 'voiture' in source['profiles']]
    car_state = None
    if car_sources:
        fine_map = {}
        coarse = set()
        for source in car_sources:
            reached = access_coarse_keys(source)
            if reached is None and source.get('is_origin'):
                reached = origin_coarse_keys(source, result['errors'])
            if reached is None:
                fine_map.update(build_destinations(
                    [source], GRID_LAT_STEP, GRID_LON_STEP,
                    MODE_SPEED_KMH['voiture']))
            else:
                coarse.update(reached)
                for point in fine_destinations(
                        reached, ACCESS_LAT_STEP, ACCESS_LON_STEP):
                    fine_map[point[0]] = point
        result['coarse_destinations'] += len(coarse)
        car_fine = [fine_map[key] for key in sorted(fine_map)]
        result['destinations'] += len(car_fine)
        car_state = new_mode_state(car_fine)
        car_tasks = list(query_tasks(
            'voiture', car_sources, car_fine, snap_limit_m,
            urls['voiture'], MODE_SPEED_KMH['voiture']))
        car_progress = console.progress(
            total=len(car_tasks), desc='OSRM car ')
        run_task_batch(
            car_tasks, {'voiture': car_state}, block_number,
            snap_limit_m, workers, car_progress)
        car_progress.close()
        merge_state_results(result, car_state)

    car_reached = set()
    if car_state is not None:
        car_reached = {
            car_state['fine'][d][0]
            for d in np.flatnonzero(
                car_state['best'] <= BUDGET_MINUTES * 60)
        }
    foot_sources = [
        source for source in valid_sources if 'pied' in source['profiles']]
    if foot_sources:
        foot_fine_map = build_destinations(
            foot_sources, GRID_LAT_STEP, GRID_LON_STEP, MODE_SPEED_KMH['pied'])
        foot_fine_map = {
            key: point for key, point in foot_fine_map.items()
            if key not in car_reached
        }
        foot_fine = [foot_fine_map[key] for key in sorted(foot_fine_map)]
        result['destinations'] += len(foot_fine)
        foot_state = new_mode_state(foot_fine)
        foot_tasks = list(query_tasks(
            'pied', foot_sources, foot_fine, snap_limit_m,
            urls['pied'], MODE_SPEED_KMH['pied']))
        foot_progress = console.progress(
            total=len(foot_tasks), desc='Crow-fly ')
        run_task_batch(
            foot_tasks, {'pied': foot_state}, block_number,
            snap_limit_m, workers, foot_progress)
        foot_progress.close()
        merge_state_results(result, foot_state)
    if car_state is not None:
        boundary = car_boundary_sources(car_state)
        explored = estimate_walk_from_contour(result, boundary)
        console.debug(
            f'ESTIMATION_PIETON contour_sources={len(boundary)} '
            f'destinations={explored}')
    result['elapsed_seconds'] = time.perf_counter() - started
    result['table_seconds'] = sum(packet['seconds'] for packet in result['packets'])
    return result


def load_checkpoint(path, signature):
    if not os.path.exists(path):
        return {
            'signature': signature, 'statuses': {}, 'best': {},
            'modes': {}, 'errors': [],
        }
    with open(path, encoding='utf-8') as checkpoint_file:
        state = json.load(checkpoint_file)
    if state.get('signature') != signature:
        return {
            'signature': signature, 'statuses': {}, 'best': {},
            'modes': {}, 'errors': [],
        }
    state.setdefault('statuses', {})
    state.setdefault('best', {})
    state.setdefault('modes', {})
    state.setdefault('errors', [])
    return state


def save_checkpoint(path, state):
    temporary = path + '.tmp'
    with open(temporary, 'w', encoding='utf-8') as checkpoint_file:
        json.dump(state, checkpoint_file, ensure_ascii=False, separators=(',', ':'))
    os.replace(temporary, path)


def merge_best(best, modes, local, local_modes):
    for key, candidate in local.items():
        old = best.get(key)
        mode = local_modes[key]
        if (old is None
            or candidate[0] < old[0]
            or (
                candidate[0] == old[0]
                and MODE_RANK_BY_CODE[mode] < MODE_RANK_BY_CODE[modes[key]])):
            best[key] = candidate
            modes[key] = mode


def raster_payload(best, modes, lat, lon):
    if not best:
        center_i = round(lat / GRID_LAT_STEP)
        center_j = round(lon / GRID_LON_STEP)
        times = np.full(1, 65535, dtype='<u2')
        mode_values = np.full(1, 255, dtype=np.uint8)

        return {
            'width': 1, 'height': 1,
            'lat_min': center_i * GRID_LAT_STEP,
            'lon_min': center_j * GRID_LON_STEP,
            'times': base64.b64encode(times.tobytes()).decode(),
            'modes': base64.b64encode(mode_values.tobytes()).decode(),
            'edges': [],
            'bounds': [
                [(center_i - 0.5) * GRID_LAT_STEP,
                 (center_j - 0.5) * GRID_LON_STEP],
                [(center_i + 0.5) * GRID_LAT_STEP,
                 (center_j + 0.5) * GRID_LON_STEP],],}

    cells = set(best)
    i_min = min(i for i, _j in cells)
    i_max = max(i for i, _j in cells)
    j_min = min(j for _i, j in cells)
    j_max = max(j for _i, j in cells)
    width, height = j_max - j_min + 1, i_max - i_min + 1
    times = np.full(width * height, 65535, dtype='<u2')
    mode_values = np.full(width * height, 255, dtype=np.uint8)
    for (i, j), (total, _point_lat, _point_lon) in best.items():
        index = (i_max - i) * width + j - j_min
        times[index] = min(65534, max(0, round(total)))
        mode_values[index] = modes.get((i, j), 255)

    edges = []
    for i, j in cells:
        south = (i - 0.5) * GRID_LAT_STEP
        north = (i + 0.5) * GRID_LAT_STEP
        west = (j - 0.5) * GRID_LON_STEP
        east = (j + 0.5) * GRID_LON_STEP

        if (i + 1, j) not in cells: edges.append([[round(north, 6), round(west, 6)], [round(north, 6), round(east, 6)]])
        if (i - 1, j) not in cells: edges.append([[round(south, 6), round(west, 6)], [round(south, 6), round(east, 6)]])
        if (i, j + 1) not in cells: edges.append([[round(south, 6), round(east, 6)], [round(north, 6), round(east, 6)]])
        if (i, j - 1) not in cells: edges.append([[round(south, 6), round(west, 6)], [round(north, 6), round(west, 6)]])
    return {
        'width': width, 'height': height,
        'lat_min': i_min * GRID_LAT_STEP,
        'lon_min': j_min * GRID_LON_STEP,
        'times': base64.b64encode(times.tobytes()).decode(),
        'modes': base64.b64encode(mode_values.tobytes()).decode(),
        'edges': edges,
        'bounds': [
            [(i_min - 0.5) * GRID_LAT_STEP, (j_min - 0.5) * GRID_LON_STEP],
            [(i_max + 0.5) * GRID_LAT_STEP, (j_max + 0.5) * GRID_LON_STEP],],}


def write_outputs(best, modes, output_paths, name, lat, lon):
    parse_key = lambda key: (tuple(map(int, key.split(','))) if isinstance(key, str) else key)
    best = {parse_key(key): value for key, value in best.items()}
    modes = {parse_key(key): value for key, value in modes.items()}
    os.makedirs(os.path.dirname(output_paths['html']), exist_ok=True)
    csv_tmp = f"{output_paths['csv']}.tmp"
    html_tmp = f"{output_paths['html']}.tmp"

    with open(csv_tmp, 'w', encoding='utf-8', newline='') as output_file:
        writer = csv.writer(output_file, lineterminator='\n')
        writer.writerow(['lat', 'lon', 'seconds_totales', 'mode'])
        keys = sorted(best)

        for key in keys:
            total, point_lat, point_lon = best[key]
            mode = modes.get(key, -1)
            writer.writerow([
                f'{point_lat:.6f}', f'{point_lon:.6f}', f'{total:.3f}',
                MODE_LABELS[mode] if 0 <= mode < len(MODE_LABELS) else '',])

    raster = raster_payload(best, modes, lat, lon)

    with open(os.path.join(ROOT, 'web', 'individual-map.html'), encoding='utf-8') as template_file: page = template_file.read()

    replacements = {
        '__RASTER_TIMES__': raster['times'],
        '__RASTER_MODES__': raster['modes'],
        '__RASTER_EDGES__': json.dumps(
            raster['edges'], separators=(',', ':')).replace('</', '<\\/'),
        '__RASTER_BOUNDS__': json.dumps(
            raster['bounds'], separators=(',', ':')),
        'GRID_LAT_MIN': repr(raster['lat_min']),
        'GRID_LON_MIN': repr(raster['lon_min']),
        'GRID_WIDTH': str(raster['width']),
        'GRID_HEIGHT': str(raster['height']),
        '__MODE_COLORS__': json.dumps(('#8dd3c7', '#ffffb3', '#bebada', '#fb8072', '#80b1d3', '#fdb462')), # colors for the mode, colorbrewer
        '__MODE_LABELS__': json.dumps(MODE_LABELS, ensure_ascii=False),
        'GRID_LAT_STEP': repr(GRID_LAT_STEP),
        'GRID_LON_STEP': repr(GRID_LON_STEP),
        'BUDGET_MINUTES': str(BUDGET_MINUTES),
        'GRID_SPACING_KM': f'{GRID_SPACING_KM:g}',
        'ORIGIN_NAME': escape(name),
        'ORIGIN_LAT': repr(lat),
        'ORIGIN_LON': repr(lon)}

    for placeholder, value in replacements.items():
        page = page.replace(placeholder, value)

    with open(html_tmp, 'w', encoding='utf-8', newline='\n') as output_file:
        output_file.write(page)

    os.replace(csv_tmp, output_paths['csv'])
    os.replace(html_tmp, output_paths['html'])


def cleanup_temporary_files(output_paths, quiet=False):
    """Remove only files created by this budget/origin run after the map exists."""
    temporary_paths = (
        output_paths['stations'], output_paths['stations_metadata'],
        output_paths['input'], output_paths['input_metadata'],
        output_paths['csv'], output_paths['checkpoint'],
        output_paths['checkpoint'] + '.tmp',
        output_paths['stations'] + '.tmp',
        output_paths['stations_metadata'] + '.tmp',
        output_paths['input'] + '.tmp',
        output_paths['input_metadata'] + '.tmp',
        output_paths['csv'] + '.tmp',
        output_paths['html'] + '.tmp',
    )
    for path in filter(None, temporary_paths):
        try:
            os.remove(path)
            if not quiet:
                console.debug('TEMP_REMOVED', path)
        except FileNotFoundError:
            pass
    try:
        os.rmdir(TEMP_DIR)
        if not quiet:
            console.debug('TEMP_DIRECTORY_REMOVED', TEMP_DIR)
    except OSError:
        # Keep a nonempty temp directory; it may contain another run's files.
        pass


def run_full(blocks, args, output_paths):
    block_sources = {str(i): [source_key(source) for source in block] for i, block in enumerate(blocks, 1)}

    signature = {
        'name': args.nom, 'lat': args.lat, 'lon': args.lon,
        'budget_minutes': BUDGET_MINUTES, 'pas_km': GRID_SPACING_KM,
        'pas_grossier_km': COARSE_SPACING_KM,
        'access_pas_km': ACCESS_SPACING_KM,
        'block_sources': block_sources}

    state = load_checkpoint(output_paths['checkpoint'], signature)
    pending = [i for i in range(1, len(blocks) + 1) if state['statuses'].get(str(i)) != 'complete']
    errors = list(state['errors'])
    started = time.perf_counter()
    query_workers = args.workers if len(blocks) == 1 else 1

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(
                process_block, block_number, blocks[block_number - 1],
                query_workers,
            ): block_number
            for block_number in pending}

        for future in as_completed(futures):
            block_number = futures[future]

            try: result = future.result()

            except Exception as exc:
                result = {
                    'number': block_number,
                    'source_count': len(blocks[block_number - 1]),
                    'destinations': 0, 'coarse_destinations': 0,
                    'valid_source_count': 0, 'packets': [],
                    'errors': [
                        f'bloc={block_number}: {type(exc).__name__}: {exc}'
                    ],
                    'best': {}, 'modes': {}, 'complete': False,
                    'table_seconds': 0.0,
                }
            key = str(block_number)
            merge_best(
                state['best'], state['modes'],
                result['best'], result['modes'],
            )
            state['statuses'][key] = (
                'complete' if result['complete'] else 'incomplete')
            errors.extend(result['errors'])
            state['errors'] = errors
            console.debug(
                f'BLOC {block_number}/{len(blocks)} '
                f'sources={result["source_count"]} '
                f'sources_sur_route={result["valid_source_count"]} '
                f'destinations_grossieres={result["coarse_destinations"]} '
                f'destinations_fines={result["destinations"]} '
                f'duree_table_totale={result["table_seconds"]:.3f}s '
                f'status={state["statuses"][key]}')
            for message in result['errors']:
                print('ERREUR', message, flush=True)
            save_checkpoint(output_paths['checkpoint'], state)

    write_outputs(
        state['best'], state['modes'],
        output_paths, args.nom, args.lat, args.lon)
    if all(status == 'complete' for status in state['statuses'].values()):
        cleanup_temporary_files(output_paths)
    console.debug('BLOCKS_TOTAL', len(blocks), 'BLOCKS_RETRAITES', len(pending))
    console.debug('BLOCKS_INCOMPLETS', sum(
        status == 'incomplete' for status in state['statuses'].values()))
    console.debug('ERROR_COUNT', len(errors))
    console.debug('KEPT_POINTS', len(state['best']))
    console.debug('SECONDS', f'{time.perf_counter() - started:.3f}')
    print('OUTPUT_HTML', output_paths['html'])
    console.debug(
        'TEMP_INTERMEDIATES_CLEANED',
        all(s == 'complete' for s in state['statuses'].values()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--nom', required=True)
    parser.add_argument('--lat', required=True, type=float)
    parser.add_argument('--lon', required=True, type=float)
    parser.add_argument('--workers', type=int, required=True)
    parser.add_argument('--budget', type=int, required=True, metavar='MINUTES', help='budget total en minutes')
    parser.add_argument('--pas', type=float, required=True, metavar='KM', help='pas de la grille en km')
    args = parser.parse_args()
    if args.workers < 1:
        parser.error('--workers doit être supérieur ou égal à 1')
    if args.budget <= 0:
        parser.error('--budget doit être un entier strictement positif')
    if not math.isfinite(args.pas) or args.pas <= 0:
        parser.error('--pas doit être un nombre fini strictement positif')
    global BUDGET_MINUTES, GRID_SPACING_KM, GRID_LAT_STEP, GRID_LON_STEP
    global COARSE_SPACING_KM
    global CAR_ACCESS, ACCESS_KEYS, STATION_ACCESS_ROWS, STOP_TO_STATION
    BUDGET_MINUTES = args.budget
    GRID_SPACING_KM = args.pas
    GRID_LAT_STEP, GRID_LON_STEP = osrm.grid_steps(GRID_SPACING_KM, args.lat)
    COARSE_SPACING_KM = min(
        1.0, max(0.25, GRID_SPACING_KM * 5, BUDGET_MINUTES / 60))
    STOP_TO_STATION = {
        row['stop_id']: row.get('parent_station') or row['stop_id']
        for row in read_csv(GTFS / 'stops.txt')
    }

    output_paths = paths(args.nom, args.budget, args.pas)
    os.makedirs(TEMP_DIR, exist_ok=True)
    validate_train_input(output_paths, args.nom, args.lat, args.lon, args.budget)
    sources = read_sources(output_paths['input'], args.nom, args.lat, args.lon)
    blocks = source_blocks(sources)
    # full is the only supported mode
    with np.load(osrm.dataset_paths(ACCESS_SPACING_KM)['access']) as access:
        CAR_ACCESS = access['M']
        ACCESS_KEYS = access['keys']
        STATION_ACCESS_ROWS = {
            str(station_id): row
            for row, station_id in enumerate(access['station_ids'])
        }
    run_full(blocks, args, output_paths)


if __name__ == '__main__':
    console.install_silent_exit()
    main()
