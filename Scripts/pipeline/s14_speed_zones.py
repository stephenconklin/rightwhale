"""Step 14. U.S. SMAs and Canadian Gulf of St. Lawrence zones into rightwhale.gpkg.
(moved from Scripts/speed_zones.py on 2026-12-05; reads data versions from rw_config.py and honours RW_VERIFY)
Build U.S. and Canadian right whale vessel speed-restriction zones into rightwhale.gpkg (run in QGIS).
U.S.: NOAA OPR Seasonal Management Areas feature service (50 CFR 224.105), downloaded to Data/raw/speed_zones/noaa_sma_opr.geojson.
Canada: coordinates typed from the Interim Order for the Protection of North Atlantic Right Whales in the Gulf of St. Lawrence, 2026
(Canada Gazette Part I, 25 Apr 2026, Schedule Parts 1-4); saved copy Data/raw/speed_zones/gazette_2026-04-25.html."""
from qgis.core import *
from qgis.PyQt.QtCore import QMetaType
P = QgsProject.instance()
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())   # PROJ, RAW, PROC (output), IN (inputs), GPKG (output), GPKG_IN, CETMAP, data versions (rw_config)
CET = CETMAP
WGS = QgsCoordinateReferenceSystem('EPSG:4326')
S = QMetaType.Type.QString

def dm(d, m): return d + m / 60.0
def ring(pts): return [QgsPointXY(-dm(lo, lom), dm(la, lam)) for la, lam, lo, lom in pts]

Z = {
 'Northern static zone': ('static', [(50,20,65,0),(49,13,65,0),(48,40,64,13),(48,40,62,40),(48,3,61,7.5),(47,58.1,61,3.5),(48,0,61,0),(49,4,61,0),(49,4,62,0),(49,43,63,0),(50,20,63,0),(50,20,65,0)]),
 'Southern static zone': ('static', [(48,40,65,0),(48,40,62,40),(48,3,61,7.5),(47,58.1,61,3.5),(47,10,62,30),(47,10,65,0),(48,40,65,0)]),
 'Dynamic shipping zone A': ('dynamic', [(49,41,65,0),(49,20,65,0),(49,11,64,0),(49,22,64,0),(49,41,65,0)]),
 'Dynamic shipping zone B': ('dynamic', [(49,22,64,0),(49,11,64,0),(48,48,63,0),(49,0,63,0),(49,22,64,0)]),
 'Dynamic shipping zone C': ('dynamic', [(49,0,63,0),(48,48,63,0),(48,24,62,0),(48,35,62,0),(49,0,63,0)]),
 # D closes "along the coastline": closed inland here, then land is removed
 'Dynamic shipping zone D': ('dynamic', [(50,16,64,0),(50,0,64,0),(49,56,63,0),(50,16,63,0),(50,40,63,0),(50,40,64,0),(50,16,64,0)]),
 'Dynamic shipping zone E': ('dynamic', [(48,35,62,0),(48,24,62,0),(48,3,61,7.5),(47,58.1,61,3.5),(48,0,61,0),(48,10.5,61,0),(48,35,62,0)]),
 'Seasonal management area 1': ('seasonal', [(49,4,62,0),(49,4,61,0),(48,10.5,61,0),(48,35,62,0),(49,4,62,0)]),
 'Seasonal management area 2': ('seasonal', [(48,24,62,0),(48,3,61,7.5),(47,58.1,61,3.5),(47,26.69,62,0),(48,24,62,0)]),
 'Restricted area (Shediac Valley)': ('restricted', [(48,31.8,63,39.6),(48,24.72,63,17.88),(47,18.84,64,10.8),(47,27.18,64,30.72),(48,31.8,63,39.6)]),
}
RULES = {
 'static': ('Mandatory 10 kn over ground, vessels >13 m', '04-22', '11-15', 'Commercial fishing vessels in water <=36.57 m deep exempt unless a whale is detected there'),
 'dynamic': ('Mandatory 10 kn only after a whale detection in zone or buffer (15+ days)', '04-22', '11-15', 'Also triggered when surveillance is impossible for 7+ days'),
 'seasonal': ('Mandatory 10 kn Apr 22-Jun 30; from Jul 1 only after a detection', '04-22', '11-15', 'Fixed period ends Jun 30'),
 'restricted': ('Non-excepted vessels >13 m must avoid; excepted vessels max 8 kn', '06-15', '09-25', 'Starts when 80% of area is closed to fishing or by Jun 15; may be extended'),
}
FIELDS = [('country',S),('zone_name',S),('zone_abbr',S),('zone_class',S),('rule',S),('start_mmdd',S),('end_mmdd',S),('notes',S),('source',S)]

