#!/usr/bin/env python3
"""Detail of the fastest train journey between two stations (GTFS, 7 days)."""
import argparse
import csv
import heapq
import os
import sys
import time

import numpy as np
import trainSweep as ts
import train_matrix as tm


def hhmm(s):
    h, m = divmod(int(s) // 60, 60)
    return f'{h % 24:02d}:{m:02d}' + (f' (+{h // 24}j)' if h >= 24 else '')


def find_station(query, ids, station_info):
    q = ts.normalized(query)
    names = {s: ts.normalized(station_info.get(s, {}).get('stop_name', '')) for s in ids}
    exact = [s for s in ids if names[s] == q]
    return exact or [s for s in ids if q in names[s]]


def run(g, h, dep0, trip0, idx0, trips, departures, transfers, stop_station, limit_s):
    seq0 = trips[trip0][0]
    start = seq0[idx0][0]
    dist, pred, board, heap = {start: dep0}, {start: None}, {trip0: idx0}, []
    heapq.heappush(heap, (dep0, start))
    for j in range(idx0 + 1, len(seq0)):
        s, arr, _ = seq0[j]
        if s not in dist or arr < dist[s]:
            dist[s] = arr
            pred[s] = (trip0, idx0, j, None)
            heapq.heappush(heap, (arr, s))
    while heap:
        arrival, stop = heapq.heappop(heap)
        if arrival != dist.get(stop):
            continue
        if arrival - dep0 >= limit_s:
            return None
        if stop_station[stop] == h and pred[stop] is not None:
            return arrival - dep0, stop, pred
        for nxt, tsec in transfers.get(stop_station[stop], {}).items():
            ready = arrival + tsec
            options = departures.get(nxt, ())
            lo, hi = 0, len(options)
            while lo < hi:
                mid = (lo + hi) // 2
                if options[mid][0] < ready:
                    lo = mid + 1
                else:
                    hi = mid
            for k in range(lo, len(options)):
                _d, ntrip, index, _b = options[k]
                seq = trips[ntrip][0]
                limit = board.get(ntrip, len(seq))
                if index >= limit:
                    continue
                board[ntrip] = index
                for pos in range(index + 1, min(limit, len(seq) - 1) + 1):
                    ns, narr, _ = seq[pos]
                    if ns not in dist or narr < dist[ns]:
                        dist[ns] = narr
                        pred[ns] = (ntrip, index, pos, stop)
                        heapq.heappush(heap, (narr, ns))
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--depart', required=True)
    ap.add_argument('--arrivee', required=True)
    args = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    d = np.load(os.path.join(root, 'data', 'cache', 'trainmat.npz'))
    ids = [str(x) for x in d['ids']]
    started = time.perf_counter()
    stops, stop_station, station_info, days, transfers = tm.load_network()
    print('RESEAU', f'{time.perf_counter() - started:.1f}s', flush=True)
    cands = []
    for label, q in (('depart', args.depart), ('arrivee', args.arrivee)):
        c = find_station(q, ids, station_info)
        if len(c) != 1:
            print(label, 'candidats:', [(s, station_info[s].get('stop_name')) for s in c][:15])
            sys.exit('Précise le nom, ou passe un identifiant StopArea exact.')
        cands.append(c[0])
    g, h = cands
    expected = float(d['train'][ids.index(g), ids.index(h)])
    print('DEPART', g, station_info[g].get('stop_name'))
    print('ARRIVEE', h, station_info[h].get('stop_name'))
    print('MATRICE_MIN', expected)

    headsign = {}
    with open(os.path.join(ts.GTFS, 'trips.txt'), encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            headsign[r['trip_id']] = r['trip_headsign']

    limit_s = expected * 60 + 1 if np.isfinite(expected) else 86400
    best = None
    for date, trips, departures in days:
        t0 = time.perf_counter()
        for dep0, trip0, idx0, _s in departures.get(g, ()):
            res = run(g, h, dep0, trip0, idx0, trips, departures, transfers,
                      stop_station, limit_s)
            if res is not None and res[0] < limit_s:
                limit_s = res[0]
                best = (res, date, trips, dep0)
        print('JOUR', date.isoformat(), f'{time.perf_counter() - t0:.1f}s', flush=True)
    if best is None:
        sys.exit('Aucun trajet trouvé sous la durée de la matrice.')
    (elapsed, stop, pred), date, trips, dep0 = best
    legs = []
    while pred[stop] is not None:
        trip, bp, ap_, frm = pred[stop]
        legs.append((trip, bp, ap_))
        if frm is None:
            break
        stop = frm
    legs.reverse()
    print('TROUVE_MIN', round(elapsed / 60, 2), 'jour', date.isoformat())
    for trip, bp, ap_ in legs:
        seq, rtype = trips[trip]
        a, b = seq[bp], seq[ap_]
        print(f"train {headsign.get(trip, '?')} (type {rtype}) | "
              f"{stops[a[0]]['stop_name']} {hhmm(a[2])} -> {stops[b[0]]['stop_name']} {hhmm(b[1])} "
              f"| {round((b[1] - a[2]) / 60)} min")


if __name__ == '__main__':
    main()
