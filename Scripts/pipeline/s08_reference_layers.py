"""Step 08. Reference layers for maps (all reprojected to CetMap_NA in rightwhale.gpkg).
  ref_land_ne10m                    Natural Earth 10m land, clipped to 110-5 W, 10-78 N
  ref_states_provinces_lines_ne10m  Natural Earth 10m state/province lines of USA, CAN, MEX, clipped to 110-5 W, 10-78 N
  ref_country_boundary_ne10m        Natural Earth 10m land boundaries, clipped to 110-5 W, 10-78 N
  ref_us_states_500k                Census cb_2024 1:500k states on the Atlantic seaboard (ME-FL + VT, PA), clipped to 84-54 W, 21-50 N
  ref_us_eez_maritime_boundaries    NOAA Office of Coast Survey U.S. Maritime Limits & Boundaries MapServer/3 (as downloaded)
  ref_states_provinces_ne10m        Natural Earth 10m state/province polygons of USA and CAN (name, postal, country, type), for labels
  ref_undersea_features_gebco       GEBCO/IHO undersea feature names, points (D12), for labels
  ref_undersea_features_gebco_lines/_polygons  GEBCO/IHO undersea feature lines (canyons, channels) and areas (D12 layers 1-2)
  ref_places_labels                 42 hand-placed label points (incl. 2 country labels) (Data/raw/reference/place_labels_handplaced.csv), approximate
  wind_leases_boem                  BOEM wind lease outlines (D07), as downloaded
  shipping_regs_enc                 NOAA ENC Direct shipping lanes, TSS, precautionary areas, fairways, ATBA, PSSA (D06)
  speed_zones_us_proposed_2022      NOAA proposed (2022, not adopted) seasonal speed zones (s01c)
  speed_zones_us_dma_snapshot       NOAA DMA / Slow Zones active at the latest s01c snapshot (dated in snapshot_date)
  nefsc_aerial_survey_lines/strata  NEFSC right whale aerial survey design (s01c)
  duke_model_footprint_JJA          outline of cells the Duke model predicts in all of June-August (2003-2009 and 2010-2019)"""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import re
REF = RAW + '/reference/'
RANGE_BOX = QgsRectangle(-110, 10, -5, 78); ATL_BOX = QgsRectangle(-84, 21, -54, 50)
ATL_STATES = ['CT', 'DE', 'FL', 'GA', 'MA', 'MD', 'ME', 'NC', 'NH', 'NJ', 'NY', 'PA', 'RI', 'SC', 'VA', 'VT']


def clipped(path, name, box, where=None):
    src = QgsVectorLayer(path, 's', 'ogr')
    if where: src.setSubsetString(where)
    geomtype = QgsWkbTypes.displayString(QgsWkbTypes.multiType(src.wkbType()))
    lay = QgsVectorLayer(f'{geomtype}?crs={src.crs().authid()}', name, 'memory')
    lay.dataProvider().addAttributes(src.fields().toList()); lay.updateFields()
    clip = QgsGeometry.fromRect(box); t = tr(src.crs(), WGS84); tb = tr(WGS84, src.crs())
    cb = QgsGeometry(clip); cb.transform(tb)
    feats = []
    for f in src.getFeatures():
        g = f.geometry()
        if not g.boundingBox().intersects(cb.boundingBox()): continue
        g = g.intersection(cb)
        if g.isEmpty(): continue
        g.convertToMultiType()
        nf = QgsFeature(lay.fields()); nf.setGeometry(g); nf.setAttributes(f.attributes()); feats.append(nf)
    ok, added = lay.dataProvider().addFeatures(feats)
    if not ok or len(added) != len(feats):   # never drop a clipped feature silently (PIPE-28)
        raise RuntimeError(f'{name}: {len(feats) - len(added or [])} of {len(feats)} clipped features not added: {lay.dataProvider().lastError()}')
    write_layer(lay, name)
    return lay.featureCount()


n = {}
n['land'] = clipped(REF + 'ne_10m_land/ne_10m_land.shp', 'ref_land_ne10m', RANGE_BOX)
n['states'] = clipped(REF + 'ne_10m_admin_1_states_provinces_lines/ne_10m_admin_1_states_provinces_lines.shp', 'ref_states_provinces_lines_ne10m',
                      RANGE_BOX, "\"ADM0_A3\" IN ('USA','CAN','MEX')")
n['country'] = clipped(REF + 'ne_10m_admin_0_boundary_lines_land/ne_10m_admin_0_boundary_lines_land.shp', 'ref_country_boundary_ne10m', RANGE_BOX)
n['census'] = clipped(REF + 'cb_2024_us_state_500k/cb_2024_us_state_500k.shp', 'ref_us_states_500k', ATL_BOX,
                      '"STUSPS" IN (' + ','.join(f"'{s}'" for s in ATL_STATES) + ')')
