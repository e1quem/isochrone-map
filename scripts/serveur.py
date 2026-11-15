import os, re, sys, json, csv, time, urllib.request
from urllib.parse import urlparse, parse_qs
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import trainSweep as ts
import train_matrix as tm
import trajet as tj

CACHE = os.path.join(ROOT, 'data', 'cache')
OSRM = 'http://localhost:5010'
LS = 5 / 111.195
t0 = time.time()
v = np.load(os.path.join(CACHE, 'matrice_inv_5km.npz'))
V, KEYS = v['matrix'], np.asarray(v['keys'])
vid = [str(x) for x in v['station_ids']]
m = np.load(os.path.join(CACHE, 'matrice_5km.npz'))
M = m['matrix']
mi = np.array([{str(s): k for k, s in enumerate(m['station_ids'])}[s] for s in vid])
t = np.load(os.path.join(CACHE, 'trainmat.npz'))
ti = np.array([{str(s): k for k, s in enumerate(t['ids'])}[s] for s in vid])
T = np.asarray(t['train'], dtype=np.float64)[np.ix_(ti, ti)]
OK_O = np.isfinite(V).any(axis=1)
OK_D = np.isfinite(M).any(axis=0)
print('matrices', round(time.time() - t0, 1), 's', flush=True)
stops, stop_station, station_info, days, transfers = tm.load_network()
headsign = {}
with open(os.path.join(ts.GTFS, 'trips.txt'), encoding='utf-8-sig', newline='') as f:
    for r in csv.DictReader(f):
        headsign[r['trip_id']] = r['trip_headsign']
print('pret', round(time.time() - t0, 1), 's', flush=True)
import math
_LO = 5 / (111.195 * math.cos(math.radians(48.584972694523586)))
_k = np.load(os.path.join(CACHE, 'full_5km_keys.npz'))
OK_KEYS, DK_KEYS = _k['origin_keys'], _k['destination_keys']
_corse = lambda k: (k[:, 0] * LS < 43.1) & (k[:, 1] * _LO > 8.4)
CORSE_O = _corse(OK_KEYS)
LMAX = 800
_cp = os.path.join(CACHE, 'count_5km.npy')
if os.path.exists(_cp):
    COUNT = np.load(_cp)
else:
    _F = np.load(os.path.join(CACHE, 'full_5km.npy'), mmap_mode='r')
    _dsel = ~_corse(DK_KEYS)
    _n = len(OK_KEYS)
    COUNT = np.zeros((_n, LMAX + 1), dtype=np.uint16)
    for _a in range(0, _n, 500):
        _b = min(_a + 500, _n)
        _blk = np.asarray(_F[_a:_b][:, _dsel]).astype(np.int32)
        _blk = np.minimum(_blk, LMAX + 1)
        _idx = (np.arange(_b - _a)[:, None] * (LMAX + 2) + _blk).ravel()
        _h = np.bincount(_idx, minlength=(_b - _a) * (LMAX + 2)).reshape(_b - _a, LMAX + 2)[:, :LMAX + 1]
        COUNT[_a:_b] = np.cumsum(_h, axis=1)
    np.save(_cp, COUNT)
print('comptage pret', round(time.time() - t0, 1), 's', flush=True)

def snap(mask, lat, lon):
    import math
    lo = 5 / (111.195 * math.cos(math.radians(48.584972694523586)))
    i0, j0 = round(lat / LS), round(lon / lo)
    idx = np.flatnonzero(mask)
    return int(idx[np.argmin((KEYS[idx, 0] - i0) ** 2 + (KEYS[idx, 1] - j0) ** 2)])

def osrm(a, b):
    u = f'{OSRM}/route/v1/driving/{a[1]:.6f},{a[0]:.6f};{b[1]:.6f},{b[0]:.6f}?overview=simplified&geometries=geojson'
    r = json.load(urllib.request.urlopen(u, timeout=60))['routes'][0]
    km, mn = r['distance'] / 1000, r['duration'] / 60
    return {'type': 'car', 'coords': [[y, x] for x, y in r['geometry']['coordinates']],
            'km': round(km, 1), 'min': round(mn, 1), 'kmh': round(km / mn * 60) if mn else 0}

def table_min(src, dst):
    pts = src + dst
    path = ';'.join(f'{lon:.6f},{lat:.6f}' for lat, lon in pts)
    s = ';'.join(map(str, range(len(src))))
    dd = ';'.join(map(str, range(len(src), len(pts))))
    u = f'{OSRM}/table/v1/driving/{path}?sources={s}&destinations={dd}&annotations=duration'
    r = json.load(urllib.request.urlopen(u, timeout=60))
    return np.array([[np.inf if x is None else x / 60 for x in row] for row in r['durations']])

def sc(sid):
    r = station_info[sid]
    return (float(r['stop_lat']), float(r['stop_lon']))

