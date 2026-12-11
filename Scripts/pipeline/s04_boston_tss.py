"""Step 04. Boston traffic separation scheme (TSS) before and after the 2007 shift, and whale exposure in each corridor.
1. Georeference NOAA chart 13267 (Massachusetts Bay, Dec 2004 edition; raw scan 17,317 x 13,859 px). Control points are the
   10-minute graticule intersections (71 00'W to 70 10'W x 42 30'N to 42 10'N). Each graticule line (2 px wide) is found
   from the brightness profile of full-length columns/rows near its expected position, at the sub-pixel centre of the dark
   pair. The first pass (interactive) used whole-pixel positions (Data/raw/historical_chart/13267-12-2004_gcps.csv);
   the script checks it agrees with them within 1 px and writes its own GCPs (pixel indices) to chart_13267_2004_gcps_subpixel.csv;
   the affine uses index + 0.5 (GDAL corner convention). Chart graticule is NAD83 (= WGS84 at this scale); target CRS EPSG:3395 World Mercator; first-order
   affine by least squares, written as the GeoTIFF's geotransform (no resampling).
2. Pre-2007 separation zone: magenta fill segmented at 1/4 resolution (B-G>40, R-G>15, B>180), closing x3, largest
   connected component; centreline = least-squares line through the band's midpoint in every full-width column.
   It starts where it crosses the edge of the Boston precautionary area (33 CFR 167.76(a), radius 6.17 nmi; the current
   line starts there too) and is extended east to where it meets the current southbound leg.
3. Current separation zone: 33 CFR 167.77(a) centre points 42 20.73'N 70 39.06'W, 42 18.28'N 70 01.14'W, 40 49.25'N
   69 00.81'W (NAD83), cut where the pre-2007 line meets it, so both schemes cover the same route.
4. Corridors: centreline +/- 2.5 nmi (separation zone 1 nmi + 1-nmi lanes + 0.5 nmi margin), flat ends, in CetMap_NA.
5. Exposure: fraction of each 5 km cell inside a corridor (10 x 10 supersampling) x expected whales, per month, for the
   Duke 2003-2009 and 2010-2019 eras.
Outputs: chart_13267_2004_georef_epsg3395.tif; rightwhale.gpkg:boston_tss_centerlines, boston_tss_corridors;
boston_tss_exposure_comparison.csv"""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
from scipy import ndimage

CHART = RAW + '/historical_chart/13267-12-2004.jpg'
GCP_REC = RAW + '/historical_chart/13267-12-2004_gcps.csv'
NMI = 1852.0
merc = osr.SpatialReference(); merc.ImportFromEPSG(3395)
geo = osr.SpatialReference(); geo.ImportFromEPSG(4326)
for s in (merc, geo): s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
to_merc = osr.CoordinateTransformation(geo, merc)

# ---------- 1. graticule detection and affine fit ----------
ds = gdal.Open(CHART); NX, NY = ds.RasterXSize, ds.RasterYSize
rec = list(csv.DictReader(open(GCP_REC)))
cols = sorted({int(r['pixel_x']) for r in rec}); rows_ = sorted({int(r['pixel_y']) for r in rec})
lons = sorted({float(r['lon_nad83']) for r in rec}); lats = sorted({float(r['lat_nad83']) for r in rec}, reverse=True)


def darkest_line(axis, approx, half=60):
    """Index of the darkest full-length column (axis=0) or row (axis=1) within +/-half px of approx (1 px resolution)."""
    if axis == 0:
        win = ds.ReadAsArray(approx - half, 0, 2 * half + 1, NY).astype(np.float32).mean(axis=0)
        prof = win.mean(axis=0)            # mean brightness of each column (all bands)
    else:
        win = ds.ReadAsArray(0, approx - half, NX, 2 * half + 1).astype(np.float32).mean(axis=0)
        prof = win.mean(axis=1)
    i = int(np.argmin(prof)); w = np.clip(255.0 - prof[max(i - 2, 0):i + 3], 0, None)   # lines are ~2 px wide
    return approx - half + max(i - 2, 0) + float((w * np.arange(len(w))).sum() / w.sum())  # sub-pixel line centre


found_cols = [darkest_line(0, c) for c in cols]; found_rows = [darkest_line(1, r) for r in rows_]
dev = max(max(abs(a - b) for a, b in zip(found_cols, cols)), max(abs(a - b) for a, b in zip(found_rows, rows_)))
log('graticule columns', [round(v, 2) for v in found_cols], 'rows', [round(v, 2) for v in found_rows],
    f'(max deviation from the first-pass integer GCPs {dev:.2f} px)')