# state/province polygons (slim: 4 attributes), clipped like the lines
adm = QgsVectorLayer(REF + 'ne_10m_admin_1_states_provinces/ne_10m_admin_1_states_provinces.shp', 'adm', 'ogr')
adm.setSubsetString("\"adm0_a3\" IN ('USA','CAN')")
sp = memory_layer('MultiPolygon', WGS84, [('name', str), ('postal', str), ('adm0_a3', str), ('type_en', str)])
clipr = QgsGeometry.fromRect(RANGE_BOX)
def _multi(g):
    g = QgsGeometry(g); g.convertToMultiType(); return g
add_features(sp, [(_multi(f.geometry().intersection(clipr)), [f['name'], f['postal'], f['adm0_a3'], f['type_en']]) for f in adm.getFeatures()
                  if f.geometry().intersects(clipr)])
write_layer(sp, 'ref_states_provinces_ne10m'); n['states_poly'] = sp.featureCount()
und = QgsVectorLayer(RAW + '/gebco/gebco_undersea_features_point_features.geojson', 'und', 'ogr')
write_layer(und, 'ref_undersea_features_gebco'); n['undersea'] = und.featureCount()
for kind in ('line', 'polygon'):     # GEBCO/IHO undersea feature lines and areas (D12 layers 1 and 2)
    l_ = QgsVectorLayer(RAW + f'/gebco/gebco_undersea_features_{kind}_features.geojson', kind, 'ogr')
    write_layer(l_, f'ref_undersea_features_gebco_{kind}s'); n[f'undersea_{kind}s'] = l_.featureCount()
# regulatory and survey layers kept as downloaded (written to the GeoPackage so s30 loads them with the rest)
import glob as _glob
NS = RAW + '/noaa_services/'
for path, name in ((RAW + '/' + F('wind'), 'wind_leases_boem'), (RAW + '/shipping/shipping_lanes_regs_atlantic.geojson', 'shipping_regs_enc'),
                   (NS + 'proposed_seasonal_speed_zones_2022.geojson', 'speed_zones_us_proposed_2022'),
                   (NS + 'nefsc_aerial_survey_lines.geojson', 'nefsc_aerial_survey_lines'), (NS + 'nefsc_aerial_survey_strata.geojson', 'nefsc_aerial_survey_strata')):
    lay_ = QgsVectorLayer(path, name, 'ogr'); write_layer(lay_, name); n[name] = lay_.featureCount()
snap = sorted(_glob.glob(NS + 'dma_slow_zones_snapshot_*.geojson'))[-1]
src_ = QgsVectorLayer(snap, 'dma', 'ogr')
dma = memory_layer('MultiPolygon', src_.crs(), [('name', str), ('expdate', str), ('triggertype', str), ('snapshot_date', str)])
sd = re.search(r'(\d{4}-\d{2}-\d{2})', snap).group(1)
add_features(dma, [(_multi(f.geometry()), [f['NAME'], f['EXPDATE'], f['TRIGGERTYPE'], sd]) for f in src_.getFeatures()])
write_layer(dma, 'speed_zones_us_dma_snapshot'); n['dma'] = dma.featureCount()
eez = QgsVectorLayer(REF + 'us_eez_maritime_boundaries.geojson', 'eez', 'ogr'); write_layer(eez, 'ref_us_eez_maritime_boundaries'); n['eez'] = eez.featureCount()

labels = memory_layer('Point', WGS84, [('name', str), ('class', str), ('map_scale', str), ('priority', int), ('source', str)])
rows = [(QgsGeometry.fromPointXY(QgsPointXY(float(r['lon']), float(r['lat']))), [r['name'], r['class'], r['map_scale'], int(r['priority']), r['source']])
        for r in csv.DictReader(open(REF + 'place_labels_handplaced.csv'))]
add_features(labels, rows); write_layer(labels, 'ref_places_labels'); n['labels'] = len(rows)

# Duke June-August footprint (cells predicted in every summer month of both eras), polygonized
ok = np.ones((H, W), bool)
for era in ('2003-2009', '2010-2019'):
    for m in (6, 7, 8): ok &= np.isfinite(duke('density', era, m))
mm = mem_grid(1); mm.GetRasterBand(1).WriteArray(ok.astype(np.uint8))
mds = ogr.GetDriverByName('Memory').CreateDataSource('f'); fl = mds.CreateLayer('fp', srs=osr.SpatialReference(GRID_WKT), geom_type=ogr.wkbPolygon)
fl.CreateField(ogr.FieldDefn('v', ogr.OFTInteger))
gdal.Polygonize(mm.GetRasterBand(1), mm.GetRasterBand(1), fl, 0)
union = ogr.Geometry(ogr.wkbMultiPolygon)
for f in fl: union.AddGeometry(f.GetGeometryRef())
union = union.UnionCascaded()
fp = memory_layer('Polygon', CETMAP, [('v', int)])
polys = [union] if union.GetGeometryType() == ogr.wkbPolygon else [union.GetGeometryRef(i) for i in range(union.GetGeometryCount())]
add_features(fp, [(QgsGeometry.fromWkt(p.ExportToWkt()), [1]) for p in polys])
write_layer(fp, 'duke_model_footprint_JJA'); n['footprint parts'] = len(polys)
log('reference layers:', n)
