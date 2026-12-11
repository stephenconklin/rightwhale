"""Step 38. GeoParquet: bulk, analysis-ready tables (cloud-native plan, workstream B; Documents/CLOUD_NATIVE_PLAN.md).

The project's results as files that QGIS (3.36+), geopandas, GDAL or DuckDB open directly, locally or over HTTP with Range
requests (a bbox filter reads only the row groups it needs). Served read-only by Caddy at /parquet/<vintage>/<file>
(workstream 0) and listed in the STAC catalog's `tables` collection (s36, which runs after this step).

  Data/public/parquet/<vintage>/grid_<vintage>.parquet         one row per 5 km cell with data (in_model OR ocean): cell_id,
                                                               row, col, in_model, ocean, one float32 column per grid layer
                                                               of the vintage (363, named <variable>__<period>; null where
                                                               the layer has no value), the cell polygon (WGS 84)
  Data/public/parquet/<vintage>/grid_layers_<vintage>.parquet  its data dictionary: one row per layer column (variable,
                                                               period, units, description, cell count, sum, license,
                                                               sources, COG and STAC item URLs); plain Parquet
  Data/public/parquet/<vintage>/areas_<vintage>.parquet        the 98 ready-made areas: geometry and headline results from
                                                               results.area_catalog (no SDM values: CC BY-NC; the full
                                                               result of each area is at its results_url)
  Data/public/parquet/<vintage>/sightings_<vintage>.parquet    the right whale records the dashboard map shows that may be
                                                               redistributed: OBIS records of datasets with a license
                                                               (catalog.obis_datasets.redistribute) and the iNaturalist
                                                               observations of the map (web.inat_sightings: CC-licensed),
                                                               each with its own license, credit and source
  Data/public/parquet/<vintage>/LICENSE.txt                    licenses and required credits of the files

Format: GeoParquet 1.1.0, written with pyarrow by this step (the `geo` metadata, the WKB geometry column and a bbox
covering column `bbox` {xmin, ymin, xmax, ymax}); CRS OGC:CRS84 (WGS 84 longitude/latitude) as PROJJSON; zstd compression (float32 layer columns BYTE_STREAM_SPLIT-encoded);
rows in Hilbert-curve order (grid: by column/row of the 5 km grid; sightings: by longitude/latitude), so each row group
covers a compact area and its bbox statistics let a reader skip the rest; 8,192 rows per row group. Every file carries its
license, credit and sources in the Parquet key-value metadata (`license`, `license_notes`, `credit`, `sources`, `title`,
`description`, `vintage`, `rw:start_datetime`, `rw:end_datetime`), and each grid layer column its variable, period, units,
description and license in its field metadata. No timestamps are written, so the same inputs give the same bytes.
File names carry the vintage, not a content hash: analysts can use them in scripts. A file can change within a vintage
(a reload or an engine change), so Caddy caches /parquet/ for a day, like /cogs/.

Inputs: grid.cell, grid.layer and grid.cell_value of the current vintage (grid.current_vintage()), results.area_catalog with
web.analysis_areas, obs.sightings_obis with catalog.obis_datasets, web.inat_sightings, the file-name rules (cog_rules.py,
shared with s36: units and descriptions), and infra/api/sources.csv via credits.py (licenses and credits, workstream L).
The API image does not change.

Checks (to Data/_verify/verification_results.csv), on the files read back:
  - grid: one row per cell in_model OR ocean; every value of the vintage placed; per layer column the non-null count and
    the sum equal grid.layer n_cells and sum_value; a random sample of the stored values (about 0.05%) equal cell by cell; GDAL's Parquet driver and DuckDB read the same rows and sums; a small
    bbox (Cape Cod Bay) touches few row groups (Hilbert order); the dictionary has one row per layer column
  - geo metadata of each GeoParquet file: version 1.1.0, primary column, WKB, PROJJSON CRS, bbox covering, geometry types
  - areas: the 98 rows of results.area_catalog with the same areas, km², risk and whales
  - sightings: OBIS rows = map records (web.sightings) minus those of datasets that may not be redistributed, with the
    same year/month counts; iNaturalist rows = web.inat_sightings; every row has a license (SPDX), a credit and a source;
    no row from a dataset without a redistributable license; CC BY-NC rows flagged noncommercial
Real mode writes Data/public/parquet/<vintage>/ (each file through a .part file) and registers the files in catalog.files
(kind 'parquet'); a file of the vintage folder that is no longer written is moved to _to_delete/parquet. A failed check
stops the step before anything is published (the new files stay in Data/_verify/public/parquet). Verification mode
(RW_VERIFY=1) builds into Data/_verify/public/parquet, checks, and checks that the published files are byte-identical
(read-only for Data/public and the database)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
exec(open(PIPE + '/cog_rules.py').read())        # units and titles of the COGs (shared with s36)
import psycopg2, io, sys, shutil, filecmp, glob
import pyarrow as pa, pyarrow.parquet as pq, shapely, pyproj
os.environ.setdefault('PGSERVICEFILE', PROJ + '/infra/pg_service.conf')
sys.path.insert(0, PROJ + '/infra/api'); import credits as CR, cogs as CG

GEO_VERSION = '1.1.0'
SITE_URL = 'https://rightwhale.conklingeospatial.com'      # the live site, for the URLs stored in the files
ROW_GROUP = 8192
PUB = PROJ + '/Data/public/parquet'
STAGE = PROJ + '/Data/_verify/public/parquet'               # every build goes here first; a real run publishes after the checks
CRS84 = pyproj.CRS('OGC:CRS84').to_json_dict()

con = psycopg2.connect(service='rightwhale'); con.set_session(readonly=True, autocommit=True); cur = con.cursor()
cur.execute('SELECT grid.current_vintage()'); VINT = cur.fetchone()[0]
OUT = f'{STAGE}/{VINT}'; PUBV = f'{PUB}/{VINT}'
os.makedirs(OUT, exist_ok=True)
NAME = {k: f'{k}_{VINT}.parquet' for k in ('grid', 'grid_layers', 'areas', 'sightings')}
t0 = time.time()
res = []
def chk(what, ok, detail): res.append([time.strftime('%Y-%m-%d %H:%M'), 's38', what, 'PASS' if bool(ok) else 'FAIL', detail])


# ---------------------------------------------------------------- helpers
def hilbert(x, y, order):
    """Hilbert-curve index of integer positions x, y in [0, 2**order) (the classic xy2d, vectorized)."""
    n = 1 << order; x = x.astype(np.int64); y = y.astype(np.int64); d = np.zeros(len(x), np.int64); s = n >> 1
    while s:
        rx = (x & s) > 0; ry = (y & s) > 0
        d += s * s * ((3 * rx.astype(np.int64)) ^ ry.astype(np.int64))
        f = ~ry & rx
        x = np.where(f, n - 1 - x, x); y = np.where(f, n - 1 - y, y)
        x, y = np.where(~ry, y, x), np.where(~ry, x, y)
        s >>= 1
    return d


def src_rows(ids):
    """The sources list stored in a file's metadata (JSON)."""
    return [{'id': i, 'name': CR.BY_ID[i]['name'], 'provider': CR.BY_ID[i]['provider'], 'license': CR.BY_ID[i]['license_spdx'],
             'license_name': CR.BY_ID[i]['license_name'], 'credit': CR.BY_ID[i]['credit'], 'terms_url': CR.BY_ID[i]['terms_url']} for i in ids]