assert dev <= 1.0, 'graticule detection differs from the recorded GCPs by more than 1 px'
write_csv(PROC + '/chart_13267_2004_gcps_subpixel.csv', ['pixel_x', 'pixel_y', 'lon_nad83', 'lat_nad83'],
          [[round(c, 2), round(r, 2), lon, lat] for c, lon in zip(found_cols, lons) for r, lat in zip(found_rows, lats)])
gcps = []
for c, lon in zip(found_cols, lons):     # line centres are pixel indices; a GDAL geotransform counts from pixel corners,
    for r, lat in zip(found_rows, lats):  # so the centre of pixel i is at i + 0.5 (code review PIPE-25)
        x, y, _ = to_merc.TransformPoint(lon, lat); gcps.append((c + 0.5, r + 0.5, x, y, lon, lat))
G = np.array(gcps)
A = np.column_stack([np.ones(len(G)), G[:, 0], G[:, 1]])
cx, *_ = np.linalg.lstsq(A, G[:, 2], rcond=None); cy, *_ = np.linalg.lstsq(A, G[:, 3], rcond=None)
gt = (cx[0], cx[1], cx[2], cy[0], cy[1], cy[2])
res = np.hypot(A @ cx - G[:, 2], A @ cy - G[:, 3])
log(f'affine fit: RMS {np.sqrt((res ** 2).mean()):.2f} m, max {res.max():.2f} m, pixel {abs(gt[1]):.2f} m')
out_chart = PROC + '/chart_13267_2004_georef_epsg3395.tif'
gdal.Translate(out_chart, CHART, format='GTiff', creationOptions=['COMPRESS=JPEG', 'JPEG_QUALITY=90', 'TILED=YES', 'PHOTOMETRIC=YCBCR'])
o = gdal.Open(out_chart, gdal.GA_Update); o.SetGeoTransform(gt); o.SetProjection(merc.ExportToWkt()); o.BuildOverviews('AVERAGE', [2, 4, 8, 16, 32]); o = None

# ---------- 2. pre-2007 separation zone from the magenta fill ----------
FAC = 4
img = ds.ReadAsArray(buf_xsize=NX // FAC, buf_ysize=NY // FAC).astype(np.int16); ds = None
R, Gc, B = img
mask = ((B - Gc) > 40) & ((R - Gc) > 15) & (B > 180)
mask = ndimage.binary_closing(mask, iterations=3)
lab, n = ndimage.label(mask)
big = lab == (np.argmax(ndimage.sum(mask, lab, range(1, n + 1))) + 1)
cols_ = np.nonzero(big.any(axis=0))[0]
thick = big[:, cols_].sum(axis=0)
full = cols_[thick >= 0.9 * np.median(thick)]                             # columns where the band is full width
mid = np.array([np.nonzero(big[:, c])[0].mean() for c in full])
b1, b0 = np.polyfit(full, mid, 1)                                         # least-squares centreline, row = b0 + b1 * col
resid = mid - (b0 + b1 * full)
width_m = np.median(thick) * FAC * abs(gt[5]) * math.cos(math.radians(42.3))
log(f'separation-zone pixels {big.sum()}; {len(full)} full-width columns; centreline residual {np.sqrt((resid ** 2).mean()):.1f} px (1/{FAC} res); '
    f'band width ~{width_m:.0f} m (1 nmi = 1,852 m)')


def pix2geo(c4, r4):
    px, py = (c4 + 0.5) * FAC, (r4 + 0.5) * FAC
    return osr.CoordinateTransformation(merc, geo).TransformPoint(gt[0] + gt[1] * px + gt[2] * py, gt[3] + gt[4] * px + gt[5] * py)[:2]


p_w = pix2geo(full.min(), b0 + b1 * full.min()); p_e = pix2geo(full.max(), b0 + b1 * full.max())

def dm(dd, mm): return dd + mm / 60.0
CFR = [(-dm(70, 39.06), dm(42, 20.73)), (-dm(70, 1.14), dm(42, 18.28)), (-dm(69, 0.81), dm(40, 49.25))]


def intersect(p1, p2, p3, p4):
    """Intersection of line p1-p2 (extended) with segment p3-p4, in lon/lat (fine at this scale)."""
    x1, y1 = p1; x2, y2 = p2; x3, y3 = p3; x4, y4 = p4
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
    return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))


# Both schemes start at the edge of the (current) Boston precautionary area, 33 CFR 167.76(a): radius 6.17 nmi around
# 42 22.71'N 70 46.97'W, so the two corridors cover the same route. Geodesic distance (WGS84) by bisection along the line.
import pyproj
GEOD = pyproj.Geod(ellps='WGS84'); PC = (-dm(70, 46.97), dm(42, 22.71)); RPC = 6.17 * NMI


