"""Step 31. Cloud-Optimized GeoTIFFs of every processed raster, for the dashboard's raster tiles (TiTiler) and for sharing.
Data/processed/<path>.tif -> Data/cogs/<vintage>/<path>.tif   (DEFLATE, 512 px tiles, internal overviews; projection unchanged)
Overview resampling: NEAREST for p-values, masks, fractions and class-like layers; AVERAGE otherwise.
Each COG is checked (opens as a valid COG layout, same size, values identical to the source) and registered in
PostGIS catalog.files (kind 'cog'). Existing COGs for the same vintage are rebuilt only if the source is newer, or FORCE.
A last pass registers every COG of the vintage folder, rebuilt or not, with its size, sha256 and WGS 84 footprint
(the STAC catalog, step s36, reads them; until 2026-12-08 COG rows had no checksum or footprint and the source image
was not registered).
Verification mode (RW_VERIFY=1): writes nothing; checks the existing COGs against their sources and that catalog.files
lists every COG with its current size and sha256 (read-only session; results to the CSV only)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import numpy as np, psycopg2, csv
os.environ.setdefault('PGSERVICEFILE', PROJ + '/infra/pg_service.conf')
FORCE = globals().get('FORCE', False)
VINTAGE = f'ais{AIS_YEAR}_duke{DUKE_VERSION}_glorys{GLORYS_EXT_END}_obis{OBIS_PULL}'
SRC = PROC_REAL; DST = PROJ + f'/Data/cogs/{VINTAGE}/'
NEAREST = ('pvalue', 'fraction', 'mask', 'share', 'p_lt')
# Duke model months as COGs (raw ERDAS .img): (file stat name, raw stat name, era, era tag). density and CV for both eras (the
# map); standard error and the 5th/95th percentiles for 2010-2019, which the area engine reads (cloud-native workstream R:
# every grid layer behind an area result is downloadable; added 2026-12-08)
DUKE_COGS = ([(st, st, e, t) for st in ('density', 'cv') for e, t in (('2010-2019', '2010_2019'), ('2003-2009', '2003_2009'))]
             + [(st, raw, '2010-2019', '2010_2019') for st, raw in (('se', 'standard_error'), ('p05', '5_percent'), ('p95', '95_percent'))])
res = []
if VERIFY:
    # verification mode (PIPE-02): check the existing COGs read-only; no files written, no database rows.
    # A COG must exist, be newer than its source, have the COG layout, the same size, and (up to 25 M pixels a band) the same values.
    done = bad = 0
    def _vchk(name, ok, detail):
        global done, bad
        done += ok; bad += (not ok)
        res.append([time.strftime('%Y-%m-%d %H:%M'), 's31', 'cog:' + name, 'PASS' if ok else 'FAIL', 'verify (read-only): ' + detail])
    for root, _, fs in os.walk(SRC):
        for f in sorted(fs):
            if not f.endswith('.tif'): continue
            src = os.path.join(root, f); rel = os.path.relpath(src, SRC); dst = DST + rel
            if not os.path.exists(dst): _vchk(rel, False, 'COG missing'); continue
            d = gdal.Open(src); o = gdal.Open(dst)
            layout = o.GetMetadataItem('LAYOUT', 'IMAGE_STRUCTURE'); fresh = os.path.getmtime(dst) >= os.path.getmtime(src)
            same = (o.RasterXSize, o.RasterYSize, o.RasterCount) == (d.RasterXSize, d.RasterYSize, d.RasterCount)
            compared = same and d.RasterXSize * d.RasterYSize <= 25e6
            if compared:
                for b in range(1, d.RasterCount + 1):
                    a1 = d.GetRasterBand(b).ReadAsArray(); a2 = o.GetRasterBand(b).ReadAsArray()
                    same &= bool(np.array_equal(a1, a2, equal_nan=True) if a1.dtype.kind == 'f' else np.array_equal(a1, a2))
            _vchk(rel, layout == 'COG' and fresh and same, f'layout={layout}; newer than source={fresh}; identical={same if compared else "size only"}')
            d = o = None
    for stat, raw, era, tag in DUKE_COGS:
        for m in range(1, 13):
            rel = f'duke/duke_{stat}_{tag}_month{m:02d}.tif'; dst = DST + rel
            if not os.path.exists(dst): _vchk(rel, False, 'COG missing'); continue
            a = duke(raw, era, m); a = np.where(np.isfinite(a), a, -9999).astype(np.float32)
            o = gdal.Open(dst); _vchk(rel, o.GetMetadataItem('LAYOUT', 'IMAGE_STRUCTURE') == 'COG' and np.array_equal(o.ReadAsArray(), a), 'from raw Duke .img'); o = None
    rel = 'images/dfo_csas_2025_059_fig33.tif'; dst = DST + rel
    o = gdal.Open(dst) if os.path.exists(dst) else None
    _vchk(rel, bool(o) and o.GetMetadataItem('LAYOUT', 'IMAGE_STRUCTURE') == 'COG' and o.GetSpatialRef() is not None, 'georeferenced source image'); o = None
    skipped = 0
    # catalog.files: one row per COG on disk, with its current size and sha256 and a footprint (read-only session)
    con = psycopg2.connect(service='rightwhale'); con.set_session(readonly=True); cur = con.cursor()
    cur.execute("SELECT path, bytes, sha256, footprint IS NOT NULL FROM catalog.files WHERE kind='cog' AND vintage=%s", (VINTAGE,))
    rows = {p: (b, h, f) for p, b, h, f in cur.fetchall()}; con.close()
    disk = sorted(os.path.relpath(os.path.join(r, f), PROJ) for r, _, fs in os.walk(DST) for f in fs if f.endswith('.tif'))
    stale = [p for p in disk if p not in rows or rows[p][0] != os.path.getsize(PROJ + '/' + p) or not rows[p][2] or not rows[p][1]
             or rows[p][1] != sha256_file(PROJ + '/' + p)]
    res.append([time.strftime('%Y-%m-%d %H:%M'), 's31', 'catalog.files: every COG with size, sha256, footprint',
                'PASS' if not stale and len(rows) == len(disk) else 'FAIL',
                f'{len(disk)} COGs on disk, {len(rows)} rows; missing or out of date: {len(stale)} {stale[:3]} (verify, read-only)'])
else:
    con = psycopg2.connect(service='rightwhale'); cur = con.cursor()
    cur.execute("SELECT max(run_id) FROM catalog.runs WHERE kind='load' AND vintage=%s", (VINTAGE,)); RUN = cur.fetchone()[0]
    done = bad = skipped = 0
    for root, _, fs in os.walk(SRC):
        for f in sorted(fs):
            if not f.endswith('.tif'): continue
            src = os.path.join(root, f); rel = os.path.relpath(src, SRC); dst = DST + rel
            if os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(src) and not FORCE:
                skipped += 1; continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            rs = 'NEAREST' if any(k in f.lower() for k in NEAREST) else 'AVERAGE'
            d = gdal.Open(src); dt = d.GetRasterBand(1).DataType
            pred = '3' if dt in (gdal.GDT_Float32, gdal.GDT_Float64) else '2'
            gdal.Translate(dst, d, format='COG', creationOptions=['COMPRESS=DEFLATE', f'PREDICTOR={pred}', 'BLOCKSIZE=512',
                           'OVERVIEWS=AUTO', f'RESAMPLING={rs}', 'BIGTIFF=IF_SAFER', 'NUM_THREADS=ALL_CPUS'])
            o = gdal.Open(dst)
            layout = o.GetMetadataItem('LAYOUT', 'IMAGE_STRUCTURE')
            same = (o.RasterXSize, o.RasterYSize, o.RasterCount) == (d.RasterXSize, d.RasterYSize, d.RasterCount)
            if same:   # compare values (bands one by one; NaN-safe)
                for b in range(1, d.RasterCount + 1):
                    a1 = d.GetRasterBand(b).ReadAsArray(); a2 = o.GetRasterBand(b).ReadAsArray()
                    same &= bool(np.array_equal(a1, a2, equal_nan=True) if a1.dtype.kind == 'f' else np.array_equal(a1, a2))
            ok = layout == 'COG' and same
            done += ok; bad += (not ok)
            res.append([time.strftime('%Y-%m-%d %H:%M'), 's31', 'cog:' + rel, 'PASS' if ok else 'FAIL', f'layout={layout}; identical={same}; overview resampling {rs}'])
            cur.execute("DELETE FROM catalog.files WHERE path=%s AND vintage=%s", (os.path.relpath(dst, PROJ), VINTAGE))
            cur.execute("INSERT INTO catalog.files (run_id, path, kind, theme, vintage, crs, bands, bytes, loaded_as) "
                        "VALUES (%s,%s,'cog',%s,%s,%s,%s,%s,%s)",
                        (RUN, os.path.relpath(dst, PROJ), rel.split('/')[0] if '/' in rel else 'root', VINTAGE,
                         d.GetSpatialRef().GetName() if d.GetSpatialRef() else None, d.RasterCount, os.path.getsize(dst), 'Data/processed/' + rel))
            con.commit(); d = o = None
    # Duke model months (raw ERDAS .img; DUKE_COGS) as COGs: NoData (< -1e30) -> -9999
    for stat, raw, era, tag in DUKE_COGS:
        for m in range(1, 13):
            dst = DST + f'duke/duke_{stat}_{tag}_month{m:02d}.tif'
            if os.path.exists(dst) and not FORCE: skipped += 1; continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            a = duke(raw, era, m); a = np.where(np.isfinite(a), a, -9999).astype(np.float32)
            mem = gdal.GetDriverByName('MEM').Create('', W, H, 1, gdal.GDT_Float32); mem.SetGeoTransform(GT); mem.SetProjection(GRID_WKT)
            mem.GetRasterBand(1).SetNoDataValue(-9999); mem.GetRasterBand(1).WriteArray(a)
            gdal.Translate(dst, mem, format='COG', creationOptions=['COMPRESS=DEFLATE', 'PREDICTOR=3', 'BLOCKSIZE=512', 'OVERVIEWS=AUTO', 'RESAMPLING=AVERAGE'])
            o = gdal.Open(dst); ok = o.GetMetadataItem('LAYOUT', 'IMAGE_STRUCTURE') == 'COG' and np.array_equal(o.ReadAsArray(), a); o = None
            done += ok; bad += (not ok)
            res.append([time.strftime('%Y-%m-%d %H:%M'), 's31', f'cog:duke/duke_{stat}_{tag}_month{m:02d}.tif', 'PASS' if ok else 'FAIL', 'from raw Duke .img'])
            cur.execute("DELETE FROM catalog.files WHERE path=%s AND vintage=%s", (os.path.relpath(dst, PROJ), VINTAGE))
            cur.execute("INSERT INTO catalog.files (run_id, path, kind, theme, vintage, bands, bytes, loaded_as) VALUES (%s,%s,'cog','duke',%s,1,%s,%s)",
                        (RUN, os.path.relpath(dst, PROJ), VINTAGE, os.path.getsize(dst), DUKE.format(era=era, eraf=tag, stat=raw, m=m)))
            con.commit()
    # georeferenced source images (RGB, shown as image overlays): DFO CSAS 2025/059 Fig. 33 (world file + .aux.xml, EPSG:4326)
    for src_img, name in ((RAW + '/dfo_reports/fig33/CSAS_2025_059_fig33.jpg', 'dfo_csas_2025_059_fig33'),):
        dst = DST + f'images/{name}.tif'
        if os.path.exists(dst) and not FORCE and os.path.getmtime(dst) >= os.path.getmtime(src_img) and gdal.Open(dst).GetSpatialRef(): skipped += 1; continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        gdal.Translate(dst, src_img, format='COG', outputSRS='EPSG:4326',   # world file only; the QGIS project assigns EPSG:4326
                       creationOptions=['COMPRESS=JPEG', 'QUALITY=90', 'BLOCKSIZE=512', 'OVERVIEWS=AUTO'])
        o = gdal.Open(dst); ok = o.GetMetadataItem('LAYOUT', 'IMAGE_STRUCTURE') == 'COG' and o.GetSpatialRef() is not None; o = None
        done += ok; bad += (not ok)
        res.append([time.strftime('%Y-%m-%d %H:%M'), 's31', f'cog:images/{name}.tif', 'PASS' if ok else 'FAIL', 'georeferenced source image'])
    # every COG of the vintage folder (rebuilt or up to date) registered with its size, sha256 and WGS 84 footprint
    SRC_IMG = {'images/dfo_csas_2025_059_fig33.tif': os.path.relpath(RAW + '/dfo_reports/fig33/CSAS_2025_059_fig33.jpg', PROJ)}
    n_upd = n_new = 0
    for root, _, fs in os.walk(DST):
        for f in sorted(fs):
            if not f.endswith('.tif'): continue
            p = os.path.join(root, f); rel = os.path.relpath(p, DST); path = os.path.relpath(p, PROJ)
            o = gdal.Open(p); fp = 'SRID=4326;' + raster_footprint(o).ExportToWkt()
            crs = o.GetSpatialRef().GetName() if o.GetSpatialRef() else None; nb = o.RasterCount; o = None
            vals = (os.path.getsize(p), sha256_file(p), fp, crs, nb)
            cur.execute("UPDATE catalog.files SET bytes=%s, sha256=%s, footprint=ST_GeomFromEWKT(%s), crs=%s, bands=%s "
                        "WHERE kind='cog' AND path=%s AND vintage=%s", vals + (path, VINTAGE))
            if cur.rowcount: n_upd += 1; continue
            cur.execute("INSERT INTO catalog.files (run_id, path, kind, theme, vintage, bytes, sha256, footprint, crs, bands, loaded_as) "
                        "VALUES (%s,%s,'cog',%s,%s,%s,%s,ST_GeomFromEWKT(%s),%s,%s,%s)",
                        (RUN, path, rel.split('/')[0] if '/' in rel else 'root', VINTAGE) + vals + (SRC_IMG.get(rel, 'Data/processed/' + rel),))
            n_new += 1
    con.commit()
    cur.execute("SELECT count(*), count(sha256), count(footprint) FROM catalog.files WHERE kind='cog' AND vintage=%s", (VINTAGE,)); nr, nh, nf = cur.fetchone()
    n_disk = sum(f.endswith('.tif') for _, _, fs in os.walk(DST) for f in fs)
    res.append([time.strftime('%Y-%m-%d %H:%M'), 's31', 'catalog.files: every COG with size, sha256, footprint',
                'PASS' if nr == nh == nf == n_disk else 'FAIL', f'{n_disk} COGs on disk; {nr} rows ({n_upd} updated, {n_new} added), {nh} with sha256, {nf} with footprint'])
with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh: csv.writer(fh).writerows(res)
for r in res:
    if r[3] != 'PASS': print('FAIL', r[2], r[4])
log(f'COGs: {done} ' + ('checked (verify, read-only)' if VERIFY else 'written and checked') + f', {bad} failed, {skipped} up to date ->', DST)
if not VERIFY: con.close()
