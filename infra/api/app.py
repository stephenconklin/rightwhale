"""North Atlantic Right Whale Exposure Explorer: dashboard API (FastAPI). Read-only queries against the PostGIS database; serves the web page from /static.
Endpoints (all GET, JSON):
  /api/health                       database reachable, current vintage, the PMTiles archive of the static overlays,
                                    the COG version token for TiTiler tile URLs
  /api/layers                       grid variables with their periods (for the layer picker)
  /api/layer_stats?variable&period[&pool=months]  quantile breaks for coloring a grid layer (pooled over the 12 months)
  /api/sighting_months              OBIS survey records per month (month legend of the sightings layer)
  /api/cell?cell_id&variable        one cell's values over periods (click a cell on the map)
  /api/sma_coverage                 monthly share of risk inside active U.S. SMAs (plain and speed-weighted)
  /api/compliance?zone              share of >= 65 ft vessel distance above 10 / 12 kn per season (NOAA metrics, 2008-2026)
  /api/ch_units                     expected whales and traffic per critical-habitat unit and month
  /api/runs                         load history (catalog.runs: id, times, vintage, status)
  /api/area_cells?id (GET) or {geometry} (POST)  the cells an area analysis counts, with the fraction inside ('Show cells used')
  /api/sources                      every data source: license, required credit, terms URL, what it feeds (sources.csv, credits.py)
  /api/sources/obis_datasets.csv    every OBIS dataset behind the sightings and the SDM, with its license and citation
  /api/layer_cog?variable&period    a grid layer's COG (path = public download path), band and STAC item
Area results carry layers_used (the COGs behind them); the area ZIP adds those COGs clipped to the area (clip.py) and
DATA_LINKS.txt (cloud-native workstream R).
Area analysis (POST /api/area, /api/area/bundle) is limited per worker: 2 analyses at a time, 10 per client per minute,
a whole-request deadline and a per-statement timeout (POST /api/area_cells shares the 2 slots, with its own 20 per minute); drawn shapes are validated before any SQL (code review SEC-02/04).
/api/docs and /api/openapi.json are served only with API_DOCS=1 (SEC-11).
"""
import os, json, functools, urllib.parse, urllib.request, time, math, threading, ipaddress, collections
from contextlib import contextmanager, asynccontextmanager
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout
from fastapi import FastAPI, HTTPException, Query, Body, Request
from fastapi.responses import FileResponse, Response
import io, zipfile, re, hashlib
import area_analysis as AA
import credits as CR
import cogs as CO              # grid layer -> COG and STAC item (shared with the engine and s36)
import clip as CL              # COGs clipped to an area for the data ZIP (rasterio; workstream R)
from fastapi.staticfiles import StaticFiles

DSN = (f"host={os.environ.get('PGHOST', 'db')} port={os.environ.get('PGPORT', '5432')} dbname={os.environ['POSTGRES_DB']} "
       f"user={os.environ['POSTGRES_USER']} password={os.environ['POSTGRES_PASSWORD']}")
DOCS = os.environ.get('API_DOCS') == '1'


def _configure(con):
    con.read_only = True                     # every transaction on these connections is READ ONLY (API-01)


# one small pool per worker (3 workers x 8 + Martin's 8 stay well under Postgres's 100 connections; SEC-04)
POOL = ConnectionPool(DSN, kwargs={'row_factory': dict_row, 'options': '-c default_transaction_read_only=on'},
                      configure=_configure, min_size=1, max_size=8, timeout=15, open=False)


@asynccontextmanager
async def lifespan(_app):
    POOL.open(wait=False)
    yield
    POOL.close()


app = FastAPI(title='North Atlantic Right Whale Exposure Explorer API', lifespan=lifespan, redoc_url=None,
              docs_url='/api/docs' if DOCS else None, openapi_url='/api/openapi.json' if DOCS else None)


@app.middleware('http')
async def no_cache_code(request, call_next):
    """Scripts and pages always revalidate, so a rebuilt dashboard is picked up on reload (fonts and tiles may cache)."""
    resp = await call_next(request)
    if request.url.path.endswith(('.js', '.html')): resp.headers['Cache-Control'] = 'no-cache'
    return resp
HERE = os.path.dirname(os.path.abspath(__file__))


@contextmanager
def db():
    try:
        with POOL.connection() as con:
            yield con
    except PoolTimeout:
        raise HTTPException(503, 'the server is busy; try again in a moment')