def ordered_ids(ids):
    """Source ids in sources.csv order, without duplicates."""
    s = set(ids); return [r['source_id'] for r in CR.SOURCES if r['source_id'] in s]


def write_geoparquet(key, fields, geoms, meta, geom_types, row_group=ROW_GROUP):
    """fields: [(pa.field, pa.Array)] in column order; geoms: shapely geometries (WGS 84 lon/lat), same row order.
    Adds the bbox covering column and the WKB geometry column, the GeoParquet 1.1 `geo` metadata and `meta` (str values)."""
    b = shapely.bounds(geoms)
    bbox = pa.StructArray.from_arrays([pa.array(b[:, i], pa.float64()) for i in range(4)], names=['xmin', 'ymin', 'xmax', 'ymax'])
    wkb = pa.array(shapely.to_wkb(geoms, output_dimension=2, byte_order=1, flavor='iso'), pa.binary())
    geo = {'version': GEO_VERSION, 'primary_column': 'geometry',
           'columns': {'geometry': {'encoding': 'WKB', 'geometry_types': geom_types, 'crs': CRS84, 'edges': 'planar',
                                    'bbox': [float(np.nanmin(b[:, 0])), float(np.nanmin(b[:, 1])), float(np.nanmax(b[:, 2])), float(np.nanmax(b[:, 3]))],
                                    'covering': {'bbox': {k: ['bbox', k] for k in ('xmin', 'ymin', 'xmax', 'ymax')}}}}}
    flds = [f for f, _ in fields] + [pa.field('bbox', bbox.type, nullable=False), pa.field('geometry', pa.binary(), nullable=False)]
    md = {b'geo': json.dumps(geo, separators=(',', ':')).encode()}
    md.update({k.encode(): (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)).encode() for k, v in meta.items()})
    tab = pa.Table.from_arrays([a for _, a in fields] + [bbox, wkb], schema=pa.schema(flds, metadata=md))
    return write_table(key, tab, row_group)


def write_table(key, tab, row_group=ROW_GROUP):
    # float32 columns (the grid layers): BYTE_STREAM_SPLIT encoding, no dictionary (grid file 75 MB instead of 122 MB with
    # dictionaries; 87 MB plain); other columns: dictionary where it pays (strings)
    p = f'{OUT}/{NAME[key]}'
    fl = [f.name for f in tab.schema if pa.types.is_float32(f.type)]
    pq.write_table(tab, p + '.part', compression='zstd', compression_level=9, row_group_size=row_group, write_statistics=True,
                   use_dictionary=[c for c in tab.column_names if c not in fl], use_byte_stream_split=fl or False)
    os.replace(p + '.part', p)
    return p


def col(name, typ, values, md=None, nullable=True):
    return pa.field(name, typ, nullable=nullable, metadata=md), pa.array(values, typ)


def g(d, *path):
    """Nested get from a results JSON: None if any key is missing."""
    for k in path:
        if not isinstance(d, dict) or k not in d: return None
        d = d[k]
    return d


# ---------------------------------------------------------------- grid
cur.execute('SELECT cell_id, "row", "col", in_model, ocean, ST_AsBinary(geom) FROM grid.cell WHERE in_model OR ocean')
cells = cur.fetchall()
cid = np.array([r[0] for r in cells], np.int32); crow = np.array([r[1] for r in cells], np.int32); ccol = np.array([r[2] for r in cells], np.int32)
order = np.lexsort((cid, hilbert(ccol, crow, 10)))          # Hilbert order of the grid's columns/rows; ties (none) by cell_id
cid, crow, ccol = cid[order], crow[order], ccol[order]
cin = np.array([cells[i][3] for i in order]); coc = np.array([cells[i][4] for i in order])
cgeom = shapely.from_wkb([bytes(cells[i][5]) for i in order])
NCELL = len(cid)
pos = np.full(int(cid.max()) + 1, -1, np.int64); pos[cid] = np.arange(NCELL)
cur.execute('SELECT layer_id, variable, period, units, source_path, n_cells, sum_value FROM grid.layer WHERE vintage=%s ORDER BY variable, period', (VINT,))
LAYERS = cur.fetchall()
cur.execute('SELECT count(*) FROM grid.cell_value v JOIN grid.layer l USING (layer_id) WHERE l.vintage=%s', (VINT,)); NVAL = cur.fetchone()[0]
SIG = b'PGCOPY\n\xff\r\n\x00'
DT = np.dtype([('n', '>i2'), ('l1', '>i4'), ('cell', '>i4'), ('l2', '>i4'), ('val', '>f4')])


def layer_values(lid):
    """(cell_id, value) of one layer by binary COPY (fixed-width rows: two non-null 4-byte fields)."""
    buf = io.BytesIO()
    cur.copy_expert(f'COPY (SELECT cell_id, value FROM grid.cell_value WHERE layer_id = {int(lid)}) TO STDOUT (FORMAT binary)', buf)
    b = buf.getvalue()
    if b[:11] != SIG or b[15:19] != b'\x00\x00\x00\x00' or b[-2:] != b'\xff\xff': raise ValueError(f'layer {lid}: unexpected COPY framing')
    a = np.frombuffer(b[19:-2], dtype=DT)
    if not ((a['n'] == 2).all() and (a['l1'] == 4).all() and (a['l2'] == 4).all()): raise ValueError(f'layer {lid}: a NULL or a wider field')
    return a['cell'].astype(np.int64), a['val'].astype(np.float32)


def describe(v, p, u, sp):
    """(units, description, COG path under the vintage folder or None) of a grid layer, from cog_rules (as in STAC)."""
    c = CG.cog_rel(v, p, sp)
    if not c: return (u or None), None, None
    rel, band = c
    R = rule(rel); unit, desc = R.get('unit'), R['title']
    if band and R.get('bands'):
        b = [x for x in R['bands'] if x[0] == band]
        if b: unit, desc = b[0][1], f'{R["title"]}: {b[0][2]}'
    return (u or unit), desc, (rel if os.path.isfile(PROJ + f'/Data/cogs/{VINT}/{rel}') else None)


