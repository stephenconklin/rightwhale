"""Step 20. GLORYS water-year means, trend and recent change, regional series.
(moved from Scripts/temperature_trend.py on 2026-12-05; reads data versions from rw_config.py and honours RW_VERIFY)
GLORYS12 bottom and surface temperature, water years 2004-2026 (Oct 2003 - Sep 2026). Run in QGIS (GDAL + NumPy + SciPy).
Inputs: Data/raw/glorys/glorys12_{bottomT,sst}_monthly_2003_2020.nc and *_2021_2026-09.nc (cmems_mod_glo_phy_my_0.083deg_P1M-m).
Outputs (Data/processed/temperature/):
  {var}_wy_means_2004_2026_native.tif          23 bands, water-year means (band i = WY2003+i)
  {var}_wy_mean_5km_cetmap_wy<YYYY>.tif          each water-year mean on the 5 km Duke grid (bilinear), for the area
                                                analysis's temperature-by-year chart (loaded by s30 with period wy<YYYY>)
  {var}_trend_2004_2026_C_per_decade_*.tif     OLS slope, degC per decade
  {var}_trend_2004_2026_pvalue_*.tif           two-sided p, effective n corrected for lag-1 autocorrelation (Santer et al. 2000);
                                                regridded nearest-neighbour (the other outputs bilinear)
  {var}_recent_change_wy2021_2026_vs_wy2011_2020_*.tif
  regional_temperature_wy_series.csv, regional_temperature_trend.csv; regions saved to rightwhale.gpkg:temperature_regions"""
import csv, numpy as np
from osgeo import gdal, ogr, osr
from scipy import stats
gdal.UseExceptions()
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())   # PROJ, RAW, PROC (output), IN (inputs), GPKG (output), GPKG_IN, CETMAP, data versions (rw_config)
GLORYS_DIR = RAW + '/glorys/'; OUT = PROC + '/temperature/'; os.makedirs(OUT, exist_ok=True)
_g = lambda k, v: F(k).format(var=v).split('/')[-1]
FILES = {'bottomT': (_g('glorys_era', 'bottomT'), _g('glorys_ext', 'bottomT'), 'bottomT'),
         'sst': (_g('glorys_era', 'sst'), _g('glorys_ext', 'sst'), 'thetao')}
WY = np.arange(TREND_WY_START, WY_END + 1)
YTAG = f'{WY[0]}_{WY[-1]}'
RTAG = f'wy{RECENT_WY_START}_{WY[-1]}_vs_wy{BASE_WY[0]}_{BASE_WY[1]}'
REGIONS = [  # name, lon_min, lat_min, lon_max, lat_max, min_depth_m
    ('Gulf of Maine deep basins (>150 m)', -70.5, 42.0, -66.0, 44.5, 150),
    ('Cape Cod Bay + Mass Bay', -70.75, 41.7, -70.0, 42.6, 0),
    ('Great South Channel / Nantucket Shoals', -70.0, 40.5, -68.8, 41.6, 0),
    ('Southern New England shelf (wind areas)', -71.5, 40.5, -70.0, 41.3, 0),
    ('Bay of Fundy / Grand Manan Basin', -67.2, 44.2, -65.8, 45.2, 0),
    ('Roseway Basin / western Scotian Shelf', -66.0, 42.5, -64.5, 43.5, 0),
    ('Southern Gulf of St. Lawrence', -65.5, 46.0, -61.0, 49.0, 0),
    ('Southeast U.S. calving grounds', -81.6, 29.0, -79.8, 32.0, 0),
]
def monthly(path, var):
    ds = gdal.Open(f'NETCDF:"{path}":{var}')
    for b in range(1, ds.RasterCount + 1):
        band = ds.GetRasterBand(b); a = band.ReadAsArray().astype(np.float32)
        nd = band.GetNoDataValue(); sc = band.GetScale() or 1.0; off = band.GetOffset() or 0.0
        if nd is not None: a[a == nd] = np.nan
        a = a * sc + off
        y, m = nc_year_month(ds, b)                        # from the file's own time units (PIPE-17)
        yield y, m, a, ds.GetGeoTransform(), ds.GetProjection()

