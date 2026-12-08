"""Area analysis for the North Atlantic Right Whale Exposure Explorer dashboard (spec: Documents/AREA_ANALYSIS.md).

One function, summarize(q, geojson), returns every result for an area as a JSON-ready dict. q(sql, params) must run a
query and return a list of dicts; the API passes a psycopg 3 wrapper, the pipeline (s35) a psycopg2 one, so both use the
same code and give the same numbers.

Method (all on the Duke 5 km grid, CetMap_NA equal-area, SRID 910001):
  * cells: grid cells intersecting the area; weight f = fraction of the cell inside the area (exact intersection);
    'ocean' cells = cells in the Duke model domain or in the ocean (grid.cell.in_model OR grid.cell.ocean, GEBCO depth < 0):
    the database stores grid values there (since 2026-12-08; model-domain cells only before). Whale-based layers (density,
    risk, cumulative index) have values only inside the model, so their sums are unchanged; temperature, SDM, traffic and gear
    now count beyond it. Risk per area is divided by the modeled ocean area (model_km2), because risk outside the model is
    unknown, not zero.
  * sums  = sum(value x f); means = sum(value x f) / sum(f) over cells that have a value; coverage = that sum(f) / ocean sum(f).
  * expected whales per cell = Duke density (per 100 km2) x 25 km2 / 100.
  * products (e.g. whales x stressor) are summed per cell, never multiplied after aggregation.
"""
import calendar, json, math
import credits as CR           # sources.csv: licenses and credits (shared with the API and s34)
import cogs as CO              # grid layer -> COG path and STAC item (shared with the API and s36)

