"""Step 37. PMTiles of the static vector overlays (cloud-native plan, workstream C; Documents/CLOUD_NATIVE_PLAN.md).

The 21 static vector sources the dashboard and the report draw (every view in schema `tiles` except the sightings) go into
one PMTiles v3 archive, served read-only by Caddy at /pmtiles/<file> (workstream 0). The page reads tiles from it with
HTTP Range requests instead of asking Martin (one PostGIS query per source and tile). Martin keeps the sightings
(`sightings`, `inat_sightings`: they change with every OBIS / iNaturalist load) and the grid cells (`grid.cell_tiles`).

  Data/public/pmtiles/static_<sha8>.pmtiles    the archive; <sha8> = first 8 hex of its sha256, so it is cached for a year
  infra/api/pmtiles.json                      which archive the page uses (file, sha256, bytes, layers); baked into the
                                              API image and served in /api/health, so code and data pointer deploy together

How the tiles are made: each tile is built by PostGIS with the SQL Martin runs for a table source (ST_AsMVTGeom with
extent 4096, buffer 64, clipping on; the rows whose bounding box meets the tile envelope plus the buffer; every column but
the geometry as a property), so a layer in the archive is what Martin serves for that tile. GDAL's PMTiles writer was
tried first (2026-12-08) and dropped the 3,211-vertex main polygon of the Cape Cod Bay SMA in zoom 9 tile 156/190 (a
valid source geometry), so it is not used. The layers of one tile are concatenated (an MVT tile is a list of layers).
Zooms 0-12; land, state/province lines and country boundaries 0-10 (the page's source maxzoom). Tiles are gzip-compressed;
identical tiles are stored once. The archive is written by the small PMTiles v3 writer below (standard library only).

Checks (to Data/_verify/verification_results.csv):
  - read back: the header and every tile read back from the file (own reader) equal what was built; a sample of tiles read
    by GDAL's independent PMTiles reader (/vsipmtiles/) equals them too; the metadata lists exactly the 21 layers
  - same as Martin: per layer, the tiles at zoom 0, 6 and the layer's maximum zoom that hold sampled features (up to 6 per
    zoom): Martin's tile (through Caddy) and the archive's layer have the same features, property names and values, and
    polygon areas / line lengths within 1% per feature (identical layer bytes are counted too)
  - feature order: every tile of the archive lists its features in table order, which is what Martin's queries return
    (seq or bitmap heap scans) and what decides which of two labels of equal priority MapLibre places. A sampled tile may
    differ from Martin only where Martin's own tile is out of table order (after many requests a pooled connection may
    switch to a generic plan that reads the larger tables, such as the depth contours, by index)
  - fidelity at the maximum zoom: every source feature is in the archive (by its fid/gid), except slivers shorter than one
    tile unit at that zoom (0-3 m Natural Earth line stubs and GEBCO contour fragments), which no tile can hold: each is
    confirmed absent from Martin's tile too. The regulatory polygons (SMAs, critical habitat, Canadian zones, DMAs, wind
    leases, Boston TSS corridors, shipping regulations) rebuilt from their zoom-12 pieces (seams between tiles closed with a
    5 cm buffer) match PostGIS within one tile pixel (1/512 of a tile: 19.1 m in Web Mercator): Hausdorff distance, and
    area difference no more than perimeter x one pixel. A polygon outside that counts as explained only if Martin's tiles at
    its worst points hold the same features and areas (PostGIS's own repair of a complex or invalid polygon at that zoom,
    already on the map: 2026-12-08, three NOAA ENC polygons, one of them self-intersecting and one hidden by the page's filter)
  - no empty tiles: at zoom 0 and 4, every tile whose buffered envelope meets a feature has the layer, unless Martin's
    tile is empty too (a feature that collapses to nothing at that zoom)
Martin keeps a tile cache in memory (256 MB) that outlives a database reload: if Martin answers with an older run_id than
the database, the step restarts the local Martin container before comparing, and says so.

Real mode: builds into Data/public/pmtiles, writes infra/api/pmtiles.json, registers the file in catalog.files (kind
'pmtiles'). The previous archive is kept (pages already open keep working until the deploy after next); older ones are
moved to _to_delete/pmtiles. Verification mode (RW_VERIFY=1): builds into Data/_verify/public/pmtiles, runs the checks on
it, and checks that the published archive named in infra/api/pmtiles.json is byte-identical (read-only)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import psycopg2, gzip, struct, hashlib, shutil, http.client, threading, glob
from concurrent.futures import ThreadPoolExecutor
from shapely import wkb as SWKB, prepared as SPREP, ops as SOPS
from shapely.geometry import box as sbox, shape as sshape, Point as SPoint
import shapely
os.environ.setdefault('PGSERVICEFILE', PROJ + '/infra/pg_service.conf')

LAYERS = ['ref_land_ne10m', 'ref_states_provinces_lines_ne10m', 'ref_country_boundary_ne10m', 'ref_us_eez_maritime_boundaries',
          'ref_depth_contours', 'narw_critical_habitat_us_ca', 'speed_zones_us_sma', 'speed_zones_ca_tc_2026',
          'boston_tss_corridors', 'wind_leases_boem', 'shipping_regs_enc', 'speed_zones_us_dma_snapshot',
          'speed_zones_us_proposed_2022', 'dfo_2025_important_habitat_digitized', 'duke_model_footprint_jja',
          'nefsc_aerial_survey_lines', 'undersea_shapes', 'label_places', 'label_states', 'label_undersea', 'label_zones']
DYNAMIC = {'sightings', 'inat_sightings'}          # stay on Martin
MAXZ = {n: 10 if n in ('ref_land_ne10m', 'ref_states_provinces_lines_ne10m', 'ref_country_boundary_ne10m') else 12 for n in LAYERS}
REGULATORY = ['speed_zones_us_sma', 'narw_critical_habitat_us_ca', 'speed_zones_ca_tc_2026', 'speed_zones_us_dma_snapshot',
              'wind_leases_boem', 'boston_tss_corridors', 'shipping_regs_enc']
EXTENT, BUFFER = 4096, 64                          # Martin's defaults (martin.yaml sets neither)
WORKERS = 8
SITE = ('127.0.0.1', 8080)
PUB = PROJ + '/Data/public/pmtiles'
OUT = PROJ + '/Data/_verify/public/pmtiles' if VERIFY else PUB
MANIFEST = PROJ + '/infra/api/pmtiles.json'
R = 6378137.0; WORLD = 2 * math.pi * R               # Web Mercator

res = []
def chk(what, ok, detail): res.append([time.strftime('%Y-%m-%d %H:%M'), 's37', what, 'PASS' if ok else 'FAIL', detail])
def conn():
    c = psycopg2.connect(service='rightwhale'); c.set_session(readonly=True, autocommit=True)
    # Feature order in a tile decides draw order and which of two labels of equal priority MapLibre places. Martin's
    # single-tile queries read the small tables by seq scan or bitmap heap scan: table (physical) order. The batched
    # LATERAL queries below would read them by plain index scan (index order) and swap labels (2026-12-08: Cape Ann /
    # Gloucester at zoom 8). Without plain index scans and parallel workers every tile lists its features in table order.
    c.cursor().execute('SET enable_indexscan = off; SET enable_indexonlyscan = off; SET max_parallel_workers_per_gather = 0')
    return c
con = conn(); cur = con.cursor()
cur.execute('SELECT grid.current_vintage()'); VINT = cur.fetchone()[0]
cur.execute("SELECT table_name FROM information_schema.views WHERE table_schema='tiles'")
views = {r[0] for r in cur.fetchall()}
if views != set(LAYERS) | DYNAMIC:
    raise RuntimeError(f'tiles schema changed: not in s37 {sorted(views - set(LAYERS) - DYNAMIC)}, missing {sorted(set(LAYERS) - views)}')
COLS, TYPES, KEY = {}, {}, {}
for n in LAYERS:
    cur.execute("SELECT column_name, udt_name FROM information_schema.columns WHERE table_schema='tiles' AND table_name=%s AND column_name<>'geom' "
                "ORDER BY ordinal_position", (n,))
    rows = cur.fetchall(); COLS[n] = [r[0] for r in rows]
    TYPES[n] = {c: ('Boolean' if t == 'bool' else 'Number' if t in ('int2', 'int4', 'int8', 'float4', 'float8', 'numeric') else 'String') for c, t in rows}
    KEY[n] = 'fid' if 'fid' in COLS[n] else 'gid'


# ---------------------------------------------------------------- tile math (Web Mercator, XYZ)
def lon2x(lon, z): return (lon + 180.0) / 360.0 * (1 << z)
def lat2y(lat, z):
    lat = max(min(lat, 85.0511287798), -85.0511287798); la = math.radians(lat)
    return (1 - math.log(math.tan(la) + 1 / math.cos(la)) / math.pi) / 2 * (1 << z)
def x2lon(x, z): return x / (1 << z) * 360.0 - 180.0
def y2lat(y, z): return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / (1 << z)))))
def env_lonlat(z, x, y, m=BUFFER / EXTENT, eps=1e-7):
    """The tile's envelope plus the buffer margin in lon/lat (a mercator rectangle is a lon/lat rectangle), slightly
    enlarged so the candidate test below never drops a tile PostGIS would fill."""
    return sbox(x2lon(x - m, z) - eps, y2lat(y + 1 + m, z) - eps, x2lon(x + 1 + m, z) + eps, y2lat(y - m, z) + eps)


# ---------------------------------------------------------------- PMTiles v3 (spec: github.com/protomaps/PMTiles/blob/main/spec/v3)
def zxy_to_tileid(z, x, y):
    acc = ((1 << (2 * z)) - 1) // 3                # tiles in all lower zooms
    n = 1 << z; d = 0; s = n >> 1
    while s > 0:                                   # Hilbert curve index of (x, y) in a 2^z grid
        rx = 1 if x & s else 0; ry = 1 if y & s else 0
        d += s * s * ((3 * rx) ^ ry)
        if ry == 0:
            if rx == 1: x = n - 1 - x; y = n - 1 - y
            x, y = y, x
        s >>= 1
    return acc + d


def _varint(b, v):
    while v >= 0x80: b.append((v & 0x7F) | 0x80); v >>= 7
    b.append(v)


def _gz(data): return gzip.compress(data, compresslevel=9, mtime=0)      # mtime 0: same input, same bytes


def _dir(entries):
    """entries: [(tile_id, offset, length, run_length)] sorted by tile_id -> gzip-compressed directory."""
    b = bytearray(); _varint(b, len(entries)); last = 0
    for e in entries: _varint(b, e[0] - last); last = e[0]
    for e in entries: _varint(b, e[3])
    for e in entries: _varint(b, e[2])
    for i, e in enumerate(entries):
        _varint(b, 0 if i and e[1] == entries[i - 1][1] + entries[i - 1][2] else e[1] + 1)
    return _gz(bytes(b))


def write_pmtiles(path, tiles, meta, bounds, center):
    """tiles: {(z, x, y): mvt bytes (uncompressed)}. Clustered archive: tile data in tile-id order, identical tiles once."""
    order = sorted((zxy_to_tileid(*k), k) for k in tiles)
    data = bytearray(); seen = {}; entries = []
    for tid, k in order:
        blob = _gz(tiles[k]); h = hashlib.sha256(blob).digest()
        if h in seen: off, ln = seen[h]
        else: off, ln = len(data), len(blob); seen[h] = (off, ln); data += blob
        if entries and entries[-1][0] + entries[-1][3] == tid and entries[-1][1] == off and entries[-1][2] == ln:
            entries[-1] = (entries[-1][0], off, ln, entries[-1][3] + 1)       # a run of identical tiles
        else:
            entries.append((tid, off, ln, 1))
    root = _dir(entries); leaves = b''
    if len(root) > 16384 - 127:                    # header + root directory must fit in the first 16 KB
        size = 4096
        while True:
            leaves = bytearray(); rents = []
            for i in range(0, len(entries), size):
                d = _dir(entries[i:i + size]); rents.append((entries[i][0], len(leaves), len(d), 0)); leaves += d
            root = _dir(rents)
            if len(root) <= 16384 - 127: break
            size *= 2
    md = _gz(json.dumps(meta, sort_keys=True, separators=(',', ':')).encode())
    o_root = 127; o_meta = o_root + len(root); o_leaf = o_meta + len(md); o_data = o_leaf + len(leaves)
    e7 = lambda v: int(round(v * 1e7))
    hdr = struct.pack('<7sB11Q4B2B4iB2i', b'PMTiles', 3, o_root, len(root), o_meta, len(md), o_leaf, len(leaves), o_data, len(data),
                      sum(e[3] for e in entries), len(entries), len(seen), 1, 2, 2, 1,
                      min(k[0] for k in tiles), max(k[0] for k in tiles), e7(bounds[0]), e7(bounds[1]), e7(bounds[2]), e7(bounds[3]),
                      center[2], e7(center[0]), e7(center[1]))
    assert len(hdr) == 127
    tmp = path + '.part'
    with open(tmp, 'wb') as fh:
        fh.write(hdr); fh.write(root); fh.write(md); fh.write(leaves); fh.write(data)
    os.replace(tmp, path)
    return {'entries': len(entries), 'contents': len(seen), 'addressed': sum(e[3] for e in entries), 'leaves': len(leaves) > 0}


def read_pmtiles(path):
    """Own reader for the checks: header dict, metadata, and {tile_id: gzip blob} for every addressed tile."""
    with open(path, 'rb') as fh: buf = fh.read()
    f = struct.unpack('<7sB11Q4B2B4iB2i', buf[:127])
    keys = ['magic', 'version', 'root_off', 'root_len', 'meta_off', 'meta_len', 'leaf_off', 'leaf_len', 'data_off', 'data_len',
            'addressed', 'entries', 'contents', 'clustered', 'icomp', 'tcomp', 'ttype', 'minz', 'maxz', 'minlon', 'minlat', 'maxlon',
            'maxlat', 'cz', 'clon', 'clat']
    h = dict(zip(keys, f))
    def rv(b, i):
        v = s = 0
        while True:
            c = b[i]; i += 1; v |= (c & 0x7F) << s; s += 7
            if c < 0x80: return v, i
    def dec(raw):
        b = gzip.decompress(raw); n, i = rv(b, 0); ids, rl, ln, of = [], [], [], []; last = 0
        for _ in range(n): d, i = rv(b, i); last += d; ids.append(last)
        for _ in range(n): v, i = rv(b, i); rl.append(v)
        for _ in range(n): v, i = rv(b, i); ln.append(v)
        for k in range(n):
            v, i = rv(b, i); of.append(of[k - 1] + ln[k - 1] if v == 0 and k else v - 1)
        return list(zip(ids, of, ln, rl))
    out = {}
    def walk(entries):
        for tid, off, ln, run in entries:
            if run == 0: walk(dec(buf[h['leaf_off'] + off:h['leaf_off'] + off + ln]))
            else:
                for j in range(run): out[tid + j] = buf[h['data_off'] + off:h['data_off'] + off + ln]
    walk(dec(buf[h['root_off']:h['root_off'] + h['root_len']]))
    meta = json.loads(gzip.decompress(buf[h['meta_off']:h['meta_off'] + h['meta_len']]))
    return h, meta, out


# ---------------------------------------------------------------- MVT (raw protobuf: layer names, feature keys)
def pb(buf):
    """(field number, wire type, value) of a protobuf message: varints as int, length-delimited as bytes."""
    i, n = 0, len(buf)
    def rv(i):
        v = s = 0
        while True:
            c = buf[i]; i += 1; v |= (c & 0x7F) << s; s += 7
            if c < 0x80: return v, i
    while i < n:
        k, i = rv(i); fn, wt = k >> 3, k & 7
        if wt == 0: v, i = rv(i)
        elif wt == 2: ln, i = rv(i); v = buf[i:i + ln]; i += ln
        elif wt == 1: v = buf[i:i + 8]; i += 8
        elif wt == 5: v = buf[i:i + 4]; i += 4
        else: raise ValueError(f'protobuf wire type {wt}')
        yield fn, wt, v


def mvt_layers(tile):
    """{layer name: raw Layer message} of an uncompressed MVT tile (Tile field 3 = layers; Layer field 1 = name)."""
    out = {}
    for fn, wt, msg in pb(tile):
        if fn != 3 or wt != 2: raise ValueError('unexpected field in an MVT tile')
        out[next(v for f, _, v in pb(msg) if f == 1).decode()] = msg
    return out


def layer_keys(msg, key):
    """The values of property `key` of every feature of a raw Layer message (Value: 1 string, 4 int, 5 uint, 6 sint)."""
    keys, vals, feats = [], [], []
    for fn, wt, v in pb(msg):
        if fn == 3: keys.append(v.decode())
        elif fn == 4:
            f, w, x = next(pb(v)); vals.append(x.decode() if f == 1 else (x >> 1) ^ -(x & 1) if f == 6 else x)
        elif fn == 2: feats.append(v)
    ki = keys.index(key) if key in keys else -1; out = []
    for ft in feats:
        tags = b''.join(v for f, _, v in pb(ft) if f == 2)        # Feature field 2: packed uint32 (key index, value index) pairs
        vs, i = [], 0
        while i < len(tags):
            v = s = 0
            while True:
                c = tags[i]; i += 1; v |= (c & 0x7F) << s; s += 7
                if c < 0x80: break
            vs.append(v)
        out.append(next((vals[vs[j + 1]] for j in range(0, len(vs), 2) if vs[j] == ki), None))
    return out


def decode(blob, z, x, y, layer, clip=False):
    """Features of one layer of an MVT tile, via GDAL: [(properties without mvt_id, OGR geometry in EPSG:3857)]."""
    if not blob: return []
    p = f'/vsimem/s37_{threading.get_ident()}_{z}_{x}_{y}.pbf'; gdal.FileFromMemBuffer(p, blob)
    try:
        ds = gdal.OpenEx(p, gdal.OF_VECTOR, open_options=[f'X={x}', f'Y={y}', f'Z={z}', f'CLIP={"YES" if clip else "NO"}'])
        L = ds.GetLayerByName(layer) if ds else None; out = []
        if L:
            for f in L:
                d = f.items(); d.pop('mvt_id', None); out.append((d, f.GetGeometryRef().Clone()))
        ds = None; return out
    finally:
        gdal.Unlink(p)


def measure(g):
    dim = g.GetDimension()
    return g.GetArea() if dim == 2 else g.Length() if dim == 1 else g.GetPointCount()


# ---------------------------------------------------------------- build: PostGIS, Martin's SQL, in parallel
def tile_sql(n):
    props = ', '.join('"%s"' % c for c in COLS[n])
    return (f'SELECT t.x, t.y, (SELECT ST_AsMVT(tile, %s, {EXTENT}, \'geom\') FROM ('
            f'SELECT ST_AsMVTGeom(ST_Transform(ST_CurveToLine("geom"::geometry), 3857), ST_TileEnvelope(%s, t.x, t.y), {EXTENT}, {BUFFER}, true) AS geom, {props} '
            f'FROM tiles."{n}" WHERE "geom" && ST_Transform(ST_TileEnvelope(%s, t.x, t.y, margin => ({BUFFER}::double precision / {EXTENT}::double precision)), 4326)'
            f') AS tile) FROM unnest(%s::int[], %s::int[]) AS t(x, y)')


GEOMS = {}
for n in LAYERS:
    cur.execute(f'SELECT "{KEY[n]}", ST_AsBinary(geom) FROM tiles."{n}" WHERE geom IS NOT NULL AND NOT ST_IsEmpty(geom)')
    GEOMS[n] = [(k, SWKB.loads(bytes(g))) for k, g in cur.fetchall()]
cur.execute('SELECT ' + ', '.join(f'(SELECT count(*) FROM tiles."{n}")' for n in LAYERS)); NROWS = dict(zip(LAYERS, cur.fetchone()))
POS = {}             # layer -> {key: position in table order} (seq scan: index scans are off, see conn())
for n in LAYERS:
    cur.execute(f'SELECT "{KEY[n]}" FROM tiles."{n}"'); POS[n] = {k: i for i, (k,) in enumerate(cur.fetchall())}
def in_table_order(n, keys):
    p = [POS[n].get(k, -1) for k in keys]; return all(a < b for a, b in zip(p, p[1:]))

t0 = time.time()
HITS = {}            # (layer, z) -> set of (x, y) whose buffered envelope meets a feature (geometrically)
LAYER_TILES = {}     # (layer, z) -> {(x, y): layer bytes}
local = threading.local()
def run_batch(job):
    n, z, xs, ys = job
    if not hasattr(local, 'con'): local.con = conn()
    k = local.con.cursor(); k.execute(tile_sql(n), (n, z, z, xs, ys))
    return n, z, [(x, y, bytes(b)) for x, y, b in k.fetchall() if b]


with ThreadPoolExecutor(WORKERS) as ex:
    for z in range(0, 13):
        jobs = []
        for n in LAYERS:
            if z > MAXZ[n]: continue
            prep = [SPREP.prep(g) for _, g in GEOMS[n]]; bbs = [g.bounds for _, g in GEOMS[n]]
            if z == 0: cand = [(0, 0)]
            else: cand = [(2 * x + dx, 2 * y + dy) for x, y in HITS[(n, z - 1)] for dx in (0, 1) for dy in (0, 1)]
            hit = set()
            for x, y in cand:
                e = env_lonlat(z, x, y); ex0, ey0, ex1, ey1 = e.bounds
                for p, b in zip(prep, bbs):
                    if b[0] <= ex1 and b[2] >= ex0 and b[1] <= ey1 and b[3] >= ey0 and p.intersects(e): hit.add((x, y)); break
            HITS[(n, z)] = hit
            hl = sorted(hit)
            for i in range(0, len(hl), 64):
                ch = hl[i:i + 64]; jobs.append((n, z, [c[0] for c in ch], [c[1] for c in ch]))
        for n, zz, rows in ex.map(run_batch, jobs):
            d = LAYER_TILES.setdefault((n, zz), {})
            for x, y, b in rows: d[(x, y)] = b
        log(f'zoom {z}: {sum(len(LAYER_TILES.get((n, z), {})) for n in LAYERS)} layer tiles '
            f'({sum(len(HITS.get((n, z), ())) for n in LAYERS)} candidates), {time.time() - t0:.0f} s')
TILES = {}
for n in LAYERS:                                   # one tile = the layers in LAYERS order
    for z in range(0, MAXZ[n] + 1):
        for (x, y), b in LAYER_TILES.get((n, z), {}).items():
            TILES.setdefault((z, x, y), []).append(b)
TILES = {k: b''.join(v) for k, v in TILES.items()}
build_s = time.time() - t0

# bounds: every layer's extent (lat within Web Mercator)
allb = [g.bounds for n in LAYERS for _, g in GEOMS[n]]
BOUNDS = (min(b[0] for b in allb), max(min(b[1] for b in allb), -85.0511), max(b[2] for b in allb), min(max(b[3] for b in allb), 85.0511))
META = {'name': 'rightwhale_static', 'format': 'pbf', 'type': 'overlay', 'vintage': VINT, 'generator': 's37_pmtiles.py (PostGIS ST_AsMVT, the SQL Martin runs)',
        'description': 'North Atlantic Right Whale Exposure Explorer: the 21 static vector overlays and label layers of the dashboard. '
                       'Credits and licenses: /api/sources.',
        'vector_layers': [{'id': n, 'fields': {c: TYPES[n][c] for c in COLS[n]}, 'minzoom': 0, 'maxzoom': MAXZ[n]} for n in LAYERS]}
os.makedirs(OUT, exist_ok=True)
tmp = f'{OUT}/static_building.pmtiles'
info = write_pmtiles(tmp, TILES, META, BOUNDS, (-66.0, 42.5, 4))
sha = sha256_file(tmp); NAME = f'static_{sha[:8]}.pmtiles'; PATH = f'{OUT}/{NAME}'; os.replace(tmp, PATH)
SIZE = os.path.getsize(PATH)
log(f'{NAME}: {SIZE / 1e6:.1f} MB, {len(TILES)} tiles ({info["contents"]} distinct, {info["entries"]} entries, leaf directories: {info["leaves"]}), '
    f'built in {build_s:.0f} s')

# ---------------------------------------------------------------- checks
# 1. read back with the own reader, then a sample with GDAL's PMTiles reader
h, meta, back = read_pmtiles(PATH)
want = {zxy_to_tileid(*k): v for k, v in TILES.items()}
bad = [t for t, v in want.items() if t not in back or gzip.decompress(back[t]) != v]
chk('read back: header (PMTiles v3, MVT, gzip, clustered) and every tile equal what was built',
    h['magic'] == b'PMTiles' and h['version'] == 3 and h['ttype'] == 1 and h['tcomp'] == 2 and h['clustered'] == 1
    and set(back) == set(want) and not bad and h['addressed'] == len(TILES),
    f'{len(back)} tiles read, {len(want)} built, {len(bad)} differ; zooms {h["minz"]}-{h["maxz"]}; {SIZE / 1e6:.1f} MB')
names = [l['id'] for l in meta['vector_layers']]
seen = set()
for v in TILES.values(): seen |= set(mvt_layers(v))
chk('metadata lists exactly the 21 static layers (no sightings); every tile holds only those layers',
    sorted(names) == sorted(LAYERS) and seen <= set(LAYERS) and not (seen & DYNAMIC), f'{len(names)} layers in metadata; {len(seen)} in tiles')
keys = sorted(TILES)
sample = keys[::max(1, len(keys) // 200)] + [k for k in keys if k[0] <= 2]
gbad = []
for z, x, y in sample:
    f = gdal.VSIFOpenL(f'/vsipmtiles/{PATH}/{z}/{x}/{y}.mvt', 'rb'); b = b''
    while f:
        c = gdal.VSIFReadL(1, 1 << 20, f)
        if not c: break
        b += c
    if f: gdal.VSIFCloseL(f)
    if b[:2] == b'\x1f\x8b': b = gzip.decompress(b)
    if b != TILES[(z, x, y)]: gbad.append((z, x, y))
chk("GDAL's PMTiles reader (/vsipmtiles/) reads the same tiles (tile ids, directories)", not gbad,
    f'{len(sample)} tiles compared, {len(gbad)} differ {gbad[:3]}')


# 2. same as Martin (through Caddy)
def martin(n, z, x, y):
    c = http.client.HTTPConnection(*SITE, timeout=60); c.request('GET', f'/tiles/{n}/{z}/{x}/{y}')
    r = c.getresponse(); b = r.read(); st = r.status; c.close()
    if st not in (200, 204): raise RuntimeError(f'Martin {n}/{z}/{x}/{y}: HTTP {st}')
    return b


def martin_fresh():
    """Martin's tile cache outlives a reload: compare a run_id Martin serves with the database's."""
    n = 'speed_zones_us_sma'; cur.execute(f'SELECT max(run_id) FROM tiles."{n}"'); rid = cur.fetchone()[0]
    for z, x, y in [(0, 0, 0)] + [(4, *k) for k in sorted(HITS[(n, 4)])]:
        f = decode(martin(n, z, x, y), z, x, y, n)
        if f: return all(p.get('run_id') == rid for p, _ in f), rid
    return True, rid


fresh, rid = martin_fresh()
if not fresh and not VERIFY:                       # verification runs change nothing: they report it instead
    log(f"Martin serves tiles from before the last reload (database run_id {rid}): restarting the local Martin container")
    subprocess.run(['docker', 'restart', 'rightwhale-martin-1'], check=True, capture_output=True)
    for _ in range(30):
        try: martin('speed_zones_us_sma', 0, 0, 0); break
        except Exception: time.sleep(1)
    fresh, rid = martin_fresh()
chk("Martin is current (its tile cache holds no tiles from before the last reload)", fresh,
    f'run_id {rid}' + ('' if fresh else ': restart Martin (docker restart rightwhale-martin-1) and re-run s37'))


def sample_tiles(n, z):
    if z == 0: return [(0, 0)]
    pts = []
    for _, g in GEOMS[n][::max(1, len(GEOMS[n]) // 6)][:6]:
        p = g.interpolate(0.5, normalized=True) if g.geom_type.endswith('LineString') else g if g.geom_type == 'Point' else \
            g.boundary.interpolate(0.37, normalized=True)                     # polygons: a point on the edge, where detail is
        pts.append((int(lon2x(p.x, z)), int(lat2y(p.y, z))))
    return sorted(set(pts))


diffs = []; odiffs = []; mart_off = []; ncmp = nsame = 0
for n in LAYERS:
    for z in sorted({0, 6, MAXZ[n]}):
        for x, y in sample_tiles(n, z):
            mine = mvt_layers(TILES.get((z, x, y), b'')).get(n)
            mb = martin(n, z, x, y); theirs = mvt_layers(mb).get(n)
            ncmp += 1
            if mine == theirs: nsame += 1; continue
            if mine and theirs:
                ka, km = layer_keys(mine, KEY[n]), layer_keys(theirs, KEY[n])
                if ka != km and sorted(map(str, ka)) == sorted(map(str, km)):
                    (mart_off if not in_table_order(n, km) else odiffs).append(f'{n} {z}/{x}/{y}')
            a = {}; b = {}
            for p, g in decode(mb, z, x, y, n): a.setdefault(p.get(KEY[n]), []).append((p, measure(g)))
            if mine:
                for p, g in decode(TILES[(z, x, y)], z, x, y, n): b.setdefault(p.get(KEY[n]), []).append((p, measure(g)))
            for k in sorted(set(a) | set(b), key=str):
                if len(a.get(k, ())) != len(b.get(k, ())): diffs.append(f'{n} {z}/{x}/{y} {KEY[n]}={k}: {len(a.get(k, ()))} vs {len(b.get(k, ()))} features'); continue
                for (pa, ma), (pq, mq) in zip(sorted(a[k], key=lambda t: t[1]), sorted(b[k], key=lambda t: t[1])):
                    if pa != pq: diffs.append(f'{n} {z}/{x}/{y} {KEY[n]}={k}: properties differ ' + str({c: (pa.get(c), pq.get(c)) for c in set(pa) | set(pq) if pa.get(c) != pq.get(c)})[:160])
                    elif ma and abs(mq - ma) / ma > 0.01: diffs.append(f'{n} {z}/{x}/{y} {KEY[n]}={k}: measure {ma:.0f} vs {mq:.0f}')
chk('same as Martin: sampled tiles per layer at zoom 0, 6 and the maximum zoom: same features, properties, areas/lengths within 1%',
    not diffs, f'{ncmp} layer tiles compared, {nsame} byte-identical; {len(diffs)} differences ' + '; '.join(diffs[:4]))
t1 = time.time(); notord = []
for (z, x, y), t in TILES.items():
    for n, msg in mvt_layers(t).items():
        if not in_table_order(n, layer_keys(msg, KEY[n])): notord.append(f'{n} {z}/{x}/{y}')
chk('feature order: every tile lists its features in table order, as Martin does (order decides which of two labels of equal '
    'priority is placed); sampled tiles in another order than Martin only where Martin itself is not in table order',
    not notord and not odiffs,
    f'{len(TILES)} tiles, {len(notord)} not in table order {notord[:3]}; sampled: {len(odiffs)} differ from Martin {odiffs[:3]}, '
    f'{len(mart_off)} where Martin reads by index (a prepared statement\'s generic plan): '
    + ', '.join(f'{n} {c}' for n, c in sorted(__import__("collections").Counter(m.split()[0] for m in mart_off).items()))
    + f'; {time.time() - t1:.0f} s')

# 3. fidelity at the maximum zoom
missing = []; slivers = []; geo = []; px = WORLD / (1 << 12) / 512
for n in LAYERS:
    z = MAXZ[n]; found = set()
    for (x, y) in LAYER_TILES.get((n, z), {}):
        found.update(layer_keys(mvt_layers(TILES[(z, x, y)])[n], KEY[n]))   # the archive's tile (read-back check: = the file)
    unit = WORLD / (1 << z) / EXTENT                 # one tile unit at the maximum zoom, Web Mercator metres
    for k, g in GEOMS[n]:
        if k in found: continue
        # a feature no tile can hold: smaller than a tile unit at the maximum zoom, so ST_AsMVTGeom drops it (and Martin with it)
        p = g.representative_point() if g.geom_type.endswith('Polygon') else g.interpolate(0.5, normalized=True) if g.geom_type.endswith('LineString') else g
        x, y = int(lon2x(p.x, z)), int(lat2y(p.y, z))
        ml = mvt_layers(martin(n, z, x, y)).get(n)
        if ml is None or k not in layer_keys(ml, KEY[n]): slivers.append((n, k, g))
        else: missing.append(f'{n} {KEY[n]}={k}')
chk('fidelity at the maximum zoom: every source feature is in the archive (by fid/gid), except slivers that Martin drops too',
    not missing, f'{sum(len(GEOMS[n]) for n in LAYERS)} features in {len(LAYERS)} layers; '
    + (f'{len(missing)} missing: ' + ', '.join(missing[:5]) if missing else 'none missing')
    + (f'; {len(slivers)} slivers no tile can hold (Martin drops them too): '
       + ', '.join(f'{n} {c}' for n, c in sorted(__import__("collections").Counter(n for n, _, _ in slivers).items())) if slivers else ''))
def same_tile_as_martin(n, z, x, y):
    """The archive's layer and Martin's tile hold the same features: properties and areas/lengths (rounded to 1 m / 1 m²)."""
    key = lambda feats: sorted((json.dumps(p, sort_keys=True, default=str), round(measure(g))) for p, g in feats)
    return key(decode(TILES.get((z, x, y), b''), z, x, y, n)) == key(decode(martin(n, z, x, y), z, x, y, n))


def far_points(A, B, step=20000):
    """The vertex of A's outline farthest from B's outline (sampled), in lon/lat."""
    c = shapely.get_coordinates(A.boundary); bb = B.boundary
    d, xy = max(((bb.distance(SPoint(*v)), v) for v in c[::max(1, len(c) // step)]), key=lambda t: t[0])
    return math.degrees(xy[0] / R), math.degrees(2 * math.atan(math.exp(xy[1] / R)) - math.pi / 2)


worst = (0, ''); explained = []
for n in REGULATORY:
    z = MAXZ[n]; pieces = {}
    for (x, y), b in LAYER_TILES.get((n, z), {}).items():
        for p, g in decode(TILES[(z, x, y)], z, x, y, n, clip=True):
            if g.GetDimension() == 2: pieces.setdefault(p.get(KEY[n]), []).append(SWKB.loads(bytes(g.ExportToWkb())))
    cur.execute(f'SELECT "{KEY[n]}", ST_AsBinary(ST_Transform(ST_MakeValid(geom), 3857)), ST_IsValid(geom) FROM tiles."{n}"')
    for k, g, valid in cur.fetchall():
        # the pieces are cut at the tile edges in floating point: close the hair-thin seams (5 cm) before comparing outlines
        g = SWKB.loads(bytes(g)); u = SOPS.unary_union([q.buffer(0.05, join_style=2) for q in pieces.get(k, [])]).buffer(-0.05, join_style=2)
        hd = g.hausdorff_distance(u) if not u.is_empty else float('inf'); da = abs(u.area - g.area)
        if hd / px > worst[0]: worst = (hd / px, f'{n} {KEY[n]}={k}')
        if hd <= px and da <= g.length * px: continue
        what = f'{n} {KEY[n]}={k}{"" if valid else " (invalid source geometry)"}: Hausdorff {hd:.0f} m, area {g.area / 1e6:.2f} vs {u.area / 1e6:.2f} km²'
        # explained when Martin's tiles at the worst points hold the same features: ST_AsMVTGeom's repair of a complex or invalid
        # polygon at this zoom, already on the map today; anything else is a fault of the archive
        pts = [far_points(g, u), far_points(u, g)] if not u.is_empty else []
        if pts and all(same_tile_as_martin(n, z, int(lon2x(lo, z)), int(lat2y(la, z))) for lo, la in pts): explained.append(what)
        else: geo.append(what)
chk('fidelity at zoom 12: regulatory polygons rebuilt from their tile pieces match PostGIS within one tile pixel (19.1 m): '
    'Hausdorff distance, area difference <= perimeter x pixel (or match Martin\'s tiles where PostGIS\'s tile geometry differs)', not geo,
    f'{sum(len(GEOMS[n]) for n in REGULATORY)} polygons in {len(REGULATORY)} layers; largest Hausdorff {worst[0]:.2f} px ({worst[1]}); '
    + ('; '.join(geo[:4]) or 'none differs from Martin')
    + (f'; {len(explained)} differ from PostGIS the same way in Martin\'s tiles: ' + '; '.join(explained) if explained else ''))

# 4. no empty tiles at the low zooms
empty = []; explained = 0; nlow = 0
for n in LAYERS:
    for z in (0, 4):
        for x, y in sorted(HITS[(n, z)]):
            nlow += 1
            if (x, y) in LAYER_TILES.get((n, z), {}): continue
            if mvt_layers(martin(n, z, x, y)).get(n) is None: explained += 1     # Martin's tile is empty too
            else: empty.append(f'{n} {z}/{x}/{y}')
chk('no empty tiles at zoom 0 and 4: every tile whose buffered envelope meets a feature holds the layer (or Martin is empty too)',
    not empty, f'{nlow} layer tiles; {explained} empty in Martin too (features that collapse at that zoom); ' + (', '.join(empty[:5]) or 'none empty'))

# ---------------------------------------------------------------- publish / compare
if VERIFY:
    m = json.load(open(MANIFEST)) if os.path.exists(MANIFEST) else {}
    pub = f"{PUB}/{m.get('file')}" if m.get('file') else None
    ok = bool(pub) and os.path.isfile(pub) and sha256_file(pub) == sha
    chk('published archive (infra/api/pmtiles.json) = rebuilt archive (byte-identical)', ok,
        f"published {m.get('file')} ({'present' if pub and os.path.isfile(pub) else 'missing'}); rebuilt {NAME}")
elif any(r[3] == 'FAIL' for r in res):              # a real run publishes only an archive that passed every check
    d = PROJ + '/_to_delete/pmtiles'; os.makedirs(d, exist_ok=True); shutil.move(PATH, f'{d}/{NAME}')
    for r in res: print(f'{r[3]:5s} {r[2]}: {r[4]}')
    with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh: csv.writer(fh).writerows(res)
    raise RuntimeError(f's37: a check failed, so {NAME} was not published (moved to _to_delete/pmtiles); infra/api/pmtiles.json unchanged')
else:
    man = {'file': NAME, 'sha256': sha, 'bytes': SIZE, 'vintage': VINT, 'layers': LAYERS,
           'maxzoom': {n: MAXZ[n] for n in LAYERS}, 'note': 'written by Scripts/pipeline/s37_pmtiles.py; served in /api/health'}
    old = json.load(open(MANIFEST)) if os.path.exists(MANIFEST) else {}
    with open(MANIFEST + '.part', 'w') as fh: json.dump(man, fh, indent=1); fh.write('\n')
    os.replace(MANIFEST + '.part', MANIFEST)
    # keep this archive and the one it replaces; older ones go to _to_delete (never deleted)
    keep = {NAME, old.get('file')}
    moved = []
    for f in sorted(glob.glob(f'{PUB}/static_*.pmtiles')):
        if os.path.basename(f) not in keep:
            d = PROJ + '/_to_delete/pmtiles'; os.makedirs(d, exist_ok=True); shutil.move(f, f'{d}/{os.path.basename(f)}'); moved.append(os.path.basename(f))
    w = psycopg2.connect(service='rightwhale'); wc = w.cursor()
    wc.execute("SELECT max(run_id) FROM catalog.runs WHERE kind='load' AND vintage=%s", (VINT,)); RUN = wc.fetchone()[0]
    rel = os.path.relpath(PATH, PROJ)
    wc.execute("DELETE FROM catalog.files WHERE kind='pmtiles' AND vintage=%s", (VINT,))
    wc.execute("INSERT INTO catalog.files (run_id, path, kind, theme, vintage, crs, bytes, sha256, loaded_as) "
               "VALUES (%s, %s, 'pmtiles', 'static overlays', %s, 'EPSG:3857', %s, %s, %s)", (RUN, rel, VINT, SIZE, sha, '/pmtiles/' + NAME))
    w.commit(); w.close()
    log(f'published {NAME}; infra/api/pmtiles.json updated (was {old.get("file")}); catalog.files row written'
        + (f'; moved to _to_delete/pmtiles: {moved}' if moved else ''))

for r in res: print(f'{r[3]:5s} {r[2]}: {r[4]}')
with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh: csv.writer(fh).writerows(res)
