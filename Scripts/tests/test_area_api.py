"""HTTP tests of the area-analysis API through the dashboard's front door (http://127.0.0.1:8080).
Run: Scripts/tests/py.sh Scripts/tests/test_area_api.py   (PASS/FAIL rows also go to Data/_verify/area_analysis_tests.csv)"""
import os, sys, csv, json, io, time, zipfile, urllib.request, urllib.error
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
B = 'http://127.0.0.1:8080'
RES = []
def check(t, what, ok, detail):
    RES.append([time.strftime('%Y-%m-%d %H:%M'), t, what, 'PASS' if ok else 'FAIL', detail]); print(f"{'PASS' if ok else 'FAIL'}  {t}  {what}: {detail}")
def get(path, raw=False):
    with urllib.request.urlopen(B + path, timeout=90) as r: b = r.read(); return (r.status, dict(r.headers), b) if raw else json.loads(b)
def post(path, body, raw=False):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=90) as r: b = r.read(); return r.status, (b if raw else json.loads(b)), dict(r.headers)
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b'{}'), {}
box = lambda x0, y0, x1, y1: {'type': 'Polygon', 'coordinates': [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}

A = get('/api/areas'); check('A1', '/api/areas lists ready-made areas', len(A) >= 80 and all('area_id' in a for a in A), f'{len(A)} areas')
t = time.time(); ex = get('/api/area?id=port:boston'); dt = time.time() - t
check('A2', '/api/area?id= (precomputed) is fast and complete', dt < 3 and ex['whales'] and ex['geometry'] and ex['rank'], f'{dt:.2f} s, rank {ex["rank"]}')
hits = get('/api/area_at?lon=-70.3&lat=41.85'); ids = [h['area_id'] for h in hits]
check('A3', '/api/area_at inside Cape Cod Bay (and never the whole-domain area)', 'sma:cape-cod-bay' in ids and not any(i.startswith('all:') for i in ids), ', '.join(ids[:6]))
alld = get('/api/area?id=all:model-domain')
sh = [m['share_of_model_pct'] for m in alld['whales']['monthly'] if m['share_of_model_pct'] is not None]
check('A12', 'all modelled waters: 100% of modelled whales every month; not in the rank pool', all(abs(x - 100) < 0.05 for x in sh) and alld['rank'] is None,
      f"shares {min(sh)}-{max(sh)}, rank {alld['rank']}")
t = time.time(); st, dr, _ = post('/api/area', {'geometry': box(-70.6, 41.8, -70.0, 42.2), 'name': 'Test box'}); dt = time.time() - t
check('A4', 'POST /api/area with a drawn rectangle', st == 200 and dr['area']['name'] == 'Test box' and dr['whales'] and dr['summary'], f'{st}, {dt:.1f} s')
st, er, _ = post('/api/area', {'geometry': box(-70, 41, -69.995, 41.004)}); check('A5', 'too-small shape -> 400 with a clear message', st == 400 and 'km' in er.get('detail', ''), f"{st} {er.get('detail')}")
st, er, _ = post('/api/area', {'geometry': {'type': 'Point', 'coordinates': [-70, 41]}}); check('A6', 'not a polygon -> 400', st == 400, f"{st} {er.get('detail')}")
st, er, _ = post('/api/area', {'geometry': box(-70.6, 41.8, -70.0, 42.2), 'name': '<script>alert(1)</script>'})
check('A7', 'area name is sanitised', st == 200 and '<' not in er['area']['name'], repr(er['area']['name']))
s, h, b = get('/api/area/bundle?id=sma:cape-cod-bay', raw=True); z = zipfile.ZipFile(io.BytesIO(b)); names = set(z.namelist())
need = {'area.geojson', 'results.json', 'summary.txt', 'README.txt', 'monthly_results.csv', 'overlap.csv', 'sightings_by_year.csv', 'temperature_by_water_year.csv'}
rows = list(csv.reader(io.StringIO(z.read('monthly_results.csv').decode())))
check('A8', 'GET bundle: zip with all files; 12 monthly rows', s == 200 and need <= names and len(rows) == 13 and 'zip' in h.get('content-type', h.get('Content-Type', '')), f"{sorted(names)}; {len(rows) - 1} rows")
st, b, h = post('/api/area/bundle', {'geometry': box(-70.6, 41.8, -70.0, 42.2), 'name': 'Test box'}, raw=True)
check('A9', 'POST bundle for a drawn shape', st == 200 and zipfile.ZipFile(io.BytesIO(b)).testzip() is None, f'{st}, {len(b)} bytes')
s, h, b = get('/report?area=port:boston', raw=True); check('A10', '/report page served', s == 200 and b'area_render.js' in b, f'{s}, {len(b)} bytes')
same = get('/api/area?id=sma:cape-cod-bay'); st, fresh, _ = post('/api/area', {'geometry': same['geometry']})
d = max(abs((a['expected'] or 0) - (b['expected'] or 0)) / max(b['expected'] or 1e-9, 1e-9) for a, b in zip(same['whales']['monthly'], fresh['whales']['monthly']) if (b['expected'] or 0) > 1)
check('A11', 'drawing a ready-made area (simplified outline) gives nearly the same whales', d < 0.02, f'max rel diff {100 * d:.2f}% (display outline simplified to 0.001°)')
with open(ROOT + '/Data/_verify/area_analysis_tests.csv', 'a', newline='') as fh: csv.writer(fh).writerows(RES)
nf = sum(r[3] == 'FAIL' for r in RES); print(f'{len(RES)} checks, {nf} failed'); sys.exit(1 if nf else 0)
