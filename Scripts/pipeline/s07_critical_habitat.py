"""Step 07. U.S. + Canadian right whale critical habitat: merged layer, monthly whales and traffic per unit, sightings by era.
Inputs: NOAA 2016 critical habitat shapefile (Units 1-2, 81 FR 4837); DFO SARA critical habitat 2024 (Grand Manan, Roseway;
SOR/2017-262); Duke density 2003-2009 and 2010-2019; U.S. AIS transits (step 03); DFO/Transport Canada AIS vessel density
2025: the DFO monthly GeoTIFFs averaged to 5 km (s07c) when present (USE_RASTER; the usual case since 2026-12-05, recorded in
critical_habitat_dfo_ais_source.txt), else the points sampled by s07a/s07b (Data/raw/dfo_ais/dfo_ais_2025_identify_samples.csv); OBIS records.
Per unit and month: pct_area_modeled = share of the unit's area (10 x 10 supersampled cell fractions) in cells the Duke model
predicts that month; expected_whales = sum(density / 100 x 25 x fraction) (blank if not modeled); U.S. AIS = fraction-weighted
mean transits (U.S. units only); DFO AIS = mean vessels/day of the unit's cells (raster) or sampled points (blank if no data there);
exposure = sum over cells of (expected whales in the cell x mean DFO vessels/day at that cell's points), i.e. the
spatial overlap within the unit, not unit whales x unit traffic.
Sightings: OBIS records de-duplicated on lon/lat rounded to 3 decimals + full eventDate string; eras 1990-2009 and 2010-2026; share of all
de-duplicated records in that era. The Gulf of St. Lawrence box (66.5-60 W, 45.5-50 N) is shown for comparison.
Outputs: rightwhale.gpkg:narw_critical_habitat_us_ca; critical_habitat_monthly_whales_traffic.csv;
critical_habitat_obis_sightings_by_era.csv"""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())

# ---- merged critical habitat ----
lay = memory_layer('MultiPolygon', WGS84, [('unit', str), ('country', str), ('jurisdiction', str), ('legal_basis', str),
                                           ('function', str), ('area_km2', float), ('source', str)])
to_cet = tr(WGS84, CETMAP)
def area(g):
    g2 = QgsGeometry(g); g2.transform(to_cet); return g2.area() / 1e6
rows = []
us = QgsVectorLayer(RAW + '/critical_habitat/WhaleNorthAtlanticRight_20160127.shp', 'us', 'ogr')
FN = {'Unit 1 Northeastern U.S. Foraging Area': 'Foraging (spring-summer)', 'Unit 2 Southeastern U.S. Calving Area': 'Calving (Nov-Apr)'}
for f in us.getFeatures():
    g = QgsGeometry(f.geometry()); g.convertToMultiType()
    rows.append((g, [f['UNIT'], 'USA', 'NOAA Fisheries (ESA)', '50 CFR 226.203; 81 FR 4837 (effective 2016-02-26)', FN[f['UNIT']], area(g),
                     'NOAA GARFO/SERO shapefile 2016-01-27']))
ca = QgsVectorLayer(RAW + '/critical_habitat/dfo_narw_critical_habitat_2024.geojson', 'ca', 'ogr')
for f in ca.getFeatures():
    g = QgsGeometry(f.geometry()); g.convertToMultiType()
    rows.append((g, [f['Waterbody'], 'Canada', 'Fisheries and Oceans Canada (SARA)',
                     'SARA s.58 Critical Habitat Order SOR/2017-262; Recovery Strategy (amended 2014)',
                     'Summer-fall foraging, calf nursing, socializing', area(g), 'DFO SARA Critical Habitat 2024 (egisp.dfo-mpo.gc.ca)']))
add_features(lay, rows); write_layer(lay, 'narw_critical_habitat_us_ca')
log('critical habitat units:', [(r[1][0], round(r[1][5], 1)) for r in rows])

# ---- monthly whales and traffic ----
UNITS = [('Unit 1 Northeastern U.S. Foraging Area', 'US Unit 1 (NE foraging)'), ('Unit 2 Southeastern U.S. Calving Area', 'US Unit 2 (SE calving)'),
         ('Grand Manan Basin (Bassin)', 'CA Grand Manan Basin'), ('Roseway Basin (Bassin)', 'CA Roseway Basin')]
frac = {u: cell_fraction(GPKG, 'narw_critical_habitat_us_ca', f"unit = '{u}'") for u, _ in UNITS}
ais = np.nan_to_num(read(IN + '/' + F('ais_5km')))
S = RAW + '/' + F('dfo_samples')
NPTS = sum(1 for _ in open(RAW + '/' + F('dfo_points'))) - 1
dfo = {u: {m: [] for m in range(1, 13)} for u, _ in UNITS}
dfo_cell = {u: {m: {} for m in range(1, 13)} for u, _ in UNITS}     # (row, col) -> list of point values
# Canadian traffic source, in order of preference: (1) DFO monthly rasters averaged to 5 km (s07c), (2) point samples (s07b),
# (3) the previous table's values. The source used is logged and written to critical_habitat_dfo_ais_source.txt.
R7 = [IN + f'/dfo_ais/dfo_ais_{DFO_AIS_YEAR}_vpd_month{m:02d}.tif' for m in range(1, 13)]
USE_RASTER = all(os.path.exists(p) for p in R7)
VPD = {m: read(R7[m - 1]) for m in range(1, 13)} if USE_RASTER else None
complete = (not USE_RASTER) and os.path.exists(S) and sum(1 for _ in open(S)) - 1 >= NPTS
if USE_RASTER:
    DFO_PREV = None
    log('DFO traffic source: monthly rasters averaged to 5 km (s07c)')
