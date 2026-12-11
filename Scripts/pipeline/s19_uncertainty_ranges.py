"""Step 19. Uncertainty bounds for monthly whales and risk (Duke SE and percentiles).
(moved from Scripts/uncertainty_ranges.py on 2026-12-05; reads data versions from rw_config.py and honours RW_VERIFY)
Uncertainty ranges for monthly expected whales and relative strike risk (Duke NARW v12.2, 2010-2019 era). Run in QGIS.
Duke supplies per-cell SE and per-cell 5th/95th percentiles. Per-cell errors are spatially correlated (shared model
parameters and covariates), so the regional interval lies between two bounds:
  independent cells:   SE_total = sqrt(sum SE_i^2)        (narrowest plausible)
  fully correlated:    SE_total = sum SE_i; 90% range = sum of per-cell 5th and 95th percentiles (widest plausible)
Risk uses the same fixed traffic weights as risk_index (density/100*25 x mean 2025 AIS transits), so its uncertainty
here is the density part only; traffic, speed and encounter-model uncertainty are not included."""
import csv, numpy as np
from osgeo import gdal, ogr
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())   # PROJ, RAW, PROC (output), IN (inputs), GPKG (output), GPKG_IN, CETMAP, data versions (rw_config)
D = DUKE.replace('{era}', '2010-2019').replace('{eraf}', '2010_2019').replace('{stat}', '{k}')
OUT = PROC + '/uncertainty/'
import os; os.makedirs(OUT, exist_ok=True)
def rd(p):
    a = gdal.Open(p).ReadAsArray().astype(np.float64); a[(a < -1e30) | ~np.isfinite(a)] = np.nan; return a
ref = gdal.Open(D.format(k='density', m=1)); gt = ref.GetGeoTransform(); W, H = ref.RasterXSize, ref.RasterYSize
ais = rd(IN + '/' + F('ais_5km')); ais = np.nan_to_num(ais)
assert ais.shape == (H, W), ais.shape
SUB = 10
mem = gdal.GetDriverByName('MEM').Create('', W * SUB, H * SUB, 1, gdal.GDT_Byte)
mem.SetGeoTransform((gt[0], gt[1] / SUB, 0, gt[3], 0, gt[5] / SUB)); mem.SetProjection(ref.GetProjection())
src = ogr.Open(GPKG_IN); gdal.RasterizeLayer(mem, [1], src.GetLayerByName('action_area'), burn_values=[1])
aa = mem.ReadAsArray().astype(np.float64).reshape(H, SUB, W, SUB).mean(axis=(1, 3))
K = 25 / 100.0   # animals per cell = density (per 100 km2) x 25 km2 / 100
rows = []
for m in range(1, 13):
    d, se, lo, hi = (np.nan_to_num(rd(D.format(k=k, m=m))) for k in ('density', 'standard_error', '5_percent', '95_percent'))
    for region, wgt in (('model domain', np.ones_like(d)), ('action area', aa)):
        n = (d * K * wgt).sum(); s_ind = np.sqrt(((se * K * wgt) ** 2).sum()); s_cor = (se * K * wgt).sum()
        r = (d * K * ais * wgt).sum(); r_lo = (lo * K * ais * wgt).sum(); r_hi = (hi * K * ais * wgt).sum()
        rows.append([m, region, round(n, 1), round(100 * s_ind / n, 1) if n else '', round(100 * s_cor / n, 1) if n else '',
                     round((lo * K * wgt).sum(), 1), round((hi * K * wgt).sum(), 1), round(r, 1), round(r_lo, 1), round(r_hi, 1)])
with open(OUT + 'monthly_abundance_and_risk_uncertainty_2010_2019.csv', 'w', newline='') as fh:
    w = csv.writer(fh)
    w.writerow(['month', 'region', 'expected_whales', 'cv_pct_if_cells_independent', 'cv_pct_if_cells_fully_correlated',
                'whales_sum_cell_p05', 'whales_sum_cell_p95', 'risk_index', 'risk_sum_cell_p05', 'risk_sum_cell_p95'])
    w.writerows(rows)
for x in rows: print(x)