def q(sql, *args):
    with db() as con:
        return con.execute(sql, args).fetchall()


# the PMTiles archive of the static overlays (cloud-native workstream C): pmtiles.json is written by pipeline step s37 and
# baked into the image with the code, so the page and the archive it names deploy together (the server's database changes
# only by a restore, so the name cannot come from catalog.files there). None: the page takes every layer from Martin.
def _pmtiles():
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pmtiles.json'), encoding='utf-8') as fh: m = json.load(fh)
        if not re.fullmatch(r'static_[0-9a-f]{8}\.pmtiles', m['file']): return None
        return {'file': m['file'], 'layers': m['layers'], 'maxzoom': m['maxzoom']}
    except (OSError, ValueError, KeyError, TypeError):
        return None


PMTILES = _pmtiles()


_COGV = {}            # vintage -> (time computed, token)


def cog_version(vintage):
    """A short token over the vintage's COG files and their Web Mercator display copies (path, size, modification time), from
    the read-only /cogs mount. The page adds it to TiTiler tile URLs as v=..., and Caddy caches those tiles for a year: a COG
    or display copy rebuilt within a vintage, or newly copied to the server, changes the token and so the URLs. Recomputed at
    most once a minute (about 700 stat calls)."""
    hit = _COGV.get(vintage)
    if hit and time.time() - hit[0] < 60: return hit[1]
    h, n = hashlib.sha256(), 0
    for root, pre in ((CO.cog_href(vintage, '').rstrip('/'), ''), (CO.display_href(vintage, '').rstrip('/'), CO.DISPLAY + '/')):
        for dp, dns, fns in os.walk(root):
            dns.sort()
            for f in sorted(fns):
                st = os.stat(os.path.join(dp, f)); n += 1
                h.update(f'{pre}{os.path.relpath(os.path.join(dp, f), root)}\0{st.st_size}\0{st.st_mtime_ns}\n'.encode())
    tok = h.hexdigest()[:12] if n else None        # no COGs mounted: no token, tiles keep the 1-day cache
    _COGV[vintage] = (time.time(), tok)
    return tok


def display_or(vintage, rel):
    """Path of a COG's Web Mercator display copy (step s31b) if that file is in the /cogs mount, else None (copies not built,
    or not yet copied to the server: the map then draws the COG itself). Downloads always use the original (cogs.cog_href)."""
    d = CO.display_href(vintage, rel)
    return d if os.path.isfile(d) else None


@app.get('/api/health')
def health():
    r = q('SELECT grid.current_vintage() AS vintage, count(*) AS layers FROM grid.layer WHERE vintage = grid.current_vintage()')[0]
    v = r.get('vintage')
    # hillshade: the path TiTiler draws the relief from (display copy if present; the download and credit stay the original)
    return {'ok': True, **r, 'pmtiles': PMTILES, 'cogs_version': cog_version(v) if v else None,
            'hillshade': (display_or(v, CO.HILLSHADE) or CO.cog_href(v, CO.HILLSHADE)) if v else None}


@app.get('/api/layers')
def layers():
    rows = q('SELECT variable, array_agg(period ORDER BY period) AS periods, max(units) AS units FROM grid.layer '
             'WHERE vintage = grid.current_vintage() GROUP BY variable ORDER BY variable')
    return rows


MONTHS12 = [f'{m:02d}' for m in range(1, 13)]


# Class breaks change only with a data load. Pooled stats (12 months, about 500,000 cell-months) took 3.4-4.5 s on the
# server for every month the slider showed (2026-12-08), so answers are kept in memory, keyed by the load: the current
# vintage and its highest run_id (checked at most once a minute). Only valid layers are stored, so the size is bounded
# by the layers and periods of the database.
_STATS, _STAMP = {}, [0.0, None]


def _load_stamp():
    if _STAMP[1] is None or time.time() - _STAMP[0] > 60:
        r = q('SELECT grid.current_vintage() AS v, max(run_id) AS r FROM grid.layer WHERE vintage = grid.current_vintage()')[0]
        _STAMP[:] = [time.time(), (r['v'], r['r'])]
    return _STAMP[1]


