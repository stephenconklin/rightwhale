"""COGs clipped to an area for the data ZIP (cloud-native plan, workstream R; Documents/AREA_ANALYSIS.md "Data bundle").

Each COG behind an area result (area_analysis.layers_used) is cut to the area's bounding box plus one 5 km cell, in the COG's
own CRS and cells: a window of whole pixels read with rasterio and written unchanged (no resampling), with the same data
type, nodata value, band names and metadata. The file's GDAL metadata names the full COG (RW_SOURCE_COG) and the window
(RW_SOURCE_WINDOW = col_off,row_off,width,height), so anyone can check a clipped file against the published COG.

Why rasterio and not TiTiler (the plan's first choice): TiTiler's /cog/bbox returns the right cells, CRS and transform
(checked 2026-12-08), but its GeoTIFF has no nodata value and no band names, and the six-band AIS speed files need their
band names. The COGs are mounted read-only at /cogs in the API container (the same files TiTiler and Caddy serve).

Size cap: the windows' uncompressed size is summed before anything is read; above CAP_BYTES (50 MB: the ZIP is built in
memory by 3 API workers on a 12 GB server) nothing is clipped and the ZIP holds links only (DATA_LINKS.txt)."""
import math
import numpy as np
import rasterio
from rasterio.io import MemoryFile
from rasterio.warp import transform_geom
from rasterio.windows import Window

ROOT = '/cogs'                      # Data/cogs mounted read-only (docker-compose.yml)
CAP_BYTES = 50 * 2 ** 20
MARGIN_M = 5000.0                   # one 5 km cell (or 5 km of margin for finer rasters)


def _coords(g):
    c = g['coordinates']
    for poly in ([c] if g['type'] == 'Polygon' else c):
        for ring in poly:
            yield from ring


def window(ds, geom, cache=None):
    """Window of whole pixels covering the area's bounding box (in the raster's CRS) plus the margin, clipped to the raster;
    None if the area lies outside it. cache: {CRS WKT: bounds}, so the area is reprojected once per CRS, not per file."""
    key = ds.crs.to_wkt()
    if cache is None or key not in cache:
        g = transform_geom('EPSG:4326', ds.crs, geom, precision=-1)
        xs, ys = zip(*((p[0], p[1]) for p in _coords(g)))
        b = (min(xs), min(ys), max(xs), max(ys))
        if cache is not None: cache[key] = b
    else:
        b = cache[key]
    t = ds.transform
    m = MARGIN_M if not ds.crs.is_geographic else 0.05
    m = max(m, abs(t.a))                                            # at least one cell
    c0 = math.floor((b[0] - m - t.c) / t.a); c1 = math.ceil((b[2] + m - t.c) / t.a)
    r0 = math.floor((t.f - (b[3] + m)) / -t.e); r1 = math.ceil((t.f - (b[1] - m)) / -t.e)
    c0, r0 = max(c0, 0), max(r0, 0); c1, r1 = min(c1, ds.width), min(r1, ds.height)
    if c1 <= c0 or r1 <= r0: return None
    return Window(c0, r0, c1 - c0, r1 - r0)


def _write(ds, win, href):
    data = ds.read(window=win)
    prof = {'driver': 'COG', 'width': int(win.width), 'height': int(win.height), 'count': ds.count, 'dtype': ds.dtypes[0],
            'crs': ds.crs, 'transform': ds.window_transform(win), 'nodata': ds.nodata,
            'compress': 'deflate', 'predictor': 3 if data.dtype.kind == 'f' else 2, 'blocksize': 512,
            'overviews': 'auto', 'resampling': 'nearest'}
    with MemoryFile() as mf:
        with mf.open(**prof) as dst:
            dst.write(data)
            dst.update_tags(**ds.tags())
            dst.update_tags(RW_SOURCE_COG=href, RW_SOURCE_WINDOW=f'{int(win.col_off)},{int(win.row_off)},{int(win.width)},{int(win.height)}')
            for i in range(1, ds.count + 1):
                if ds.descriptions[i - 1]: dst.set_band_description(i, ds.descriptions[i - 1])
                if ds.tags(i): dst.update_tags(i, **ds.tags(i))
                if ds.units[i - 1]: dst.set_band_unit(i, ds.units[i - 1])
        return mf.read()


def clip(geom, vintage, rels, cap=CAP_BYTES):
    """{'mode': 'clipped', 'files': {rel: bytes}, 'skipped': [{'cog', 'why'}], 'estimate_bytes', 'cap_bytes'}, or mode 'links'
    (no files) when the windows' uncompressed size is over the cap. rels: COG paths under the vintage folder (trusted: they
    come from area_analysis.layers_used, never from the request)."""
    plan, skipped, est, cache = [], [], 0, {}
    for rel in rels:
        try:
            ds = rasterio.open(f'{ROOT}/{vintage}/{rel}')
        except rasterio.errors.RasterioIOError:
            skipped.append({'cog': rel, 'why': 'file not available'}); continue
        win = window(ds, geom, cache)
        if win is None:
            ds.close(); skipped.append({'cog': rel, 'why': 'outside the area'}); continue
        est += int(win.width) * int(win.height) * ds.count * np.dtype(ds.dtypes[0]).itemsize
        plan.append((rel, ds, win))
    out = {'mode': 'clipped', 'files': {}, 'skipped': skipped, 'estimate_bytes': est, 'cap_bytes': cap}
    try:
        if est > cap:
            out['mode'] = 'links'
            return out
        for rel, ds, win in plan:
            out['files'][rel] = _write(ds, win, f'/cogs/{vintage}/{rel}')
        return out
    finally:
        for _, ds, _ in plan: ds.close()