CELL_KM2 = 25.0
K = CELL_KM2 / 100.0                 # density (animals / 100 km2) -> animals per 5 km cell
MONTHS = [f'{m:02d}' for m in range(1, 13)]
MNAME = dict(zip(MONTHS, ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']))
SEASONS = {'winter_djf': 'winter (Dec–Feb)', 'spring_mam': 'spring (Mar–May)', 'summer_jja': 'summer (Jun–Aug)', 'fall_son': 'fall (Sep–Nov)'}
Z90 = 1.6449                          # 5th-95th percentile = +/- 1.645 SD
TRAFFIC_YEAR = 2025                   # day counts for SMA active fractions (as step 15)
MAX_VERTICES, MAX_KM2, MIN_KM2 = 500, 2_000_000, 1
# a cell counts only if more than a millionth of it (25 m2) is inside: below that the overlap is floating-point noise from
# reprojecting an edge that runs along a cell edge (port corridors: 1e-9..7e-9 of a cell); real overlaps start near 1e-6
MIN_F = 1e-6

V = {  # grid variables used (layer names in grid.layer)
    'dens': 'duke_density_2010_2019', 'dens0': 'duke_density_2003_2009', 'se': 'duke_se_2010_2019',
    'p05': 'duke_p05_2010_2019', 'p95': 'duke_p95_2010_2019', 'cv': 'duke_cv_2010_2019',
    'risk': 'risk__risk_index', 'risk_mt': 'risk_monthly_traffic__risk_mt', 'risk_sw': 'risk_speed__risk_speedweighted',
    'ais': 'ais_2025_mean_transits_5km', 'dfo': 'dfo_ais__dfo_ais_2025_vpd',
    'seg65': 'ais_speed__ais_speed__seg_ge65ft', 'seg65f': 'ais_speed__ais_speed__seg_ge65ft_over10kn', 'pl65': 'ais_speed__ais_speed__plethal_ge65ft',
    'segall': 'ais_speed__ais_speed__seg_all',
    'D_v': 'cumulative__stressor_vessel_traffic_rangewide_0to1', 'D_g': 'cumulative__stressor_fixed_gear_rangewide_0to1',
    'D_w': 'cumulative__stressor_wind_lease_rangewide_0to1',
    'lob': 'cumulative__fishing_pot_lobster_landings_lbs_2020_2024', 'pot': 'cumulative__fishing_pot_other_landings_lbs_2020_2024',
    'gill': 'cumulative__fishing_gillnet_sink_landings_lbs_2020_2024',
    'depth': 'covariates__cov_depth_m_5km',
    'bt_wy': 'temperature__bottomt_wy_mean_5km_cetmap', 'st_wy': 'temperature__sst_wy_mean_5km_cetmap', 'slope': 'covariates__cov_slope_deg_5km', 'shelf': 'covariates__cov_dist_shelfbreak200_km_5km',
    'bt_tr': 'temperature__bottomt_trend_2004_2026_c_per_decade_5km_cetmap', 'bt_p': 'temperature__bottomt_trend_2004_2026_pvalue_5km_cetmap',
    'st_tr': 'temperature__sst_trend_2004_2026_c_per_decade_5km_cetmap', 'st_p': 'temperature__sst_trend_2004_2026_pvalue_5km_cetmap',
    'bt_rc': 'temperature__bottomt_recent_change_wy2021_2026_vs_wy2011_202', 'st_rc': 'temperature__sst_recent_change_wy2021_2026_vs_wy2011_2020_5k',
    'bt_ch': 'temperature__bottomt_annual_change_5km_cetmap', 'st_ch': 'temperature__sst_annual_change_5km_cetmap',
}
for s in SEASONS: V['sdm_' + s] = 'sdm__sdm_suitability_tg_' + s

# title and units of each layer the engine reads, for the downloads list (report "Data downloads", DATA_LINKS.txt; workstream R)
LAYER_INFO = {
    'dens': ('Right whale density, 2010–2019 (Duke model v12.2)', 'animals per 100 km²'),
    'dens0': ('Right whale density, 2003–2009 (Duke model v12.2)', 'animals per 100 km²'),
    'se': ('Right whale density, standard error, 2010–2019 (Duke model)', 'animals per 100 km²'),
    'p05': ('Right whale density, 5th percentile, 2010–2019 (Duke model)', 'animals per 100 km²'),
    'p95': ('Right whale density, 95th percentile, 2010–2019 (Duke model)', 'animals per 100 km²'),
    'cv': ('Right whale density, coefficient of variation, 2010–2019 (Duke model)', 'ratio'),
    'risk': ('Relative vessel-strike risk, annual traffic', 'index'),
    'risk_mt': ('Relative vessel-strike risk, monthly traffic', 'index'),
    'risk_sw': ('Speed-weighted relative vessel-strike risk', 'index'),
    'ais': ('U.S. AIS vessel transits per year, 2025', 'transits per year'),
    'dfo': ('Canadian AIS vessels per day, 2025 (DFO)', 'vessels per day'),
    'seg65': ('AIS track segments, vessels ≥ 65 ft, 2025', 'segments per 5 km cell per month'),
    'seg65f': ('AIS track segments, vessels ≥ 65 ft above 10.5 kn, 2025', 'segments per 5 km cell per month'),
    'pl65': ('Mean lethality if struck, vessels ≥ 65 ft, 2025', 'probability (0–1)'),
    'segall': ('AIS track segments, all vessels, 2025', 'segments per 5 km cell per month'),
    'D_v': ('Stressor: vessel traffic (range-wide scaling)', 'index (0–1)'),
    'D_g': ('Stressor: fixed fishing gear (range-wide scaling)', 'index (0–1)'),
    'D_w': ('Stressor: wind leases (range-wide scaling)', 'index (0–1)'),
    'lob': ('Lobster pot landings, 2020–2024 average', 'lbs per year'),
    'pot': ('Other pot landings, 2020–2024 average', 'lbs per year'),
    'gill': ('Sink gillnet landings, 2020–2024 average', 'lbs per year'),
    'depth': ('Depth, mean per 5 km cell (GEBCO 2026)', 'm'),
    'bt_wy': ('Bottom temperature, water-year mean (GLORYS12)', '°C'),
    'st_wy': ('Sea surface temperature, water-year mean (GLORYS12)', '°C'),
    'slope': ('Seafloor slope (GEBCO 2026)', 'degrees'),
    'shelf': ('Distance to the 200 m isobath (negative = deeper)', 'km'),
    'bt_tr': ('Bottom temperature trend, WY2004–2026', '°C per decade'),
    'bt_p': ('Bottom temperature trend, WY2004–2026, p-value', 'p-value'),
    'st_tr': ('Sea surface temperature trend, WY2004–2026', '°C per decade'),
    'st_p': ('Sea surface temperature trend, WY2004–2026, p-value', 'p-value'),
    'bt_rc': ('Bottom temperature, recent change (WY2021–2026 minus WY2011–2020)', '°C'),
    'st_rc': ('Sea surface temperature, recent change (WY2021–2026 minus WY2011–2020)', '°C'),
    'bt_ch': ('Bottom temperature change, 2010–2020 minus 2003–2010', '°C'),
    'st_ch': ('Sea surface temperature change, 2010–2020 minus 2003–2010', '°C'),
}
for s in SEASONS: LAYER_INFO['sdm_' + s] = (f'SDM v1 habitat suitability, {SEASONS[s]} (target-group background)', 'relative suitability (0–1)')


class AreaError(ValueError):
    """Invalid or out-of-range area (message is safe to show to the user)."""


# ---------------------------------------------------------------- geometry and cells
# the area in EPSG:4326, repaired, polygons only, densified to 0.02 deg so edges keep following parallels and meridians
# after reprojection (PostGIS reprojects vertices only)
AREA_SQL = "ST_Segmentize(ST_CollectionExtract(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)), 3), 0.02)"


def check_geometry(q, gj, limit=True):
    r = q(f"""SELECT ST_NPoints(ST_GeomFromGeoJSON(%s)) AS npts, ST_Area(g::geography) / 1e6 AS km2, ST_IsEmpty(g) AS empty,
                     ST_AsGeoJSON(ST_Envelope(g)) AS bbox, ST_X(ST_PointOnSurface(g)) AS lon, ST_Y(ST_PointOnSurface(g)) AS lat,
                     ST_Intersects(ST_Transform(g, 910001), (SELECT ST_Extent(geom_cm)::geometry FROM grid.cell)::geometry(Polygon, 910001)) AS on_grid
              FROM (SELECT {AREA_SQL} AS g) a""", (gj, gj))[0]
    if r['empty'] or not r['km2']: raise AreaError('The shape has no area (draw at least three points).')
    if limit and r['npts'] > MAX_VERTICES: raise AreaError(f"The shape has {r['npts']} vertices; the limit is {MAX_VERTICES}.")
    if limit and r['km2'] > MAX_KM2: raise AreaError(f"The shape covers {r['km2']:,.0f} km²; the limit is {MAX_KM2:,} km².")
    if limit and r['km2'] < MIN_KM2: raise AreaError(f"The shape covers {r['km2']:.2f} km²; draw at least {MIN_KM2} km².")
    return r          # an area off the 5 km grid is allowed: overlap and sightings are still reported


def cells(q, gj, clip_key=None, centre=False, ocean_only=True):
    """[(cell_id, f)] for ocean cells of the area. clip_key (optional) restricts the area to a management layer from
    web.mgmt_pieces ('ch', 'sma', 'wind', 'sma:<zone>'). The area (and the clip layer) are cut into small pieces first;
    the pieces do not overlap, so a cell's fraction is the sum over pieces (exact, just faster).
    centre=True counts a cell fully if its centre is inside (the pipeline's method; used for verification)."""
    clip = ("""x AS (SELECT ST_Intersection(a.g, m.geom_cm) AS g FROM a JOIN web.mgmt_pieces m
                      ON m.key = %s AND a.g && m.geom_cm AND ST_Intersects(a.g, m.geom_cm)),""" if clip_key else
            "x AS (SELECT g FROM a),")
    fexpr = ("max(CASE WHEN ST_Intersects(ST_Centroid(c.geom_cm), x.g) THEN 1.0 ELSE 0.0 END)" if centre else
             "sum(ST_Area(ST_Intersection(c.geom_cm, x.g))) / 25e6")
    rows = q(f"""WITH a AS (SELECT ST_Subdivide(ST_Transform({AREA_SQL}, 910001), 128) AS g),
                 {clip.rstrip().rstrip(',')}
              SELECT c.cell_id, {fexpr} AS f
              FROM x JOIN grid.cell c ON c.geom_cm && x.g AND ST_Intersects(c.geom_cm, x.g)
              WHERE NOT ST_IsEmpty(x.g) AND ({'(c.in_model OR c.ocean)' if ocean_only else 'TRUE'})
              GROUP BY c.cell_id""",
             (gj, *((clip_key,) if clip_key else ())))    # parameter order follows the SQL text
    return [(r['cell_id'], min(1.0, float(r['f']))) for r in rows if r['f'] and r['f'] > MIN_F]


def _arrays(cl):
    return [c for c, _ in cl], [f for _, f in cl]


MAX_SHOWN_CELLS = 6000       # 'Show cells used' draws at most this many cells (the largest ready-made area has ~2,600)


def cell_features(q, gj):
    """The cells the analysis counts, as GeoJSON for the dashboard's 'Show cells used' layer: the same cells() call as
    summarize() (whole area, exact fractions, model domain only), each with f = fraction of the cell inside the area.
    Geometry is the cell as the map draws it (the web-mercator grid, grid.cell.geom_3857)."""
    cl = cells(q, gj)
    out = {'type': 'FeatureCollection', 'features': [], 'n_cells': len(cl), 'cells_sum': _r(sum(f for _, f in cl), 3),
           'too_many': len(cl) > MAX_SHOWN_CELLS}
    if not cl or out['too_many']: return out
    ids, fs = _arrays(cl)
    rows = q("""SELECT w.cell_id, w.f, ST_AsGeoJSON(ST_Transform(c.geom_3857, 4326), 5) AS g
                FROM unnest(%s::int[], %s::float8[]) AS w(cell_id, f) JOIN grid.cell c USING (cell_id)
                ORDER BY w.cell_id""", (ids, fs))
    out['features'] = [{'type': 'Feature', 'geometry': json.loads(r['g']),
                        'properties': {'cell_id': r['cell_id'], 'f': float(f"{float(r['f']):.6g}")}} for r in rows]   # 6 significant figures: slivers stay > 0
    return out


def agg(q, cl, vintage, names):
    """{variable: {period: stats}} with n, fw (sum f over cells with a value), s (sum v f), s2 (sum (v f)^2), mn, mx, f_lt05."""
    if not cl: return {}
    ids, fs = _arrays(cl)
    rows = q("""SELECT l.variable, l.period, count(*) AS n, sum(w.f) AS fw, sum(v.value * w.f) AS s, sum((v.value * w.f) ^ 2) AS s2,
                       min(v.value) AS mn, max(v.value) AS mx, coalesce(sum(w.f) FILTER (WHERE v.value < 0.05), 0) AS f_lt05
                FROM unnest(%s::int[], %s::float8[]) AS w(cell_id, f)
                JOIN grid.cell_value v ON v.cell_id = w.cell_id
                JOIN grid.layer l ON l.layer_id = v.layer_id
                WHERE l.vintage = %s AND l.variable = ANY(%s) GROUP BY 1, 2""", (ids, fs, vintage, list(names)))
    out = {}
    for r in rows: out.setdefault(r['variable'], {})[r['period']] = {k: (float(r[k]) if r[k] is not None else None) for k in ('n', 'fw', 's', 's2', 'mn', 'mx', 'f_lt05')}
    return out


def products(q, cl, vintage, pairs):
    """pairs: [(label, varA, periodA, varB, periodB)] -> {label: sum(a x b x f)} over cells where both have a value."""
    if not cl or not pairs: return {}
    ids = {(r['variable'], r['period']): r['layer_id'] for r in
           q("SELECT variable, period, layer_id FROM grid.layer WHERE vintage = %s AND variable = ANY(%s)",
             (vintage, list({p[1] for p in pairs} | {p[3] for p in pairs})))}
    pl = [(lab, ids.get((a, pa)), ids.get((b, pb))) for lab, a, pa, b, pb in pairs]
    pl = [p for p in pl if p[1] and p[2]]
    if not pl: return {}
    cid, fs = _arrays(cl)
    rows = q("""SELECT p.label, sum(av.value * bv.value * w.f) AS s
                FROM unnest(%s::text[], %s::int[], %s::int[]) AS p(label, a, b)
                CROSS JOIN unnest(%s::int[], %s::float8[]) AS w(cell_id, f)
                JOIN grid.cell_value av ON av.layer_id = p.a AND av.cell_id = w.cell_id
                JOIN grid.cell_value bv ON bv.layer_id = p.b AND bv.cell_id = w.cell_id
                GROUP BY p.label""", ([p[0] for p in pl], [p[1] for p in pl], [p[2] for p in pl], cid, fs))
    return {r['label']: float(r['s'] or 0) for r in rows}


def domain_totals(q, vintage, names):
    rows = q("SELECT variable, period, sum_value FROM grid.layer WHERE vintage = %s AND variable = ANY(%s)", (vintage, list(names)))
    return {(r['variable'], r['period']): float(r['sum_value'] or 0) for r in rows}


# ---------------------------------------------------------------- helpers
def _g(a, var, per='all', key='s'):
    v = a.get(var, {}).get(per)
    return v[key] if v else None


def _mean(a, var, per='all'):
    v = a.get(var, {}).get(per)
    return v['s'] / v['fw'] if v and v['fw'] else None


def _cov(a, var, per, focean):
    v = a.get(var, {}).get(per)
    return (v['fw'] / focean) if v and focean else 0.0


def _r(x, n=2):
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))): return None
    return round(x, n)


