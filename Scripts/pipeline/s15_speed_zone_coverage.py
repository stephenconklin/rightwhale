"""Step 15. Share of relative strike risk inside active U.S. SMAs, by month.
(moved from Scripts/speed_zone_coverage.py on 2026-12-05; reads data versions from rw_config.py and honours RW_VERIFY)
Share of modeled relative strike risk (U.S. model domain) that falls inside active U.S. Seasonal Management Areas, by month.
Run in QGIS after speed_zones.py. Writes Data/processed/speedzones/*.csv and sma_fraction_5km.tif."""
import os, calendar, csv
import numpy as np
from osgeo import gdal, ogr
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())   # PROJ, RAW, PROC (output), IN (inputs), GPKG (output), GPKG_IN, CETMAP, data versions (rw_config)
R = IN + '/risk/'
OUTD = PROC + '/speedzones/'; os.makedirs(OUTD, exist_ok=True)
SUB = 10  # 500 m subcells per 5 km cell side
ref = gdal.Open(R + 'risk_index_month01.tif'); gt = ref.GetGeoTransform(); W, H = ref.RasterXSize, ref.RasterYSize
src = ogr.Open(GPKG_IN); lyr = src.GetLayerByName('speed_zones_us_sma')
YEAR = AIS_YEAR  # traffic year, used for day counts

def frac_raster(where):
    lyr.SetAttributeFilter(where)
    mem = gdal.GetDriverByName('MEM').Create('', W * SUB, H * SUB, 1, gdal.GDT_Byte)
    mem.SetGeoTransform((gt[0], gt[1] / SUB, 0, gt[3], 0, gt[5] / SUB)); mem.SetProjection(ref.GetProjection())
    gdal.RasterizeLayer(mem, [1], lyr, burn_values=[1])
    a = mem.ReadAsArray().astype(np.float32)
    lyr.SetAttributeFilter(None)
    return a.reshape(H, SUB, W, SUB).mean(axis=(1, 3))

def active_days(st, en, month):
    sm, sd = map(int, st.split('-')); em, ed = map(int, en.split('-'))
    n = calendar.monthrange(YEAR, month)[1]; days = 0
    for d in range(1, n + 1):
        k = (month, d); s = (sm, sd); e = (em, ed)
        on = (s <= k <= e) if s <= e else (k >= s or k <= e)
        days += on
    return days / n

zones = [(f.GetField('zone_name'), f.GetField('zone_abbr'), f.GetField('start_mmdd'), f.GetField('end_mmdd')) for f in lyr]
fr = {abbr: frac_raster(f"zone_abbr = '{abbr}'") for _, abbr, _, _ in zones}
anyz = np.clip(sum(fr.values()), 0, 1)
drv = gdal.GetDriverByName('GTiff')
o = drv.Create(OUTD + 'sma_fraction_5km.tif', W, H, 1, gdal.GDT_Float32, ['COMPRESS=DEFLATE'])
o.SetGeoTransform(gt); o.SetProjection(ref.GetProjection()); o.GetRasterBand(1).WriteArray(anyz); o = None

aa = None
al = src.GetLayerByName('action_area')
mem = gdal.GetDriverByName('MEM').Create('', W * SUB, H * SUB, 1, gdal.GDT_Byte)
mem.SetGeoTransform((gt[0], gt[1] / SUB, 0, gt[3], 0, gt[5] / SUB)); mem.SetProjection(ref.GetProjection())
gdal.RasterizeLayer(mem, [1], al, burn_values=[1]); aa = mem.ReadAsArray().astype(np.float32).reshape(H, SUB, W, SUB).mean(axis=(1, 3))

rows, zrows = [], []
for m in range(1, 13):
    r = gdal.Open(R + f'risk_index_month{m:02d}.tif').ReadAsArray().astype(np.float64)
    r[(r < -1e30) | (r == -9999)] = 0; r[~np.isfinite(r)] = 0; r[r < 0] = 0
    act = np.zeros_like(r)
    for name, abbr, st, en in zones:
        f = active_days(st, en, m)
        if f > 0:
            act = np.maximum(act, fr[abbr] * f)
            zrows.append([m, name, round(f, 3), round(float((r * fr[abbr]).sum()), 2)])
    tot = r.sum(); ins = (r * act).sum(); geo = (r * anyz).sum()
    tot_aa = (r * aa).sum(); ins_aa = (r * act * aa).sum()
    rows.append([m, round(tot, 1), round(ins, 1), round(100 * ins / tot, 1) if tot else 0, round(100 * geo / tot, 1) if tot else 0,
                 round(tot_aa, 1), round(100 * ins_aa / tot_aa, 1) if tot_aa else 0])
with open(OUTD + 'sma_risk_coverage_monthly.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['month', 'risk_total_model', 'risk_in_active_sma', 'pct_in_active_sma', 'pct_in_sma_footprint_any_season',
                                    'risk_total_action_area', 'pct_action_area_in_active_sma']); w.writerows(rows)
with open(OUTD + 'sma_risk_by_zone_monthly.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['month', 'zone_name', 'fraction_of_month_active', 'risk_in_zone_footprint']); w.writerows(zrows)
for x in rows: print(x)

# Annual: risk outside active SMAs (sum over months), for mapping gaps
ann_out = np.zeros((H, W)); ann_tot = np.zeros((H, W))
for m in range(1, 13):
    r = gdal.Open(R + f'risk_index_month{m:02d}.tif').ReadAsArray().astype(np.float64)
    r[(r < -1e30) | (r == -9999) | ~np.isfinite(r) | (r < 0)] = 0
    act = np.zeros_like(r)
    for name, abbr, st, en in zones:
        f = active_days(st, en, m)
        if f > 0: act = np.maximum(act, fr[abbr] * f)
    ann_out += r * (1 - act); ann_tot += r
o = drv.Create(OUTD + 'risk_outside_active_sma_annual.tif', W, H, 1, gdal.GDT_Float32, ['COMPRESS=DEFLATE'])
o.SetGeoTransform(gt); o.SetProjection(ref.GetProjection()); o.GetRasterBand(1).SetNoDataValue(-9999)
nod = gdal.Open(R + 'risk_index_annual_sum.tif').ReadAsArray()
outw = ann_out.copy(); outw[(nod < -1e30) | (nod == -9999)] = -9999
o.GetRasterBand(1).WriteArray(outw); o = None
print('annual total', round(ann_tot.sum(), 1), 'outside', round(ann_out.sum(), 1), 'pct inside', round(100 * (1 - ann_out.sum() / ann_tot.sum()), 1))
