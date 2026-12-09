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
    need = {'area.geojson', 'results.json', 'summary.txt', 'README.txt', 'monthly_results.csv', 'overlap.csv', 'sightings_by_year.csv', 'temperature_by_water_year.csv',
            'LICENSES.txt', 'obis_datasets.csv', 'DATA_LINKS.txt'}
    rows = list(csv.reader(io.StringIO(z.read('monthly_results.csv').decode())))
    ncog = sum(n.startswith('cogs/') and n.endswith('.tif') for n in names)
    check('A8', 'GET bundle: zip with all files (and clipped COGs); 12 monthly rows', s == 200 and need <= names and ncog > 100 and len(rows) == 13
          and 'zip' in h.get('content-type', h.get('Content-Type', '')), f"{sorted(n for n in names if not n.startswith('cogs/'))} + {ncog} cogs/; {len(rows) - 1} rows")
with section('A9'):
    st, b, h = post('/api/area/bundle', {'geometry': box(-70.6, 41.8, -70.0, 42.2), 'name': 'Test box'}, raw=True)
    zn = zipfile.ZipFile(io.BytesIO(b)).namelist() if st == 200 else []
    check('A9', 'POST bundle for a drawn shape (with DATA_LINKS.txt and clipped COGs)', st == 200 and zipfile.ZipFile(io.BytesIO(b)).testzip() is None
          and 'DATA_LINKS.txt' in zn and sum(n.startswith('cogs/') for n in zn) > 100, f'{st}, {len(b)} bytes, {len(zn)} files')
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
    # the page asks for pooled stats without a period (one request for all months); the API keeps answers per data load,
    # so every form gives the same numbers (2026-12-08)
    same = [get(f'/api/layer_stats?variable={v}&pool=months'), get(f'/api/layer_stats?variable={v}&period=11&pool=months')]
    ok = (pooled.get('n') == sum(x['n'] for x in single) and abs(pooled['max'] - max(x['max'] for x in single)) < 1e-9
          and all(x == pooled for x in same) and get(f'/api/layer_stats?variable={v}&period=04') == single[3]
          and get(f'/api/layer_stats?variable={v}&period=04&pool=x').get('_status') == 400
          and isinstance(sm, list) and {r['month'] for r in sm if r['month']} == set(range(1, 13)) and sum(r['n'] for r in sm) > 1000)
    check('A17', 'month slider API: pooled stats = the 12 months together, the same with any or no period and when asked again; bad pool 400; OBIS records in all 12 months', ok,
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
            'parquet': ('public, max-age=86400', True)}       # stable GeoParquet names: a day, like /cogs/ (workstream B)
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
        # versioned TiTiler tiles (2026-12-08): /api/health's cogs_version = a hash of the vintage's COG files (path, size,
        # modification time), recomputed here from Data/cogs; with v=<token> a tile is cached for a year, with a malformed v
        # for a day; a missing tile is never cached; every TiTiler tile URL in the page scripts carries the token
        # (since follow-up F the token also covers the Web Mercator display copies in Data/cogs/_display/<vintage>/, step s31b)
        import hashlib as _hl
        hh, n = _hl.sha256(), 0
        for croot, pre in ((f'{ROOT}/Data/cogs/{vin}', ''), (f'{ROOT}/Data/cogs/_display/{vin}', '_display/')):
            for dp, dns, fns in os.walk(croot):
                dns.sort()
                for f in sorted(fns):
                    st = os.stat(os.path.join(dp, f)); n += 1
                    hh.update(f'{pre}{os.path.relpath(os.path.join(dp, f), croot)}\0{st.st_size}\0{st.st_mtime_ns}\n'.encode())
        tok = get('/api/health').get('cogs_version')
        if not n or tok != hh.hexdigest()[:12]: bad.append(f'cogs_version {tok} vs {hh.hexdigest()[:12]} from {n} files')
        tq = '/cog/tiles/WebMercatorQuad/{}.png?url=' + urllib.parse.quote(rel) + '&rescale=0,255&v={}'
        s, h, _ = req(tq.format('5/9/11', tok))
        if s != 200 or h.get('cache-control') != 'public, max-age=31536000, immutable': bad.append(f"versioned titiler tile {s} {h.get('cache-control')}")
        s, h, _ = req(tq.format('5/9/11', 'not-a-token'))
        if s != 200 or h.get('cache-control') != 'public, max-age=86400': bad.append(f"titiler tile, bad v {s} {h.get('cache-control')}")
        s, h, _ = req(tq.format('5/0/0', tok))           # far outside the COG: TiTiler 404
        if s != 404 or h.get('cache-control') != 'no-store': bad.append(f"versioned missing tile {s} {h.get('cache-control')}")
        for js in ('/static/index.js', '/static/report.js'):
            lines = [l for l in req(js, {'Accept-Encoding': 'identity'})[2].decode(errors='replace').splitlines() if '/cog/tiles/' in l]
            if not lines or any('CogTiles.q()' not in l for l in lines): bad.append(f'{js}: a TiTiler URL without the COG version')
    finally:
        for p in made:
            try: os.remove(p)
            except OSError: pass
    check('A19', 'static publishing: files, Range 206 (no encoding), no listings/dotfiles/escapes, Cache-Control and CORS per path; COGs by /vsicurl/; TiTiler locked; tile caching (TiTiler tiles with the COG version: a year)',
          not bad, '; '.join(bad[:6]) or 'stac, pmtiles, parquet, cogs ok')

