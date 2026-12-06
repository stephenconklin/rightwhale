"""Step 13. Rebuild the QGIS project from RightWhaleMap/styles/ (written by s12) into a NEW file, then verify it against the
open project. Never touches the open project: layers are built in a separate QgsProject().
OUT_QGZ default: RightWhaleMap/RightWhaleMap_rebuilt.qgz (in RW_VERIFY mode: Data/_verify/RightWhaleMap_rebuilt.qgz).
In RW_VERIFY mode the styles come from Data/_verify/styles/ (written there by s12), which is also compared file by file
with the tracked RightWhaleMap/styles/.

How:
  * layers are recreated from the manifest with their ORIGINAL layer ids (QgsMapLayer.setId), styles from the QML files;
  * group tree, visibility, opacity, subset filters, scale visibility and map themes are restored;
  * the layout templates (.qpt) are inserted unchanged into the <Layouts> element of the written project file. (Loading
    them through QgsPrintLayout.loadFromTemplate in QGIS 4.4 converts HTML-mode labels into empty HTML frames and loses map
    style overrides, so the XML is transplanted instead; with the original layer ids it needs no editing.)
Verification: the written file is read back into another QgsProject() and compared with the open project (layer count,
validity, tree order, groups, visibility, feature counts, renderers, labelling, themes, layout item types), and every layout
is rendered from both projects at 60 dpi and compared pixel by pixel. Results go to Data/_verify/verification_results.csv
and the renders to Data/_verify/layout_render/."""
import os, json, csv, datetime, zipfile, shutil, collections
import numpy as np
from osgeo import gdal
from qgis.core import (QgsProject, QgsVectorLayer, QgsRasterLayer, QgsCoordinateReferenceSystem, QgsMapThemeCollection,
                       QgsExpressionContextUtils, QgsLayoutExporter)

CUR = QgsProject.instance()
PROJ_DIR = os.path.dirname(CUR.fileName()); ROOT_DIR = os.path.dirname(PROJ_DIR)
VER = os.environ.get('RW_VERIFY') == '1'
STY = ROOT_DIR + '/Data/_verify/styles' if VER else PROJ_DIR + '/styles'
M = json.load(open(STY + '/manifest.json'))
OUT_QGZ = globals().get('OUT_QGZ') or (ROOT_DIR + '/Data/_verify/RightWhaleMap_rebuilt.qgz' if VER else PROJ_DIR + '/RightWhaleMap_rebuilt.qgz')
RENDER = ROOT_DIR + '/Data/_verify/layout_render'
src = lambda s: s.replace('{ROOT}', ROOT_DIR)
crs_of = lambda c: QgsCoordinateReferenceSystem.fromWkt(c) if c.startswith(('PROJCRS', 'GEOGCRS', 'BOUNDCRS', 'COMPOUNDCRS')) else QgsCoordinateReferenceSystem(c)

NP = QgsProject()
NP.setFileName(OUT_QGZ)
NP.setCrs(crs_of(M['crs']))
if M.get('ellipsoid'): NP.setEllipsoid(M['ellipsoid'])
for k, v in M.get('variables', {}).items(): QgsExpressionContextUtils.setProjectVariable(NP, k, v)
problems = []


def make_layer(d):
    s = src(d['source'])
    lay = QgsVectorLayer(s, d['name'], d['provider']) if d['kind'] == 'vector' else QgsRasterLayer(s, d['name'], d['provider'])
    lay.setId(d['id'])
    if d['crs']:
        crs = crs_of(d['crs'])
        if crs.isValid(): lay.setCrs(crs)
    msg, ok = lay.loadNamedStyle(STY + '/' + d['style'])
    if not ok: problems.append(f"style not applied: {d['name']} ({msg})")
    lay.setOpacity(d.get('opacity', 1))
    if d['kind'] == 'vector' and d.get('subset'): lay.setSubsetString(d['subset'])
    if d.get('scale_based'):
        lay.setScaleBasedVisibility(True); lay.setMinimumScale(d['min_scale']); lay.setMaximumScale(d['max_scale'])
    if not lay.isValid(): problems.append(f"invalid layer: {d['name']}")
    return lay


def build(parent, items):
    for d in items:
        if d['type'] == 'group':
            g = parent.addGroup(d['name']); g.setItemVisibilityChecked(d['visible']); g.setExpanded(d['expanded'])
            g.setIsMutuallyExclusive(d.get('mutually_exclusive', False)); build(g, d['children'])
        else:
            lay = make_layer(d); NP.addMapLayer(lay, False)
            node = parent.addLayer(lay); node.setItemVisibilityChecked(d['visible']); node.setExpanded(d['expanded'])


build(NP.layerTreeRoot(), M['tree'])
for o in M.get('orphans', []):
    lay = (QgsVectorLayer if o['provider'] in ('ogr', 'memory', 'delimitedtext') else QgsRasterLayer)(src(o['source']), o['name'], o['provider'])
    lay.setId(o['id']); NP.addMapLayer(lay, False)

tc = NP.mapThemeCollection()
for name, recs in M.get('themes', {}).items():
    st = QgsMapThemeCollection.MapThemeRecord(); lrs = []
    for r in recs:
        lay = NP.mapLayer(r['id'])
        if lay:
            lr = QgsMapThemeCollection.MapThemeLayerRecord(lay); lr.usingCurrentStyle = r['uses_style']; lr.currentStyle = r['style']; lrs.append(lr)
    st.setLayerRecords(lrs); tc.insert(name, st)

