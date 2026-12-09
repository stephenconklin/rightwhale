"""Web Mercator display copies of COGs (cloud-native follow-up F): the build and the checks of pipeline step s31b, in a module so
that s31b can run them in worker processes (the per-tile warps hold Python's GIL, so threads gain little). Only GDAL and numpy:
no rw_common, no database. See s31b_display_cogs.py for what the copies are and why they are made this way."""
import os, math, time, uuid
import numpy as np
from osgeo import gdal, ogr, osr
gdal.UseExceptions(); ogr.UseExceptions()
ZOOM = 7                                  # base zoom of the copies (prototype 2026-12-08: zoom 6 left zoom-7 tiles 91% identical)
WORLD = 2 * 20037508.342789244            # Web Mercator world width (m)
WM = osr.SpatialReference(); WM.ImportFromEPSG(3857); WM.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)


def outline(ds):
    """The original's outline in Web Mercator (every edge pixel corner, in ring order) and its bounds snapped outward to the
    zoom-ZOOM tile grid."""
    sr = ds.GetSpatialRef(); sr.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    gt, w, h = ds.GetGeoTransform(), ds.RasterXSize, ds.RasterYSize
    i, j = np.arange(w + 1), np.arange(h + 1)
    e = np.r_[np.c_[i, 0 * i], np.c_[0 * j[1:] + w, j[1:]], np.c_[i[::-1][1:], 0 * i[1:] + h], np.c_[0 * j[::-1][1:], j[::-1][1:]]].astype(float)
    P = np.array(osr.CoordinateTransformation(sr, WM).TransformPoints(
        np.c_[gt[0] + e[:, 0] * gt[1] + e[:, 1] * gt[2], gt[3] + e[:, 0] * gt[4] + e[:, 1] * gt[5]]))[:, :2]
    ring = ogr.Geometry(ogr.wkbLinearRing)
    for x, y in P: ring.AddPoint_2D(float(x), float(y))
    ring.CloseRings(); poly = ogr.Geometry(ogr.wkbPolygon); poly.AddGeometry(ring)
    T = WORLD / 2 ** ZOOM
    snap = lambda v, f: f((v + WORLD / 2) / T) * T - WORLD / 2
    return poly, (snap(P[:, 0].min(), math.floor), snap(P[:, 1].min(), math.floor), snap(P[:, 0].max(), math.ceil), snap(P[:, 1].max(), math.ceil))


