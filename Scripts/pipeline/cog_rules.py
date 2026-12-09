"""File-name rules for the COGs of a vintage: STAC collection, title, description, time span, period and units of each
file under Data/cogs/<vintage>/ (cloud-native plan, workstreams A and B).

Shared by step s36 (the STAC catalog of the COGs) and step s38 (the units and descriptions in the GeoParquet data
dictionary), so a layer is described once. Exec'd after rw_common.py (needs its rw_config constants: AIS_YEAR, DUKE_VERSION,
TEMP_ERAS, GLORYS_EXT_END, WIND_PULL, FISHING_YEARS, SMA_PULL, DFO_AIS_YEAR, TREND_WY_START, WY_END, RECENT_WY_START, BASE_WY,
GEBCO_YEAR):  exec(open(PIPE + '/cog_rules.py').read())"""
import calendar, re

MON = {f'{m:02d}': calendar.month_name[m] for m in range(1, 13)}
SEASON = {'annual': 'annual', 'winter_DJF': 'winter (Dec–Feb)', 'spring_MAM': 'spring (Mar–May)', 'summer_JJA': 'summer (Jun–Aug)',
          'fall_SON': 'fall (Sep–Nov)'}
SEASON.update({k.lower(): v for k, v in SEASON.items()})
TVAR = {'bottomT': 'Bottom temperature', 'sst': 'Sea surface temperature'}
TGRID = {'5km_cetmap': '5 km model grid (CetMap_NA Albers)', 'range_laea_8km': '8 km range grid (range LAEA)', 'native': 'GLORYS12 native 1/12° grid'}
C = '°C'


def span(y0, m0, y1, m1, d1=None):
    """(start, end) of whole months y0-m0 .. y1-m1 as RFC 3339 UTC."""
    d1 = d1 or calendar.monthrange(y1, m1)[1]
    return f'{y0:04d}-{m0:02d}-01T00:00:00Z', f'{y1:04d}-{m1:02d}-{d1:02d}T23:59:59Z'


def day(iso):
    return f'{iso}T00:00:00Z', f'{iso}T23:59:59Z'


WY = lambda y0, y1: span(y0 - 1, 10, y1, 9)                 # water years y0..y1 (Oct y0-1 .. Sep y1)
ERA = {k: span(a[0], a[1], b[0], b[1]) for k, (a, b) in TEMP_ERAS.items()}
G_END = (int(GLORYS_EXT_END[:4]), int(GLORYS_EXT_END[5:7]))
RISK_T = span(2010, 1, AIS_YEAR, 12)                         # whales 2010-2019 x traffic AIS_YEAR
RISK_NOTE = f'Relative index (whale density 2010–2019 × vessel traffic {AIS_YEAR}), not a strike probability.'
CUM_T = (span(2010, 1, 2010, 1)[0], day(WIND_PULL)[1])       # whales 2010-2019, gear, traffic, wind leases as of WIND_PULL
FY = [int(y) for y in FISHING_YEARS.split('_')]


