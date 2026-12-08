"""Verification of infra/api/area_analysis.py against independent references (Documents/AREA_ANALYSIS.md, section 6).

Run: Scripts/tests/py.sh Scripts/tests/test_area_analysis.py
Writes PASS/FAIL rows to Data/_verify/area_analysis_tests.csv and exits 1 if anything fails.

  T1  the pipeline's reference area (science.action_area) vs the pipeline, each in the pipeline step's own method: cell centres for s02 (whales) and s03 (risk);
      area fractions (10 x 10 supersampled) for s18b (risk, annual and monthly traffic) and s15 (share in active SMAs);
      whale x fixed-gear part of the cumulative index (numpy sum over s05's action-area cells, range-wide gear reference)
  T2  the whole grid: share of modeled whales = 100% every month
  T3  a shape on land: no ocean cells, no whale or risk results, no error
  T4  Cape Cod Bay SMA, area-fraction mode vs an independent GDAL calculation (SMA rasterized 20 x 20 per cell x Duke density)
  T4b share of risk in active SMAs vs GDAL rasterized exact (area ∩ zone) fractions
  T5  a shape outside the grid (DFO habitat area): overlap and sightings still reported, grid results empty
  T6  additivity: the reference area split in two halves sums to the whole (whales, risk, cumulative parts)
  T7  area-fraction vs centre mode on the reference area: close (boundary cells only)
  T8  input checks: too many vertices, too small, empty -> clear errors; a self-intersecting shape is repaired, not refused
  T9  summary sentences exist and never call the risk index a probability
  T10 the whole grid vs the pipeline's domain-wide SMA figures (s15, s18)
  T12 shipping approach corridors: whole cells, whales vs an independent cell sum; a single lane gets the narrow-area caveat
  T13 temperature by water year: whole grid vs the rasters; deep-water series vs the s20 regional series
  T11 fixed gear: whole-grid landings = raster sums; a Canadian zone has no gear data and says so; reference area fully covered
"""
import os, sys, csv, json, time, math
import numpy as np, psycopg2, psycopg2.extras
from osgeo import gdal, ogr, osr
gdal.UseExceptions(); ogr.UseExceptions(); osr.UseExceptions()
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT + '/infra/api'); import area_analysis as AA
# connect as the dashboard's read-only role (TEST-05): permission or read-only problems show up here too
_env = dict(l.strip().split('=', 1) for l in open(ROOT + '/infra/.env') if '=' in l)
con = psycopg2.connect(service='rightwhale', user=_env['READER_USER'], password=_env['READER_PASSWORD'],
                       options='-c default_transaction_read_only=on'); con.autocommit = True
exec(open(ROOT + '/Scripts/pipeline/rw_config.py').read())      # DUKE_VERSION, TREND_WY_START, WY_END ... (TEST-04)
N_WY = WY_END - TREND_WY_START + 1


def q(sql, params=()):
    with con.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as c:
        c.execute(sql, params); return [dict(r) for r in c.fetchall()] if c.description else []


RES = []
OUTCSV = ROOT + '/Data/_verify/area_analysis_tests.csv'
def _keep(row):                 # every result is written at once, so an error later loses nothing (TEST-02)
    RES.append(row)
    with open(OUTCSV, 'a', newline='') as fh: csv.writer(fh).writerow(row)
def check(test, what, ok, detail):
    _keep([time.strftime('%Y-%m-%d %H:%M'), test, what, 'PASS' if ok else 'FAIL', detail])
    print(f"{'PASS' if ok else 'FAIL'}  {test}  {what}: {detail}")
class section:
    """with section('T4'): ... -- an exception in one test is recorded as a FAIL and the next tests still run (TEST-02)."""
    def __init__(self, name): self.name = name
    def __enter__(self): return self
    def __exit__(self, et, e, tb):
        if et is None: return False
        import traceback; traceback.print_exception(et, e, tb, limit=2)
        check(self.name, 'test raised an error', False, f'{et.__name__}: {str(e)[:200]}')
        return True


def rel(a, b): return abs(a - b) / abs(b) if b else abs(a - b)
def near(a, b, rtol=0.002, atol=0.051):            # the pipeline CSVs are rounded to 0.1: allow that, plus 0.2%
    return abs(a - b) <= atol + rtol * abs(b)
