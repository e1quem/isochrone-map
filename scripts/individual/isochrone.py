#!/usr/bin/env python3
"""Car and walking isochrone using coarse-to-fine OSRM tables."""
import argparse
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import csv
from html import escape
import json
import math
import os
import sys
import time
import numpy as np

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
from general import osrm
from general.trainTransit import GTFS, budget_tag, read_csv
from individual.stations import MAX_CAR_KMH

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMP_DIR = os.path.join(ROOT, 'data', 'temp')
HTML_TEMPLATE = os.path.join(ROOT, 'web', 'generalMap.html')
BUDGET_MINUTES = None
GRID_SPACING_KM = None
GRID_LAT_STEP = None
GRID_LON_STEP = None
COARSE_SPACING_KM = None
COARSE_LAT_STEP = None
COARSE_LON_STEP = None
CAR_URL = os.environ.get('OSRM_CAR_URL', osrm.URL)
FOOT_URL = os.environ.get('OSRM_FOOT_URL', 'http://127.0.0.1:5011')
PROFILES = (('voiture', CAR_URL), ('pied', FOOT_URL))
MODE_SPEED_KMH = {'voiture': MAX_CAR_KMH, 'pied': 7}
SOURCE_TILE_DEGREES = 0.1
SOURCE_FILTER_MIN_SOURCES = 8
ACCESS_SPACING_KM = 5.0
ACCESS_LAT_STEP = ACCESS_SPACING_KM / 111.195
ACCESS_LON_STEP = ACCESS_SPACING_KM / (
    111.195 * math.cos(math.radians(48.584972694523586)))
CAR_ACCESS = None
ACCESS_KEYS = None
STATION_ACCESS_ROWS = {}
STOP_TO_STATION = {}


def compact_number(value):
    return f'{value:g}'


def step_tag(step):
    return f'{compact_number(step)}km'


def paths(name, budget, step):
    suffix = f'{budget_tag(budget)}_{step_tag(step)}'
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
        'journal': os.path.join(TEMP_DIR, f'journal_{name}_{suffix}.jsonl'),
    }


def read_sources(input_path, name, lat, lon):
    grouped = {}
    with open(input_path, encoding='utf-8-sig', newline='') as source_file:
        for row in csv.DictReader(source_file):
            try:
                row_lat = float(row['stop_lat'])
                row_lon = float(row['stop_lon'])
                seconds = float(row['seconds_totales'])
            except (KeyError, TypeError, ValueError):
                continue
            stop_id = row.get('stop_id', '')
            stop_name = row.get('stop_name', '')
            if stop_id not in grouped or seconds < grouped[stop_id]['seconds']:
                grouped[stop_id] = {
                    'stop_id': stop_id, 'name': stop_name,
                    'lat': row_lat, 'lon': row_lon,
                    'seconds': seconds,
                }
    return [
        {
            'stop_id': None, 'name': name, 'lat': lat, 'lon': lon,
            'seconds': 0.0, 'is_origin': True,
        },
        *grouped.values(),
    ]


def validate_train_input(output_paths, name, lat, lon, budget):
    input_path = output_paths['input']
    metadata_path = output_paths['input_metadata']
    if not os.path.isfile(input_path):
        raise FileNotFoundError(
            f'CSV trains correspondant à --budget {budget} min introuvable: {input_path}. '
            f'Exécutez general/trainTransit.py sweep avec --budget {budget}.')
    if not os.path.isfile(metadata_path):
        raise ValueError(
            f'Métadonnées absentes pour {input_path}; budget non vérifiable. '
            f'Recalculez ce fichier avec general/trainTransit.py sweep '
            f'--budget {budget}.')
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


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0088 * math.asin(min(1.0, math.sqrt(a))) # 6371.0088 is the earth radius


def remaining_seconds(source):
    return BUDGET_MINUTES * 60 - source['seconds']


