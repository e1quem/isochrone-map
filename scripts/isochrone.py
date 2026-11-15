#!/usr/bin/env python3
"""Driving isochrone using OSRM table matrices grouped by source blocks."""
import argparse
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import csv
import json
import math
import os
import time
import urllib.error
import urllib.request
from urllib.parse import quote
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMP_DIR = os.path.join(ROOT, 'data', 'temp')
OSRM = 'http://localhost:5010'
BUDGET_MINUTES = None
GRID_SPACING_KM = None
GRID_LAT_STEP = None
GRID_LON_STEP = None
RETRY_WAITS = (2, 5, 10)



def compact_number(value):
    return f'{value:g}'


def budget_tag(budget):
    if float(budget).is_integer() and int(budget) % 60 == 0:
        return f'{int(budget) // 60}h'
    return f'{compact_number(budget)}min'


def step_tag(step):
    return f'{compact_number(step)}km'


def train_budget_tag(budget):
    return f'{budget // 60}h' if budget % 60 == 0 else f'{budget}min'


def paths(name, budget, step):
    suffix = f'{budget_tag(budget)}_{step_tag(step)}'
    train_path = os.path.join(
        TEMP_DIR, f'resultat_voiture_transports_{name}_{train_budget_tag(budget)}_20270111-20270117.csv')
    station_path = os.path.join(TEMP_DIR, f'stations{name}_{train_budget_tag(budget)}.csv')
    return {
        'input': train_path,
        'input_metadata': train_path + '.meta.json',
        'stations': station_path,
        'stations_metadata': station_path + '.meta.json',
        'csv': os.path.join(TEMP_DIR, f'grille_resultat_{name}_{suffix}.csv'),
        'html': os.path.join(ROOT, 'output', f'MAP_{name}_{suffix}.html'),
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
                minutes = float(row['minutes_totales'])
            except (KeyError, TypeError, ValueError):
                continue
            stop_name = row.get('stop_name', '')
            if stop_name not in grouped or minutes < grouped[stop_name]['minutes']:
                grouped[stop_name] = {
                    'name': stop_name, 'lat': row_lat, 'lon': row_lon,
                    'minutes': minutes,
                }
    grouped.pop(name, None)
    return [{'name': name, 'lat': lat, 'lon': lon, 'minutes': 0.0, 'is_origin': True}] + list(grouped.values())


def validate_train_input(output_paths, name, lat, lon, budget):
    input_path = output_paths['input']
    metadata_path = output_paths['input_metadata']
    if not os.path.isfile(input_path):
        raise FileNotFoundError(
            f'CSV trains correspondant à --budget {budget} min introuvable: {input_path}. '
            f'Exécutez trainSweep.py avec --budget {budget}.')
    if not os.path.isfile(metadata_path):
        raise ValueError(
            f'Métadonnées absentes pour {input_path}; budget non vérifiable. '
            f'Recalculez ce fichier avec trainSweep.py --budget {budget}.')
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


def remaining_minutes(source):
    return BUDGET_MINUTES - source['minutes']


def iter_circle_points(source):
    remaining = remaining_minutes(source)
    if remaining <= 0:
        return
    radius = remaining * 100 / 60.0 # 100 is the speed in kmh
    dlat = radius / 111.195
    dlon = radius / (111.195 * max(0.01, math.cos(math.radians(source['lat']))))
    i0 = math.ceil((source['lat'] - dlat) / GRID_LAT_STEP)
    i1 = math.floor((source['lat'] + dlat) / GRID_LAT_STEP)
    j0 = math.ceil((source['lon'] - dlon) / GRID_LON_STEP)
    j1 = math.floor((source['lon'] + dlon) / GRID_LON_STEP)
    ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing='ij')
    p1 = math.radians(source['lat'])
    p2 = np.radians(ii * GRID_LAT_STEP)
    dp = p2 - p1
    dl = np.radians(jj * GRID_LON_STEP - source['lon'])
    a = np.sin(dp / 2) ** 2 + math.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    mask = (2 * 6371.0088 * np.arcsin(np.minimum(1.0, np.sqrt(a))) < radius) \
        & (ii * GRID_LAT_STEP >= 41.3) & (ii * GRID_LAT_STEP <= 51.1) \
        & (jj * GRID_LON_STEP >= -5.2) & (jj * GRID_LON_STEP <= 9.6)
    for i, j in zip(ii[mask].tolist(), jj[mask].tolist()):
        yield (i, j), i * GRID_LAT_STEP, j * GRID_LON_STEP


