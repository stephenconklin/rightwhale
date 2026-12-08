"""HTTP tests of the area-analysis API through the dashboard's front door (http://127.0.0.1:8080).
Run: Scripts/tests/py.sh Scripts/tests/test_area_api.py   (PASS/FAIL rows also go to Data/_verify/area_analysis_tests.csv)"""
import os, sys, csv, json, io, time, zipfile, urllib.request, urllib.error, urllib.parse
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
B = 'http://127.0.0.1:8080'
RES = []
OUTCSV = ROOT + '/Data/_verify/area_analysis_tests.csv'
def check(t, what, ok, detail):
    row = [time.strftime('%Y-%m-%d %H:%M'), t, what, 'PASS' if ok else 'FAIL', detail]; RES.append(row)
    with open(OUTCSV, 'a', newline='') as fh: csv.writer(fh).writerow(row)          # written at once (TEST-02)
    print(f"{'PASS' if ok else 'FAIL'}  {t}  {what}: {detail}")
class section:
    """An exception in one test is recorded as a FAIL; the next tests still run (TEST-02)."""
    def __init__(self, name): self.name = name
    def __enter__(self): return self
    def __exit__(self, et, e, tb):
        if et is None: return False
        check(self.name, 'test raised an error', False, f'{et.__name__}: {str(e)[:200]}'); return True
def _json(b):
    try: return json.loads(b or b'{}')
    except ValueError: return {'detail': 'not JSON: ' + b[:80].decode('utf-8', 'replace')}
def get(path, raw=False):
    """(GET) JSON, or (status, headers, bytes) when raw; an HTTP error returns its status instead of raising (TEST-02)."""
    try:
        with urllib.request.urlopen(B + path, timeout=90) as r: b = r.read(); return (r.status, dict(r.headers), b) if raw else _json(b)
    except urllib.error.HTTPError as e:
        b = e.read(); return (e.code, dict(e.headers), b) if raw else {'_status': e.code, **_json(b)}
def post(path, body, raw=False):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(B + path, data=data, headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=90) as r: b = r.read(); return r.status, (b if raw else _json(b)), dict(r.headers)
    except urllib.error.HTTPError as e: return e.code, _json(e.read()), {}
