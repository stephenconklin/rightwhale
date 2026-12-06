"""Step 34. Apply sql/03_dashboard.sql (web-mercator grid geometry, Martin tile function, compliance view, cumulative
scenario function) and check it: the scenario with the pipeline's weights (1, 1, 0.3) must reproduce
results.cumulative__cumulative_index_monthly, and the tile function must return a tile for the action area."""
PIPE = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/RightWhale/Scripts/pipeline'
exec(open(PIPE + '/rw_common.py').read())
import psycopg2, csv, math
os.environ.setdefault('PGSERVICEFILE', PROJ + '/infra/pg_service.conf')
con = psycopg2.connect(service='rightwhale'); con.autocommit = True; cur = con.cursor()
cur.execute(open(PROJ + '/sql/03_dashboard.sql').read())
# read-only role for the API and Martin (password from infra/.env; grants re-applied because loads recreate tables)
envcfg = dict(l.strip().split('=', 1) for l in open(PROJ + '/infra/.env') if '=' in l)
if 'READER_PASSWORD' in envcfg:
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (envcfg['READER_USER'],))
    cur.execute(f"{'ALTER' if cur.fetchone() else 'CREATE'} ROLE {envcfg['READER_USER']} WITH LOGIN PASSWORD %s", (envcfg['READER_PASSWORD'],))
    for sch in ('catalog', 'reference', 'regulatory', 'science', 'obs', 'grid', 'results', 'web', 'public'):
        cur.execute(f"GRANT USAGE ON SCHEMA {sch} TO {envcfg['READER_USER']}; GRANT SELECT ON ALL TABLES IN SCHEMA {sch} TO {envcfg['READER_USER']}; "
                    f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA {sch} TO {envcfg['READER_USER']}")
    cur.execute(f"ALTER ROLE {envcfg['READER_USER']} SET default_transaction_read_only = on")
res = []
cur.execute('SELECT month, index_total FROM results.cumulative_scenario(1, 1, 0.3)'); sc = dict(cur.fetchall())
cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='results' AND table_name='cumulative__cumulative_index_monthly'")
cols = [r[0] for r in cur.fetchall()]; tcol = next(c for c in cols if 'total' in c or 'index' in c and c != 'month')
cur.execute(f'SELECT month, {tcol} FROM results.cumulative__cumulative_index_monthly'); tb = {int(m): v for m, v in cur.fetchall()}
worst = max(abs(sc[m] - tb[m]) / max(abs(tb[m]), 1e-9) for m in tb)
res.append(['PASS' if worst < 0.005 else 'DIFF', 'cumulative_scenario(1,1,0.3) vs pipeline', f'column {tcol}; max relative difference {worst:.4%}'])
# a z7 tile over Cape Cod Bay
lon, lat, z = -70.3, 42.0, 7
x = int((lon + 180) / 360 * 2 ** z); y = int((1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * 2 ** z)
cur.execute("SELECT length(grid.cell_tiles(%s,%s,%s, %s::json))", (z, x, y, json.dumps({'variable': 'risk__risk_index', 'period': '04'})))
n = cur.fetchone()[0] or 0
res.append(['PASS' if n > 1000 else 'FAIL', 'cell_tiles z7 Cape Cod Bay', f'{n} bytes'])
cur.execute("SELECT count(*), round(avg(pct_dist_over_10kn)::numeric, 1) FROM results.v_sma_compliance"); n2, avg = cur.fetchone()
res.append(['PASS' if n2 > 100 else 'FAIL', 'v_sma_compliance', f'{n2} zone-seasons; mean share of >=65 ft distance above 10 kn {avg}%'])
# shipping approach corridors: every east-coast routing piece used, every corridor built and whole-cell
cur.execute("SELECT count(*), string_agg(fid::text || ' ' || themelayer, '; ') FROM web.v_port_lanes_unassigned"); nu, which = cur.fetchone()
res.append(['PASS' if nu == 0 else 'FAIL', 'port corridors: east-coast routing pieces not in any corridor', f'{nu} {which or ""}'])
cur.execute("SELECT count(*), count(c.slug), string_agg(d.slug, ', ') FILTER (WHERE c.slug IS NULL) FROM web.port_corridor_def d LEFT JOIN web.port_corridors c USING (slug)")
nd, nc, miss = cur.fetchone()
res.append(['PASS' if nd == nc else 'FAIL', 'port corridors built', f'{nc} of {nd}; missing: {miss or "none"}'])
cur.execute("SELECT max(abs(ST_Area(ST_Transform(geom, 910001)) / 25e6 - n_cells) / n_cells) FROM web.port_corridors"); dv = cur.fetchone()[0]
res.append(['PASS' if dv < 0.001 else 'FAIL', 'port corridors: area = whole cells x 25 km2', f'max relative difference {dv:.6f}'])
for st, o, d in res: print(f'{st:5s} {o}: {d}')
with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh:
    csv.writer(fh).writerows([[time.strftime('%Y-%m-%d %H:%M'), 's34', o, st, d] for st, o, d in res])
con.close()