def _sig(x, sig=2):
    """Round to `sig` significant figures (for indices)."""
    if x is None or x == 0: return x
    return round(x, -int(math.floor(math.log10(abs(x)))) + sig - 1)


def active_fraction(st, en, month):
    """Share of the month's days inside the active period st..en ('MM-DD'), as step 15."""
    sm, sd = map(int, st.split('-')); em, ed = map(int, en.split('-'))
    n = calendar.monthrange(TRAFFIC_YEAR, month)[1]; days = 0
    for d in range(1, n + 1):
        k = (month, d); s = (sm, sd); e = (em, ed)
        days += (s <= k <= e) if s <= e else (k >= s or k <= e)
    return days / n


def overlap(q, gj, table, label_sql, where='TRUE', extra_sql="NULL"):
    """Intersection of the area with each feature group of a polygon table: km2 (geodesic). The clipped pieces of a group
    are dissolved (ST_Union) before measuring, so features that overlap within a group (several rows per wind lease,
    overlapping ENC features) are not counted twice (code review API-06)."""
    return q(f"""WITH a AS (SELECT {AREA_SQL} AS g)
                 SELECT {label_sql} AS name, {extra_sql} AS extra,
                        ST_Area(ST_CollectionExtract(ST_Union(ST_CollectionExtract(
                            ST_Intersection(a.g, ST_CollectionExtract(ST_MakeValid(t.geom), 3)), 3)), 3)::geography) / 1e6 AS km2
                 FROM {table} t, a WHERE ST_Intersects(t.geom, a.g) AND {where} GROUP BY 1, 2 ORDER BY 3 DESC""", (gj,))


# ---------------------------------------------------------------- the rasters behind a result (workstream R)
def _group(key, variable, title, units, band, files, use):
    """One downloads row: a layer (variable) with its periods' COGs; source and license by the COG (as its STAC item)."""
    ids = []
    for f in files:
        for i in CR.match('cog', f['cog']):
            if i not in ids: ids.append(i)
    lic = CR.file_license(ids)
    return {'key': key, 'variable': variable, 'title': title, 'units': units, 'band': band, 'use': use,
            'license': {'spdx': lic['license_spdx'], 'name': lic['license_name'], 'url': lic['license_url'] or lic['terms_url']},
            'sources': [{'source_id': i, 'name': CR.BY_ID[i]['name']} for i in ids if i not in (CR.PROJECT, CR.PROJECT_NC)],
            'files': files}


def layers_used(q, vintage, on_grid=True):
    """Every grid layer the analysis reads (agg/products over V, all periods), grouped by variable, each period with its COG
    (path under the vintage folder, public download path, STAC item), plus the hillshade the report map draws. One list for the
    report, the data ZIP and the tests, so nothing is guessed in the page. Off the grid only the hillshade is listed."""
    out = []
    if on_grid:
        by = {}
        for r in q('SELECT variable, period, source_path FROM grid.layer WHERE vintage = %s AND variable = ANY(%s)', (vintage, list(V.values()))):
            by.setdefault(r['variable'], []).append(r)
        for k, var in V.items():
            if var not in by: continue
            files, band = [], None
            for r in sorted(by[var], key=lambda r: r['period']):
                c = CO.cog_rel(var, r['period'], r['source_path'])
                if not c: continue
                band = c[1]
                files.append({'period': r['period'], 'cog': c[0], 'href': CO.cog_href(vintage, c[0]), 'stac': CO.stac_href(vintage, c[0])})
            if files: out.append(_group(k, var, *LAYER_INFO[k], band, files, 'analysis'))
    h = CO.HILLSHADE
    out.append(_group('hillshade', None, 'Hillshade, 1 km (relief on the report map; GEBCO 2026)', 'shade (0–255)', None,
                      [{'period': 'all', 'cog': h, 'href': CO.cog_href(vintage, h), 'stac': CO.stac_href(vintage, h)}], 'report map'))
    return out


def cog_files(res):
    """The distinct COGs (paths under the vintage folder) of a result's layers_used, in list order."""
    out = []
    for g in res.get('layers_used') or []:
        for f in g['files']:
            if f['cog'] not in out: out.append(f['cog'])
    return out


def period_label(p):
    return MNAME.get(p) or (p.upper() if p.startswith('wy') else p)


# ---------------------------------------------------------------- main
PARTIAL_F = 0.98          # a cell counts as 'partly covered' below 98% inside the area
NARROW_PCT = 50.0         # narrow-area caveat when more than half of the area is in partly covered cells


def summarize(q, gj, name='Drawn area', area_id=None, kind='drawn', limit=True, centre=False):
    if isinstance(gj, dict): gj = json.dumps(gj)
    vintage = q('SELECT grid.current_vintage() AS v')[0]['v']     # vintage of the latest successful load (code review API-08)
    geo = check_geometry(q, gj, limit=limit)
    cl = cells(q, gj, centre=centre)
    focean = sum(f for _, f in cl)
    ocean_km2 = focean * CELL_KM2
    # the part of the area's ocean that the whale model covers: the denominator for risk per area
    mids = {r['cell_id'] for r in q('SELECT cell_id FROM grid.cell WHERE cell_id = ANY(%s) AND in_model', ([c for c, _ in cl],))} if cl else set()
    model_km2 = sum(f for c, f in cl if c in mids) * CELL_KM2
    # share of the area that lies in cells it only partly covers: grid values are cell averages spread evenly over each
    # cell, so a narrow area (a shipping lane) gets an even share of its cells' traffic even if the traffic is all inside it
    partial = 100 * sum(f for _, f in cl if f < PARTIAL_F) / focean if focean else None
    res = {'area': {'id': area_id, 'name': name, 'kind': kind, 'area_km2': _r(geo['km2'], 1), 'ocean_km2': _r(ocean_km2, 1),
                    'model_km2': _r(model_km2, 1), 'in_model': model_km2 > 0, 'n_cells': len(cl), 'vintage': vintage, 'centroid': [_r(geo['lon'], 4), _r(geo['lat'], 4)],
                    'on_grid': bool(cl), 'touches_grid': bool(geo['on_grid']),
                    'partial_cell_share_pct': _r(partial, 1), 'narrow': bool(partial is not None and partial > NARROW_PCT)}}
    if cl:
        grid_results(q, res, gj, cl, vintage, focean, ocean_km2, centre, model_km2)
        if not model_km2 and res.get('whales'):           # outside the whale model: no whale numbers (unknown, not zero)
            res['whales'].update(annual_mean=None, max_expected=None, peak_months=[])
            res['cumulative'] = None                      # the index is expected whales x stressors
            for rows in (res['whales'].get('inside') or {}).values():
                for x in rows: x['expected'] = None
            if res.get('gear'): res['gear']['whale_gear_overlap_monthly'] = [{'month': p, 'value': None} for p in MONTHS]
    else:
        for k in ('whales', 'risk', 'vessels', 'gear', 'cumulative', 'environment', 'sdm'): res[k] = None
    context_results(q, res, gj, geo['km2'])
    res['summary'] = sentences(res)
    res['caveats'], res['sources'], res['licenses'] = CAVEATS, SOURCES, LICENSES
    res['layers_used'] = layers_used(q, vintage, bool(cl))
    return res


