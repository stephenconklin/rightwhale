"""RightWhale dashboard API (FastAPI). Read-only queries against the PostGIS database; serves the web page from /static.
Endpoints (all GET, JSON):
  /api/health                       database reachable, current vintage
  /api/layers                       grid variables with their periods (for the layer picker)
  /api/layer_stats?variable&period  quantile breaks for colouring a grid layer
  /api/cell?cell_id&variable        one cell's values over periods (click a cell on the map)
  /api/action_area                  monthly whales, risk (annual traffic) and risk (monthly traffic) in the action area
  /api/sma_coverage                 monthly share of risk inside active U.S. SMAs (plain and speed-weighted)
  /api/compliance?zone              share of >= 65 ft vessel distance above 10 / 12 kn per season (NOAA metrics, 2008-2026)
  /api/cumulative?wv&wg&ww          cumulative-index scenario: action-area total per month for chosen stressor weights
  /api/ch_units                     expected whales and traffic per critical-habitat unit and month
  /api/runs                         load history (catalog.runs)
"""
import os, json, functools, urllib.parse, urllib.request
from contextlib import contextmanager
import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

DSN = (f"host={os.environ.get('PGHOST', 'db')} port={os.environ.get('PGPORT', '5432')} dbname={os.environ['POSTGRES_DB']} "
       f"user={os.environ['POSTGRES_USER']} password={os.environ['POSTGRES_PASSWORD']}")
app = FastAPI(title='RightWhale dashboard API', docs_url='/api/docs', openapi_url='/api/openapi.json')
HERE = os.path.dirname(os.path.abspath(__file__))


@contextmanager
def db():
    with psycopg.connect(DSN, row_factory=dict_row) as con:
        con.execute('SET default_transaction_read_only = on')
        yield con


def q(sql, *args):
    with db() as con:
        return con.execute(sql, args).fetchall()


@app.get('/api/health')
def health():
    r = q('SELECT max(vintage) AS vintage, count(*) AS layers FROM grid.layer')[0]
    return {'ok': True, **r}


@app.get('/api/layers')
def layers():
    rows = q('SELECT variable, array_agg(period ORDER BY period) AS periods, max(units) AS units FROM grid.layer '
             'WHERE vintage = (SELECT max(vintage) FROM grid.layer) GROUP BY variable ORDER BY variable')
    return rows


@app.get('/api/layer_stats')
def layer_stats(variable: str, period: str = 'annual'):
    r = q('SELECT count(*) AS n, min(v.value) AS min, max(v.value) AS max, '
          'percentile_cont(ARRAY[0.1,0.25,0.5,0.75,0.9,0.95,0.99]) WITHIN GROUP (ORDER BY v.value) AS q, '
          'percentile_cont(ARRAY[0.1,0.25,0.5,0.75,0.9,0.95,0.99]) WITHIN GROUP (ORDER BY v.value) FILTER (WHERE v.value > 0.001 * m.mx) AS qpos, '
          'max(abs(v.value)) AS maxabs FROM grid.cell_value v JOIN grid.layer l USING (layer_id), '
          '(SELECT max(v2.value) AS mx FROM grid.cell_value v2 JOIN grid.layer l2 USING (layer_id) WHERE l2.variable = %s AND l2.period = %s '
          ' AND l2.vintage = (SELECT max(vintage) FROM grid.layer)) m '
          'WHERE l.variable = %s AND l.period = %s AND l.vintage = (SELECT max(vintage) FROM grid.layer) GROUP BY m.mx', variable, period, variable, period)
    if not r or not r[0]['n']:
        raise HTTPException(404, 'no such layer')
    return r[0]


@app.get('/api/cell')
def cell(cell_id: int, variable: str):
    return q('SELECT l.period, v.value FROM grid.cell_value v JOIN grid.layer l USING (layer_id) '
             'WHERE v.cell_id = %s AND l.variable = %s AND l.vintage = (SELECT max(vintage) FROM grid.layer) ORDER BY l.period',
             cell_id, variable)