with section('A20'):
    # A20 STAC catalog (CLOUD_NATIVE_PLAN workstream A, step s36): /stac/catalog.json is JSON with CORS; following the relative
    # links reaches the current vintage, its collections and three sample items (a monthly whale density, a water-year
    # temperature, the hillshade); each item's COG answers a Range request with its file:size, matches its sha256 (the two
    # small ones, downloaded), and its xyz link gives a map tile
    import hashlib
    from urllib.parse import urljoin
    bad = []
    s, h, b = get('/stac/catalog.json', raw=True); h = {k.lower(): v for k, v in h.items()}
    root = json.loads(b) if s == 200 else {}
    if s != 200 or 'json' not in h.get('content-type', '') or h.get('access-control-allow-origin') != '*' or h.get('cache-control') != 'public, max-age=300':
        bad.append(f"root {s} {h.get('content-type')} {h.get('access-control-allow-origin')} {h.get('cache-control')}")
    vin = get('/api/health')['vintage']
    def fetch(url):   # absolute path -> parsed JSON
        st, _, bb = get(url, raw=True); return json.loads(bb) if st == 200 else {'_status': st}
    child = [l for l in root.get('links', []) if l['rel'] == 'child' and vin in l['href']]
    vurl = urljoin('/stac/catalog.json', child[0]['href']) if child else None
    vcat = fetch(vurl) if vurl else {}
    if not vcat.get('id', '').endswith(vin): bad.append(f'vintage catalog for {vin} not found from the root')
    want = {'duke_density_2010_2019_month04': 'whales', 'bottomT_wy_mean_5km_cetmap_wy2020': 'temperature', 'gebco2026_hillshade_1km_range_laea': 'covariates'}
    found = {}; ncol = 0
    for l in vcat.get('links', []):
        if l['rel'] != 'child': continue
        curl = urljoin(vurl, l['href']); col = fetch(curl); ncol += 1
        if col.get('type') != 'Collection' or not col.get('license') or not col.get('providers'): bad.append(f'{curl}: not a collection with license and providers')
        for il in col.get('links', []):
            if il['rel'] == 'item' and any(il['href'].endswith(f'/{w}.json') for w in want): found[il['href'].split('/')[-1][:-5]] = urljoin(curl, il['href'])
    if set(found) != set(want): bad.append(f'sample items not found: {sorted(set(want) - set(found))}')
    for iid, iurl in found.items():
        it = fetch(iurl); a = it['assets']['data']
        if it['properties'].get('rw:vintage') != vin or not it['properties'].get('license') or not it['properties'].get('providers'): bad.append(f'{iid}: properties')
        durl = urljoin(iurl, a['href'])
        if not durl.startswith(f'/cogs/{vin}/'): bad.append(f'{iid}: data href {durl}'); continue
        s, h, b = get(durl.replace(' ', '%20'), raw=True) if a['file:size'] < 2e6 else (None, None, None)
        if s is not None and (s != 200 or '1220' + hashlib.sha256(b).hexdigest() != a['file:checksum']): bad.append(f'{iid}: download {s} or checksum')
        req = urllib.request.Request(B + durl, headers={'Range': 'bytes=0-1023'})
        with urllib.request.urlopen(req, timeout=60) as r:
            if r.status != 206 or r.headers.get('Content-Range') != f"bytes 0-1023/{a['file:size']}": bad.append(f"{iid}: Range {r.status} {r.headers.get('Content-Range')}")
        local = ROOT + '/Data' + durl
        if os.path.getsize(local) != a['file:size']: bad.append(f'{iid}: size differs from the file')
        xyz = next(l['href'] for l in it['links'] if l['rel'] == 'xyz')
        s, h, b = get(urljoin(iurl, xyz.replace('{z}', '5').replace('{x}', '9').replace('{y}', '11')), raw=True)   # z5 tile over the Gulf of Maine
        if s != 200 or not b.startswith(b'\x89PNG'): bad.append(f'{iid}: xyz tile {s}')
    check('A20', 'STAC: root (JSON, CORS, 5 min cache) -> vintage -> collections -> 3 sample items by relative links; COG Range = file:size, sha256, xyz tile 200',
          not bad, '; '.join(bad[:5]) or f'{ncol} collections; items {", ".join(sorted(found))}')