def grid_results(q, res, gj, cl, vintage, focean, ocean_km2, centre=False, model_km2=None):
    """Everything computed from the 5 km grid (whales, risk, vessels, gear, cumulative index, environment, SDM)."""
    a = agg(q, cl, vintage, V.values())
    if model_km2 is None: model_km2 = ocean_km2           # risk per area: per modeled ocean km2 (risk outside the model is unknown)
    dom = domain_totals(q, vintage, [V['dens'], V['risk'], V['risk_mt'], V['risk_sw']])

    # ---- whales
    wm = []
    for p in MONTHS:
        e = _g(a, V['dens'], p); e = e * K if e is not None else None
        s2 = _g(a, V['se'], p, 's2')
        ind = Z90 * math.sqrt(s2) * K if s2 is not None else None
        tot = dom.get((V['dens'], p))
        wm.append({'month': p, 'expected': _r(e, 2),
                   'range_correlated': [_r((_g(a, V['p05'], p) or 0) * K, 2), _r((_g(a, V['p95'], p) or 0) * K, 2)] if e is not None else None,
                   'range_independent': [_r(max(0, e - ind), 2), _r(e + ind, 2)] if e is not None and ind is not None else None,
                   'share_of_model_pct': _r(100 * e / (tot * K), 2) if e is not None and tot else None,
                   'model_coverage_pct': _r(100 * _cov(a, V['dens'], p, focean), 1),
                   'cv_mean': _r(_mean(a, V['cv'], p), 3),
                   'expected_2003_2009': _r((_g(a, V['dens0'], p) or 0) * K, 2) if _g(a, V['dens0'], p) is not None else None})
    ex = [w['expected'] or 0 for w in wm]
    peak = sorted(range(12), key=lambda i: -ex[i])[:3]
    res['whales'] = {'monthly': wm, 'annual_mean': _r(sum(ex) / 12, 2), 'peak_months': [MONTHS[i] for i in peak if ex[i] > 0],
                     'max_expected': _r(max(ex), 2)}

    # ---- strike risk
    rm = []
    for p in MONTHS:
        r1, r2, r3 = (_g(a, V[k], p) for k in ('risk', 'risk_mt', 'risk_sw'))
        rm.append({'month': p, 'risk_annual_traffic': _sig(r1, 4), 'risk_monthly_traffic': _sig(r2, 4), 'risk_speed_weighted': _sig(r3, 4),
                   'share_of_domain_risk_pct': _r(100 * r1 / dom[(V['risk'], p)], 2) if r1 is not None and dom.get((V['risk'], p)) else None,
                   'risk_per_1000km2': _sig(1000 * r1 / model_km2, 4) if r1 is not None and model_km2 else None})
    res['risk'] = {'monthly': rm}

    # risk inside active SMAs: risk in (area ∩ zone) x share of the month the zone is active
    zones = q(f"""WITH a AS (SELECT {AREA_SQL} AS g) SELECT zone_name, start_mmdd, end_mmdd FROM regulatory.speed_zones_us_sma z, a
                  WHERE ST_Intersects(z.geom, a.g)""", (gj,))
    in_act = {p: [0.0, 0.0, 0.0, 0.0] for p in MONTHS}      # risk, speed-weighted risk, segments >= 65 ft, of which > 10 kn
    for z in zones:
        zc = cells(q, gj, clip_key='sma:' + z['zone_name'], centre=centre)   # exact fractions of cell inside (area ∩ zone), as step 15
        za = agg(q, zc, vintage, [V['risk'], V['risk_sw'], V['seg65'], V['seg65f']])
        for i, p in enumerate(MONTHS):
            af = active_fraction(z['start_mmdd'], z['end_mmdd'], i + 1)
            in_act[p][0] += af * (_g(za, V['risk'], p) or 0); in_act[p][1] += af * (_g(za, V['risk_sw'], p) or 0)
            if af == 1.0:         # speeds: fully active months only (AIS speeds are monthly, so a part-active month mixes in inactive days)
                in_act[p][2] += _g(za, V['seg65'], p) or 0; in_act[p][3] += _g(za, V['seg65f'], p) or 0
    for row, p in zip(rm, MONTHS):
        r1, r3 = _g(a, V['risk'], p), _g(a, V['risk_sw'], p)
        row['pct_in_active_sma'] = _r(min(100.0, 100 * in_act[p][0] / r1), 1) if r1 else None
        row['pct_speed_weighted_in_active_sma'] = _r(min(100.0, 100 * in_act[p][1] / r3), 1) if r3 else None
    rr = [_g(a, V['risk'], p) or 0 for p in MONTHS]          # unrounded monthly values (API-11)
    res['risk']['peak_months'] = [MONTHS[i] for i in sorted(range(12), key=lambda i: -rr[i])[:3] if rr[i] > 0]
    res['risk']['annual_sum'] = _sig(sum(rr), 4)
    res['risk']['annual_per_1000km2'] = _sig(1000 * sum(rr) / model_km2, 4) if model_km2 else None

    # ---- vessels
    vm = []
    seg = products(q, cl, vintage, [(p, V['pl65'], p, V['seg65'], p) for p in MONTHS])
    for p in MONTHS:
        s65, s65f, sall = _g(a, V['seg65'], p), _g(a, V['seg65f'], p), _g(a, V['segall'], p)
        vm.append({'month': p, 'segments_all': _r(sall, 0), 'segments_ge65ft': _r(s65, 0),
                   'pct_ge65ft_over_10kn': _r(100 * s65f / s65, 1) if s65 else None,
                   'mean_p_lethal_ge65ft': _r(seg.get(p, 0) / s65, 3) if s65 else None,
                   'dfo_vessels_per_day_mean': _r(_mean(a, V['dfo'], p), 2), 'dfo_coverage_pct': _r(100 * _cov(a, V['dfo'], p, focean), 1)})
    for row, p in zip(vm, MONTHS):                    # inside SMAs in months they are active all month, where the 10-kn rule applies
        row['segments_ge65ft_in_active_sma'] = _r(in_act[p][2], 0)
        row['pct_ge65ft_over_10kn_in_active_sma'] = _r(100 * in_act[p][3] / in_act[p][2], 1) if in_act[p][2] > 0 else None
    sa, sf = sum(in_act[p][2] for p in MONTHS), sum(in_act[p][3] for p in MONTHS)
    res['vessels'] = {'ais_mean_transits': _r(_mean(a, V['ais']), 1), 'ais_coverage_pct': _r(100 * _cov(a, V['ais'], 'all', focean), 1),
                      'monthly': vm, 'active_sma': {'segments_ge65ft': _r(sa, 0), 'pct_ge65ft_over_10kn': _r(100 * sf / sa, 1) if sa > 0 else None}}

    # ---- fixed gear and cumulative index (range-wide fixed references)
    gcov = _cov(a, V['D_g'], 'all', focean)
    gear = {'coverage_pct': _r(100 * gcov, 1),
            'landings_lbs_per_year': {k: _r((_g(a, V[k]) or 0) * 100, -2) if _g(a, V[k]) is not None else None
                                      for k in ('lob', 'pot', 'gill')}}
    pairs = []
    for p in MONTHS:
        for d in ('D_v', 'D_g', 'D_w'): pairs.append((f'{d}|{p}', V['dens'], p, V[d], 'all'))
    pr = products(q, cl, vintage, pairs)
    cm = [{'month': p, 'S_vessel': _sig(pr.get(f'D_v|{p}', 0) * K, 4), 'S_gear': _sig(pr.get(f'D_g|{p}', 0) * K, 4) if gcov > 0 else None,
           'S_wind': _sig(pr.get(f'D_w|{p}', 0) * K, 4)} for p in MONTHS]
    gear['whale_gear_overlap_monthly'] = [{'month': c['month'], 'value': c['S_gear']} for c in cm]
    res['gear'] = gear
    res['cumulative'] = {'monthly': cm, 'weights_default': {'vessel': 1.0, 'gear': 1.0, 'wind': 0.3},
                         'gear_coverage_pct': gear['coverage_pct'],
                         'note': 'Index = sum over cells of expected whales x (w_v D_vessel + w_g D_gear + w_w D_wind); D scaled 0-1 against fixed range-wide references.'}

    # ---- whales inside management areas (part of this area inside each)
    inside = {}
    for key, ck in (('critical_habitat', 'ch'), ('sma_any_season', 'sma'), ('wind_leases', 'wind')):
        sc = cells(q, gj, clip_key=ck, centre=centre)        # same cell method as the whole area (API-09)
        sa = agg(q, sc, vintage, [V['dens']]) if sc else {}
        inside[key] = [{'month': p, 'expected': _r((_g(sa, V['dens'], p) or 0) * K, 2)} for p in MONTHS]
    res['whales']['inside'] = inside

    # ---- environment and habitat
    def sig_share(tr, pv):
        v = a.get(V[pv], {}).get('all')
        return _r(100 * v['f_lt05'] / v['fw'], 1) if v and v['fw'] else None
    res['environment'] = {
        'depth_m': {'mean': _r(_mean(a, V['depth']), 0), 'min': _r(_g(a, V['depth'], 'all', 'mn'), 0), 'max': _r(_g(a, V['depth'], 'all', 'mx'), 0)},
        'slope_deg_mean': _r(_mean(a, V['slope']), 2), 'dist_to_200m_isobath_km_mean': _r(_mean(a, V['shelf']), 1),
        'bottom_temp_trend_c_per_decade': _r(_mean(a, V['bt_tr']), 2), 'bottom_trend_significant_pct': sig_share('bt_tr', 'bt_p'),
        'surface_temp_trend_c_per_decade': _r(_mean(a, V['st_tr']), 2), 'surface_trend_significant_pct': sig_share('st_tr', 'st_p'),
        'bottom_temp_recent_change_c': _r(_mean(a, V['bt_rc']), 2), 'surface_temp_recent_change_c': _r(_mean(a, V['st_rc']), 2),
        'bottom_temp_change_eras_c': _r(_mean(a, V['bt_ch']), 2), 'surface_temp_change_eras_c': _r(_mean(a, V['st_ch']), 2),
        'temperature_coverage_pct': _r(100 * _cov(a, V['bt_tr'], 'all', focean), 1)}
    res['sdm'] = {s: _r(_mean(a, V['sdm_' + s]), 3) for s in SEASONS}
    res['environment']['temperature_by_water_year'] = temperature_series(q, a, cl, vintage)


