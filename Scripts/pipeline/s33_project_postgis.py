"""Step 33. A copy of the QGIS project whose GeoPackage layers read from PostGIS instead (ROADMAP Phase 2, item 6).
Writes RightWhaleMap/RightWhaleMap_postgis.qgz (verification mode: Data/_verify/RightWhaleMap_postgis.qgz); the working
project RightWhaleMap.qgz is not changed.
Every layer whose source is Data/processed/rightwhale.gpkg|layername=X is pointed at the PostGIS table loaded by s30
(service 'rightwhale', geometry column geom, EPSG:4326); subset filters and styles are kept. Checks: every re-pointed
layer is valid with the same feature count, and every layout renders the same as from the working project (60 dpi,
share of pixels differing > 30/255).
To open the PostGIS project in QGIS, QGIS must find the service: either set PGSERVICEFILE to
<project>/infra/pg_service.conf (QGIS > Settings > Options > System > Environment) or copy that file's [rightwhale]
block into ~/.pg_service.conf."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import re, csv, numpy as np
from qgis.core import QgsProject, QgsDataSourceUri, QgsLayoutExporter, QgsVectorLayer
os.environ.setdefault('PGSERVICEFILE', PROJ + '/infra/pg_service.conf')
SRC = PROJ + '/RightWhaleMap/RightWhaleMap.qgz'
OUT = PROJ + ('/Data/_verify/RightWhaleMap_postgis.qgz' if VERIFY else '/RightWhaleMap/RightWhaleMap_postgis.qgz')


# schema_for(): shared with s30 in rw_common (it lacked wind_leases and shipping_regs here; code review PIPE-06)
ORIG = QgsProject(); ORIG.read(SRC)
NP = QgsProject(); NP.read(SRC); NP.setFileName(OUT)
res = []; n = 0
for lid, lay in NP.mapLayers().items():
    src = lay.source()
    m = re.search(r'rightwhale\.gpkg\|layername=([A-Za-z0-9_]+)', src)
    if lay.providerType() != 'ogr' or not m or '/Data/processed/' not in src: continue
    name = m.group(1); subset = lay.subsetString()
    # filters that measure geometry assume CetMap metres (GeoPackage); PostGIS stores EPSG:4326, so measure in SRID 910001
    subset = subset.replace('ST_Length(geom)', 'ST_Length(ST_Transform(geom, 910001))').replace('ST_Area(geom)', 'ST_Area(ST_Transform(geom, 910001))')
    uri = QgsDataSourceUri(); uri.setConnection('rightwhale', '', '', '', QgsDataSourceUri.SslMode.SslPrefer)
    uri.setDataSource(schema_for(name), re.sub(r'[^a-z0-9_]', '_', name.lower()), 'geom', subset, 'fid')
    lay.setDataSource(uri.uri(False), lay.name(), 'postgres')
    if subset: lay.setSubsetString(subset)
    o = ORIG.mapLayer(lid)
    ok = lay.isValid() and lay.featureCount() == o.featureCount()
    res.append(['PASS' if ok else 'FAIL', f'layer {lay.name()}', f'valid={lay.isValid()} features {lay.featureCount()} vs {o.featureCount()}']); n += 1
NP.write(OUT)
RB = QgsProject(); RB.read(OUT)
s = QgsLayoutExporter.ImageExportSettings(); s.dpi = 60; R = PROJ + '/Data/_verify/layout_render/'
for lo in ORIG.layoutManager().layouts():
    a_p, b_p = R + lo.name() + '_gpkg.png', R + lo.name() + '_postgis.png'
    QgsLayoutExporter(lo).exportToImage(a_p, s); QgsLayoutExporter(RB.layoutManager().layoutByName(lo.name())).exportToImage(b_p, s)
    a = gdal.Open(a_p).ReadAsArray().astype(int); b = gdal.Open(b_p).ReadAsArray().astype(int)
    frac = float((np.abs(a[:3] - b[:3]).max(0) > 30).mean()) if a.shape == b.shape else 1.0
    res.append(['PASS' if frac < 0.001 else 'CLOSE' if frac < 0.01 else 'DIFF', f'render {lo.name()}', f'share of pixels differing: {frac:.5f}'])
for st, o_, d in res:
    if st != 'PASS' or o_.startswith('render'): print(f'{st:5s} {o_}: {d}')
with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh:
    csv.writer(fh).writerows([[time.strftime('%Y-%m-%d %H:%M'), 's33', o_, st, d] for st, o_, d in res])
from collections import Counter
log(f'{n} layers re-pointed to PostGIS ->', OUT, dict(Counter(r[0] for r in res)))
