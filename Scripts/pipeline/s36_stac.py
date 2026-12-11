"""Step 36. STAC catalog of the COGs and the GeoParquet files (cloud-native plan, workstreams A and B; Documents/CLOUD_NATIVE_PLAN.md).

A static STAC 1.1.0 catalog that describes every COG of the dashboard's vintage (grid.current_vintage()): what it is, its
units, time span, vintage, footprint, size and checksum, its license and credits, and how to view it as map tiles.
Served read-only by Caddy at /stac/catalog.json (workstream 0); the COGs themselves at /cogs/<vintage>/<path>.
Since workstream B it also lists the GeoParquet files of step s38 (Data/public/parquet/<vintage>/, served at /parquet/) in a
`tables` collection: one item per file (grid, areas, sightings; the grid's data dictionary is a second asset of the grid
item), with the table extension's columns and row count, read from each file's Parquet metadata. s38 runs before this step
(run_all STEPS order), so this step stays the catalog's one writer.

  Data/public/stac/catalog.json                                   root: one child per vintage folder present (rewritten each run)
  Data/public/stac/<vintage>/catalog.json                         one child per collection
  Data/public/stac/<vintage>/<collection>/collection.json         whales, risk, traffic, cumulative, temperature, sdm, covariates, images,
                                                                  tables
  Data/public/stac/<vintage>/<collection>/<item>/<item>.json      one item per COG; in `tables`, one item per GeoParquet file

Every link and href is relative (self-contained catalog), so the same files work on the Mac (:8080) and on the domain.
The `data` asset points at the public download (/cogs/...), the `xyz` link at the TiTiler tile route the dashboard uses.
Inputs: catalog.files (kind 'cog': path, size, sha256, footprint; filled by s31), grid.layer (variable, period, units),
the COG files (bands, data type, nodata, statistics, projection) and infra/api/sources.csv via credits.py (license,
providers; workstream L). Units, titles and time spans come from the file-name rules in cog_rules.py (shared with s38). Written with the
standard library's json; no timestamps in the output, so a rebuild with the same inputs gives identical files.
Older vintage folders are kept. A JSON file of this vintage that is no longer produced is moved to _to_delete/.

Checks (to Data/_verify/verification_results.csv): items = catalog.files COGs = COG files on disk; every object passes
stac-validator (throwaway Docker container); every data href resolves to a file whose size and sha256 match the item (all
files locally, a sample over HTTP); 5 km grid footprints equal the grid's, every other footprint is valid and overlaps it;
every collection and item has a license and providers; every grid layer with a COG is in an item; for one item per
collection the xyz link returns a zoom-5 tile (tables: the data file answers a Range request); every GeoParquet file of the
vintage folder is in an item, with the file's row count and column names.
Verification mode (RW_VERIFY=1): builds the catalog into Data/_verify/public/stac, checks it, and checks that the
published catalog is byte-identical to it (read-only for Data/public and the database)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import psycopg2, re, sys, calendar, shutil, urllib.request, urllib.parse, http.client, hashlib, filecmp
import pyarrow.parquet as pq
os.environ.setdefault('PGSERVICEFILE', PROJ + '/infra/pg_service.conf')
sys.path.insert(0, PROJ + '/infra/api'); import credits as CR, cogs as CG   # cogs: layer -> COG path and STAC href, shared with the API
STAC_VERSION = '1.1.0'
EXT = {'proj': 'https://stac-extensions.github.io/projection/v2.0.0/schema.json',
       'file': 'https://stac-extensions.github.io/file/v2.1.0/schema.json',
       'raster': 'https://stac-extensions.github.io/raster/v2.0.0/schema.json',
       'web-map-links': 'https://stac-extensions.github.io/web-map-links/v1.2.0/schema.json'}
TABLE_EXT = ['https://stac-extensions.github.io/table/v1.2.0/schema.json', EXT['file']]
COG_TYPE = 'image/tiff; application=geotiff; profile=cloud-optimized'
PQ_TYPE = 'application/vnd.apache.parquet'
SITE = 'http://127.0.0.1:8080'           # the local stack, for the HTTP checks
PUB = PROJ + '/Data/public/stac'
OUT = PROJ + '/Data/_verify/public/stac' if VERIFY else PUB
VALIDATOR = 'stac-validator==3.10.1'

con = psycopg2.connect(service='rightwhale'); con.set_session(readonly=True, autocommit=True); cur = con.cursor()
cur.execute('SELECT grid.current_vintage()'); VINT = cur.fetchone()[0]
CDIR = PROJ + f'/Data/cogs/{VINT}/'

# ---------------------------------------------------------------- file-name rules: collection, title, time span, units (shared with s38)
exec(open(PIPE + '/cog_rules.py').read())


COLLS = {   # key: (title, description, keywords)
    'whales': ('Right whale density (Duke model) and its change between eras',
               'Monthly North Atlantic right whale density and its coefficient of variation from the Duke MGEL model v12.2 (2003–2009 and 2010–2019 eras), '
               'and the change between the eras, on the model\'s 5 km grid.', ['right whale', 'density', 'Eubalaena glacialis']),
    'risk': ('Relative vessel-strike risk', 'Whale density × vessel traffic (annual, monthly and speed-weighted), monthly and annual, and the share '
             'outside active Seasonal Management Areas. Relative indices, not strike probabilities.', ['vessel strike', 'risk', 'speed zones']),
    'traffic': ('Vessel traffic and speed', 'U.S. AIS transit counts and monthly track segments with speed-based lethality; Canadian AIS vessels per day; '
                'monthly shares of traffic.', ['AIS', 'vessel traffic', 'speed']),
    'cumulative': ('Cumulative stressor index and its stressors', 'Whale density × weighted vessel traffic, fixed fishing gear and wind lease stressors, '
                   'with the stressor layers and the fixed-gear landings behind them.', ['cumulative effects', 'fishing gear', 'wind energy']),
    'temperature': ('Ocean temperature (GLORYS12)', 'Bottom and surface temperature from the GLORYS12 reanalysis: era means and changes, trends, recent change '
                    'and water-year means, on the 5 km model grid, an 8 km range grid and the native grid.', ['ocean temperature', 'GLORYS12', 'climate']),
    'sdm': ('Species distribution model v1 (habitat suitability)', 'Seasonal relative habitat suitability from a presence–background model with '
            'target-group and random backgrounds. CC BY-NC 4.0.', ['species distribution model', 'habitat suitability']),
    'covariates': ('Bathymetry and habitat covariates (GEBCO)', 'Elevation, slope, hillshade and distance to the shelf break derived from the GEBCO grid.',
                   ['bathymetry', 'GEBCO']),
    'images': ('Georeferenced source images', 'Scans of published maps used to digitize hand-made layers.', ['historical chart', 'georeferenced image']),
    'tables': ('Bulk tables (GeoParquet)', 'Analysis-ready GeoParquet 1.1 files: every grid layer as one column of a table with one row per 5 km cell, '
               'the ready-made areas with their headline results, and the redistributable right whale records with their own licenses.',
               ['GeoParquet', 'bulk data', 'tables']),
}

# ---------------------------------------------------------------- inputs
cur.execute("SELECT path, bytes, sha256, ST_AsGeoJSON(footprint, 6), footprint IS NOT NULL FROM catalog.files "
            "WHERE kind='cog' AND vintage=%s ORDER BY path", (VINT,))
FILES = {p.split(f'/cogs/{VINT}/', 1)[1]: dict(bytes=b, sha=h, fp=json.loads(g) if g else None) for p, b, h, g, _ in cur.fetchall()}
cur.execute('SELECT variable, period, units, source_path FROM grid.layer WHERE vintage=%s', (VINT,))
LAYERS = {}                                   # COG path -> [(variable, period, units)]
for v, p, u, sp in cur.fetchall():
    c = CG.cog_rel(v, p, sp)                  # the mapping the API uses (layer_cog, layers_used)
    if c: LAYERS.setdefault(c[0], []).append((v, p, u))
cur.execute("SELECT ST_AsGeoJSON(ST_Envelope(ST_Extent(geom)), 9) FROM grid.cell"); GRID_BOX = json.loads(cur.fetchone()[0])['coordinates'][0]
GX0, GY0 = min(c[0] for c in GRID_BOX), min(c[1] for c in GRID_BOX); GX1, GY1 = max(c[0] for c in GRID_BOX), max(c[1] for c in GRID_BOX)
DISK = sorted(os.path.relpath(os.path.join(d, f), CDIR) for d, _, fs in os.walk(CDIR) for f in fs if f.endswith('.tif'))
con.close()

DT = {gdal.GDT_Byte: 'uint8', gdal.GDT_UInt16: 'uint16', gdal.GDT_Int16: 'int16', gdal.GDT_Int32: 'int32', gdal.GDT_UInt32: 'uint32',
      gdal.GDT_Float32: 'float32', gdal.GDT_Float64: 'float64'}
r6 = lambda x: float(f'{x:.6g}')


license_of = CR.file_license          # one rule for STAC and the report/ZIP downloads (credits.py)


def providers(ids):
    out = []
    for i in ids:
        s = CR.BY_ID[i]
        if i in (CR.PROJECT, CR.PROJECT_NC): continue
        out.append({'name': s['provider'], 'description': f"{s['name']}. Required credit: {s['credit']} License: {s['license_name']}.",
                    'roles': ['producer', 'licensor'], 'url': s['terms_url']})
    out.append({'name': 'Conklin Geospatial', 'description': 'North Atlantic Right Whale Exposure Explorer: processing, derived layers and hosting. '
                + CR.BY_ID[CR.PROJECT]['conditions'], 'roles': ['processor', 'host'], 'url': 'https://conklingeospatial.com'})
    return out


def lic_link(s):
    spdx = s['license_spdx']
    return {'rel': 'license', 'href': s['license_url'] or s['terms_url'], 'type': 'text/html',
            'title': s['license_name'] + ('' if spdx == 'other' else f' ({spdx})')}


def stats(b):
    # exact statistics, never stored: the build loop runs with GDAL_PAM_ENABLED=NO, set before the files are opened (PAM is
    # decided when a dataset opens, and a dataset opened with it on writes a .aux.xml with the statistics when it closes)
    try: mn, mx, mean, sd = b.ComputeStatistics(False)
    except RuntimeError: return None
    return {'minimum': r6(mn), 'maximum': r6(mx), 'mean': r6(mean), 'stddev': r6(sd)}


def item(rel):
    R = rule(rel); R.setdefault('kind', 'value'); R.setdefault('bands', None)
    iid = rel.split('/')[-1][:-4]
    ds = gdal.Open(CDIR + rel); srs = ds.GetSpatialRef(); gt = ds.GetGeoTransform()
    code = f'{srs.GetAuthorityName(None)}:{srs.GetAuthorityCode(None)}' if srs.GetAuthorityName(None) == 'EPSG' else None
    lay = LAYERS.get(rel, [])
    bands = []
    for i in range(1, ds.RasterCount + 1):
        b = ds.GetRasterBand(i); bd = {}
        if R['bands']: n, u, d = R['bands'][i - 1]; bd.update(name=n, description=d); bd.update({'unit': u} if u else {})
        elif R['kind'] == 'rgb': bd['name'] = ['red', 'green', 'blue'][i - 1]
        elif R['unit']: bd['unit'] = R['unit']
        if R['bands'] and b.GetDescription() and b.GetDescription() != bd['name']:
            raise ValueError(f'{rel} band {i} is {b.GetDescription()!r}, rule says {bd["name"]!r}')
        bd['data_type'] = DT[b.DataType]
        if b.GetNoDataValue() is not None: bd['nodata'] = b.GetNoDataValue() if not math.isnan(b.GetNoDataValue()) else 'nan'
        if R['kind'] != 'rgb':
            st = stats(b)
            if st: bd['statistics'] = st
        bd['raster:spatial_resolution'] = r6(abs(gt[1]))
        if len(lay) > 1:     # multi-band file: one grid layer per band (variable ends with the band name)
            v = [x for x in lay if x[0].endswith('__' + bd.get('name', ''))]
            if v: bd['rw:variable'] = v[0][0]
        bands.append(bd)
    fp = FILES[rel]['fp']
    xs = [c[0] for poly in fp['coordinates'] for c in poly[0]]; ys = [c[1] for poly in fp['coordinates'] for c in poly[0]]
    ids = CR.match('cog', rel); L = license_of(ids)
    props = {'title': R['title'], 'description': R['desc'] + (f' Units: {R["unit"]}.' if R['unit'] else ''),
             'datetime': None, 'start_datetime': R['t'][0], 'end_datetime': R['t'][1],
             'license': L['license_spdx'], 'providers': providers(ids),
             'rw:vintage': VINT, 'rw:period': R['period'], 'rw:path': rel}
    if len(lay) == 1: props['rw:variable'] = lay[0][0]
    elif lay: props['rw:variables'] = sorted(x[0] for x in lay)
    props.update({'proj:code': code, 'proj:wkt2': srs.ExportToWkt(['FORMAT=WKT2_2019']),
                  'proj:shape': [ds.RasterYSize, ds.RasterXSize], 'proj:transform': [gt[1], gt[2], gt[0], gt[4], gt[5], gt[3]],
                  'proj:bbox': [gt[0], gt[3] + ds.RasterYSize * gt[5], gt[0] + ds.RasterXSize * gt[1], gt[3]]})
    up = '../../../../'      # item folder -> site root (stac/<vintage>/<collection>/<item>/)
    q = {'url': f'/cogs/{VINT}/{rel}'}
    if R['kind'] != 'rgb':
        q['bidx'] = '1'
        st = bands[0].get('statistics')
        if bands[0]['data_type'] == 'uint8': q['rescale'] = '0,255'
        elif st and st['maximum'] > st['minimum']: q.update(rescale=f"{st['minimum']},{st['maximum']}", colormap_name='viridis')
    links = [{'rel': 'root', 'href': '../../../catalog.json', 'type': 'application/json'},
             {'rel': 'parent', 'href': '../collection.json', 'type': 'application/json'},
             {'rel': 'collection', 'href': '../collection.json', 'type': 'application/json'},
             lic_link(L),
             {'rel': 'xyz', 'href': up + 'cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?' + urllib.parse.urlencode(q, safe=','),
              'type': 'image/png', 'title': 'Map tiles (TiTiler, Web Mercator)' + (' with a viridis color ramp' if 'colormap_name' in q else '')}]
    if lay and lay[0][0] in DASH:
        links.append({'rel': 'alternate', 'href': up + '?' + urllib.parse.urlencode({'layer': lay[0][0], **({'month': R['period']} if R['period'] in MON else {})}),
                      'type': 'text/html', 'title': 'Open on the dashboard map'})
    asset = {'href': up + f'cogs/{VINT}/{rel}', 'type': COG_TYPE, 'roles': ['data'], 'title': R['title'],
             'file:size': os.path.getsize(CDIR + rel), 'file:checksum': '1220' + FILES[rel]['sha'], 'bands': bands}
    ds = None
    return R['coll'], {'type': 'Feature', 'stac_version': STAC_VERSION, 'stac_extensions': list(EXT.values()), 'id': iid,
                       'collection': f'rw-{R["coll"]}-{VINT}', 'geometry': fp, 'bbox': [min(xs), min(ys), max(xs), max(ys)],
                       'properties': props, 'links': links, 'assets': {'data': asset}}, ids


# the dashboard's grid layers (for the "Open on the dashboard map" link)
DASH = set(re.findall(r"\['[^']*', '([a-z0-9_]+)', '[^']*', '(?:seq|div)'", open(PROJ + '/infra/api/static/index.js', encoding='utf-8').read()))

# ---------------------------------------------------------------- build
t0 = time.time()
items = {}; srcs = {}
aux0 = sum(f.endswith('.aux.xml') for _, _, fs in os.walk(CDIR) for f in fs)
with gdal.config_options({'GDAL_PAM_ENABLED': 'NO'}):    # never write .aux.xml next to a published COG
    for rel in DISK:
        if rel not in FILES: continue      # reported by the count check below
        k, it, ids = item(rel)
        items.setdefault(k, []).append(it); srcs.setdefault(k, []).extend(i for i in ids if i not in srcs.get(k, []))
ids_cog = [i['id'] for v in items.values() for i in v]


# ---------------------------------------------------------------- tables (GeoParquet files of step s38)
PQ_DIR = PROJ + f'/Data/public/parquet/{VINT}'       # the published files (also in verification mode: the published catalog describes them)
PQ_FILES = sorted(f for f in (os.listdir(PQ_DIR) if os.path.isdir(PQ_DIR) else []) if f.endswith('.parquet'))
SPDX_ONE = re.compile(r'^[\w\-.+]+$')


def pq_asset(fn, up, title, roles):
    p = f'{PQ_DIR}/{fn}'
    return {'href': up + f'parquet/{VINT}/{fn}', 'type': PQ_TYPE, 'roles': roles, 'title': title,
            'file:size': os.path.getsize(p), 'file:checksum': '1220' + sha256_file(p)}


def table_item(key):
    """(item, source ids) of one GeoParquet file, from its own metadata (written by s38)."""
    fn = f'{key}_{VINT}.parquet'; pf = pq.ParquetFile(f'{PQ_DIR}/{fn}'); sch = pf.schema_arrow
    md = {k.decode(): v.decode() for k, v in (sch.metadata or {}).items() if k != b'ARROW:schema'}
    gc = json.loads(md['geo'])['columns']['geometry']; x0, y0, x1, y1 = [round(v, 6) for v in gc['bbox']]
    ids = [s['id'] for s in json.loads(md['sources'])]
    cols = []
    for f in sch:
        fm = {k.decode(): v.decode() for k, v in (f.metadata or {}).items()}
        d = fm.get('description', '')
        if 'variable' in fm:      # a grid layer column
            d = (d or f"{fm['variable']}, {fm['period']}") + (f" [{fm['units']}]" if fm.get('units') else '') + f". License {fm['license']}."
        if f.name == 'geometry': d = 'Geometry (WKB), WGS 84 longitude/latitude (OGC:CRS84)'
        if f.name == 'bbox': d = 'Bounding box of the geometry (GeoParquet 1.1 covering column)'
        cols.append({'name': f.name, 'type': str(f.type), **({'description': d} if d else {})})
    up = '../../../../'
    lic = md['license'] if SPDX_ONE.match(md['license']) else 'other'
    links = [{'rel': 'root', 'href': '../../../catalog.json', 'type': 'application/json'},
             {'rel': 'parent', 'href': '../collection.json', 'type': 'application/json'},
             {'rel': 'collection', 'href': '../collection.json', 'type': 'application/json'},
             {'rel': 'license', 'href': up + f'parquet/{VINT}/LICENSE.txt', 'type': 'text/plain', 'title': 'Licenses and required credits of the files'}]
    links += [lic_link(CR.BY_ID[i]) for i in ([CR.PROJECT, CR.PROJECT_NC] if key == 'grid' else [CR.PROJECT] if key == 'areas' else [])]
    props = {'title': md['title'], 'description': md['description'] + ' ' + md.get('license_notes', ''),
             'datetime': None, 'start_datetime': md['rw:start_datetime'], 'end_datetime': md['rw:end_datetime'],
             'license': lic, 'providers': providers(ids), 'rw:vintage': VINT,
             'table:primary_geometry': 'geometry', 'table:row_count': pf.metadata.num_rows, 'table:columns': cols}
    assets = {'data': pq_asset(fn, up, md['title'], ['data'])}
    if key == 'grid':
        assets['dictionary'] = pq_asset(f'grid_layers_{VINT}.parquet', up, f'Data dictionary of {fn}: one row per layer column', ['metadata'])
    return {'type': 'Feature', 'stac_version': STAC_VERSION, 'stac_extensions': TABLE_EXT, 'id': fn[:-len('.parquet')],
            'collection': f'rw-tables-{VINT}', 'geometry': {'type': 'Polygon', 'coordinates': [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]},
            'bbox': [x0, y0, x1, y1], 'properties': props, 'links': links, 'assets': assets}, ids


for key in ('grid', 'areas', 'sightings'):
    if f'{key}_{VINT}.parquet' in PQ_FILES:
        it, ids = table_item(key)
        items.setdefault('tables', []).append(it); srcs.setdefault('tables', []).extend(i for i in ids if i not in srcs.get('tables', []))
ids_all = [i['id'] for v in items.values() for i in v]
dup = sorted({x for x in ids_all if ids_all.count(x) > 1})
if dup: raise ValueError(f'duplicate item ids: {dup}')
written = set()


def write(rel, obj):
    p = OUT + '/' + rel; os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8', newline='\n') as fh: fh.write(json.dumps(obj, indent=1, ensure_ascii=False) + '\n')
    written.add(rel)


vcat = {'type': 'Catalog', 'stac_version': STAC_VERSION, 'id': f'rightwhale-{VINT}',
        'title': f'Exposure Explorer data, vintage {VINT}',
        'description': f'Every COG of the dashboard\'s data vintage {VINT} (AIS year, Duke model version, GLORYS month, OBIS download date), by theme'
                       + (', and the bulk GeoParquet tables.' if 'tables' in items else '.'),
        'links': [{'rel': 'root', 'href': '../catalog.json', 'type': 'application/json'},
                  {'rel': 'parent', 'href': '../catalog.json', 'type': 'application/json'}]}
for k in COLLS:
    if k not in items or k == 'tables': continue
    its = sorted(items[k], key=lambda i: i['id']); ids = srcs[k]
    lic = sorted({i['properties']['license'] for i in its})
    lics = {i['properties']['license']: i for i in its}
    title, desc, kw = COLLS[k]
    starts = sorted(i['properties']['start_datetime'] for i in its); ends = sorted(i['properties']['end_datetime'] for i in its)
    bb = [min(i['bbox'][0] for i in its), min(i['bbox'][1] for i in its), max(i['bbox'][2] for i in its), max(i['bbox'][3] for i in its)]
    col = {'type': 'Collection', 'stac_version': STAC_VERSION, 'stac_extensions': [], 'id': f'rw-{k}-{VINT}', 'title': title,
           'description': desc + f' Vintage {VINT}. Each item is one Cloud-Optimized GeoTIFF; open it in place over HTTP (GDAL /vsicurl/, QGIS, rasterio) '
                                 'or download it. Not a regulatory product; not for navigation.',
           'keywords': kw + ['North Atlantic right whale', 'Cloud-Optimized GeoTIFF'],
           'license': lic[0] if len(lic) == 1 else 'other',
           'providers': providers(ids),
           'extent': {'spatial': {'bbox': [[round(x, 6) for x in bb]]}, 'temporal': {'interval': [[starts[0], ends[-1]]]}},
           'summaries': {k2: v2 for k2, v2 in (('rw:period', sorted({i['properties']['rw:period'] for i in its})),
                                               ('proj:code', sorted({i['properties']['proj:code'] for i in its} - {None})),
                                               ('license', lic)) if v2},
           'item_assets': {'data': {'type': COG_TYPE, 'roles': ['data'], 'title': 'Cloud-Optimized GeoTIFF'}},
           'links': [{'rel': 'root', 'href': '../../catalog.json', 'type': 'application/json'},
                     {'rel': 'parent', 'href': '../catalog.json', 'type': 'application/json'}]
                    + [lic_link(license_of(CR.match('cog', i['properties']['rw:path']))) for i in lics.values()]
                    + [{'rel': 'item', 'href': f"./{i['id']}/{i['id']}.json", 'type': 'application/geo+json', 'title': i['properties']['title']} for i in its]}
    write(f'{VINT}/{k}/collection.json', col)
    for i in its: write(f"{VINT}/{k}/{i['id']}/{i['id']}.json", i)
    vcat['links'].append({'rel': 'child', 'href': f'./{k}/collection.json', 'type': 'application/json', 'title': title})
if 'tables' in items:     # the GeoParquet files: one collection, written here too (one writer of the catalog)
    its = sorted(items['tables'], key=lambda i: i['id']); title, desc, kw = COLLS['tables']
    bb = [min(i['bbox'][0] for i in its), min(i['bbox'][1] for i in its), max(i['bbox'][2] for i in its), max(i['bbox'][3] for i in its)]
    col = {'type': 'Collection', 'stac_version': STAC_VERSION, 'stac_extensions': [], 'id': f'rw-tables-{VINT}', 'title': title,
           'description': desc + f' Vintage {VINT}. Open them in place over HTTP (QGIS 3.36+ and GDAL /vsicurl/, DuckDB, geopandas): rows are in '
                                 'Hilbert-curve order with a bbox covering column, so a bounding-box filter reads only the row groups it needs. '
                                 'Each file carries its license, credit and sources in its Parquet metadata; LICENSE.txt sits next to the files. '
                                 'Not a regulatory product; not for navigation.',
           'keywords': kw + ['North Atlantic right whale', 'GeoParquet'], 'license': 'other', 'providers': providers(srcs['tables']),
           'extent': {'spatial': {'bbox': [[round(x, 6) for x in bb]]},
                      'temporal': {'interval': [[min(i['properties']['start_datetime'] for i in its), max(i['properties']['end_datetime'] for i in its)]]}},
           'item_assets': {'data': {'type': PQ_TYPE, 'roles': ['data'], 'title': 'GeoParquet 1.1'}},
           'links': [{'rel': 'root', 'href': '../../catalog.json', 'type': 'application/json'},
                     {'rel': 'parent', 'href': '../catalog.json', 'type': 'application/json'},
                     {'rel': 'license', 'href': f'../../../parquet/{VINT}/LICENSE.txt', 'type': 'text/plain', 'title': 'Licenses and required credits of the files'},
                     lic_link(CR.BY_ID[CR.PROJECT]), lic_link(CR.BY_ID[CR.PROJECT_NC])]
                    + [{'rel': 'item', 'href': f"./{i['id']}/{i['id']}.json", 'type': 'application/geo+json', 'title': i['properties']['title']} for i in its]}
    write(f'{VINT}/tables/collection.json', col)
    for i in its: write(f"{VINT}/tables/{i['id']}/{i['id']}.json", i)
    vcat['links'].append({'rel': 'child', 'href': './tables/collection.json', 'type': 'application/json', 'title': title})
write(f'{VINT}/catalog.json', vcat)
vints = sorted({VINT} | {d for d in (os.listdir(PUB) if os.path.isdir(PUB) else []) if os.path.isfile(f'{PUB}/{d}/catalog.json')})
root = {'type': 'Catalog', 'stac_version': STAC_VERSION, 'id': 'rightwhale', 'title': 'North Atlantic Right Whale Exposure Explorer: data catalog',
        'description': 'Cloud-Optimized GeoTIFFs and bulk GeoParquet tables behind the North Atlantic Right Whale Exposure Explorer (Conklin Geospatial), '
                       'one child catalog per data vintage. Each COG item gives the layer\'s units, time span, footprint, size, checksum, license and required credits, a download '
                       'link and a map-tile link. Derived data CC BY 4.0, SDM layers CC BY-NC 4.0, upstream data under their own licenses; the site '
                       'is non-commercial. Not a regulatory product; not for navigation.',
        'links': [{'rel': 'root', 'href': './catalog.json', 'type': 'application/json'},
                  {'rel': 'about', 'href': '../?tab=about', 'type': 'text/html', 'title': 'The dashboard: sources and licenses'}]
                 + [{'rel': 'child', 'href': f'./{v}/catalog.json', 'type': 'application/json', 'title': f'Vintage {v}' + (' (current)' if v == VINT else '')}
                    for v in vints]}
write('catalog.json', root)
# JSON of this vintage that was not written now (a COG that went away): moved to _to_delete/, never deleted
gone = [os.path.relpath(os.path.join(d, f), OUT) for d, _, fs in os.walk(f'{OUT}/{VINT}') for f in fs if f.endswith('.json')]
gone = [g for g in gone if g not in written]
if gone and not VERIFY:
    for g in gone:
        dst = PROJ + f'/_to_delete/stac/{g}'; os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.move(f'{OUT}/{g}', dst)
log(f'STAC: {len(ids_all)} items in {len(items)} collections, vintage {VINT} -> {OUT} ({time.time() - t0:.0f} s)'
    + (f'; {len(gone)} stale file(s) moved to _to_delete/stac' if gone and not VERIFY else ''))

# ---------------------------------------------------------------- checks
res = []
def chk(what, ok, detail): res.append([time.strftime('%Y-%m-%d %H:%M'), 's36', what, 'PASS' if ok else 'FAIL', detail])


aux1 = sum(f.endswith('.aux.xml') for _, _, fs in os.walk(CDIR) for f in fs)
chk('nothing written next to the COGs (no .aux.xml)', aux1 == aux0 == 0, f'{aux0} before, {aux1} after')
chk('items = catalog.files COGs = COG files on disk', len(ids_cog) == len(FILES) == len(DISK),
    f'{len(ids_cog)} items, {len(FILES)} catalog.files rows, {len(DISK)} files on disk; not in catalog.files: {[d for d in DISK if d not in FILES][:3]}')
# every object read back from disk; every data href resolves to a file whose size and sha256 match (all files)
objs = {}
for rel in sorted(written):
    with open(OUT + '/' + rel, encoding='utf-8') as fh: objs[rel] = json.load(fh)
its = {r: o for r, o in objs.items() if o['type'] == 'Feature'}
bad = []
for r, o in its.items():
    for a in o['assets'].values():
        p = os.path.normpath(os.path.join(PUB, os.path.dirname(r), a['href']))     # as served: stac/, cogs/ and parquet/ share the site root
        p = PROJ + '/Data/cogs/' + p.split('/cogs/', 1)[1] if '/cogs/' in p else p
        if not os.path.isfile(p) or os.path.getsize(p) != a['file:size'] or '1220' + sha256_file(p) != a['file:checksum']: bad.append(o['id'])
chk('every asset href resolves to a file with the same size and sha256 (all items, local)', its and not bad, f'{len(its) - len(bad)} of {len(its)}; bad: {bad[:3]}')
# tables: every GeoParquet file of the vintage folder is an item's asset, with the file's row count and column names
tits = {o['id']: o for o in its.values() if o['collection'].startswith('rw-tables-')}
in_assets = {a['href'].rsplit('/', 1)[1] for o in tits.values() for a in o['assets'].values()}
tbad = [f for f in PQ_FILES if f not in in_assets]
for o in tits.values():
    pf = pq.ParquetFile(f"{PQ_DIR}/{o['id']}.parquet")
    if o['properties']['table:row_count'] != pf.metadata.num_rows or [c['name'] for c in o['properties']['table:columns']] != pf.schema_arrow.names:
        tbad.append(o['id'])
chk('tables: every GeoParquet file of the vintage is in an item; row count and column names = the file', not tbad,
    f'{len(PQ_FILES)} files in {len(tits)} items; bad: {tbad[:3]}' + ('' if PQ_FILES else ' (no GeoParquet files yet: run s38)'))
# footprints: the 5 km grid COGs have exactly the grid's footprint; every other footprint is valid and overlaps the grid
bad5, badx, n5 = [], [], 0
for r, o in its.items():
    g = ogr.CreateGeometryFromJson(json.dumps(o['geometry'])); x0, x1, y0, y1 = g.GetEnvelope()
    if o['properties'].get('proj:shape') == [H, W] and o['properties'].get('proj:transform', [])[:1] == [5000.0]:
        n5 += 1
        if max(abs(x0 - GX0), abs(x1 - GX1), abs(y0 - GY0), abs(y1 - GY1)) > 1e-4: bad5.append(o['id'])
    if not (g.IsValid() and -180 <= x0 and x1 <= 180 and -90 <= y0 and y1 <= 90 and x0 < GX1 and x1 > GX0 and y0 < GY1 and y1 > GY0
            and [round(v, 6) for v in o['bbox']] == [round(v, 6) for v in (x0, y0, x1, y1)]):
        badx.append(o['id'])
chk('footprints: 5 km grid COGs = the grid extent (within 0.0001°); all valid, bbox = footprint, overlapping the grid', not bad5 and not badx,
    f'{n5} on the 5 km grid ({len(bad5)} off: {bad5[:3]}); {len(badx)} invalid or outside: {badx[:3]}; grid {GX0:.2f}..{GX1:.2f} E, {GY0:.2f}..{GY1:.2f} N')
cols = {r: o for r, o in objs.items() if o['type'] == 'Collection'}
nolic = [o['id'] for o in list(cols.values()) + list(its.values())
         if not (o.get('license') or o['properties'].get('license')) or not (o.get('providers') or o.get('properties', {}).get('providers'))
         or not any(l['rel'] == 'license' for l in o['links'])]
chk('every collection and item has a license, providers and a license link', cols and not nolic, f'{len(cols)} collections, {len(its)} items; missing: {nolic[:3]}')
cits = {r: o for r, o in its.items() if 'rw:path' in o['properties']}       # the COG items
in_items = {(v, p) for o in cits.values() for v in [o['properties'].get('rw:variable')] + o['properties'].get('rw:variables', []) if v
            for p in [o['properties']['rw:period']]}
want_v = {v for rel, lay in LAYERS.items() if rel in FILES for v, _, _ in lay}; got_v = {v for v, _ in in_items}
# the API links each COG to its item by cogs.stac_href (report downloads, DATA_LINKS.txt, the map's layer link): every item must be there
off = [r for r, o in cits.items() if r != CG.stac_href(VINT, o['properties']['rw:path'])[len('/stac/'):]]      # r: path under the stac root
chk('every COG item is where the API links it (cogs.stac_href)', cits and not off, f'{len(cits) - len(off)} of {len(cits)}; elsewhere: {off[:3]}')
chk('every grid layer with a COG is named in an item', want_v <= got_v, f'{len(want_v & got_v)} of {len(want_v)} variables; missing: {sorted(want_v - got_v)[:3]}')
# stac-validator (throwaway container; fetches the JSON schemas)
docker = shutil.which('docker') or next((d for d in ('/usr/local/bin/docker', '/opt/homebrew/bin/docker', os.path.expanduser('~/.orbstack/bin/docker'))
                                         if os.path.exists(d)), None)
try:
    pr = subprocess.run([docker, 'run', '--rm', '-v', f'{OUT}:/stac:ro', 'python:3.12-slim', 'sh', '-c',
                         f'pip install -q --root-user-action=ignore --disable-pip-version-check {VALIDATOR} >/dev/null 2>&1 && '
                         'stac-validator /stac/catalog.json --recursive'], capture_output=True, text=True, timeout=900)
    vr = json.JSONDecoder().raw_decode(pr.stdout[pr.stdout.find('['):])[0] if '[' in pr.stdout else []   # a JSON list, then a text summary
    nv = sum(1 for x in vr if x.get('valid_stac')); inval = [x.get('path', '?').replace('/stac/', '') + ': ' + str(x.get('error_message', ''))[:120]
                                                            for x in vr if not x.get('valid_stac')]
    chk('stac-validator: every object valid', pr.returncode == 0 and not inval and nv == len(objs),
        f'{VALIDATOR}: {nv} valid of {len(objs)} objects; exit {pr.returncode}; invalid: {inval[:2]} {pr.stderr[-200:] if pr.returncode and not inval else ""}')
except Exception as e:
    chk('stac-validator: every object valid', False, f'could not run ({type(e).__name__}: {e})')
# published = rebuilt (verification mode): byte-identical files, and none extra in the vintage folder
if VERIFY:
    diff = [r for r in sorted(written) if r != 'catalog.json' and not (os.path.isfile(f'{PUB}/{r}') and filecmp.cmp(f'{OUT}/{r}', f'{PUB}/{r}', shallow=False))]
    extra = [os.path.relpath(os.path.join(d, f), PUB) for d, _, fs in os.walk(f'{PUB}/{VINT}') for f in fs]
    extra = [e for e in extra if e not in written]
    rootok = os.path.isfile(f'{PUB}/catalog.json') and json.load(open(f'{PUB}/catalog.json'))['links'] == root['links']
    chk('published catalog = rebuilt catalog (byte-identical)', not diff and not extra and rootok,
        f'{len(written)} files; differ or missing: {len(diff)} {diff[:3]}; extra: {extra[:3]}; root ok: {rootok}')
# over HTTP (the published catalog through Caddy): one item per collection: the xyz tile at zoom 5 and the data file (Range;
# the whole file and its sha256 for the three smallest)
def hget(path, headers=None):
    c = http.client.HTTPConnection('127.0.0.1', 8080, timeout=60); c.request('GET', path, headers=headers or {})
    r = c.getresponse(); b = r.read(); h = {k.lower(): v for k, v in r.getheaders()}; c.close(); return r.status, h, b


def tile(lon, lat, z=5):
    n = 2 ** z; x = int((lon + 180) / 360 * n); la = math.radians(lat)
    return x, int((1 - math.log(math.tan(la) + 1 / math.cos(la)) / math.pi) / 2 * n)


bad = []; nchk = 0
try:
    st, h, b = hget('/stac/catalog.json')
    if st != 200 or 'json' not in h.get('content-type', '') or h.get('access-control-allow-origin') != '*': bad.append(f'root {st} {h.get("content-type")}')
    sample = [sorted(v, key=lambda i: i['assets']['data']['file:size'])[len(v) // 2] for k, v in sorted(items.items())]
    smallest = sorted((i for v in items.values() for i in v), key=lambda i: i['assets']['data']['file:size'])[:3]
    for it in sample:
        base = f"/stac/{VINT}/{it['collection'].split('-')[1]}/{it['id']}/"
        st, _, _ = hget(base + it['id'] + '.json')
        if st != 200: bad.append(f"{it['id']}: item {st}")
        g = ogr.CreateGeometryFromJson(json.dumps(it['geometry'])); box = ogr.CreateGeometryFromWkt(
            f'POLYGON(({GX0} {GY0},{GX1} {GY0},{GX1} {GY1},{GX0} {GY1},{GX0} {GY0}))')
        c = g.Intersection(box).PointOnSurface() if g.Intersects(box) else g.PointOnSurface()
        x, y = tile(c.GetX(), c.GetY())
        href = next((l['href'] for l in it['links'] if l['rel'] == 'xyz'), None)      # tables have no map tiles
        nchk += 1
        if href:
            u = urllib.parse.urljoin('http://h' + base, href.replace('{z}', '5').replace('{x}', str(x)).replace('{y}', str(y)))[len('http://h'):]
            st, h, b = hget(u)
            if st != 200 or not b.startswith(b'\x89PNG'): bad.append(f"{it['id']}: tile 5/{x}/{y} {st}")
        u = urllib.parse.urljoin('http://h' + base, it['assets']['data']['href'])[len('http://h'):]
        st, h, b = hget(u, {'Range': 'bytes=0-1023'})
        if st != 206 or h.get('content-range') != f"bytes 0-1023/{it['assets']['data']['file:size']}": bad.append(f"{it['id']}: data {st} {h.get('content-range')}")
    for it in smallest:
        base = f"/stac/{VINT}/{it['collection'].split('-')[1]}/{it['id']}/"
        st, h, b = hget(urllib.parse.urljoin('http://h' + base, it['assets']['data']['href'])[len('http://h'):])
        if st != 200 or '1220' + hashlib.sha256(b).hexdigest() != it['assets']['data']['file:checksum']: bad.append(f"{it['id']}: download {st}")
except Exception as e:
    bad.append(f'{type(e).__name__}: {e}')
chk('over HTTP: root JSON with CORS; one item per collection: item 200, xyz tile 200 (PNG; COGs), data Range 206 = file:size; 3 downloads = sha256',
    nchk == len(items) and not bad, f'{nchk} collections; ' + ('; '.join(bad[:4]) or 'ok') + ('' if not VERIFY else ' (published catalog)'))

for r in res: print(f'{r[3]:5s} {r[2]}: {r[4]}')
with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh: csv.writer(fh).writerows(res)