DEEP_M = 150.0   # the deep-water series uses cells deeper than this (the Gulf of Maine deep-basin warming is a deep-water signal)


def temperature_series(q, a, cl, vintage):
    """Area-weighted GLORYS12 bottom and surface temperature for each water year (Oct-Sep), plus bottom temperature over the
    area's cells deeper than DEEP_M when it has any. Values are means of the 5 km cells (bilinear from the 1/12 degree model)."""
    wys = sorted({p for p in a.get(V['bt_wy'], {})}, key=lambda p: int(p[2:]))
    if not wys: return None
    ids = [c for c, _ in cl]
    deep = q("""SELECT v.cell_id FROM grid.cell_value v JOIN grid.layer l USING (layer_id)
                 WHERE l.variable = %s AND l.vintage = %s AND v.cell_id = ANY(%s) AND v.value <= %s""", (V['depth'], vintage, ids, -DEEP_M))
    dset = {r['cell_id'] for r in deep}
    cld = [(c, f) for c, f in cl if c in dset]
    ad = agg(q, cld, vintage, [V['bt_wy']]) if cld else {}
    fo = sum(f for _, f in cl) or 1.0
    rows = [{'water_year': int(p[2:]), 'bottom_c': _r(_mean(a, V['bt_wy'], p), 2), 'surface_c': _r(_mean(a, V['st_wy'], p), 2),
             'bottom_deep_c': _r(_mean(ad, V['bt_wy'], p), 2) if cld else None} for p in wys]
    return {'rows': rows, 'deep_threshold_m': DEEP_M, 'deep_share_pct': _r(100 * sum(f for _, f in cld) / fo, 1),
            'note': 'GLORYS12 reanalysis (a data-assimilating model), water years Oct-Sep; area-weighted means of 5 km cells.'}



# ---------------------------------------------------------------- plain-language summary
def context_results(q, res, gj, km2):
    """Results that do not need the grid: overlap with management and ocean-use polygons, wind leases, sightings."""
    # ---- overlap with management and ocean-use polygons
    tot = km2
    def ov(group, rows, note=None):
        # capped at 100%: an area drawn from the layer itself measures up to ~0.2% larger than the densified area outline
        return [{'group': group, 'name': r['name'], 'km2': _r(float(r['km2']), 1), 'pct_of_area': _r(min(100.0, 100 * float(r['km2']) / tot), 1),
                 'detail': r['extra'], 'note': note} for r in rows if r['km2'] and float(r['km2']) > 0.01]
    O = []
    O += ov('Critical habitat', overlap(q, gj, 'regulatory.narw_critical_habitat_us_ca', 'unit', extra_sql='country'))
    O += ov('U.S. Seasonal Management Area', overlap(q, gj, 'regulatory.speed_zones_us_sma', "zone_name || ' SMA'",
                                                    extra_sql="'active ' || start_mmdd || ' to ' || end_mmdd || '; 10 kn, vessels >= 65 ft'"))
    O += ov('DMA / Slow Zone (snapshot)', overlap(q, gj, 'regulatory.speed_zones_us_dma_snapshot', 'name',
                                                  extra_sql="'expires ' || expdate || ' (snapshot ' || snapshot_date || ')'"), 'voluntary; dated snapshot')
    O += ov('Canadian speed zone (2026)', overlap(q, gj, 'regulatory.speed_zones_ca_tc_2026', 'zone_name', extra_sql='zone_class'), 'typed from the Interim Order; unofficial')
    O += ov('Shipping (NOAA ENC)', overlap(q, gj, 'regulatory.shipping_regs_enc', 'themelayer', "themelayer <> 'Speed Restrictions/Right Whales'"))
    O += ov('Wind lease areas', overlap(q, gj, 'regulatory.wind_leases_boem', "'BOEM wind leases (all)'",
                                        extra_sql="NULL"))
    O += ov('2022 proposed speed zones', overlap(q, gj, 'regulatory.speed_zones_us_proposed_2022', 'ssz'), 'proposal withdrawn by NMFS, 15 Jan 2025')
    O += ov('DFO 2025 habitat', overlap(q, gj, 'science.dfo_2025_important_habitat_digitized', "category || ' (' || version || ')'"), 'digitized from a report figure; unofficial')
    res['overlap'] = O
    leases = q(f"""WITH a AS (SELECT {AREA_SQL} AS g) SELECT lease_number, max(company) AS company, max(project_name_1) AS project
                   FROM regulatory.wind_leases_boem t, a WHERE ST_Intersects(t.geom, a.g) GROUP BY lease_number ORDER BY 1""", (gj,))
    res['wind_leases'] = leases

    # ---- sightings (context)
    sy = q(f"""WITH a AS (SELECT {AREA_SQL} AS g)
               SELECT year, source_group, count(*) AS n FROM web.sightings s, a WHERE ST_Intersects(s.geom, a.g) AND year IS NOT NULL
               GROUP BY 1, 2 ORDER BY 1""", (gj,))
    # the map's community-sightings layer: licensed records with a usable location only (code review API-05)
    iy = q(f"""WITH a AS (SELECT {AREA_SQL} AS g)
               SELECT s.year, count(*) AS n FROM web.inat_sightings s, a
               WHERE ST_Intersects(s.geom, a.g) GROUP BY 1 ORDER BY 1""", (gj,))
    by = {}
    for r in sy:
        if r['source_group'] == 'iNaturalist': continue                     # counted from the iNaturalist table instead
        by.setdefault(r['year'], {'year': r['year'], 'survey_other': 0, 'happywhale': 0, 'acoustic_days': 0, 'inaturalist': 0})
        key = {'Happywhale': 'happywhale', 'SanctSound acoustic': 'acoustic_days'}.get(r['source_group'], 'survey_other')   # new OBIS groups count as survey/other (API-10)
        by[r['year']][key] += r['n']
    for r in iy:
        by.setdefault(r['year'], {'year': r['year'], 'survey_other': 0, 'happywhale': 0, 'acoustic_days': 0, 'inaturalist': 0})
        by[r['year']]['inaturalist'] += r['n']
    res['sightings'] = {'by_year': [by[y] for y in sorted(by)],
                        'totals': {k: sum(v[k] for v in by.values()) for k in ('survey_other', 'happywhale', 'acoustic_days', 'inaturalist')}}



def _mlist(ms):
    return ', '.join(MNAME[m] for m in ms)


def _f(x, fmt):
    return format(x, fmt) if isinstance(x, (int, float)) else 'n/a'


