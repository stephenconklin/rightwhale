"""Step 05a. Fixed-gear fishing landings for the whole U.S. Northeast/Mid-Atlantic part of the grid (not just the action area).

Source: NOAA NMFS Fishing Footprints, 2020-2024 annual average landings (lbs per 500 m cell), Northeast Ocean Data MapServer
(OceanUses/NOAA_NMFS_Fishing_Footprints): layer 78 Pot-Lobster, 83 Pot-Other, 89 Gillnet-Sink. The service has no bulk
download and no raster query, so values are read with the MapServer identify operation, as in step 05:
  - 4 points per 5 km cell (offsets 1.25 and 3.75 km from the cell corner), averaged; 'NoData' = 0 lbs.
  - one request returns all three layers (layers=all:78,83,89), 3x fewer requests than one layer at a time.
  - a rendered map image of the three layers (export, PNG with transparency, ~300 m pixels, 4 tiles) marks where any gear
    pixel exists; cells with no gear pixel (after a 1-pixel dilation) are set to 0 without identify requests. Checked
    against the 2,197 action-area cells sampled point by point in step 05: no cell with landings was missed.
Coverage domain (values; NoData outside): Duke model cells (any month) whose centre is in the U.S. EEZ (Marine Regions), or
in neither EEZ but nearer the U.S. one (internal waters such as Cape Cod Bay are outside both EEZ polygons), north of 33.85 N (the North Carolina / South Carolina line). Fishing Footprints come from Greater Atlantic Region Vessel
Trip Reports (Maine to North Carolina), so Canadian waters and the U.S. Southeast are NoData (unknown), not zero.
Requests are cached row by row in Data/raw/fishing_footprints (the run resumes after an interruption).
Outputs: cumulative/fishing_{pot_lobster,pot_other,gillnet_sink}_landings_lbs_2020_2024.tif (now region-wide; step 05
still uses only the action-area cells), cumulative/fishing_gear_coverage_domain.tif (1 = covered),
cumulative/fishing_regionwide_summary.csv. Verification mode rebuilds from the cache and spot-checks SPOT_CELLS cells live."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import random, threading, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
import pyproj

FF = 'https://services.northeastoceandata.org/arcgis1/rest/services/OceanUses/NOAA_NMFS_Fishing_Footprints/MapServer'
GEAR = {78: 'pot_lobster', 83: 'pot_other', 89: 'gillnet_sink'}
SOUTH_LAT = 33.85
THREADS = int(globals().get('THREADS', 8))            # be polite to a public server
SPOT_CELLS = int(globals().get('SPOT_CELLS', 40))
MAX_REQ = int(globals().get('MAX_REQ', 0))             # > 0: stop after this many new requests (testing)
OUTD = PROC + '/cumulative/'; os.makedirs(OUTD, exist_ok=True)
CACHE = RAW + '/' + F('fishing_cache'); os.makedirs(os.path.dirname(CACHE), exist_ok=True)
MASKD = os.path.dirname(CACHE) + '/mask_' + FISHING_SAMPLE + '_v2'; os.makedirs(MASKD, exist_ok=True)   # v1 tiles: stretched extent (non-square bbox)

# ---- coverage domain
model = np.zeros((H, W), bool)
for m in range(1, 13): model |= np.isfinite(duke('density', '2010-2019', m))
def eez_mask(name):
    src = ogr.Open(RAW + '/' + F('eez')); lyr = src.GetLayer(0); lyr.SetAttributeFilter(f"geoname = '{name}'")
    mg = mem_grid(1); gdal.RasterizeLayer(mg, [1], lyr, burn_values=[1]); return mg


def distance_to(mg):
    d = mem_grid(1, gdal.GDT_Float32)
    gdal.ComputeProximity(mg.GetRasterBand(1), d.GetRasterBand(1), ['VALUES=1', 'DISTUNITS=GEO'])
    return d.ReadAsArray()


mus, mca = eez_mask('United States Exclusive Economic Zone'), eez_mask('Canadian Exclusive Economic Zone')
us, ca = mus.ReadAsArray().astype(bool), mca.ReadAsArray().astype(bool)
# The EEZ polygons start at the baselines, so internal waters (Cape Cod Bay, Massachusetts Bay, Buzzards Bay, Narragansett
# Bay, ...) are in neither. Cells in neither polygon go to the nearer EEZ.
neither = ~us & ~ca
us_side = us | (neither & (distance_to(mus) <= distance_to(mca)))
lon_c, lat_c = cell_lonlat()
domain = model & us_side & (lat_c >= SOUTH_LAT)
log(f'coverage domain: {domain.sum()} cells (model {model.sum()}; U.S. EEZ {(model & us).sum()}, plus {(model & us_side & ~us).sum()} '
    f'internal-water or outside cells nearer the U.S. EEZ; north of {SOUTH_LAT} N)')

# ---- presence mask from rendered images
to_ll = pyproj.Transformer.from_crs(CETMAP_P4, 'EPSG:4326', always_xy=True)
rr, cc = np.where(domain)
x0 = GT[0] + cc * GT[1]; x1 = x0 + GT[1]; y0 = GT[3] + rr * GT[5]; y1 = y0 + GT[5]   # y1 < y0
corners = [to_ll.transform(x, y) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
clon = np.array([c[0] for c in corners]); clat = np.array([c[1] for c in corners])
lo_min, lo_max, la_min, la_max = clon.min(0), clon.max(0), clat.min(0), clat.max(0)
BB = (math.floor(lo_min.min()), math.floor(la_min.min()), math.ceil(lo_max.max()), math.ceil(la_max.max()))
NT, PX = 2, 4096
tw, th = (BB[2] - BB[0]) / NT, (BB[3] - BB[1]) / NT
RES = max(tw, th) / PX                                   # same degrees per pixel in x and y: the server keeps the image's
TWP, THP = math.ceil(tw / RES), math.ceil(th / RES)     # aspect ratio, so a non-square bbox on a square image is stretched
tw, th = TWP * RES, THP * RES
alpha = np.zeros((THP * NT, TWP * NT), bool)


def http(url, timeout=90, tries=5):
    for k in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (RightWhale research)'}),
                                          timeout=timeout).read()
        except Exception as e:
            err = e; time.sleep(2 * (k + 1))
    raise IOError(f'{url[:120]}: {err}')


for i in range(NT):          # column tiles (west to east)
    for j in range(NT):      # row tiles (north to south)
        b = (BB[0] + i * tw, BB[3] - (j + 1) * th, BB[0] + (i + 1) * tw, BB[3] - j * th)
        fn = f'{MASKD}/tile_{i}{j}.png'
        if not os.path.exists(fn):
            u = (f'{FF}/export?bbox={b[0]},{b[1]},{b[2]},{b[3]}&bboxSR=4326&imageSR=4326&size={TWP},{THP}'
                 f'&layers=show:{",".join(map(str, GEAR))}&format=png32&transparent=true&dpi=96&f=image')
            open(fn, 'wb').write(http(u, timeout=180))
        img = gdal.Open(fn).ReadAsArray()
        if img.shape[1:] != (THP, TWP): raise RuntimeError(f'{fn}: image {img.shape[1:]} != requested {(THP, TWP)}')
        alpha[j * THP:(j + 1) * THP, i * TWP:(i + 1) * TWP] = img[3] > 0
dil = alpha.copy()                                   # 1-pixel dilation
dil[1:] |= alpha[:-1]; dil[:-1] |= alpha[1:]; dil[:, 1:] |= alpha[:, :-1]; dil[:, :-1] |= alpha[:, 1:]
dx = dy = RES
hit = np.zeros(len(rr), bool)
for k in range(len(rr)):
    c0 = int((lo_min[k] - BB[0]) / dx); c1 = int((lo_max[k] - BB[0]) / dx) + 1
    r0 = int((BB[3] - la_max[k]) / dy); r1 = int((BB[3] - la_min[k]) / dy) + 1
    hit[k] = dil[max(r0, 0):r1, max(c0, 0):c1].any()
log(f'presence mask: {hit.sum()} of {len(rr)} domain cells have a gear pixel (image {TWP * NT} x {THP * NT} px, {RES:.5f} deg per px)')
# self-check: every cell already known to have landings (step 05's action area; cached points) must be marked
REFD = PROJ + '/Data/_verify/fishing_step05_actionarea/'
known = np.zeros((H, W), bool)
for nm in GEAR.values():
    fp = REFD + F('fishing').format(name=nm).split('/')[-1]
    if os.path.exists(fp): known |= np.nan_to_num(read(fp)) > 0
hitg = np.zeros((H, W), bool); hitg[rr[hit], cc[hit]] = True
missed = known & domain & ~hitg
log(f'mask check: {int((known & domain).sum())} cells known to have landings, {int(missed.sum())} not marked')
if missed.any(): raise RuntimeError(f'presence mask misses {int(missed.sum())} cells with known landings; not using it')


# ---- identify sampling (cached)
def cell_points(r, c):
    xa, ya = GT[0] + c * GT[1], GT[3] + r * GT[5]
    return [to_ll.transform(xa + ox, ya - oy) for ox in (1250, 3750) for oy in (1250, 3750)]


def identify(lon, lat):
    u = (f'{FF}/identify?geometry={lon:.6f},{lat:.6f}&geometryType=esriGeometryPoint&sr=4326&layers=all:{",".join(map(str, GEAR))}'
         f'&tolerance=0&mapExtent={lon - 0.5:.4f},{lat - 0.5:.4f},{lon + 0.5:.4f},{lat + 0.5:.4f}&imageDisplay=400,400,96'
         f'&returnGeometry=false&f=json')
    res = json.loads(http(u)).get('results', [])
    out = {lid: 0.0 for lid in GEAR}
    for x in res:
        try: out[x['layerId']] = float(x['attributes'].get('Pixel Value'))
        except (TypeError, ValueError, KeyError): pass
    if len({x['layerId'] for x in res}) != len(GEAR):
        raise IOError(f'identify returned {len(res)} layers at {lon},{lat}')
    return out


done = {}
if os.path.exists(CACHE):
    with open(CACHE) as f:
        for row in csv.DictReader(f):
            done[(int(row['row']), int(row['col']), int(row['k']))] = tuple(float(row[GEAR[l]]) for l in GEAR)
todo = [(int(rr[k]), int(cc[k]), p) for k in np.where(hit)[0] for p in range(4) if (int(rr[k]), int(cc[k]), p) not in done]
log(f'identify: {len(done)} points cached, {len(todo)} to request ({THREADS} threads)')
if VERIFY and todo:
    raise RuntimeError('verification mode needs a complete cache; run s05a without --verify first')
if MAX_REQ: todo = todo[:MAX_REQ]

if todo:
    lock = threading.Lock(); new = not os.path.exists(CACHE)
    fh = open(CACHE, 'a', newline=''); wr = csv.writer(fh)
    if new: wr.writerow(['row', 'col', 'k', 'lon', 'lat'] + [GEAR[l] for l in GEAR]); fh.flush()
    t0 = time.time(); n = 0; fails = 0

    def job(t):
        r, c, p = t; lon, lat = cell_points(r, c)[p]
        return t, lon, lat, identify(lon, lat)

    with ThreadPoolExecutor(THREADS) as ex:
        futs = [ex.submit(job, t) for t in todo]
        for fu in as_completed(futs):
            try:
                (r, c, p), lon, lat, v = fu.result()
            except Exception as e:
                fails += 1; log('request failed (will be retried on the next run):', str(e)[:160]); continue
            with lock:
                wr.writerow([r, c, p, f'{lon:.6f}', f'{lat:.6f}'] + [v[l] for l in GEAR]); done[(r, c, p)] = tuple(v[l] for l in GEAR)
                n += 1
                if n % 1000 == 0:
                    fh.flush(); el = time.time() - t0
                    log(f'{n}/{len(todo)} requests, {n / el:.1f}/s, about {(len(todo) - n) / (n / el) / 60:.0f} min left')
    fh.close()
    log(f'identify finished: {n} new points in {(time.time() - t0) / 60:.1f} min, {fails} failed')

missing = sum((int(rr[k]), int(cc[k]), p) not in done for k in np.where(hit)[0] for p in range(4))
if missing:
    # raise, so run_all stops instead of letting s05/s05c reuse stale rasters (code review PIPE-01)
    raise RuntimeError(f'INCOMPLETE: {missing} points still missing; run s05a again to finish. No rasters written.')
else:
    REFD = PROJ + '/Data/_verify/fishing_step05_actionarea/'      # step 05's action-area values (2026-12-04), kept for this check
    prev = {nm: read(REFD + F('fishing').format(name=nm).split('/')[-1]) if os.path.exists(REFD + F('fishing').format(name=nm).split('/')[-1]) else None
            for nm in GEAR.values()}
    arrs = {nm: np.where(domain, 0.0, np.nan) for nm in GEAR.values()}
    outside_n, outside_lbs, tot_lbs = 0, 0.0, 0.0
    for k in range(len(rr)):                         # any cell with all 4 points cached is used, marked or not
        r, c = int(rr[k]), int(cc[k])
        if not all((r, c, p) in done for p in range(4)): continue
        v = np.mean([done[(r, c, p)] for p in range(4)], axis=0)
        for i, nm in enumerate(GEAR.values()): arrs[nm][r, c] = v[i]
        tot_lbs += float(v.sum())
        if not hit[k] and v.sum() > 0: outside_n += 1; outside_lbs += float(v.sum())
    n_unmarked_sampled = sum(1 for k in np.where(~hit)[0] if all((int(rr[k]), int(cc[k]), p) in done for p in range(4)))
    log(f'mask check 2: {n_unmarked_sampled} unmarked cells were sampled point by point anyway; {outside_n} of them have landings '
        f'({100 * outside_lbs / max(tot_lbs, 1e-9):.3f}% of all landings)')
    rows = []
    for nm, a in arrs.items():
        write_tif(OUTD + F('fishing').format(name=nm).split('/')[-1], a)
        nz = np.nansum(a > 0)
        cmp_ = ''
        if prev[nm] is not None:                     # step 05's action-area cells (sampled earlier, one layer per request)
            p0 = prev[nm]; both = np.isfinite(p0) & np.isfinite(a) & (p0 >= 0)
            d = np.abs(p0[both] - a[both]) if both.any() else np.array([0.0])
            cmp_ = f'{both.sum()} earlier cells: max |diff| {d.max():.4f} lbs, {(d > 0.01).sum()} differ'
            for r_, c_ in np.argwhere(both & (np.abs(np.nan_to_num(p0) - np.nan_to_num(a)) > 0.01))[:6]:
                pts = [done.get((int(r_), int(c_), k)) for k in range(4)]
                log(f'  {nm} differs at row {r_} col {c_} ({lon_c[r_, c_]:.3f}, {lat_c[r_, c_]:.3f}): step 05 {p0[r_, c_]:.2f}, now {a[r_, c_]:.2f}; '
                    f'points {[None if x is None else round(x[list(GEAR.values()).index(nm)], 2) for x in pts]}')
        rows.append([nm, int(domain.sum()), int(nz), round(float(np.nansum(a)), 1), cmp_])
        log(f'{nm}: {nz} cells with landings; total {np.nansum(a):,.0f} lbs per 500 m cell-sum; {cmp_}')
    write_tif(OUTD + 'fishing_gear_coverage_domain.tif', domain.astype(np.float64))
    write_csv(OUTD + 'fishing_regionwide_summary.csv', ['gear', 'domain_cells', 'cells_with_landings', 'sum_mean_lbs', 'vs_step05'], rows)
    if VERIFY and SPOT_CELLS:                        # live spot check: random cells with and without a gear pixel
        random.seed(42)
        pick = random.sample(list(np.where(hit)[0]), SPOT_CELLS // 2) + random.sample(list(np.where(~hit)[0]), SPOT_CELLS // 2)
        dmax, nd = 0.0, 0
        for k in pick:
            r, c = int(rr[k]), int(cc[k])
            live = np.mean([[identify(lon, lat)[l] for l in GEAR] for lon, lat in cell_points(r, c)], axis=0)
            stored = np.array([arrs[nm][r, c] for nm in GEAR.values()])
            dd = float(np.abs(live - stored).max()); dmax = max(dmax, dd); nd += dd > 0.01
        log(f'spot check {len(pick)} cells vs live service (half with no gear pixel): max |diff| {dmax:.4f} lbs, {nd} cells differ')