def on_circle(pa, pb):
    """Point on line pa->pb (lon/lat, linear) at geodesic distance RPC from the precautionary-area centre."""
    lo, hi = 0.0, 1.0
    f = lambda t: GEOD.inv(PC[0], PC[1], pa[0] + t * (pb[0] - pa[0]), pa[1] + t * (pb[1] - pa[1]))[2] - RPC
    for _ in range(60):
        mid_t = (lo + hi) / 2
        if (f(lo) < 0) == (f(mid_t) < 0): lo = mid_t
        else: hi = mid_t
    t = (lo + hi) / 2
    return (pa[0] + t * (pb[0] - pa[0]), pa[1] + t * (pb[1] - pa[1]))


meet = intersect(p_w, p_e, CFR[1], CFR[2])
assert GEOD.inv(PC[0], PC[1], *p_w)[2] < RPC, 'west end of the charted band should lie inside the precautionary area'
p_start = on_circle(p_w, meet)        # where the band's centreline leaves the precautionary area
log(f'charted band: first full-width column {GEOD.inv(PC[0], PC[1], *p_w)[2] / NMI:.2f} nmi from the precautionary-area centre '
    '(pre-2007 precautionary area radius was 5 nmi per the 2006 U.S. IMO proposal NAV 52/3; current 6.17 nmi; both schemes are clipped at 6.17 nmi for a like-for-like comparison)')
log('pre-2007 line start', [round(v, 5) for v in p_start], f'({GEOD.inv(PC[0], PC[1], *p_start)[2] / NMI:.2f} nmi from the precautionary-area centre)',
    '-> meets current southbound leg at', [round(v, 5) for v in meet])
log('current line start (33 CFR 167.77)', [round(v, 5) for v in CFR[0]], f'({GEOD.inv(PC[0], PC[1], *CFR[0])[2] / NMI:.2f} nmi from centre)')

# ---------- 3-4. centrelines and corridors ----------
to_cet = tr(WGS84, CETMAP)


def line(pts):
    g = QgsGeometry.fromPolylineXY([QgsPointXY(*p) for p in pts]); g.transform(to_cet)
    return g.densifyByDistance(850.0)


pre = line([p_start, meet]); cur = line([CFR[0], CFR[1], meet])
cl = memory_layer('MultiLineString', CETMAP, [('scheme', str), ('source', str), ('length_nmi', float), ('area_km2', float)])
co = memory_layer('MultiPolygon', CETMAP, [('scheme', str), ('source', str), ('length_nmi', float), ('area_km2', float)])
SRC_PRE = 'Digitized from NOAA chart 13267 (Dec 2004) by colour segmentation of separation zone; extended to current N-S leg'
SRC_CUR = '33 CFR 167.77 separation zone coordinates (effective 2007-07-01)'
for scheme, g, src in (('pre-2007', pre, SRC_PRE), ('current (2007-)', cur, SRC_CUR)):
    buf = g.buffer(2.5 * NMI, 24, Qgis.EndCapStyle.Flat, Qgis.JoinStyle.Round, 2.0)
    L, Aa = g.length() / NMI, buf.area() / 1e6
    g2 = QgsGeometry(g); g2.convertToMultiType(); b2 = QgsGeometry(buf); b2.convertToMultiType()
    add_features(cl, [(g2, [scheme, src, L, Aa])]); add_features(co, [(b2, [scheme, src, L, Aa])])
    log(f'{scheme}: {L:.2f} nmi, corridor {Aa:.1f} km2')
write_layer(cl, 'boston_tss_centerlines', dst_crs=CETMAP); write_layer(co, 'boston_tss_corridors', dst_crs=CETMAP)

# ---------- 5. exposure ----------
fpre = cell_fraction(GPKG, 'boston_tss_corridors', "scheme = 'pre-2007'")
fcur = cell_fraction(GPKG, 'boston_tss_corridors', "scheme = 'current (2007-)'")
K = CELL_KM2 / 100.0
out = []
for era in ('2003-2009', '2010-2019'):
    tp = tc = 0.0
    for m in range(1, 13):
        e = np.nan_to_num(duke('density', era, m)) * K
        a, b = (e * fpre).sum(), (e * fcur).sum(); tp += a; tc += b
        out.append([era, m, round(a, 3), round(b, 3), round(100 * (a - b) / a, 1)])
    out.append([era, 'annual', round(tp, 2), round(tc, 2), round(100 * (tp - tc) / tp, 1)])
write_csv(PROC + '/boston_tss_exposure_comparison.csv',
          ['era', 'month', 'whales_in_pre2007_corridor', 'whales_in_current_corridor', 'pct_reduction'], out)
log('annual reduction 2003-09 / 2010-19:', out[12][4], '/', out[25][4], '%')