def sentences(r):
    """Plain-language summary; every sentence names the model or data and avoids calling an index a probability."""
    out = []
    w = r.get('whales')
    if not r['area']['on_grid'] and r['area'].get('touches_grid'):
        out.append('This area contains no ocean cells of the 5 km analysis grid (it is land or too small), so grid-based results are not available.')
    elif not r['area']['on_grid']:
        out.append('This area lies outside the 5 km analysis grid (the Duke density model and the U.S. AIS products), so whale, '
                   'risk and vessel results are not available; overlap with management areas and sighting records are shown instead.')
    elif not r['area'].get('in_model', True):
        out.append('This area lies outside the Duke whale density model, so expected whales, relative strike risk and the cumulative index '
                   'are not estimated here (unknown, not zero); ocean temperature, habitat suitability (SDM) and vessel traffic are shown where they cover it.')
    elif w and w['peak_months']:
        p = w['peak_months'][0]; m = next(x for x in w['monthly'] if x['month'] == p)
        rng = m['range_correlated'] or [None, None]
        out.append(f"The Duke model (2010–2019) expects about {_f(m['expected'], '.1f')} right whales in this area in {MNAME[p]} "
                   f"(rough range {_f(rng[0], '.1f')}–{_f(rng[1], '.1f')}), {_f(m['share_of_model_pct'], '.1f')}% of the whales it models that month. "
                   f"Expected numbers are highest in {_mlist(w['peak_months'])}.")
    else:
        out.append('The Duke density model expects essentially no right whales in this area in any month.')
    if w and r['area'].get('in_model', True):
        cov = [x['model_coverage_pct'] or 0 for x in w['monthly']]
        if min(cov) < 90:
            out.append(f"The density model covers {min(cov):.0f}–{max(cov):.0f}% of the area's ocean depending on the month; "
                       'whales outside the model footprint are not counted.')
    rk = r.get('risk')
    if rk and rk['peak_months']:
        p = rk['peak_months'][0]; m = next(x for x in rk['monthly'] if x['month'] == p)
        s = f"Relative vessel-strike risk (an index, not a probability) peaks in {MNAME[p]}"
        if m.get('share_of_domain_risk_pct') is not None: s += f", when the area holds {m['share_of_domain_risk_pct']:.1f}% of the modeled risk"
        if m.get('pct_in_active_sma') is not None: s += f"; {m['pct_in_active_sma']:.0f}% of the area's risk that month is inside an active SMA"
        out.append(s + '.')
    ov = r.get('overlap') or []
    parts = []
    for grp, txt in (('Critical habitat', 'is designated critical habitat'), ('U.S. Seasonal Management Area', 'is inside an SMA (seasonal)'),
                     ('Canadian speed zone (2026)', 'is inside a Canadian 2026 speed zone'), ('Wind lease areas', 'is in BOEM wind lease areas')):
        pct = sum(o['pct_of_area'] or 0 for o in ov if o['group'] == grp)
        if pct > 0: parts.append(f"{pct:.1f}% {txt}" if pct < 10 else f"{pct:.0f}% {txt}")
    if parts: out.append('Of the area, ' + '; '.join(parts) + '.')
    vs = r.get('vessels')
    if vs:
        s65 = sum(x['segments_ge65ft'] or 0 for x in vs['monthly'])
        if s65 > 0:
            f10 = sum((x['pct_ge65ft_over_10kn'] or 0) * (x['segments_ge65ft'] or 0) for x in vs['monthly']) / s65
            s_ = f"In 2025 AIS tracks, vessels 65 ft or longer were above 10.5 knots on {f10:.0f}% of their track segments in this area over the whole year"
            act = vs.get('active_sma') or {}
            if act.get('pct_ge65ft_over_10kn') is not None and act.get('segments_ge65ft', 0) >= 20:
                s_ += (f"; inside SMAs in months they were active throughout, where the 10-knot rule applies, {act['pct_ge65ft_over_10kn']:.0f}% of "
                       f"{act['segments_ge65ft']:,.0f} segments were above 10.5 knots (segment-average speeds, so a 0.5-knot margin over the 10-knot limit; not NOAA's distance-based metric)")
            out.append(s_ + '.')
    g = r.get('gear')
    if g is not None:
        cov = g['coverage_pct'] or 0
        if cov > 0:
            L = g['landings_lbs_per_year']
            tot = sum(v or 0 for v in L.values())
            s_ = (f"Fixed-gear landings (NOAA Fishing Footprints, 2020–2024 average) were about {tot:,.0f} lbs a year in this area: "
                  f"lobster pots {L['lob'] or 0:,.0f}, other pots {L['pot'] or 0:,.0f}, sink gillnets {L['gill'] or 0:,.0f}")
            if cov < 99.5:
                s_ += (f"; these data cover {cov:.0f}% of the area, and the rest (Canadian or southeastern U.S. waters) has no gear data, "
                       "so gear is left out of the cumulative index there")
            out.append(s_ + '.')
        else:
            out.append('There are no fixed-gear data for this area (the Fishing Footprints cover U.S. waters from Maine to North Carolina)'
                       + (', so the cumulative index here leaves gear out' if r.get('cumulative') else '') + '; that does not mean there is no gear.')
    if r['area'].get('kind') == 'port':
        out.append('This shipping approach corridor is every 5 km grid cell that the routing measures (traffic lanes, separation zones, '
                   'precautionary areas, recommended routes or fairways) cross, so it includes whales and vessels near the lanes as well as in them; '
                   'the lanes themselves are drawn on the map.')
    elif r['area'].get('narrow'):
        out.append(f"{r['area']['partial_cell_share_pct']:.0f}% of this area lies in 5 km cells it only partly covers. Grid values are cell averages "
                   "spread evenly over each cell, so if vessel traffic is concentrated inside the area (a shipping lane, for example), traffic and "
                   "relative risk here are understated; a wider area or a shipping approach corridor avoids this.")
    t = (r.get('sightings') or {}).get('totals')
    if t and sum(t.values()):
        out.append(f"Sighting records: {t['survey_other']:,} survey and other records, {t['inaturalist']:,} iNaturalist (locations generalized), "
                   f"{t['happywhale']:,} Happywhale and {t['acoustic_days']:,} acoustic detection-days; these reflect search effort as much as whales.")
    e = r.get('environment')
    if e and e['bottom_temp_trend_c_per_decade'] is not None:
        out.append(f"Bottom water (GLORYS12 model) changed by {e['bottom_temp_trend_c_per_decade']:+.2f} °C per decade on average over WY2004–2026; "
                   f"the trend is statistically significant on {_f(e['bottom_trend_significant_pct'], '.0f')}% of the area.")
    ts = (e or {}).get('temperature_by_water_year')
    if ts and (ts.get('deep_share_pct') or 0) >= 5:
        dr = [x for x in ts['rows'] if x['bottom_deep_c'] is not None]
        if dr:
            pk = max(dr, key=lambda x: x['bottom_deep_c']); last = dr[-1]
            out.append(f"In the part of this area deeper than {ts['deep_threshold_m']:.0f} m ({math.floor(ts['deep_share_pct'] + 0.5)}% of it), bottom water was warmest in "
                       f"WY{pk['water_year']} ({pk['bottom_deep_c']:.1f} °C) and was {last['bottom_deep_c']:.1f} °C in WY{last['water_year']} (GLORYS12 model).")
    return out


CAVEATS = [
    "Expected whales are Duke model (v12.2, 2010–2019) expected values, not counts; the model covers mostly U.S. waters and its footprint changes by month.",
    "The 'rough range' sums per-cell 5th and 95th percentiles, which treats cells as fully correlated and is too wide; the independent-cells range is too narrow. The true uncertainty lies between them.",
    "Relative strike risk = expected whales x vessel transits. It ranks places and months; it is not a probability of a strike or a death.",
    "Vessel traffic is 2025 AIS: U.S. waters from MarineCadastre transit counts, Canadian waters from DFO vessels per day (a different metric, reported separately). Small craft without AIS are missing.",
    "The cumulative index uses stated weights (vessels 1, fixed gear 1, wind 0.3) and stressors scaled 0–1 against fixed range-wide references; it ranks combined pressure, it is not an impact estimate.",
    "Fixed-gear landings (NOAA Fishing Footprints, 2020–2024, from U.S. Vessel Trip Reports) are a proxy for gear presence, not a count of lines in the water. They cover U.S. waters from Maine to North Carolina; Canadian gear (e.g. Gulf of St. Lawrence snow crab) and U.S. Southeast gear are not included. Lobster effort is under-reported before 2024. Values were read from NOAA's map service at 4 points per 5 km cell.",
    "Sightings are not effort-corrected. iNaturalist locations are obscured by about 28 km; acoustic records are daily detections at a hydrophone.",
    "Temperatures are from the GLORYS12 reanalysis (a model); significance shares do not correct for testing many cells.",
    "Areas are summarized on the 5 km grid: cells cut by the boundary count by the fraction inside; land is excluded. Each cell's values are spread evenly over the cell, so for areas narrower than a few cells (a single shipping lane) traffic and risk can be understated; shipping approach corridors use whole cells for this reason.",
    "Independent analysis by Conklin Geospatial, https://conklingeospatial.com. Not a regulatory product; not for navigation.",
]
# sources and licenses behind every area result: from the tracked list infra/api/sources.csv (credits.py, workstream L)
SOURCE_IDS = CR.AREA_IDS
SOURCES = [f"{CR.BY_ID[i]['name']} ({CR.BY_ID[i]['provider']}); {CR.BY_ID[i]['license_name']}" for i in SOURCE_IDS]
LICENSES = [{k: CR.BY_ID[i][k] for k in ('source_id', 'name', 'provider', 'license_spdx', 'license_name', 'license_url', 'credit',
                                       'conditions', 'terms_url')} for i in SOURCE_IDS]