with section('A23'):
    # A23 licenses and credits (CLOUD_NATIVE_PLAN workstream L): one tracked list (infra/api/sources.csv) served by /api/sources and
    # loaded into catalog.sources by s34; every source has a license, credit and terms URL; every grid variable, tile view and COG
    # maps to an upstream source; the OBIS dataset list; LICENSES.txt in the ZIP (ready-made and drawn) names every source of
    # the result's Sources list; the report and the About tab render "Sources and licenses"
    sys.path.insert(0, ROOT + '/infra/api'); import credits as CR, fnmatch
    import psycopg2
    bad = []
    src = get('/api/sources'); rows = src.get('sources') or []
    with open(ROOT + '/infra/api/sources.csv', newline='', encoding='utf-8') as fh: filerows = list(csv.DictReader(fh))
    if [r['source_id'] for r in rows] != [r['source_id'] for r in filerows]: bad.append('/api/sources differs from sources.csv')
    for r in rows:
        if not (r.get('license_spdx') and r.get('license_name') and r.get('credit') and str(r.get('terms_url', '')).startswith('https://') and r.get('checked')):
            bad.append(f"{r.get('source_id')}: incomplete")
    if src.get('project', {}).get('license_spdx') != 'CC-BY-4.0' or src.get('project_nc', {}).get('license_spdx') != 'CC-BY-NC-4.0':
        bad.append('project licenses')
    con = psycopg2.connect(service='rightwhale'); cur = con.cursor()
    cur.execute('SELECT source_id, license_spdx, credit, terms_url FROM catalog.sources ORDER BY source_id')
    if sorted((r['source_id'], r['license_spdx'], r['credit'], r['terms_url']) for r in rows) != cur.fetchall(): bad.append('catalog.sources differs from /api/sources (re-run s34)')
    up = lambda ids: [i for i in ids if i not in (CR.PROJECT, CR.PROJECT_NC)]
    def feeds(kind, name):
        return [r['source_id'] for r in rows if any(f.split(':', 1)[0] == kind and fnmatch.fnmatchcase(name, f.split(':', 1)[1]) for f in r['feeds'] if ':' in f)]
    gv = [l['variable'] for l in get('/api/layers')]
    miss = [v for v in gv if not up(feeds('var', v))]
    if miss or not gv: bad.append(f'grid variables without a source: {miss[:4]}')
    if any(not up(feeds('var', v)) or 'CG-SDM' not in feeds('var', v) for v in gv if v.startswith('sdm__')): bad.append('SDM layers not CC BY-NC')
    cur.execute("SELECT table_name FROM information_schema.views WHERE table_schema = 'tiles'"); tv = [r[0] for r in cur.fetchall()]
    miss = [t for t in tv if not feeds('tile', t)]
    if miss or len(tv) != 23: bad.append(f'tile views without a source: {miss}')
    vin = get('/api/health')['vintage']; cdir = ROOT + '/Data/cogs/' + vin + '/'
    cogs = [os.path.relpath(os.path.join(d, f), cdir) for d, _, fs in os.walk(cdir) for f in fs if f.endswith('.tif')]
    miss = [c for c in cogs if not up(feeds('cog', c))]
    if miss or len(cogs) < 300: bad.append(f'COGs without a source: {len(miss)} {miss[:3]}')
    con.close()
    # OBIS datasets: every right whale record covered, licenses from the accepted set
    s_, h, b = get('/api/sources/obis_datasets.csv', raw=True)
    ob = list(csv.DictReader(io.StringIO(b.decode('utf-8')))) if s_ == 200 else []
    if s_ != 200 or 'text/csv' not in h.get('content-type', h.get('Content-Type', '')): bad.append(f'obis_datasets.csv {s_}')
    if sum(int(r['narw_records']) for r in ob) != 24148 or {r['license'] for r in ob} - {'CC0-1.0', 'CC-BY-4.0', 'CC-BY-NC-4.0', 'none'}:
        bad.append('obis_datasets.csv records or licenses')
    if any(r['redistribute'] != ('no' if r['license'] == 'none' else 'yes') for r in ob): bad.append('obis_datasets.csv redistribute flag')
    # data ZIPs: ready-made (GET) and drawn (POST)
    zips = {'sma:cape-cod-bay': (get('/api/area/bundle?id=sma:cape-cod-bay', raw=True)[2], get('/api/area?id=sma:cape-cod-bay'))}
    st, zb, _ = post('/api/area/bundle', {'geometry': box(-70.6, 41.8, -70.0, 42.2), 'name': 'Test box'}, raw=True)
    st2, dres, _ = post('/api/area', {'geometry': box(-70.6, 41.8, -70.0, 42.2), 'name': 'Test box'})
    zips['drawn'] = (zb, dres)
    for k, (zbytes, res) in zips.items():
        z = zipfile.ZipFile(io.BytesIO(zbytes)); L = z.read('LICENSES.txt').decode(); R = z.read('README.txt').decode()
        ids = [x['source_id'] for x in res.get('licenses') or []]
        if not ids or ids != [x['source_id'] for x in json.loads(z.read('results.json'))['licenses']]: bad.append(f'{k}: licenses missing from the result')
        for i in ids:
            if i not in ('CG', 'CG-SDM') and (f'{i}  ' not in L or CR.BY_ID[i]['credit'] not in L): bad.append(f'{k}: LICENSES.txt lacks {i}')
            if CR.BY_ID[i]['name'] not in R: bad.append(f'{k}: README Sources lacks {i}')
        if 'CC BY-NC 4.0' not in L.replace('CC-BY-NC-4.0', 'CC BY-NC 4.0') or 'CC-BY-4.0' not in L: bad.append(f'{k}: project licenses not in LICENSES.txt')
        if z.read('obis_datasets.csv').decode('utf-8') != b.decode('utf-8'): bad.append(f'{k}: obis_datasets.csv differs')
    # the pages: report and Results tab render the section; the About tab has its container; the map has a credits link
    js = get('/static/area_render.js', raw=True)[2].decode(); ix = get('/', raw=True)[2].decode(); ij = get('/static/index.js', raw=True)[2].decode()
    rj = get('/static/report.js', raw=True)[2].decode()
    if "'Sources and licenses'" not in js or 'id="sources"' not in ix or 'attr-about' not in ij or "attributionControl: { compact: false }" not in rj:
        bad.append('page code without the sources section or credits')
    check('A23', 'licenses and credits: /api/sources = sources.csv = catalog.sources, complete; every layer, view and COG has a source; OBIS list; LICENSES.txt in both ZIPs; pages',
          not bad, '; '.join(bad[:6]) or f'{len(rows)} sources, {len(gv)} variables, {len(tv)} views, {len(cogs)} COGs, {len(ob)} OBIS datasets')