def worst_near(pairs, rtol=0.002, atol=0.051):
    bad = [(a, b) for a, b in pairs if not near(a, b, rtol, atol)]
    return (not bad), max(abs(a - b) for a, b in pairs), bad[:2]
def csvrows(p): return list(csv.DictReader(open(ROOT + '/Data/processed/' + p)))
def area_gj(aid): return q("SELECT ST_AsGeoJSON(geom) AS g FROM web.analysis_areas WHERE area_id = %s", (aid,))[0]['g']
def box(x0, y0, x1, y1): return json.dumps({'type': 'Polygon', 'coordinates': [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]})


# the pipeline's reference area (science.action_area; formerly shown on the dashboard as the mock action area) is the fixture
# that ties the engine to the pipeline outputs; it is no longer a dashboard area
EX = q("SELECT ST_AsGeoJSON(web.polys(geom)) AS g FROM science.action_area")[0]['g']
# ---------------- T1
with section('T1'):
    t = time.time(); rc = AA.summarize(q, EX, centre=True, limit=False); print(f'(T1 run {time.time() - t:.1f} s)')
    ab = csvrows('action_area_monthly_abundance_2010_2019.csv')
    ok, d, bad = worst_near([(w['expected'], float(r['expected_animals_mean'])) for w, r in zip(rc['whales']['monthly'], ab)])
    check('T1', 'expected whales vs s02 (12 months)', ok, f'max abs diff {d:.3f} (CSV rounded to 0.1) {bad}')
    ok, d, bad = worst_near([(w['share_of_model_pct'], float(r['pct_of_model_total'])) for w, r in zip(rc['whales']['monthly'], ab)])
    check('T1', 'share of model total vs s02', ok, f'max abs diff {d:.3f} percentage points {bad}')
    ok, d, bad = worst_near([(w['range_correlated'][1], float(r['sum_of_cell_95pct'])) for w, r in zip(rc['whales']['monthly'], ab)])
    check('T1', 'summed 95th percentiles vs s02', ok, f'max abs diff {d:.3f} {bad}')
    r3 = csvrows('risk_index_monthly_action_area.csv')                  # s03: cell centres, like s02
    ok, d, bad = worst_near([(r['risk_annual_traffic'], float(m['risk_index_action_area'])) for r, m in zip(rc['risk']['monthly'], r3)])
    check('T1', 'risk (annual traffic), centre mode vs s03', ok, f'max abs diff {d:.3f} {bad}')
    # s15, s18b use area fractions (10 x 10 supersampled), so they are compared with the area-fraction mode
    rfr = AA.summarize(q, EX, limit=False)
    mt = csvrows('risk_monthly_traffic/risk_monthly_traffic_summary.csv')
    ok, d, bad = worst_near([(r['risk_annual_traffic'], float(m['risk_action_area_annual_traffic'])) for r, m in zip(rfr['risk']['monthly'], mt)], rtol=0.003)
    check('T1', 'risk (annual traffic), area-fraction mode vs s18b (10x10 supersampled fractions)', ok, f'max abs diff {d:.3f} {bad}')
    ok, d, bad = worst_near([(r['risk_monthly_traffic'], float(m['risk_action_area_monthly_traffic'])) for r, m in zip(rfr['risk']['monthly'], mt)], rtol=0.003)
    check('T1', 'risk (monthly traffic), area-fraction mode vs s18b', ok, f'max abs diff {d:.3f} {bad}')
    sm = csvrows('speedzones/sma_risk_coverage_monthly.csv')
    d = max(abs(r['pct_in_active_sma'] - float(s['pct_action_area_in_active_sma'])) for r, s in zip(rfr['risk']['monthly'], sm))
    check('T1', 'share of risk in active SMAs vs s15 (s15 multiplies area and zone cell fractions, an approximation at cells cut by both)',
          d <= 1.0, f'max abs diff {d:.2f} percentage points')
    # whale x fixed-gear part of the cumulative index: independent numpy sum over s05's action-area cells (centres) of
    # Duke expected whales x the range-wide gear stressor raster (s05c). s05's own index uses the area's own gear reference.
    PROCD = ROOT + '/Data/processed/cumulative/'
    def rd_(p):
        ds_ = gdal.Open(p); b = ds_.GetRasterBand(1); a = b.ReadAsArray().astype(float); nd = b.GetNoDataValue()
        return np.where(a == nd, np.nan, a) if nd is not None else a
    aa_mask = np.isfinite(rd_(PROCD + 'cumulative_index_month01.tif'))
    Dg = np.nan_to_num(rd_(PROCD + 'stressor_fixed_gear_rangewide_0to1.tif'))
    import glob
    dk = {int(f[-6:-4]): f for f in glob.glob(ROOT + '/Data/raw/duke_narw/Rasters/2010-2019/NARW_v*_2010_2019_density_month??.img')}
    ref = [float(np.nansum(np.where(aa_mask, rd_(dk[m]) * 0.25 * Dg, 0))) for m in range(1, 13)]
    d = max(rel(c['S_gear'], r_) for c, r_ in zip(rc['cumulative']['monthly'], ref))
    check('T1', 'whale x fixed-gear part of cumulative index vs numpy sum over s05 action-area cells (range-wide gear reference)', d < 0.005, f'max rel diff {100 * d:.3f}%')