# ---------------------------------------------------------------- download bundle (files for the zip)
README = """North Atlantic Right Whale Exposure Explorer: area data bundle
======================================
Area: {name}
Area id: {id}   |   Area: {area_km2} km2 (ocean on the 5 km grid: {ocean_km2} km2; inside the whale model: {model_km2} km2)   |   Data vintage: {vintage}
Generated by the North Atlantic Right Whale Exposure Explorer, an independent analysis by Conklin Geospatial
(https://conklingeospatial.com). Not a regulatory product; not for navigation.

Files
-----
area.geojson             the area analyzed (EPSG:4326)
summary.txt              plain-language summary, limitations and sources
LICENSES.txt             the license, required credit and terms of every source, and this bundle's own license
obis_datasets.csv        every OBIS dataset behind the sighting records and the SDM, with its license and citation
monthly_results.csv      one row per month (definitions below)
overlap.csv              overlap with management and ocean-use areas (km2 and % of the area)
sightings_by_year.csv    sighting records by year and source
temperature_by_water_year.csv  GLORYS12 bottom and surface temperature (°C) per water year (Oct-Sep), area-weighted; bottom_deep_c =
                         cells deeper than 150 m only (empty if the area has none)
results.json             every result, as returned by the dashboard API
DATA_LINKS.txt           the rasters behind these results: for every layer, the full COG download and its STAC item, and
                         how to open a COG in place (no download) in QGIS, GDAL or rasterio
cogs/                    {cogs_line}

Method
------
All grid results use the Duke 5 km grid (CetMap_NA equal-area). Cells cut by the area's edge count by the fraction of the
cell inside the area (exact intersection); land cells are excluded. Expected whales per cell = Duke density (animals per
100 km2) x 25 km2 / 100.

monthly_results.csv columns
---------------------------
expected_whales              Duke model v12.2 (2010-2019) expected number of whales in the area (a model value, not a count)
range_corr_low/high          sum of per-cell 5th / 95th percentiles: assumes cells fully correlated, so too wide
range_indep_low/high         expected +/- 1.645 x sqrt(sum of squared per-cell SEs): assumes independent cells, so too narrow
share_of_model_pct           expected whales in the area / expected whales in the whole model domain that month
model_coverage_pct           share of the area's ocean inside the Duke model footprint that month
cv_mean                      area-weighted mean of the Duke per-cell coefficient of variation
expected_whales_2003_2009    the same for the earlier model era
whales_in_critical_habitat   expected whales in the part of the area that is designated critical habitat (U.S. or Canada)
whales_in_sma                expected whales in the part of the area inside a U.S. SMA (any season)
whales_in_wind_leases        expected whales in the part of the area inside BOEM wind lease outlines
risk_annual_traffic          relative strike risk = sum of expected whales x AIS transits per year (2025, average 100 m cell); an index, not a probability
risk_monthly_traffic         as above with each cell's traffic scaled to its month's share of 2025 track segments
risk_speed_weighted          as above x mean P(lethal if struck) at observed vessel speeds (Vanderlaan & Taggart 2007)
share_of_domain_risk_pct     the area's share of the risk in the whole model domain that month
pct_in_active_sma            share of the area's risk inside U.S. SMAs active that month (active days pro-rated)
pct_speed_weighted_in_active_sma   the same for speed-weighted risk
segments_all / segments_ge65ft     2025 AIS track segments in the area (all vessels / vessels >= 65 ft)
pct_ge65ft_over_10kn         share of >= 65 ft segments above 10.5 knots (10-kn rule + 0.5 kn margin for segment-average
                             speeds; the field name keeps '10kn'), whole area, all of the month
segments_ge65ft_in_active_sma / pct_ge65ft_over_10kn_in_active_sma   the same inside U.S. SMAs, in months when the SMA is
                             active for the whole month (AIS speeds are monthly): where the 10-knot rule applies.
                             Segment-average speeds, not NOAA's distance-based metric
mean_p_lethal_ge65ft         mean over >= 65 ft track segments of P(lethal if struck) at the segment's speed (not a strike probability)
dfo_vessels_per_day_mean     DFO / Transport Canada 2025 vessels per day, monthly mean, average 1 km cell (covers Canadian and much of the U.S. Northeast;
                             a different metric from U.S. AIS transits)
S_vessel / S_gear / S_wind   cumulative-index parts: sum of expected whales x stressor (0-1, fixed range-wide references);
                             index = 1 x S_vessel + 1 x S_gear + 0.3 x S_wind by default. S_gear is empty where gear data are missing.

Rasters (cogs/ and DATA_LINKS.txt)
----------------------------------
{rasters}

Limitations
-----------
{caveats}

Sources
-------
{sources}

Licenses
--------
Derived results are CC BY 4.0 (Conklin Geospatial); the SDM suitability numbers are CC BY-NC 4.0. Each source keeps its own
license and credit: see LICENSES.txt. Not a regulatory product; not for navigation.
"""


def rasters_text(res, clipped):
    """(the README's cogs/ line, the README's Rasters section) for the clipping outcome (clip.py in the API)."""
    n = len(cog_files(res))
    how = ('Each file is the full COG cut to the area\'s bounding box plus one 5 km cell (5 km of margin for finer rasters), in the\n'
           'COG\'s own projection and cells: no resampling, the same data type, nodata value and band names. A file\'s GDAL metadata\n'
           'names the full COG it came from (RW_SOURCE_COG) and the window (RW_SOURCE_WINDOW = column, row, width, height).')
    if not clipped:
        return ('not included (links only); see DATA_LINKS.txt',
                f'This bundle lists the {n} rasters behind the results in DATA_LINKS.txt; clipped copies were not made.')
    if clipped.get('mode') == 'links':
        mb = clipped['estimate_bytes'] / 2 ** 20; cap = clipped['cap_bytes'] / 2 ** 20
        return ('not included: the clipped rasters for this area would be too large (see below)',
                f'The {n} rasters behind these results, clipped to this area, would take about {mb:,.0f} MB (uncompressed), more than\n'
                f'the {cap:.0f} MB limit for a download built on the server. So this bundle holds the links only: DATA_LINKS.txt has the\n'
                'full COG and its STAC item for every layer. A COG can be opened in place over HTTP and read for any window,\n'
                'so there is no need to download the whole file.')
    k = len(clipped['files']); miss = clipped.get('skipped') or []
    t = (f'cogs/ holds {k} rasters, one per COG behind the results (a multi-band COG is one file with all its bands).\n' + how +
         '\nDATA_LINKS.txt has the full COG and the STAC item for every layer, with the band to read in multi-band files.')
    if miss: t += '\nNot clipped (the area lies outside the raster, or the file was not available): ' + ', '.join(f"{m['cog']} ({m['why']})" for m in miss)
    return f'the rasters behind the results, clipped to the area ({k} files; folders as on the server)', t


