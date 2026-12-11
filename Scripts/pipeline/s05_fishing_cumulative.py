"""Step 05. Fixed-gear fishing layers, stressor rasters (0-1) and the cumulative index for the action area, with sensitivity.
Fishing: NOAA NMFS Fishing Footprints (Northeast Ocean Data MapServer, landings 2020-2024 annual average, lbs per 500 m
cell): layer 78 Pot-Lobster, 83 Pot-Other, 89 Gillnet-Sink. There is no bulk download, so each action-area cell (centre
inside the area and modeled by Duke; 2,197 cells) is sampled with the MapServer identify operation at 4 points
(offsets 1.25 and 3.75 km from the cell corner), and the 4 values are averaged ('NoData' = 0). 8,788 requests per layer.
Stressors, each on action-area cells only: D = log1p(x) / 99th percentile of log1p(x) over those cells, capped at 1.
  vessel traffic: x = mean AIS transits (step 03); fixed gear: mean of the three gear stressors; wind: fraction of the
  cell inside a BOEM lease (10 x 10 supersampled).
Cumulative index (Halpern et al. 2015 form, one receptor): I[m] = E[m] x (1 x D_vessel + 1 x D_gear + 0.3 x D_wind),
E = expected whales per cell (Duke 2010-2019). Annual = sum of months. Sensitivity: drop each stressor, and equal weights.
Since 2026-12-05 the fishing rasters are region-wide (step 05a samples the same service the same way, three layers per
request); this step still uses only the action-area cells, so its outputs are unchanged.
FORCE_FISHING = True re-downloads the fishing layers for the ACTION AREA ONLY and writes them under the same names as s05a's
region-wide rasters, so it REPLACES the region-wide data with action-area-only data: run s05a again afterwards (code review
DOC-17). Otherwise existing rasters are reused and, in verification mode,
spot-checked against the live service at SPOT_CELLS random cells.
Outputs: cumulative/fishing_*_landings_lbs_2020_2024.tif, stressor_*_0to1.tif, cumulative_index_month01-12.tif,
cumulative_index_annual.tif, cumulative_index_monthly.csv, cumulative_index_sensitivity.csv"""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import random
from scipy import stats as sst

FORCE_FISHING = globals().get('FORCE_FISHING', False)
SPOT_CELLS = globals().get('SPOT_CELLS', 40)
FF = 'https://services.northeastoceandata.org/arcgis1/rest/services/OceanUses/NOAA_NMFS_Fishing_Footprints/MapServer'
GEAR = {'pot_lobster': 78, 'pot_other': 83, 'gillnet_sink': 89}
OUTD = PROC + '/cumulative/'; os.makedirs(OUTD, exist_ok=True)

d1 = duke('density', m=1)
aa = cell_centres(GPKG_IN, 'action_area') & np.isfinite(d1)
cells = np.argwhere(aa)
import pyproj
to_ll = pyproj.Transformer.from_crs(CETMAP_P4, 'EPSG:4326', always_xy=True)


def identify(layer, lon, lat):
    u = (f'{FF}/identify?geometry={lon:.6f},{lat:.6f}&geometryType=esriGeometryPoint&sr=4326&layers=all:{layer}&tolerance=0'
         f'&mapExtent={lon - 0.5:.4f},{lat - 0.5:.4f},{lon + 0.5:.4f},{lat + 0.5:.4f}&imageDisplay=400,400,96&returnGeometry=false&f=json')
    for attempt in range(4):
        try:
            j = json.loads(curl(u, timeout=60))
            if 'error' in j or 'results' not in j: raise IOError(str(j.get('error'))[:200])   # a service error is not 0 lbs (PIPE-19)
            res = j['results']
            v = res[0]['attributes'].get('Pixel Value') if res else None
            try: return float(v)
            except (TypeError, ValueError): return 0.0
        except Exception:
            time.sleep(2 * (attempt + 1))
    raise IOError('identify failed')


def cell_points(r, c):
    x0, y0 = GT[0] + c * GT[1], GT[3] + r * GT[5]          # upper-left corner of the cell
    pts = [(x0 + dx, y0 - dy) for dx in (1250, 3750) for dy in (1250, 3750)]
    return [to_ll.transform(x, y) for x, y in pts]


def sample(layer, rc):
    return np.mean([identify(layer, lon, lat) for lon, lat in cell_points(*rc)])