with section('A24'):
    # A24 COG downloads in the report, the PDF and the ZIP (CLOUD_NATIVE_PLAN workstream R): for a ready-made area (Cape Cod Bay SMA)
    # and a drawn polygon, the result's layers_used names every grid layer the engine reads (area_analysis.V) and the hillshade;
    # every COG answers a Range request and exists on disk, every STAC item exists; the report renders the downloads; the ZIP's cogs/
    # has one file per COG, each exactly the full COG's cells in its window (GDAL, same CRS, transform, nodata and band names);
    # DATA_LINKS.txt and LICENSES.txt list every layer. All modeled waters: links only, under the cap. The map's /api/layer_cog
    # gives the download and the STAC item (multi-band and Duke uncertainty layers)
    import numpy as np
    from osgeo import gdal
    gdal.UseExceptions()
    sys.path.insert(0, ROOT + '/infra/api'); import area_analysis as AA
    bad = []; seen = {}; nfiles = 0
    pent = {'type': 'Polygon', 'coordinates': [[[-70.55, 41.75], [-69.95, 41.8], [-69.85, 42.15], [-70.3, 42.35], [-70.65, 42.1], [-70.55, 41.75]]]}
    cases = {'sma:cape-cod-bay': (get('/api/area?id=sma:cape-cod-bay'), get('/api/area/bundle?id=sma:cape-cod-bay', raw=True)[2])}
    st1, dres, _ = post('/api/area', {'geometry': pent, 'name': 'A24 pentagon'})
    st2, dzip, _ = post('/api/area/bundle', {'geometry': pent, 'name': 'A24 pentagon'}, raw=True)
    cases['drawn'] = (dres if st1 == 200 else {}, dzip if st2 == 200 else b'')
    for k, (res, zb) in cases.items():
        L = res.get('layers_used') or []
        vin = res.get('area', {}).get('vintage')
        if {g['variable'] for g in L if g['use'] == 'analysis'} != set(AA.V.values()) or not any(g['use'] == 'report map' for g in L):
            bad.append(f'{k}: layers_used does not name every engine layer and the hillshade'); continue
        cogsl = AA.cog_files(res); nf = sum(len(g['files']) for g in L)
        for g in L:
            if not (g['license'].get('name') and g['license'].get('url') and g['units'] and g['title']): bad.append(f"{k}: {g['key']} license/units/title")
            for f in g['files']:
                if f['href'] != f'/cogs/{vin}/{f["cog"]}' or not os.path.isfile(ROOT + '/Data' + f['href']): bad.append(f"{k}: {f['href']} not on disk")
                if not os.path.isfile(ROOT + '/Data/public' + f['stac']): bad.append(f"{k}: {f['stac']} not in the STAC catalog")
        for f in {f['href'] for g in L for f in g['files']} - set(seen):     # every download link answers (Range: first byte)
            r_ = urllib.request.Request(B + f, headers={'Range': 'bytes=0-0'})
            try:
                with urllib.request.urlopen(r_, timeout=30) as rr: seen[f] = rr.status
            except urllib.error.HTTPError as e: seen[f] = e.code
        bad += [f'{f}: {s_}' for f, s_ in seen.items() if s_ != 206][:3]
        z = zipfile.ZipFile(io.BytesIO(zb)); names = z.namelist()
        tifs = sorted(n[len('cogs/'):] for n in names if n.startswith('cogs/'))
        if tifs != sorted(cogsl): bad.append(f'{k}: cogs/ has {len(tifs)} files, layers_used {len(cogsl)} COGs')
        for rel in tifs:
            mem = f'/vsimem/a24/{k}/{rel}'; gdal.FileFromMemBuffer(mem, z.read('cogs/' + rel))
            c = gdal.Open(mem); o = gdal.Open(ROOT + f'/Data/cogs/{vin}/{rel}'); md = c.GetMetadata()
            x, y, w, h = map(int, md.get('RW_SOURCE_WINDOW', '0,0,0,0').split(','))
            gt, cg = o.GetGeoTransform(), c.GetGeoTransform()
            same = (md.get('RW_SOURCE_COG') == f'/cogs/{vin}/{rel}' and (c.RasterXSize, c.RasterYSize, c.RasterCount) == (w, h, o.RasterCount)
                    and cg == (gt[0] + x * gt[1], gt[1], gt[2], gt[3] + y * gt[5], gt[4], gt[5]) and c.GetSpatialRef().IsSame(o.GetSpatialRef())
                    and c.GetMetadata('IMAGE_STRUCTURE').get('LAYOUT') == 'COG')
            for i in range(1, o.RasterCount + 1):
                cb, ob = c.GetRasterBand(i), o.GetRasterBand(i)
                same = same and cb.GetNoDataValue() == ob.GetNoDataValue() and cb.GetDescription() == ob.GetDescription() and cb.DataType == ob.DataType \
                    and np.array_equal(cb.ReadAsArray(), ob.ReadAsArray(x, y, w, h), equal_nan=True)
            if not same: bad.append(f'{k}: {rel} differs from its window of the full COG')
            c = o = None; gdal.Unlink(mem)
        D = z.read('DATA_LINKS.txt').decode(); Lc = z.read('LICENSES.txt').decode(); Rm = z.read('README.txt').decode()
        miss = [f['href'] for g in L for f in g['files'] if f['href'] not in D or f['stac'] not in D]
        if miss or not all(g['title'] in D and g['title'] in Lc for g in L): bad.append(f'{k}: DATA_LINKS.txt/LICENSES.txt miss {len(miss)} links {miss[:2]}')
        if 'DATA_LINKS.txt' not in Rm or 'clipped to the area' not in Rm: bad.append(f'{k}: README does not explain cogs/ and DATA_LINKS.txt')
        nfiles += nf
    # all modeled waters: links only
    s_, h_, zb = get('/api/area/bundle?id=all:model-domain', raw=True)
    z = zipfile.ZipFile(io.BytesIO(zb)); names = z.namelist(); allres = get('/api/area?id=all:model-domain')
    if s_ != 200 or any(n.startswith('cogs/') for n in names) or len(zb) > 50 * 2 ** 20 or 'links only' not in z.read('README.txt').decode() \
            or not all(f['href'] in z.read('DATA_LINKS.txt').decode() for g in allres['layers_used'] for f in g['files']):
        bad.append(f'all:model-domain: {s_}, {len(zb)} bytes, cogs/ {sum(n.startswith("cogs/") for n in names)}')
    # the report page renders the downloads (the browser print check reads the rendered PDF); the map's layer link
    rj = get('/static/report.js', raw=True)[2].decode(); ar = get('/static/area_render.js', raw=True)[2].decode(); rh = get('/report?area=sma:cape-cod-bay', raw=True)[2].decode()
    if 'renderDownloads' not in rj or "'Data downloads'" not in ar or 'a.dl::after' not in rh: bad.append('report page without the downloads section or its print CSS')
    for v_, p_, band in (('duke_se_2010_2019', '04', None), ('ais_speed__ais_speed__seg_ge65ft', '04', 'seg_ge65ft'), ('risk__risk_index', '07', None)):
        c_ = get(f'/api/layer_cog?variable={v_}&period={p_}')
        ok = c_.get('path', '').startswith('/cogs/') and os.path.isfile(ROOT + '/Data' + c_['path']) and os.path.isfile(ROOT + '/Data/public' + c_.get('stac', '')) and c_.get('band') == band
        if ok and band:
            o = gdal.Open(ROOT + '/Data' + c_['path']); ok = o.GetRasterBand(c_['bidx']).GetDescription() == band; o = None
        if not ok: bad.append(f'layer_cog {v_}: {c_}')
    if 'layerDownload' not in get('/static/index.js', raw=True)[2].decode(): bad.append('map without the layer download link')
    check('A24', 'COG downloads: layers_used = every engine layer + hillshade, on disk, in STAC, links 206; ZIP cogs/ one per COG, cells exact (CRS, transform, nodata, bands); DATA_LINKS/LICENSES; all-domain links only; report; map link',
          not bad, '; '.join(bad[:6]) or f"{nfiles} layer files in 2 results, {len(seen)} distinct COGs answered 206; all-domain zip {len(zb) // 1024} KB, links only")

