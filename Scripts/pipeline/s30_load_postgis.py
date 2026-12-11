"""Step 30. Load the pipeline's outputs into PostGIS (ROADMAP Phase 2). Run after the pipeline: rw.sh --steps s30
Database: the 'rightwhale' service in infra/pg_service.conf (infra/setup_db.py creates it; layout in sql/01_schema.sql).
Real mode loads; verification mode (RW_VERIFY=1) only CHECKS the database against the files and writes nothing to it
(read-only session; check results go only to Data/_verify/verification_results.csv).

What goes where (one run = one row in catalog.runs, tagged with a vintage built from rw_config.py):
  * GeoPackage layers (Data/processed/rightwhale.gpkg) -> reference.* / regulatory.* / science.* in EPSG:4326, with
    vintage and run_id columns; registered in catalog.layers (schema from rw_common.schema_for). Tables hold the current
    version: refilled in place when their columns are unchanged (dependent views and grants stay; PIPE-03), else re-created.
  * Observations: OBIS sightings -> obs.sightings_obis, eMOLT tows -> obs.emolt_tows, iNaturalist (s40b) -> obs.sightings_inat
    (points, 4326), replaced.
  * Result tables (every CSV in Data/processed) -> results.<folder>_<name> with vintage/run_id, replaced.
  * 5 km grid: grid.cell (the Duke 408 x 518 grid, created once) and grid.cell_value (every raster on that grid plus the
    Duke density months). cell_value keeps EVERY vintage: values for the current vintage are replaced, other vintages stay,
    so the dashboard can compare refreshes.
  * catalog.files: every processed .tif/.csv with size, sha256 and (rasters) footprint.
Checks after loading (and in verification mode): feature counts, row counts, and per-raster value counts and sums
against the files. Results go to Data/_verify/verification_results.csv (step s30) and, in real mode, catalog.verification."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import io, re, csv, time, hashlib, subprocess
import numpy as np, pandas as pd, psycopg2
os.environ.setdefault('PGSERVICEFILE', PROJ + '/infra/pg_service.conf')
SRC = PROC_REAL                           # the loader always reads the real outputs
VINTAGE = f'ais{AIS_YEAR}_duke{DUKE_VERSION}_glorys{GLORYS_EXT_END}_obis{OBIS_PULL}'
con = psycopg2.connect(service='rightwhale'); con.autocommit = False
if VERIFY: con.set_session(readonly=True)   # verification never writes to the database (PIPE-02)
cur = con.cursor()
checks = []


def chk(output, ok, detail, close=False):
    st = 'PASS' if ok else ('CLOSE' if close else 'DIFF'); checks.append([output, st, detail])
    if st != 'PASS' or not globals().get('QUIET', True): print(f'{st:5s} {output}: {detail}')


def pg_ident(s): return re.sub(r'[^a-z0-9_]', '_', s.lower())[:60]


def copy_df(df, table):
    buf = io.StringIO(); df.to_csv(buf, index=False, header=False, na_rep='\\N'); buf.seek(0)
    cur.copy_expert(f'COPY {table} ({",".join(df.columns)}) FROM STDIN WITH (FORMAT csv, NULL \'\\N\')', buf)


def table_columns(table, skip=('vintage', 'run_id')):
    """{column: type} of an existing table (None if it does not exist), without the given columns."""
    cur.execute('SELECT to_regclass(%s)', (table,))
    if cur.fetchone()[0] is None: return None
    cur.execute("SELECT attname, format_type(atttypid, atttypmod) FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0 "
                "AND NOT attisdropped", (table,))
    return {c: t for c, t in cur.fetchall() if c not in skip}


def create_from_df(df, table, extra=()):
    """Replace a table's rows with df. If the table exists with the same columns (plus `extra`, which the caller fills),
    it is emptied and refilled in this transaction, so views built on it (web.sightings, tiles.*) and the reader's grants
    stay, and readers see the old rows until commit (code review PIPE-03). Otherwise it is dropped and re-created
    (dependent views go; run_all always runs s32/s34 after s30). Returns True if refilled in place."""
    typ = lambda s: 'double precision' if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s) else 'text'
    want = {c: typ(df[c]) for c in df.columns}
    have = table_columns(table, skip=('vintage', 'run_id') + tuple(extra))
    if have == want:
        cur.execute(f'TRUNCATE {table}')
        copy_df(df, table)
        cur.execute(f'UPDATE {table} SET vintage = %s, run_id = %s', (VINTAGE, RUN))
        return True
    cur.execute(f'DROP TABLE IF EXISTS {table} CASCADE')   # dependent views are recreated by s32/s34
    cur.execute(f'CREATE TABLE {table} (' + ', '.join(f'{c} {t}' for c, t in want.items()) + ')')
    copy_df(df, table)
    return False


git = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=PROJ, capture_output=True, text=True).stdout.strip()
cfg = {k: v for k, v in globals().items() if k.isupper() and k in open(PIPE + '/rw_config.py').read() and isinstance(v, (str, int, float, list, tuple, dict))}
if not VERIFY:
    cur.execute("UPDATE catalog.runs SET status='failed', finished=now(), notes=coalesce(notes,'') || ' interrupted (found running at next load)' WHERE status='running'")
    cur.execute('INSERT INTO catalog.runs (kind, vintage, git_commit, config) VALUES (%s,%s,%s,%s) RETURNING run_id',
                ('load', VINTAGE, git, json.dumps(cfg, default=str)))
    RUN = cur.fetchone()[0]; con.commit()
else:
    cur.execute('SELECT max(run_id) FROM catalog.runs WHERE kind = %s AND vintage = %s AND status = %s', ('load', VINTAGE, 'ok'))
    RUN = cur.fetchone()[0]
log('vintage', VINTAGE, 'run', RUN, 'verify-only' if VERIFY else 'load')

# ---------------- 1. GeoPackage layers ----------------
gp = ogr.Open(SRC + '/rightwhale.gpkg')
layers = [gp.GetLayer(i).GetName() for i in range(gp.GetLayerCount())]
nfeat = {l: gp.GetLayerByName(l).GetFeatureCount() for l in layers}; gp = None
UNOFFICIAL = {'dfo_2025_important_habitat_digitized', 'boston_tss_centerlines', 'boston_tss_corridors', 'speed_zones_ca_tc_' + str(CA_ORDER_YEAR)}
for l in layers:
    tgt = f'{schema_for(l)}.{pg_ident(l)}'
    if not VERIFY:
        gdal.VectorTranslate(f'PG:service=rightwhale', SRC + '/rightwhale.gpkg', layers=[l], layerName=f'staging.{pg_ident(l)}',
                             dstSRS='EPSG:4326', geometryType='PROMOTE_TO_MULTI',
                             layerCreationOptions=['GEOMETRY_NAME=geom', 'FID=fid', 'OVERWRITE=YES', 'SPATIAL_INDEX=GIST'],
                             accessMode='overwrite')
        stg = f'staging.{pg_ident(l)}'; scols = table_columns(stg)
        if table_columns(tgt) == scols:      # same columns: refill in place, keeping dependent views and grants (PIPE-03)
            cl = ', '.join(f'"{c}"' for c in scols)
            cur.execute(f'TRUNCATE {tgt}')
            cur.execute(f'INSERT INTO {tgt} ({cl}, vintage, run_id) SELECT {cl}, %s, %s FROM {stg}', (VINTAGE, RUN))
            cur.execute(f'DROP TABLE {stg}')
        else:
            cur.execute(f'DROP TABLE IF EXISTS {tgt} CASCADE')
            cur.execute(f'ALTER TABLE {stg} SET SCHEMA {schema_for(l)}')
            cur.execute(f'ALTER TABLE {tgt} ADD COLUMN vintage text DEFAULT %s, ADD COLUMN run_id int DEFAULT %s', (VINTAGE, RUN))
        cur.execute('INSERT INTO catalog.layers VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (table_name) DO UPDATE SET '
                    'source_file=EXCLUDED.source_file, vintage=EXCLUDED.vintage, run_id=EXCLUDED.run_id, features=EXCLUDED.features, '
                    'geom_type=EXCLUDED.geom_type, unofficial=EXCLUDED.unofficial',
                    (tgt, 'Data/processed/rightwhale.gpkg', l, VINTAGE, RUN, nfeat[l], None, l in UNOFFICIAL, None))
        con.commit()
    cur.execute(f'SELECT count(*), max(ST_GeometryType(geom)) FROM {tgt}'); n, gt_ = cur.fetchone()
    if not VERIFY: cur.execute('UPDATE catalog.layers SET geom_type = %s WHERE table_name = %s', (gt_, tgt)); con.commit()
    chk('table:' + tgt, n == nfeat[l], f'features {n} vs {nfeat[l]} in the GeoPackage')

# ---------------- 2. observations ----------------
obs = pd.read_csv(RAW + '/' + F('obis'), low_memory=False)
obs = obs.rename(columns=lambda c: pg_ident(c))
emolt = pd.read_csv(RAW + '/' + F('emolt'), skiprows=[1])   # line 2 is the ERDDAP units row
emolt = emolt.rename(columns=lambda c: pg_ident(c))
inat = pd.read_csv(RAW + '/' + F('inat'))            # iNaturalist research grade (s40b); public locations obscured ~28 km
obs['source_group'] = np.where(obs['datasetname'].astype(str).str.contains('iNaturalist', na=False), 'iNaturalist',
                      np.where(obs['datasetname'].astype(str).str.startswith('Happywhale'), 'Happywhale',
                      np.where(obs['dataset_id'].astype(str) == '7a4427f6-67ee-4cc1-b95f-3045523420a1', 'SanctSound acoustic', 'survey/other')))
for df, tbl, lon, lat in ((obs, 'obs.sightings_obis', 'decimallongitude', 'decimallatitude'), (emolt, 'obs.emolt_tows', 'longitude', 'latitude'),
                          (inat, 'obs.sightings_inat', 'longitude', 'latitude')):
    if not VERIFY:
        if not create_from_df(df, tbl, extra=('geom',)):
            cur.execute(f'ALTER TABLE {tbl} ADD COLUMN geom geometry(Point, 4326), ADD COLUMN vintage text, ADD COLUMN run_id int')
            cur.execute(f'CREATE INDEX ON {tbl} USING gist (geom)')
            cur.execute(f'UPDATE {tbl} SET vintage = %s, run_id = %s', (VINTAGE, RUN))
        cur.execute(f'UPDATE {tbl} SET geom = ST_SetSRID(ST_MakePoint({lon}::float8, {lat}::float8), 4326) WHERE {lon} IS NOT NULL AND {lat} IS NOT NULL')
        con.commit()
    cur.execute(f'SELECT count(*) FROM {tbl}'); n = cur.fetchone()[0]
    chk('table:' + tbl, n == len(df), f'rows {n} vs {len(df)} in the file')
# cross-check: iNaturalist observations already present in the OBIS download (same date, same obscured coordinates)
cur.execute("""SELECT count(*) FROM obs.sightings_inat i WHERE EXISTS (SELECT 1 FROM obs.sightings_obis o
               WHERE o.source_group = 'iNaturalist' AND left(o.eventdate, 10) = i.observed_on AND ST_DWithin(o.geom, i.geom, 0.001))""")
n_match = cur.fetchone()[0]; cur.execute("SELECT count(*) FROM obs.sightings_obis WHERE source_group = 'iNaturalist'"); n_obis_inat = cur.fetchone()[0]
log('iNaturalist observations also in OBIS:', n_match, 'of', len(inat), '| OBIS records tagged iNaturalist:', n_obis_inat)
chk('crosscheck:inat_in_obis', n_match >= 0.9 * n_obis_inat, f'{n_match} matched vs {n_obis_inat} iNaturalist records in OBIS')

# ---------------- 3. result tables ----------------
for root, _, fs in os.walk(SRC):
    for f in sorted(fs):
        if not f.endswith('.csv'): continue
        rel = os.path.relpath(os.path.join(root, f), SRC)
        tbl = 'results.' + pg_ident(rel[:-4].replace('/', '__'))
        df = pd.read_csv(os.path.join(root, f)); df.columns = [pg_ident(c) or f'col{i}' for i, c in enumerate(df.columns)]
        if not VERIFY:
            if not create_from_df(df, tbl):
                cur.execute(f'ALTER TABLE {tbl} ADD COLUMN vintage text, ADD COLUMN run_id int')
                cur.execute(f'UPDATE {tbl} SET vintage = %s, run_id = %s', (VINTAGE, RUN))
            cur.execute(f"COMMENT ON TABLE {tbl} IS %s", (f'from Data/processed/{rel}',)); con.commit()
        cur.execute(f'SELECT count(*) FROM {tbl}'); n = cur.fetchone()[0]
        chk('table:' + tbl, n == len(df), f'rows {n} vs {len(df)} in {rel}')

# ---------------- 4. grid ----------------
cur.execute('SELECT count(*) FROM grid.cell'); ncell = cur.fetchone()[0]
if ncell == 0 and not VERIFY:
    valid = np.zeros((H, W), bool)
    for m in range(1, 13): valid |= np.isfinite(duke('density', '2010-2019', m))
    rows = []
    for r in range(H):
        for c in range(W):
            x0 = GT[0] + c * GT[1]; y0 = GT[3] + r * GT[5]; x1 = x0 + GT[1]; y1 = y0 + GT[5]
            rows.append((r * W + c, r, c, f'SRID=910001;POLYGON(({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0}))', bool(valid[r, c])))
    buf = io.StringIO(); csv.writer(buf).writerows(rows); buf.seek(0)
    cur.execute('CREATE TEMP TABLE c0 (cell_id int, row int, col int, g text, in_model boolean)')
    cur.copy_expert('COPY c0 FROM STDIN WITH (FORMAT csv)', buf)
    cur.execute('INSERT INTO grid.cell SELECT cell_id, row, col, ST_GeomFromEWKT(g), ST_Transform(ST_GeomFromEWKT(g), 4326), in_model FROM c0')
    con.commit(); ncell = len(rows); log('grid.cell created', ncell)
chk('table:grid.cell', ncell == W * H, f'cells {ncell} vs {W}x{H}')

# rasters on the Duke grid -> (variable, period, array)
ERAS_ALL = (('2010-2019', '2010_2019'), ('2003-2009', '2003_2009')); ERAS_NEW = (('2010-2019', '2010_2019'),)
def grid_rasters():
    STATS = [('density', 'density', 'animals per 100 km2', ERAS_ALL), ('cv', 'cv', 'coefficient of variation', ERAS_ALL),
             ('standard_error', 'se', 'animals per 100 km2 (SE)', ERAS_NEW), ('5_percent', 'p05', 'animals per 100 km2 (5th percentile)', ERAS_NEW),
             ('95_percent', 'p95', 'animals per 100 km2 (95th percentile)', ERAS_NEW)]       # se/p05/p95: area-analysis uncertainty
    for stat, short, units, eras in STATS:
        for m in range(1, 13):
            for era, tag in eras:
                yield (f'duke_{short}_{tag}', f'{m:02d}', f'Data/raw/{F("duke_raster")}'.replace('{era}', era).replace('{eraf}', tag).replace('{stat}', stat).replace('{m:02d}', f'{m:02d}'),
                       lambda e=era, mm=m, st=stat: duke(st, e, mm), units, 'Duke MGEL v' + DUKE_VERSION)
    for root, _, fs in os.walk(SRC):
        for f in sorted(fs):
            if not f.endswith('.tif'): continue
            p = os.path.join(root, f); d = gdal.Open(p)
            if (d.RasterXSize, d.RasterYSize) != (W, H) or max(abs(a - b) for a, b in zip(d.GetGeoTransform(), GT)) > 1e-6: continue
            rel = os.path.relpath(p, SRC); stem = rel[:-4].replace('/', '__')
            mm = re.match(r'(.*)_month(\d\d)$', stem) or re.match(r'(.*)_(\d{4})_(\d\d)$', stem)
            wym = re.match(r'(.*)_(wy\d{4})$', stem)                              # ..._wyYYYY: water-year layers
            for b in range(1, d.RasterCount + 1):
                bn = d.GetRasterBand(b).GetDescription() if d.RasterCount > 1 else ''
                if wym: var, per = wym.group(1), wym.group(2)
                elif mm: var, per = mm.group(1), mm.group(mm.lastindex)        # ..._monthMM or ..._YYYY_MM
                elif stem.endswith(('_annual', '_annual_sum')): var, per = stem, 'annual'
                else: var, per = stem, 'all'
                if bn: var = f'{var}__{pg_ident(bn)}'
                yield (pg_ident(var), per, 'Data/processed/' + rel, (lambda pp=p, bb=b: read(pp, bb)), '', rel)


# values are stored for cells in the Duke model OR in the ocean (GEBCO 5 km mean depth < 0, step 06), so layers that reach
# beyond the whale model (temperature, SDM, traffic, gear, covariates) keep their values there (popups, zoom >= 7 cells and
# area results work everywhere the map shows them); land cells never get values (AIS rasters carry zeros on land)
depth5 = read(SRC + '/covariates/cov_depth_m_5km.tif').ravel()
OCEAN = np.isfinite(depth5) & (depth5 < 0)
if not VERIFY:
    cur.execute('ALTER TABLE grid.cell ADD COLUMN IF NOT EXISTS ocean boolean NOT NULL DEFAULT false')
    cur.execute('UPDATE grid.cell SET ocean = c.o FROM unnest(%s::int[], %s::bool[]) AS c(id, o) WHERE cell_id = c.id AND ocean IS DISTINCT FROM c.o',
                (list(range(W * H)), OCEAN.tolist()))
    con.commit()
    cur.execute('SELECT count(*) FILTER (WHERE ocean) FROM grid.cell'); n_oc = cur.fetchone()[0]
    chk('table:grid.cell ocean', n_oc == int(OCEAN.sum()), f'ocean cells {n_oc} vs {int(OCEAN.sum())} in cov_depth_m_5km')
cur.execute('SELECT cell_id FROM grid.cell WHERE in_model'); DOMAIN = OCEAN.copy(); DOMAIN[[r[0] for r in cur.fetchall()]] = True
vars_seen = set(); nl = 0; seen = {}
for var, per, path, getter, units, note in grid_rasters():
    if (var, per) in seen:     # pg_ident() cuts names to 60 characters: two rasters must never load into one layer (PIPE-12)
        raise RuntimeError(f'grid layer name collision: {var}/{per} from {path} and {seen[(var, per)]}')
    seen[(var, per)] = path
    a = getter().ravel(); idx = np.flatnonzero(np.isfinite(a) & DOMAIN); vals = a[idx].astype(np.float32)
    fs = float(vals.astype(np.float64).sum()); vars_seen.add(var); nl += 1
    if not VERIFY:
        cur.execute('DELETE FROM grid.layer WHERE variable=%s AND period=%s AND vintage=%s', (var, per, VINTAGE))   # cascades to values
        cur.execute('INSERT INTO grid.layer (variable, period, vintage, units, source_path, run_id, n_cells, sum_value) '
                    'VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING layer_id', (var, per, VINTAGE, units or None, path, RUN, len(vals), fs))
        lid = cur.fetchone()[0]
        buf = io.StringIO(); np.savetxt(buf, np.column_stack([np.full(len(idx), lid), idx, vals]), fmt=['%d', '%d', '%.9g'], delimiter=','); buf.seek(0)
        cur.copy_expert('COPY grid.cell_value (layer_id, cell_id, value) FROM STDIN WITH (FORMAT csv)', buf)
        con.commit()
    cur.execute('SELECT count(*), coalesce(sum(v.value::float8), 0) FROM grid.cell_value v JOIN grid.layer l USING (layer_id) '
                'WHERE l.variable=%s AND l.period=%s AND l.vintage=%s', (var, per, VINTAGE))
    n, s = cur.fetchone()
    chk(f'grid:{var}/{per}', n == len(vals) and abs(s - fs) <= 1e-6 * max(1.0, abs(fs)), f'values {n} vs {len(vals)}; sum {s:.6g} vs {fs:.6g}')
log('grid layers', nl, 'variables', len(vars_seen))
# layers of this vintage whose raster no longer exists (renamed or deleted) are removed, so the dashboard never lists them (PIPE-12)
cur.execute('SELECT layer_id, variable, period FROM grid.layer WHERE vintage = %s', (VINTAGE,))
stale = [r for r in cur.fetchall() if (r[1], r[2]) not in seen]
if stale and not VERIFY:
    cur.execute('DELETE FROM grid.layer WHERE layer_id = ANY(%s)', ([r[0] for r in stale],)); con.commit()
    log('stale grid layers removed:', [f'{v}/{p}' for _, v, p in stale])
chk('grid:no stale layers in this vintage', VERIFY is False or not stale, f'{len(stale)} layer(s) without a raster: ' + ', '.join(f'{v}/{p}' for _, v, p in stale[:5]))

# ---------------- 5. file catalog ----------------
if not VERIFY:
    for root, _, fs in os.walk(SRC):
        for f in fs:
            if not f.endswith(('.tif', '.csv', '.gpkg')): continue
            p = os.path.join(root, f); rel = os.path.relpath(p, PROJ)
            h = hashlib.sha256(); fh = open(p, 'rb')
            for blk in iter(lambda: fh.read(1 << 22), b''): h.update(blk)
            fh.close(); fp = None; crs = None; bands = None
            if f.endswith('.tif'):
                d = gdal.Open(p); g = d.GetGeoTransform(); bands = d.RasterCount; crs = d.GetSpatialRef().GetName() if d.GetSpatialRef() else None
                xs = [g[0], g[0] + d.RasterXSize * g[1]]; ys = [g[3], g[3] + d.RasterYSize * g[5]]
                wkt = d.GetProjection(); fp = (min(xs), min(ys), max(xs), max(ys), wkt)
            cur.execute('DELETE FROM catalog.files WHERE path=%s AND vintage=%s', (rel, VINTAGE))
            if fp:
                srs = osr.SpatialReference(); srs.ImportFromWkt(fp[4]); srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
                w84 = osr.SpatialReference(); w84.ImportFromEPSG(4326); w84.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
                ring = ogr.CreateGeometryFromWkt(f'POLYGON(({fp[0]} {fp[1]},{fp[2]} {fp[1]},{fp[2]} {fp[3]},{fp[0]} {fp[3]},{fp[0]} {fp[1]}))')
                ring.Segmentize((fp[2] - fp[0]) / 20); ring.AssignSpatialReference(srs); ring.TransformTo(w84)
                fpw = 'SRID=4326;' + ogr.ForceToMultiPolygon(ring).ExportToWkt()
            else: fpw = None
            cur.execute('INSERT INTO catalog.files (run_id, path, kind, theme, vintage, crs, bands, bytes, sha256, footprint) '
                        'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,ST_GeomFromEWKT(%s))',
                        (RUN, rel, 'raster' if f.endswith('.tif') else 'table' if f.endswith('.csv') else 'vector',
                         os.path.relpath(root, SRC).split('/')[0], VINTAGE, crs, bands, os.path.getsize(p), h.hexdigest(), fpw))
    cur.execute("DELETE FROM catalog.verification WHERE run_id=%s", (RUN,))
    con.commit()

# ---------------- record checks ----------------
now = time.strftime('%Y-%m-%d %H:%M')
if not VERIFY:
    cur.executemany('INSERT INTO catalog.verification VALUES (%s,%s,%s,%s,%s,%s)', [(RUN, now, 's30', o, st, d) for o, st, d in checks])
    bad = sum(1 for c in checks if c[1] != 'PASS')
    cur.execute('UPDATE catalog.runs SET finished=now(), status=%s, notes=%s WHERE run_id=%s', ('ok' if bad == 0 else 'failed', f'{len(checks)} checks, {bad} not PASS', RUN))
con.commit()
with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh:
    csv.writer(fh).writerows([[now, 's30', o, st, d] for o, st, d in checks])
from collections import Counter
log('s30 checks', dict(Counter(c[1] for c in checks)))
cur.execute("SELECT pg_size_pretty(pg_database_size('rightwhale'))"); log('database size', cur.fetchone()[0])
con.close()