def iter_circle_points(source, lat_step=None, lon_step=None,
                       speed_kmh=MAX_CAR_KMH):
    lat_step = GRID_LAT_STEP if lat_step is None else lat_step
    lon_step = GRID_LON_STEP if lon_step is None else lon_step
    remaining = remaining_seconds(source)
    if remaining <= 0:
        return
    radius = remaining * speed_kmh / 3600.0
    dlat = radius / 111.195
    dlon = radius / (111.195 * max(0.01, math.cos(math.radians(source['lat']))))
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
    mask = (2 * 6371.0088 * np.arcsin(np.minimum(1.0, np.sqrt(a))) < radius) \
        & (ii * lat_step >= 41.3) & (ii * lat_step <= 51.1) \
        & (jj * lon_step >= -5.2) & (jj * lon_step <= 9.6)
    for i, j in zip(ii[mask].tolist(), jj[mask].tolist()):
        yield (i, j), i * lat_step, j * lon_step


def source_key(source):
    return (
        f'{source["name"]}|{source["lat"]:.7f}|{source["lon"]:.7f}|'
        f'{source["seconds"]:.6f}'
    )


def source_blocks(sources):
    active = sorted(
        (source for source in sources if remaining_seconds(source) > 0),
        key=lambda source: source['seconds'],
    )
    return [active[offset:offset + 300]
            for offset in range(0, len(active), 300)]


def build_destinations(sources, lat_step=None, lon_step=None,
                       speed_kmh=MAX_CAR_KMH):
    destinations = {}
    for source in sources:
        for key, point_lat, point_lon in iter_circle_points(
                source, lat_step, lon_step, speed_kmh):
            destinations[key] = (key, point_lat, point_lon)
    return destinations


def fine_destinations(coarse_keys, coarse_lat_step=None,
                      coarse_lon_step=None):
    if not coarse_keys:
        return []
    coarse_lat_step = (
        COARSE_LAT_STEP if coarse_lat_step is None else coarse_lat_step)
    coarse_lon_step = (
        COARSE_LON_STEP if coarse_lon_step is None else coarse_lon_step)
    rows, cols = zip(*coarse_keys)
    half_lat, half_lon = coarse_lat_step / 2, coarse_lon_step / 2
    i0 = math.ceil((min(rows) * coarse_lat_step - half_lat) / GRID_LAT_STEP)
    i1 = math.floor((max(rows) * coarse_lat_step + half_lat) / GRID_LAT_STEP)
    j0 = math.ceil((min(cols) * coarse_lon_step - half_lon) / GRID_LON_STEP)
    j1 = math.floor((max(cols) * coarse_lon_step + half_lon) / GRID_LON_STEP)
    ii, jj = np.meshgrid(
        np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing='ij')
    latitudes, longitudes = ii * GRID_LAT_STEP, jj * GRID_LON_STEP
    mask = (
        (latitudes >= 41.3) & (latitudes <= 51.1)
        & (longitudes >= -5.2) & (longitudes <= 9.6)
    )
    reached_codes = np.fromiter(
        (int(i) * 1_000_003 + int(j) for i, j in coarse_keys),
        dtype=np.int64, count=len(coarse_keys))
    fine_codes = (
        np.rint(latitudes / coarse_lat_step).astype(np.int64) * 1_000_003
        + np.rint(longitudes / coarse_lon_step).astype(np.int64)
    )
    mask &= np.isin(fine_codes, reached_codes)
    return [
        ((int(i), int(j)), float(lat), float(lon))
        for i, j, lat, lon in zip(
            ii[mask], jj[mask], latitudes[mask], longitudes[mask])
    ]


def access_coarse_keys(source):
    stop_id = source.get('stop_id')
    station_id = STOP_TO_STATION.get(stop_id, stop_id)
    row = STATION_ACCESS_ROWS.get(station_id)
    if row is None:
        return None
    remaining_minutes = (
        BUDGET_MINUTES * 60 - source['seconds']) / 60
    if remaining_minutes <= 0:
        return set()
    reached = {
        (int(ACCESS_KEYS[index, 0]), int(ACCESS_KEYS[index, 1]))
        for index in np.flatnonzero(CAR_ACCESS[row] <= remaining_minutes)
    }
    # Keep one cell of margin so the fine OSRM pass decides boundary points.
    return {
        (i + di, j + dj)
        for i, j in reached
        for di in (-1, 0, 1)
        for dj in (-1, 0, 1)
    }