@app.get('/api/layer_stats')
def layer_stats(variable: str, period: str = 'annual', pool: str | None = None):
    """Class-break statistics for one period, or pooled over the 12 monthly periods (pool=months: one color scale for
    every month, so a month slider compares like with like)."""
    if pool not in (None, 'months'): raise HTTPException(400, 'pool must be "months"')
    ps = MONTHS12 if pool == 'months' else [period]
    key = (_load_stamp(), variable, tuple(ps))      # pooled: the same answer for every period
    if key in _STATS: return _STATS[key]
    r = q('SELECT count(*) AS n, min(v.value) AS min, max(v.value) AS max, '
          'percentile_cont(ARRAY[0.1,0.25,0.5,0.75,0.9,0.95,0.99]) WITHIN GROUP (ORDER BY v.value) AS q, '
          'percentile_cont(ARRAY[0.1,0.25,0.5,0.75,0.9,0.95,0.99]) WITHIN GROUP (ORDER BY v.value) FILTER (WHERE v.value > 0.001 * m.mx) AS qpos, '
          'max(abs(v.value)) AS maxabs FROM grid.cell_value v JOIN grid.layer l USING (layer_id), '
          '(SELECT max(v2.value) AS mx FROM grid.cell_value v2 JOIN grid.layer l2 USING (layer_id) WHERE l2.variable = %s AND l2.period = ANY(%s) '
          ' AND l2.vintage = grid.current_vintage()) m '
          'WHERE l.variable = %s AND l.period = ANY(%s) AND l.vintage = grid.current_vintage() GROUP BY m.mx', variable, ps, variable, ps)
    if not r or not r[0]['n']:
        raise HTTPException(404, 'no such layer')
    _STATS[key] = r[0]
    return r[0]


@app.get('/api/sighting_months')
def sighting_months():
    """OBIS survey records (the map's OBIS layer) per month, for the month legend; month null = date without a month."""
    return q("""SELECT month, count(*) AS n FROM web.sightings WHERE source_group = 'survey/other'
                GROUP BY month ORDER BY month NULLS LAST""")


@app.get('/api/cell')
def cell(cell_id: int, variable: str):
    return q('SELECT l.period, v.value FROM grid.cell_value v JOIN grid.layer l USING (layer_id) '
             'WHERE v.cell_id = %s AND l.variable = %s AND l.vintage = grid.current_vintage() ORDER BY l.period',
             cell_id, variable)


@app.get('/api/layer_cog')
def layer_cog(variable: str, period: str = 'annual'):
    """COG of a grid layer: path (inside the TiTiler container, also the public download path /cogs/...) and band;
    stac = its STAC item (the map's "Download this layer" links, workstream R); display = its Web Mercator display copy for
    the low-zoom raster view (follow-up F, step s31b; same bands), or null when there is none (the page then draws path)."""
    r = q('SELECT vintage, source_path FROM grid.layer WHERE variable = %s AND period = %s AND vintage = grid.current_vintage()', variable, period)
    if not r: raise HTTPException(404, 'no such layer')
    v = r[0]['vintage']
    c = CO.cog_rel(variable, period, r[0]['source_path'])
    if not c: raise HTTPException(404, 'no COG for this layer')
    rel, band = c
    path = CO.cog_href(v, rel); out = {'path': path, 'bidx': 1, 'stac': CO.stac_href(v, rel), 'band': band, 'display': display_or(v, rel)}
    if band is None: return out
    for i, (_, desc) in enumerate(band_descriptions(path), start=1):     # multi-band file: the band named by the variable
        if desc == band: return {**out, 'bidx': i}
    raise HTTPException(404, 'band not found in COG')


@functools.lru_cache(maxsize=256)
def band_descriptions(path):
    """Band descriptions of a COG, from TiTiler's /cog/info (the band index is the same in its display copy)."""
    with urllib.request.urlopen('http://titiler:8000/cog/info?url=' + urllib.parse.quote(path), timeout=10) as r:
        return tuple(tuple(b) for b in json.load(r).get('band_descriptions', []))


@app.get('/api/sdm_response')
def sdm_response():
    """SDM v1 response curves (one covariate varied, others at their median), both backgrounds."""
    return q('SELECT background, covariate, value, suitability FROM results.sdm__sdm_response_curves ORDER BY background, covariate, value')


