"""Step 10. GLORYS12 temperature by era (matching the Duke density eras) and change, with per-cell significance.
Eras: Oct 2003 - Sep 2010 (water years 2004-2010) and Oct 2010 - Sep 2020 (WY 2011-2020). Variables: bottomT (sea-floor
potential temperature) and sst (thetao at 0.49 m). Seasons: annual, winter DJF, spring MAM, summer JJA, fall SON.
Era mean = mean of the era's monthly fields (native 1/12 deg), then bilinear to the Duke 5 km grid (CetMap_NA) and to an 8 km
grid in the NARW range LAEA (same origin as the 1 km range basemap). change = later minus earlier.
Significance (annual only): per native cell, Welch two-sample t-test on water-year means (7 vs 10 years); p nearest-neighbour to 8 km.
Regional tables on the 8 km grid. Regions: rightwhale.gpkg:temperature_regions (8 boxes, Gulf of Maine deep basins limited to
>150 m with the GEBCO 1 km grid) plus 'Gulf of Maine (all depths)' and 'Labrador/Newfoundland shelf' (shelf < 500 m).
NOTE: the first pass used lon/lat boxes that were not recorded; these boxes reproduce its Gulf of Maine deep-basin means
within 0.05 C. The NOAA NEFSC du Pontavice product is compared on the same native cells (processing check).
Outputs: temperature/{var}_{season}_{2003_2010|2010_2020}_mean_{5km_cetmap|range_laea_8km}.tif, {var}_{season}_change_*.tif,
{var}_annual_change_pvalue_welch_range_laea_8km.tif, regional_temperature_change.csv, regional_change_significance.csv,
nefsc_vs_glorys_era_change.csv"""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
from scipy import stats

GL = RAW + '/glorys/'
T = PROC + '/temperature/'; os.makedirs(T, exist_ok=True)
FILES = {'bottomT': (F('glorys_era').format(var='bottomT').split('/')[-1], 'bottomT'), 'sst': (F('glorys_era').format(var='sst').split('/')[-1], 'thetao')}
SEASONS = {'annual': range(1, 13), 'winter_DJF': (12, 1, 2), 'spring_MAM': (3, 4, 5), 'summer_JJA': (6, 7, 8), 'fall_SON': (9, 10, 11)}
ERAS = TEMP_ERAS   # from rw_config.py
laea_srs = osr.SpatialReference(); laea_srs.ImportFromProj4(LAEA_P4)
R1 = gdal.Open(PROC_REAL + '/covariates/gebco2026_elev_1km_range_laea.tif'); g1 = R1.GetGeoTransform()
L8 = dict(gt=(g1[0], 8000.0, 0.0, g1[3], 0.0, -8000.0), w=int(R1.RasterXSize / 8 + 0.5), h=int(R1.RasterYSize / 8 + 0.5))   # GDAL's size rule
R1 = None


def monthly(var):
    f, nc = FILES[var]
    ds = gdal.Open(f'NETCDF:"{GL + f}":{nc}'); out = {}
    for b in range(1, ds.RasterCount + 1):
        band = ds.GetRasterBand(b); a = band.ReadAsArray().astype(np.float64); nd = band.GetNoDataValue()
        if nd is not None: a[a == nd] = np.nan
        a = a * (band.GetScale() or 1.0) + (band.GetOffset() or 0.0)
        d = str(np.datetime64('1950-01-01T00') + np.timedelta64(int(float(band.GetMetadata()['NETCDF_DIM_time'])), 'h'))
        out[(int(d[:4]), int(d[5:7]))] = a
    return out, ds.GetGeoTransform()


def to_grids(arr, ngt, stem, alg='bilinear'):
    src = gdal.GetDriverByName('MEM').Create('', arr.shape[1], arr.shape[0], 1, gdal.GDT_Float32)
    src.SetGeoTransform(ngt); src.SetProjection(osr.SRS_WKT_WGS84_LAT_LONG)
    b = src.GetRasterBand(1); b.SetNoDataValue(-9999); b.WriteArray(np.where(np.isfinite(arr), arr, -9999))
    gdal.Warp(T + stem + '_5km_cetmap.tif', src, dstSRS=GRID_WKT, outputBounds=(GT[0], GT[3] + GT[5] * H, GT[0] + GT[1] * W, GT[3]),
              width=W, height=H, resampleAlg=alg, srcNodata=-9999, dstNodata=-9999, creationOptions=['COMPRESS=DEFLATE'])
    g = L8['gt']
    gdal.Warp(T + stem + '_range_laea_8km.tif', src, dstSRS=laea_srs.ExportToWkt(),
              outputBounds=(g[0], g[3] - 8000 * L8['h'], g[0] + 8000 * L8['w'], g[3]), width=L8['w'], height=L8['h'],
              resampleAlg=alg, srcNodata=-9999, dstNodata=-9999, creationOptions=['COMPRESS=DEFLATE'])