def relevant_source_indices(sources, destinations, speed_kmh, snap_limit_m):
    if not sources or not destinations:
        return []
    source_lat = np.radians([source['lat'] for source in sources])[:, None]
    source_lon = np.radians([source['lon'] for source in sources])[:, None]
    destination_lat = np.radians([point[1] for point in destinations])[None, :]
    destination_lon = np.radians([point[2] for point in destinations])[None, :]
    dlat = destination_lat - source_lat
    dlon = destination_lon - source_lon
    a = (
        np.sin(dlat / 2) ** 2
        + np.cos(source_lat) * np.cos(destination_lat) * np.sin(dlon / 2) ** 2
    )
    distances = 2 * 6371.0088 * np.arcsin(np.minimum(1.0, np.sqrt(a)))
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
    if len(sources) < SOURCE_FILTER_MIN_SOURCES:
        tiles[None] = list(range(len(destinations)))
    else:
        for index, (_key, lat, lon) in enumerate(destinations):
            tile = (
                math.floor(lat / SOURCE_TILE_DEGREES),
                math.floor(lon / SOURCE_TILE_DEGREES),
            )
            tiles.setdefault(tile, []).append(index)
    for tile, indices in sorted(tiles.items()):
        tile_destinations = [destinations[index] for index in indices]
        if tile is None:
            relevant = list(range(len(sources)))
        else:
            relevant = relevant_source_indices(
                sources, tile_destinations, speed_kmh, snap_limit_m)
            relevant = relevant or list(range(len(sources)))
        tile_sources = [sources[index] for index in relevant]
        tile_base = base[relevant]
        capacity = 9000 - len(tile_sources)
        for offset in range(0, len(tile_destinations), capacity):
            batch = tile_destinations[offset:offset + capacity]
            packet_number += 1
            yield {
                'mode': mode, 'number': packet_number,
                'sources': tile_sources, 'base': tile_base, 'tile': tile,
                'destinations': batch, 'url': url,
                'indices': np.asarray(indices)[offset:offset + len(batch)],
            }


def run_query(task, block_number, snap_limit_m):
    errors = []
    started = time.perf_counter()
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
        'ok': matrix is not None,
    }
    if matrix is None:
        return task, None, packet, errors
    totals = task['base'][:, None] + np.array(
        matrix['durations'], dtype=float)
    snaps = np.array([
        np.inf if point.get('distance') is None
        else float(point['distance'])
        for point in matrix['destinations']
    ])
    totals[:, snaps > snap_limit_m] = np.inf
    totals[np.isnan(totals)] = np.inf
    return task, totals.min(axis=0), packet, errors


def query_results(tasks, block_number, snap_limit_m, workers):
    if workers == 1:
        for task in tasks:
            yield run_query(task, block_number, snap_limit_m)
        return

    def run(task):
        return run_query(task, block_number, snap_limit_m)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        yield from executor.map(run, tasks)


def process_block(block_number, sources, workers=1):
    started = time.perf_counter()
    result = {
        'number': block_number, 'source_count': len(sources), 'destinations': 0,
        'valid_source_count': 0, 'packets': [], 'errors': [], 'best': {},
        'complete': True,
    }
    snap_limit_m = GRID_SPACING_KM * 2000
    valid_sources = []
    for source in sources:
        source['profiles'] = []
        for mode, url in PROFILES:
            snap = osrm.nearest_distance(source, result['errors'], url)
            if snap is None:
                result['complete'] = False
            elif snap <= snap_limit_m:
                source['profiles'].append(mode)
        if source['profiles']:
            valid_sources.append(source)
    result['valid_source_count'] = len(valid_sources)

    result['coarse_destinations'] = 0
    mode_states = {}
    tasks = []
    for mode, url in PROFILES:
        active = [
            source for source in valid_sources if mode in source['profiles']]
        if not active:
            continue
        if mode == 'pied':
            fine_map = build_destinations(
                active, GRID_LAT_STEP, GRID_LON_STEP, MODE_SPEED_KMH[mode])
            fine = [fine_map[key] for key in sorted(fine_map)]
        else:
            fine_map = {}
            coarse = set()
            for source in active:
                reached = access_coarse_keys(source)
                if reached is None:
                    fine_map.update(build_destinations(
                        [source], GRID_LAT_STEP, GRID_LON_STEP,
                        MODE_SPEED_KMH[mode]))
                else:
                    coarse.update(reached)
                    for point in fine_destinations(
                            reached, ACCESS_LAT_STEP, ACCESS_LON_STEP):
                        fine_map[point[0]] = point
            result['coarse_destinations'] += len(coarse)
            fine = [fine_map[key] for key in sorted(fine_map)]
        result['destinations'] += len(fine)
        mode_states[mode] = {
            'fine': fine, 'best': np.full(len(fine), np.inf),
            'packets': [], 'errors': [], 'complete': True,
        }
        tasks.extend(query_tasks(
            mode, active, fine, snap_limit_m, url, MODE_SPEED_KMH[mode]))

    for task, totals, packet, errors in query_results(
            tasks, block_number, snap_limit_m, workers):
        state = mode_states[task['mode']]
        state['packets'].append(packet)
        state['errors'].extend(errors)
        state['complete'] &= packet['ok']
        if totals is not None:
            indices = task['indices']
            state['best'][indices] = np.minimum(state['best'][indices], totals)

    for state in mode_states.values():
        result['packets'].extend(state['packets'])
        result['errors'].extend(state['errors'])
        result['complete'] &= state['complete']
        for d in np.flatnonzero(state['best'] <= BUDGET_MINUTES * 60):
            key, point_lat, point_lon = state['fine'][d]
            total = float(state['best'][d])
            old = result['best'].get(key)
            if old is None or total < old[0]:
                result['best'][key] = (total, point_lat, point_lon)
    result['elapsed_seconds'] = time.perf_counter() - started
    result['table_seconds'] = sum(packet['seconds'] for packet in result['packets'])
    return result


