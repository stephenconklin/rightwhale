"""Step 17. Monthly vessel speed from AIS tracks. STANDALONE: run in the background with QGIS Python (see docstring below); not part of run_all.
(moved from Scripts/ais_speed_monthly.py on 2026-12-05; reads data versions from rw_config.py and honours RW_VERIFY)
Monthly vessel speed on the Duke 5 km grid from MarineCadastre AIS vessel tracks (GeoParquet, 2025).
Run with QGIS's bundled Python:  /Applications/QGIS-final-4_4_0.app/Contents/MacOS/python3.12 s17_ais_speed_monthly.py [YEAR] [months...]
For each track segment: speed (kn) = segment length / duration; segments < 1 kn or > 35 kn are dropped.
Lethality weight: Vanderlaan & Taggart (2007) logistic, P = 1 / (1 + exp(-(-4.89 + 0.41 * v)))  (P = 0.21 at 8.6 kn, 0.5 at 11.8 kn, 0.79 at 15 kn).
A segment is counted once in every 5 km cell it passes through (segments densified to 500 m).
Outputs per month (Data/processed/ais_speed/; RW_VERIFY=1: Data/_verify/processed/ais_speed/): seg_all, plethal_all, seg_ge65ft,
plethal_ge65ft, seg_ge65ft_over10kn, sum_speed_ge65ft (GeoTIFF bands).
seg_ge65ft_over10kn counts segments faster than 10.5 kn: the 10-kn rule plus a 0.5-kn margin, because a segment's speed is an
average over its length (decided 2026-12-06, code review PIPE-09; the band name keeps "10kn" so layer names stay stable)."""
import sys, time, os
import numpy as np, shapely, pyproj, subprocess, tempfile
import pyarrow.parquet as pq
from osgeo import gdal, osr
PROJ = os.environ.get('RW_PROJ') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = PROJ + ('/Data/_verify/processed/ais_speed/' if os.environ.get('RW_VERIFY') == '1' else '/Data/processed/ais_speed/'); os.makedirs(OUT, exist_ok=True)
REF = PROJ + '/Data/processed/risk/risk_index_month01.tif'
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rw_config.py')).read())   # AIS_YEAR
YEAR = int(sys.argv[1]) if len(sys.argv) > 1 else AIS_YEAR
MONTHS = [int(m) for m in sys.argv[2:]] or list(range(1, 13))
URL = 'https://ocmgeodatastor1.blob.core.windows.net/marinecadastre/aistrack/ais-track-{y}-{m:02d}.parquet'
CET = '+proj=aea +lat_0=34 +lon_0=-78 +lat_1=27.3333333333333 +lat_2=40.6666666666667 +datum=WGS84 +units=m +no_defs'
ref = gdal.Open(REF); gt = ref.GetGeoTransform(); W, H = ref.RasterXSize, ref.RasterYSize
x0, y0, cs = gt[0], gt[3], gt[1]
tr = pyproj.Transformer.from_crs('EPSG:4326', CET, always_xy=True)
LOG = open(OUT + 'log.txt', 'a')
def log(*a):
    s = time.strftime('%H:%M:%S ') + ' '.join(map(str, a)); print(s, flush=True); LOG.write(s + '\n'); LOG.flush()
def plethal(v): return 1.0 / (1.0 + np.exp(-(-4.89 + 0.41 * v)))

