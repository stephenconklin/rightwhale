"""Step 18. Speed-weighted relative strike risk (needs ais_speed from s17).
(moved from Scripts/risk_speed_weighted.py on 2026-12-05; reads data versions from rw_config.py and honours RW_VERIFY)
Speed-weighted relative strike risk (run after s17_ais_speed_monthly and s15_speed_zone_coverage).
risk_speed[m] = risk_index[m] x mean P(lethal | strike) of vessel segments in that cell and month (2025 AIS tracks,
Vanderlaan & Taggart 2007 logistic). Cells with transit counts but no track segments get that month's domain-wide mean P.
This weights where whales and traffic overlap by how fast the traffic moves there; it is still a relative index.
Each monthly file has values in exactly the cells risk_index_monthMM has (cells the Duke model covers that month, Canadian
basins in summer included); the annual files only in cells modelled all 12 months, as risk_index_annual_sum (PIPE-04)."""
import os, csv, calendar, numpy as np
from osgeo import gdal, ogr
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())   # PROJ, RAW, PROC (output), IN (inputs), GPKG (output), GPKG_IN, CETMAP, data versions (rw_config)
R = IN + '/risk/'; S = IN + '/ais_speed/'; OUTD = PROC + '/risk_speed/'
os.makedirs(OUTD, exist_ok=True)
ref = gdal.Open(R + 'risk_index_month01.tif'); gt = ref.GetGeoTransform(); W, H = ref.RasterXSize, ref.RasterYSize; prj = ref.GetProjection()
SUB = 10; src = ogr.Open(GPKG_IN)
def frac(layer, where=None):
    l = src.GetLayerByName(layer); l.SetAttributeFilter(where)
    mem = gdal.GetDriverByName('MEM').Create('', W * SUB, H * SUB, 1, gdal.GDT_Byte)
    mem.SetGeoTransform((gt[0], gt[1] / SUB, 0, gt[3], 0, gt[5] / SUB)); mem.SetProjection(prj)
    gdal.RasterizeLayer(mem, [1], l, burn_values=[1]); l.SetAttributeFilter(None)
    return mem.ReadAsArray().astype(np.float32).reshape(H, SUB, W, SUB).mean(axis=(1, 3))
aa = frac('action_area')
zl = src.GetLayerByName('speed_zones_us_sma')
zones = [(f.GetField('zone_abbr'), f.GetField('start_mmdd'), f.GetField('end_mmdd')) for f in zl]
zfr = {a: frac('speed_zones_us_sma', f"zone_abbr = '{a}'") for a, _, _ in zones}
def active(st, en, m):
    sm, sd = map(int, st.split('-')); em, ed = map(int, en.split('-')); n = calendar.monthrange(AIS_YEAR, m)[1]
    return sum(((sm, sd) <= (m, d) <= (em, ed)) if (sm, sd) <= (em, ed) else ((m, d) >= (sm, sd) or (m, d) <= (em, ed)) for d in range(1, n + 1)) / n
def rd(p, b=1):
    _d = gdal.Open(p); a = _d.GetRasterBand(b).ReadAsArray().astype(np.float64); _d = None; a[(a < -1e30) | (a == -9999) | ~np.isfinite(a) | (a < 0)] = 0; return a
def write(p, a):
    o = gdal.GetDriverByName('GTiff').Create(p, W, H, 1, gdal.GDT_Float32, ['COMPRESS=DEFLATE']); o.SetGeoTransform(gt); o.SetProjection(prj)
    o.GetRasterBand(1).SetNoDataValue(-9999); o.GetRasterBand(1).WriteArray(a.astype(np.float32)); o = None
_n = gdal.Open(R + 'risk_index_annual_sum.tif'); nod = _n.ReadAsArray(); _n = None; ocean = ~((nod < -1e30) | (nod == -9999))
rows = []; ann = np.zeros((H, W)); ann_out = np.zeros((H, W))
for m in range(1, 13):
    r = rd(R + f'risk_index_month{m:02d}.tif')
    ds = gdal.Open(S + f'ais_speed_{AIS_YEAR}_{m:02d}.tif'); B = {ds.GetRasterBand(i).GetDescription(): ds.GetRasterBand(i).ReadAsArray().astype(np.float64) for i in range(1, ds.RasterCount + 1)}
    seg, pl = B['seg_all'], B['plethal_all']; pbar = pl.sum() / seg.sum()
    meanp = np.where(seg > 0, pl / np.maximum(seg, 1), pbar)
    rs = r * meanp; ann += rs
    _m = gdal.Open(R + f'risk_index_month{m:02d}.tif'); nm_ = _m.ReadAsArray(); _m = None
    valid_m = ~((nm_ < -1e30) | (nm_ == -9999) | ~np.isfinite(nm_))          # this month's model cells (PIPE-04)
    write(OUTD + f'risk_speedweighted_month{m:02d}.tif', np.where(valid_m, rs, -9999))
    act = np.zeros_like(r)
    for a, st, en in zones:
        f = active(st, en, m)
        if f: act = np.maximum(act, zfr[a] * f)
    ann_out += rs * (1 - act)
    big = B['seg_ge65ft']
    pct_fast_in = 100 * (B['seg_ge65ft_over10kn'] * (act > 0.5)).sum() / max((big * (act > 0.5)).sum(), 1)
    pct_fast_out = 100 * (B['seg_ge65ft_over10kn'] * (act <= 0.5) * (r > 0)).sum() / max((big * (act <= 0.5) * (r > 0)).sum(), 1)
    rows.append([m, round(r.sum(), 1), round(rs.sum(), 2), round(pbar, 3),
                 round(100 * (r * act).sum() / r.sum(), 1), round(100 * (rs * act).sum() / rs.sum(), 1),
                 round((rs * aa).sum(), 2), round(100 * (rs * aa).sum() / rs.sum(), 1),
                 round(pct_fast_in, 1), round(pct_fast_out, 1)])
write(OUTD + 'risk_speedweighted_annual_sum.tif', np.where(ocean, ann, -9999))
write(OUTD + 'risk_speedweighted_outside_active_sma_annual.tif', np.where(ocean, ann_out, -9999))
print('annual speed-weighted', round(ann.sum(), 1), 'pct inside active SMA', round(100 * (1 - ann_out.sum() / ann.sum()), 1))
hdr = ['month', 'risk_index_total', 'risk_speedweighted_total', 'mean_plethal_domain', 'pct_risk_in_active_sma', 'pct_speedweighted_risk_in_active_sma',
       'risk_speedweighted_action_area', 'pct_speedweighted_in_action_area', 'pct_ge65ft_segments_over_10kn_inside_active_sma', 'pct_ge65ft_segments_over_10kn_outside_sma_where_whales']
with open(OUTD + 'risk_speedweighted_monthly.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(hdr); w.writerows(rows)
for x in rows: print(x)