# ---------------- T2
with section('T2'):
    ext = q("SELECT ST_XMin(e) x0, ST_YMin(e) y0, ST_XMax(e) x1, ST_YMax(e) y1 FROM (SELECT ST_Extent(geom)::geometry e FROM grid.cell) s")[0]
    t = time.time(); rd = AA.summarize(q, box(ext['x0'] - 1, ext['y0'] - 1, ext['x1'] + 1, ext['y1'] + 1), limit=False); print(f'(T2 run {time.time() - t:.1f} s)')
    sh = [w['share_of_model_pct'] for w in rd['whales']['monthly']]
    check('T2', 'whole grid: share of modeled whales = 100%', all(abs(x - 100) < 0.01 for x in sh), f'min {min(sh)}, max {max(sh)}')

    sh = [r['share_of_domain_risk_pct'] for r in rd['risk']['monthly']]
    check('T2', 'whole grid: share of domain risk = 100%', all(abs(x - 100) < 0.01 for x in sh), f'min {min(sh)}, max {max(sh)}')

# ---------------- T10  whole grid: exact independent reference (GDAL) for the SMA results; the pipeline's s15/s18 as notes
with section('T10'):
    s15 = csvrows('speedzones/sma_risk_coverage_monthly.csv'); s18 = csvrows('risk_speed/risk_speedweighted_monthly.csv')
    T10 = {}     # filled after T4 has set up the GDAL helpers
    def t10():
        zones = q("SELECT zone_name, start_mmdd, end_mmdd, ST_AsText(ST_Transform(ST_MakeValid(geom), 910001)) AS t FROM regulatory.speed_zones_us_sma")
        fz = {z['zone_name']: (z['start_mmdd'], z['end_mmdd'], raster_fraction(z['t'], sub=10)) for z in zones}
        def rd_(p, b=1):
            d_ = gdal.Open(p); a_ = d_.GetRasterBand(b).ReadAsArray().astype(np.float64); d_ = None
            a_[(a_ < -1e30) | (a_ == -9999) | ~np.isfinite(a_) | (a_ < 0)] = 0; return a_
        dep = gdal.Open(ROOT + '/Data/processed/covariates/cov_depth_m_5km.tif'); dp = dep.GetRasterBand(1).ReadAsArray().astype(np.float64); dep = None
        inm = np.zeros((H, W), bool)
        for m in range(1, 13):
            dd_ = gdal.Open(DUKE.format(era='2010-2019', eraf='2010_2019', stat='density', m=m)); x = dd_.GetRasterBand(1).ReadAsArray(); dd_ = None
            inm |= np.isfinite(x) & (x > -1e30)
        ocean = inm                     # the engine's ocean cells are the model domain (PIPE-07)
        out = []
        for m in range(1, 13):
            ra = rd_(ROOT + f'/Data/processed/risk/risk_index_month{m:02d}.tif') * ocean
            rs = rd_(ROOT + f'/Data/processed/risk_speed/risk_speedweighted_month{m:02d}.tif') * ocean
            sp = gdal.Open(ROOT + f'/Data/processed/ais_speed/ais_speed_2025_{m:02d}.tif')
            B = {sp.GetRasterBand(k).GetDescription(): sp.GetRasterBand(k).ReadAsArray().astype(np.float64) for k in range(1, sp.RasterCount + 1)}; sp = None
            big, fast = np.nan_to_num(B['seg_ge65ft']) * ocean, np.nan_to_num(B['seg_ge65ft_over10kn']) * ocean
            af = {k: AA.active_fraction(st, en, m) for k, (st, en, _) in fz.items()}
            full = {k: 1.0 if af[k] == 1.0 else 0.0 for k in af}          # speeds: fully active months only
            sb = sum(full[k] * (big * f).sum() for k, (_, _, f) in fz.items())
            out.append((100 * sum(af[k] * (ra * f).sum() for k, (_, _, f) in fz.items()) / ra.sum(),
                        100 * sum(af[k] * (rs * f).sum() for k, (_, _, f) in fz.items()) / rs.sum(),
                        100 * sum(full[k] * (fast * f).sum() for k, (_, _, f) in fz.items()) / sb if sb > 500 else None))
        return out