NP.write(OUT_QGZ)

# ---- transplant the layout XML into the written project file ----
layout_xml = ''.join(src(open(STY + '/' + L['template'], encoding='utf-8').read()).strip() + '\n' for L in M['layouts'])
tmp = OUT_QGZ + '.tmp'
with zipfile.ZipFile(OUT_QGZ) as zin, zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as zout:
    for info in zin.infolist():
        data = zin.read(info.filename)
        if info.filename.endswith('.qgs'):
            t = data.decode('utf-8')
            if '<Layouts/>' in t: t = t.replace('<Layouts/>', '<Layouts>\n' + layout_xml + '</Layouts>', 1)
            elif '<Layouts>' in t: t = t.replace('<Layouts>', '<Layouts>\n' + layout_xml, 1)
            else: t = t.replace('</qgis>', '<Layouts>\n' + layout_xml + '</Layouts>\n</qgis>', 1)
            data = t.encode('utf-8')
        zout.writestr(info, data)
shutil.move(tmp, OUT_QGZ)

# ---------------- verification: read the file back and compare with the open project ----------------
RB = QgsProject(); RB.read(OUT_QGZ)
res = []
def chk(what, a, b, status=None):
    st = status or ('PASS' if a == b else 'DIFF'); res.append((what, a, b, st)); print(f'{st:5s} {what}: rebuilt={a} original={b}')

chk('layer count', len(RB.mapLayers()), len(CUR.mapLayers()))
chk('invalid layers', sum(not l.isValid() for l in RB.mapLayers().values()), sum(not l.isValid() for l in CUR.mapLayers().values()))
order = lambda P: [n.layerId() for n in P.layerTreeRoot().findLayers()]
chk('layer tree order identical', order(RB) == order(CUR), True)
grp = lambda P: [g.name() for g in P.layerTreeRoot().findGroups(True)]
chk('group names identical', grp(RB) == grp(CUR), True)
vis = lambda P: [n.isVisible() for n in P.layerTreeRoot().findLayers()]
chk('visibility identical', vis(RB) == vis(CUR), True)
fc = lambda P: [n.layer().featureCount() for n in P.layerTreeRoot().findLayers() if n.layer() and n.layer().type() == 0]
chk('feature counts identical', fc(RB) == fc(CUR), True)
rend = lambda P: [(n.layer().renderer().type() if n.layer() and n.layer().renderer() else None) for n in P.layerTreeRoot().findLayers()]
chk('renderer types identical', rend(RB) == rend(CUR), True)
lab = lambda P: [bool(n.layer().labelsEnabled()) if n.layer() and n.layer().type() == 0 else None for n in P.layerTreeRoot().findLayers()]
chk('labelling identical', lab(RB) == lab(CUR), True)
chk('map themes', sorted(RB.mapThemeCollection().mapThemes()), sorted(CUR.mapThemeCollection().mapThemes()))
li = lambda P: sorted((l.name(), tuple(sorted(collections.Counter(type(i).__name__ for i in l.items()).items()))) for l in P.layoutManager().layouts())
chk('layouts (names and item types)', li(RB) == li(CUR), True)
chk('problems', problems, [])
if VER:   # the verify-mode style export must equal the tracked one
    def _files(d): return {os.path.relpath(os.path.join(r, f), d) for r, _, fs in os.walk(d) for f in fs if not f.startswith('.')}
    ta, tb = _files(STY), _files(PROJ_DIR + '/styles')
    differ = sorted(f for f in ta & tb if open(STY + '/' + f, 'rb').read() != open(PROJ_DIR + '/styles/' + f, 'rb').read())
    chk('styles export identical to tracked RightWhaleMap/styles (files differing, only new, only tracked)',
        (len(differ), len(ta - tb), len(tb - ta)), (0, 0, 0))
    if differ or ta ^ tb: print('  differing:', differ[:10], 'only new:', sorted(ta - tb)[:10], 'only tracked:', sorted(tb - ta)[:10])

os.makedirs(RENDER, exist_ok=True)
s = QgsLayoutExporter.ImageExportSettings(); s.dpi = 60
for L in M['layouts']:
    n = L['name']; f = {}
    for P, t in [(CUR, 'orig'), (RB, 'rebuilt')]:
        f[t] = f'{RENDER}/{n}_{t}.png'
        QgsLayoutExporter(P.layoutManager().layoutByName(n)).exportToImage(f[t], s)
    a = gdal.Open(f['orig']).ReadAsArray().astype(int); b = gdal.Open(f['rebuilt']).ReadAsArray().astype(int)
    if a.shape != b.shape: chk(f'render {n}', b.shape, a.shape, 'FAIL'); continue
    frac = float((np.abs(a - b).max(0) > 30).mean())
    chk(f'render {n}: share of pixels differing by >30/255', round(frac, 5), 0, 'PASS' if frac < 0.001 else 'CLOSE' if frac < 0.01 else 'DIFF')

with open(ROOT_DIR + '/Data/_verify/verification_results.csv', 'a', newline='') as fh:
    w = csv.writer(fh)
    for what, a, b, st in res:
        w.writerow([datetime.datetime.now().strftime('%Y-%m-%d %H:%M'), 's13', 'project:' + what, st, f'rebuilt={str(a)[:150]}; original={str(b)[:150]}'])
print('rebuilt project written:', OUT_QGZ)