def wy_means(var):
    f1, f2, nc = FILES[var]; acc = None; cnt = None
    for path in (GLORYS_DIR + f1, GLORYS_DIR + f2):
        for y, m, a, gt, prj in monthly(path, nc):
            wy = y + 1 if m >= 10 else y
            if wy < WY[0] or wy > WY[-1]: continue
            if acc is None:
                acc = np.zeros((len(WY),) + a.shape, np.float64); cnt = np.zeros((len(WY),) + a.shape, np.int16)
            i = wy - WY[0]; ok = np.isfinite(a)
            acc[i][ok] += a[ok]; cnt[i][ok] += 1
    mean = np.where(cnt == 12, acc / np.maximum(cnt, 1), np.nan).astype(np.float32)   # complete water years only
    return mean, gt, prj

def write(path, arrs, gt, prj, nd=-9999.0):
    arrs = arrs if arrs.ndim == 3 else arrs[None]
    o = gdal.GetDriverByName('GTiff').Create(path, arrs.shape[2], arrs.shape[1], arrs.shape[0], gdal.GDT_Float32, ['COMPRESS=DEFLATE'])
    o.SetGeoTransform(gt); o.SetProjection(prj or osr.SRS_WKT_WGS84_LAT_LONG)
    for i, a in enumerate(arrs, 1):
        b = o.GetRasterBand(i); b.SetNoDataValue(nd); b.WriteArray(np.where(np.isfinite(a), a, nd))
    o = None

def regrid(src, like, dst, alg='bilinear'):
    r = gdal.Open(like); gt = r.GetGeoTransform()
    gdal.Warp(dst, src, dstSRS=r.GetProjection(), outputBounds=(gt[0], gt[3] + gt[5] * r.RasterYSize, gt[0] + gt[1] * r.RasterXSize, gt[3]),
              width=r.RasterXSize, height=r.RasterYSize, resampleAlg=alg, srcNodata=-9999, dstNodata=-9999, creationOptions=['COMPRESS=DEFLATE'])

def trend(Y):
    n, H, W = Y.shape; x = WY - WY.mean(); ok = np.all(np.isfinite(Y), axis=0)
    Yc = Y - np.nanmean(Y, axis=0)
    slope = np.nansum(x[:, None, None] * Yc, axis=0) / (x ** 2).sum()
    resid = Yc - slope[None] * x[:, None, None]
    r1 = np.nansum(resid[1:] * resid[:-1], axis=0) / np.maximum(np.nansum(resid ** 2, axis=0), 1e-12)
    neff = np.clip(n * (1 - r1) / (1 + r1), 3, n)
    se = np.sqrt(np.nansum(resid ** 2, axis=0) / (neff - 2) / (x ** 2).sum())
    p = 2 * stats.t.sf(np.abs(slope / np.maximum(se, 1e-12)), neff - 2)
    slope[~ok] = np.nan; p[~ok] = np.nan
    return slope * 10, p

def region_masks(gt, shape):
    H, W = shape; lon = gt[0] + (np.arange(W) + 0.5) * gt[1]; lat = gt[3] + (np.arange(H) + 0.5) * gt[5]
    LON, LAT = np.meshgrid(lon, lat)
    dem = gdal.Warp('', IN + '/covariates/gebco2026_elev_1km_range_laea.tif', format='MEM', dstSRS='EPSG:4326', outputBounds=(gt[0], gt[3] + gt[5] * H, gt[0] + gt[1] * W, gt[3]),
                    width=W, height=H, resampleAlg='average').ReadAsArray()
    out = {}
    for name, x0, y0, x1, y1, dmin in REGIONS:
        out[name] = (LON >= x0) & (LON <= x1) & (LAT >= y0) & (LAT <= y1) & (dem <= -max(dmin, 1))
    return out

