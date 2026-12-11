"""Step 11. Change in modeled right whale density between the Duke eras (2010-2019 minus 2003-2009), by season.
Seasons: annual, winter DJF, spring MAM, summer JJA, fall SON. A cell is used only if the model predicts it in every month of
the season in both eras ('full coverage'); otherwise Canadian cells that are modeled only in Aug-Sep would enter seasonal means
with partial months (the first-pass error corrected on 2026-12-04).
change = mean density of the season's months (2010-19) - same (2003-09), animals per 100 km2.
share change (%) = cell's share of the season's total (2010-19) - share (2003-09); the shares sum to 100% in each era, so the
map shows redistribution independent of the total.
Outputs: change/narw_density_change_{season}_2010s_minus_2000s.tif, narw_density_sharechange_{season}_2010s_minus_2000s_pct.tif,
narw_density_change_summary.csv (full-coverage cells, mean expected animals per month in them, min/max change)"""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
SEASONS = {'annual': range(1, 13), 'winter_DJF': (12, 1, 2), 'spring_MAM': (3, 4, 5), 'summer_JJA': (6, 7, 8), 'fall_SON': (9, 10, 11)}
OUTD = PROC + '/change/'; os.makedirs(OUTD, exist_ok=True)
K = CELL_KM2 / 100.0
rows = []
for s, months in SEASONS.items():
    A = np.array([duke('density', '2003-2009', m) for m in months]); B = np.array([duke('density', '2010-2019', m) for m in months])
    full = np.all(np.isfinite(A), 0) & np.all(np.isfinite(B), 0)
    ma = np.where(full, A.mean(0), np.nan); mb = np.where(full, B.mean(0), np.nan)
    ch = mb - ma
    sh = 100 * (mb / np.nansum(mb) - ma / np.nansum(ma))
    write_tif(OUTD + f'narw_density_change_{s}_2010s_minus_2000s.tif', ch)
    write_tif(OUTD + f'narw_density_sharechange_{s}_2010s_minus_2000s_pct.tif', sh)
    rows.append([s, int(full.sum()), round(np.nansum(ma) * K, 1), round(np.nansum(mb) * K, 1), round(np.nanmin(ch), 2), round(np.nanmax(ch), 2)])
write_csv(OUTD + 'narw_density_change_summary.csv',
          ['season', 'cells_full_coverage', 'mean_animals_2003_2009', 'mean_animals_2010_2019', 'min_change_per100km2', 'max_change_per100km2'], rows)
log('density change summary', rows)