# ---------------- T3
with section('T3'):
    rl = AA.summarize(q, box(-78.5, 40.5, -77.5, 41.2))       # central Pennsylvania
    check('T3', 'land shape: no ocean cells, no grid results', rl['area']['n_cells'] == 0 and rl['whales'] is None and rl['area']['touches_grid'],
          f"cells {rl['area']['n_cells']}, touches grid {rl['area']['touches_grid']}, summary: {rl['summary'][0][:60]}")

# ---------------- T4  independent GDAL calculation
with section('T4'):
    CCB = area_gj('sma:cape-cod-bay')
    rs = AA.summarize(q, CCB, limit=False)          # catalog shape: the drawn-shape vertex limit does not apply
    _gr = gdal.Open(ROOT + '/Data/processed/risk/risk_index_month01.tif')    # grid size and origin from a raster (TEST-04)
    H, W, GT = _gr.RasterYSize, _gr.RasterXSize, _gr.GetGeoTransform(); _gr = None; SUB = 20
    wkt = q("SELECT srtext FROM spatial_ref_sys WHERE srid = 910001")[0]['srtext']
    srs = osr.SpatialReference(); srs.ImportFromWkt(wkt)
    drv = ogr.GetDriverByName('Memory'); ds = drv.CreateDataSource('x'); lyr = ds.CreateLayer('a', srs=srs)
    g = ogr.CreateGeometryFromWkt(q("SELECT ST_AsText(ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326), 910001)) AS t", (CCB,))[0]['t'])
    f = ogr.Feature(lyr.GetLayerDefn()); f.SetGeometry(g); lyr.CreateFeature(f)
    mem = gdal.GetDriverByName('MEM').Create('', W * SUB, H * SUB, 1, gdal.GDT_Byte)
    mem.SetGeoTransform((GT[0], GT[1] / SUB, 0, GT[3], 0, GT[5] / SUB)); mem.SetProjection(wkt)
    gdal.RasterizeLayer(mem, [1], lyr, burn_values=[1])
    frac = mem.ReadAsArray().astype(np.float64).reshape(H, SUB, W, SUB).mean(axis=(1, 3))
    DUKE = ROOT + '/Data/raw/duke_narw/Rasters/{era}/NARW_v' + DUKE_VERSION + '_{eraf}_{stat}_month{m:02d}.img'
    worst = 0
    for m in range(1, 13):
        dds = gdal.Open(DUKE.format(era='2010-2019', eraf='2010_2019', stat='density', m=m))      # keep the dataset open while reading
        dd = dds.GetRasterBand(1).ReadAsArray().astype(np.float64); dds = None
        dd[(dd < -1e30) | ~np.isfinite(dd)] = 0
        ref = (dd * frac).sum() * 0.25
        got = rs['whales']['monthly'][m - 1]['expected']
        if ref > 1: worst = max(worst, rel(got, ref))
    check('T4', 'Cape Cod Bay SMA expected whales vs GDAL rasterized fractions (months > 1 whale)', worst < 0.01, f'max rel diff {100 * worst:.3f}%')

