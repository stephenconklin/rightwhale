"""Step 34. Apply sql/03_dashboard.sql: web-mercator grid geometry, Martin tile function (grid.cell_tiles) and
grid.current_vintage(), compliance view, cumulative scenario function, web views and label tables, undersea shapes,
shipping approach corridors, the ready-made analysis areas and management pieces, and the tile-source views (schema tiles);
then the read-only role's grants and default privileges; then loads the tracked source list (infra/api/sources.csv) and the
OBIS dataset licenses (infra/api/obis_datasets.csv, step s40c) into catalog.sources / catalog.obis_datasets (workstream L;
the API reads the same files from its image, the reader role gets no access to them). Checks: the scenario with the pipeline's weights (1, 1, 0.3) must reproduce
results.cumulative__cumulative_index_monthly, and the tile function must return a tile for the action area; every source has a
license, credit and terms URL; every grid variable, tile view and COG maps to at least one source (upstream, not only the
project's own row).
Verification mode (RW_VERIFY=1): read-only session; the SQL is NOT re-applied and roles are not touched, only the checks run."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import psycopg2, csv, math, sys
os.environ.setdefault('PGSERVICEFILE', PROJ + '/infra/pg_service.conf')
con = psycopg2.connect(service='rightwhale'); con.set_session(readonly=VERIFY, autocommit=True); cur = con.cursor()
if not VERIFY:
    cur.execute(open(PROJ + '/sql/03_dashboard.sql').read())
# read-only role for the API and Martin (password from infra/.env; grants re-applied because loads recreate tables)
envcfg = dict(l.strip().split('=', 1) for l in open(PROJ + '/infra/.env') if '=' in l)
if 'READER_PASSWORD' in envcfg and not VERIFY:
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (envcfg['READER_USER'],))
    cur.execute(f"{'ALTER' if cur.fetchone() else 'CREATE'} ROLE {envcfg['READER_USER']} WITH LOGIN PASSWORD %s", (envcfg['READER_PASSWORD'],))
    R = envcfg['READER_USER']
    # least privilege (code review SEC-07): only what the API and Martin read. Martin reads the views in schema tiles;
    # web.sightings / web.inat_sightings read obs.* with their owner's rights, so the reader needs no obs or reference access.
    for sch in ('obs', 'reference', 'catalog'):
        cur.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA {sch} FROM {R}; REVOKE USAGE ON SCHEMA {sch} FROM {R}")
    for sch in ('obs', 'reference', 'catalog', 'public'):   # and no default SELECT on tables created there later (left from earlier setup)
        cur.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {sch} REVOKE SELECT ON TABLES FROM {R}")
    cur.execute(f"REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM {R}")   # granted explicitly before; PostGIS stays usable through PUBLIC
    for sch in ('grid', 'results', 'web', 'regulatory', 'science', 'tiles'):
        cur.execute(f"GRANT USAGE ON SCHEMA {sch} TO {R}; GRANT SELECT ON ALL TABLES IN SCHEMA {sch} TO {R}; "
                    f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA {sch} TO {R}")
    cur.execute(f"GRANT USAGE ON SCHEMA catalog TO {R}; GRANT SELECT ON catalog.runs TO {R}")   # /api/runs only
    # tables that loads re-create later are readable at once, without waiting for this step (SQL-03)
    for sch in ('grid', 'results', 'web', 'regulatory', 'science', 'tiles'):
        cur.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {sch} GRANT SELECT ON TABLES TO {R}")
    cur.execute(f"REVOKE TEMPORARY ON DATABASE {envcfg.get('POSTGRES_DB', 'rightwhale')} FROM PUBLIC")
    cur.execute(f"ALTER ROLE {R} SET default_transaction_read_only = on")
# ---- sources and licenses (workstream L): tracked files -> catalog tables (rebuilt every run; nothing else writes them)
sys.path.insert(0, PROJ + '/infra/api'); import credits as CR
if not VERIFY:
    cur.execute("""DROP TABLE IF EXISTS catalog.sources;
        CREATE TABLE catalog.sources (source_id text PRIMARY KEY, name text NOT NULL, provider text NOT NULL, license_spdx text NOT NULL,
          license_name text NOT NULL, license_url text, terms_url text NOT NULL, credit text NOT NULL, short_credit text, doi text,
          conditions text, checked date NOT NULL, feeds text[] NOT NULL);
        COMMENT ON TABLE catalog.sources IS 'Data sources, licenses and required credits; loaded by s34 from infra/api/sources.csv (workstream L)';
        DROP TABLE IF EXISTS catalog.obis_datasets;
        CREATE TABLE catalog.obis_datasets (dataset_id text PRIMARY KEY, title text, license text NOT NULL, redistribute boolean NOT NULL,
          used_for text, narw_records int, citation text, url text);
        COMMENT ON TABLE catalog.obis_datasets IS 'OBIS datasets behind the sightings and the SDM, with license and citation; s34 from infra/api/obis_datasets.csv (s40c)';""")
    for x in CR.SOURCES:
        cur.execute('INSERT INTO catalog.sources VALUES (' + ','.join(['%s'] * len(CR.FIELDS)) + ')',
                    [x[k] if k == 'feeds' else (x[k] or None) for k in CR.FIELDS])
    for x in CR.OBIS_DATASETS:
        cur.execute('INSERT INTO catalog.obis_datasets VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
                    (x['dataset_id'], x['title'], x['license'], x['redistribute'] == 'yes', x['used_for'], int(x['narw_records'] or 0), x['citation'], x['url']))
res = []
cur.execute("SELECT count(*) FILTER (WHERE license_spdx <> '' AND credit <> '' AND terms_url <> ''), count(*) FROM catalog.sources"); ok_n, n_src = cur.fetchone()
res.append(['PASS' if n_src == len(CR.SOURCES) and ok_n == n_src else 'FAIL', 'catalog.sources = sources.csv, each with license, credit and terms URL',
            f'{ok_n} of {n_src} complete; {len(CR.SOURCES)} rows in the file'])
cur.execute('SELECT count(*), count(*) FILTER (WHERE NOT redistribute) FROM catalog.obis_datasets'); n_ob, n_nored = cur.fetchone()
res.append(['PASS' if n_ob == len(CR.OBIS_DATASETS) else 'FAIL', 'catalog.obis_datasets = obis_datasets.csv', f'{n_ob} datasets ({n_nored} not redistributed: no license stated)'])
upstream = lambda ids: [i for i in ids if i not in (CR.PROJECT, CR.PROJECT_NC)]
cur.execute('SELECT DISTINCT variable FROM grid.layer WHERE vintage = grid.current_vintage()'); gv = [r[0] for r in cur.fetchall()]
miss = [v for v in gv if not upstream(CR.match('var', v))]
res.append(['PASS' if gv and not miss else 'FAIL', 'every grid variable maps to an upstream source', f'{len(gv) - len(miss)} of {len(gv)}; missing: {miss[:5]}'])
cur.execute("SELECT table_name FROM information_schema.views WHERE table_schema = 'tiles'"); tv = [r[0] for r in cur.fetchall()]
miss = [v for v in tv if not CR.match('tile', v)]
res.append(['PASS' if tv and not miss else 'FAIL', 'every tile view maps to a source', f'{len(tv) - len(miss)} of {len(tv)}; missing: {miss}'])
cur.execute("SELECT grid.current_vintage()"); vint = cur.fetchone()[0]
cdir = PROJ + '/Data/cogs/' + vint + '/'
cogs = sorted(os.path.relpath(os.path.join(d, f), cdir) for d, _, fs in os.walk(cdir) for f in fs if f.endswith('.tif'))
cur.execute("SELECT path FROM catalog.files WHERE kind = 'cog' AND vintage = %s", (vint,))
cogs = sorted(set(cogs) | {p.split('/cogs/' + vint + '/', 1)[-1] for (p,) in cur.fetchall()})
miss = [c for c in cogs if not upstream(CR.match('cog', c))]
res.append(['PASS' if cogs and not miss else 'FAIL', 'every COG (catalog.files and on disk) maps to an upstream source', f'{len(cogs) - len(miss)} of {len(cogs)}; missing: {miss[:5]}'])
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
# corridor envelopes valid (SQL-02); pieces in two corridors are allowed (shared approaches, e.g. Ambrose) and listed
cur.execute("SELECT count(*) FILTER (WHERE NOT ST_IsValid(env)) FROM web.port_corridor_def"); ninv = cur.fetchone()[0]
res.append(['PASS' if ninv == 0 else 'FAIL', 'port corridor envelopes valid', f'{ninv} invalid'])
cur.execute("""SELECT count(*), string_agg(DISTINCT s, '; ') FROM (SELECT f, string_agg(slug, '+' ORDER BY slug) AS s FROM web.port_lanes, unnest(fids) f
               GROUP BY f HAVING count(*) > 1) x"""); n2, pairs2 = cur.fetchone()
res.append(['PASS', 'port corridors: routing pieces in two corridors (shared approaches, by design)', f'{n2} pieces: {pairs2 or "none"}'])
cur.execute("SELECT max(abs(ST_Area(ST_Transform(geom, 910001)) / 25e6 - n_cells) / n_cells) FROM web.port_corridors"); dv = cur.fetchone()[0]
res.append(['PASS' if dv < 0.001 else 'FAIL', 'port corridors: area = whole cells x 25 km2', f'max relative difference {dv:.6f}'])
# least privilege (SEC-07): the reader can read what the API needs and nothing in obs/reference; no TEMP on the database
if 'READER_USER' in envcfg:
    R = envcfg['READER_USER']
    cur.execute("""SELECT has_table_privilege(%s, 'grid.cell_value', 'SELECT') AND has_table_privilege(%s, 'catalog.runs', 'SELECT')
                          AND has_table_privilege(%s, 'tiles.label_zones', 'SELECT') AND NOT has_schema_privilege(%s, 'obs', 'USAGE')
                          AND NOT has_schema_privilege(%s, 'reference', 'USAGE') AND NOT has_table_privilege(%s, 'catalog.files', 'SELECT')
                          AND NOT has_database_privilege(%s, current_database(), 'TEMP')""", (R,) * 7)
    ok = cur.fetchone()[0]
    cur.execute("""SELECT string_agg(n.nspname, ', ') FROM pg_default_acl d JOIN pg_namespace n ON n.oid = d.defaclnamespace
                   WHERE n.nspname IN ('obs', 'reference', 'catalog', 'public') AND array_to_string(d.defaclacl, ',') LIKE %s""", (R + '=%',))
    extra = cur.fetchone()[0]
    res.append(['PASS' if ok and not extra else 'FAIL', 'reader role privileges (least privilege)',
                'API/Martin reads only; no obs/reference/catalog.files; no TEMP; default grants only where the API reads' + (f' (also in: {extra})' if extra else '')])
    cur.execute("SELECT count(*) FROM information_schema.views WHERE table_schema = 'tiles'"); nt = cur.fetchone()[0]
    res.append(['PASS' if nt == 23 else 'FAIL', 'tile source views (schema tiles)', f'{nt} of 23'])
for st, o, d in res: print(f'{st:5s} {o}: {d}')
with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh:
    csv.writer(fh).writerows([[time.strftime('%Y-%m-%d %H:%M'), 's34', o, st, d] for st, o, d in res])
con.close()