@app.get('/api/cell_at')
def cell_at(lon: float, lat: float, variable: str):
    """Grid cell under a point, with the layer's values across periods and the cell's outline (map click at any zoom;
    the outline lets the page analyze that one cell)."""
    # outline from the cell in the grid's own projection (geom_cm), 1 m inside its edges and densified before going to
    # lon/lat, so analyzing it counts exactly this cell (corner-only outlines left ~1e-5 slivers on the neighbors)
    c = q('SELECT cell_id, ST_AsGeoJSON(ST_Transform(ST_Segmentize(ST_Buffer(geom_cm, -1, \'join=mitre\'), 50), 4326), 7)::json AS geometry '
          'FROM grid.cell WHERE ST_Contains(geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326)) LIMIT 1', lon, lat)
    if not c: return {'cell_id': None, 'values': [], 'geometry': None}
    return {'cell_id': c[0]['cell_id'], 'values': cell(c[0]['cell_id'], variable), 'geometry': c[0]['geometry']}


@app.get('/api/sma_coverage')
def sma_coverage():
    return q('SELECT c.month, c.pct_in_active_sma, s.pct_speedweighted_risk_in_active_sma '
             'FROM results.speedzones__sma_risk_coverage_monthly c JOIN results.risk_speed__risk_speedweighted_monthly s USING (month) '
             'ORDER BY c.month')


@app.get('/api/compliance')
def compliance(zone: str | None = None):
    if zone:
        return q('SELECT * FROM results.v_sma_compliance WHERE zone_name = %s ORDER BY season', zone)
    return q('SELECT * FROM results.v_sma_compliance ORDER BY zone_name, season')


@app.get('/api/ch_units')
def ch_units():
    return q('SELECT * FROM results.critical_habitat_monthly_whales_traffic ORDER BY density_era, ch_unit, month')


@app.get('/api/sources')
def sources():
    """Sources and licenses from the tracked list in the image (no database read: the server's database changes only with
    a restore, the image with every deploy). feeds: var:/cog:/tile:/sightings:/api: patterns and 'area'."""
    lic = collections.Counter(d['license'] for d in CR.OBIS_DATASETS if int(d['narw_records'] or 0) > 0)
    return {'project': CR.public(CR.BY_ID[CR.PROJECT]), 'project_nc': CR.public(CR.BY_ID[CR.PROJECT_NC]),
            'sources': [CR.public(s) for s in CR.SOURCES],
            'obis_datasets': {'url': '/api/sources/obis_datasets.csv', 'count': len(CR.OBIS_DATASETS),
                              'right_whale_datasets_by_license': dict(lic)}}


