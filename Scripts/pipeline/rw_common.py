"""Shared settings and helpers for the RightWhale pipeline (run inside QGIS 4.4 Python).

Every pipeline script starts with:
    exec(open(PIPE + '/rw_common.py').read())
Verification mode: set os.environ['RW_VERIFY'] = '1' before exec. Outputs then go to Data/_verify/processed/
(and Data/_verify/processed/rightwhale.gpkg) instead of Data/processed/, while inputs from earlier steps are
still read from Data/processed/. Scripts/pipeline/verify_outputs.py compares the two trees.
"""
import os, csv, json, math, time, subprocess
import numpy as np
from osgeo import gdal, ogr, osr
from qgis.core import (QgsProject, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsVectorLayer, QgsFeature,
                       QgsGeometry, QgsField, QgsFields, QgsPointXY, QgsRectangle, QgsVectorFileWriter, Qgis,
                       QgsCoordinateTransformContext, QgsWkbTypes)
from qgis.PyQt.QtCore import QMetaType
gdal.UseExceptions(); ogr.UseExceptions()

PROJ = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/RightWhale'
PIPE = PROJ + '/Scripts/pipeline'
RAW = PROJ + '/Data/raw'
PROC_REAL = PROJ + '/Data/processed'
VERIFY = os.environ.get('RW_VERIFY') == '1'
PROC = PROJ + '/Data/_verify/processed' if VERIFY else PROC_REAL   # where this run writes
IN = PROC_REAL                                                      # where upstream inputs are read
GPKG = PROC + '/rightwhale.gpkg'
GPKG_IN = IN + '/rightwhale.gpkg'
os.makedirs(PROC, exist_ok=True)

# --- coordinate reference systems -------------------------------------------------------------
CETMAP_P4 = ('+proj=aea +lat_0=34 +lon_0=-78 +lat_1=27.3333333333333 +lat_2=40.6666666666667 '
             '+x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs')
LAEA_P4 = '+proj=laea +lat_0=45 +lon_0=-56.5 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs'
CETMAP_NAME = 'CetMap_NA (Duke MGEL Albers Equal Area)'
LAEA_NAME = 'NARW range LAEA (lat0 45, lon0 -56.5)'
WGS84 = QgsCoordinateReferenceSystem('EPSG:4326')


def user_crs(name, p4):
    """Return the QGIS user CRS with this name, creating it if needed (USER:100000 / 100001 on the project machine)."""
    from qgis.core import QgsApplication
    reg = QgsApplication.coordinateReferenceSystemRegistry()
    for d in reg.userCrsList():
        if d.name == name:
            c = QgsCoordinateReferenceSystem(f'USER:{d.id}')
            if c.isValid(): return c
    crs = QgsCoordinateReferenceSystem.fromProj(p4)
    sid = reg.addUserCrs(crs, name, Qgis.CrsDefinitionFormat.Proj)
    c = QgsCoordinateReferenceSystem(f'USER:{sid}') if sid and sid > 0 else crs
    # headless runs (rw.sh) may not see the profile's user CRS database: fall back to the PROJ definition itself
    return c if c.isValid() else crs


CETMAP = user_crs(CETMAP_NAME, CETMAP_P4)
LAEA = user_crs(LAEA_NAME, LAEA_P4)
PRJ = QgsProject.instance()


def tr(src, dst):
    return QgsCoordinateTransform(src, dst, PRJ)


# --- Duke 5 km grid ----------------------------------------------------------------------------
exec(open(PIPE + '/rw_config.py').read())   # data versions: DUKE_VERSION, AIS_YEAR, ... and F(key) file names
DUKE = RAW + '/' + F('duke_raster')
ERAS = {'2010-2019': '2010_2019', '2003-2009': '2003_2009', '2003-2019': '2003_2019'}
_ref = gdal.Open(DUKE.format(era='2010-2019', eraf='2010_2019', stat='density', m=1))
GT = _ref.GetGeoTransform(); W, H = _ref.RasterXSize, _ref.RasterYSize; GRID_WKT = _ref.GetProjection()
_ref = None
CELL_KM2 = 25.0


def duke(stat, era='2010-2019', m=1):
    """Duke raster as float64 with NoData (about -3.4e38) as NaN. stat: density, standard_error, cv, 5_percent, 95_percent."""
    d = gdal.Open(DUKE.format(era=era, eraf=ERAS[era], stat=stat, m=m))
    a = d.GetRasterBand(1).ReadAsArray().astype(np.float64); d = None
    a[(a < -1e30) | ~np.isfinite(a)] = np.nan
    return a


def read(path, band=1, nodata_to_nan=True):
    d = gdal.Open(path); b = d.GetRasterBand(band); a = b.ReadAsArray().astype(np.float64); nd = b.GetNoDataValue(); d = None
    if nodata_to_nan:
        if nd is not None:
            a[a == nd] = np.nan
        a[(a < -1e30) | ~np.isfinite(a)] = np.nan
    return a


def write_tif(path, arr, gt=None, wkt=None, nodata=-9999.0, dtype=gdal.GDT_Float32, band_names=None):
    """Write one or more bands (2-D array or list of arrays); NaN becomes nodata."""
    arrs = arr if isinstance(arr, (list, tuple)) else [arr]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    o = gdal.GetDriverByName('GTiff').Create(path, arrs[0].shape[1], arrs[0].shape[0], len(arrs), dtype, ['COMPRESS=DEFLATE'])
    o.SetGeoTransform(gt or GT); o.SetProjection(wkt or GRID_WKT)
    for i, a in enumerate(arrs, 1):
        b = o.GetRasterBand(i)
        if nodata is not None:
            b.SetNoDataValue(nodata); a = np.where(np.isfinite(a), a, nodata)
        b.WriteArray(a)
        if band_names: b.SetDescription(band_names[i - 1])
    o = None
    return path