base = [col('cell_id', pa.int32(), cid, nullable=False), col('row', pa.int16(), crow.astype(np.int16), nullable=False),
        col('col', pa.int16(), ccol.astype(np.int16), nullable=False), col('in_model', pa.bool_(), cin, nullable=False),
        col('ocean', pa.bool_(), coc, nullable=False)]
fields, dict_rows, placed, lost, grid_ids, starts, ends = list(base), [], 0, [], [], [], []
for lid, v, p, u, sp, n_cells, sum_value in LAYERS:
    cells_l, vals = layer_values(lid)
    if np.isnan(vals).any(): raise ValueError(f'{v} {p}: NaN stored in grid.cell_value')
    at = pos[cells_l] if len(cells_l) and cells_l.max() < len(pos) else np.full(len(cells_l), -1)
    ok = at >= 0
    if not ok.all(): lost.append(f'{v}__{p}: {int((~ok).sum())}')
    arr = np.full(NCELL, np.nan, np.float32); arr[at[ok]] = vals[ok]; placed += int(ok.sum())
    name = f'{v}__{p}'
    units, desc, rel = describe(v, p, u, sp)
    ids = CR.match('var', v); L = CR.file_license(ids); grid_ids += ids
    if rel:
        R = rule(rel); starts.append(R['t'][0]); ends.append(R['t'][1])
    md = {b'variable': v.encode(), b'period': p.encode(), b'units': (units or '').encode(), b'description': (desc or '').encode(),
          b'license': L['license_spdx'].encode(), b'sources': ' '.join(ids).encode()}
    fields.append((pa.field(name, pa.float32(), nullable=True, metadata=md), pa.array(arr, pa.float32(), mask=np.isnan(arr))))
    dict_rows.append(dict(layer_id=lid, column=name, variable=v, period=p, units=units, description=desc, n_cells=n_cells, sum_value=sum_value,
                          license=L['license_spdx'], sources=' '.join(ids), credit='; '.join(CR.BY_ID[i]['short_credit'] for i in ids),
                          cog_url=SITE_URL + CG.cog_href(VINT, rel) if rel else None, stac_item_url=SITE_URL + CG.stac_href(VINT, rel) if rel else None))
names = [f.name for f, _ in fields]
if len(set(names)) != len(names): raise ValueError('duplicate column names in the grid file')
GRID_IDS = ordered_ids(grid_ids + [CR.PROJECT])
T_GRID = (min(starts), max(ends))
LIC_NOTE = ('Derived data (risk, traffic, cumulative index, temperature, covariates): CC BY 4.0, Conklin Geospatial. Columns sdm__*: '
            'CC BY-NC 4.0 (non-commercial; the model is trained partly on CC BY-NC OBIS datasets). Columns duke_*: the Duke MGEL '
            'density model v' + DUKE_VERSION + ', CC BY 4.0 (cite Roberts et al. 2024). The license and sources of every column are in its '
            f'field metadata and in {NAME["grid_layers"]}. Not a regulatory product; not for navigation.')
common = {'vintage': VINT, 'credit': CR.BY_ID[CR.PROJECT]['credit'], 'license_url': f'{SITE_URL}/parquet/{VINT}/LICENSE.txt',
          'publisher': 'Conklin Geospatial (https://conklingeospatial.com), North Atlantic Right Whale Exposure Explorer',
          'documentation': f'{SITE_URL}/stac/catalog.json'}
grid_path = write_geoparquet('grid', fields, cgeom, {
    **common, 'title': f'North Atlantic Right Whale Exposure Explorer: 5 km grid values, vintage {VINT}',
    'description': f'One row per 5 km cell of the Duke model grid (CetMap_NA Albers, 408 x 518 cells) with data: the cells the whale '
                   f'model covers (in_model) or with ocean depth (ocean), {NCELL:,} cells. One float32 column per grid layer '
                   f'({len(LAYERS)}, named <variable>__<period>; null where the layer has no value; whale-based layers exist only '
                   f'in_model). Cell polygons in WGS 84 (the grid corners; the cells are 5 km squares in the Albers grid). Data '
                   f'dictionary: {NAME["grid_layers"]}.',
    'license': 'CC-BY-4.0 AND CC-BY-NC-4.0', 'license_notes': LIC_NOTE, 'sources': src_rows(GRID_IDS),
    'rw:start_datetime': T_GRID[0], 'rw:end_datetime': T_GRID[1], 'rw:row_order': 'Hilbert curve of (col, row)'}, ['Polygon'])
dcols = [('layer_id', pa.int32()), ('column', pa.string()), ('variable', pa.string()), ('period', pa.string()), ('units', pa.string()),
         ('description', pa.string()), ('n_cells', pa.int32()), ('sum_value', pa.float64()), ('license', pa.string()), ('sources', pa.string()),
         ('credit', pa.string()), ('cog_url', pa.string()), ('stac_item_url', pa.string())]
dmeta = {**common, 'title': f'Data dictionary of {NAME["grid"]}', 'description': f'One row per layer column of {NAME["grid"]}: what it holds, '
         'its units, the cell count and sum of its values (as loaded in PostGIS), its license and sources, and the COG and STAC item of the '
         'same layer.', 'license': 'CC-BY-4.0', 'sources': src_rows(GRID_IDS)}
dtab = pa.Table.from_arrays([pa.array([r[k] for r in dict_rows], t) for k, t in dcols],
                            schema=pa.schema([pa.field(k, t) for k, t in dcols], metadata={k.encode(): (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)).encode() for k, v in dmeta.items()}))
dict_path = write_table('grid_layers', dtab)
log(f'grid: {NCELL:,} cells x {len(LAYERS)} layers, {placed:,} values ({os.path.getsize(grid_path) / 1e6:.1f} MB, {time.time() - t0:.0f} s)')

# ---------------------------------------------------------------- areas
cur.execute("SELECT a.area_id, a.kind, a.name, a.grp, a.ord, ST_AsBinary(ST_Multi(w.geom)), a.area_km2, a.ocean_km2, a.on_grid, "
            "a.risk_annual_per_1000km2, a.expected_whales_max, a.summary, a.vintage "
            "FROM results.area_catalog a JOIN web.analysis_areas w USING (area_id) ORDER BY a.ord, a.area_id")
AREAS = cur.fetchall()
cur.execute('SELECT count(*) FROM results.area_catalog'); N_CAT = cur.fetchone()[0]
MM = [f'{m:02d}' for m in range(1, 13)]


def monthly(S, sect, key):
    m = {x['month']: x.get(key) for x in (g(S, sect, 'monthly') or [])}
    return [m.get(k) for k in MM]