def rule(rel):
    """dict(coll, title, desc, t=(start, end), period, unit, bands=[(name, unit, description)] or None, kind)."""
    f = rel.split('/')[-1][:-4]
    m = re.fullmatch(r'duke/duke_(density|cv|se|p05|p95)_(\d{4})_(\d{4})_month(\d\d)', rel[:-4])
    if m:
        st, y0, y1, mm = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
        what = {'density': 'Right whale density', 'cv': 'Right whale density model uncertainty (coefficient of variation)',
                'se': 'Right whale density model uncertainty (standard error)', 'p05': 'Right whale density, 5th percentile',
                'p95': 'Right whale density, 95th percentile'}[st]
        stat = {'density': 'mean density', 'cv': 'coefficient of variation of the density', 'se': 'standard error of the density',
                'p05': '5th percentile of the density', 'p95': '95th percentile of the density'}[st]
        return dict(coll='whales', title=f'{what}, {MON[mm]}, {y0}–{y1}', period=mm, t=span(y0, 1, y1, 12),
                    unit=None if st == 'cv' else 'animals per 100 km2',
                    desc=f'Duke MGEL North Atlantic right whale density surface model v{DUKE_VERSION}: '
                         + stat + f' in {MON[mm]}, {y0}–{y1} era. '
                         'Copied unchanged from the model files (nodata outside the model).')
    m = re.fullmatch(r'change/narw_density_(share)?change_(annual|(?:winter|spring|summer|fall)_[A-Z]{3})_2010s_minus_2000s(_pct)?', rel[:-4])
    if m:
        share, s = m.group(1), m.group(2)
        return dict(coll='whales', period=s.lower(), t=span(2003, 1, 2019, 12), unit='percentage points' if share else 'animals per 100 km2',
                    title=('Change in the share of total right whale density' if share else 'Right whale density change') + f', {SEASON[s]}, 2010–2019 minus 2003–2009',
                    desc='Difference between the two eras of the Duke model v' + DUKE_VERSION + (' in each cell\'s share of the total (percentage points).' if share else ' (animals per 100 km²).'))
    m = re.fullmatch(r'risk/risk_index_(?:month(\d\d)|(annual_sum))', rel[:-4])
    if m:
        p = m.group(1) or 'annual'
        return dict(coll='risk', period=p, t=RISK_T, unit=None, title='Relative vessel-strike risk' + (f', {MON[p]}' if m.group(1) else ', annual sum'),
                    desc=f'Whale density × annual AIS transits {AIS_YEAR} spread evenly over the months. ' + RISK_NOTE)
    m = re.fullmatch(r'risk_monthly_traffic/risk_mt_(?:month(\d\d)|(annual_sum))', rel[:-4])
    if m:
        p = m.group(1) or 'annual'
        return dict(coll='risk', period=p, t=RISK_T, unit=None, title='Relative vessel-strike risk, monthly traffic' + (f', {MON[p]}' if m.group(1) else ', annual sum'),
                    desc=f'Whale density × AIS transits {AIS_YEAR} spread by each cell\'s monthly share of AIS track segments. ' + RISK_NOTE)
    m = re.fullmatch(r'risk_speed/risk_speedweighted_(?:month(\d\d)|(annual_sum)|(outside_active_sma_annual))', rel[:-4])
    if m:
        p = m.group(1) or 'annual'
        t = f', {MON[p]}' if m.group(1) else (', annual sum' if m.group(2) else ', outside active Seasonal Management Areas, annual')
        return dict(coll='risk', period=p, t=RISK_T, unit=None, title='Speed-weighted relative vessel-strike risk' + t,
                    desc='Relative risk weighted by the lethality of the vessel speeds observed in each cell (Vanderlaan and Taggart 2007). ' + RISK_NOTE)
    if rel == 'speedzones/risk_outside_active_sma_annual.tif':
        return dict(coll='risk', period='annual', t=RISK_T, unit=None, title='Relative vessel-strike risk outside active Seasonal Management Areas, annual',
                    desc='Annual relative risk counting only the months and parts of cells outside an active U.S. SMA. ' + RISK_NOTE)
    if rel == 'speedzones/sma_fraction_5km.tif':
        return dict(coll='risk', period='all', t=(day('2008-12-09')[0], day(SMA_PULL)[1]), unit='fraction (0–1)',
                    title='Share of each 5 km cell inside a U.S. Seasonal Management Area',
                    desc=f'SMA polygons of the 2008 vessel speed rule (50 CFR 224.105), as downloaded {SMA_PULL}.')
    if rel == f'ais_{AIS_YEAR}_mean_transits_5km.tif':
        return dict(coll='traffic', period='all', t=span(AIS_YEAR, 1, AIS_YEAR, 12), unit='transits per year',
                    title=f'U.S. AIS vessel transits per year, {AIS_YEAR} (mean of the 100 m cells in each 5 km cell)',
                    desc=f'MarineCadastre AIS Vessel Transit Counts {AIS_YEAR}, all vessels, averaged from 100 m to the 5 km model grid.')
    m = re.fullmatch(rf'ais_speed/ais_speed_{AIS_YEAR}_(\d\d)', rel[:-4])
    if m:
        mm = m.group(1); y = AIS_YEAR; per = 'count per 5 km cell per month'
        return dict(coll='traffic', period=mm, t=span(y, int(mm), y, int(mm)), unit=None,
                    title=f'AIS vessel track segments and speeds, {MON[mm]} {y}',
                    desc=f'MarineCadastre AIS vessel tracks, {MON[mm]} {y}, summarized per 5 km cell (6 bands).',
                    bands=[('seg_all', per, 'track segments, all vessels'),
                           ('plethal_all', 'probability (0–1)', 'mean lethality if struck, from segment speed (Vanderlaan and Taggart 2007), all vessels'),
                           ('seg_ge65ft', per, 'track segments, vessels ≥ 65 ft'),
                           ('plethal_ge65ft', 'probability (0–1)', 'mean lethality if struck, vessels ≥ 65 ft'),
                           ('seg_ge65ft_over10kn', per, 'track segments of vessels ≥ 65 ft faster than 10.5 kn'),
                           ('sum_speed_ge65ft', 'knots (sum over segments)', 'sum of segment speeds, vessels ≥ 65 ft (divide by seg_ge65ft for the mean)')])
    m = re.fullmatch(r'risk_monthly_traffic/traffic_share_month(\d\d)', rel[:-4])
    if m:
        mm = m.group(1)
        return dict(coll='traffic', period=mm, t=span(AIS_YEAR, 1, AIS_YEAR, 12), unit='fraction (0–1)',
                    title=f'Share of the cell\'s {AIS_YEAR} AIS traffic in {MON[mm]}',
                    desc='Each cell\'s monthly share of its AIS track segments, used to spread the annual transit count by month.')
    m = re.fullmatch(rf'dfo_ais/dfo_ais_{DFO_AIS_YEAR}_vpd_(?:month(\d\d)|(annual))', rel[:-4])
    if m:
        mm = m.group(1); y = DFO_AIS_YEAR
        return dict(coll='traffic', period=mm or 'annual', t=span(y, int(mm), y, int(mm)) if mm else span(y, 1, y, 12), unit='vessels per day',
                    title=f'Canadian AIS vessels per day, ' + (f'{MON[mm]} {y}' if mm else f'{y} annual mean') + ' (mean of the 1 km cells in each 5 km cell)',
                    desc=f'Fisheries and Oceans Canada NW Atlantic AIS vessel density {y}, averaged to the 5 km model grid.')
    m = re.fullmatch(r'cumulative/cumulative_index(_rangewide)?_(?:month(\d\d)|(annual))', rel[:-4])
    if m:
        rw, mm = m.group(1), m.group(2)
        return dict(coll='cumulative', period=mm or 'annual', t=CUM_T, unit=None,
                    title='Cumulative stressor index' + (', range-wide (fixed references)' if rw else ', example action area scaling') + (f', {MON[mm]}' if mm else ', annual'),
                    desc='Whale density × weighted sum of the vessel traffic, fixed fishing gear and wind lease stressors (weights 1, 1, 0.3). Relative index.'
                         + ('' if rw else ' Scaled within the example action area (kept for the pipeline\'s reference figures; not on the dashboard).'))
    m = re.fullmatch(r'cumulative/stressor_(vessel_traffic|fixed_gear|wind_lease)(_rangewide)?_0to1', rel[:-4])
    if m:
        k, rw = m.group(1), m.group(2)
        t = {'vessel_traffic': span(AIS_YEAR, 1, AIS_YEAR, 12), 'fixed_gear': span(FY[0], 1, FY[1], 12), 'wind_lease': day(WIND_PULL)}[k]
        return dict(coll='cumulative', period='all', t=t, unit='index (0–1)',
                    title=f'Stressor: {k.replace("_", " ")} (0–1' + (', range-wide)' if rw else ', example action area scaling)'),
                    desc='Stressor layer of the cumulative index, scaled 0–1 ' + ('against fixed references for the whole range.' if rw else 'within the example action area.'))
    m = re.fullmatch(rf'cumulative/fishing_(gillnet_sink|pot_lobster|pot_other)_landings_lbs_{FISHING_YEARS}', rel[:-4])
    if m:
        g = {'gillnet_sink': 'sink gillnet', 'pot_lobster': 'lobster pot', 'pot_other': 'other pot'}[m.group(1)]
        return dict(coll='cumulative', period='all', t=span(FY[0], 1, FY[1], 12), unit='lbs per year',
                    title=f'Fixed-gear landings per year, {g}, {FY[0]}–{FY[1]} average (mean of the 500 m cells in each 5 km cell)',
                    desc='NOAA Fisheries Fishing Footprints, read from the map service at 4 points per 5 km cell; U.S. waters Maine to North Carolina only.')
    if rel == 'cumulative/fishing_gear_coverage_domain.tif':
        return dict(coll='cumulative', period='all', t=span(FY[0], 1, FY[1], 12), unit=None, title='Fixed-gear data coverage (1 = covered)',
                    desc='Cells where Fishing Footprints data exist (U.S. EEZ, Maine to North Carolina). Outside it, no gear data does not mean no gear.')
    m = re.fullmatch(r'temperature/(bottomT|sst)_(.+)_(5km_cetmap|range_laea_8km|native)(?:_wy(\d{4}))?', rel[:-4])
    if m:
        v, mid, g, wy = TVAR[m.group(1)], m.group(2), m.group(3), m.group(4)
        gtxt = f' ({TGRID[g]})'; src = 'GLORYS12 reanalysis'
        if mid == 'wy_mean' and wy:
            y = int(wy)
            return dict(coll='temperature', period=f'wy{y}', t=WY(y, y), unit=C, title=f'{v}, water-year mean, WY{y} (Oct {y - 1}–Sep {y}){gtxt}',
                        desc=f'{src} monthly means averaged over the water year.')
        if mid == f'wy_means_{TREND_WY_START}_{WY_END}':
            return dict(coll='temperature', period='all', t=WY(TREND_WY_START, WY_END), unit=C, title=f'{v}, water-year means WY{TREND_WY_START}–WY{WY_END}{gtxt}',
                        desc=f'{src}: one band per water year (Oct–Sep).', bands=[(f'wy{y}', C, f'water year {y} (Oct {y - 1}–Sep {y})') for y in range(TREND_WY_START, WY_END + 1)])
        mm = re.fullmatch(rf'trend_{TREND_WY_START}_{WY_END}_(C_per_decade|pvalue)', mid)
        if mm:
            pv = mm.group(1) == 'pvalue'
            return dict(coll='temperature', period='all', t=(WY(TREND_WY_START, WY_END)[0], span(*G_END, *G_END)[1]), unit=None if pv else '°C per decade',
                        title=f'{v} trend, WY{TREND_WY_START}–WY{WY_END}' + (', p-value' if pv else '') + gtxt,
                        desc=f'{src}: ordinary least squares trend of the water-year means' + (', p-value with an effective sample size for autocorrelation.' if pv else '.'))
        mm = re.fullmatch(rf'recent_change_wy{RECENT_WY_START}_{WY_END}_vs_wy{BASE_WY[0]}_{BASE_WY[1]}', mid)
        if mm:
            return dict(coll='temperature', period='all', t=WY(BASE_WY[0], WY_END), unit=C,
                        title=f'{v}, recent change: WY{RECENT_WY_START}–{WY_END} minus WY{BASE_WY[0]}–{BASE_WY[1]}{gtxt}', desc=f'{src}: difference of the period means.')
        mm = re.fullmatch(r'(annual|(?:winter|spring|summer|fall)_[A-Z]{3})_(2003_2010|2010_2020)_mean', mid)
        if mm:
            s, e = mm.group(1), mm.group(2); t = ERA[e]
            return dict(coll='temperature', period=s.lower(), t=t, unit=C, title=f'{v}, {SEASON[s]} mean, {t[0][:7]} to {t[1][:7]}{gtxt}',
                        desc=f'{src}: mean of the monthly means in the era (Oct–Sep years).')
        mm = re.fullmatch(r'(annual|(?:winter|spring|summer|fall)_[A-Z]{3})_change(_pvalue_welch)?', mid)
        if mm:
            s, pv = mm.group(1), mm.group(2)
            return dict(coll='temperature', period=s.lower(), t=(ERA['2003_2010'][0], ERA['2010_2020'][1]), unit=None if pv else C,
                        title=f'{v} change, {SEASON[s]}: 2010–2020 era minus 2003–2010 era' + (', p-value (Welch t-test)' if pv else '') + gtxt,
                        desc=f'{src}: difference between the era means' + (', p-value of a Welch t-test on the yearly means.' if pv else '.'))
    m = re.fullmatch(r'sdm/sdm_suitability_(tg|random)_((?:winter|spring|summer|fall)_[A-Z]{3})', rel[:-4])
    if m:
        b, s = m.group(1), m.group(2)
        return dict(coll='sdm', period=s.lower(), t=span(2010, 1, 2019, 12), unit='relative suitability (0–1)',
                    title=f'SDM v1 habitat suitability, {SEASON[s]} (' + ('target-group' if b == 'tg' else 'random') + ' background)',
                    desc='Presence–background species distribution model of OBIS right whale records 2010–2019 with depth, slope, distance to the shelf break and '
                         'seasonal temperature. Relative suitability, not a probability of presence. Licensed CC BY-NC 4.0 (trained partly on CC BY-NC OBIS datasets).')
    gb = (span(GEBCO_YEAR, 1, GEBCO_YEAR, 12), f'GEBCO_{GEBCO_YEAR} grid (release year {GEBCO_YEAR})')
    cov = {'cov_depth_m_5km': ('Depth, mean per 5 km cell', 'm'), 'cov_slope_deg_5km': ('Seafloor slope, 5 km cell', 'degrees'),
           'cov_dist_shelfbreak200_km_5km': ('Distance to the 200 m isobath (negative = deeper than 200 m)', 'km'),
           f'gebco{GEBCO_YEAR}_elev_1km_range_laea': ('Elevation, 1 km range grid (range LAEA)', 'm'),
           f'gebco{GEBCO_YEAR}_elev_500m_cetmap': ('Elevation, 500 m, U.S. model area (CetMap_NA Albers)', 'm'),
           f'gebco{GEBCO_YEAR}_elev_500m_cetmap_ext': ('Elevation, 500 m, U.S. and Gulf of St. Lawrence mosaic (superseded by ext2)', 'm'),
           f'gebco{GEBCO_YEAR}_elev_500m_cetmap_ext2': ('Elevation, 500 m, seamless regional basemap (CetMap_NA Albers)', 'm'),
           f'gebco{GEBCO_YEAR}_hillshade_1km_range_laea': ('Hillshade, 1 km range grid (the dashboard\'s relief)', None),
           f'gebco{GEBCO_YEAR}_hillshade_500m': ('Hillshade, 500 m, U.S. model area', None),
           f'gebco{GEBCO_YEAR}_hillshade_500m_ext': ('Hillshade, 500 m, U.S. and Gulf of St. Lawrence mosaic (superseded by ext2)', None),
           f'gebco{GEBCO_YEAR}_hillshade_500m_ext2': ('Hillshade, 500 m, seamless regional basemap', None),
           f'gebco{GEBCO_YEAR}_slope_deg_500m': ('Seafloor slope, 500 m', 'degrees')}
    if rel.startswith('covariates/') and f in cov:
        return dict(coll='covariates', period='all', t=gb[0], unit=cov[f][1], title=cov[f][0] + f' (GEBCO_{GEBCO_YEAR})',
                    desc=f'Derived from the {gb[1]}. Not for navigation.')
    if rel == 'chart_13267_2004_georef_epsg3395.tif':
        return dict(coll='images', period='all', t=span(2004, 12, 2004, 12), unit=None, kind='rgb',
                    title='NOAA chart 13267 Massachusetts Bay, December 2004 edition (georeferenced scan)',
                    desc='Historical chart showing the Boston Traffic Separation Scheme before its 2007 shift; the source of the pre-2007 corridor. Not for navigation.')
    if rel == 'images/dfo_csas_2025_059_fig33.tif':
        return dict(coll='images', period='all', t=span(2025, 1, 2025, 12), unit=None, kind='rgb',
                    title='DFO CSAS Research Document 2025/059, Figure 33: right whale important habitats (georeferenced figure)',
                    desc='Figure image georeferenced in EPSG:4326; the source of the traced (unofficial) DFO 2025 important habitat polygons.')
    raise ValueError(f'no STAC rule for {rel}: add one to rule() in cog_rules.py')