OVER_KN = 10.5    # threshold for seg_ge65ft_over10kn (see the docstring)
for m in MONTHS:
    TMP = os.path.join(tempfile.gettempdir(), f'rw_ais_track_{YEAR}_{m:02d}_{os.getpid()}.parquet')   # one file per run and month (PIPE-09)
    t0 = time.time(); url = URL.format(y=YEAR, m=m)
    acc = {k: np.zeros(W * H, np.float64) for k in ['seg_all', 'plethal_all', 'seg_ge65ft', 'plethal_ge65ft', 'seg_ge65ft_over10kn', 'sum_speed_ge65ft']}
    # temporary local copy (deleted after processing); downloaded with curl because the
    # standalone interpreter cannot load DuckDB's signed network extension on macOS
    rc = subprocess.run(['curl', '-sS', '-f', '-L', '--retry', '5', '--max-time', '3600', '-o', TMP, url]).returncode   # -f: an HTTP error is a failure (PIPE-05)
    if rc != 0: log(f'{YEAR}-{m:02d}: download failed rc={rc}'); continue
    pf = pq.ParquetFile(TMP); nseg = 0; nkeep = 0
    for batch in pf.iter_batches(batch_size=500_000, columns=['vessel_length', 'duration_minutes', 'geometry']):
        L = batch.column(0).to_numpy(zero_copy_only=False).astype(float)
        D = batch.column(1).to_numpy(zero_copy_only=False).astype(float)
        G = shapely.from_wkb(batch.column(2).to_numpy(zero_copy_only=False))
        pos = np.nan_to_num(D) > 0; L, D, G = L[pos], D[pos], G[pos]
        nseg += len(G)
        b = shapely.bounds(G)
        keep = (b[:, 2] > -82.5) & (b[:, 0] < -59.5) & (b[:, 3] > 23.5) & (b[:, 1] < 47.5) & ~shapely.is_empty(G)
        G, L, D = G[keep], L[keep], D[keep]
        if len(G) == 0: continue
        G = shapely.transform(G, lambda c: np.column_stack(tr.transform(c[:, 0], c[:, 1])))
        v = shapely.length(G) / 1852.0 / (D / 60.0)
        ok = (v >= 1) & (v <= 35)
        G, L, v = G[ok], L[ok], v[ok]; nkeep += len(G)
        G = shapely.segmentize(G, 500.0)
        xy, idx = shapely.get_coordinates(G, return_index=True)
        c = np.floor((xy[:, 0] - x0) / cs).astype(np.int64); r = np.floor((y0 - xy[:, 1]) / cs).astype(np.int64)
        inb = (c >= 0) & (c < W) & (r >= 0) & (r < H)
        cell = r[inb] * W + c[inb]; seg = idx[inb]
        key = np.unique(seg.astype(np.int64) * (W * H) + cell)
        seg_u = key // (W * H); cell_u = key % (W * H)
        p = plethal(v[seg_u]); big = L[seg_u] >= 19.8
        acc['seg_all'] += np.bincount(cell_u, minlength=W * H)
        acc['plethal_all'] += np.bincount(cell_u, weights=p, minlength=W * H)
        acc['seg_ge65ft'] += np.bincount(cell_u[big], minlength=W * H)
        acc['plethal_ge65ft'] += np.bincount(cell_u[big], weights=p[big], minlength=W * H)
        acc['seg_ge65ft_over10kn'] += np.bincount(cell_u[big & (v[seg_u] > OVER_KN)], minlength=W * H)
        acc['sum_speed_ge65ft'] += np.bincount(cell_u[big], weights=v[seg_u][big], minlength=W * H)
    drv = gdal.GetDriverByName('GTiff')
    o = drv.Create(OUT + f'ais_speed_{YEAR}_{m:02d}.tif', W, H, len(acc), gdal.GDT_Float32, ['COMPRESS=DEFLATE'])
    o.SetGeoTransform(gt); o.SetProjection(ref.GetProjection())
    for i, (k, a) in enumerate(acc.items(), 1):
        band = o.GetRasterBand(i); band.SetDescription(k); band.WriteArray(a.reshape(H, W).astype(np.float32))
    o = None; pf = None
    try: os.remove(TMP)
    except OSError: pass
    log(f'{YEAR}-{m:02d}: {nseg} segments read, {nkeep} kept in domain, {time.time() - t0:.0f} s')
log('done', YEAR, MONTHS)