def itineraire(olat, olon, dlat, dlon):
    o, d = snap(OK_O, olat, olon), snap(OK_D, dlat, dlon)
    cand = V[o].astype(np.float64)[:, None] + T
    bg = np.argmin(cand, axis=0)
    total = cand[bg, np.arange(len(vid))] + M[mi, d].astype(np.float64)
    top = np.argsort(total)[:60]
    Hs = sorted(set(top.tolist()) | set(np.argsort(M[mi, d])[:15].tolist()))
    Gs = sorted(set(bg[top].tolist()) | set(np.argsort(V[o])[:15].tolist()))
    vr = table_min([(olat, olon)], [sc(vid[x]) for x in Gs])[0]
    mr = table_min([sc(vid[x]) for x in Hs], [(dlat, dlon)])[:, 0]
    sub = vr[:, None] + T[np.ix_(Gs, Hs)] + mr[None, :]
    a, b = np.unravel_index(np.argmin(sub), sub.shape)
    g, h, tot = Gs[a], Hs[b], float(sub[a, b])
    try:
        direct = osrm((olat, olon), (dlat, dlon))
    except Exception:
        direct = None
    if direct and (not np.isfinite(tot) or g == h or direct['min'] <= tot):
        return {'mode': 'car', 'total': direct['min'], 'legs': [direct]}
    if not np.isfinite(tot):
        return {'error': 'Aucun trajet trouvé.'}
    G, H = vid[g], vid[h]
    limit_s = T[g, h] * 60 + 1
    best = None
    for date, trips, departures in days:
        for dep0, trip0, idx0, _s in departures.get(G, ()):
            res = tj.run(G, H, dep0, trip0, idx0, trips, departures, transfers, stop_station, limit_s)
            if res is not None and res[0] < limit_s:
                limit_s = res[0]
                best = (res, date, trips)
    if best is None:
        return {'error': 'Détail du train introuvable.'}
    (elapsed, stop, pred), date, trips = best
    raw = []
    while pred[stop] is not None:
        trip, bp, ap_, frm = pred[stop]
        raw.append((trip, bp, ap_))
        if frm is None:
            break
        stop = frm
    raw.reverse()
    legs = [osrm((olat, olon), sc(G))]
    for trip, bp, ap_ in raw:
        seq, rtype = trips[trip]
        a, b = seq[bp], seq[ap_]
        legs.append({'type': 'train', 'num': headsign.get(trip, '?'), 'rtype': rtype,
                     'from': stops[a[0]]['stop_name'], 'to': stops[b[0]]['stop_name'],
                     'dep': tj.hhmm(a[2]), 'arr': tj.hhmm(b[1]), 'min': round((b[1] - a[2]) / 60),
                     'coords': [[float(stops[a[0]]['stop_lat']), float(stops[a[0]]['stop_lon'])],
                                [float(stops[b[0]]['stop_lat']), float(stops[b[0]]['stop_lon'])]]})
    legs.append(osrm(sc(H), (dlat, dlon)))
    return {'mode': 'train', 'total': round(tot, 1), 'jour': date.isoformat(), 'legs': legs}

class H(SimpleHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == '/api/optimum':
            try:
                L = max(0, min(LMAX, int(float(parse_qs(u.query)['max'][0]))))
                c = COUNT[:, L].astype(np.int64)
                c[CORSE_O] = -1
                o = int(np.argmax(c))
                out = {'lat': float(OK_KEYS[o][0] * LS), 'lon': float(OK_KEYS[o][1] * _LO), 'count': int(c[o])}
            except Exception as e:
                out = {'error': str(e)}
            body = json.dumps(out).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path == '/api/itineraire':
            q = {k: float(x[0]) for k, x in parse_qs(u.query).items()}
            try:
                out = itineraire(q['olat'], q['olon'], q['dlat'], q['dlon'])
            except Exception as e:
                out = {'error': str(e)}
            body = json.dumps(out, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def send_head(self):
        rng = self.headers.get('Range')
        path = self.translate_path(self.path)
        self._left = None
        if not rng or not os.path.isfile(path):
            return super().send_head()
        mm = re.match(r'bytes=(\d+)-(\d*)', rng)
        size = os.path.getsize(path)
        a = int(mm.group(1))
        b = min(int(mm.group(2)) if mm.group(2) else size - 1, size - 1)
        f = open(path, 'rb')
        f.seek(a)
        self.send_response(206)
        self.send_header('Content-Type', self.guess_type(path))
        self.send_header('Content-Range', 'bytes %d-%d/%d' % (a, b, size))
        self.send_header('Content-Length', str(b - a + 1))
        self.send_header('Accept-Ranges', 'bytes')
        self.end_headers()
        self._left = b - a + 1
        return f

    def copyfile(self, source, outputfile):
        left = self._left
        if left is None:
            return super().copyfile(source, outputfile)
        while left > 0:
            chunk = source.read(min(65536, left))
            if not chunk:
                break
            outputfile.write(chunk)
            left -= len(chunk)

os.chdir(ROOT)
ThreadingHTTPServer(('', 8000), H).serve_forever()
