"""Step 09. Canada's 2025 science-advice habitat for right whales, digitized from Ratelle et al. 2025 (DFO CSAS Res. Doc.
2025/059), Fig. 33 (p. 58). UNOFFICIAL: traced from a report figure, not DFO GIS data and not designated critical habitat.
Inputs (Data/raw/dfo_reports/fig33/): CSAS_2025_059_fig33.jpg (embedded image extracted at native 1,948 x 1,382 px with
pdfimages) and its world file CSAS_2025_059_fig33.jgw. The world file records the first-pass georeferencing: the map is
equirectangular and the affine was fitted to 5 longitude ticks (65-45 W) and 4 latitude ticks (60-45 N) read from tick-mark
pixel profiles (residuals <= 0.0032 deg; pixel ~0.0159 deg, ~1.3 km). Independent check (below): DFO's own critical-habitat
outlines drawn in the figure vs the official DFO polygons.
Segmentation: rows above y = 140 (title and legend) excluded; pink = important habitat (R>200, G<120, 100<B<200); green =
potential feeding habitat (G>150, R<140, 120<B<200, G-R>40); closing x2; components < 200 px dropped; polygonized; unioned.
Isobath refinement: the report bounds the areas by the 40 m isobath (coast side), the 350 m isobath (outer edge) and
Canada's EEZ; each footprint is buffered 2 km (in the range LAEA, metres) and intersected with the GEBCO 2026 15-arc-second
40-350 m band and Canada's EEZ (Marine Regions, F('eez'); this leaves out e.g. the French zone around Saint-Pierre-et-Miquelon).
Checks recorded in Data/_verify/verification_results.csv (s09): mask pixels vs the saved masks (0 = PASS) and the figure's
critical-habitat outlines vs DFO's official polygons (centroid offsets: PASS <= 5 km, CLOSE <= 10 km). Code review PIPE-24.
Outputs: rightwhale.gpkg:dfo_2025_important_habitat_digitized (4 features: 2 categories x as digitized / isobath-refined);
fig33 masks re-derived to Data/_verify/ (verification) and compared with the saved masks."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
from scipy import ndimage

FIG33 = RAW + '/dfo_reports/fig33/'
img = gdal.Open(FIG33 + 'CSAS_2025_059_fig33.jpg'); gt = img.GetGeoTransform()
R, G, B = img.ReadAsArray().astype(np.int32); img = None
LEGEND_ROWS = 140
CLASSES = {'Important habitat': ('pink', (R > 200) & (G < 120) & (B > 100) & (B < 200)),
           'Potential feeding habitat': ('green', (G > 150) & (R < 140) & (B > 120) & (B < 200) & ((G - R) > 40))}
wgs = osr.SpatialReference(); wgs.ImportFromEPSG(4326); wgs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)


def mask_of(m):
    m = m.copy(); m[:LEGEND_ROWS, :] = False
    m = ndimage.binary_closing(m, iterations=2)
    lab, n = ndimage.label(m); sz = ndimage.sum(m, lab, range(1, n + 1))
    return np.isin(lab, np.nonzero(sz >= 200)[0] + 1)


def polygonize(mask):
    md = gdal.GetDriverByName('MEM').Create('', mask.shape[1], mask.shape[0], 1, gdal.GDT_Byte)
    md.SetGeoTransform(gt); md.SetProjection(wgs.ExportToWkt()); md.GetRasterBand(1).WriteArray(mask.astype(np.uint8))
    ds = ogr.GetDriverByName('Memory').CreateDataSource('p'); lyr = ds.CreateLayer('p', srs=wgs, geom_type=ogr.wkbPolygon)
    lyr.CreateField(ogr.FieldDefn('v', ogr.OFTInteger))
    gdal.Polygonize(md.GetRasterBand(1), md.GetRasterBand(1), lyr, 0)
    return QgsGeometry.unaryUnion([QgsGeometry.fromWkt(f.GetGeometryRef().ExportToWkt()) for f in lyr])


# GEBCO 40-350 m band as polygons (15 arc-second range-wide grid), clipped to the figure's footprint
RANGE = RAW + '/gebco/range_n72_s15_w-103_e-10/gebco_2026_n72.0_s15.0_w-103.0_e-10.0_geotiff.tif'
x0, y1 = gt[0], gt[3]; x1, y0 = gt[0] + gt[1] * R.shape[1], gt[3] + gt[5] * R.shape[0]
sub = gdal.Translate('', RANGE, format='MEM', projWin=[x0, y1, x1, y0])
z = sub.GetRasterBand(1).ReadAsArray()
band = ((z <= -40) & (z >= -350)).astype(np.uint8)
bd = gdal.GetDriverByName('MEM').Create('', band.shape[1], band.shape[0], 1, gdal.GDT_Byte)
bd.SetGeoTransform(sub.GetGeoTransform()); bd.SetProjection(sub.GetProjection()); bd.GetRasterBand(1).WriteArray(band)
bds = ogr.GetDriverByName('Memory').CreateDataSource('b'); bl = bds.CreateLayer('b', srs=wgs, geom_type=ogr.wkbPolygon)
bl.CreateField(ogr.FieldDefn('v', ogr.OFTInteger)); gdal.Polygonize(bd.GetRasterBand(1), bd.GetRasterBand(1), bl, 0)
band_geom = QgsGeometry.unaryUnion([QgsGeometry.fromWkt(f.GetGeometryRef().ExportToWkt()) for f in bl if f.GetField('v') == 1])
log('GEBCO 40-350 m band polygonized')

eez_l = QgsVectorLayer(RAW + '/' + F('eez'), 'eez', 'ogr')
CA_EEZ = QgsGeometry.unaryUnion([f.geometry() for f in eez_l.getFeatures() if 'Canad' in str(f['geoname'])])
if CA_EEZ.isEmpty(): raise RuntimeError('Canadian EEZ not found in ' + F('eez'))
lay = memory_layer('MultiPolygon', WGS84, [('category', str), ('version', str), ('area_km2', float), ('source', str), ('note', str)])
to_cet = tr(WGS84, CETMAP)
def km2(g): g2 = QgsGeometry(g); g2.transform(to_cet); return g2.area() / 1e6
NOTE_RAW = ('Traced from georeferenced report figure (1,948 px; ~1.3 km/px); positional uncertainty ~2 km; NOT official DFO data or '
            'legally designated critical habitat')
NOTE_REF = ('Digitized footprint buffered 2 km, clipped to GEBCO 2026 40-350 m depth band per report definition; GEBCO differs from DFO '
            'bathymetry in places; NOT official')
rows, chk = [], {}
for cat, (colour, raw_mask) in CLASSES.items():
    m = mask_of(raw_mask)
    saved = gdal.Open(FIG33 + f'{colour}_mask.png').ReadAsArray() > 0
    chk[colour] = int((m ^ saved).sum())
    if VERIFY:
        write_tif(PROJ + f'/Data/_verify/fig33_{colour}_mask.tif', m.astype(np.float32), gt=gt, wkt=wgs.ExportToWkt(), nodata=None, dtype=gdal.GDT_Byte)
    g = polygonize(m); g.convertToMultiType()
    gb = QgsGeometry(g); gb.transform(tr(WGS84, LAEA)); gb = gb.buffer(2000.0, 8); gb.transform(tr(LAEA, WGS84))   # 2 km, in metres
    gr = gb.intersection(band_geom).intersection(CA_EEZ); gr.convertToMultiType()
    src = f'Ratelle et al. 2025, CSAS Res. Doc. 2025/059, Fig. 33 ({colour})'
    rows += [(g, [cat, 'as digitized', km2(g), src, NOTE_RAW]), (gr, [cat, 'isobath-refined', km2(gr), src, NOTE_REF])]
add_features(lay, rows); write_layer(lay, 'dfo_2025_important_habitat_digitized')
log('mask pixels differing from the saved first-pass masks:', chk)
log('areas km2:', [(r[1][0], r[1][1], round(r[1][2])) for r in rows])

# independent check of the figure georeferencing: the figure's critical-habitat outlines vs DFO's official polygons
ch = gdal.Open(FIG33 + 'ch_outline_mask.png').ReadAsArray() > 0
lab, n = ndimage.label(ndimage.binary_fill_holes(ndimage.binary_closing(ch, iterations=2)))
cents = [(gt[0] + gt[1] * (c + 0.5), gt[3] + gt[5] * (r + 0.5)) for r, c in ndimage.center_of_mass(ch, lab, range(1, n + 1))]
off = []
for f in QgsVectorLayer(RAW + '/critical_habitat/dfo_narw_critical_habitat_2024.geojson', 'c', 'ogr').getFeatures():
    c = f.geometry().centroid().asPoint()
    lon, lat = min(cents, key=lambda p: (p[0] - c.x()) ** 2 + (p[1] - c.y()) ** 2)
    off.append((f['Waterbody'], round((lon - c.x()) * 111.32 * math.cos(math.radians(c.y())), 1), round((lat - c.y()) * 110.57, 1)))
log('figure vs official critical-habitat centroid offsets (km east, km north):', off)
worst = max(math.hypot(e, n) for _, e, n in off)
with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh:
    csv.writer(fh).writerows([[time.strftime('%Y-%m-%d %H:%M'), 's09', 'fig33:mask pixels vs saved masks', 'PASS' if not any(chk.values()) else 'DIFF', str(chk)],
                              [time.strftime('%Y-%m-%d %H:%M'), 's09', 'fig33:georeferencing vs official critical habitat',
                               'PASS' if worst <= 5 else 'CLOSE' if worst <= 10 else 'DIFF', f'max centroid offset {worst:.1f} km; {off}']])
