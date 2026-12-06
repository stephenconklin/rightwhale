"""Step 12. Export everything needed to rebuild RightWhaleMap.qgz without the original project file. Run in QGIS with the project open.
Writes RightWhaleMap/styles/:
  manifest.json  - layer tree in order: groups (name, expanded, visible) and layers (name, id, provider, source relative to the
                   project folder, CRS, visibility, scale-based visibility, opacity, blend mode, style file); project CRS,
                   variables, map themes, layout list
  qml/<nn>_<safe name>.qml  - full style of every layer (symbology, labels, diagrams, fields aliases)
  layouts/<name>.qpt        - every print layout as a template
The figure layouts are also rebuilt by Scripts/fig*_*.py; the .qpt files keep the hand adjustments made after those scripts ran.
Verification mode (RW_VERIFY=1): writes to Data/_verify/styles/ instead; s13 then rebuilds from that copy and compares it with
the tracked RightWhaleMap/styles/ (PIPE-22)."""
import os, re, json
from qgis.core import QgsProject, QgsLayerTreeGroup, QgsLayerTreeLayer, QgsMapLayer, QgsReadWriteContext, QgsMapLayerStyle, QgsExpressionContextUtils
from qgis.PyQt.QtXml import QDomDocument

P = QgsProject.instance()
PROJ_DIR = os.path.dirname(P.fileName())                     # .../RightWhale/RightWhaleMap
ROOT_DIR = os.path.dirname(PROJ_DIR)                         # .../RightWhale
OUT = (ROOT_DIR + '/Data/_verify/styles') if os.environ.get('RW_VERIFY') == '1' else (PROJ_DIR + '/styles')
os.makedirs(OUT + '/qml', exist_ok=True); os.makedirs(OUT + '/layouts', exist_ok=True)
safe = lambda s: re.sub(r'[^A-Za-z0-9_-]+', '_', s).strip('_')[:60]


def rel(src):
    """Make data sources portable: paths under the RightWhale folder become {ROOT}/..."""
    return src.replace(ROOT_DIR, '{ROOT}')


counter = [0]


def node_dict(n):
    if isinstance(n, QgsLayerTreeGroup):
        return dict(type='group', name=n.name(), visible=n.itemVisibilityChecked(), expanded=n.isExpanded(),
                    mutually_exclusive=n.isMutuallyExclusive(), children=[node_dict(c) for c in n.children()])
    lay = n.layer()
    counter[0] += 1
    qml = f'qml/{counter[0]:03d}_{safe(lay.name())}.qml'
    msg, ok = lay.saveNamedStyle(OUT + '/' + qml, QgsMapLayer.AllStyleCategories)
    d = dict(type='layer', name=lay.name(), id=lay.id(), provider=lay.providerType(), source=rel(lay.source()),
             kind='vector' if lay.type() == QgsMapLayer.VectorLayer else 'raster' if lay.type() == QgsMapLayer.RasterLayer else str(lay.type()),
             crs=lay.crs().toWkt() if lay.crs().authid().startswith('USER') or not lay.crs().authid() else lay.crs().authid(),
             visible=n.itemVisibilityChecked(), expanded=n.isExpanded(), opacity=lay.opacity(),
             scale_based=lay.hasScaleBasedVisibility(), min_scale=lay.minimumScale(), max_scale=lay.maximumScale(),
             valid=lay.isValid(), style=qml, style_ok=ok)
    if lay.type() == QgsMapLayer.VectorLayer:
        d['subset'] = lay.subsetString(); d['features'] = lay.featureCount()
    return d


tree = [node_dict(c) for c in P.layerTreeRoot().children()]
# layers that are in the project but not in the tree (e.g. used only by layouts)
in_tree = {l.layerId() for l in P.layerTreeRoot().findLayers()}
orphans = [l for l in P.mapLayers().values() if l.id() not in in_tree]

themes = {}
tc = P.mapThemeCollection()
for t in tc.mapThemes():
    rec = tc.mapThemeState(t)
    themes[t] = sorted((dict(id=r.layer().id(), style=r.currentStyle, uses_style=r.usingCurrentStyle) for r in rec.layerRecords() if r.layer()),
                       key=lambda d: d['id'])   # QGIS returns theme records in no fixed order (PIPE-31)

layouts = []
from qgis.core import QgsPathResolver
ctx = QgsReadWriteContext(); ctx.setPathResolver(QgsPathResolver())      # absolute paths, then made portable with {ROOT}
for lo in P.layoutManager().layouts():
    fn = f'layouts/{safe(lo.name())}.qpt'
    ok = lo.saveAsTemplate(OUT + '/' + fn, ctx)
    t = open(OUT + '/' + fn, encoding='utf-8').read(); open(OUT + '/' + fn, 'w', encoding='utf-8').write(rel(t))
    layouts.append(dict(name=lo.name(), template=fn, ok=ok, pages=lo.pageCollection().pageCount(), items=len(lo.items())))

pv = QgsExpressionContextUtils.projectScope(P)
manifest = dict(project=os.path.basename(P.fileName()), root='{ROOT} = ' + ROOT_DIR, crs=P.crs().toWkt(), crs_authid=P.crs().authid(),
                ellipsoid=P.ellipsoid(), variables={k: str(pv.variable(k)) for k in pv.variableNames() if k.startswith('rw_') or k in P.customVariables()},
                n_layers=len(P.mapLayers()), tree=tree, orphans=[dict(name=l.name(), id=l.id(), provider=l.providerType(), source=rel(l.source())) for l in orphans],
                themes=themes, layouts=layouts)
json.dump(manifest, open(OUT + '/manifest.json', 'w'), indent=1)
bad = [l for l in P.mapLayers().values() if not l.isValid()]
print(f'styles: {counter[0]} QML, {len(layouts)} layouts, {len(themes)} themes, {len(orphans)} layers outside the tree, {len(bad)} invalid layers')
print('written', OUT)