@app.get('/api/sources/obis_datasets.csv')
def obis_datasets():
    return Response(CR.obis_csv(), media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename="obis_datasets.csv"'})


@app.get('/api/runs')
def runs():
    return q('SELECT run_id, started, finished, vintage, status FROM catalog.runs ORDER BY run_id')


# ---------------- area analysis (Documents/AREA_ANALYSIS.md; engine: area_analysis.py, shared with pipeline step s35) ----------------
class Deadline(Exception):
    """The whole analysis ran past its deadline."""


@contextmanager
def area_q(timeout_s=40, deadline_s=90):
    """One pooled read-only connection with a per-statement time limit (SET LOCAL: this transaction only) and a
    deadline for the whole request; yields q(sql, params) for area_analysis."""
    t0 = time.monotonic()
    with db() as con:
        con.execute(f"SET LOCAL statement_timeout = '{int(timeout_s)}s'")

        def qf(sql, params=()):
            if time.monotonic() - t0 > deadline_s: raise Deadline()
            return con.execute(sql, params).fetchall()
        yield qf


def _rank(qf, res):
    if (res.get('area') or {}).get('kind') == 'all': return None      # the whole domain is not ranked against its parts
    v = (res.get('risk') or {}).get('annual_per_1000km2')
    if v is None: return None
    r = qf("""SELECT count(*) FILTER (WHERE risk_annual_per_1000km2 > %s) + 1 AS rank, count(*) AS n
              FROM results.area_catalog WHERE on_grid AND kind <> 'all' AND risk_annual_per_1000km2 IS NOT NULL""", (v,))[0]
    return {'value': v, 'rank': r['rank'], 'of': r['n'],
            'basis': 'annual relative risk per 1,000 km² of ocean, compared with the ready-made areas (1 = highest)'}


@app.get('/api/areas')
def areas():
    """Ready-made areas for the picker, grouped, with bounding boxes."""
    return q("""SELECT a.area_id, a.name, a.grp, a.ord, round(a.area_km2::numeric, 1) AS area_km2, c.on_grid,
                       ST_XMin(e) AS x0, ST_YMin(e) AS y0, ST_XMax(e) AS x1, ST_YMax(e) AS y1
                FROM web.analysis_areas a JOIN results.area_catalog c USING (area_id), LATERAL ST_Envelope(a.geom) e   -- only areas s35 computed (API-04)
                ORDER BY a.ord, a.name""")


@app.get('/api/area_at')
def area_at(lon: float, lat: float):
    """Ready-made areas containing a point (smallest first), for 'pick on map'."""
    return q("""SELECT area_id, name, grp FROM web.analysis_areas WHERE kind <> 'all' AND ST_Intersects(geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326))
                ORDER BY area_km2 LIMIT 12""", lon, lat)


def _stored(area_id):
    r = q("""SELECT c.summary, ST_AsGeoJSON(ST_SimplifyPreserveTopology(a.geom, 0.001), 5) AS geom
             FROM results.area_catalog c JOIN web.analysis_areas a USING (area_id) WHERE area_id = %s""", area_id)
    if not r: raise HTTPException(404, 'no such area')
    res = r[0]['summary']
    res['caveats'], res['sources'], res['licenses'] = AA.CAVEATS, AA.SOURCES, AA.LICENSES   # current wording, not the copy stored when s35 ran
    # the rasters behind the result: always the current list (results stored before workstream R have none)
    res['layers_used'] = json.loads(_layers_used(res['area']['vintage'], bool(res['area'].get('on_grid'))))
    return res, r[0]['geom']


@functools.lru_cache(maxsize=8)
def _layers_used(vintage, on_grid):
    """AA.layers_used as a JSON string (a copy per request); it depends only on the vintage and whether the area is on the grid."""
    return json.dumps(AA.layers_used(lambda sql, params=(): q(sql, *params), vintage, on_grid))


@app.get('/api/area')
def area_get(id: str):
    """Results for a ready-made area (precomputed by s35)."""
    res, geom = _stored(id)
    with area_q() as qf: res['rank'] = _rank(qf, res)
    res['geometry'] = json.loads(geom)
    return res


# ---- drawn shapes: validated in Python before any SQL (SEC-02, API-07)
LON_RANGE, LAT_RANGE = (-100.0, -30.0), (0.0, 75.0)     # NW Atlantic study region, Gulf of St. Lawrence included
MAX_SPAN = (45.0, 30.0)                                  # degrees of longitude, latitude


def _bad(msg): raise HTTPException(400, msg)


def clean_geometry(g):
    """A GeoJSON Polygon/MultiPolygon with finite lon/lat inside the study region, at most AA.MAX_VERTICES points, rings
    closed (an open ring is closed here); returns the cleaned geometry or raises HTTPException(400)."""
    if not isinstance(g, dict) or g.get('type') not in ('Polygon', 'MultiPolygon'):
        _bad('send {"geometry": a GeoJSON Polygon or MultiPolygon}')
    c = g.get('coordinates')
    polys = [c] if g['type'] == 'Polygon' else c
    if not isinstance(polys, list) or not polys: _bad('the shape has no coordinates')
    out, xs, ys, n = [], [], [], 0
    for poly in polys:
        if not isinstance(poly, list) or not poly: _bad('each polygon needs at least one ring')
        rings = []
        for ring in poly:
            if not isinstance(ring, list) or len(ring) < 3: _bad('each ring needs at least three points')
            pts = []
            for p in ring:
                if (not isinstance(p, list) or len(p) < 2 or
                        any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in p[:2])):
                    _bad('coordinates must be [longitude, latitude] numbers')
                x, y = float(p[0]), float(p[1])
                if not (math.isfinite(x) and math.isfinite(y)): _bad('coordinates must be finite numbers')
                if not (LON_RANGE[0] <= x <= LON_RANGE[1] and LAT_RANGE[0] <= y <= LAT_RANGE[1]):
                    _bad(f'the shape must lie within {LON_RANGE[0]:.0f} to {LON_RANGE[1]:.0f} longitude and '
                         f'{LAT_RANGE[0]:.0f} to {LAT_RANGE[1]:.0f} latitude')
                pts.append([x, y]); xs.append(x); ys.append(y)
            if pts[0] != pts[-1]: pts.append(pts[0])
            if len(pts) < 4: _bad('each ring needs at least three distinct points')
            n += len(pts); rings.append(pts)
            if n > AA.MAX_VERTICES: _bad(f'the shape has more than {AA.MAX_VERTICES} vertices')
        out.append(rings)
    if max(xs) - min(xs) > MAX_SPAN[0] or max(ys) - min(ys) > MAX_SPAN[1]:
        _bad(f'the shape spans more than {MAX_SPAN[0]:.0f} degrees of longitude or {MAX_SPAN[1]:.0f} of latitude')
    return {'type': g['type'], 'coordinates': out[0] if g['type'] == 'Polygon' else out}