def mem_grid(sub=1, dtype=gdal.GDT_Byte):
    m = gdal.GetDriverByName('MEM').Create('', W * sub, H * sub, 1, dtype)
    m.SetGeoTransform((GT[0], GT[1] / sub, 0, GT[3], 0, GT[5] / sub)); m.SetProjection(GRID_WKT)
    return m


def cell_fraction(gpkg, layer, where=None, sub=10):
    """Fraction (0-1) of each 5 km cell covered by the layer's polygons, by sub x sub supersampled rasterization."""
    src = ogr.Open(gpkg); lyr = src.GetLayerByName(layer); lyr.SetAttributeFilter(where)
    m = mem_grid(sub); gdal.RasterizeLayer(m, [1], lyr, burn_values=[1])
    a = m.ReadAsArray().astype(np.float64).reshape(H, sub, W, sub).mean(axis=(1, 3)); src = None
    return a


def cell_centres(gpkg, layer, where=None):
    """1 where the cell centre is inside the layer's polygons (GDAL default rasterization)."""
    src = ogr.Open(gpkg); lyr = src.GetLayerByName(layer); lyr.SetAttributeFilter(where)
    m = mem_grid(1); gdal.RasterizeLayer(m, [1], lyr, burn_values=[1]); a = m.ReadAsArray().astype(bool); src = None
    return a


def cell_lonlat():
    """Longitude and latitude of every 5 km cell centre."""
    xs = GT[0] + (np.arange(W) + 0.5) * GT[1]; ys = GT[3] + (np.arange(H) + 0.5) * GT[5]
    X, Y = np.meshgrid(xs, ys)
    import pyproj
    t = pyproj.Transformer.from_crs(CETMAP_P4, 'EPSG:4326', always_xy=True)
    lon, lat = t.transform(X, Y)
    return lon, lat


# --- vectors -----------------------------------------------------------------------------------
QT = {str: QMetaType.Type.QString, int: QMetaType.Type.Int, float: QMetaType.Type.Double}


def memory_layer(geom, crs, fields):
    """fields: list of (name, python type)."""
    lay = QgsVectorLayer(f'{geom}?crs={crs.authid() or "EPSG:4326"}', 'm', 'memory')
    lay.setCrs(crs)
    lay.dataProvider().addAttributes([QgsField(n, QT[t]) for n, t in fields]); lay.updateFields()
    return lay


def add_features(lay, rows):
    """rows: list of (QgsGeometry, [attribute values])."""
    feats = []
    for g, attrs in rows:
        f = QgsFeature(lay.fields()); f.setGeometry(g); f.setAttributes(attrs); feats.append(f)
    lay.dataProvider().addFeatures(feats)
    return lay


def write_layer(lay, name, gpkg=None, dst_crs=None):
    o = QgsVectorFileWriter.SaveVectorOptions(); o.driverName = 'GPKG'; o.layerName = name
    o.actionOnExistingFile = (QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
                              if os.path.exists(gpkg or GPKG) else QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile)
    o.ct = tr(lay.crs(), dst_crs or CETMAP)
    err = QgsVectorFileWriter.writeAsVectorFormatV3(lay, gpkg or GPKG, PRJ.transformContext(), o)
    if err[0] != QgsVectorFileWriter.WriterError.NoError:
        raise RuntimeError(err)
    return name


def load(gpkg, layer):
    lay = QgsVectorLayer(f'{gpkg}|layername={layer}', layer, 'ogr')
    if not lay.isValid():
        raise FileNotFoundError(f'{gpkg}:{layer}')
    return lay


def write_csv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(header); w.writerows(rows)
    return path


# --- web -----------------------------------------------------------------------------------------
def curl(url, out=None, timeout=120, binary=False):
    """Fetch with curl (follows redirects, gzip). Returns text (or bytes) when out is None, else the output path."""
    cmd = ['curl', '-sS', '-g', '-L', '--compressed', '-A', 'Mozilla/5.0', '--retry', '3', '--max-time', str(timeout)]
    if out:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        r = subprocess.run(cmd + ['-o', out, url], capture_output=True)
        if r.returncode != 0:
            raise IOError(f'{url}: {r.stderr.decode()[:200]}')
        return out
    r = subprocess.run(cmd + [url], capture_output=True)
    if r.returncode != 0:
        raise IOError(f'{url}: {r.stderr.decode()[:200]}')
    return r.stdout if binary else r.stdout.decode('utf-8', 'replace')


def arcgis_query_geojson(layer_url, where='1=1', bbox=None, out=None, page=2000):
    """Page through an ArcGIS FeatureServer/MapServer layer query and return a GeoJSON FeatureCollection (WGS84)."""
    feats, off = [], 0
    while True:
        q = f'{layer_url}/query?where={where}&outFields=*&outSR=4326&f=geojson&resultOffset={off}&resultRecordCount={page}'
        if bbox:
            q += f'&geometry={",".join(map(str, bbox))}&geometryType=esriGeometryEnvelope&inSR=4326&spatialRel=esriSpatialRelIntersects'
        j = json.loads(curl(q.replace(' ', '%20')))
        fs = j.get('features', [])
        feats += fs
        if len(fs) < page or not j.get('properties', {}).get('exceededTransferLimit', len(fs) == page):
            break
        off += page
    fc = {'type': 'FeatureCollection', 'features': feats}
    if out:
        os.makedirs(os.path.dirname(out), exist_ok=True); json.dump(fc, open(out, 'w'))
    return fc


def log(*a):
    s = time.strftime('%H:%M:%S ') + ' '.join(map(str, a))
    print(s, flush=True)