def welch_p(b, a):
    """Two-sided Welch t-test p per cell (same result as scipy.stats.ttest_ind(equal_var=False), ~1000x faster here)."""
    na, nb = a.shape[0], b.shape[0]; va = a.var(0, ddof=1) / na; vb = b.var(0, ddof=1) / nb
    with np.errstate(divide='ignore', invalid='ignore'):
        t = (b.mean(0) - a.mean(0)) / np.sqrt(va + vb); df = (va + vb) ** 2 / (va ** 2 / (na - 1) + vb ** 2 / (nb - 1))
    return 2 * stats.t.sf(np.abs(t), df)


def in_era(y, m, era):
    a, b = ERAS[era]; return a <= (y, m) <= b


def wy_means(mon, first, last):
    out = []
    for wy in range(first, last + 1):
        ms = [mon[(wy - 1, m)] for m in (10, 11, 12)] + [mon[(wy, m)] for m in range(1, 10)]
        out.append(np.mean(ms, axis=0))
    return np.array(out)


for var in FILES:
    mon, ngt = monthly(var)
    for season, months in SEASONS.items():
        means = {}
        for era in ERAS:
            means[era] = np.mean([a for (y, m), a in mon.items() if m in months and in_era(y, m, era)], axis=0)
            to_grids(means[era], ngt, f'{var}_{season}_{era}_mean')
        to_grids(means['2010_2020'] - means['2003_2010'], ngt, f'{var}_{season}_change')
    a, b = wy_means(mon, 2004, 2010), wy_means(mon, 2011, 2020)
    p = welch_p(b, a)
    to_grids(p, ngt, f'{var}_annual_change_pvalue_welch', alg='near')   # p-values are not interpolated
    for f in os.listdir(T):     # only the 8 km p-value grid is kept, as in the first pass
        if f == f'{var}_annual_change_pvalue_welch_5km_cetmap.tif': os.remove(T + f)
    log(var, 'era means, changes and p-values written')

# ---- regional tables (8 km grid) ----
g = L8['gt']; xs = g[0] + (np.arange(L8['w']) + 0.5) * 8000; ys = g[3] - (np.arange(L8['h']) + 0.5) * 8000
X, Y = np.meshgrid(xs, ys)
import pyproj
LON, LAT = pyproj.Transformer.from_crs(LAEA_P4, 'EPSG:4326', always_xy=True).transform(X, Y)
dem = gdal.Warp('', PROC_REAL + '/covariates/gebco2026_elev_1km_range_laea.tif', format='MEM', outputBounds=(g[0], g[3] - 8000 * L8['h'], g[0] + 8000 * L8['w'], g[3]),
                width=L8['w'], height=L8['h'], resampleAlg='average').ReadAsArray()
regs = []
for f in load(GPKG_IN, 'temperature_regions').getFeatures():
    bb = QgsGeometry(f.geometry()); bb.transform(tr(CETMAP, WGS84)); r = bb.boundingBox()
    regs.append((f['region'], r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum(), f['min_depth_m'], 0))
EXTRA = [('Gulf of Maine (all depths)', -70.5, 42.0, -66.0, 44.5, 0, 0), ('Labrador/Newfoundland shelf', -61.0, 46.5, -50.0, 56.0, 0, 500)]


def mask(x0, y0, x1, y1, dmin, dmax):
    m = (LON >= x0) & (LON <= x1) & (LAT >= y0) & (LAT <= y1) & (dem <= -max(dmin, 1))
    return m & (dem >= -dmax) if dmax else m


rows = []
for var in FILES:
    for season in ('annual', 'summer_JJA', 'winter_DJF'):
        a = read(T + f'{var}_{season}_2003_2010_mean_range_laea_8km.tif'); b = read(T + f'{var}_{season}_2010_2020_mean_range_laea_8km.tif')
        for name, x0, y0, x1, y1, dmin, dmax in regs:
            m = mask(x0, y0, x1, y1, dmin, dmax) & np.isfinite(a) & np.isfinite(b)
            rows.append([var, season, name, int(m.sum()), round(a[m].mean(), 2), round(b[m].mean(), 2), round((b[m] - a[m]).mean(), 2)])