def write(lay, name):
    o = QgsVectorFileWriter.SaveVectorOptions(); o.driverName = 'GPKG'; o.layerName = name
    o.actionOnExistingFile = QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
    o.ct = QgsCoordinateTransform(lay.crs(), CET, P)
    return QgsVectorFileWriter.writeAsVectorFormatV3(lay, GPKG, P.transformContext(), o)

def mem():
    lay = QgsVectorLayer('MultiPolygon?crs=EPSG:4326', 'z', 'memory')
    lay.dataProvider().addAttributes([QgsField(n, t) for n, t in FIELDS]); lay.updateFields(); return lay

def build():
    geoms = {k: QgsGeometry.fromPolygonXY([ring(v[1])]) for k, v in Z.items()}
    dsz = QgsGeometry.unaryUnion([geoms[k] for k in geoms if k.startswith('Dynamic')])
    for k in ('Northern static zone', 'Southern static zone'):
        geoms[k] = geoms[k].difference(dsz)
    land = QgsVectorLayer(GPKG_IN + '|layername=ref_land_ne10m', 'land', 'ogr')
    tr = QgsCoordinateTransform(land.crs(), WGS, P)
    clip = QgsGeometry.fromRect(QgsRectangle(-67, 46, -59, 52)); lg = []
    for f in land.getFeatures():
        g = QgsGeometry(f.geometry()); g.transform(tr)
        if g.intersects(clip): lg.append(g.intersection(clip))
    landu = QgsGeometry.unaryUnion(lg)
    src = ('Interim Order for the Protection of North Atlantic Right Whales in the Gulf of St. Lawrence, 2026, '
           'Canada Gazette Part I (25 Apr 2026), Schedule Parts 1-4; active dates from Transport Canada notice of 22 Apr 2026')
    ca = mem(); feats = []
    for k, (cls, _) in Z.items():
        g = geoms[k].difference(landu); g.convertToMultiType()
        f = QgsFeature(ca.fields()); f.setGeometry(g); r = RULES[cls]
        f.setAttributes(['Canada', k, '', cls, r[0], r[1], r[2], r[3], src]); feats.append(f)
    ca.dataProvider().addFeatures(feats)
    print('CA', write(ca, f'speed_zones_ca_tc_{CA_ORDER_YEAR}'))
    us_src = QgsVectorLayer(RAW + '/speed_zones/noaa_sma_opr.geojson', 'sma', 'ogr')
    us = mem(); feats = []
    for s in us_src.getFeatures():
        f = QgsFeature(us.fields()); g = QgsGeometry(s.geometry()); g.convertToMultiType(); f.setGeometry(g)
        f.setAttributes(['United States', s['zone_name'], s['zone_abbr'], 'seasonal',
                         'Mandatory 10 kn, vessels >=65 ft (19.8 m), during active period',
                         f"{int(s['st_mo']):02d}-{int(s['st_day']):02d}", f"{int(s['end_mo']):02d}-{int(s['end_day']):02d}",
                         s['zone_comme'], 'NOAA Fisheries OPR, North Atlantic Right Whale Seasonal Management Areas feature service (InPort 70994); 50 CFR 224.105'])
        feats.append(f)
    us.dataProvider().addFeatures(feats)
    print('US', write(us, 'speed_zones_us_sma'))

build()