A = {k: [] for k in ('area_id', 'kind', 'name', 'group', 'sort_order', 'area_km2', 'ocean_km2', 'model_km2', 'n_cells', 'on_grid', 'in_model',
                     'narrow', 'partial_cell_share_pct', 'whales_annual_mean', 'whales_max_expected', 'whales_peak_months', 'risk_annual_sum',
                     'risk_annual_per_1000km2', 'risk_peak_months', 'ais_mean_transits', 'ais_coverage_pct', 'gear_coverage_pct',
                     'landings_lobster_pot_lbs_per_year', 'landings_other_pot_lbs_per_year', 'landings_sink_gillnet_lbs_per_year',
                     'sightings_survey_other', 'sightings_happywhale', 'sightings_inaturalist', 'acoustic_detection_days', 'depth_mean_m',
                     'bottom_temp_trend_c_per_decade', 'surface_temp_trend_c_per_decade', 'bottom_temp_change_eras_c', 'report_url', 'results_url')}
for k in MM: A[f'whales_expected_m{k}'] = []
for k in MM: A[f'risk_per_1000km2_m{k}'] = []
for aid, kind, name, grp, ordn, wkb, akm, okm, on_grid, rk, wmax, S, avint in AREAS:
    if avint != VINT: raise ValueError(f'{aid}: area catalog vintage {avint}, current {VINT} (run s35)')
    row = dict(area_id=aid, kind=kind, name=name, group=grp, sort_order=ordn, area_km2=akm, ocean_km2=okm, model_km2=g(S, 'area', 'model_km2'),
               n_cells=g(S, 'area', 'n_cells'), on_grid=on_grid, in_model=g(S, 'area', 'in_model'), narrow=g(S, 'area', 'narrow'),
               partial_cell_share_pct=g(S, 'area', 'partial_cell_share_pct'), whales_annual_mean=g(S, 'whales', 'annual_mean'),
               whales_max_expected=wmax, whales_peak_months=','.join(g(S, 'whales', 'peak_months') or []) or None,
               risk_annual_sum=g(S, 'risk', 'annual_sum'), risk_annual_per_1000km2=rk, risk_peak_months=','.join(g(S, 'risk', 'peak_months') or []) or None,
               ais_mean_transits=g(S, 'vessels', 'ais_mean_transits'), ais_coverage_pct=g(S, 'vessels', 'ais_coverage_pct'),
               gear_coverage_pct=g(S, 'gear', 'coverage_pct'), landings_lobster_pot_lbs_per_year=g(S, 'gear', 'landings_lbs_per_year', 'lob'),
               landings_other_pot_lbs_per_year=g(S, 'gear', 'landings_lbs_per_year', 'pot'),
               landings_sink_gillnet_lbs_per_year=g(S, 'gear', 'landings_lbs_per_year', 'gill'),
               sightings_survey_other=g(S, 'sightings', 'totals', 'survey_other'), sightings_happywhale=g(S, 'sightings', 'totals', 'happywhale'),
               sightings_inaturalist=g(S, 'sightings', 'totals', 'inaturalist'), acoustic_detection_days=g(S, 'sightings', 'totals', 'acoustic_days'),
               depth_mean_m=g(S, 'environment', 'depth_m', 'mean'), bottom_temp_trend_c_per_decade=g(S, 'environment', 'bottom_temp_trend_c_per_decade'),
               surface_temp_trend_c_per_decade=g(S, 'environment', 'surface_temp_trend_c_per_decade'),
               bottom_temp_change_eras_c=g(S, 'environment', 'bottom_temp_change_eras_c'),
               report_url=f'{SITE_URL}/report?area={aid}', results_url=f'{SITE_URL}/api/area?id={aid}')
    for k, x in zip(MM, monthly(S, 'whales', 'expected')): row[f'whales_expected_m{k}'] = x
    for k, x in zip(MM, monthly(S, 'risk', 'risk_per_1000km2')): row[f'risk_per_1000km2_m{k}'] = x
    for k in A: A[k].append(row[k])
TYPES = {'sort_order': pa.int32(), 'n_cells': pa.int32(), 'on_grid': pa.bool_(), 'in_model': pa.bool_(), 'narrow': pa.bool_(),
         'sightings_survey_other': pa.int32(), 'sightings_happywhale': pa.int32(), 'sightings_inaturalist': pa.int32(), 'acoustic_detection_days': pa.int32()}
STR = {'area_id', 'kind', 'name', 'group', 'whales_peak_months', 'risk_peak_months', 'report_url', 'results_url'}
AREA_DESC = {'area_id': 'kind:slug, as in the dashboard (?area=)', 'model_km2': 'area inside the Duke model footprint (risk per area is over this part)',
             'whales_annual_mean': 'mean over the 12 months of the expected number of right whales (Duke model, 2010–2019)',
             'whales_max_expected': 'expected right whales in the peak month', 'risk_annual_sum': 'relative vessel-strike risk index, annual sum',
             'risk_annual_per_1000km2': 'annual relative risk per 1,000 km² of modeled area (an index, not a probability)',
             'ais_mean_transits': f'mean U.S. AIS transits per year per cell ({AIS_YEAR})', 'gear_coverage_pct': 'share of the area with Fishing Footprints data (U.S. EEZ, Maine to North Carolina)',
             'sightings_survey_other': 'OBIS survey and other records, all years', 'acoustic_detection_days': 'SanctSound acoustic detection days'}
afields = []
for k, vals in A.items():
    t = TYPES.get(k, pa.string() if k in STR else pa.float64())
    afields.append((pa.field(k, t, nullable=k not in ('area_id', 'kind', 'name'), metadata={b'description': AREA_DESC[k].encode()} if k in AREA_DESC else None),
                    pa.array(vals, t)))
AREA_IDS = ordered_ids(CR.AREA_IDS + [CR.PROJECT])
areas_path = write_geoparquet('areas', afields, shapely.from_wkb([bytes(r[5]) for r in AREAS]), {
    **common, 'title': f'North Atlantic Right Whale Exposure Explorer: ready-made areas and headline results, vintage {VINT}',
    'description': f'The {len(AREAS)} ready-made areas of the dashboard (Seasonal Management Areas, critical habitat, wind leases, Canadian zones, '
                   'DFO habitat, shipping approach corridors, the Boston TSS before/after 2007, all modeled waters) with their headline results: '
                   'expected right whales by month (Duke model 2010–2019), relative vessel-strike risk by month (an index, not a probability), '
                   'traffic, fixed gear, sightings and environment. Null where the area lies outside a layer\'s coverage. The full result of '
                   'each area (with ranges, notes and limitations) is at its results_url; SDM suitability (CC BY-NC 4.0) is there only.',
    'license': 'CC-BY-4.0', 'license_notes': 'CC BY 4.0, Conklin Geospatial; credit the upstream sources listed in `sources`. '
                                            'Not a regulatory product; not for navigation.',
    'sources': src_rows(AREA_IDS), 'rw:start_datetime': T_GRID[0], 'rw:end_datetime': T_GRID[1]}, ['MultiPolygon'], row_group=len(AREAS))
log(f'areas: {len(AREAS)} ({os.path.getsize(areas_path) / 1e6:.2f} MB)')