def run():
    like8 = IN + '/temperature/bottomT_annual_change_range_laea_8km.tif'; like5 = IN + '/temperature/bottomT_annual_change_5km_cetmap.tif'
    series, trows = [], []
    for var in ('bottomT', 'sst'):
        Y, gt, prj = wy_means(var)
        write(OUT + f'{var}_wy_means_{YTAG}_native.tif', Y, gt, prj)
        tmp = OUT + f'_{var}_wy_means_5km_tmp.tif'; regrid(OUT + f'{var}_wy_means_{YTAG}_native.tif', like5, tmp)
        t5 = gdal.Open(tmp)
        for i, wy in enumerate(WY, 1):                # one file per water year on the 5 km grid
            b = t5.GetRasterBand(i); a5 = b.ReadAsArray().astype(np.float64); a5[a5 == b.GetNoDataValue()] = np.nan
            write_tif(OUT + f'{var}_wy_mean_5km_cetmap_wy{wy}.tif', a5)
        t5 = None; os.remove(tmp)
        s, p = trend(Y)
        rec = np.nanmean(Y[WY >= RECENT_WY_START], axis=0) - np.nanmean(Y[(WY >= BASE_WY[0]) & (WY <= BASE_WY[1])], axis=0)
        for tag, arr in ((f'trend_{YTAG}_C_per_decade', s), (f'trend_{YTAG}_pvalue', p), (f'recent_change_{RTAG}', rec)):
            nat = OUT + f'{var}_{tag}_native.tif'; write(nat, arr, gt, prj)
            alg = 'near' if 'pvalue' in tag else 'bilinear'   # p-values are never interpolated (as s10; code review PIPE-08)
            regrid(nat, like8, OUT + f'{var}_{tag}_range_laea_8km.tif', alg); regrid(nat, like5, OUT + f'{var}_{tag}_5km_cetmap.tif', alg)
        masks = region_masks(gt, Y.shape[1:])
        for name, msk in masks.items():
            vals = [float(np.nanmean(Y[i][msk])) for i in range(len(WY))]
            for wy, v in zip(WY, vals): series.append([var, name, int(wy), round(v, 3)])
            v = np.array(vals); sl, ps = trend(v[:, None, None]); sl, ps = float(sl[0, 0]), float(ps[0, 0])
            trows.append([var, name, int(msk.sum()), round(sl, 2), round(ps, 4), round(np.mean(v[(WY >= EARLY_WY[0]) & (WY <= EARLY_WY[1])]), 2),
                          round(np.mean(v[(WY >= BASE_WY[0]) & (WY <= BASE_WY[1])]), 2), round(np.mean(v[WY >= RECENT_WY_START]), 2),
                          round(float(np.mean(100 * (masks[name] & (p < 0.05)).sum() / max(msk.sum(), 1))), 0)])
    with open(OUT + 'regional_temperature_wy_series.csv', 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(['variable', 'region', 'water_year', 'mean_C']); w.writerows(series)
    with open(OUT + 'regional_temperature_trend.csv', 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(['variable', 'region', 'n_cells_native', 'trend_C_per_decade', 'p_regional_mean_trend',
                                        f'mean_wy{EARLY_WY[0]}_{EARLY_WY[1]}', f'mean_wy{BASE_WY[0]}_{BASE_WY[1]}', f'mean_wy{RECENT_WY_START}_{WY[-1]}', 'pct_cells_trend_p_lt_0.05'])
        w.writerows(trows)
    # regions as a layer for reproducibility
    from qgis.core import QgsVectorLayer, QgsField, QgsFeature, QgsGeometry, QgsRectangle, QgsVectorFileWriter, QgsProject, QgsCoordinateTransform, QgsCoordinateReferenceSystem
    from qgis.PyQt.QtCore import QMetaType
    lay = QgsVectorLayer('Polygon?crs=EPSG:4326', 'r', 'memory'); pr = lay.dataProvider()
    pr.addAttributes([QgsField('region', QMetaType.Type.QString), QgsField('min_depth_m', QMetaType.Type.Int)]); lay.updateFields()
    feats = []
    for name, x0, y0, x1, y1, dmin in REGIONS:
        f = QgsFeature(lay.fields()); g = QgsGeometry.fromRect(QgsRectangle(x0, y0, x1, y1)).densifyByCount(20); f.setGeometry(g); f.setAttributes([name, dmin]); feats.append(f)
    pr.addFeatures(feats)
    o = QgsVectorFileWriter.SaveVectorOptions(); o.driverName = 'GPKG'; o.layerName = 'temperature_regions'
    o.actionOnExistingFile = QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
    o.ct = QgsCoordinateTransform(lay.crs(), CETMAP, QgsProject.instance())
    QgsVectorFileWriter.writeAsVectorFormatV3(lay, GPKG, QgsProject.instance().transformContext(), o)
    for r in trows: print(r)

run()