# ---------------- T4b  share of risk in active SMAs vs an independent GDAL calculation of the exact (area ∩ zone) fractions
with section('T4b'):
    def raster_fraction(wkt_cm, sub=20):
        ds_ = ogr.GetDriverByName('Memory').CreateDataSource('y'); ly = ds_.CreateLayer('z', srs=srs)
        ft = ogr.Feature(ly.GetLayerDefn()); ft.SetGeometry(ogr.CreateGeometryFromWkt(wkt_cm)); ly.CreateFeature(ft)
        mm = gdal.GetDriverByName('MEM').Create('', W * sub, H * sub, 1, gdal.GDT_Byte)
        mm.SetGeoTransform((GT[0], GT[1] / sub, 0, GT[3], 0, GT[5] / sub)); mm.SetProjection(wkt)
        gdal.RasterizeLayer(mm, [1], ly, burn_values=[1])
        return mm.ReadAsArray().astype(np.float64).reshape(H, sub, W, sub).mean(axis=(1, 3))
    fa = raster_fraction(q("SELECT ST_AsText(ST_Transform(ST_Segmentize(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326), 0.02), 910001)) AS t", (EX,))[0]['t'])
    zf = {z['zone_name']: (z['start_mmdd'], z['end_mmdd'], raster_fraction(z['t'])) for z in q(
        """SELECT zone_name, start_mmdd, end_mmdd, ST_AsText(ST_Transform(ST_Intersection(ST_Segmentize(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326), 0.02),
                  ST_MakeValid(geom)), 910001)) AS t FROM regulatory.speed_zones_us_sma WHERE ST_Intersects(geom, ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))""", (EX, EX))}
    worst = 0
    for m in range(1, 13):
        rr = gdal.Open(ROOT + f'/Data/processed/risk/risk_index_month{m:02d}.tif'); ra = rr.GetRasterBand(1).ReadAsArray().astype(np.float64); rr = None
        ra[(ra < -1e30) | ~np.isfinite(ra) | (ra < 0)] = 0
        ins = sum(AA.active_fraction(st, en, m) * (ra * fz).sum() for st, en, fz in zf.values())
        ref = 100 * ins / (ra * fa).sum()
        worst = max(worst, abs(ref - rfr['risk']['monthly'][m - 1]['pct_in_active_sma']))
    check('T4b', 'share of risk in active SMAs vs GDAL rasterized exact (area ∩ zone) fractions', worst <= 0.2, f'max abs diff {worst:.2f} percentage points')

# ---------------- T10 (runs here: needs the GDAL helpers from T4)
with section('T10'):
    ref = t10()
    d1 = max(abs(r['pct_in_active_sma'] - x[0]) for r, x in zip(rd['risk']['monthly'], ref))
    d2 = max(abs(r['pct_speed_weighted_in_active_sma'] - x[1]) for r, x in zip(rd['risk']['monthly'], ref))
    pr = [(v['pct_ge65ft_over_10kn_in_active_sma'], x[2]) for v, x in zip(rd['vessels']['monthly'], ref) if x[2] is not None and v['pct_ge65ft_over_10kn_in_active_sma'] is not None]
    d3 = max(abs(a_ - b_) for a_, b_ in pr)
    check('T10', 'whole grid: risk in active SMAs vs GDAL exact reference', d1 <= 0.3, f'max abs diff {d1:.2f} percentage points')
    check('T10', 'whole grid: speed-weighted risk in active SMAs vs GDAL exact reference', d2 <= 0.3, f'max abs diff {d2:.2f} percentage points')
    check('T10', 'whole grid: >= 65 ft segments over 10 kn inside active SMAs vs GDAL exact reference', d3 <= 0.5, f'max abs diff {d3:.2f} percentage points over {len(pr)} months')
    def note(test, what, detail):
        _keep([time.strftime('%Y-%m-%d %H:%M'), test, what, 'NOTE', detail]); print(f'NOTE  {test}  {what}: {detail}')
    note('T10', 'whole grid vs s15 risk in active SMAs (s15: max of zone fractions)', f"max abs diff {max(abs(r['pct_in_active_sma'] - float(x['pct_in_active_sma'])) for r, x in zip(rd['risk']['monthly'], s15)):.2f} pp")
    note('T10', 'whole grid vs s18 speed-weighted risk in active SMAs', f"max abs diff {max(abs(r['pct_speed_weighted_in_active_sma'] - float(x['pct_speedweighted_risk_in_active_sma'])) for r, x in zip(rd['risk']['monthly'], s18)):.2f} pp")
    nn = [(v['pct_ge65ft_over_10kn_in_active_sma'], float(x['pct_ge65ft_segments_over_10kn_inside_active_sma'])) for v, x in zip(rd['vessels']['monthly'], s18) if v['pct_ge65ft_over_10kn_in_active_sma'] is not None]
    note('T10', 'whole grid vs s18 >= 65 ft segments over 10 kn in active SMAs (s18: only cells > 50% inside and active, so half-month zones drop out)',
         f'max abs diff {max(abs(a_ - b_) for a_, b_ in nn):.2f} pp')