with section('A25'):
    # A25 Web Mercator display copies (CLOUD_NATIVE_PLAN follow-up F, step s31b): /api/layer_cog names a display copy for the
    # map's tiles (a Duke month, a band of a multi-band AIS file, a temperature water year) and /api/health the hillshade's; the
    # copies are EPSG:3857 COGs with the original's bands; the download path and STAC item stay the original; Caddy lets TiTiler
    # read them with the year-long cache; rendered through the front door with the page's colormap, the copy's tiles match the
    # original's at zooms 5-7 (identical but for cell edges moved by at most one pixel; the copy samples the 5 km cells exactly,
    # TiTiler's per-tile reprojection approximates) and the hillshade within a few grey levels; the page draws the copies and
    # links the originals; no display copy is in STAC or in an area result's downloads
    import numpy as np
    from PIL import Image
    from osgeo import gdal
    gdal.UseExceptions()
    sys.path.insert(0, ROOT + '/infra/api'); import cogs as CG
    bad = []; notes = []
    vin = get('/api/health')['vintage']; tok = get('/api/health').get('cogs_version')
    SEQ = ['#fff7bc', '#fee391', '#fec44f', '#fe9929', '#ec7014', '#cc4c02', '#a3190f', '#67000d']
    def colormap(var, per, pooled):           # the page's sequential classes (index.js applyLayer)
        st = get(f'/api/layer_stats?variable={var}' + ('&pool=months' if pooled else f'&period={per}'))
        br = sorted(set(float(f'{x:.2g}') for x in (st.get('qpos') or st['q']) if x is not None)); cols = SEQ[len(SEQ) - len(br) - 1:]
        e = [-1e30] + br + [1e30]; rgb = lambda h: [int(h[i:i + 2], 16) for i in (1, 3, 5)]
        return [[[-1e30, 1e-30], [0, 0, 0, 0]]] + [[[1e-30 if i == 0 else e[i], e[i + 1]], rgb(cols[i]) + [255]] for i in range(len(e) - 1)]
    def tile(path, z, x, y, q):
        s_, h_, b_ = get(f'/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url={urllib.parse.quote(path)}&{q}&v={tok}', raw=True)
        return (np.asarray(Image.open(io.BytesIO(b_)).convert('RGBA')).astype(int) if s_ == 200 else None), h_
    def near(P, Q):                            # P's colour found in Q within one pixel
        Qp = np.pad(Q, ((1, 1), (1, 1), (0, 0)), mode='edge'); ok = np.zeros(P.shape[:2], bool)
        for dy in (0, 1, 2):
            for dx in (0, 1, 2): ok |= (Qp[dy:dy + P.shape[0], dx:dx + P.shape[1]] == P).all(axis=2)
        return ok
    TILES = {5: [(5, x, y) for x in (9, 10) for y in (11, 12)], 6: [(6, x, y) for x in (19, 20) for y in (22, 23)],
             7: [(7, x, y) for x in (38, 39) for y in (46, 47)]}       # Gulf of Maine to the Mid-Atlantic
    for var, per, band, pooled in (('duke_density_2010_2019', '04', None, True), ('ais_speed__ais_speed__seg_ge65ft', '04', 'seg_ge65ft', True),
                                   ('temperature__bottomt_wy_mean_5km_cetmap', 'wy2015', None, False)):
        c = get(f'/api/layer_cog?variable={var}&period={per}'); rel = c.get('path', '')[len(f'/cogs/{vin}/'):]
        if not c.get('display') or c['display'] != f'/cogs/_display/{vin}/{rel}' or c['path'] != f'/cogs/{vin}/{rel}' or c.get('band') != band \
                or c.get('stac') != CG.stac_href(vin, rel):
            bad.append(f'layer_cog {var}: {c}'); continue
        d = gdal.Open(ROOT + '/Data' + c['display']); o = gdal.Open(ROOT + '/Data' + c['path'])
        if d.GetSpatialRef().GetAuthorityCode(None) != '3857' or d.GetMetadataItem('LAYOUT', 'IMAGE_STRUCTURE') != 'COG' or d.RasterCount != o.RasterCount \
                or d.GetRasterBand(c['bidx']).GetDescription() != o.GetRasterBand(c['bidx']).GetDescription():
            bad.append(f'{var}: display copy is not an EPSG:3857 COG with the original\'s bands')
        d = o = None
        q = f"bidx={c['bidx']}&colormap=" + urllib.parse.quote(json.dumps(colormap(var, per, pooled)))
        for z, ts in TILES.items():
            n = same = edge = 0
            for (z_, x, y) in ts:
                a, _ = tile(c['path'], z, x, y, q); b, hb = tile(c['display'], z, x, y, q)
                if hb.get('Cache-Control') != 'public, max-age=31536000, immutable': bad.append(f"{var} z{z}: display tile cache {hb.get('Cache-Control')}")
                if a is None or b is None:
                    if (a is None) != (b is None): bad.append(f'{var} {z}/{x}/{y}: tile on one side only')
                    continue
                dif = np.abs(a - b).max(axis=2) > 0
                n += dif.size; same += int((~dif).sum()); edge += int((dif & near(a, b) & near(b, a)).sum())
            if not n: bad.append(f'{var} z{z}: no tiles'); continue
            if same / n < 0.99 or (same + edge) / n < 0.999: bad.append(f'{var} z{z}: {same / n * 100:.2f}% identical, {(same + edge) / n * 100:.3f}% with moved edges')
            notes.append(f'{var.split("__")[-1][:12]} z{z} {same / n * 100:.2f}%')
    # hillshade: /api/health names the display copy; grey levels close to the original's
    h = get('/api/health')
    if h.get('hillshade') != f'/cogs/_display/{vin}/covariates/gebco2026_hillshade_1km_range_laea.tif': bad.append(f"health hillshade {h.get('hillshade')}")
    else:
        dd = []
        for z, ts in TILES.items():
            for (z_, x, y) in ts:
                a, _ = tile(f'/cogs/{vin}/covariates/gebco2026_hillshade_1km_range_laea.tif', z, x, y, 'rescale=0,255'); b, _ = tile(h['hillshade'], z, x, y, 'rescale=0,255')
                if a is not None and b is not None: dd.append(np.abs(a[..., 0] - b[..., 0]).ravel())
        m = float(np.concatenate(dd).mean()) if dd else 999
        if m > 3: bad.append(f'hillshade: mean grey difference {m:.1f}')
        notes.append(f'hillshade mean difference {m:.2f} grey levels')
    # the page draws the copies and links the originals; nothing published points at a copy
    ij = get('/static/index.js', raw=True)[2].decode(); rj = get('/static/report.js', raw=True)[2].decode()
    tl = [l for l in ij.splitlines() if '/cog/tiles/' in l and 'c.' in l]
    if len(tl) != 2 or any('c.display || c.path' not in l for l in tl): bad.append('index.js: grid tiles not from c.display || c.path')
    if 'a(c.path,' not in ij or 'HS_COG = h.hillshade' not in ij or 'h.hillshade ||' not in rj: bad.append('page: download link or hillshade source')
    stac_hits = [os.path.join(dp, f) for dp, _, fs in os.walk(ROOT + '/Data/public/stac') for f in fs if f.endswith('.json') and '_display' in open(os.path.join(dp, f), encoding='utf-8').read()]
    if stac_hits: bad.append(f'STAC mentions _display: {stac_hits[:2]}')
    if '_display' in json.dumps(get('/api/area?id=sma:cape-cod-bay').get('layers_used')): bad.append('area downloads name a display copy')
    check('A25', 'display copies: layer_cog/health name them, EPSG:3857 COGs with the original bands; downloads/STAC unchanged; tiles via Caddy (year cache) match the original at z5-7 (cell edges only); hillshade close; page draws copies, links originals',
          not bad, '; '.join(bad[:5]) or ', '.join(notes))