fish = {}
for name, lid in GEAR.items():
    real = PROC_REAL + '/' + F('fishing').format(name=name)
    out = OUTD + F('fishing').format(name=name).split('/')[-1]
    if FORCE_FISHING or not os.path.exists(real):
        a = np.full((H, W), np.nan)
        for k, rc in enumerate(cells):
            a[tuple(rc)] = sample(lid, rc)
            if k % 250 == 0: log(name, k, '/', len(cells))
        write_tif(out, a)
    else:
        a = read(real)
        if VERIFY:
            random.seed(42); pick = random.sample(range(len(cells)), SPOT_CELLS)
            dif = [abs(sample(lid, cells[i]) - a[tuple(cells[i])]) for i in pick]
            log(f'{name}: spot check {SPOT_CELLS} cells vs live service: max |diff| {max(dif):.4f} lbs, '
                f'{sum(d > 0.01 for d in dif)} cells differ')
        write_tif(out, a)
    fish[name] = np.where(aa, np.nan_to_num(a), np.nan)


def scale01(x):
    v = np.log1p(np.where(aa, x, np.nan)); p99 = np.nanpercentile(v[aa], 99)
    return np.clip(v / p99, 0, 1), p99


ais = np.nan_to_num(read(IN + '/' + F('ais_5km')))
D_v, p_v = scale01(ais)
gear = [scale01(fish[n]) for n in GEAR]
D_g = np.mean([g[0] for g in gear], axis=0)
# wind lease coverage: rasterize BOEM lease outlines (raw GeoJSON, WGS84) to cell fractions
src = ogr.Open(RAW + '/' + F('wind')); lyr = src.GetLayer(0)
m10 = mem_grid(10); gdal.RasterizeLayer(m10, [1], lyr, burn_values=[1]); src = None
D_w = np.where(aa, m10.ReadAsArray().astype(np.float64).reshape(H, 10, W, 10).mean(axis=(1, 3)), np.nan)
log(f'99th percentiles (log1p): vessel {p_v:.4f}; gear', ', '.join(f'{n} {g[1]:.4f}' for n, g in zip(GEAR, gear)))
for nm, arr in (('vessel_traffic', D_v), ('fixed_gear', D_g), ('wind_lease', D_w)):
    write_tif(f'{OUTD}stressor_{nm}_0to1.tif', arr)

WTS = {'vessel': 1.0, 'gear': 1.0, 'wind': 0.3}
K = CELL_KM2 / 100.0
Ds = {'vessel': D_v, 'gear': D_g, 'wind': D_w}


def index(m, w):
    E = np.where(aa, np.nan_to_num(duke('density', m=m)) * K, np.nan)
    return E * sum(w[k] * Ds[k] for k in w), E


rows, ann = [], np.zeros((H, W))
for m in range(1, 13):
    I, E = index(m, WTS); ann += np.nan_to_num(I)
    write_tif(f'{OUTD}cumulative_index_month{m:02d}.tif', I)
    tot = np.nansum(I); parts = {k: np.nansum(E * WTS[k] * Ds[k]) for k in WTS}
    rows.append([m, round(tot, 1), round(100 * parts['vessel'] / tot, 1), round(100 * parts['gear'] / tot, 1), round(100 * parts['wind'] / tot, 1)])
full = np.where(aa, ann, np.nan)
write_tif(f'{OUTD}cumulative_index_annual.tif', full)
write_csv(f'{OUTD}cumulative_index_monthly.csv', ['month', 'index_total_action_area', 'pct_vessel', 'pct_fixed_gear', 'pct_wind'], rows)


def annual(w):
    return np.where(aa, sum(np.nan_to_num(index(m, w)[0]) for m in range(1, 13)), np.nan)


f = full[aa]; top = f >= np.percentile(f, 90)
sens = []
for name, w in (('drop vessel', {'gear': 1, 'wind': 0.3}), ('drop fixed gear', {'vessel': 1, 'wind': 0.3}),
                ('drop wind', {'vessel': 1, 'gear': 1}), ('equal weights (wind=1)', {'vessel': 1, 'gear': 1, 'wind': 1})):
    g = annual(w)[aa]; tg = g >= np.percentile(g, 90)
    sens.append([name, round(sst.spearmanr(f, g)[0], 3), round(100 * (top & tg).sum() / top.sum(), 1), round(100 * (g.sum() - f.sum()) / f.sum(), 1)])
write_csv(f'{OUTD}cumulative_index_sensitivity.csv', ['scenario', 'spearman_rho_vs_full', 'pct_top10pct_cells_retained', 'pct_change_total'], sens)
log('April index total', rows[3][1], '| sensitivity rho', [s[1] for s in sens])
