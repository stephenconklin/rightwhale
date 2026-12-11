"""Step 32. Create/refresh the analysis views (sql/02_views.sql) and compare them with the pipeline's result tables.
This is an independent check of the database: the views recompute results from grid.cell_value with exact polygon
intersections, while the pipeline used 10 x 10 supersampled cell fractions. PASS within 0.5 %, CLOSE within 2 %.
Verification mode (RW_VERIFY=1): read-only session; the views are NOT re-created, only compared (results to the CSV only)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import psycopg2, csv
os.environ.setdefault('PGSERVICEFILE', PROJ + '/infra/pg_service.conf')
VINTAGE = f'ais{AIS_YEAR}_duke{DUKE_VERSION}_glorys{GLORYS_EXT_END}_obis{OBIS_PULL}'
con = psycopg2.connect(service='rightwhale'); con.set_session(readonly=VERIFY, autocommit=True); cur = con.cursor()
if not VERIFY:
    cur.execute(open(PROJ + '/sql/02_views.sql').read().replace('{CA_ORDER_YEAR}', str(CA_ORDER_YEAR)))   # SQL-01
res = []


def comp(name, pairs):
    n = sum(1 for _, b in pairs if b)
    worst = max((abs(a - b) / max(abs(b), 1e-9) for a, b in pairs if b), default=0)
    # nothing compared (e.g. a vintage tag that matches no view rows) is a FAIL, not a PASS (PIPE-11)
    st = 'FAIL' if n == 0 else 'PASS' if worst <= 0.005 else 'CLOSE' if worst <= 0.02 else 'DIFF'
    res.append([time.strftime('%Y-%m-%d %H:%M'), 's32', 'view:' + name, st, f'{len(pairs)} values; max relative difference {worst:.4%}'])
    print(f'{st:5s} {name}: {len(pairs)} values; max rel diff {worst:.4%}')


q = lambda s, *a: (cur.execute(s, a), cur.fetchall())[1]
v = dict(q('SELECT month, risk_action_area FROM results.v_risk_monthly_action_area WHERE vintage=%s', VINTAGE))
t = q('SELECT month, risk_index_action_area FROM results.risk_index_monthly_action_area')
comp('risk_monthly_action_area', [(v[int(m)], r) for m, r in t if int(m) in v])
v = dict(q('SELECT month, expected_whales FROM results.v_whales_monthly_action_area WHERE vintage=%s', VINTAGE))
cols = [r[0] for r in q("SELECT column_name FROM information_schema.columns WHERE table_schema='results' AND table_name='action_area_monthly_abundance_2010_2019'")]
wcol = next(c for c in cols if 'whale' in c or 'animals' in c or 'abundance' in c or c.startswith('expected'))
t = q(f'SELECT month, {wcol} FROM results.action_area_monthly_abundance_2010_2019')
comp('whales_monthly_action_area', [(v[int(m)], r) for m, r in t if int(m) in v])
v = {(e, m, u): w for e, m, u, w in q('SELECT density_era, month, unit, expected_whales FROM results.v_whales_by_ch_unit WHERE vintage=%s', VINTAGE)}
lab = {'US Unit 1 (NE foraging)': 'Unit 1 Northeastern U.S. Foraging Area', 'US Unit 2 (SE calving)': 'Unit 2 Southeastern U.S. Calving Area',
       'CA Grand Manan Basin': 'Grand Manan Basin (Bassin)', 'CA Roseway Basin': 'Roseway Basin (Bassin)'}
t = q('SELECT density_era, month, ch_unit, expected_whales FROM results.critical_habitat_monthly_whales_traffic WHERE expected_whales IS NOT NULL')
comp('whales_by_ch_unit', [(v.get((e, int(m), lab[u]), 0), w) for e, m, u, w in t if w and w > 0.5])
v = dict(q('SELECT month, risk_monthly_traffic FROM results.v_risk_traffic_comparison_action_area WHERE vintage=%s', VINTAGE))
t = q('SELECT month, risk_action_area_monthly_traffic FROM results.risk_monthly_traffic__risk_monthly_traffic_summary')
comp('risk_monthly_traffic_action_area', [(v[int(m)], r) for m, r in t if int(m) in v])
# Gulf of St. Lawrence sightings by zone class: view vs s16 ('all' row; same box, precedence and 2015+; SQL-01)
v = dict(q('SELECT zone_class, sightings FROM results.v_gsl_sightings_by_zone_class'))
t = q("SELECT in_restricted_area, in_dynamic_shipping_zone, in_sma_not_dsz, in_static_only FROM results.speedzones__gsl_sightings_by_zone_2015_2026 WHERE month::text = 'all'")
if t: comp('gsl_sightings_by_zone_class', [(float(v.get(k, 0)), float(x)) for k, x in zip(('restricted', 'dynamic', 'seasonal', 'static'), t[0])])
with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh: csv.writer(fh).writerows(res)
if not VERIFY:
    cur.executemany('INSERT INTO catalog.verification (checked, step, output, status, detail) VALUES (now(),%s,%s,%s,%s)', [r[1:] for r in res])
con.close()
