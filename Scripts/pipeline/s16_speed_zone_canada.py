"""Step 16. Gulf of St. Lawrence sightings by Canadian zone class and month.
(moved from Scripts/speed_zone_canada.py on 2026-12-05; reads data versions from rw_config.py and honours RW_VERIFY)
Gulf of St. Lawrence: OBIS right whale sightings 2015-2026 by Transport Canada 2026 zone class and month (run in QGIS).
The Duke density model does not cover the Gulf, so sightings (effort-biased) stand in for whale presence."""
from qgis.core import *
import collections, csv, statistics
P = QgsProject.instance()
PIPE = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/RightWhale/Scripts/pipeline'
exec(open(PIPE + '/rw_common.py').read())   # PROJ, RAW, PROC (output), IN (inputs), GPKG (output), GPKG_IN, CETMAP, data versions (rw_config)
os.makedirs(PROC + '/speedzones', exist_ok=True)
OUT = PROC + '/speedzones/gsl_sightings_by_zone_2015_2026.csv'
ca = QgsVectorLayer(GPKG_IN + f'|layername=speed_zones_ca_tc_{CA_ORDER_YEAR}', 'ca', 'ogr')
cg = collections.defaultdict(list)
for f in ca.getFeatures(): cg[f['zone_class']].append(f.geometry())
U = {k: QgsGeometry.unaryUnion(v) for k, v in cg.items()}
sl = P.mapLayersByName('OBIS sightings 2010-2026 (fig)')[0]
tr = QgsCoordinateTransform(sl.crs(), ca.crs(), P)
tw = QgsCoordinateTransform(sl.crs(), QgsCoordinateReferenceSystem('EPSG:4326'), P)
e = QgsExpression('coalesce(to_int("month"), to_int(substr("eventDate", 6, 2)))')
ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(sl))
C = ['restricted', 'dynamic', 'seasonal', 'static', 'outside']   # precedence: most specific first
cnt = collections.Counter(); late = []
for f in sl.getFeatures():
    g = QgsGeometry(f.geometry()); gw = QgsGeometry(g); gw.transform(tw); p = gw.asPoint()
    if not (-66.5 < p.x() < -58.5 and 46 < p.y() < 51): continue
    try: yr = int(f['date_year'])
    except (TypeError, ValueError): continue
    if yr < 2015: continue
    ctx.setFeature(f); m = int(e.evaluate(ctx)); g.transform(tr)
    cls = next((k for k in C[:-1] if U[k].contains(g)), 'outside')
    cnt[(m, cls)] += 1; cnt[(0, cls)] += 1
    if cls == 'outside' and m in (10, 11): late.append((p.x(), p.y()))
rows = []
for m in range(13):
    tot = sum(cnt[(m, c)] for c in C)
    if tot: rows.append([m or 'all', tot] + [cnt[(m, c)] for c in C] + [round(100 * cnt[(m, 'outside')] / tot, 1)])
with open(OUT, 'w', newline='') as fh:
    w = csv.writer(fh)
    w.writerow(['month', 'sightings_gsl_2015_2026', 'in_restricted_area', 'in_dynamic_shipping_zone', 'in_sma_not_dsz', 'in_static_only', 'outside_zones', 'pct_outside'])
    w.writerows(rows)
for r in rows: print(r)
if late:
    print('Oct-Nov outside:', len(late), 'median lon/lat', round(statistics.median(x for x, y in late), 2), round(statistics.median(y for x, y in late), 2))
    print(collections.Counter((round(x), round(y * 2) / 2) for x, y in late).most_common(6))
