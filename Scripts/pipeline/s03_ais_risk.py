"""Step 03. AIS transits to the 5 km grid and the monthly relative strike-risk index.
AIS Vessel Transit Counts 2025 (MarineCadastre, 100 m Web Mercator COG, UInt32, 0 = no transits) averaged to the Duke
5 km grid. srcNodata is switched off so 0 counts as a real zero; overviews are not used. Mean, not sum: Web Mercator
'100 m' cells are ~73 m on the ground at 42 N, so a sum would depend on latitude.
Risk[m] = Duke 2010-2019 density[m] / 100 x 25 (expected whales per cell) x mean transits. NoData where Duke is NoData.
Annual sum: only cells modeled in all 12 months (40,747 cells); cells modeled only Aug-Sep (Canadian basins) are NoData.
Outputs: ais_2025_mean_transits_5km.tif; risk/risk_index_month01-12.tif, risk_index_annual_sum.tif;
risk_index_monthly_action_area.csv (action area = cell centres, as in step 02)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())

SRC = RAW + '/' + F('ais_raw')
out_ais = PROC + '/' + F('ais_5km')
bounds = (GT[0], GT[3] + GT[5] * H, GT[0] + GT[1] * W, GT[3])
gdal.Warp(out_ais, SRC, dstSRS=GRID_WKT, outputBounds=bounds, width=W, height=H, resampleAlg='average',
          srcNodata='None', dstNodata=-9999, overviewLevel='NONE', outputType=gdal.GDT_Float32,
          creationOptions=['COMPRESS=DEFLATE'], multithread=True)
ais = read(out_ais)
log('AIS 5 km: max', np.nanmax(ais), 'mean', round(float(np.nanmean(ais)), 3))

inside = cell_centres(GPKG_IN, 'action_area')
K = CELL_KM2 / 100.0
rows, ann, allvalid = [], np.zeros((H, W)), np.ones((H, W), bool)
for m in range(1, 13):
    d = duke('density', m=m)
    r = d * K * np.nan_to_num(ais)
    write_tif(PROC + f'/risk/risk_index_month{m:02d}.tif', r)
    allvalid &= np.isfinite(d); ann += np.nan_to_num(r)
    aa, tot = np.nansum(r[inside]), np.nansum(r)
    rows.append([m, round(aa, 1), round(tot, 1), round(100 * aa / tot, 1), round(np.nansum(d[inside]) * K, 1)])
write_tif(PROC + '/risk/risk_index_annual_sum.tif', np.where(allvalid, ann, np.nan))
write_csv(PROC + '/risk_index_monthly_action_area.csv',
          ['month', 'risk_index_action_area', 'risk_index_model_total', 'pct_in_action_area', 'expected_animals_action_area'], rows)
log('risk totals Jan/Apr:', rows[0][2], rows[3][2])