# ---------------------------------------------------------------- sightings
INAT_SPDX = {'cc0': 'CC0-1.0', 'cc-by': 'CC-BY-4.0', 'cc-by-nc': 'CC-BY-NC-4.0', 'cc-by-sa': 'CC-BY-SA-4.0', 'cc-by-nd': 'CC-BY-ND-4.0',
             'cc-by-nc-sa': 'CC-BY-NC-SA-4.0', 'cc-by-nc-nd': 'CC-BY-NC-ND-4.0'}
LIC_URL = {'CC0-1.0': 'https://creativecommons.org/publicdomain/zero/1.0/'}
for k in INAT_SPDX.values():
    if k != 'CC0-1.0': LIC_URL[k] = f"https://creativecommons.org/licenses/{k[3:-4].lower()}/4.0/"
# year and month exactly as the map's view web.sightings (sql/03_dashboard.sql)
cur.execute("""
SELECT s.id, s.source_group, s.eventdate,
       coalesce(s.date_year::int, substring(s.eventdate FROM '([0-9]{4})')::int),
       coalesce(s.month::int, CASE WHEN s.eventdate ~ '^[0-9]{4}-[0-9]{2}' THEN substr(s.eventdate, 6, 2)::int
                                   WHEN s.eventdate ~ '^[0-9]{1,2}/' THEN split_part(s.eventdate, '/', 1)::int END),
       s.individualcount, s.basisofrecord, s.coordinateuncertaintyinmeters, d.license, s.dataset_id, d.title, s.institutioncode,
       d.citation, d.url, ST_X(s.geom), ST_Y(s.geom)
FROM obs.sightings_obis s JOIN catalog.obis_datasets d USING (dataset_id)
WHERE s.geom IS NOT NULL AND d.redistribute""")
OBIS = cur.fetchall()
cur.execute('SELECT inat_id, observed_on, year, month, acc_m, obscured, license, observer, url, ST_X(geom), ST_Y(geom) FROM web.inat_sightings')
INAT = cur.fetchall()
S = {k: [] for k in ('record_id', 'source', 'source_group', 'event_date', 'year', 'month', 'individual_count', 'basis_of_record',
                     'coordinate_uncertainty_m', 'obscured', 'license', 'license_url', 'noncommercial', 'credit', 'dataset_id', 'dataset_title',
                     'institution_code', 'observer', 'url', 'dataset_url')}
XY = []
for (i, grp, ev, y, m, n, bor, unc, lic, did, title, inst, cit, durl, x, yy) in OBIS:
    r = dict(record_id=f'obis:{i}', source='OBIS', source_group=grp, event_date=ev, year=y, month=m, individual_count=n, basis_of_record=bor,
             coordinate_uncertainty_m=unc, obscured=None, license=lic, license_url=LIC_URL.get(lic), noncommercial='-NC' in lic,
             credit=cit or f'{title}. Published by OBIS (https://obis.org/dataset/{did}).', dataset_id=did, dataset_title=title,
             institution_code=inst, observer=None, url=None, dataset_url=durl)
    for k in S: S[k].append(r[k])
    XY.append((x, yy))
for (i, ob, y, m, acc, obs_, lic, who, url, x, yy) in INAT:
    spdx = INAT_SPDX.get(str(lic).lower())
    if not spdx: raise ValueError(f'iNaturalist {i}: license {lic!r} not mapped')
    r = dict(record_id=f'inat:{i}', source='iNaturalist', source_group='iNaturalist (direct)', event_date=ob, year=y, month=m, individual_count=None,
             basis_of_record='HumanObservation', coordinate_uncertainty_m=acc, obscured=obs_, license=spdx, license_url=LIC_URL[spdx],
             noncommercial='-NC' in spdx, credit=f'{who}, iNaturalist observation {i} ({url}), {spdx}', dataset_id=None, dataset_title=None,
             institution_code=None, observer=who, url=url, dataset_url=None)
    for k in S: S[k].append(r[k])
    XY.append((x, yy))
XY = np.array(XY, np.float64)
q16 = lambda v: np.clip(((v - v.min()) / max(v.max() - v.min(), 1e-9) * 65535).astype(np.int64), 0, 65535)
so = np.lexsort((np.array(S['record_id']), hilbert(q16(XY[:, 0]), q16(XY[:, 1]), 16)))
STYPES = {'year': pa.int16(), 'month': pa.int8(), 'individual_count': pa.float64(), 'coordinate_uncertainty_m': pa.float32(), 'obscured': pa.bool_(),
          'noncommercial': pa.bool_()}
SDESC = {'record_id': 'obis:<OBIS occurrence id> or inat:<iNaturalist observation id>',
         'source_group': 'OBIS: survey/other, iNaturalist (via GBIF/OBIS), Happywhale, SanctSound acoustic; iNaturalist (direct): from the iNaturalist API. '
                         'Most iNaturalist observations are in both (322 on 2026-12-05), as on the map',
         'license': 'SPDX id of the record\'s license (OBIS: its dataset\'s; iNaturalist: the observer\'s)',
         'noncommercial': 'true for CC BY-NC licenses: non-commercial use only', 'credit': 'the attribution to give when using the record',
         'coordinate_uncertainty_m': 'OBIS coordinateUncertaintyInMeters; iNaturalist public positional accuracy (locations obscured to about 28 km)',
         'year': 'year of the record (as on the map)', 'month': 'month of the record (as on the map)'}
sfields = []
for k, vals in S.items():
    t = STYPES.get(k, pa.string()); vv = [vals[j] for j in so]
    sfields.append((pa.field(k, t, nullable=k not in ('record_id', 'source', 'license', 'credit', 'noncommercial'),
                             metadata={b'description': SDESC[k].encode()} if k in SDESC else None), pa.array(vv, t)))
ym = sorted((y, m) for y, m in zip(S['year'], S['month']) if y and m)
SIGHT_IDS = ordered_ids(CR.match('sightings', '*') + [CR.PROJECT])
sight_path = write_geoparquet('sightings', sfields, shapely.points(XY[so]), {
    **common, 'title': f'North Atlantic right whale records shown on the Exposure Explorer map (redistributable), vintage {VINT}',
    'description': f'{len(OBIS):,} OBIS records (survey, Happywhale, SanctSound acoustic and iNaturalist via GBIF) of the datasets that state a '
                   f'license, and {len(INAT)} iNaturalist research-grade observations with a Creative Commons license (locations obscured by '
                   'iNaturalist to about 28 km). Each record keeps its own license and credit; records under CC BY-NC are for non-commercial use '
                   'only. Sightings are presence-only and effort-biased: not a measure of where whales are absent or how many there are.',
    'license': 'various', 'license_notes': 'Each record has its own license (column license: CC0 1.0, CC BY 4.0 or CC BY-NC 4.0 and variants) '
                                           'and credit (column credit). OBIS asks that every dataset used be cited (column credit holds the '
                                           'dataset citation). Records of the one OBIS dataset without a license are not included.',
    'sources': src_rows(SIGHT_IDS),
    'rw:start_datetime': f'{ym[0][0]:04d}-{ym[0][1]:02d}-01T00:00:00Z' if ym else None,
    'rw:end_datetime': f'{ym[-1][0]:04d}-{ym[-1][1]:02d}-{calendar.monthrange(*ym[-1])[1]:02d}T23:59:59Z' if ym else None,
    'rw:row_order': 'Hilbert curve of (longitude, latitude)'}, ['Point'], row_group=ROW_GROUP)
