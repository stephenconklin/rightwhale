"""Step 31b. Web Mercator display copies of the COGs the map draws (cloud-native follow-up F; Documents/CLOUD_NATIVE_PLAN.md).

The dashboard draws grid layers below zoom 7, and the hillshade at every zoom, as TiTiler raster tiles. The COGs are in the
grid's own CRS (CetMap Albers, the range LAEA), so TiTiler reprojected every tile into Web Mercator, which was most of a
tile's time. This step writes a copy of each of those COGs already in Web Mercator (EPSG:3857) on the map's tile grid, so a
tile is a plain read:

  Data/cogs/<vintage>/<rel>  ->  Data/cogs/_display/<vintage>/<rel>        (served to TiTiler as /cogs/_display/<vintage>/<rel>)

Which files: every COG /api/layer_cog can name for the dashboard's vintage (grid.current_vintage(); each grid.layer row
through cogs.cog_rel, distinct files) and the hillshade (cogs.HILLSHADE). Not the source images or the p-value masks.
How: GoogleMapsCompatible tiling at zoom 7 (256 px tiles, a pixel about 0.9 km at 42 deg N, so a 5 km cell is 5-6 pixels).
Every level is filled tile by tile: each map tile of that zoom is warped from the original COG on its own bounds with
nearest neighbour, exactly as TiTiler warped the original for that tile (including GDAL's choice of the original's overview,
which depends on the tile's latitude), so every pixel keeps a cell's value, no level is resampled from a finer one, and the
tiles TiTiler draws from the copy are today's tiles (prototype 2026-12-08: whole-level warps chose other overviews of the
1 km hillshade at zooms 5-6). The extent comes from every edge pixel of the original, snapped outward to the zoom-7
tile grid (GDAL's own COG extent cuts off a corner sliver of the 5 km grid). Nodata, band count, band descriptions, data type
and interleave are kept. DEFLATE (predictor 3 for floats, 2 otherwise).
The copies are not data files: they are not in catalog.files, STAC or the area ZIP, and downloads keep the originals, so this
step writes nothing to the database (read-only session). A copy is rebuilt only when its original is newer (or FORCE):
an unchanged copy keeps its modification time, so the COG version token (/api/health cogs_version, which covers this
folder) and the browsers' year-long tile cache stay valid. Copies that are no longer produced, and the folders of other
vintages, are moved to _to_delete/cogs_display/ (never deleted).

Checks (to Data/_verify/verification_results.csv): every expected copy exists, is a COG in EPSG:3857 with the
GoogleMapsCompatible tiling scheme at zoom 7, and has the original's bands, band descriptions, data type and nodata; on the
5 km grid, the copy's pixel at every cell centre equals the cell's value in every band (exact: a pixel is at most 1.2 km
wide and lies inside one 5 km cell); the hillshade at a sample of its pixel centres (a pixel of the copy can be wider than the
original's 1 km pixel: share identical and mean difference); count, time and MB written.
Verification mode (RW_VERIFY=1): builds every copy into Data/_verify/cogs_display/<vintage>/, checks it, and checks that the
published copy is byte-identical (GDAL's COG writer is deterministic); read-only for Data/cogs and the database."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import numpy as np, psycopg2, csv, sys, shutil, filecmp, multiprocessing, concurrent.futures as cf
os.environ.setdefault('PGSERVICEFILE', PROJ + '/infra/pg_service.conf')
sys.path.insert(0, PROJ + '/infra/api'); import cogs as CG   # layer -> COG path, and the display path, shared with the API
sys.path.insert(0, PIPE); import display_cogs as DC          # build() and check(): importable, so worker processes can run them
FORCE = globals().get('FORCE', False)

con = psycopg2.connect(service='rightwhale'); con.set_session(readonly=True, autocommit=True); cur = con.cursor()
cur.execute('SELECT grid.current_vintage()'); VINT = cur.fetchone()[0]
cur.execute('SELECT variable, period, source_path FROM grid.layer WHERE vintage = %s', (VINT,)); rows = cur.fetchall(); con.close()
SRC = PROJ + f'/Data/cogs/{VINT}/'
PUBD = PROJ + '/Data' + CG.display_href(VINT, '')            # Data/cogs/_display/<vintage>/
OUT = PROJ + f'/Data/_verify/cogs_display/{VINT}/' if VERIFY else PUBD
WANT = sorted({c[0] for v, p, s in rows for c in [CG.cog_rel(v, p, s)] if c}) + [CG.HILLSHADE]
res = []
def chk(what, ok, detail): res.append([time.strftime('%Y-%m-%d %H:%M'), 's31b', what, 'PASS' if ok else 'FAIL', detail])


# ---------------------------------------------------------------- build (all in verification mode; changed or missing ones otherwise)
missing = [r for r in WANT if not os.path.isfile(SRC + r)]
chk('every COG the map draws exists', not missing, f'{len(WANT)} COGs (grid layers + hillshade); missing: {missing[:5]}')
todo = [r for r in WANT if r not in missing and (VERIFY or FORCE or not os.path.isfile(PUBD + r) or os.path.getmtime(PUBD + r) < os.path.getmtime(SRC + r))]
def pool():
    """Worker processes when this runs under a plain Python (rw.sh: QGIS's python3.12; a spawned worker imports display_cogs,
    and run_all's __main__ guard keeps it from running steps); threads inside the QGIS app, whose executable is QGIS itself."""
    n = max(1, (os.cpu_count() or 2) - 1)
    if os.path.basename(sys.executable).startswith('python'):
        return cf.ProcessPoolExecutor(n, mp_context=multiprocessing.get_context('spawn'))
    return cf.ThreadPoolExecutor(n)


todo.sort(key=lambda r: -os.path.getsize(SRC + r))                 # largest first (the hillshade alone takes about 20 s)
t0 = time.time(); secs = {}
with pool() as ex:
    for r, s_ in zip(todo, ex.map(DC.build, [SRC + r for r in todo], [OUT + r for r in todo])): secs[r] = s_
t_build = time.time() - t0
mb = sum(os.path.getsize(OUT + r) for r in todo) / 1e6
chk('display copies written', len(secs) == len(todo), f'{len(todo)} written in {t_build:.0f} s ({mb:.0f} MB), {len(WANT) - len(missing) - len(todo)} up to date' + (' (verify: Data/_verify)' if VERIFY else ''))

# ---------------------------------------------------------------- check every copy
t0 = time.time(); fails = []; notes = {}
have = [r for r in WANT if r not in missing]
with pool() as ex:
    for r, (b, note) in zip(have, ex.map(DC.check, [SRC + r for r in have], [OUT + r for r in have], [(W, H)] * len(have))):
        notes[r] = note
        if b: fails.append(f'{r}: ' + '; '.join(b))
for f in fails: chk('display copy: ' + f.split(':')[0], False, f)
n_grid = sum(1 for r in notes if r != CG.HILLSHADE)
chk('display copies: COG, EPSG:3857, GoogleMapsCompatible zoom 7, bands/descriptions/type/nodata, values at every cell centre', not fails,
    f'{len(notes)} copies checked in {time.time() - t0:.0f} s ({n_grid} grid COGs: every cell value exact; hillshade: {notes.get(CG.HILLSHADE)}); {len(fails)} failed')
total = sum(os.path.getsize(OUT + r) for r in notes) / 1e6
chk('display copies: size', True, f'{total:.0f} MB in {len(notes)} files beside {sum(os.path.getsize(SRC + r) for r in notes) / 1e6:.0f} MB of originals')

# ---------------------------------------------------------------- verification: the published copies are byte-identical
if VERIFY:
    differ = [r for r in notes if not os.path.isfile(PUBD + r) or not filecmp.cmp(OUT + r, PUBD + r, shallow=False)]
    chk('published display copies byte-identical to a rebuild', not differ, f'{len(notes) - len(differ)} of {len(notes)} identical; differ or missing: {differ[:4]}')

# ---------------------------------------------------------------- copies no longer produced, other vintages: to _to_delete/ (never deleted)
root = PROJ + '/Data/cogs/' + CG.DISPLAY                            # Data/cogs/_display
stale = [os.path.relpath(os.path.join(dp, f), root) for dp, _, fs in os.walk(PUBD) for f in fs if os.path.relpath(os.path.join(dp, f), PUBD) not in set(WANT)]
others = [v for v in (os.listdir(root) if os.path.isdir(root) else []) if v != VINT and not v.startswith('.')]
if not VERIFY:
    for p in stale + others:
        dst = PROJ + f'/_to_delete/cogs_display/{p}'; os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.move(f'{root}/{p}', dst)
chk('display folder holds only this vintage\'s copies', True,
    f'{len(stale)} stale copies and {len(others)} other vintage folder(s) ' + ('found (verify: not moved)' if VERIFY else 'moved to _to_delete/cogs_display') + f': {(stale + others)[:3]}')

with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh: csv.writer(fh).writerows(res)
for r in res:
    if r[3] != 'PASS': print('FAIL', r[2], r[4])
log(f'display COGs: {len(todo)} written, {len(notes)} checked, {len(fails)} failed ->', OUT)
