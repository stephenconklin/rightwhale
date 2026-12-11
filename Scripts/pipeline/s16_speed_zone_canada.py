"""Step 16. Gulf of St. Lawrence sightings by Canadian zone class and month.
(moved from Scripts/speed_zone_canada.py on 2026-12-05; reads data versions from rw_config.py and honours RW_VERIFY)
Gulf of St. Lawrence: OBIS right whale sightings 2015-2026 by Transport Canada 2026 zone class and month (run in QGIS).
The Duke density model does not cover the Gulf, so sightings (effort-biased) stand in for whale presence."""
from qgis.core import *
import collections, csv, statistics
P = QgsProject.instance()
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())   # PROJ, RAW, PROC (output), IN (inputs), GPKG (output), GPKG_IN, CETMAP, data versions (rw_config)
os.makedirs(PROC + '/speedzones', exist_ok=True)
OUT = PROC + '/speedzones/gsl_sightings_by_zone_2015_2026.csv'
ca = QgsVectorLayer(GPKG_IN + f'|layername=speed_zones_ca_tc_{CA_ORDER_YEAR}', 'ca', 'ogr')
cg = collections.defaultdict(list)
for f in ca.getFeatures(): cg[f['zone_class']].append(f.geometry())
U = {k: QgsGeometry.unaryUnion(v) for k, v in cg.items()}
# sightings straight from the OBIS file (not the QGIS layer 'OBIS sightings 2010-2026 (fig)', whose name and filter could
# change; code review PIPE-18). Month = "month", else characters 6-7 of eventDate (as the layer's expression did).
def _float(x):
    try: return float(x)
    except (TypeError, ValueError): return None
def _int(x):
    try: return int(float(x))
    except (TypeError, ValueError): return None
tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem('EPSG:4326'), ca.crs(), P)
C = ['restricted', 'dynamic', 'seasonal', 'static', 'outside']   # precedence: most specific first
cnt = collections.Counter(); late = []; no_month = 0
for r in csv.DictReader(open(RAW + '/' + F('obis'), newline='', encoding='utf-8')):
    x, y, yr = _float(r.get('decimalLongitude')), _float(r.get('decimalLatitude')), _int(r.get('date_year'))
    if x is None or y is None or yr is None or yr < 2015: continue
    if not (-66.5 < x < -58.5 and 46 < y < 51): continue
    m = _int(r.get('month')) or _int((r.get('eventDate') or '')[5:7])
    if not m or not 1 <= m <= 12: no_month += 1; continue          # a record without a month is skipped, not a crash
    g = QgsGeometry.fromPointXY(QgsPointXY(x, y)); g.transform(tr)
    cls = next((k for k in C[:-1] if U[k].contains(g)), 'outside')
    cnt[(m, cls)] += 1; cnt[(0, cls)] += 1
    if cls == 'outside' and m in (10, 11): late.append((x, y))
if no_month: print('records without a month (skipped):', no_month)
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
