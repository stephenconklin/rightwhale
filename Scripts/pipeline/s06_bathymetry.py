"""Step 06. GEBCO 2026 bathymetry products: basemaps, 5 km habitat covariates and depth contours.
Inputs (Data/raw/gebco/, from the download.gebco.net subset app, see s01_download_sources.py):
  gebco_2026_n48.0_s22.0_w-82.5_e-56.0_geotiff.tif   (U.S. Atlantic)
  gebco_2026_n52.0_s47.9_w-72.0_e-52.0_geotiff.tif   (Gulf of St. Lawrence)
  range_n72_s15_w-103_e-10/gebco_2026_n72.0_s15.0_w-103.0_e-10.0_geotiff.tif   (range-wide)
Products:
  covariates/gebco2026_elev_500m_cetmap.tif      U.S. tile, bilinear, Duke extent at 500 m (10 x 10 per Duke cell)
  covariates/gebco2026_slope_deg_500m.tif        slope (degrees) of the above
  covariates/gebco2026_hillshade_500m.tif        multidirectional hillshade, z = 3
  covariates/gebco2026_elev_500m_cetmap_ext.tif, _hillshade_500m_ext.tif   U.S. + Gulf mosaic (VRT), bilinear (superseded by ext2)
  covariates/gebco2026_elev_500m_cetmap_ext2.tif, _hillshade_500m_ext2.tif seamless regional basemap: range-wide subset,
                                                  average to 500 m over 85-50 W, 21-53 N
  covariates/gebco2026_elev_1km_range_laea.tif, _hillshade_1km_range_laea.tif  range-wide, average to 1 km in NARW range LAEA
                                                  over 103-10 W, 15-72 N; hillshade z = 8
  covariates/cov_depth_m_5km.tif, cov_slope_deg_5km.tif   500 m elevation and slope averaged to the Duke 5 km grid
  covariates/cov_dist_shelfbreak200_km_5km.tif   distance (km) to the 200 m isobath on the 5 km grid: deep cells (< -200 m)
                                                  negative = distance to the nearest cell shallower than 200 m; shallower
                                                  cells positive = distance to the nearest deep cell; land NoData (GDAL proximity)
  Note: the 500 m U.S. grid (and so the 5 km covariates and contours), ext2 and the 1 km range grids use the exact transformer
  (errorThreshold=0; the 500 m grid since 2026-12-06, code review PIPE-27). The first pass used GDAL's default
  approximate transformer (0.125 px), whose result depends on internal warp chunking; the two differ by ~0.5 m on average
  and up to ~30 m on steep slopes. Both are display basemaps; the 1 km grid also gives the >150 m depth mask for the
  Gulf of Maine temperature region (step 10 / temperature_trend.py).
  rightwhale.gpkg:ref_depth_contours             -50, -100, -200, -1000, -2000, -3000, -4000 m from the 500 m elevation
                                                  (ContourGenerateEx; all pieces kept)"""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())

GB = RAW + '/gebco/'
US = GB + 'gebco_2026_n48.0_s22.0_w-82.5_e-56.0_geotiff.tif'
GSL = GB + 'gebco_2026_n52.0_s47.9_w-72.0_e-52.0_geotiff.tif'
RANGE = GB + 'range_n72_s15_w-103_e-10/gebco_2026_n72.0_s15.0_w-103.0_e-10.0_geotiff.tif'
# the GEBCO zips (GEBCO_04_Dec_2026_*.zip) are kept as received; s01 extracted the GeoTIFFs above from them
C = PROC + '/covariates/'; os.makedirs(C, exist_ok=True)
VRT = C + 'gebco_2026_mosaic.vrt'    # derived: written with the outputs, never into Data/raw (PIPE-27)
gdal.BuildVRT(VRT, [US, GSL])
DUKE_BOUNDS = (GT[0], GT[3] + GT[5] * H, GT[0] + GT[1] * W, GT[3])
co = ['COMPRESS=DEFLATE', 'TILED=YES', 'BIGTIFF=IF_SAFER']


def hillshade(src, dst, z):
    gdal.DEMProcessing(dst, src, 'hillshade', multiDirectional=True, zFactor=z, computeEdges=True, creationOptions=co)


# U.S. 500 m on the Duke extent
e500 = C + 'gebco2026_elev_500m_cetmap.tif'
gdal.Warp(e500, US, dstSRS=GRID_WKT, outputBounds=DUKE_BOUNDS, xRes=500, yRes=500, resampleAlg='bilinear', errorThreshold=0,
          outputType=gdal.GDT_Float32, dstNodata=-32767, creationOptions=co)   # exact transformer: reproducible (PIPE-27)
