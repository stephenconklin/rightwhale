"""Step 07c. DFO / Transport Canada NW Atlantic AIS vessel density (vessels per day, monthly, 1 km Canada Albers NAD83)
averaged onto the Duke 5 km grid. Replaces point sampling (s07a/s07b) as the source of Canadian traffic for s07.
Input: Data/raw/dfo_ais/tif_<year>/TIF_for_Download_Albers/ALL_VPD_<MONTH>_<year>.tif, from open.canada.ca dataset
"Vessel Density Mapping of <year> AIS Data in the Northwest Atlantic" (2025: eac8e835-e7c8-450d-96b0-ff42d416c815,
TIF_for_Download_Albers_2025.zip; Open Government Licence - Canada). s01 lists the download.
Method: gdal.Warp average (NoData -9999 ignored), exact transformer (errorThreshold=0), to the Duke CetMap_NA 5 km grid.
A 5 km cell holds 25 one-km cells, so the value is the mean vessels/day over the cell's valid 1 km cells.
Outputs: dfo_ais/dfo_ais_<year>_vpd_month01..12.tif and dfo_ais_<year>_vpd_annual.tif (from ALL_VPD_<year>.tif)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import numpy as np
MONTHS = ['JANUARY', 'FEBRUARY', 'MARCH', 'APRIL', 'MAY', 'JUNE', 'JULY', 'AUGUST', 'SEPTEMBER', 'OCTOBER', 'NOVEMBER', 'DECEMBER']
SRC = RAW + f'/dfo_ais/tif_{DFO_AIS_YEAR}/TIF_for_Download_Albers/'
OUTD = PROC + '/dfo_ais/'; os.makedirs(OUTD, exist_ok=True)
xmin, ymax = GT[0], GT[3]; xmax, ymin = GT[0] + W * GT[1], GT[3] + H * GT[5]


def warp(src, dst):
    ds = gdal.Warp(dst, src, format='GTiff', dstSRS=GRID_WKT, outputBounds=(xmin, ymin, xmax, ymax), width=W, height=H,
                   resampleAlg='average', srcNodata=-9999, dstNodata=-9999, errorThreshold=0, overviewLevel='NONE',
                   creationOptions=['COMPRESS=DEFLATE'])
    a = ds.GetRasterBand(1).ReadAsArray(); ds = None
    v = a[a != -9999]
    return v.size, float(v.mean()) if v.size else float('nan')


rows = []
for m, name in enumerate(MONTHS, 1):
    n, mean = warp(SRC + f'ALL_VPD_{name}_{DFO_AIS_YEAR}.tif', OUTD + f'dfo_ais_{DFO_AIS_YEAR}_vpd_month{m:02d}.tif')
    rows.append([m, n, round(mean, 4)])
n, mean = warp(SRC + f'ALL_VPD_{DFO_AIS_YEAR}.tif', OUTD + f'dfo_ais_{DFO_AIS_YEAR}_vpd_annual.tif'); rows.append(['annual', n, round(mean, 4)])
write_csv(OUTD + f'dfo_ais_{DFO_AIS_YEAR}_vpd_5km_summary.csv', ['month', 'valid_5km_cells', 'mean_vessels_per_day'], rows)
log('DFO AIS 5 km:', rows[3], rows[7], rows[-1])