def data_links(res, origin='', clipped=None):
    """DATA_LINKS.txt: every layer behind the result with its full-COG and STAC URLs, and how to open a COG in place."""
    a = res['area']; L = res.get('layers_used') or []
    ex = next((f['href'] for g in L for f in g['files']), '/cogs/...')
    out = ['North Atlantic Right Whale Exposure Explorer: data links', '=' * 56, '',
           f"Area: {a['name']}   |   Data vintage: {a['vintage']}", '',
           'The rasters behind this area\'s results, as Cloud-Optimized GeoTIFFs (COGs), with their STAC catalog items.',
           f'Catalog of every COG: {origin}/stac/catalog.json', '',
           'Open a COG in place, without downloading it (HTTP Range requests read only the cells needed):',
           '  QGIS:     Layer > Add Layer > Add Raster Layer > Source type: Protocol: HTTP(S), cloud, etc. > URI: the COG URL',
           f'  GDAL:     gdalinfo /vsicurl/{origin}{ex}',
           f"  rasterio: rasterio.open('{origin}{ex}')",
           'Multi-band COGs: read the band named below (band names are stored in the file).', '']
    if clipped and clipped.get('mode') == 'clipped':
        out += ['Clipped copies of these COGs (the area plus one 5 km cell) are in the cogs/ folder of this bundle.', '']
    elif clipped and clipped.get('mode') == 'links':
        out += ['This bundle holds links only: the clipped rasters for this area would exceed the size limit (see README.txt).', '']
    for g in L:
        out.append(g['title'] + (f"   [band '{g['band']}']" if g['band'] else ''))
        out.append(f"  Variable: {g['variable'] or '-'}   |   Units: {g['units']}   |   Used for: {g['use']}")
        out.append(f"  License: {g['license']['name']} ({g['license']['url']})   |   Sources: " + ('; '.join(s['name'] for s in g['sources']) or 'Conklin Geospatial'))
        for f in g['files']:
            out.append(f"  {period_label(f['period']):<7} COG:  {origin}{f['href']}")
            out.append(f"  {'':<7} STAC: {origin}{f['stac']}")
        out.append('')
    return '\n'.join(out)


def licenses_rasters(res):
    """LICENSES.txt section for the rasters (cogs/ and DATA_LINKS.txt): each layer's license and sources."""
    L = res.get('layers_used') or []
    if not L: return ''
    out = ['', 'Rasters (cogs/ and DATA_LINKS.txt)', '----------------------------------',
           'Each raster keeps the license of its COG, as in the STAC catalog: the project\'s own license for derived layers, the',
           'source\'s license for files copied unchanged (the Duke model). Credit the sources named.', '']
    for g in L:
        out.append(f"{g['title']}: {g['license']['name']}" + (f" ({g['license']['spdx']})" if g['license']['spdx'] != 'other' else '')
                   + '. Sources: ' + ('; '.join(f"{s['source_id']} {s['name']}" for s in g['sources']) or 'Conklin Geospatial'))
    return '\n'.join(out) + '\n'


def bundle_files(res, geojson, origin='', clipped=None):
    """{filename: text} for the data bundle. origin: the site's address for absolute URLs in DATA_LINKS.txt; clipped: the
    outcome of clipping the COGs (the API's clip.py: mode 'clipped' with files, or 'links' over the size cap), or None."""
    import io, csv as _csv
    a = res['area']; files = {}
    ids = [x['source_id'] for x in res.get('licenses') or []] or list(SOURCE_IDS)    # the sources this result lists (workstream L)
    for g in res.get('layers_used') or []:                                            # and those of its rasters (the hillshade: GEBCO)
        for s in g['sources']:
            if s['source_id'] not in ids: ids.append(s['source_id'])
    files['area.geojson'] = json.dumps({'type': 'Feature', 'properties': {'id': a['id'], 'name': a['name'], 'area_km2': a['area_km2']},
                                        'geometry': json.loads(geojson) if isinstance(geojson, str) else geojson})
    files['results.json'] = json.dumps(res, indent=1)
    files['summary.txt'] = (a['name'] + '\n\n' + '\n\n'.join(res['summary']) + '\n\nLimitations\n' + '\n'.join('- ' + c for c in res['caveats'])
                            + '\n\nSources\n' + '\n'.join('- ' + CR.line(i) for i in ids) + '\n')
    cl_line, cl_text = rasters_text(res, clipped)
    files['README.txt'] = README.format(name=a['name'], id=a['id'] or 'drawn', area_km2=a['area_km2'], ocean_km2=a['ocean_km2'], model_km2=a.get('model_km2'),
                                        cogs_line=cl_line, rasters=cl_text,
                                        vintage=a['vintage'], caveats='\n'.join('- ' + c for c in res['caveats']),
                                        sources='\n'.join('- ' + CR.line(i) for i in ids))
    files['LICENSES.txt'] = CR.licenses_txt(ids) + licenses_rasters(res)
    files['DATA_LINKS.txt'] = data_links(res, origin, clipped)
    files['obis_datasets.csv'] = CR.obis_csv()          # OBIS: cite every dataset used (license and citation per dataset)
    cols = ['month', 'expected_whales', 'range_corr_low', 'range_corr_high', 'range_indep_low', 'range_indep_high', 'share_of_model_pct',
            'model_coverage_pct', 'cv_mean', 'expected_whales_2003_2009', 'whales_in_critical_habitat', 'whales_in_sma', 'whales_in_wind_leases',
            'risk_annual_traffic', 'risk_monthly_traffic', 'risk_speed_weighted', 'share_of_domain_risk_pct', 'pct_in_active_sma',
            'pct_speed_weighted_in_active_sma', 'segments_all', 'segments_ge65ft', 'pct_ge65ft_over_10kn', 'segments_ge65ft_in_active_sma',
            'pct_ge65ft_over_10kn_in_active_sma', 'mean_p_lethal_ge65ft',
            'dfo_vessels_per_day_mean', 'S_vessel', 'S_gear', 'S_wind']
    buf = io.StringIO(); w = _csv.writer(buf); w.writerow(cols)
    if res.get('whales'):
        for i, p in enumerate(MONTHS):
            wm, rm, vm, cm = res['whales']['monthly'][i], res['risk']['monthly'][i], res['vessels']['monthly'][i], (res['cumulative'] or {}).get('monthly', [{}] * 12)[i]
            ins = res['whales']['inside']
            rc, ri = wm['range_correlated'] or [None, None], wm['range_independent'] or [None, None]
            w.writerow([MNAME[p], wm['expected'], rc[0], rc[1], ri[0], ri[1], wm['share_of_model_pct'], wm['model_coverage_pct'], wm['cv_mean'],
                        wm['expected_2003_2009'], ins['critical_habitat'][i]['expected'], ins['sma_any_season'][i]['expected'],
                        ins['wind_leases'][i]['expected'], rm['risk_annual_traffic'], rm['risk_monthly_traffic'], rm['risk_speed_weighted'],
                        rm['share_of_domain_risk_pct'], rm['pct_in_active_sma'], rm['pct_speed_weighted_in_active_sma'], vm['segments_all'],
                        vm['segments_ge65ft'], vm['pct_ge65ft_over_10kn'], vm['segments_ge65ft_in_active_sma'],
                        vm['pct_ge65ft_over_10kn_in_active_sma'], vm['mean_p_lethal_ge65ft'], vm['dfo_vessels_per_day_mean'],
                        cm.get('S_vessel'), cm.get('S_gear'), cm.get('S_wind')])   # empty outside the whale model
    files['monthly_results.csv'] = buf.getvalue()
    buf = io.StringIO(); w = _csv.writer(buf); w.writerow(['group', 'name', 'km2', 'pct_of_area', 'detail', 'note'])
    for o in res['overlap']: w.writerow([o['group'], o['name'], o['km2'], o['pct_of_area'], o['detail'] or '', o['note'] or ''])
    files['overlap.csv'] = buf.getvalue()
    buf = io.StringIO(); w = _csv.writer(buf); w.writerow(['year', 'survey_and_other', 'inaturalist', 'happywhale', 'acoustic_detection_days'])
    for r in res['sightings']['by_year']: w.writerow([r['year'], r['survey_other'], r['inaturalist'], r['happywhale'], r['acoustic_days']])
    files['sightings_by_year.csv'] = buf.getvalue()
    ts = (res.get('environment') or {}).get('temperature_by_water_year')
    if ts:
        buf = io.StringIO(); w = _csv.writer(buf); w.writerow(['water_year', 'bottom_c', 'surface_c', 'bottom_deep_c'])
        for x in ts['rows']: w.writerow([x['water_year'], x['bottom_c'], x['surface_c'], '' if x['bottom_deep_c'] is None else x['bottom_deep_c']])
        files['temperature_by_water_year.csv'] = buf.getvalue()
    return files
