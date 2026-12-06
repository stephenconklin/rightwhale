"""Diagnose: pipeline risk CSV vs the risk raster files vs the database layer (January, action area by cell centre)."""
import os, numpy as np
from osgeo import gdal, ogr
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
H, W = 518, 408; GT = (-337000.0, 5000.0, 0.0, 1519000.0, 0.0, -5000.0)
src = ogr.Open(ROOT + '/Data/processed/rightwhale.gpkg'); lyr = src.GetLayerByName('action_area')
m = gdal.GetDriverByName('MEM').Create('', W, H, 1, gdal.GDT_Byte); m.SetGeoTransform(GT); m.SetProjection(lyr.GetSpatialRef().ExportToWkt())
gdal.RasterizeLayer(m, [1], lyr, burn_values=[1]); aa = m.ReadAsArray().astype(bool)
def rd(p):
    d = gdal.Open(p); a = d.GetRasterBand(1).ReadAsArray().astype(np.float64); nd = d.GetRasterBand(1).GetNoDataValue()
    if nd is not None: a[a == nd] = np.nan
    return a
r = rd(ROOT + '/Data/processed/risk/risk_index_month01.tif')
dk = rd(ROOT + '/Data/raw/duke_narw/Rasters/2010-2019/NARW_v12.2_2010_2019_density_month01.img'); dk[(dk < -1e30)] = np.nan
ais = rd(ROOT + '/Data/processed/ais_2025_mean_transits_5km.tif')
print('risk tif Jan, action area:', round(np.nansum(r[aa]), 2))
print('recomputed d*0.25*nan_to_num(ais):', round(np.nansum((dk * 0.25 * np.nan_to_num(ais))[aa]), 2))
print('cells with risk but NaN AIS in AA:', int((np.isfinite(dk) & ~np.isfinite(ais) & aa).sum()))
import csv
for f in ('risk_index_monthly_action_area.csv',):
    print(f, next(csv.DictReader(open(ROOT + '/Data/processed/' + f))))
print('tif mtime', os.path.getmtime(ROOT + '/Data/processed/risk/risk_index_month01.tif'), 'csv mtime', os.path.getmtime(ROOT + '/Data/processed/risk_index_monthly_action_area.csv'))
