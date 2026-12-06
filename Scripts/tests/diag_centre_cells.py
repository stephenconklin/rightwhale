"""Diagnose: cells counted by centre in the pipeline (GDAL rasterize of the GeoPackage action area) vs area_analysis."""
import os, sys, json, numpy as np, psycopg2, psycopg2.extras
from osgeo import gdal, ogr
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT + '/infra/api'); import area_analysis as AA
con = psycopg2.connect(service='rightwhale'); con.autocommit = True
def q(sql, p=()):
    with con.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as c: c.execute(sql, p); return [dict(r) for r in c.fetchall()] if c.description else []
H, W = 518, 408; GT = (-337000.0, 5000.0, 0.0, 1519000.0, 0.0, -5000.0)
src = ogr.Open(ROOT + '/Data/processed/rightwhale.gpkg'); lyr = src.GetLayerByName('action_area')
m = gdal.GetDriverByName('MEM').Create('', W, H, 1, gdal.GDT_Byte); m.SetGeoTransform(GT); m.SetProjection(lyr.GetSpatialRef().ExportToWkt())
gdal.RasterizeLayer(m, [1], lyr, burn_values=[1]); pipe = m.ReadAsArray().astype(bool)
cid = {(r['row'], r['col']): r['cell_id'] for r in q("SELECT cell_id, row, col FROM grid.cell")}
P = {cid[(r, c)] for r, c in zip(*np.nonzero(pipe))}
gj = q("SELECT ST_AsGeoJSON(web.polys(geom)) g FROM science.action_area")[0]['g']     # the pipeline's reference area (TEST-07)
A = {c for c, f in AA.cells(q, gj, centre=True, ocean_only=False) if f > 0}
risk = {r['cell_id']: r['value'] for r in q("""SELECT v.cell_id, v.value FROM grid.cell_value v JOIN grid.layer l USING (layer_id)
          WHERE l.variable='risk__risk_index' AND l.period='01'""")}
print('pipeline cells', len(P), '| area_analysis cells', len(A), '| only pipeline', len(P - A), '| only ours', len(A - P))
for k in sorted(P - A, key=lambda k: -risk.get(k, 0))[:6]: print('  only pipeline', k, 'risk Jan', risk.get(k))
for k in sorted(A - P, key=lambda k: -risk.get(k, 0))[:6]: print('  only ours', k, 'risk Jan', risk.get(k))
print('risk Jan pipeline-mask', round(sum(risk.get(k, 0) for k in P), 1), '| ours', round(sum(risk.get(k, 0) for k in A), 1))
