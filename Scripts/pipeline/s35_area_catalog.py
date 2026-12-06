"""Step 35. Precompute the area analysis for every ready-made area (web.analysis_areas) -> results.area_catalog.

Uses the same code as the dashboard API (infra/api/area_analysis.py), so a ready-made area opens instantly and gives the
same numbers as drawing it. The table also gives each area's rank: annual relative risk per 1,000 km2 of ocean, among all
ready-made areas on the grid. Run after s34 (needs web.analysis_areas and web.mgmt_pieces); run_all adds it after s30.
Checks: every area computed without error; JSON round-trips; one stored area (Cape Cod Bay SMA) equals a fresh computation."""
PIPE = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/RightWhale/Scripts/pipeline'
exec(open(PIPE + '/rw_common.py').read())
import sys, psycopg2, psycopg2.extras
sys.path.insert(0, PROJ + '/infra/api'); import area_analysis as AA
os.environ.setdefault('PGSERVICEFILE', PROJ + '/infra/pg_service.conf')
con = psycopg2.connect(service='rightwhale'); con.autocommit = True


def q(sql, params=()):
    with con.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as c:
        c.execute(sql, params); return [dict(r) for r in c.fetchall()] if c.description else []


if VERIFY:
    log('s35: verification mode only checks that results.area_catalog exists and is current')
    r = q("SELECT count(*) AS n, min(vintage) AS v FROM results.area_catalog")[0]
    log('area catalog rows', r['n'], 'vintage', r['v'])
else:
    q("""CREATE TABLE IF NOT EXISTS results.area_catalog (area_id text PRIMARY KEY, kind text, name text, grp text, ord int,
           area_km2 real, ocean_km2 real, on_grid boolean, risk_annual_per_1000km2 double precision, expected_whales_max real,
           summary jsonb, vintage text, computed_at timestamptz DEFAULT now())""")
    areas = q("SELECT area_id, kind, name, grp, ord, ST_AsGeoJSON(geom) AS g FROM web.analysis_areas ORDER BY ord, name")
    ok = bad = 0; t0 = time.time()
    for a in areas:
        try:
            r = AA.summarize(q, a['g'], name=a['name'], area_id=a['area_id'], kind=a['kind'], limit=False)
            js = json.dumps(r, allow_nan=False)                       # strict JSON: no NaN/Infinity
            q("""INSERT INTO results.area_catalog (area_id, kind, name, grp, ord, area_km2, ocean_km2, on_grid, risk_annual_per_1000km2,
                    expected_whales_max, summary, vintage, computed_at)
                 VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s, now())
                 ON CONFLICT (area_id) DO UPDATE SET kind = EXCLUDED.kind, name = EXCLUDED.name, grp = EXCLUDED.grp, ord = EXCLUDED.ord,
                    area_km2 = EXCLUDED.area_km2, ocean_km2 = EXCLUDED.ocean_km2, on_grid = EXCLUDED.on_grid,
                    risk_annual_per_1000km2 = EXCLUDED.risk_annual_per_1000km2, expected_whales_max = EXCLUDED.expected_whales_max,
                    summary = EXCLUDED.summary, vintage = EXCLUDED.vintage, computed_at = now()""",
              (a['area_id'], a['kind'], a['name'], a['grp'], a['ord'], r['area']['area_km2'], r['area']['ocean_km2'], r['area']['on_grid'],
               (r['risk'] or {}).get('annual_per_1000km2'), (r['whales'] or {}).get('max_expected'), js, r['area']['vintage']))
            ok += 1
        except Exception as e:
            bad += 1; log('FAIL', a['area_id'], type(e).__name__, str(e)[:200])
    q("DELETE FROM results.area_catalog WHERE area_id NOT IN (SELECT area_id FROM web.analysis_areas)")
    log(f'area catalog: {ok} areas computed, {bad} failed, {time.time() - t0:.0f} s')
    # checks
    CHK = 'sma:cape-cod-bay'                         # one stored area recomputed from scratch must match exactly
    ex = q("SELECT summary FROM results.area_catalog WHERE area_id = %s", (CHK,))[0]['summary']
    g = q("SELECT ST_AsGeoJSON(geom) AS g FROM web.analysis_areas WHERE area_id = %s", (CHK,))[0]['g']
    fresh = AA.summarize(q, g, name=ex['area']['name'], area_id=CHK, kind='sma', limit=False)
    same = json.loads(json.dumps(fresh)) == ex
    log(f'check: stored {CHK} equals a fresh computation:', same, '| failures:', bad)
    with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh:
        csv.writer(fh).writerow([time.strftime('%Y-%m-%d %H:%M'), 's35', 'db:results.area_catalog', 'PASS' if (same and not bad) else 'FAIL',
                                 f'{ok} areas, {bad} failed; {CHK} stored = fresh: {same}'])
    q("GRANT SELECT ON results.area_catalog TO " + open(PROJ + '/infra/.env').read().split('READER_USER=')[1].split()[0])