def build(src, dst):
    """Write the display copy of the COG src to dst; returns seconds taken. Every level (zoom ZOOM and the overviews below it) is
    filled tile by tile: each map tile of that zoom is warped from the original on its own bounds, 256 x 256, nearest, exactly
    as TiTiler warped the original for that tile (including GDAL's choice of the original's overview for it, which depends on
    the tile's latitude), and the part inside the copy is written."""
    t0 = time.time()
    rel = os.path.basename(src)
    d = gdal.Open(src); nb = d.RasterCount; dt = d.GetRasterBand(1).DataType
    poly, ext = outline(d); r = WORLD / 256 / 2 ** ZOOM
    near = poly.Buffer(12 * abs(d.GetGeoTransform()[1]))   # a margin of 12 original pixels: a tile that misses this gets no data
    w, h = round((ext[2] - ext[0]) / r), round((ext[3] - ext[1]) / r)
    nlev = 0
    while max(w, h) >> nlev > 256: nlev += 1                   # overviews down to one tile, as the COG driver does
    pixel = nb > 1 and (d.GetMetadataItem('INTERLEAVE', 'IMAGE_STRUCTURE') or 'PIXEL') == 'PIXEL'
    tmp = f'/vsimem/s31b_{uuid.uuid4().hex}.tif'
    base = gdal.GetDriverByName('GTiff').Create(tmp, w, h, nb, dt, ['TILED=YES', 'BLOCKXSIZE=256', 'BLOCKYSIZE=256', 'INTERLEAVE=' + ('PIXEL' if pixel else 'BAND')])
    base.SetGeoTransform((ext[0], r, 0, ext[3], 0, -r)); base.SetSpatialRef(WM)
    for b in range(1, nb + 1):
        ob, cb = d.GetRasterBand(b), base.GetRasterBand(b)
        cb.SetDescription(ob.GetDescription())
        if ob.GetNoDataValue() is not None: cb.SetNoDataValue(ob.GetNoDataValue())
    if nlev: base.BuildOverviews('NEAREST', [2 ** k for k in range(1, nlev + 1)])     # the structure; every pixel is written below
    nd = d.GetRasterBand(1).GetNoDataValue()
    tile = gdal.GetDriverByName('MEM').Create('', 256, 256, nb, dt); tile.SetSpatialRef(WM)     # one tile, reused for every warp
    for b in range(1, nb + 1):
        if nd is not None: tile.GetRasterBand(b).SetNoDataValue(nd)
    for k in range(nlev + 1):
        z = ZOOM - k; T = WORLD / 2 ** z; rk = T / 256; lw, lh = w >> k, h >> k
        bands = [base.GetRasterBand(b) if k == 0 else base.GetRasterBand(b).GetOverview(k - 1) for b in range(1, nb + 1)]
        if (bands[0].XSize, bands[0].YSize) != (lw, lh): raise RuntimeError(f'{rel}: level {k} is {bands[0].XSize}x{bands[0].YSize}, expected {lw}x{lh}')
        for band in bands: band.Fill(nd if nd is not None else 0)            # tiles away from the original stay empty
        for ty in range(math.floor((WORLD / 2 - ext[3]) / T + 1e-9), math.ceil((WORLD / 2 - ext[1]) / T - 1e-9)):
            for tx in range(math.floor((ext[0] + WORLD / 2) / T + 1e-9), math.ceil((ext[2] + WORLD / 2) / T - 1e-9)):
                tb = (tx * T - WORLD / 2, WORLD / 2 - (ty + 1) * T, (tx + 1) * T - WORLD / 2, WORLD / 2 - ty * T)
                ox, oy = round((tb[0] - ext[0]) / rk), round((ext[3] - tb[3]) / rk)       # tile's top-left in the level (may be < 0)
                x0, y0, x1, y1 = max(ox, 0), max(oy, 0), min(ox + 256, lw), min(oy + 256, lh)
                if x1 <= x0 or y1 <= y0: continue
                box = ogr.CreateGeometryFromWkt(f'POLYGON(({tb[0]} {tb[1]},{tb[2]} {tb[1]},{tb[2]} {tb[3]},{tb[0]} {tb[3]},{tb[0]} {tb[1]}))')
                if not box.Intersects(near): continue
                tile.SetGeoTransform((tb[0], rk, 0, tb[3], 0, -rk))
                for b in range(1, nb + 1): tile.GetRasterBand(b).Fill(nd if nd is not None else 0)   # GDAL skips INIT_DEST when no source pixel falls in the tile
                gdal.Warp(tile, d, resampleAlg='near', multithread=False)
                for b in range(nb):
                    bands[b].WriteArray(tile.GetRasterBand(b + 1).ReadAsArray(x0 - ox, y0 - oy, x1 - x0, y1 - y0), x0, y0)
        bands = None
    tile = None
    base.FlushCache()
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    pred = '3' if dt in (gdal.GDT_Float32, gdal.GDT_Float64) else '2'
    # the source is already on the tiling scheme's grid: the COG driver keeps its overviews and records the scheme
    gdal.Translate(dst, base, format='COG', creationOptions=[
        'TILING_SCHEME=GoogleMapsCompatible', f'ZOOM_LEVEL={ZOOM}', 'WARP_RESAMPLING=NEAREST', 'ADD_ALPHA=NO',
        'OVERVIEWS=FORCE_USE_EXISTING', 'COMPRESS=DEFLATE', f'PREDICTOR={pred}', 'BIGTIFF=IF_SAFER'])
    base = d = None; gdal.Unlink(tmp)
    return time.time() - t0