# ---- limits on the expensive endpoints (SEC-04): per worker process
SLOTS = threading.BoundedSemaphore(2)                    # analyses running at once
RATE_N, RATE_S = 10, 60                                  # analyses per client per minute
_hits, _hits_lock = collections.defaultdict(collections.deque), threading.Lock()


def client_key(request):
    """Right-most public address in X-Forwarded-For (ngrok adds the client; Caddy keeps it from private proxies),
    else the socket peer. Spoofed entries sit further left and are ignored."""
    xff = [s.strip() for s in request.headers.get('x-forwarded-for', '').split(',') if s.strip()]
    for a in reversed(xff):
        try:
            if ipaddress.ip_address(a).is_global: return a
        except ValueError:
            continue
    return request.client.host if request.client else 'unknown'


def rate_check(request, bucket='area', n=RATE_N, what='area analyses'):
    """At most n requests of one kind (bucket) per client per RATE_S seconds; 429 above that."""
    k, now = (bucket, client_key(request)), time.monotonic()
    with _hits_lock:
        d = _hits[k]
        while d and now - d[0] > RATE_S: d.popleft()
        if len(d) >= n: raise HTTPException(429, f'too many {what} from this address; wait a minute')
        d.append(now)
        if len(_hits) > 10_000:                          # forget idle clients
            for kk in [kk for kk, dd in _hits.items() if not dd or now - dd[-1] > RATE_S]: del _hits[kk]


def _compute(body, request):
    if not isinstance(body, dict): _bad('send {"geometry": a GeoJSON Polygon or MultiPolygon}')
    g = clean_geometry(body.get('geometry'))
    gj = json.dumps(g)
    if len(gj) > 200_000: _bad('the shape is too large to send (over 200 kB)')
    name = re.sub(r'[^\w .,()\-/]', '', str(body.get('name') or 'Drawn area'))[:80] or 'Drawn area'
    rate_check(request)
    if not SLOTS.acquire(blocking=False): raise HTTPException(503, 'the server is busy with other analyses; try again in a minute')
    try:
        with area_q() as qf:
            res = AA.summarize(qf, gj, name=name, area_id=None, kind='drawn')
            res['rank'] = _rank(qf, res)
    except AA.AreaError as e:
        raise HTTPException(400, str(e))
    except (psycopg.errors.QueryCanceled, Deadline):
        raise HTTPException(408, 'the analysis took too long; try a smaller or simpler shape')
    except (psycopg.DataError, psycopg.InternalError):    # e.g. PostGIS rejects a self-crossing shape it cannot repair
        raise HTTPException(400, 'the shape could not be read; draw it again')
    finally:
        SLOTS.release()
    res['geometry'] = g
    return res, gj


@app.post('/api/area')
def area_post(request: Request, body: dict = Body(...)):
    """Results for a drawn area: body {"geometry": GeoJSON Polygon/MultiPolygon, "name": optional}."""
    return _compute(body, request)[0]


def _origin(request):
    """The site's address as the client used it (Caddy passes Host and X-Forwarded-Proto), for absolute URLs in DATA_LINKS.txt."""
    host = request.headers.get('host', '')
    proto = request.headers.get('x-forwarded-proto', request.url.scheme)
    if not re.fullmatch(r'[A-Za-z0-9.\-]+(:\d{1,5})?', host) or proto not in ('http', 'https'): return ''
    return f'{proto}://{host}'


def _clipped(res, geom):
    """The COGs behind the result clipped to the area (clip.py), under the analysis slots (SEC-04): clipping reads up to
    ~200 files, so a busy worker answers 503 rather than queueing."""
    if not SLOTS.acquire(blocking=False): raise HTTPException(503, 'the server is busy with other analyses; try again in a minute')
    try:
        return CL.clip(geom, res['area']['vintage'], AA.cog_files(res))
    finally:
        SLOTS.release()