# ---------------- T5
with section('T5'):
    DFO = area_gj('dfo:potential-feeding-habitat-as-digitized-1')
    ro = AA.summarize(q, DFO, limit=False)
    check('T5', 'off-grid area: overlap and sightings reported, grid results empty',
          ro['whales'] is None and isinstance(ro['overlap'], list) and ro['sightings']['totals'] is not None,
          f"on_grid {ro['area']['on_grid']}, overlap rows {len(ro['overlap'])}, sightings {ro['sightings']['totals']}")

# ---------------- T6 additivity
with section('T6'):
    rw_, re_ = AA.summarize(q, box(-71.3, 40.4, -69.9, 42.8)), AA.summarize(q, box(-69.9, 40.4, -68.5, 42.8))
    rf = AA.summarize(q, EX)                                    # area-fraction mode (used by T7)
    rb_ = AA.summarize(q, box(-71.3, 40.4, -68.5, 42.8))        # the same box, built like the halves
    worst = 0
    for i in range(12):
        for sec, key in (('whales', 'expected'), ('risk', 'risk_annual_traffic')):
            a_, b_, c_ = rw_[sec]['monthly'][i][key] or 0, re_[sec]['monthly'][i][key] or 0, rb_[sec]['monthly'][i][key] or 0
            if c_: worst = max(worst, rel(a_ + b_, c_))
        for key in ('S_vessel', 'S_wind'):
            a_, b_, c_ = rw_['cumulative']['monthly'][i][key] or 0, re_['cumulative']['monthly'][i][key] or 0, rb_['cumulative']['monthly'][i][key] or 0
            if c_ > 0.01: worst = max(worst, rel(a_ + b_, c_))
    check('T6', 'two halves sum to the whole box (whales, risk, cumulative parts)', worst < 0.002, f'max rel diff {100 * worst:.3f}%')

# ---------------- T7
with section('T7'):
    d = max(rel(a['expected'], b['expected']) for a, b in zip(rf['whales']['monthly'], rc['whales']['monthly']) if b['expected'] > 1)
    check('T7', 'area-fraction vs centre mode, reference area (expected whales)', d < 0.03, f'max rel diff {100 * d:.2f}% (boundary cells only)')

# ---------------- T8
with section('T8'):
    def err(gj):
        try: AA.summarize(q, gj); return None
        except AA.AreaError as e: return str(e)
    many = json.dumps({'type': 'Polygon', 'coordinates': [[[-70 + 0.5 * math.cos(2 * math.pi * k / 600), 41 + 0.3 * math.sin(2 * math.pi * k / 600)] for k in range(600)] + [[-69.5, 41]]]})
    e1, e2 = err(many), err(box(-70, 41, -69.995, 41.004))
    check('T8', 'too many vertices -> error', e1 is not None and 'vertices' in e1, e1 or 'no error')
    check('T8', 'too small -> error', e2 is not None and 'km' in e2, e2 or 'no error')
    bow = json.dumps({'type': 'Polygon', 'coordinates': [[[-70.5, 41.0], [-69.5, 41.6], [-69.5, 41.0], [-70.5, 41.6], [-70.5, 41.0]]]})
    try:
        rb = AA.summarize(q, bow); ok = rb['area']['area_km2'] > 0
        check('T8', 'self-intersecting (bow-tie) shape repaired, not refused', ok, f"area {rb['area']['area_km2']} km2")
    except Exception as e:
        check('T8', 'self-intersecting (bow-tie) shape repaired, not refused', False, repr(e)[:120])

# ---------------- T9
with section('T9'):
    bad = [s for r in (rc, rd, rl, rs, ro, rf) for s in r['summary'] if 'probabilit' in s.lower() and 'not a probability' not in s.lower()]
    check('T9', 'summary sentences present; risk never called a probability', all(r['summary'] for r in (rc, rs, ro)) and not bad, f'{len(bad)} offending sentences')

