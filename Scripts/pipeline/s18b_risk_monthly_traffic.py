"""Step 18b. Relative strike risk with MONTHLY traffic (DATA_GAPS G7). A new product alongside risk_index, which applies
the annual transit count to every month.
MarineCadastre publishes transit counts only per year. The monthly AIS track grids from s17 (band seg_all: track segments
per 5 km cell per month, each segment counted once per cell) give each cell's monthly share of the year's traffic:
    share[m] = seg_all[m] / sum over months of seg_all          (cells with < MIN_SEG segments in the year: 1/12, flat)
    transits_month[m] = annual_mean_transits x 12 x share[m]    (same annual mean as before; mean of 12 x share = 1)
    risk_mt[m] = expected whales[m] x transits_month[m]         (= risk_index[m] x 12 x share[m])
Outputs: risk_monthly_traffic/risk_mt_month01-12.tif, risk_mt_annual_sum.tif, traffic_share_month01-12.tif and
risk_monthly_traffic_summary.csv (monthly totals for the model domain and the action area, with and without monthly traffic)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import numpy as np
MIN_SEG = 12
OUTD = PROC + '/risk_monthly_traffic/'; os.makedirs(OUTD, exist_ok=True)


def band(path, name):
    d = gdal.Open(path)
    for i in range(1, d.RasterCount + 1):
        b = d.GetRasterBand(i)
        if b.GetDescription() == name:
            return b.ReadAsArray().astype(np.float64)
    raise KeyError(f'{name} not in {path}')


seg = np.array([band(IN + f'/ais_speed/ais_speed_{AIS_YEAR}_{m:02d}.tif', 'seg_all') for m in range(1, 13)])
tot = seg.sum(axis=0)
share = np.where(tot >= MIN_SEG, seg / np.maximum(tot, 1), 1 / 12.0)
aa = cell_fraction(GPKG_IN, 'action_area')
rows = []; stack = []
for m in range(1, 13):
    r = read(IN + f'/risk/risk_index_month{m:02d}.tif')          # NaN outside the model / NoData
    rmt = r * 12 * share[m - 1]
    write_tif(OUTD + f'risk_mt_month{m:02d}.tif', rmt)
    write_tif(OUTD + f'traffic_share_month{m:02d}.tif', np.where(np.isfinite(r), share[m - 1], np.nan))
    stack.append(rmt)
    rows.append([m, round(np.nansum(r), 1), round(np.nansum(rmt), 1), round(np.nansum(r * aa), 1), round(np.nansum(rmt * aa), 1),
                 round(float(np.nansum(seg[m - 1] * aa) / max(np.nansum(tot * aa), 1) * 100), 1)])
write_tif(OUTD + 'risk_mt_annual_sum.tif', np.sum(np.array(stack), axis=0))   # valid only where valid in all 12 months, as risk_index_annual_sum
write_csv(OUTD + 'risk_monthly_traffic_summary.csv',
          ['month', 'risk_domain_annual_traffic', 'risk_domain_monthly_traffic', 'risk_action_area_annual_traffic',
           'risk_action_area_monthly_traffic', 'pct_of_year_segments_in_action_area_this_month'], rows)
for x in rows: log(*x)