log(f'sightings: {len(OBIS):,} OBIS + {len(INAT)} iNaturalist ({os.path.getsize(sight_path) / 1e6:.2f} MB)')

# ---------------------------------------------------------------- LICENSE.txt
ALL_IDS = ordered_ids(GRID_IDS + AREA_IDS + SIGHT_IDS)
p, nc = CR.BY_ID[CR.PROJECT], CR.BY_ID[CR.PROJECT_NC]
lt = [f'North Atlantic Right Whale Exposure Explorer: GeoParquet files, vintage {VINT}', '', 'Licenses of the files in this folder', '',
      'An independent analysis by Conklin Geospatial (https://conklingeospatial.com). Not a regulatory product; not for navigation.',
      'The site and its downloads are non-commercial.', '',
      f'{NAME["grid"]}', f'  Derived data: {p["license_name"]} ({p["license_spdx"]}), {p["license_url"]}', f'  Credit: {p["credit"]}',
      f'  Columns sdm__*: {nc["license_name"]} ({nc["license_spdx"]}), {nc["license_url"]}', f'    {nc["conditions"]}',
      f'  Columns duke_*: {CR.BY_ID["D01"]["license_name"]} ({CR.BY_ID["D01"]["license_spdx"]}). Credit: {CR.BY_ID["D01"]["credit"]}',
      f'  Every column\'s license and sources: {NAME["grid_layers"]} and the column\'s Parquet field metadata.', '',
      f'{NAME["grid_layers"]}, {NAME["areas"]}', f'  {p["license_name"]} ({p["license_spdx"]}). Credit: {p["credit"]}',
      f'  {NAME["areas"]} holds no SDM values.', '',
      f'{NAME["sightings"]}', '  Each record keeps its own license (column license) and credit (column credit): OBIS datasets are CC0 1.0,',
      '  CC BY 4.0 or CC BY-NC 4.0; iNaturalist observations CC0 1.0, CC BY 4.0 or CC BY-NC 4.0 (some with -SA or -ND). CC BY-NC',
      '  records (column noncommercial) may be used for non-commercial purposes only. OBIS asks that every dataset used be cited.',
      '  Records of the one OBIS dataset that states no license are not included.', '', 'Sources', '-------']
for sid in ALL_IDS:
    if sid in (CR.PROJECT, CR.PROJECT_NC): continue
    s = CR.BY_ID[sid]
    lt += [f"{s['source_id']}  {s['name']}", f"     Provider: {s['provider']}",
           f"     License:  {s['license_name']}" + (f" ({s['license_spdx']})" if s['license_spdx'] != 'other' else ''), f"     Credit:   {s['credit']}"]
    if s['conditions']: lt.append(f"     Notes:    {s['conditions']}")
    lt += [f"     Terms:    {s['terms_url']}", '']
with open(f'{OUT}/LICENSE.txt.part', 'w', encoding='utf-8', newline='\n') as fh: fh.write('\n'.join(lt) + '\n')
os.replace(f'{OUT}/LICENSE.txt.part', f'{OUT}/LICENSE.txt')
WRITTEN = [NAME['grid'], NAME['grid_layers'], NAME['areas'], NAME['sightings'], 'LICENSE.txt']
log(f'built in {OUT} ({time.time() - t0:.0f} s)')

# ---------------------------------------------------------------- checks (on the files read back)
def geo_ok(path, types):
    md = pq.read_schema(path).metadata or {}
    try: geo = json.loads(md[b'geo'])
    except (KeyError, ValueError): return 'no geo metadata'
    c = geo.get('columns', {}).get('geometry', {})
    probs = []
    if geo.get('version') != GEO_VERSION or geo.get('primary_column') != 'geometry': probs.append(f"version {geo.get('version')}")
    if c.get('encoding') != 'WKB' or c.get('geometry_types') != types: probs.append('encoding/types')
    if (c.get('crs') or {}).get('id', {}).get('code') != 'CRS84' or (c.get('crs') or {}).get('type') != 'GeographicCRS': probs.append('crs')
    if c.get('covering', {}).get('bbox', {}).get('xmin') != ['bbox', 'xmin'] or len(c.get('bbox', [])) != 4: probs.append('covering/bbox')
    if not all(k in md for k in (b'license', b'credit', b'sources', b'title')): probs.append('license metadata')
    return '; '.join(probs)


geo_bad = {k: geo_ok(f'{OUT}/{NAME[k]}', t) for k, t in (('grid', ['Polygon']), ('areas', ['MultiPolygon']), ('sightings', ['Point']))}
chk('geo metadata: GeoParquet 1.1.0, WKB, PROJJSON CRS (OGC:CRS84), bbox covering, geometry types; license, credit, sources, title',
    not any(geo_bad.values()), '; '.join(f'{k}: {v or "ok"}' for k, v in geo_bad.items()))

GT_ = pq.read_table(grid_path)
sums_bad = []
for lid, v, p, u, sp, n_cells, sum_value in LAYERS:
    c = GT_.column(f'{v}__{p}')
    nn = len(c) - c.null_count; sm = float(np.nansum(c.to_numpy(zero_copy_only=False).astype(np.float64)))
    if nn != n_cells or abs(sm - sum_value) > 1e-5 * max(abs(sum_value), 1.0): sums_bad.append(f'{v}__{p}: {nn} vs {n_cells}, {sm:.6g} vs {sum_value:.6g}')
chk('grid: one row per cell in_model OR ocean; every value placed; per column non-null count = grid.layer.n_cells and sum = sum_value',
    GT_.num_rows == NCELL and placed == NVAL and not lost and not sums_bad and GT_.num_columns == 5 + len(LAYERS) + 2,
    f'{GT_.num_rows:,} rows, {GT_.num_columns} columns ({len(LAYERS)} layers); {placed:,} of {NVAL:,} values placed; '
    f'not placed: {lost[:3]}; count/sum off: {len(sums_bad)} {sums_bad[:3]}')
# cell by cell (a count and a sum cannot see values on the wrong cells): a random sample of the stored values, exactly
cur.execute("SELECT l.variable || '__' || l.period, v.cell_id, v.value FROM grid.cell_value v TABLESAMPLE SYSTEM (0.05) "
            "JOIN grid.layer l USING (layer_id) WHERE l.vintage = %s", (VINT,))