write_csv(T + 'regional_temperature_change.csv', ['variable', 'season', 'region', 'n_cells_8km', 'mean_2003_2010_C', 'mean_2010_2020_C', 'change_C'], rows)
SIG = [('Gulf of Maine (all depths)',), ('Cape Cod Bay + Mass Bay', 'Cape Cod Bay + Mass Bay'), ('Great South Channel', 'Great South Channel / Nantucket Shoals'),
       ('Southern New England shelf', 'Southern New England shelf (wind areas)'), ('Bay of Fundy / Grand Manan', 'Bay of Fundy / Grand Manan Basin'),
       ('Roseway / W Scotian Shelf', 'Roseway Basin / western Scotian Shelf'), ('Southern Gulf of St. Lawrence', 'Southern Gulf of St. Lawrence'),
       ('SE calving grounds', 'Southeast U.S. calving grounds'), ('Labrador/Newfoundland shelf',)]
lookup = {r[0]: r for r in regs + EXTRA}
srows = []
for var in FILES:
    ch = read(T + f'{var}_annual_change_range_laea_8km.tif'); pv = read(T + f'{var}_annual_change_pvalue_welch_range_laea_8km.tif')
    for item in SIG:
        name, key = item[0], item[-1]
        _, x0, y0, x1, y1, dmin, dmax = lookup[key]
        m = mask(x0, y0, x1, y1, 0 if key == 'Gulf of Maine deep basins (>150 m)' else dmin, dmax) & np.isfinite(ch) & np.isfinite(pv)
        srows.append([var, name, round(ch[m].mean(), 2), round(100 * (pv[m] < 0.05).mean(), 0)])
write_csv(T + 'regional_change_significance.csv', ['variable', 'region', 'mean_change_C', 'pct_cells_p_lt_0.05_welch'], srows)

# ---- NOAA NEFSC du Pontavice bottom temperature on the same native cells (processing check) ----
NE = RAW + '/nefsc_bottom_temp/'
wy = {}
for yr in range(2003, 2021):
    ds = gdal.Open(NE + f'duPontavice_bottom_temp_{yr}.nc')
    sub = ds.GetSubDatasets(); ds = gdal.Open(sub[0][0]) if sub else ds
    ngt2 = ds.GetGeoTransform()
    for b in range(1, ds.RasterCount + 1):
        band = ds.GetRasterBand(b); a = band.ReadAsArray().astype(np.float64); nd = band.GetNoDataValue()
        if nd is not None: a[a == nd] = np.nan
        t = float(band.GetMetadata().get('NETCDF_DIM_time', 'nan'))
        d = np.datetime64('1970-01-01') + np.timedelta64(int(t), 's'); y, mo = int(str(d)[:4]), int(str(d)[5:7])
        w_ = y + 1 if mo >= 10 else y
        s, n = wy.get(w_, (0, 0)); wy[w_] = (s + np.nan_to_num(a), n + np.isfinite(a))
nm = {k: np.where(n > 0, s / np.maximum(n, 1), np.nan) for k, (s, n) in wy.items()}
ne_change = np.nanmean([nm[k] for k in range(2011, 2021)], axis=0) - np.nanmean([nm[k] for k in range(2004, 2011)], axis=0)
ny, nx = ne_change.shape
glon = ngt2[0] + (np.arange(nx) + 0.5) * ngt2[1]; glat = ngt2[3] + (np.arange(ny) + 0.5) * ngt2[5]
GLON, GLAT = np.meshgrid(glon, glat)
mon, ngt = monthly('bottomT')
gch = wy_means(mon, 2011, 2020).mean(0) - wy_means(mon, 2004, 2010).mean(0)
ci = np.clip(((GLON - ngt[0]) / ngt[1]).astype(int), 0, gch.shape[1] - 1); ri = np.clip(((GLAT - ngt[3]) / ngt[5]).astype(int), 0, gch.shape[0] - 1)
gs = gch[ri, ci]
nrows = []
for name in ('Gulf of Maine (all depths)', 'Cape Cod Bay + Mass Bay', 'Southern New England shelf (wind areas)', 'Great South Channel / Nantucket Shoals'):
    _, x0, y0, x1, y1, _, _ = lookup[name]
    m = (GLON >= x0) & (GLON <= x1) & (GLAT >= y0) & (GLAT <= y1) & np.isfinite(ne_change) & np.isfinite(gs)
    nrows.append([name, int(m.sum()), round(ne_change[m].mean(), 2), round(gs[m].mean(), 2)])
write_csv(T + 'nefsc_vs_glorys_era_change.csv', ['region', 'n_cells', 'nefsc_change_C', 'glorys_change_C'], nrows)
log('NEFSC vs GLORYS era change:', nrows)