with section('A21'):
    # A21 PMTiles of the static overlays (CLOUD_NATIVE_PLAN workstream C, step s37): /api/health names the archive (from
    # infra/api/pmtiles.json); Caddy serves it with Range requests (206, no Content-Encoding, a year's cache); the header is
    # PMTiles v3 with MVT tiles; the metadata lists exactly the 21 static layers; the file's sha256 matches its name; a tile
    # read over HTTP by GDAL (/vsipmtiles/ + /vsicurl/) holds the same features as Martin's tile for that layer; the pages
    # load the pinned pmtiles library with an SRI hash
    import http.client, struct, gzip, hashlib, re as _re
    from osgeo import gdal
    gdal.UseExceptions()
    bad = []
    STATIC = ['ref_land_ne10m', 'ref_states_provinces_lines_ne10m', 'ref_country_boundary_ne10m', 'ref_us_eez_maritime_boundaries',
              'ref_depth_contours', 'narw_critical_habitat_us_ca', 'speed_zones_us_sma', 'speed_zones_ca_tc_2026', 'boston_tss_corridors',
              'wind_leases_boem', 'shipping_regs_enc', 'speed_zones_us_dma_snapshot', 'speed_zones_us_proposed_2022',
              'dfo_2025_important_habitat_digitized', 'duke_model_footprint_jja', 'nefsc_aerial_survey_lines', 'undersea_shapes',
              'label_places', 'label_states', 'label_undersea', 'label_zones']
    def rng(path, a, b):
        c = http.client.HTTPConnection('127.0.0.1', 8080, timeout=60); c.request('GET', path, headers={'Range': f'bytes={a}-{b}', 'Accept-Encoding': 'gzip'})
        r = c.getresponse(); bb = r.read(); h = {k.lower(): v for k, v in r.getheaders()}; c.close(); return r.status, h, bb
    pm = get('/api/health').get('pmtiles') or {}
    man = json.load(open(ROOT + '/infra/api/pmtiles.json'))
    if pm.get('file') != man['file'] or sorted(pm.get('layers', [])) != sorted(STATIC): bad.append(f"health pmtiles {pm.get('file')} vs {man['file']}, {len(pm.get('layers', []))} layers")
    fn = man['file']; local = ROOT + '/Data/public/pmtiles/' + fn; size = os.path.getsize(local)
    sha = hashlib.sha256(open(local, 'rb').read()).hexdigest()
    if not _re.fullmatch(r'static_[0-9a-f]{8}\.pmtiles', fn) or sha[:8] != fn[7:15] or sha != man['sha256']: bad.append('file name / sha256 mismatch')
    s, h, hdr = rng('/pmtiles/' + fn, 0, 126)
    if s != 206 or h.get('content-range') != f'bytes 0-126/{size}' or 'content-encoding' in h or h.get('cache-control') != 'public, max-age=31536000, immutable':
        bad.append(f"range {s} {h.get('content-range')} enc {h.get('content-encoding')} cc {h.get('cache-control')}")
    f = struct.unpack('<7sB11Q4B2B4iB2i', hdr)
    if f[0] != b'PMTiles' or f[1] != 3 or f[16] != 1 or f[15] != 2: bad.append(f'header {f[:2]} tile type {f[16]} compression {f[15]}')
    s, h, md = rng('/pmtiles/' + fn, f[4], f[4] + f[5] - 1)
    names = [l['id'] for l in json.loads(gzip.decompress(md))['vector_layers']] if s == 206 else []
    if sorted(names) != sorted(STATIC): bad.append(f'metadata layers {len(names)}: extra {sorted(set(names) - set(STATIC))} missing {sorted(set(STATIC) - set(names))}')
    # one tile over HTTP (zoom 5 over the Gulf of Maine) against Martin, layer by layer
    def feats(ds, lay):   # the features' properties (without GDAL's mvt_id), sorted, as comparable strings
        # numbers compared by value: GDAL's PMTiles reader types fields from the metadata (TileJSON 'Number' -> Real: fid 1.0),
        # its single-tile MVT reader from the tile's values (fid 1). MVT has no null: a property absent from a feature is
        # None in the PMTiles reader (every field of the metadata) but missing in the single-tile reader if no feature of
        # the tile has it, so None values are left out on both sides
        num = lambda v: float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
        L = ds.GetLayerByName(lay) if ds else None
        return sorted(json.dumps({k: num(v) for k, v in ft.items().items() if k != 'mvt_id' and v is not None}, sort_keys=True, default=str)
                      for ft in L) if L else []
    ncmp = 0
    pmds = gdal.OpenEx(f'/vsipmtiles//vsicurl/{B}/pmtiles/{fn}/5/9/11.mvt', gdal.OF_VECTOR, open_options=['X=9', 'Y=11', 'Z=5'])
    for lay in ('narw_critical_habitat_us_ca', 'speed_zones_us_sma', 'wind_leases_boem', 'label_places', 'ref_land_ne10m'):
        s, _, mb = get(f'/tiles/{lay}/5/9/11', raw=True); gdal.FileFromMemBuffer('/vsimem/a21.pbf', mb)
        mds = gdal.OpenEx('/vsimem/a21.pbf', gdal.OF_VECTOR, open_options=['X=9', 'Y=11', 'Z=5'])
        a, b = feats(mds, lay), feats(pmds, lay)
        if not a or a != b: bad.append(f'{lay}: {len(a)} Martin vs {len(b)} archive features (or properties differ)')
        ncmp += 1; mds = None; gdal.Unlink('/vsimem/a21.pbf')
    pmds = None
    # the pages load the pinned library with SRI, and the shared source script
    for page in ('/', '/report?area=sma:cape-cod-bay'):
        html = get(page, raw=True)[2].decode()
        if not _re.search(r'<script src="https://cdn\.jsdelivr\.net/npm/pmtiles@\d+\.\d+\.\d+/dist/pmtiles\.js" integrity="sha384-[A-Za-z0-9+/=]+" crossorigin="anonymous">', html) \
                or '/static/tilesrc.js' not in html: bad.append(f'{page}: pmtiles script (pinned, SRI) or tilesrc.js missing')
    check('A21', 'PMTiles: /api/health names the archive; Range 206 (no encoding, 1-year cache); PMTiles v3 MVT; metadata = the 21 static layers; '
          'sha256 = name; tile over HTTP = Martin; pages load pmtiles pinned with SRI', not bad,
          '; '.join(bad[:5]) or f'{fn}, {size / 1e6:.1f} MB, {len(names)} layers, {ncmp} layers of tile 5/9/11 equal to Martin')