samp = cur.fetchall(); gcid = {c: i for i, c in enumerate(GT_.column('cell_id').to_pylist())}; arrs = {}; cbad = []
for name, c, val in samp:
    a = arrs.setdefault(name, GT_.column(name).to_numpy(zero_copy_only=False))
    if c not in gcid or np.float32(a[gcid[c]]) != np.float32(val): cbad.append(f'{name} cell {c}')
chk('grid cell by cell: a random sample of grid.cell_value (about 0.05%) has exactly the same values in the same cells',
    len(samp) > 1000 and not cbad, f'{len(samp):,} values compared; differ: {len(cbad)} {cbad[:3]}')
DT_ = pq.read_table(dict_path)
chk('grid dictionary: one row per layer column, same names, units or description for every layer, COG and STAC URL for every layer',
    DT_.column('column').to_pylist() == [f'{v}__{p}' for _, v, p, *_ in LAYERS]
    and all(u or d for u, d in zip(DT_.column('units').to_pylist(), DT_.column('description').to_pylist()))
    and all(DT_.column('cog_url').to_pylist()) and all(DT_.column('stac_item_url').to_pylist()),
    f"{DT_.num_rows} rows; without units: {sum(1 for u in DT_.column('units').to_pylist() if not u)} (relative indices); "
    f"without a COG: {sum(1 for u in DT_.column('cog_url').to_pylist() if not u)}")
# GDAL's Parquet driver and DuckDB: same rows and sums; GDAL uses the bbox covering for a spatial filter
SUMCOL = 'duke_density_2010_2019__04'
ref_sum = float(np.nansum(GT_.column(SUMCOL).to_numpy(zero_copy_only=False).astype(np.float64)))
CCB = (-70.65, 41.70, -69.95, 42.15)                          # Cape Cod Bay
b = shapely.bounds(cgeom); want = int(((b[:, 0] <= CCB[2]) & (b[:, 2] >= CCB[0]) & (b[:, 1] <= CCB[3]) & (b[:, 3] >= CCB[1])).sum())
gd = []
try:
    ds = gdal.OpenEx(grid_path, gdal.OF_VECTOR); lyr = ds.GetLayer(0)
    n_all = lyr.GetFeatureCount(); srs = lyr.GetSpatialRef()
    gsum = 0.0; lyr.SetAttributeFilter(f'"{SUMCOL}" IS NOT NULL')
    for f in lyr: gsum += f.GetField(SUMCOL)
    lyr.SetAttributeFilter(None); lyr.SetSpatialFilterRect(*CCB); n_box = sum(1 for _ in lyr)
    meta = lyr.GetMetadata_Dict() if hasattr(lyr, 'GetMetadata_Dict') else {}
    gd = [n_all, n_box, abs(gsum - ref_sum) < 1e-3 * max(ref_sum, 1), srs is not None and srs.GetAuthorityCode(None) in ('4326', 'CRS84')]
    for k in ('areas', 'sightings'):
        d2 = gdal.OpenEx(f'{OUT}/{NAME[k]}', gdal.OF_VECTOR); gd.append(d2.GetLayer(0).GetFeatureCount()); d2 = None
    ds = None
except Exception as e:
    gd = [f'{type(e).__name__}: {e}']
chk('GDAL Parquet driver: rows, CRS, one column\'s sum, bbox filter (Cape Cod Bay) = the cells whose bbox meets it; areas and sightings rows',
    len(gd) == 6 and gd[0] == NCELL and gd[1] == want and gd[2] and gd[3] and gd[4] == len(AREAS) and gd[5] == len(OBIS) + len(INAT),
    f'{gd[:1]} rows; bbox filter {gd[1] if len(gd) > 1 else "?"} cells (expected {want}); sum ok {gd[2] if len(gd) > 2 else "?"}; CRS ok {gd[3] if len(gd) > 3 else "?"}; '
    f'areas {gd[4] if len(gd) > 4 else "?"}, sightings {gd[5] if len(gd) > 5 else "?"}')
try:
    import duckdb
    dk = duckdb.connect()
    n_d, s_d = dk.execute(f'SELECT count(*), sum("{SUMCOL}"::DOUBLE) FROM read_parquet(?)', [grid_path]).fetchone()
    n_a = dk.execute('SELECT count(*) FROM read_parquet(?)', [areas_path]).fetchone()[0]
    n_s, n_nc = dk.execute('SELECT count(*), count(*) FILTER (WHERE noncommercial) FROM read_parquet(?)', [sight_path]).fetchone()
    n_box_d = dk.execute('SELECT count(*) FROM read_parquet(?) WHERE bbox.xmin <= ? AND bbox.xmax >= ? AND bbox.ymin <= ? AND bbox.ymax >= ?',
                         [grid_path, CCB[2], CCB[0], CCB[3], CCB[1]]).fetchone()[0]
    dk.close()
    dd = (n_d == NCELL and abs(s_d - ref_sum) < 1e-3 * max(ref_sum, 1) and n_a == len(AREAS) and n_s == len(OBIS) + len(INAT) and n_box_d == want)
    ddet = f'duckdb {duckdb.__version__}: grid {n_d} rows, sum {s_d:.6g} (pyarrow {ref_sum:.6g}), bbox {n_box_d}; areas {n_a}; sightings {n_s} ({n_nc} noncommercial)'
except Exception as e:
    dd, ddet = False, f'{type(e).__name__}: {e}'
chk('DuckDB reads the three files: rows, one column\'s sum, the bbox covering filter', dd, ddet)
# Hilbert order: the Cape Cod Bay box touches few row groups (by the bbox covering statistics)
pf = pq.ParquetFile(grid_path); hit = 0
for i in range(pf.num_row_groups):
    rg = pf.metadata.row_group(i); mm = {}
    for j in range(rg.num_columns):
        c = rg.column(j)
        if c.path_in_schema.startswith('bbox.') and c.statistics is not None and c.statistics.has_min_max:
            mm[c.path_in_schema[5:]] = (c.statistics.min, c.statistics.max)
    if mm['xmin'][0] <= CCB[2] and mm['xmax'][1] >= CCB[0] and mm['ymin'][0] <= CCB[3] and mm['ymax'][1] >= CCB[1]: hit += 1
chk('row groups in Hilbert order: a 60 x 50 km box (Cape Cod Bay) touches at most 3 of the row groups, by their bbox statistics',
    pf.num_row_groups >= 10 and 1 <= hit <= 3, f'{hit} of {pf.num_row_groups} row groups ({ROW_GROUP} rows each); {os.path.getsize(grid_path) / 1e6:.1f} MB')
