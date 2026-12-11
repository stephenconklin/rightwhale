"""Compare every output written in verification mode (Data/_verify/processed/) with the existing file in Data/processed/.
Run in QGIS after one or more pipeline scripts were run with RW_VERIFY=1:
    exec(open(PIPE + '/verify_outputs.py').read()); compare(['ais_2025_mean_transits_5km.tif', ...])  # or compare() for all
Rasters: same size/grid, NoData mask agreement, max |difference|, share of cells differing by > tol.
CSVs: same rows/columns; max |difference| of numeric columns; exact match of text columns.
GeoPackage layers: feature count, total area/length, symmetric-difference area / area (polygons) or Hausdorff distance (lines).
Results are appended to Data/_verify/verification_results.csv."""
import os, csv, math, time
import numpy as np
from osgeo import gdal, ogr
gdal.UseExceptions(); ogr.UseExceptions()
PROJ = os.environ.get('RW_PROJ', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale')
REAL = PROJ + '/Data/processed'; VER = PROJ + '/Data/_verify/processed'
RES = PROJ + '/Data/_verify/verification_results.csv'


def _ras(rel, tol):
    a_ds, b_ds = gdal.Open(f'{REAL}/{rel}'), gdal.Open(f'{VER}/{rel}')  # noqa: datasets kept in scope
    if (a_ds.RasterXSize, a_ds.RasterYSize, a_ds.RasterCount) != (b_ds.RasterXSize, b_ds.RasterYSize, b_ds.RasterCount):
        return 'FAIL', f'shape {a_ds.RasterXSize}x{a_ds.RasterYSize}x{a_ds.RasterCount} vs {b_ds.RasterXSize}x{b_ds.RasterYSize}x{b_ds.RasterCount}'
    if np.max(np.abs(np.array(a_ds.GetGeoTransform()) - np.array(b_ds.GetGeoTransform()))) > 1e-6:
        # different georeferencing: report how far the corners moved (map units) instead of comparing cells
        def corners(ds):
            g = ds.GetGeoTransform(); X, Y = ds.RasterXSize, ds.RasterYSize
            return np.array([(g[0] + c * g[1] + r * g[2], g[3] + c * g[4] + r * g[5]) for c, r in ((0, 0), (X, 0), (0, Y), (X, Y))])
        shift = np.hypot(*(corners(a_ds) - corners(b_ds)).T).max()
        return 'DIFF', f'georeferencing differs: corners moved up to {shift:.2f} map units (same size {a_ds.RasterXSize}x{a_ds.RasterYSize})'
    worst, notes = 'PASS', []
    for bi in range(1, a_ds.RasterCount + 1):
        ba, bb = a_ds.GetRasterBand(bi), b_ds.GetRasterBand(bi)
        a = ba.ReadAsArray().astype(np.float64); b = bb.ReadAsArray().astype(np.float64)
        for arr, band in ((a, ba), (b, bb)):
            nd = band.GetNoDataValue()
            if nd is not None: arr[arr == nd] = np.nan
            arr[(arr < -1e30) | ~np.isfinite(arr)] = np.nan
        ma, mb = np.isfinite(a), np.isfinite(b)
        mask_diff = int((ma != mb).sum())
        both = ma & mb
        d = np.abs(a[both] - b[both]) if both.any() else np.array([0.0])
        scale = max(np.nanmax(np.abs(a[both])) if both.any() else 1.0, 1e-12)
        nbad = int((d > tol * max(1.0, scale)).sum())
        status = 'PASS' if mask_diff == 0 and d.max() <= tol * max(1.0, scale) else ('CLOSE' if (mask_diff + nbad) <= 0.001 * ma.sum() else 'DIFF')
        notes.append(f'b{bi}: max|d|={d.max():.3g} (scale {scale:.3g}); cells>tol {nbad}; nodata-mask diff {mask_diff}; sums {np.nansum(a):.6g} vs {np.nansum(b):.6g}')
        worst = max(worst, status, key=['PASS', 'CLOSE', 'DIFF', 'FAIL'].index)
    return worst, ' | '.join(notes[:4]) + (' ...' if len(notes) > 4 else '')


def _csv(rel, tol):
    A = list(csv.reader(open(f'{REAL}/{rel}'))); B = list(csv.reader(open(f'{VER}/{rel}')))
    if A[0] != B[0]:
        return 'FAIL', f'header {A[0]} vs {B[0]}'
    if len(A) != len(B):
        return 'FAIL', f'rows {len(A) - 1} vs {len(B) - 1}'
    maxd, txt = 0.0, 0
    for ra, rb in zip(A[1:], B[1:]):
        for x, y in zip(ra, rb):
            try:
                fx, fy = float(x), float(y)
                if math.isnan(fx) or math.isnan(fy):      # NaN vs a number is a mismatch; NaN vs NaN is equal (PIPE-13)
                    txt += math.isnan(fx) != math.isnan(fy); continue
                dd = abs(fx - fy) / max(1.0, abs(fx)); maxd = max(maxd, dd)
            except ValueError:
                txt += x != y
    st = 'PASS' if maxd <= tol and txt == 0 else ('CLOSE' if maxd <= 100 * tol and txt == 0 else 'DIFF')
    return st, f'{len(A) - 1} rows; max relative |d| {maxd:.3g}; text mismatches {txt}'


def _layer(name, tol):
    dsa, dsb = ogr.Open(f'{REAL}/rightwhale.gpkg'), ogr.Open(f'{VER}/rightwhale.gpkg')   # keep datasets alive
    a, b = dsa.GetLayerByName(name), dsb.GetLayerByName(name)
    if b is None:
        return 'FAIL', 'layer missing'
    if a is None:                                         # a layer the real GeoPackage does not have yet (PIPE-13)
        return 'NEW', 'no counterpart in Data/processed/rightwhale.gpkg'
    na, nb = a.GetFeatureCount(), b.GetFeatureCount()
    gtype = ogr.GT_Flatten(a.GetGeomType())
    def union(lyr):
        kind = {ogr.wkbPolygon: ogr.wkbMultiPolygon, ogr.wkbMultiPolygon: ogr.wkbMultiPolygon,
                ogr.wkbLineString: ogr.wkbMultiLineString, ogr.wkbMultiLineString: ogr.wkbMultiLineString}.get(gtype, ogr.wkbGeometryCollection)
        out = ogr.Geometry(kind); lyr.ResetReading()
        for f in lyr:
            g = f.GetGeometryRef()
            if g is None: continue
            g = g.Clone()
            if kind == ogr.wkbMultiPolygon:
                g = g.MakeValid() if hasattr(g, 'MakeValid') else g.Buffer(0)
                if ogr.GT_Flatten(g.GetGeometryType()) == ogr.wkbGeometryCollection:
                    for i in range(g.GetGeometryCount()):
                        p = g.GetGeometryRef(i)
                        if ogr.GT_Flatten(p.GetGeometryType()) == ogr.wkbPolygon: out.AddGeometry(p)
                        elif ogr.GT_Flatten(p.GetGeometryType()) == ogr.wkbMultiPolygon:
                            for j in range(p.GetGeometryCount()): out.AddGeometry(p.GetGeometryRef(j))
                    continue
            if ogr.GT_Flatten(g.GetGeometryType()) in (ogr.wkbMultiPolygon, ogr.wkbMultiLineString):
                for i in range(g.GetGeometryCount()): out.AddGeometry(g.GetGeometryRef(i))
            else:
                out.AddGeometry(g)
        if kind == ogr.wkbMultiPolygon:
            return out.UnionCascaded() if out.GetGeometryCount() else out
        return out
    ua, ub = union(a), union(b)
    if gtype in (ogr.wkbPolygon, ogr.wkbMultiPolygon):
        ua, ub = ua.Buffer(0), ub.Buffer(0)
        A, B = ua.GetArea(), ub.GetArea(); sym = ua.SymDifference(ub).GetArea()
        rel = sym / max(A, 1e-9)
        st = 'PASS' if na == nb and rel <= tol else ('CLOSE' if rel <= 0.01 else 'DIFF')
        return st, f'features {na} vs {nb}; area {A / 1e6:.2f} vs {B / 1e6:.2f} km2; sym-diff/area {rel:.2e}'
    if gtype in (ogr.wkbLineString, ogr.wkbMultiLineString):
        La, Lb = ua.Length(), ub.Length()
        hd = max(_hausdorff(ua, ub), _hausdorff(ub, ua))
        st = 'PASS' if na == nb and hd <= 1.0 else ('CLOSE' if hd <= 200 else 'DIFF')
        return st, f'features {na} vs {nb}; length {La / 1000:.2f} vs {Lb / 1000:.2f} km; Hausdorff {hd:.1f} m'
    if gtype in (ogr.wkbPoint, ogr.wkbMultiPoint):
        return ('PASS' if na == nb else 'DIFF'), f'features {na} vs {nb}'
    return ('PASS' if na == nb else 'DIFF'), f'features {na} vs {nb}'


def _hausdorff(g1, g2):
    """Max distance from vertices of g1 to g2 (directed, vertex-based)."""
    pts = []
    def walk(g):
        if g.GetGeometryCount():
            for i in range(g.GetGeometryCount()): walk(g.GetGeometryRef(i))
        else:
            pts.extend(g.GetPoints() or [])
    walk(g1)
    step = max(1, len(pts) // 3000)
    mx = 0.0
    for p in pts[::step]:
        pt = ogr.Geometry(ogr.wkbPoint); pt.AddPoint_2D(p[0], p[1]); mx = max(mx, pt.Distance(g2))
    return mx


def compare(items=None, tol=1e-4, step=''):
    """items: relative paths under Data/processed (rasters .tif, .csv) and 'gpkg:<layer>'. None = everything present in _verify."""
    if items is None:
        items = []
        for root, _, files in os.walk(VER):
            for f in files:
                rel = os.path.relpath(os.path.join(root, f), VER)
                if rel.endswith(('.tif', '.csv')): items.append(rel)
        if os.path.exists(f'{VER}/rightwhale.gpkg'):
            ds = ogr.Open(f'{VER}/rightwhale.gpkg')
            items += ['gpkg:' + ds.GetLayer(i).GetName() for i in range(ds.GetLayerCount())]
    out = []
    for it in items:
        try:
            if not it.startswith('gpkg:') and not os.path.exists(f'{REAL}/{it}'):
                st, note = 'NEW', 'no first-pass counterpart (output added by the scripted pipeline)'
            elif it.startswith('gpkg:'): st, note = _layer(it[5:], tol)
            elif it.endswith('.csv'): st, note = _csv(it, tol)
            else: st, note = _ras(it, tol)
        except Exception as e:
            st, note = 'FAIL', f'{type(e).__name__}: {e}'
        out.append([time.strftime('%Y-%m-%d %H:%M'), step, it, st, note])
        if not globals().get('QUIET') or st != 'PASS': print(f'{st:5s} {it}: {note}')
    new = not os.path.exists(RES)
    os.makedirs(os.path.dirname(RES), exist_ok=True)
    with open(RES, 'a', newline='') as fh:
        w = csv.writer(fh)
        if new: w.writerow(['checked', 'step', 'output', 'status', 'detail'])
        w.writerows(out)
    return out