def request_json(url, timeout, label, errors, validator=None):
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'IsochroneMap/6.0'})
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    payload = json.load(response)
            except urllib.error.HTTPError as exc:
                body = exc.read().decode('utf-8', errors='replace')
                raise RuntimeError(f'HTTP {exc.code} {exc.reason}: {body}') from exc
            if payload.get('code') != 'Ok':
                raise RuntimeError(json.dumps(payload, ensure_ascii=False))
            if validator is not None:
                problem = validator(payload)
                if problem:
                    raise RuntimeError(problem)
            return payload
        except Exception as exc:
            message = f'{label} tentative {attempt + 1}/4: {type(exc).__name__}: {exc}'
            errors.append(message)
            if attempt < 3:
                time.sleep(RETRY_WAITS[attempt])
    return None


def nearest_distance(source, errors):
    point = quote(f'{source["lon"]:.6f},{source["lat"]:.6f}', safe=',.-')
    def valid(payload):
        waypoints = payload.get('waypoints')
        if not waypoints or waypoints[0].get('distance') is None:
            return 'nearest response has no waypoint distance'
        return None
    payload = request_json(f'{OSRM}/nearest/v1/driving/{point}?number=1', 120,
                           f'nearest source={source["name"]!r}', errors, valid)
    return None if payload is None else float(payload['waypoints'][0]['distance'])


def table_matrix(sources, destinations, errors, block_number, packet_number):
    coordinates = [(source['lon'], source['lat']) for source in sources]
    coordinates.extend((point_lon, point_lat) for _key, point_lat, point_lon in destinations)
    path = quote(';'.join(f'{lon:.6f},{lat:.6f}' for lon, lat in coordinates), safe=',;.-')
    source_ids = ';'.join(str(index) for index in range(len(sources)))
    first_destination = len(sources)
    destination_ids = ';'.join(
        str(index) for index in range(first_destination, first_destination + len(destinations)))
    url = (f'{OSRM}/table/v1/driving/{path}?sources={source_ids}'
           f'&destinations={destination_ids}&annotations=duration')

    def valid(payload):
        durations = payload.get('durations')
        waypoints = payload.get('destinations')
        if (not isinstance(durations, list) or len(durations) != len(sources) or
                any(not isinstance(row, list) or len(row) != len(destinations) for row in durations) or
                not isinstance(waypoints, list) or len(waypoints) != len(destinations)):
            return 'table matrix dimensions or destination waypoints are missing/unexpected'
        return None

    return request_json(url, 600, f'table bloc={block_number} paquet={packet_number}',
                        errors, valid)


def source_key(source):
    return f'{source["name"]}|{source["lat"]:.7f}|{source["lon"]:.7f}|{source["minutes"]:.3f}'


def source_blocks(sources):
    active = sorted((source for source in sources if remaining_minutes(source) > 0),
                    key=lambda source: source['minutes'])
    return [active[offset:offset + 300]
            for offset in range(0, len(active), 300)]


def build_destinations(sources):
    destinations = {}
    for source in sources:
        for key, point_lat, point_lon in iter_circle_points(source):
            destinations[key] = (key, point_lat, point_lon)
    return destinations