# ---------------- T11  fixed-gear coverage and totals (region-wide sampling, step 05a)
with section('T11'):
    gear_names = {'lob': 'pot_lobster', 'pot': 'pot_other', 'gill': 'gillnet_sink'}
    # the engine's cell domain: model or ocean cells (grid values are stored there since 2026-12-08)
    cells = q("SELECT row, col FROM grid.cell WHERE in_model OR ocean"); R = np.array([c['row'] for c in cells]); Cc = np.array([c['col'] for c in cells])
    worst = 0.0
    for k, nm in gear_names.items():
        a = rd_(PROCD + f'fishing_{nm}_landings_lbs_2020_2024.tif')[R, Cc]
        want = float(np.nansum(a)) * 100
        got = rd['gear']['landings_lbs_per_year'][k] or 0
        worst = max(worst, rel(got, want) if want > 1000 else 0)
    check('T11', 'whole grid: fixed-gear landings = sum of the gear rasters (x100 per 5 km cell)', worst < 0.002, f'max rel diff {100 * worst:.3f}%')
    dom = rd_(PROCD + 'fishing_gear_coverage_domain.tif')[R, Cc]
    dshare = 100 * np.nansum(dom) / len(dom)
    check('T11', 'whole grid: gear coverage share matches the domain raster (within 1 percentage point)',      # asserted (TEST-04)
          0 < rd['gear']['coverage_pct'] < 100 and abs(rd['gear']['coverage_pct'] - dshare) <= 1.0,
          f"engine {rd['gear']['coverage_pct']}% of ocean area; domain {dshare:.1f}% of model or ocean cells")
    cca = 'ch:roseway-basin-bassin'                     # Canadian critical habitat on the model grid (the 2026 Gulf zones are off it)
    rca = AA.summarize(q, area_gj(cca), area_id=cca)
    ok = (rca['gear'] is None or not rca['gear']['coverage_pct']) and all(c['S_gear'] is None for c in (rca['cumulative'] or {}).get('monthly', [])) \
         and any('no fixed-gear data' in s_ for s_ in rca['summary'])
    check('T11', 'Canadian area on the grid (Roseway Basin): no gear data, gear left out of the index, and the summary says so', ok, f"{cca}: coverage {(rca['gear'] or {}).get('coverage_pct')}")
    check('T11', 'reference area: fully covered by gear data', (rc['gear']['coverage_pct'] or 0) >= 99.5, f"{rc['gear']['coverage_pct']}%")

# ---------------- T12  shipping approach corridors (whole cells) and the narrow-area caveat
with section('T12'):
    cg = area_gj('port:boston')
    rp = AA.summarize(q, cg, name='Boston', area_id='port:boston', kind='port', limit=False)
    ref = q("""WITH d AS (SELECT layer_id FROM grid.layer WHERE variable = %s AND period = '04' AND vintage = grid.current_vintage()),
                   cc AS (SELECT c.cell_id FROM web.port_lanes p JOIN grid.cell c ON c.geom_cm && ST_Transform(p.geom, 910001)
                           AND ST_Relate(c.geom_cm, ST_Transform(p.geom, 910001), '2********') WHERE p.slug = 'boston')
                SELECT count(*) AS n, sum(v.value) * 0.25 AS e FROM cc JOIN grid.cell_value v ON v.cell_id = cc.cell_id
                WHERE v.layer_id = (SELECT layer_id FROM d)""", (AA.V['dens'],))[0]
    apr = next(x for x in rp['whales']['monthly'] if x['month'] == '04')['expected']
    d = rel(apr, float(ref['e']))
    check('T12', 'Boston corridor: April whales = sum over the corridor cells (independent SQL)', d < 0.002, f"engine {apr}, cells {float(ref['e']):.2f} ({ref['n']} model cells), rel diff {100 * d:.3f}%")
    check('T12', 'Boston corridor: whole cells (no partly covered cells), no narrow-area caveat',
          (rp['area']['partial_cell_share_pct'] or 0) < 1 and not rp['area']['narrow'] and any('approach corridor' in s_ for s_ in rp['summary']),
          f"partial share {rp['area']['partial_cell_share_pct']}%")
    lane = q("SELECT ST_AsGeoJSON(ST_GeometryN(geom, 1)) AS g FROM regulatory.shipping_regs_enc WHERE inform = 'Boston Harbor traffic lane inbound'")[0]['g']
    rl2 = AA.summarize(q, lane, name='Boston inbound lane', limit=False)
    check('T12', 'single traffic lane drawn as an area: narrow-area caveat shown', rl2['area']['narrow'] and any('only partly covers' in s_ for s_ in rl2['summary']),
          f"partial share {rl2['area']['partial_cell_share_pct']}%")

