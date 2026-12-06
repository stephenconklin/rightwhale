"""Time every query of area_analysis.summarize for one catalog area (default: the example area)."""
import os, sys, time, json, psycopg2, psycopg2.extras
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT + '/infra/api'); import area_analysis as AA
con = psycopg2.connect(service='rightwhale'); con.autocommit = True
T = []
def q(sql, params=()):
    t = time.time()
    with con.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as c:
        c.execute(sql, params); rows = [dict(r) for r in c.fetchall()] if c.description else []
    T.append((time.time() - t, ' '.join(sql.split())[:110])); return rows
aid = sys.argv[1] if len(sys.argv) > 1 else None     # default: the pipeline's reference area (science.action_area; TEST-07)
gj = (q("SELECT ST_AsGeoJSON(geom) AS g FROM web.analysis_areas WHERE area_id = %s", (aid,))[0]['g'] if aid else
      q("SELECT ST_AsGeoJSON(web.polys(geom)) AS g FROM science.action_area")[0]['g']); aid = aid or 'reference area'; T.clear()
t0 = time.time(); r = AA.summarize(q, gj, name=aid, limit=False); tot = time.time() - t0
print(f'total {tot:.1f} s, {len(T)} queries')
for dt, s in sorted(T, reverse=True)[:12]: print(f'{dt:7.2f}  {s}')