box = lambda x0, y0, x1, y1: {'type': 'Polygon', 'coordinates': [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}

with section('A1'):
    A = get('/api/areas'); check('A1', '/api/areas lists ready-made areas', len(A) >= 80 and all('area_id' in a for a in A), f'{len(A)} areas')
with section('A2'):
    t = time.time(); ex = get('/api/area?id=port:boston'); dt = time.time() - t
    check('A2', '/api/area?id= (precomputed) is fast and complete', dt < 3 and ex['whales'] and ex['geometry'] and ex['rank'], f'{dt:.2f} s, rank {ex["rank"]}')
with section('A3'):
    hits = get('/api/area_at?lon=-70.3&lat=41.85'); ids = [h['area_id'] for h in hits]
    check('A3', '/api/area_at inside Cape Cod Bay (and never the whole-domain area)', 'sma:cape-cod-bay' in ids and not any(i.startswith('all:') for i in ids), ', '.join(ids[:6]))
with section('A12'):
    alld = get('/api/area?id=all:model-domain')
    sh = [m['share_of_model_pct'] for m in alld['whales']['monthly'] if m['share_of_model_pct'] is not None]
    check('A12', 'all modeled waters: 100% of modeled whales every month; not in the rank pool', all(abs(x - 100) < 0.05 for x in sh) and alld['rank'] is None,
          f"shares {min(sh)}-{max(sh)}, rank {alld['rank']}")
with section('A4'):
    t = time.time(); st, dr, _ = post('/api/area', {'geometry': box(-70.6, 41.8, -70.0, 42.2), 'name': 'Test box'}); dt = time.time() - t
    check('A4', 'POST /api/area with a drawn rectangle', st == 200 and dr['area']['name'] == 'Test box' and dr['whales'] and dr['summary'], f'{st}, {dt:.1f} s')
with section('A5'):
    st, er, _ = post('/api/area', {'geometry': box(-70, 41, -69.995, 41.004)}); check('A5', 'too-small shape -> 400 with a clear message', st == 400 and 'km' in er.get('detail', ''), f"{st} {er.get('detail')}")
with section('A6'):
    st, er, _ = post('/api/area', {'geometry': {'type': 'Point', 'coordinates': [-70, 41]}}); check('A6', 'not a polygon -> 400', st == 400, f"{st} {er.get('detail')}")
with section('A7'):
    st, er, _ = post('/api/area', {'geometry': box(-70.6, 41.8, -70.0, 42.2), 'name': '<script>alert(1)</script>'})
    check('A7', 'area name is sanitised', st == 200 and '<' not in er['area']['name'], repr(er['area']['name']))
with section('A8'):
    s, h, b = get('/api/area/bundle?id=sma:cape-cod-bay', raw=True); z = zipfile.ZipFile(io.BytesIO(b)); names = set(z.namelist())
    need = {'area.geojson', 'results.json', 'summary.txt', 'README.txt', 'monthly_results.csv', 'overlap.csv', 'sightings_by_year.csv', 'temperature_by_water_year.csv'}
    rows = list(csv.reader(io.StringIO(z.read('monthly_results.csv').decode())))
    check('A8', 'GET bundle: zip with all files; 12 monthly rows', s == 200 and need <= names and len(rows) == 13 and 'zip' in h.get('content-type', h.get('Content-Type', '')), f"{sorted(names)}; {len(rows) - 1} rows")
with section('A9'):
    st, b, h = post('/api/area/bundle', {'geometry': box(-70.6, 41.8, -70.0, 42.2), 'name': 'Test box'}, raw=True)
    check('A9', 'POST bundle for a drawn shape', st == 200 and zipfile.ZipFile(io.BytesIO(b)).testzip() is None, f'{st}, {len(b)} bytes')
with section('A10'):
    s, h, b = get('/report?area=port:boston', raw=True); check('A10', '/report page served', s == 200 and b'area_render.js' in b, f'{s}, {len(b)} bytes')
with section('A11'):
    same = get('/api/area?id=sma:cape-cod-bay'); st, fresh, _ = post('/api/area', {'geometry': same['geometry']})
    d = max(abs((a['expected'] or 0) - (b['expected'] or 0)) / max(b['expected'] or 1e-9, 1e-9) for a, b in zip(same['whales']['monthly'], fresh['whales']['monthly']) if (b['expected'] or 0) > 1)
    check('A11', 'drawing a ready-made area (simplified outline) gives nearly the same whales', d < 0.02, f'max rel diff {100 * d:.2f}% (display outline simplified to 0.001°)')
with section('A13'):
    # A13 every ready-made area loads (API-04) and A14 no overlap share above 100% (API-06)
    bad, over = [], []
    for a in A:
        r = get('/api/area?id=' + urllib.parse.quote(a['area_id']))
        if '_status' in r or 'area' not in r: bad.append(a['area_id']); continue
        over += [(a['area_id'], o['name'], o['pct_of_area']) for o in r.get('overlap') or [] if (o['pct_of_area'] or 0) > 100.0]
    check('A13', 'every area in /api/areas opens (no 404)', not bad, f'{len(A) - len(bad)} of {len(A)}; failing: {bad[:5]}')
with section('A14'):
    check('A14', 'no overlap share above 100% in any ready-made area', not over, f'{len(over)} rows: {over[:3]}')
with section('A15'):
    # A15 malformed drawn shapes -> 400, never 500 (API-07, SEC-02)
    cases = {'longitude out of range (1e6)': {'geometry': {'type': 'Polygon', 'coordinates': [[[-1e6, 41], [1e6, 41], [1e6, 42], [-1e6, 41]]]}},
             'latitude above 90': {'geometry': {'type': 'Polygon', 'coordinates': [[[-70, 41], [-69, 41], [-69, 95], [-70, 41]]]}},
             'coordinates not an array': {'geometry': {'type': 'Polygon', 'coordinates': 'x'}},
             'two-point ring': {'geometry': {'type': 'Polygon', 'coordinates': [[[-70, 41], [-69, 41]]]}},
             'geometry not an object': {'geometry': 'x'},
             'string coordinate': {'geometry': {'type': 'Polygon', 'coordinates': [[[-70, 41], ['a', 41], [-69, 42], [-70, 41]]]}},
             'MultiPolygon with an empty polygon': {'geometry': {'type': 'MultiPolygon', 'coordinates': [[]]}}}
    res15 = {k: post('/api/area', v)[0] for k, v in cases.items()}
    check('A15', 'malformed drawn shapes -> 400 (never 500)', all(s == 400 for s in res15.values()), ', '.join(f'{k}: {s}' for k, s in res15.items()))

with section('A16'):
    # A16 'Show cells used' (/api/area_cells) lists exactly the cells the analysis counted: same number of cells and
    # sum of fractions x 25 km2 = the result's ocean km2, for ready-made areas (stored by s35) and a drawn box (A4)
    wind = next(a['area_id'] for a in get('/api/areas') if a['area_id'].startswith('wind:') and a['on_grid'])
    bad16 = []
    for aid in ('sma:cape-cod-bay', 'port:boston', 'ch:unit-1-northeastern-u-s-foraging-area', wind):
        r, c = get('/api/area?id=' + aid), get('/api/area_cells?id=' + aid)
        if r.get('_status') or c.get('_status'): bad16.append(f"{aid}: {r.get('_status')} {c.get('_status')}"); continue
        fs = [x['properties']['f'] for x in c['features']]
        ok = (c['n_cells'] == r['area']['n_cells'] == len(fs) and abs(c['cells_sum'] * 25 - r['area']['ocean_km2']) < 0.2
              and all(0 < f <= 1 for f in fs) and (aid != 'port:boston' or min(fs) > 0.999))   # port: whole cells only (no reprojection slivers, MIN_F)
        if not ok: bad16.append(f"{aid}: {c['n_cells']} vs {r['area']['n_cells']} cells, {c['cells_sum'] * 25:.1f} vs {r['area']['ocean_km2']} km2")
    st, dc, _ = post('/api/area_cells', {'geometry': box(-70.6, 41.8, -70.0, 42.2)})
    if st != 200 or dc['n_cells'] != dr['area']['n_cells'] or abs(dc['cells_sum'] * 25 - dr['area']['ocean_km2']) >= 0.2:
        bad16.append(f"drawn box: {st} {dc.get('n_cells')} vs {dr['area']['n_cells']}")
    if not get('/api/area_cells?id=all:model-domain').get('all_model_cells'): bad16.append('all:model-domain not flagged')
    if get('/api/area_cells?id=no-such-area').get('_status') != 404: bad16.append('unknown id not 404')
    if post('/api/area_cells', {'geometry': 'x'})[0] != 400: bad16.append('malformed shape not 400')
    check('A16', "'Show cells used' cells = the cells the analysis counted (ready-made, port, drawn; errors 400/404)", not bad16,
          '; '.join(bad16) or f'CCB SMA, Boston corridor (all whole cells, no slivers), CH Unit 1, {wind}, drawn box; all-domain flagged; 404/400')

with section('A17'):
    # A17 month slider support: pooled class statistics cover exactly the 12 monthly layers; bad pool -> 400; sighting counts by month
    v = 'duke_density_2010_2019'
    pooled = get(f'/api/layer_stats?variable={v}&period=04&pool=months')
    single = [get(f'/api/layer_stats?variable={v}&period={m:02d}') for m in range(1, 13)]
    sm = get('/api/sighting_months')
    ok = (pooled.get('n') == sum(x['n'] for x in single) and abs(pooled['max'] - max(x['max'] for x in single)) < 1e-9
          and get(f'/api/layer_stats?variable={v}&period=04&pool=x').get('_status') == 400
          and isinstance(sm, list) and {r['month'] for r in sm if r['month']} == set(range(1, 13)) and sum(r['n'] for r in sm) > 1000)
    check('A17', 'month slider API: pooled stats = the 12 months together; bad pool 400; OBIS records in all 12 months', ok,
          f"pooled n {pooled.get('n')} vs {sum(x['n'] for x in single)}; records {sum(r['n'] for r in sm) if isinstance(sm, list) else sm}")

with section('A18'):
    # A18 cell popup: /api/cell_at returns the cell's 12 monthly values and its outline (a polygon around the clicked point,
    # about 5 km across), the same cell id for the 2003-2009 era, and an empty answer on land / outside the grid
    import math
    lon, lat = -70.3, 41.9
    a = get(f'/api/cell_at?lon={lon}&lat={lat}&variable=duke_density_2010_2019')
    b = get(f'/api/cell_at?lon={lon}&lat={lat}&variable=duke_density_2003_2009')
    off = get('/api/cell_at?lon=-100&lat=40&variable=duke_density_2010_2019')
    g = a.get('geometry') or {}
    ring = (g.get('coordinates') or [[[]]])[0] if g.get('type') == 'Polygon' else (g.get('coordinates') or [[[[]]]])[0][0]
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    w_km = (max(xs) - min(xs)) * 111.32 * math.cos(math.radians(lat)) if xs else 0
    ok = (a.get('cell_id') and a['cell_id'] == b.get('cell_id') and [v['period'] for v in a['values']] == [f'{m:02d}' for m in range(1, 13)]
          and min(xs) <= lon <= max(xs) and min(ys) <= lat <= max(ys) and 4 < w_km < 8
          and off.get('cell_id') is None and off.get('geometry') is None)
    # analyzing that outline counts exactly this one cell (no slivers on the neighbors)
    cells = post('/api/area_cells', {'geometry': g})[1] if g else {}
    fs = [(f['properties'].get('cell_id'), f['properties'].get('f')) for f in cells.get('features', [])]
    ok = ok and len(fs) == 1 and fs[0][0] == a['cell_id'] and fs[0][1] > 0.999
    check('A18', 'cell popup: 12 monthly values, outline around the point (~5 km), same cell in both eras, none off the grid; its analysis counts only that cell', ok,
          f"cell {a.get('cell_id')}, {len(a.get('values', []))} values, outline width {w_km:.1f} km, cells used {fs}")

with section('A19'):
    # A19 static publishing (CLOUD_NATIVE_PLAN workstream 0): /stac /pmtiles /parquet from Data/public and /cogs from Data/cogs,
    # read-only file_server routes: files 200, Range 206 with Content-Range and no Content-Encoding, no directory listings, no
    # dotfiles, no escape from the root; Cache-Control and CORS per path; TiTiler still locked; tile routes carry Cache-Control
    import http.client
    def req(path, headers=None, method='GET'):
        c = http.client.HTTPConnection('127.0.0.1', 8080, timeout=60); c.request(method, path, headers=headers or {'Accept-Encoding': 'gzip'})
        r = c.getresponse(); b = r.read(); h = {k.lower(): v for k, v in r.getheaders()}; c.close(); return r.status, h, b
    PUB = ROOT + '/Data/public'; probe = os.urandom(4096); made = []
    want = {'stac': ('public, max-age=300', True), 'pmtiles': ('public, max-age=31536000, immutable', False),
            'parquet': ('public, max-age=31536000, immutable', True)}
    bad = []
    try:
        for d in want:
            os.makedirs(f'{PUB}/{d}', exist_ok=True)
            for n in ('_a19_probe.bin', '.a19_hidden'):
                with open(f'{PUB}/{d}/{n}', 'wb') as fh: fh.write(probe)
                made.append(f'{PUB}/{d}/{n}')
        time.sleep(0.5)
        for d, (cc, cors) in want.items():
            s, h, b = req(f'/{d}/_a19_probe.bin')
            if s != 200 or b != probe: bad.append(f'{d}: file {s}')
            if h.get('cache-control') != cc: bad.append(f"{d}: cache-control {h.get('cache-control')}")
            if cors != (h.get('access-control-allow-origin') == '*'): bad.append(f"{d}: CORS {h.get('access-control-allow-origin')}")
            s, h, b = req(f'/{d}/_a19_probe.bin', {'Range': 'bytes=0-99', 'Accept-Encoding': 'gzip'})
            if s != 206 or b != probe[:100] or h.get('content-range') != 'bytes 0-99/4096' or 'content-encoding' in h:
                bad.append(f"{d}: range {s} {h.get('content-range')} enc {h.get('content-encoding')}")
            for p in (f'/{d}/', f'/{d}/.a19_hidden', f'/{d}/..%2f..%2fCaddyfile', f'/{d}/../../infra/Caddyfile'):
                s, _, _ = req(p)
                if s not in (400, 403, 404): bad.append(f'{p}: {s}')
            # a missing file must not be cached (a cached 404 for a versioned name would hide the file for a year)
            s, h, _ = req(f'/{d}/_a19_missing.bin')
            if s != 404 or h.get('cache-control') != 'no-store': bad.append(f"{d}: missing file {s} cache-control {h.get('cache-control')}")
        # COGs: a real file (the hillshade of the current vintage), whole and by Range, readable in place with GDAL /vsicurl/
        vin = get('/api/health')['vintage']; rel = f'/cogs/{vin}/covariates/gebco2026_hillshade_1km_range_laea.tif'
        s, h, b = req(rel, {'Range': 'bytes=0-1023'})
        if s != 206 or h.get('cache-control') != 'public, max-age=86400' or h.get('access-control-allow-origin') != '*' or 'content-encoding' in h:
            bad.append(f"cogs: {s} {h.get('cache-control')} {h.get('access-control-allow-origin')} {h.get('content-encoding')}")
        for p in ('/cogs/', f'/cogs/{vin}/', f'/cogs/{vin}/covariates/'):
            if req(p)[0] not in (403, 404): bad.append(f'{p}: listing')
        from osgeo import gdal
        gdal.UseExceptions()
        lo = gdal.Open(ROOT + '/Data' + rel); rm = gdal.Open('/vsicurl/' + B + rel)
        if not (lo.RasterXSize == rm.RasterXSize and lo.GetRasterBand(1).ReadAsArray(0, 0, 256, 256).tobytes() == rm.GetRasterBand(1).ReadAsArray(0, 0, 256, 256).tobytes()):
            bad.append('cogs: /vsicurl/ read differs from the local file')
        # TiTiler stays locked; tile routes carry Cache-Control
        if req('/cog/info?url=' + urllib.parse.quote(rel))[0] != 403: bad.append('/cog/info not blocked')
        s, h, _ = req('/tiles/ref_land_ne10m/5/9/11')
        if s != 200 or h.get('cache-control') != 'public, max-age=3600': bad.append(f"martin tile {s} {h.get('cache-control')}")
        s, h, _ = req('/cog/tiles/WebMercatorQuad/5/9/11.png?url=' + urllib.parse.quote(rel) + '&rescale=0,255')
        if s != 200 or h.get('cache-control') != 'public, max-age=86400': bad.append(f"titiler tile {s} {h.get('cache-control')}")
    finally:
        for p in made:
            try: os.remove(p)
            except OSError: pass
    check('A19', 'static publishing: files, Range 206 (no encoding), no listings/dotfiles/escapes, Cache-Control and CORS per path; COGs by /vsicurl/; TiTiler locked; tile caching',
          not bad, '; '.join(bad[:6]) or 'stac, pmtiles, parquet, cogs ok')

nf = sum(r[3] == 'FAIL' for r in RES); print(f'{len(RES)} checks, {nf} failed'); sys.exit(1 if nf else 0)