def check(src, dst, grid):
    """Problems of the copy dst against its original src (empty list: ok) and a short note. grid: (columns, rows) of the 5 km
    grid, whose files are checked at every cell centre; any other file at every 7th pixel centre."""
    o, c = gdal.Open(src), gdal.Open(dst); bad = []
    if c.GetMetadataItem('LAYOUT', 'IMAGE_STRUCTURE') != 'COG': bad.append('not a COG')
    if c.GetSpatialRef().GetAuthorityCode(None) != '3857': bad.append('not EPSG:3857')
    ts = c.GetMetadata('TILING_SCHEME')
    if ts.get('NAME') != 'GoogleMapsCompatible' or ts.get('ZOOM_LEVEL') != str(ZOOM): bad.append(f'tiling scheme {ts}')
    if c.RasterCount != o.RasterCount: bad.append(f'{c.RasterCount} bands, original {o.RasterCount}')
    for b in range(1, min(c.RasterCount, o.RasterCount) + 1):
        ob, cb = o.GetRasterBand(b), c.GetRasterBand(b)
        if (cb.GetDescription(), cb.GetNoDataValue(), cb.DataType) != (ob.GetDescription(), ob.GetNoDataValue(), ob.DataType):
            bad.append(f'band {b}: description/nodata/type {(cb.GetDescription(), cb.GetNoDataValue(), cb.DataType)} vs {(ob.GetDescription(), ob.GetNoDataValue(), ob.DataType)}')
    if c.GetRasterBand(1).GetOverviewCount() < 1: bad.append('no overviews')
    # values at pixel centres of the original (every cell on the 5 km grid; every 7th row and column of the hillshade)
    step = 1 if (o.RasterXSize, o.RasterYSize) == tuple(grid) else 7
    gt, ct = o.GetGeoTransform(), c.GetGeoTransform()
    sr = o.GetSpatialRef(); sr.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    jj, ii = np.mgrid[0:o.RasterYSize:step, 0:o.RasterXSize:step]
    P = np.array(osr.CoordinateTransformation(sr, WM).TransformPoints(
        np.c_[(gt[0] + (ii + 0.5) * gt[1]).ravel(), (gt[3] + (jj + 0.5) * gt[5]).ravel()]))
    px = np.floor((P[:, 0] - ct[0]) / ct[1]).astype(int); py = np.floor((P[:, 1] - ct[3]) / ct[5]).astype(int)
    inside = (px >= 0) & (px < c.RasterXSize) & (py >= 0) & (py < c.RasterYSize)
    n = diff = 0; dsum = 0.0
    for b in range(1, o.RasterCount + 1):
        ob = o.GetRasterBand(b); a = ob.ReadAsArray()[::step, ::step].ravel(); nd = ob.GetNoDataValue()
        has = (a != nd) if nd is not None else np.ones(a.shape, bool)
        if a.dtype.kind == 'f': has &= ~np.isnan(a)
        if (has & ~inside).any(): bad.append(f'band {b}: {int((has & ~inside).sum())} pixels with data outside the copy')
        sel = has & inside; got = c.GetRasterBand(b).ReadAsArray()[py[sel], px[sel]]
        n += int(sel.sum()); diff += int((got != a[sel]).sum()); dsum += float(np.abs(got.astype(float) - a[sel].astype(float)).sum())
    if step == 1:
        if diff: bad.append(f'{diff} of {n} cell centres differ')
        note = f'{n} cell values (all bands) exact'
    else:   # hillshade (Byte): measured 2026-12-08: 90.5% identical, mean difference 1.2 grey levels
        share, mean = 1 - diff / max(n, 1), dsum / max(n, 1)
        if share < 0.75 or mean > 3: bad.append(f'{share * 100:.1f}% of {n} sampled pixels identical, mean difference {mean:.2f}')
        note = f'{n} sampled pixels: {share * 100:.1f}% identical, mean difference {mean:.2f} grey levels'
    return bad, note