@app.get('/api/layer_cog')
def layer_cog(variable: str, period: str = 'annual'):
    """COG path (inside the TiTiler container) for a grid layer, for the low-zoom raster view."""
    r = q('SELECT vintage, source_path FROM grid.layer WHERE variable = %s AND period = %s AND vintage = (SELECT max(vintage) FROM grid.layer)', variable, period)
    if not r: raise HTTPException(404, 'no such layer')
    v, src = r[0]['vintage'], r[0]['source_path'] or ''
    if variable.startswith(('duke_density_', 'duke_cv_')):
        return {'path': f"/cogs/{v}/duke/{variable}_month{period}.tif", 'bidx': 1}
    if not src.startswith('Data/processed/'):
        raise HTTPException(404, 'no COG for this layer')
    path = f"/cogs/{v}/{src[len('Data/processed/'):]}"
    rest = variable.split('__', 1)[-1]
    if '__' not in rest:
        return {'path': path, 'bidx': 1}
    band = rest.split('__')[-1]               # multi-band file: the variable ends with the band description
    for i, (_, desc) in enumerate(band_descriptions(path), start=1):
        if desc == band: return {'path': path, 'bidx': i}
    raise HTTPException(404, 'band not found in COG')


@functools.lru_cache(maxsize=256)
def band_descriptions(path):
    """Band descriptions of a COG, from TiTiler's /cog/info (the API container has no data mount)."""
    with urllib.request.urlopen('http://titiler:8000/cog/info?url=' + urllib.parse.quote(path), timeout=10) as r:
        return tuple(tuple(b) for b in json.load(r).get('band_descriptions', []))


@app.get('/api/sdm_response')
def sdm_response():
    """SDM v1 response curves (one covariate varied, others at their median), both backgrounds."""
    return q('SELECT background, covariate, value, suitability FROM results.sdm__sdm_response_curves ORDER BY background, covariate, value')


@app.get('/api/cell_at')
def cell_at(lon: float, lat: float, variable: str):
    """Grid cell under a point, with the layer's values across periods (map click at any zoom)."""
    c = q('SELECT cell_id FROM grid.cell WHERE ST_Contains(geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326)) LIMIT 1', lon, lat)
    if not c: return {'cell_id': None, 'values': []}
    return {'cell_id': c[0]['cell_id'], 'values': cell(c[0]['cell_id'], variable)}


@app.get('/api/action_area')
def action_area():
    return q('SELECT w.month, w.expected_whales, r.risk_annual_traffic, r.risk_monthly_traffic '
             'FROM results.v_whales_monthly_action_area w JOIN results.v_risk_traffic_comparison_action_area r USING (vintage, month) '
             'WHERE w.vintage = (SELECT max(vintage) FROM grid.layer) ORDER BY w.month')


@app.get('/api/sma_coverage')
def sma_coverage():
    return q('SELECT c.month, c.pct_in_active_sma, s.pct_speedweighted_risk_in_active_sma, c.pct_action_area_in_active_sma '
             'FROM results.speedzones__sma_risk_coverage_monthly c JOIN results.risk_speed__risk_speedweighted_monthly s USING (month) '
             'ORDER BY c.month')


@app.get('/api/compliance')
def compliance(zone: str | None = None):
    if zone:
        return q('SELECT * FROM results.v_sma_compliance WHERE zone_name = %s ORDER BY season', zone)
    return q('SELECT * FROM results.v_sma_compliance ORDER BY zone_name, season')


@app.get('/api/cumulative')
def cumulative(wv: float = Query(1, ge=0, le=5), wg: float = Query(1, ge=0, le=5), ww: float = Query(0.3, ge=0, le=5)):
    return q('SELECT month, index_total FROM results.cumulative_scenario(%s, %s, %s)', wv, wg, ww)


@app.get('/api/ch_units')
def ch_units():
    return q('SELECT * FROM results.critical_habitat_monthly_whales_traffic ORDER BY density_era, ch_unit, month')


@app.get('/api/runs')
def runs():
    return q('SELECT run_id, started, finished, vintage, git_commit, status, notes FROM catalog.runs ORDER BY run_id')


app.mount('/static', StaticFiles(directory=os.path.join(HERE, 'static')), name='static')


@app.get('/')
def index():
    return FileResponse(os.path.join(HERE, 'static', 'index.html'), headers={'Cache-Control': 'no-cache'})   # always revalidate the page