def process_block(block_number, sources):
    started = time.perf_counter()
    result = {
        'number': block_number, 'source_count': len(sources), 'destinations': 0,
        'valid_source_count': 0, 'packets': [], 'errors': [], 'best': {},
        'complete': True,
    }
    valid_sources = []
    for source in sources:
        snap = nearest_distance(source, result['errors'])
        if snap is None:
            result['complete'] = False
        elif snap <= 5000:
            valid_sources.append(source)
    result['valid_source_count'] = len(valid_sources)

    # The destination set is the union of every source's individual radius.
    destination_map = build_destinations(valid_sources)
    destinations = [destination_map[key] for key in sorted(destination_map)]
    result['destinations'] = len(destinations)
    if valid_sources:
        packet_capacity = 9000 - len(valid_sources)
        for offset in range(0, len(destinations), packet_capacity):
            packet_number = offset // packet_capacity + 1
            batch = destinations[offset:offset + packet_capacity]
            packet_started = time.perf_counter()
            matrix = table_matrix(valid_sources, batch, result['errors'],
                                  block_number, packet_number)
            packet_seconds = time.perf_counter() - packet_started
            packet = {'number': packet_number, 'destinations': len(batch),
                      'seconds': packet_seconds, 'ok': matrix is not None}
            result['packets'].append(packet)
            if matrix is None:
                result['complete'] = False
                continue
            waypoints = matrix['destinations']
            minutes = np.array([s['minutes'] for s in valid_sources])
            totals = minutes[:, None] + np.array(matrix['durations'], dtype=float) / 60.0
            snaps = np.array([np.inf if w.get('distance') is None else float(w['distance'])
                              for w in waypoints])
            totals[:, snaps > 5000] = np.inf
            totals[np.isnan(totals)] = np.inf
            best_tot = totals.min(axis=0)
            for d in np.flatnonzero(best_tot <= BUDGET_MINUTES):
                key, point_lat, point_lon = batch[d]
                total = float(best_tot[d])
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
        count = len(build_destinations(block))
        total_union_points += count
        print(f'BLOC {number}/{len(blocks)} sources={len(block)} destinations={count}')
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
    with open(output_paths['csv'], 'w', encoding='utf-8', newline='') as output_file:
        writer = csv.writer(output_file, lineterminator='\n')
        writer.writerow(['lat', 'lon', 'minutes_totales'])
        for _key, (total, point_lat, point_lon) in sorted(best.items()):
            writer.writerow([f'{point_lat:.6f}', f'{point_lon:.6f}', f'{total:.2f}'])
    points = json.dumps([{'lat': value[1], 'lon': value[2], 'minutes': value[0]}
                         for value in best.values()], separators=(',', ':')).replace('</', '<\\/')
    colors = ['#176b45', '#238b4b', '#48a64f', '#79b34a', '#aab63d',
              '#d0b334', '#e2a02d', '#e7802a', '#df5c35', '#c9363d']
    labels = [f'{start}–{min(start + 30, BUDGET_MINUTES)} min'
              for start in range(0, BUDGET_MINUTES, 30)]
    page = '''<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Isochrone ORIGIN_NAME — DURATION h</title><link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"><style>html,body,#map{height:100%;margin:0}.legend{padding:9px 11px;background:#ffffffed;border-radius:8px;box-shadow:0 1px 8px #0003;line-height:1.5;font:12px system-ui,sans-serif}.legend i{display:inline-block;width:12px;height:12px;margin-right:6px;border-radius:2px}.title{position:absolute;z-index:1000;top:12px;left:58px;padding:10px 13px;background:#ffffffed;border-radius:8px;font:600 14px system-ui,sans-serif;box-shadow:0 1px 8px #0003}</style></head><body><div id="map"></div><div class="title">Isochrone voiture + transports — DURATION h</div><script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script><script>const points=__POINTS__;const colors=__COLORS__;const labels=__LABELS__;const halfLat=GRID_LAT_STEP/2;const halfLon=GRID_LON_STEP/2;const map=L.map('map',{preferCanvas:true}).setView([ORIGIN_LAT,ORIGIN_LON],6);L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; OpenStreetMap'}).addTo(map);const renderer=L.canvas({padding:.25});const bounds=[];for(const p of points){const b=Math.min(colors.length-1,Math.floor(p.minutes/30));L.rectangle([[p.lat-halfLat,p.lon-halfLon],[p.lat+halfLat,p.lon+halfLon]],{renderer,color:colors[b],weight:0,opacity:0,fillColor:colors[b],fillOpacity:.72}).bindPopup('Temps total : '+p.minutes.toFixed(1)+' min').addTo(map);bounds.push([p.lat,p.lon]);}L.marker([ORIGIN_LAT,ORIGIN_LON]).bindPopup('<b>ORIGIN_NAME</b><br>Origine').addTo(map);bounds.push([ORIGIN_LAT,ORIGIN_LON]);if(bounds.length)map.fitBounds(bounds,{padding:[20,20]});const c=L.control({position:'bottomright'});c.onAdd=()=>{const d=L.DomUtil.create('div','legend');d.innerHTML='<b>Temps total</b><br>'+labels.map((x,i)=>'<i style="background:'+colors[i]+'"></i>'+x).join('<br>');return d};c.addTo(map);</script></body></html>'''
    duration_hours = compact_number(BUDGET_MINUTES / 60)
    page = page.replace('__POINTS__', points)
    page = page.replace('__COLORS__', json.dumps(colors))
    page = page.replace('__LABELS__', json.dumps(labels, ensure_ascii=False))
    page = page.replace('GRID_LAT_STEP', repr(GRID_LAT_STEP)).replace('GRID_LON_STEP', repr(GRID_LON_STEP))
    page = page.replace('DURATION', duration_hours)
    page = page.replace('ORIGIN_NAME', name.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))
    page = page.replace('ORIGIN_LAT', repr(lat)).replace('ORIGIN_LON', repr(lon))
    with open(output_paths['html'], 'w', encoding='utf-8', newline='\n') as output_file:
        output_file.write(page)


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
    checkpoint_exists = os.path.exists(output_paths['checkpoint'])
    for output_key in ('csv', 'html'):
        if os.path.exists(output_paths[output_key]) and not checkpoint_exists:
            raise FileExistsError(f'Refusing to overwrite existing file: {output_paths[output_key]}')
    block_sources = {str(i): [source_key(source) for source in block]
                     for i, block in enumerate(blocks, 1)}
    signature = {
        'script_version': 6,
        'name': args.nom, 'lat': args.lat, 'lon': args.lon,
        'budget_minutes': BUDGET_MINUTES, 'pas_km': GRID_SPACING_KM,
        'block_sources': block_sources,
    }
    state = load_checkpoint(output_paths['checkpoint'], signature)
    pending = [i for i in range(1, len(blocks) + 1)
               if state['statuses'].get(str(i)) != 'complete']
    errors = list(state['errors'])
    futures = {}
    next_index = 0
    started = time.perf_counter()

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        for _ in range(min(args.workers, len(pending))):
            block_number = pending[next_index]
            next_index += 1
            futures[executor.submit(process_block, block_number,
                                    blocks[block_number - 1])] = block_number
        while futures:
            done, _ = wait(tuple(futures), return_when=FIRST_COMPLETED)
            for future in sorted(done, key=lambda item: futures[item]):
                block_number = futures.pop(future)
                try:
                    result = future.result()
                except Exception as exc:
                    result = {
                        'number': block_number, 'source_count': len(blocks[block_number - 1]),
                        'destinations': 0, 'valid_source_count': 0, 'packets': [],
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
                    print(f'BLOC_REQUETE bloc={block_number} paquet={packet["number"]} '
                          f'destinations={packet["destinations"]} '
                          f'secondes={packet["seconds"]:.3f} ok={packet["ok"]}', flush=True)
                print(f'BLOC {block_number}/{len(blocks)} sources={result["source_count"]} '
                      f'sources_sur_route={result["valid_source_count"]} '
                      f'destinations={result["destinations"]} '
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
                                            blocks[block_number - 1])] = block_number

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
    BUDGET_MINUTES = args.budget
    GRID_SPACING_KM = args.pas
    GRID_LAT_STEP = GRID_SPACING_KM / 111.195
    GRID_LON_STEP = GRID_SPACING_KM / (
        111.195 * math.cos(math.radians(48.584972694523586)))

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