def _zip(res, gj, request):
    geom = json.loads(gj) if isinstance(gj, str) else gj
    clipped = _clipped(res, geom)
    files = AA.bundle_files(res, gj, origin=_origin(request), clipped=clipped)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for fn, txt in files.items(): z.writestr(fn, txt)
        for rel, b in clipped['files'].items(): z.writestr('cogs/' + rel, b, compress_type=zipfile.ZIP_STORED)   # already compressed
    slug = re.sub(r'[^a-z0-9]+', '-', res['area']['name'].lower()).strip('-')[:50] or 'area'
    return Response(buf.getvalue(), media_type='application/zip',
                    headers={'Content-Disposition': f'attachment; filename="right-whale-area-{slug}.zip"'})


@app.get('/api/area/bundle')
def area_bundle_get(request: Request, id: str):
    res, geom = _stored(id)
    return _zip(res, geom, request)


@app.post('/api/area/bundle')
def area_bundle_post(request: Request, body: dict = Body(...)):
    res, gj = _compute(body, request)
    return _zip(res, gj, request)


# ---- 'Show cells used': the grid cells an analysis counts, each with the fraction of the cell inside the area
# (AA.cell_features uses the same AA.cells() call as the analysis, so the map shows exactly what was counted)
CELLS_RATE_N = 20                                        # cell layers per client per minute (own bucket, not the analyses')


@functools.lru_cache(maxsize=128)
def _stored_cells(area_id, vintage):
    """Cells of a ready-made area as a JSON string; cached per vintage (the areas and the grid change only with a reload)."""
    r = q('SELECT ST_AsGeoJSON(geom) AS g, kind FROM web.analysis_areas WHERE area_id = %s', area_id)
    if not r: raise HTTPException(404, 'no such area')
    if r[0]['kind'] == 'all':                            # the whole model domain: every model cell, too many to draw
        return json.dumps({'type': 'FeatureCollection', 'features': [], 'all_model_cells': True})
    with area_q() as qf: return json.dumps(AA.cell_features(qf, r[0]['g']))


@app.get('/api/area_cells')
def area_cells_get(id: str):
    """Cells counted for a ready-made area: GeoJSON cells with f (fraction inside); n_cells, cells_sum, too_many."""
    v = q('SELECT grid.current_vintage() AS v')[0]['v']
    try:
        return Response(_stored_cells(id, v), media_type='application/json')
    except (psycopg.errors.QueryCanceled, Deadline):
        raise HTTPException(408, 'listing the cells took too long')


@app.post('/api/area_cells')
def area_cells_post(request: Request, body: dict = Body(...)):
    """Cells counted for a drawn area: body {"geometry": GeoJSON Polygon/MultiPolygon}; the same checks as POST /api/area."""
    if not isinstance(body, dict): _bad('send {"geometry": a GeoJSON Polygon or MultiPolygon}')
    gj = json.dumps(clean_geometry(body.get('geometry')))
    if len(gj) > 200_000: _bad('the shape is too large to send (over 200 kB)')
    rate_check(request, 'cells', CELLS_RATE_N, 'cell-layer requests')
    if not SLOTS.acquire(blocking=False): raise HTTPException(503, 'the server is busy with other analyses; try again in a minute')
    try:
        with area_q() as qf:
            AA.check_geometry(qf, gj)
            return AA.cell_features(qf, gj)
    except AA.AreaError as e:
        raise HTTPException(400, str(e))
    except (psycopg.errors.QueryCanceled, Deadline):
        raise HTTPException(408, 'listing the cells took too long; try a smaller shape')
    except (psycopg.DataError, psycopg.InternalError):
        raise HTTPException(400, 'the shape could not be read; draw it again')
    finally:
        SLOTS.release()


@app.get('/report')
def report_page():
    return FileResponse(os.path.join(HERE, 'static', 'report.html'), headers={'Cache-Control': 'no-cache'})


@app.get('/pipeline')
def pipeline_page():
    return FileResponse(os.path.join(HERE, 'static', 'pipeline.html'), headers={'Cache-Control': 'no-cache'})   # data lifecycle explainer (static, no scripts)


app.mount('/static', StaticFiles(directory=os.path.join(HERE, 'static')), name='static')


@app.get('/')
def index():
    return FileResponse(os.path.join(HERE, 'static', 'index.html'), headers={'Cache-Control': 'no-cache'})   # always revalidate the page
