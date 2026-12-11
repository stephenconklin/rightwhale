"""Step 00. Register the two project coordinate reference systems and set the project CRS.
CetMap_NA = the Duke MGEL model's Albers Equal Area (analysis CRS; density is never resampled).
NARW range LAEA = Lambert azimuthal equal-area centred on the western North Atlantic (range-wide maps).
Run first in a fresh QGIS profile; rw_common creates the user CRSs if they are missing."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())

# the Duke raster carries the definition; check our PROJ string reproduces it
duke_srs = osr.SpatialReference(GRID_WKT); ours = osr.SpatialReference(); ours.ImportFromProj4(CETMAP_P4)
assert duke_srs.IsSame(ours), 'CetMap_NA PROJ string does not match the Duke raster CRS'
PRJ.setCrs(CETMAP)
log('project CRS:', PRJ.crs().description(), CETMAP.authid(), '| range CRS:', LAEA.description(), LAEA.authid())
