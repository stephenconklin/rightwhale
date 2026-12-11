"""Step 21. GLORYS bottom temperature vs eMOLT bottom sensors.
(moved from Scripts/emolt_check.py on 2026-12-05; reads data versions from rw_config.py and honours RW_VERIFY)
In-situ check of GLORYS12 bottom temperature against eMOLT bottom (fishing-segment) temperatures over the eMOLT extract's
water years (EMOLT_RANGE, ending at WY_END in rw_config; 2018-10 to 2026-09 for the current extract).
eMOLT: erddap.emolt.net eMOLT_RT, segment_type = 3 (gear on the bottom), mean per tow, 40-45.5N, 72-65W (QC'd data only).
For each tow: GLORYS bottomT in the same month at the nearest 1/12-degree cell, and the GLORYS 2010-10..2020-09 monthly climatology there.
Outputs Data/processed/temperature/emolt_vs_glorys_*.csv: overall bias/RMSE/correlation, and water-year mean anomalies
(observed minus climatology, model minus climatology) for tows deeper than 100 m in the Gulf of Maine and for all tows."""
import csv, collections, numpy as np
from osgeo import gdal
gdal.UseExceptions()
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())   # PROJ, RAW, PROC (output), IN (inputs), GPKG (output), GPKG_IN, CETMAP, data versions (rw_config)
E = RAW + '/' + F('emolt')
GLORYS_DIR = RAW + '/glorys/'; OUT = PROC + '/temperature/'; os.makedirs(OUT, exist_ok=True)
WY_FIRST, WY_LAST = int(EMOLT_RANGE[:4]) + 1, min(WY_END, int(EMOLT_RANGE[-4:]))   # water years of the eMOLT extract (PIPE-29)
CLIM = TEMP_ERAS['2010_2020']   # climatology period ((y, m), (y, m))
bands = {}
for f in (F('glorys_era').format(var='bottomT').split('/')[-1], F('glorys_ext').format(var='bottomT').split('/')[-1]):
    ds = gdal.Open(f'NETCDF:"{GLORYS_DIR + f}":bottomT'); gt = ds.GetGeoTransform(); GH, GW = ds.RasterYSize, ds.RasterXSize
    for b in range(1, ds.RasterCount + 1):
        bands[nc_year_month(ds, b)] = (GLORYS_DIR + f, b)      # from the file's own time units (PIPE-17/29)
cache = {}
def grid(y, m):
    if (y, m) not in cache:
        f, b = bands[(y, m)]; ds = gdal.Open(f'NETCDF:"{f}":bottomT'); band = ds.GetRasterBand(b)
        a = band.ReadAsArray().astype(np.float32); nd = band.GetNoDataValue()
        if nd is not None: a[a == nd] = np.nan
        a = a * (band.GetScale() or 1.0) + (band.GetOffset() or 0.0); cache[(y, m)] = a
    return cache[(y, m)]
clim = {}
for m in range(1, 13):
    ys = [y for y in range(CLIM[0][0], CLIM[1][0] + 1) if CLIM[0] <= (y, m) <= CLIM[1]]
    clim[m] = np.nanmean(np.stack([grid(y, m) for y in ys]), axis=0)
rows = list(csv.DictReader(open(E)))[1:]
recs = []
for r in rows:
    try: lat, lon, dep, T = float(r['latitude']), float(r['longitude']), float(r['depth']), float(r['temperature'])
    except ValueError: continue
    y, m = int(r['time'][:4]), int(r['time'][5:7])
    if (y, m) not in bands or not (-2 < T < 30): continue
    c = math.floor((lon - gt[0]) / gt[1]); rr = math.floor((lat - gt[3]) / gt[5])
    if not (0 <= rr < GH and 0 <= c < GW): continue            # outside the GLORYS subset: skipped, never wrapped (PIPE-29)
    g = grid(y, m)[rr, c]; cl = clim[m][rr, c]
    if not (np.isfinite(g) and np.isfinite(cl)): continue
    wy = y + 1 if m >= 10 else y
    gom = (lat >= 42.0) and (lon >= -70.5) and (lon <= -66.0)
    recs.append((wy, m, lat, lon, dep, T, g, cl, gom))
A = np.array([(r[0], r[4], r[5], r[6], r[7], r[8]) for r in recs], float)
wy, dep, obs, mod, cl, gom = A.T
def stats_(sel):
    d = mod[sel] - obs[sel]
    return dict(n=int(sel.sum()), bias_model_minus_obs=round(float(d.mean()), 2), rmse=round(float(np.sqrt((d ** 2).mean())), 2),
                r_values=round(float(np.corrcoef(obs[sel], mod[sel])[0, 1]), 3),
                r_anomalies=round(float(np.corrcoef(obs[sel] - cl[sel], mod[sel] - cl[sel])[0, 1]), 3))
with open(OUT + 'emolt_vs_glorys_summary.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['subset', 'n_tows', 'bias_model_minus_obs_C', 'rmse_C', 'r_values', 'r_anomalies'])
    for name, sel in (('all tows', np.ones_like(wy, bool)), ('Gulf of Maine, depth > 100 m', (gom == 1) & (dep > 100)), ('depth <= 50 m', dep <= 50)):
        s = stats_(sel); w.writerow([name] + list(s.values())); print(name, s)
with open(OUT + 'emolt_vs_glorys_wy_anomalies.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['subset', 'water_year', 'n_tows', 'obs_anomaly_C', 'glorys_anomaly_C'])
    for name, base in (('Gulf of Maine, depth > 100 m', (gom == 1) & (dep > 100)), ('all tows', np.ones_like(wy, bool))):
        for y in range(WY_FIRST, WY_LAST + 1):
            sel = base & (wy == y)
            if sel.sum() >= 20:
                row = [name, y, int(sel.sum()), round(float((obs[sel] - cl[sel]).mean()), 2), round(float((mod[sel] - cl[sel]).mean()), 2)]
                w.writerow(row); print(row)
