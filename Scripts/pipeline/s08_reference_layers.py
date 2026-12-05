"""Step 08. Reference layers for maps (all reprojected to CetMap_NA in rightwhale.gpkg).
  ref_land_ne10m                    Natural Earth 10m land, clipped to 110-5 W, 10-78 N
  ref_states_provinces_lines_ne10m  Natural Earth 10m state/province lines of USA, CAN, MEX, clipped to 110-5 W, 10-78 N
  ref_country_boundary_ne10m        Natural Earth 10m land boundaries, clipped to 110-5 W, 10-78 N
  ref_us_states_500k                Census cb_2024 1:500k states on the Atlantic seaboard (ME-FL + VT, PA), clipped to 84-54 W, 21-50 N
  ref_us_eez_maritime_boundaries    NOAA Office of Coast Survey U.S. Maritime Limits & Boundaries MapServer/3 (as downloaded)
  ref_places_labels                 40 hand-placed label points (Data/raw/reference/place_labels_handplaced.csv), approximate
  duke_model_footprint_JJA          outline of cells the Duke model predicts in all of June-August (2003-2009 and 2010-2019)"""
PIPE = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/RightWhale/Scripts/pipeline'
exec(open(PIPE + '/rw_common.py').read())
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
    lay.dataProvider().addFeatures(feats)
    write_layer(lay, name)
    return len(feats)


n = {}
n['land'] = clipped(REF + 'ne_10m_land/ne_10m_land.shp', 'ref_land_ne10m', RANGE_BOX)
n['states'] = clipped(REF + 'ne_10m_admin_1_states_provinces_lines/ne_10m_admin_1_states_provinces_lines.shp', 'ref_states_provinces_lines_ne10m',
                      RANGE_BOX, "\"ADM0_A3\" IN ('USA','CAN','MEX')")
n['country'] = clipped(REF + 'ne_10m_admin_0_boundary_lines_land/ne_10m_admin_0_boundary_lines_land.shp', 'ref_country_boundary_ne10m', RANGE_BOX)
n['census'] = clipped(REF + 'cb_2024_us_state_500k/cb_2024_us_state_500k.shp', 'ref_us_states_500k', ATL_BOX,
                      '"STUSPS" IN (' + ','.join(f"'{s}'" for s in ATL_STATES) + ')')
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