# areas = results.area_catalog
AT = pq.read_table(areas_path).to_pylist()
cat = {r[0]: r for r in AREAS}
abad = [r['area_id'] for r in AT if r['area_id'] not in cat or (r['area_km2'], r['ocean_km2'], r['on_grid'], r['risk_annual_per_1000km2'], r['whales_max_expected'])
        != (cat[r['area_id']][6], cat[r['area_id']][7], cat[r['area_id']][8], cat[r['area_id']][9], cat[r['area_id']][10])
        or r['whales_annual_mean'] != g(cat[r['area_id']][11], 'whales', 'annual_mean')]
geom_bad = [r['area_id'] for r, a in zip(AT, AREAS) if not shapely.from_wkb(r['geometry']).equals_exact(shapely.from_wkb(bytes(a[5])), 0)]
chk('areas: the rows of results.area_catalog, with the same area, km², on_grid, risk, whales and geometry',
    len(AT) == N_CAT == len(AREAS) and len({r['area_id'] for r in AT}) == len(AT) and not abad and not geom_bad,
    f'{len(AT)} rows, area_catalog {N_CAT}; differ: {abad[:3]}; geometry differs: {geom_bad[:3]}')
# sightings = the map's records that may be redistributed
cur.execute("SELECT count(*) FROM web.sightings"); n_map = cur.fetchone()[0]
cur.execute("SELECT count(*) FROM obs.sightings_obis s LEFT JOIN catalog.obis_datasets d USING (dataset_id) WHERE s.geom IS NOT NULL AND NOT coalesce(d.redistribute, false)")
n_excl = cur.fetchone()[0]
cur.execute("SELECT year, month, count(*) FROM web.sightings GROUP BY 1, 2"); hist_map = {(y, m): n for y, m, n in cur.fetchall()}
cur.execute("""SELECT coalesce(s.date_year::int, substring(s.eventdate FROM '([0-9]{4})')::int),
       coalesce(s.month::int, CASE WHEN s.eventdate ~ '^[0-9]{4}-[0-9]{2}' THEN substr(s.eventdate, 6, 2)::int
                                   WHEN s.eventdate ~ '^[0-9]{1,2}/' THEN split_part(s.eventdate, '/', 1)::int END), count(*)
FROM obs.sightings_obis s LEFT JOIN catalog.obis_datasets d USING (dataset_id) WHERE s.geom IS NOT NULL AND NOT coalesce(d.redistribute, false) GROUP BY 1, 2""")
for y, m, n in cur.fetchall(): hist_map[(y, m)] -= n
cur.execute('SELECT count(*) FROM web.inat_sightings'); n_inat_map = cur.fetchone()[0]
cur.execute('SELECT dataset_id FROM catalog.obis_datasets WHERE NOT redistribute'); no_redis = {r[0] for r in cur.fetchall()}
ST_ = pq.read_table(sight_path).to_pylist()
ob = [r for r in ST_ if r['source'] == 'OBIS']; inr = [r for r in ST_ if r['source'] == 'iNaturalist']
from collections import Counter
hist_file = Counter((r['year'], r['month']) for r in ob)
spdx_ok = {'CC0-1.0', 'CC-BY-4.0', 'CC-BY-NC-4.0'} | set(INAT_SPDX.values())
sbad = [r['record_id'] for r in ST_ if r['license'] not in spdx_ok or not r['credit'] or not (r['url'] or r['dataset_url'])
        or r['noncommercial'] != ('-NC' in r['license']) or (r['dataset_id'] in no_redis)]
chk('sightings: OBIS = map records minus datasets without a redistributable license (same year/month counts); iNaturalist = the map\'s; '
    'every row has an SPDX license, a credit and a source URL; CC BY-NC flagged; none from a dataset without a license',
    len(ob) == n_map - n_excl and dict(hist_file) == {k: v for k, v in hist_map.items() if v} and len(inr) == n_inat_map and not sbad
    and len({r['record_id'] for r in ST_}) == len(ST_),
    f'OBIS {len(ob):,} (map {n_map:,} - {n_excl} without a license); iNaturalist {len(inr)} (map {n_inat_map}); '
    f'noncommercial {sum(r["noncommercial"] for r in ST_):,}; bad rows: {sbad[:3]}')

# ---------------------------------------------------------------- publish / compare
failed = any(r[3] == 'FAIL' for r in res)
if VERIFY:
    diff = [f for f in WRITTEN if not (os.path.isfile(f'{PUBV}/{f}') and filecmp.cmp(f'{OUT}/{f}', f'{PUBV}/{f}', shallow=False))]
    chk('published files = rebuilt files (byte-identical)', not diff, f'{len(WRITTEN)} files; differ or missing: {diff}')
elif failed:
    for r in res: print(f'{r[3]:5s} {r[2]}: {r[4]}')
    with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh: csv.writer(fh).writerows(res)
    raise RuntimeError(f's38: a check failed, so nothing was published (the build stays in {OUT})')
else:
    os.makedirs(PUBV, exist_ok=True)
    for f in WRITTEN:
        shutil.copyfile(f'{OUT}/{f}', f'{PUBV}/{f}.part'); os.replace(f'{PUBV}/{f}.part', f'{PUBV}/{f}')
    stale = [f for f in sorted(os.listdir(PUBV)) if f not in WRITTEN]
    for f in stale:
        d = PROJ + f'/_to_delete/parquet/{VINT}'; os.makedirs(d, exist_ok=True); shutil.move(f'{PUBV}/{f}', f'{d}/{f}')
    w = psycopg2.connect(service='rightwhale'); wc = w.cursor()
    wc.execute("SELECT max(run_id) FROM catalog.runs WHERE kind='load' AND vintage=%s", (VINT,)); RUN = wc.fetchone()[0]
    wc.execute("DELETE FROM catalog.files WHERE kind='parquet' AND vintage=%s", (VINT,))
    for k, theme in (('grid', 'grid values'), ('grid_layers', 'grid data dictionary'), ('areas', 'ready-made areas'), ('sightings', 'sightings')):
        f = f'{PUBV}/{NAME[k]}'
        wc.execute("INSERT INTO catalog.files (run_id, path, kind, theme, vintage, crs, bytes, sha256, loaded_as) "
                   "VALUES (%s, %s, 'parquet', %s, %s, %s, %s, %s, %s)",
                   (RUN, os.path.relpath(f, PROJ), theme, VINT, None if k == 'grid_layers' else 'OGC:CRS84', os.path.getsize(f), sha256_file(f),
                    f'/parquet/{VINT}/{NAME[k]}'))
    w.commit(); w.close()
    log(f'published {len(WRITTEN)} files to {PUBV}; catalog.files rows written' + (f'; moved to _to_delete/parquet: {stale}' if stale else ''))
con.close()
for r in res: print(f'{r[3]:5s} {r[2]}: {r[4]}')
with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh: csv.writer(fh).writerows(res)