# ---------------- T13  temperature by water year
with section('T13'):
    TD = ROOT + '/Data/processed/temperature/'
    tsw = rd['environment']['temperature_by_water_year']
    worst = 0.0
    for wy in (2004, 2015, 2026):
        a5 = rd_(TD + f'bottomT_wy_mean_5km_cetmap_wy{wy}.tif')[R, Cc]
        want = float(np.nanmean(a5)); got = next(x['bottom_c'] for x in tsw['rows'] if x['water_year'] == wy)
        worst = max(worst, abs(got - want))
    check('T13', 'whole grid: water-year bottom temperature = mean of the 5 km rasters (WY2004, 2015, 2026)', worst < 0.011 and len(tsw['rows']) == N_WY,
          f'max abs diff {worst:.3f} °C; {len(tsw["rows"])} water years')
    gom = q("SELECT ST_AsGeoJSON(geom) AS g FROM science.temperature_regions WHERE region LIKE 'Gulf of Maine deep%%'")[0]['g']
    rg = AA.summarize(q, gom, name='GoM deep box', limit=False)['environment']['temperature_by_water_year']
    ser = {int(r['water_year']): float(r['mean_C']) for r in csv.DictReader(open(TD + 'regional_temperature_wy_series.csv'))
           if r['variable'] == 'bottomT' and r['region'].startswith('Gulf of Maine deep')}
    dd = [abs(x['bottom_deep_c'] - ser[x['water_year']]) for x in rg['rows'] if x['bottom_deep_c'] is not None and x['water_year'] in ser]
    check('T13', 'Gulf of Maine deep box: deep-water series vs s20 regional series (native 1/12 deg grid, GEBCO 1 km depths)',
          len(dd) == N_WY and max(dd) < 0.35, f'max abs diff {max(dd):.2f} °C over {len(dd)} years (different grids and depth sources)')
    ex_ts = rc['environment']['temperature_by_water_year']
    check('T13', 'reference area: series present; summary mentions deep water only when >= 5% is deeper than 150 m',
          ex_ts is not None and ((ex_ts['deep_share_pct'] or 0) >= 5) == any('deeper than 150 m' in s_ for s_ in rc['summary']), f"deep share {ex_ts['deep_share_pct']}%")

# ---------------- T10b  monthly speed-weighted risk has values in exactly the cells plain risk has (TEST-03, PIPE-04)
with section('T10b'):
    def _valid(p):
        d_ = gdal.Open(p); b_ = d_.GetRasterBand(1); a_ = b_.ReadAsArray(); nd_ = b_.GetNoDataValue(); d_ = None
        return np.isfinite(a_) & (a_ > -1e30) & ((a_ != nd_) if nd_ is not None else True)
    mism = {m: int((_valid(ROOT + f'/Data/processed/risk/risk_index_month{m:02d}.tif') !=
                    _valid(ROOT + f'/Data/processed/risk_speed/risk_speedweighted_month{m:02d}.tif')).sum()) for m in range(1, 13)}
    check('T10b', 'monthly speed-weighted risk covers exactly the cells of plain risk (every month)', not any(mism.values()),
          'cells differing by month: ' + ', '.join(f'{m:02d}:{n}' for m, n in mism.items() if n) if any(mism.values()) else 'none')

# ---------------- T14  area iNaturalist counts = the map's iNaturalist layer (web.inat_sightings) inside the area (TEST-06, API-05)
with section('T14'):
    want = q("""SELECT count(*) AS n FROM web.inat_sightings s WHERE ST_Intersects(s.geom, ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)))""", (CCB,))[0]['n']
    got = rs['sightings']['totals']['inaturalist']
    check('T14', 'Cape Cod Bay SMA: iNaturalist count = records of the map layer inside the area', got == want, f'engine {got}, web.inat_sightings {want}')

n_fail = sum(r[3] == 'FAIL' for r in RES)
print(f'{len(RES)} checks, {n_fail} failed')
sys.exit(1 if n_fail else 0)
