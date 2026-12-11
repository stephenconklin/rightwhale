"""Step 02. Mock action area and monthly expected whales inside it (Duke NARW v12.2, 2010-2019 era).
Action area: lon/lat box -71.3, 40.4, -68.5, 42.8 (Massachusetts Bay to Southern New England), each side densified
to 50 vertices so it stays a true lon/lat box after projection to CetMap_NA.
Expected whales = sum over cells whose centre falls in the area of density (animals / 100 km2) / 100 x 25 km2.
Outputs: rightwhale.gpkg:action_area; action_area_monthly_abundance_2010_2019.csv"""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())

BOX = (-71.3, 40.4, -68.5, 42.8)
x0, y0, x1, y1 = BOX; n = 50
ring = ([QgsPointXY(x0 + (x1 - x0) * i / n, y0) for i in range(n)] + [QgsPointXY(x1, y0 + (y1 - y0) * i / n) for i in range(n)] +
        [QgsPointXY(x1 - (x1 - x0) * i / n, y1) for i in range(n)] + [QgsPointXY(x0, y1 - (y1 - y0) * i / n) for i in range(n)])
g = QgsGeometry.fromPolygonXY([ring]); gp = QgsGeometry(g); gp.transform(tr(WGS84, CETMAP))
area = gp.area() / 1e6
lay = memory_layer('Polygon', WGS84, [('name', str), ('extent_wgs84', str), ('rationale', str), ('area_km2', float), ('created', str)])
add_features(lay, [(g, ['Mock action area: Massachusetts Bay to Southern New England', '-71.3,40.4,-68.5,42.8',
                        'Holds 55-71% of modeled NARW Jan-May (Duke v12.2, 2010-2019); contains CH Unit 1 (part), Boston TSS (2007 shift), '
                        'Nantucket-Ambrose TSS, Cape Cod Bay SMA, SNE wind leases', area, '2026/12/04'])])
write_layer(lay, 'action_area')
log(f'action area {area:,.1f} km2')

inside = cell_centres(GPKG, 'action_area')
K = CELL_KM2 / 100.0
rows = []
for m in range(1, 13):
    d, lo, hi = duke('density', m=m), duke('5_percent', m=m), duke('95_percent', m=m)
    aa = np.nansum(d[inside]) * K; tot = np.nansum(d) * K
    rows.append([m, round(aa, 1), round(np.nansum(lo[inside]) * K, 1), round(np.nansum(hi[inside]) * K, 1), round(tot, 1),
                 round(100 * aa / tot, 1), int(inside.sum())])  # all cells whose centre is inside (land cells included; their density is NoData/0)
write_csv(PROC + '/action_area_monthly_abundance_2010_2019.csv',
          ['month', 'expected_animals_mean', 'sum_of_cell_5pct', 'sum_of_cell_95pct', 'model_total_mean', 'pct_of_model_total', 'n_cells_5km'], rows)
log('April expected whales in action area:', rows[3][1])