def estimate(sources, blocks):
    started = time.perf_counter()
    print('MODE estimation (aucune requête OSRM)')
    print('SOURCES_R_POSITIF', sum(map(len, blocks)))
    total_union_points = 0
    for number, block in enumerate(blocks, 1):
        count = len(build_destinations(
            block, COARSE_LAT_STEP, COARSE_LON_STEP))
        total_union_points += count
        print(f'BLOC {number}/{len(blocks)} sources={len(block)} '
              f'destinations_grossieres={count}')
    print('SOMME_DESTINATIONS_PAR_BLOC', total_union_points)
    print('SECONDS', f'{time.perf_counter() - started:.3f}')


def load_checkpoint(path, signature):
    if not os.path.exists(path):
        return {'signature': signature, 'statuses': {}, 'best': {}, 'errors': []}
    with open(path, encoding='utf-8') as checkpoint_file:
        state = json.load(checkpoint_file)
    if state.get('signature') != signature:
        raise ValueError('Checkpoint incompatible avec origine, budget, pas ou sources; refus de le réutiliser.')
    state.setdefault('statuses', {})
    state.setdefault('best', {})
    state.setdefault('errors', [])
    return state


def save_checkpoint(path, state):
    temporary = path + '.tmp'
    with open(temporary, 'w', encoding='utf-8') as checkpoint_file:
        json.dump(state, checkpoint_file, ensure_ascii=False, separators=(',', ':'))
    os.replace(temporary, path)


def merge_best(best, local):
    for key, candidate in local.items():
        old = best.get(key)
        if old is None or candidate[0] < old[0]:
            best[key] = candidate


def write_outputs(best, output_paths, name, lat, lon):
    os.makedirs(os.path.dirname(output_paths['html']), exist_ok=True)
    csv_tmp = f"{output_paths['csv']}.tmp"
    html_tmp = f"{output_paths['html']}.tmp"
    with open(csv_tmp, 'w', encoding='utf-8', newline='') as output_file:
        writer = csv.writer(output_file, lineterminator='\n')
        writer.writerow(['lat', 'lon', 'seconds_totales'])
        for _key, (total, point_lat, point_lon) in sorted(best.items()):
            writer.writerow([
                f'{point_lat:.6f}', f'{point_lon:.6f}', f'{total:.3f}',
            ])
    points = json.dumps([{
        'lat': value[1], 'lon': value[2], 'minutes': value[0] / 60,
    }
                         for value in best.values()], separators=(',', ':')).replace('</', '<\\/')
    with open(HTML_TEMPLATE, encoding='utf-8') as template_file:
        page = template_file.read()
    replacements = {
        '__POINTS__': points,
        'GRID_LAT_STEP': repr(GRID_LAT_STEP),
        'GRID_LON_STEP': repr(GRID_LON_STEP),
        'BUDGET_MINUTES': str(BUDGET_MINUTES),
        'GRID_SPACING_KM': compact_number(GRID_SPACING_KM),
        'ORIGIN_NAME': escape(name),
        'ORIGIN_LAT': repr(lat),
        'ORIGIN_LON': repr(lon),
    }
    for placeholder, value in replacements.items():
        page = page.replace(placeholder, value)
    with open(html_tmp, 'w', encoding='utf-8', newline='\n') as output_file:
        output_file.write(page)
    os.replace(csv_tmp, output_paths['csv'])
    os.replace(html_tmp, output_paths['html'])