elif complete:
    for r in csv.DictReader(open(S)):
        for m in range(1, 13):
            v = r[f'm{m:02d}']
            if v not in ('', None):
                dfo[r['unit']][m].append(float(v))
                dfo_cell[r['unit']][m].setdefault((int(r['row']), int(r['col'])), []).append(float(v))
    DFO_PREV = None
else:
    # sampler (s07b) not finished, e.g. the DFO server was unreachable: keep the first-pass DFO values
    log(f'WARNING: DFO samples incomplete ({S}); reusing dfo_ais_{DFO_AIS_YEAR}_mean_vessels_per_day from the existing table')
    lab2unit = {label: u for u, label in UNITS}
    DFO_PREV = {(r['density_era'], int(r['month']), lab2unit[r['ch_unit']]): (r[f'dfo_ais_{DFO_AIS_YEAR}_mean_vessels_per_day'], r['exposure_whales_x_dfo_vessels_per_day'])
                for r in csv.DictReader(open(PROC_REAL + '/critical_habitat_monthly_whales_traffic.csv'))}
K = CELL_KM2 / 100.0
out = []
for era in ('2003-2009', '2010-2019'):
    for m in range(1, 13):
        d = duke('density', era, m); ok = np.isfinite(d)
        for u, label in UNITS:
            f = frac[u]; pm = 100 * (f * ok).sum() / f.sum()
            ew = (np.nan_to_num(d) * K * f).sum() if pm > 0 else None
            if USE_RASTER:
                v = VPD[m]; fw = f * np.isfinite(v)
                dv = (fw * np.nan_to_num(v)).sum() / fw.sum() if fw.sum() > 0 else None     # area-weighted mean vessels/day
                # exposure summed cell by cell: expected whales in the cell x the cell's mean vessels/day
                ex = (np.nan_to_num(d) * K * fw * np.nan_to_num(v)).sum() if fw.sum() > 0 else None
            elif DFO_PREV is None:
                dv = np.mean(dfo[u][m]) if dfo[u][m] else None
                # exposure summed cell by cell: expected whales in the cell x mean vessels/day at the cell's points
                ex = sum(np.nan_to_num(d[rc]) * K * f[rc] * np.mean(v) for rc, v in dfo_cell[u][m].items()) if dfo_cell[u][m] else None
            else:
                pv, pe = DFO_PREV[(era, m, u)]
                dv = float(pv) if pv != '' else None; ex = float(pe) if pe != '' else None
            ua = (ais * f).sum() / f.sum() if label.startswith('US') else None
            out.append([era, m, label, round(pm, 1), '' if ew is None else round(ew, 2), '' if dv is None else round(dv, 3),
                        '' if ua is None else round(ua, 2), '' if (ew is None or ex is None) else round(ex, 3),
                        int(round(f.sum() * CELL_KM2))])   # area from the cell fractions (km2)
open(PROC + '/critical_habitat_dfo_ais_source.txt', 'w').write('rasters (s07c)\n' if USE_RASTER else 'point samples (s07b)\n' if DFO_PREV is None else 'previous table (fallback)\n')
write_csv(PROC + '/critical_habitat_monthly_whales_traffic.csv',
          ['density_era', 'month', 'ch_unit', 'pct_area_modeled', 'expected_whales', f'dfo_ais_{DFO_AIS_YEAR}_mean_vessels_per_day',
           f'us_ais_{AIS_YEAR}_mean_transits_annual', 'exposure_whales_x_dfo_vessels_per_day', 'area_km2'], out)

# ---- sightings by era ----
seen, recs = set(), []
for r in csv.DictReader(open(RAW + '/' + F('obis'))):
    try: lon, lat, yr = float(r['decimalLongitude']), float(r['decimalLatitude']), int(float(r['date_year']))
    except (TypeError, ValueError): continue
    key = (round(lon, 3), round(lat, 3), r['eventDate'] or '')
    if key in seen: continue
    seen.add(key)
    if 1990 <= yr <= 2026: recs.append((lon, lat, '1990_2009' if yr <= 2009 else '2010_2026'))
tot = {e: sum(1 for x in recs if x[2] == e) for e in ('1990_2009', '2010_2026')}
geoms = {}
for f in load(GPKG, 'narw_critical_habitat_us_ca').getFeatures():
    g = QgsGeometry(f.geometry()); g.transform(tr(CETMAP, WGS84)); geoms[f['unit']] = g
srow = []
for u, _ in UNITS:
    g = geoms[u]; eng = g.constGet()
    cnt = {e: 0 for e in tot}
    bb = g.boundingBox()
    for lon, lat, e in recs:
        if bb.contains(QgsPointXY(lon, lat)) and g.intersects(QgsGeometry.fromPointXY(QgsPointXY(lon, lat))): cnt[e] += 1   # boundary points count
    srow.append([u, cnt['1990_2009'], cnt['2010_2026'], round(100 * cnt['1990_2009'] / tot['1990_2009'], 1), round(100 * cnt['2010_2026'] / tot['2010_2026'], 1)])
cnt = {e: sum(1 for lon, lat, ee in recs if ee == e and -66.5 <= lon <= -60 and 45.5 <= lat <= 50) for e in tot}
srow.append(['Gulf of St. Lawrence (box 66.5-60W, 45.5-50N; not critical habitat)', cnt['1990_2009'], cnt['2010_2026'],
             round(100 * cnt['1990_2009'] / tot['1990_2009'], 1), round(100 * cnt['2010_2026'] / tot['2010_2026'], 1)])
write_csv(PROC + '/critical_habitat_obis_sightings_by_era.csv',
          ['area', 'records_1990_2009', 'records_2010_2026', 'pct_of_all_1990_2009', 'pct_of_all_2010_2026'], srow)
log('sightings by era', srow, 'totals', tot)
