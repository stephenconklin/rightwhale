"""Step 05c. Range-wide stressor layers (0-1) with FIXED references, for the dashboard's area analysis.

Step 05 scales each stressor to the action area's own 99th percentile, so its values mean different things in different
areas. Here every stressor is scaled once against a fixed reference, so an area's cumulative index can be compared with
any other area's (decided 2026-12-05, Documents/AREA_ANALYSIS.md). Step 05's action-area products are unchanged.

  vessel traffic  D = log1p(mean AIS transits) / 99th percentile of log1p over all Duke model cells (any month), capped at 1
  wind lease      D = fraction of the 5 km cell inside a BOEM lease outline (10 x 10 supersampled); no rescaling needed
  fixed gear      D = mean over the three gear types of log1p(landings) / 99th percentile of log1p over the cells WITH
                  landings of that gear, capped at 1. Landings come from step 05a (NOAA Fishing Footprints, U.S. waters from
                  Maine to North Carolina); outside that coverage domain the layer is NoData (unknown, not zero) and the
                  area analysis reports gear coverage. (Until 2026-12-05 the reference was the 99th percentile over the
                  2,197 action-area cells, zeros included, because only those had been sampled.)
Range-wide cumulative index (map layer): I[m] = E[m] x (1 x D_vessel + 1 x D_gear + 0.3 x D_wind) on every Duke model cell,
  E = expected whales per cell (Duke 2010-2019 density x 25 km2 / 100); D_gear counts as 0 outside the gear coverage domain
  (cumulative/fishing_gear_coverage_domain.tif), so the index there leaves gear out.
Outputs: cumulative/stressor_{vessel_traffic,wind_lease,fixed_gear}_rangewide_0to1.tif, cumulative/stressor_rangewide_references.csv,
  cumulative/cumulative_index_rangewide_month01-12.tif, cumulative/cumulative_index_rangewide_annual.tif"""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
OUTD = PROC + '/cumulative/'; os.makedirs(OUTD, exist_ok=True)
GEAR = ('pot_lobster', 'pot_other', 'gillnet_sink')

# model domain: cells the Duke 2010-2019 model predicts in any month
model = np.zeros((H, W), bool)
for m in range(1, 13): model |= np.isfinite(duke('density', '2010-2019', m))
depth = read(IN + '/covariates/cov_depth_m_5km.tif')
ocean = np.isfinite(depth) & (depth < 0)

# vessel traffic
ais = read(IN + '/' + F('ais_5km'))
v = np.log1p(np.where(np.isfinite(ais), ais, 0.0))
p_v = float(np.percentile(v[model], 99))
D_v = np.where(ocean, np.clip(v / p_v, 0, 1), np.nan)

# wind lease coverage
src = ogr.Open(RAW + '/' + F('wind')); lyr = src.GetLayer(0)
m10 = mem_grid(10); gdal.RasterizeLayer(m10, [1], lyr, burn_values=[1]); src = None
D_w = np.where(ocean, m10.ReadAsArray().astype(np.float64).reshape(H, 10, W, 10).mean(axis=(1, 3)), np.nan)

# fixed gear (sampled cells only)
gl, refs = [], []
for name in GEAR:
    a = read(IN + '/' + F('fishing').format(name=name))
    covered = np.isfinite(a) & model
    g = np.log1p(np.where(covered, a, np.nan))
    pos = covered & (a > 0)
    p = float(np.percentile(g[pos], 99))
    gl.append(np.clip(g / p, 0, 1)); refs.append((name, p, int(pos.sum())))
D_g = np.mean(gl, axis=0)                       # NaN outside the coverage domain

for nm, arr in (('vessel_traffic', D_v), ('wind_lease', D_w), ('fixed_gear', D_g)):
    write_tif(f'{OUTD}stressor_{nm}_rangewide_0to1.tif', arr)
rows = [['vessel_traffic', 'log1p(mean AIS transits per 100 m cell)', round(p_v, 6), int(model.sum()), 'Duke model cells, any month']]
rows += [[f'fixed_gear:{n}', 'log1p(landings lbs per 500 m cell, 2020-2024 mean)', round(p, 6), k, 'cells with landings, coverage domain (step 05a)'] for n, p, k in refs]
rows += [['wind_lease', 'fraction of cell inside a BOEM lease', 1.0, int(ocean.sum()), 'no rescaling']]
write_csv(OUTD + 'stressor_rangewide_references.csv', ['stressor', 'x', 'p99_reference', 'n_cells', 'reference_cells'], rows)
log(f'range-wide references: vessel p99 {p_v:.4f} over {model.sum()} cells; gear', [(n, round(p, 4), k) for n, p, k in refs],
    f'| wind cells > 0: {(D_w > 0).sum()} | gear cells: {np.isfinite(D_g).sum()}')

# range-wide cumulative index (fixed references; gear left out where not covered)
Dg0 = np.nan_to_num(D_g); tot = np.zeros((H, W)); cnt = np.zeros((H, W), bool)
for m in range(1, 13):
    E = duke('density', '2010-2019', m) * CELL_KM2 / 100.0
    I = np.where(model & np.isfinite(E), np.nan_to_num(E) * (np.nan_to_num(D_v) + Dg0 + 0.3 * np.nan_to_num(D_w)), np.nan)
    write_tif(f'{OUTD}cumulative_index_rangewide_month{m:02d}.tif', I)
    tot += np.nan_to_num(I); cnt |= np.isfinite(I)
write_tif(f'{OUTD}cumulative_index_rangewide_annual.tif', np.where(cnt, tot, np.nan))
log(f'range-wide cumulative index: annual total {tot.sum():.1f}; share from cells with gear data {100 * tot[np.isfinite(D_g)].sum() / tot.sum():.1f}%')