with section('A22'):
    # A22 GeoParquet bulk tables (CLOUD_NATIVE_PLAN workstream B, step s38): found from the STAC root through the `tables`
    # collection; each file answers Range requests (206, no Content-Encoding, a day's cache, CORS) and its STAC size and sha256;
    # read with pyarrow, GDAL's Parquet driver and DuckDB (QGIS's Python); GeoParquet 1.1 `geo` metadata; every grid layer column's
    # non-null count and sum = grid.layer; the areas = results.area_catalog; the sightings = the map's redistributable records;
    # a bbox read over HTTP (GDAL /vsicurl/) gives the same cells as a local read and fetches a small part of the file
    import hashlib, http.client, re as _re
    import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc, duckdb, psycopg2
    from urllib.parse import urljoin
    from osgeo import gdal, ogr
    gdal.UseExceptions()
    bad = []
    vin = get('/api/health')['vintage']
    root = get('/stac/catalog.json')
    vurl = urljoin('/stac/catalog.json', next(l['href'] for l in root['links'] if l['rel'] == 'child' and vin in l['href']))
    vcat = get(vurl)
    turl = next((urljoin(vurl, l['href']) for l in vcat['links'] if l['rel'] == 'child' and l['href'].startswith('./tables/')), None)
    files = {}                                 # key -> (local path, served path, STAC asset)
    if not turl: bad.append('no tables collection in the vintage catalog')
    else:
        tcol = get(turl)
        if tcol.get('type') != 'Collection' or not tcol.get('providers') or not any(l['rel'] == 'license' for l in tcol['links']): bad.append('tables collection')
        for il in [l for l in tcol['links'] if l['rel'] == 'item']:
            iurl = urljoin(turl, il['href']); it = get(iurl)
            for a in it['assets'].values():
                served = urljoin(iurl, a['href']); key = served.rsplit('/', 1)[1].replace(f'_{vin}.parquet', '')
                files[key] = (ROOT + '/Data/public' + served, served, a)
            if it['properties'].get('table:row_count') is None or not it['properties'].get('table:columns'): bad.append(f"{it['id']}: table extension")
    if sorted(files) != ['areas', 'grid', 'grid_layers', 'sightings']: bad.append(f'files from STAC: {sorted(files)}')
    def rng(path, a, b):
        c = http.client.HTTPConnection('127.0.0.1', 8080, timeout=60); c.request('GET', path, headers={'Range': f'bytes={a}-{b}', 'Accept-Encoding': 'gzip'})
        r = c.getresponse(); bb = r.read(); h = {k.lower(): v for k, v in r.getheaders()}; c.close(); return r.status, h, bb
    for key, (local, served, a) in files.items():
        size = os.path.getsize(local)
        if not served.startswith(f'/parquet/{vin}/') or size != a['file:size'] or '1220' + hashlib.sha256(open(local, 'rb').read()).hexdigest() != a['file:checksum']:
            bad.append(f'{key}: STAC size/sha256/path')
        s, h, tail = rng(served, size - 8, size - 1)
        if s != 206 or tail[4:] != b'PAR1' or 'content-encoding' in h or h.get('cache-control') != 'public, max-age=86400' or h.get('access-control-allow-origin') != '*':
            bad.append(f"{key}: Range {s} {tail[4:]} enc {h.get('content-encoding')} cc {h.get('cache-control')} cors {h.get('access-control-allow-origin')}")
    s, h, b = get(f'/parquet/{vin}/LICENSE.txt', raw=True)
    if s != 200 or b'Conklin Geospatial' not in b or b'CC BY-NC' not in b: bad.append(f'LICENSE.txt {s}')
    # geo metadata and the three readers
    for key, types in (('grid', ['Polygon']), ('areas', ['MultiPolygon']), ('sightings', ['Point'])):
        if key not in files: continue
        md = pq.read_schema(files[key][0]).metadata
        geo = json.loads(md[b'geo']); c = geo['columns'][geo['primary_column']]
        if not (geo['version'] == '1.1.0' and geo['primary_column'] == 'geometry' and c['encoding'] == 'WKB' and c['geometry_types'] == types
                and c['crs']['type'] == 'GeographicCRS' and c['crs']['id'] == {'authority': 'OGC', 'code': 'CRS84'}
                and c['covering']['bbox'] == {k: ['bbox', k] for k in ('xmin', 'ymin', 'xmax', 'ymax')} and len(c['bbox']) == 4):
            bad.append(f'{key}: geo metadata')
        if not all(k in md for k in (b'license', b'credit', b'sources')): bad.append(f'{key}: license metadata')
    con = psycopg2.connect(service='rightwhale'); con.set_session(readonly=True, autocommit=True); cur = con.cursor()
    cur.execute('SELECT variable, period, n_cells, sum_value FROM grid.layer WHERE vintage=%s', (vin,)); LAY = cur.fetchall()
    cur.execute('SELECT count(*) FROM grid.cell WHERE in_model OR ocean'); ncell = cur.fetchone()[0]
    cur.execute('SELECT area_id, area_km2, ocean_km2, on_grid, risk_annual_per_1000km2, expected_whales_max FROM results.area_catalog'); CAT = {r[0]: r[1:] for r in cur.fetchall()}
    cur.execute("SELECT (SELECT count(*) FROM web.sightings) - (SELECT count(*) FROM obs.sightings_obis s LEFT JOIN catalog.obis_datasets d USING (dataset_id) "
                "WHERE s.geom IS NOT NULL AND NOT coalesce(d.redistribute, false)), (SELECT count(*) FROM web.inat_sightings)"); n_obis, n_inat = cur.fetchone()
    cur.execute('SELECT dataset_id FROM catalog.obis_datasets WHERE NOT redistribute'); nored = {r[0] for r in cur.fetchall()}
    con.close()
    G = pq.read_table(files['grid'][0])
    off = []
    for v, p, n, sv in LAY:
        c = G.column(f'{v}__{p}'); sm = pc.sum(c.cast(pa.float64())).as_py() or 0.0
        if len(c) - c.null_count != n or abs(sm - sv) > 1e-5 * max(abs(sv), 1): off.append(f'{v}__{p}')
    if G.num_rows != ncell or off: bad.append(f'grid: {G.num_rows} rows (cells {ncell}); count/sum off for {len(off)} layers {off[:3]}')
    # cell by cell: every layer's values in 200 random cells (sums alone cannot see values on the wrong cells)
    import random
    pick = random.sample(G.column('cell_id').to_pylist(), 200); at = {c: i for i, c in enumerate(G.column('cell_id').to_pylist())}
    con = psycopg2.connect(service='rightwhale'); con.set_session(readonly=True, autocommit=True); cur = con.cursor()
    cur.execute("SELECT l.variable || '__' || l.period, v.cell_id, v.value FROM grid.cell_value v JOIN grid.layer l USING (layer_id) "
                "WHERE l.vintage = %s AND v.cell_id = ANY(%s)", (vin, pick)); DBV = {(n, c): x for n, c, x in cur.fetchall()}; con.close()
    cbad = [(n, c) for n in [f'{v}__{p}' for v, p, _, _ in LAY] for c, x in zip(pick, [G.column(n)[at[c]].as_py() for c in pick])
            if (x is None) != ((n, c) not in DBV) or (x is not None and abs(x - DBV[(n, c)]) > 1e-6 * max(abs(DBV[(n, c)]), 1e-30))]
    if cbad: bad.append(f'grid: {len(cbad)} cell values differ from grid.cell_value, e.g. {cbad[:2]}')
    D = pq.read_table(files['grid_layers'][0]).to_pylist()
    if [d['column'] for d in D] != [n for n in G.column_names if '__' in n] or len(D) != len(LAY): bad.append('grid_layers: columns differ from the grid file')
    A = pq.read_table(files['areas'][0]).to_pylist()
    adiff = [r['area_id'] for r in A if r['area_id'] not in CAT or (r['area_km2'], r['ocean_km2'], r['on_grid'], r['risk_annual_per_1000km2'], r['whales_max_expected']) != CAT[r['area_id']]]
    if len(A) != len(CAT) or adiff: bad.append(f'areas: {len(A)} vs {len(CAT)}; differ {adiff[:3]}')
    S = pq.read_table(files['sightings'][0]).to_pylist()
    so = [r for r in S if r['source'] == 'OBIS']; si = [r for r in S if r['source'] == 'iNaturalist']
    sbad = [r['record_id'] for r in S if not r['license'] or not r['credit'] or r['dataset_id'] in nored or r['noncommercial'] != ('-NC' in r['license'])]
    if len(so) != n_obis or len(si) != n_inat or sbad: bad.append(f'sightings: OBIS {len(so)} vs {n_obis}, iNaturalist {len(si)} vs {n_inat}; bad {sbad[:3]}')
    CCB = (-70.65, 41.70, -69.95, 42.15)                                 # Cape Cod Bay
    def gdal_cells(path):    # the cells in the box with one layer column, as an analyst would query (only the columns read are fetched)
        ds = gdal.OpenEx(path, gdal.OF_VECTOR); lyr = ds.GetLayer(0); d = lyr.GetLayerDefn(); keep = {'cell_id', 'duke_density_2010_2019__04'}
        lyr.SetIgnoredFields([d.GetFieldDefn(i).GetName() for i in range(d.GetFieldCount()) if d.GetFieldDefn(i).GetName() not in keep])
        lyr.SetSpatialFilterRect(*CCB)
        out = sorted((f.GetField('cell_id'), f.GetField('duke_density_2010_2019__04')) for f in lyr); ds = None; return out
    loc = gdal_cells(files['grid'][0])
    gdal.SetConfigOption('CPL_VSIL_NETWORK_STATS_ENABLED', 'YES'); gdal.VSICurlClearCache(); gdal.NetworkStatsReset()
    rem = gdal_cells('/vsicurl/' + B + files['grid'][1])
    stats = json.loads(gdal.NetworkStatsGetAsSerializedJSON() or '{}')
    gdal.SetConfigOption('CPL_VSIL_NETWORK_STATS_ENABLED', None)
    got = (stats.get('methods', {}).get('GET', {}) or {}).get('downloaded_bytes', 0)
    gsize = os.path.getsize(files['grid'][0])
    if not loc or rem != loc or not (0 < got < 0.05 * gsize): bad.append(f'remote bbox read: {len(rem)} cells vs {len(loc)} local; {got / 1e6:.1f} of {gsize / 1e6:.1f} MB fetched')
    dk = duckdb.connect()
    n_d = dk.execute('SELECT count(*) FROM read_parquet(?) WHERE bbox.xmin <= ? AND bbox.xmax >= ? AND bbox.ymin <= ? AND bbox.ymax >= ?',
                     [files['grid'][0], CCB[2], CCB[0], CCB[3], CCB[1]]).fetchone()[0]
    n_s = dk.execute('SELECT count(*) FROM read_parquet(?)', [files['sightings'][0]]).fetchone()[0]; dk.close()
    if n_d != len(loc) or n_s != len(S): bad.append(f'duckdb: bbox {n_d} vs {len(loc)}, sightings {n_s} vs {len(S)}')
    check('A22', 'GeoParquet: from STAC (tables) to 4 files; Range 206 (no encoding, 1-day cache, CORS), size/sha256; geo metadata 1.1; pyarrow/GDAL/DuckDB; '
          'grid counts and sums = grid.layer; areas = area_catalog; sightings = map\'s licensed records; bbox over HTTP = local, small part fetched', not bad,
          '; '.join(bad[:5]) or f'{G.num_rows:,} cells x {len(LAY)} layers, {len(A)} areas, {len(S):,} sightings; Cape Cod Bay {len(loc)} cells over HTTP with '
          f'{got / 1e6:.1f} of {gsize / 1e6:.1f} MB fetched (2 columns)')

nf = sum(r[3] == 'FAIL' for r in RES); print(f'{len(RES)} checks, {nf} failed'); sys.exit(1 if nf else 0)