def cleanup_temporary_files(output_paths):
    """Remove only files created by this budget/origin run after the map exists."""
    temporary_paths = (
        output_paths['stations'], output_paths['stations_metadata'],
        output_paths['input'], output_paths['input_metadata'],
        output_paths['csv'], output_paths['checkpoint'],
        output_paths['checkpoint'] + '.tmp', output_paths['journal'],
    )
    for path in temporary_paths:
        try:
            os.remove(path)
            print('TEMP_REMOVED', path)
        except FileNotFoundError:
            pass
    try:
        os.rmdir(TEMP_DIR)
        print('TEMP_DIRECTORY_REMOVED', TEMP_DIR)
    except OSError:
        # Keep a nonempty temp directory; it may contain another run's files.
        pass


def run_full(sources, blocks, args, output_paths):
    block_sources = {str(i): [source_key(source) for source in block]
                     for i, block in enumerate(blocks, 1)}
    signature = {
        'script_version': 13,
        'name': args.nom, 'lat': args.lat, 'lon': args.lon,
        'budget_minutes': BUDGET_MINUTES, 'pas_km': GRID_SPACING_KM,
        'pas_grossier_km': COARSE_SPACING_KM,
        'access_pas_km': ACCESS_SPACING_KM,
        'block_sources': block_sources,
    }
    state = load_checkpoint(output_paths['checkpoint'], signature)
    pending = [i for i in range(1, len(blocks) + 1)
               if state['statuses'].get(str(i)) != 'complete']
    errors = list(state['errors'])
    futures = {}
    next_index = 0
    started = time.perf_counter()
    query_workers = args.workers if len(blocks) == 1 else 1

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        for _ in range(min(args.workers, len(pending))):
            block_number = pending[next_index]
            next_index += 1
            futures[executor.submit(process_block, block_number,
                                    blocks[block_number - 1],
                                    query_workers)] = block_number
        while futures:
            done, _ = wait(tuple(futures), return_when=FIRST_COMPLETED)
            for future in sorted(done, key=lambda item: futures[item]):
                block_number = futures.pop(future)
                try:
                    result = future.result()
                except Exception as exc:
                    result = {
                        'number': block_number, 'source_count': len(blocks[block_number - 1]),
                        'destinations': 0, 'coarse_destinations': 0,
                        'valid_source_count': 0, 'packets': [],
                        'errors': [f'bloc={block_number}: {type(exc).__name__}: {exc}'],
                        'best': {}, 'complete': False, 'table_seconds': 0.0,
                    }
                key = str(block_number)
                merge_best(state['best'], {
                    f'{i},{j}': value for (i, j), value in result['best'].items()})
                state['statuses'][key] = 'complete' if result['complete'] else 'incomplete'
                errors.extend(result['errors'])
                state['errors'] = errors
                if result['errors']:
                    with open(output_paths['journal'], 'a', encoding='utf-8') as journal:
                        journal.write(json.dumps({
                            'block': block_number,
                            'status': state['statuses'][key],
                        }, ensure_ascii=False) + '\n')
                        for message in result['errors']:
                            journal.write(json.dumps({'block': block_number, 'message': message},
                                                     ensure_ascii=False) + '\n')
                for packet in result['packets']:
                    print(f'BLOC_REQUETE bloc={block_number} '
                          f'etape={packet["stage"]} paquet={packet["number"]} '
                          f'sources={packet["sources"]} '
                          f'destinations={packet["destinations"]} '
                          f'secondes={packet["seconds"]:.3f} ok={packet["ok"]}', flush=True)
                print(f'BLOC {block_number}/{len(blocks)} sources={result["source_count"]} '
                      f'sources_sur_route={result["valid_source_count"]} '
                      f'destinations_grossieres={result["coarse_destinations"]} '
                      f'destinations_fines={result["destinations"]} '
                      f'duree_table_totale={result["table_seconds"]:.3f}s '
                      f'status={state["statuses"][key]}', flush=True)
                for message in result['errors']:
                    print('ERREUR', message, flush=True)
                save_checkpoint(output_paths['checkpoint'], state)

            for _ in range(len(done)):
                if next_index < len(pending):
                    block_number = pending[next_index]
                    next_index += 1
                    futures[executor.submit(process_block, block_number,
                                            blocks[block_number - 1],
                                            query_workers)] = block_number

    best = {tuple(map(int, key.split(','))): tuple(value)
            for key, value in state['best'].items()}
    write_outputs(best, output_paths, args.nom, args.lat, args.lon)
    if all(status == 'complete' for status in state['statuses'].values()):
        cleanup_temporary_files(output_paths)
    print('BLOCKS_TOTAL', len(blocks), 'BLOCKS_RETRAITES', len(pending))
    print('BLOCKS_INCOMPLETS', sum(status == 'incomplete'
                                   for status in state['statuses'].values()))
    print('ERROR_COUNT', len(errors))
    print('KEPT_POINTS', len(best))
    print('SECONDS', f'{time.perf_counter() - started:.3f}')
    print('OUTPUT_HTML', output_paths['html'])
    print('TEMP_INTERMEDIATES_CLEANED', all(s == 'complete' for s in state['statuses'].values()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--nom', required=True)
    parser.add_argument('--lat', required=True, type=float)
    parser.add_argument('--lon', required=True, type=float)
    parser.add_argument('--mode', choices=('estimation', 'full'), default='estimation')
    parser.add_argument('--workers', type=int, default=1)
    parser.add_argument('--budget', type=int, required=True, metavar='MINUTES', help='budget total en minutes')
    parser.add_argument('--pas', type=float, required=True, metavar='KM', help='pas de la grille en km (défaut : 10)')
    args = parser.parse_args()
    if args.workers < 1:
        parser.error('--workers doit être supérieur ou égal à 1')
    if args.budget <= 0:
        parser.error('--budget doit être un entier strictement positif')
    if not math.isfinite(args.pas) or args.pas <= 0:
        parser.error('--pas doit être un nombre fini strictement positif')
    global BUDGET_MINUTES, GRID_SPACING_KM, GRID_LAT_STEP, GRID_LON_STEP
    global COARSE_SPACING_KM, COARSE_LAT_STEP, COARSE_LON_STEP
    global CAR_ACCESS, ACCESS_KEYS, STATION_ACCESS_ROWS, STOP_TO_STATION
    BUDGET_MINUTES = args.budget
    GRID_SPACING_KM = args.pas
    GRID_LAT_STEP = GRID_SPACING_KM / 111.195
    GRID_LON_STEP = GRID_SPACING_KM / (
        111.195 * math.cos(math.radians(args.lat)))
    COARSE_SPACING_KM = min(
        1.0, max(0.25, GRID_SPACING_KM * 5, BUDGET_MINUTES / 60))
    COARSE_LAT_STEP = COARSE_SPACING_KM / 111.195
    COARSE_LON_STEP = COARSE_SPACING_KM / (
        111.195 * math.cos(math.radians(args.lat)))
    with np.load(osrm.dataset_paths(ACCESS_SPACING_KM)['access']) as access:
        CAR_ACCESS = access['M']
        ACCESS_KEYS = access['keys']
        STATION_ACCESS_ROWS = {
            str(station_id): row
            for row, station_id in enumerate(access['station_ids'])
        }
    STOP_TO_STATION = {
        row['stop_id']: row.get('parent_station') or row['stop_id']
        for row in read_csv(GTFS / 'stops.txt')
    }

    output_paths = paths(args.nom, args.budget, args.pas)
    os.makedirs(TEMP_DIR, exist_ok=True)
    validate_train_input(output_paths, args.nom, args.lat, args.lon, args.budget)
    sources = read_sources(output_paths['input'], args.nom, args.lat, args.lon)
    blocks = source_blocks(sources)
    if args.mode == 'estimation':
        estimate(sources, blocks)
    else:
        run_full(sources, blocks, args, output_paths)


if __name__ == '__main__':
    main()