gdal.DEMProcessing(C + 'gebco2026_slope_deg_500m.tif', e500, 'slope', computeEdges=True, creationOptions=co)
hillshade(e500, C + 'gebco2026_hillshade_500m.tif', 3)
# mosaic (U.S. + Gulf of St. Lawrence), default extent
gdal.Warp(C + 'gebco2026_elev_500m_cetmap_ext.tif', VRT, dstSRS=GRID_WKT, xRes=500, yRes=500, resampleAlg='bilinear',
          outputType=gdal.GDT_Float32, dstNodata=-32767, creationOptions=co)
hillshade(C + 'gebco2026_elev_500m_cetmap_ext.tif', C + 'gebco2026_hillshade_500m_ext.tif', 3)
# seamless regional basemap from the range-wide subset
gdal.Warp(C + 'gebco2026_elev_500m_cetmap_ext2.tif', RANGE, dstSRS=GRID_WKT, outputBounds=(-85, 21, -50, 53), outputBoundsSRS='EPSG:4326',
          xRes=500, yRes=500, resampleAlg='average', errorThreshold=0, outputType=gdal.GDT_Float32, dstNodata=-32767, creationOptions=co)
hillshade(C + 'gebco2026_elev_500m_cetmap_ext2.tif', C + 'gebco2026_hillshade_500m_ext2.tif', 3)
# range-wide 1 km in the range LAEA
laea_wkt = osr.SpatialReference(); laea_wkt.ImportFromProj4(LAEA_P4)
gdal.Warp(C + 'gebco2026_elev_1km_range_laea.tif', RANGE, dstSRS=laea_wkt.ExportToWkt(), outputBounds=(-103, 15, -10, 72), outputBoundsSRS='EPSG:4326',
          xRes=1000, yRes=1000, resampleAlg='average', errorThreshold=0, outputType=gdal.GDT_Float32, dstNodata=-99999, creationOptions=co)
hillshade(C + 'gebco2026_elev_1km_range_laea.tif', C + 'gebco2026_hillshade_1km_range_laea.tif', 8)
log('basemaps done')

# 5 km covariates on the Duke grid
for src, dst in ((e500, 'cov_depth_m_5km.tif'), (C + 'gebco2026_slope_deg_500m.tif', 'cov_slope_deg_5km.tif')):
    gdal.Warp(C + dst, src, dstSRS=GRID_WKT, outputBounds=DUKE_BOUNDS, width=W, height=H, resampleAlg='average',
              outputType=gdal.GDT_Float32, dstNodata=-9999, creationOptions=['COMPRESS=DEFLATE'])
dep = read(C + 'cov_depth_m_5km.tif'); deep = dep < -200
mem = gdal.GetDriverByName('MEM')
def proximity(target):
    s = mem.Create('', W, H, 1, gdal.GDT_Byte); s.SetGeoTransform(GT); s.GetRasterBand(1).WriteArray(target.astype(np.uint8))
    o = mem.Create('', W, H, 1, gdal.GDT_Float32); o.SetGeoTransform(GT)
    gdal.ComputeProximity(s.GetRasterBand(1), o.GetRasterBand(1), ['VALUES=1', 'DISTUNITS=GEO'])
    return o.ReadAsArray().astype(np.float64) / 1000.0
dist = np.where(deep, -proximity(~deep), proximity(deep))
write_tif(C + 'cov_dist_shelfbreak200_km_5km.tif', np.where(dep >= 0, np.nan, dist))
log('5 km covariates done')

# depth contours from the 500 m elevation
src = gdal.Open(e500); band = src.GetRasterBand(1)
mds = ogr.GetDriverByName('Memory').CreateDataSource('c')
lyr = mds.CreateLayer('ref_depth_contours', srs=osr.SpatialReference(src.GetProjection()), geom_type=ogr.wkbLineString)
lyr.CreateField(ogr.FieldDefn('id', ogr.OFTInteger)); lyr.CreateField(ogr.FieldDefn('elev_m', ogr.OFTReal))
gdal.ContourGenerateEx(band, lyr, options=['FIXED_LEVELS=-4000,-3000,-2000,-1000,-200,-100,-50', 'ID_FIELD=0', 'ELEV_FIELD=1'])
out = ogr.Open(GPKG, 1) if os.path.exists(GPKG) else ogr.GetDriverByName('GPKG').CreateDataSource(GPKG)
if out.GetLayerByName('ref_depth_contours') is not None: out.DeleteLayer('ref_depth_contours')
out.CopyLayer(lyr, 'ref_depth_contours'); n = lyr.GetFeatureCount(); out = None; src = None
log('contours', n)
