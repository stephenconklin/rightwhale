"""Step 36. STAC catalog of the COGs (cloud-native plan, workstream A; Documents/CLOUD_NATIVE_PLAN.md).

A static STAC 1.1.0 catalog that describes every COG of the dashboard's vintage (grid.current_vintage()): what it is, its
units, time span, vintage, footprint, size and checksum, its license and credits, and how to view it as map tiles.
Served read-only by Caddy at /stac/catalog.json (workstream 0); the COGs themselves at /cogs/<vintage>/<path>.

  Data/public/stac/catalog.json                                   root: one child per vintage folder present (rewritten each run)
  Data/public/stac/<vintage>/catalog.json                         one child per collection
  Data/public/stac/<vintage>/<collection>/collection.json         whales, risk, traffic, cumulative, temperature, sdm, covariates, images
  Data/public/stac/<vintage>/<collection>/<item>/<item>.json      one item per COG

Every link and href is relative (self-contained catalog), so the same files work on the Mac (:8080) and on the domain.
The `data` asset points at the public download (/cogs/...), the `xyz` link at the TiTiler tile route the dashboard uses.
Inputs: catalog.files (kind 'cog': path, size, sha256, footprint; filled by s31), grid.layer (variable, period, units),
the COG files (bands, data type, nodata, statistics, projection) and infra/api/sources.csv via credits.py (license,
providers; workstream L). Units, titles and time spans come from the file-name rules below (RULES). Written with the
standard library's json; no timestamps in the output, so a rebuild with the same inputs gives identical files.
Older vintage folders are kept. A JSON file of this vintage that is no longer produced is moved to _to_delete/.

Checks (to Data/_verify/verification_results.csv): items = catalog.files COGs = COG files on disk; every object passes
stac-validator (throwaway Docker container); every data href resolves to a file whose size and sha256 match the item (all
files locally, a sample over HTTP); 5 km grid footprints equal the grid's, every other footprint is valid and overlaps it;
every collection and item has a license and providers; every grid layer with a COG is in an item; for one item per
collection the xyz link returns a zoom-5 tile.
Verification mode (RW_VERIFY=1): builds the catalog into Data/_verify/public/stac, checks it, and checks that the
published catalog is byte-identical to it (read-only for Data/public and the database)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import psycopg2, re, sys, calendar, shutil, urllib.request, urllib.parse, http.client, hashlib, filecmp
os.environ.setdefault('PGSERVICEFILE', PROJ + '/infra/pg_service.conf')
sys.path.insert(0, PROJ + '/infra/api'); import credits as CR, cogs as CG   # cogs: layer -> COG path and STAC href, shared with the API
STAC_VERSION = '1.1.0'
EXT = {'proj': 'https://stac-extensions.github.io/projection/v2.0.0/schema.json',
       'file': 'https://stac-extensions.github.io/file/v2.1.0/schema.json',
       'raster': 'https://stac-extensions.github.io/raster/v2.0.0/schema.json',
       'web-map-links': 'https://stac-extensions.github.io/web-map-links/v1.2.0/schema.json'}
COG_TYPE = 'image/tiff; application=geotiff; profile=cloud-optimized'
SITE = 'http://127.0.0.1:8080'           # the local stack, for the HTTP checks
PUB = PROJ + '/Data/public/stac'
OUT = PROJ + '/Data/_verify/public/stac' if VERIFY else PUB
VALIDATOR = 'stac-validator==3.10.1'

con = psycopg2.connect(service='rightwhale'); con.set_session(readonly=True, autocommit=True); cur = con.cursor()
cur.execute('SELECT grid.current_vintage()'); VINT = cur.fetchone()[0]
CDIR = PROJ + f'/Data/cogs/{VINT}/'

# ---------------------------------------------------------------- file-name rules: collection, title, time span, units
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
    raise ValueError(f'no STAC rule for {rel}: add one to RULES in s36_stac.py')


COLLS = {   # key: (title, description, keywords)
    'whales': ('Right whale density (Duke model) and its change between eras',
               'Monthly North Atlantic right whale density and its coefficient of variation from the Duke MGEL model v12.2 (2003–2009 and 2010–2019 eras), '
               'and the change between the eras, on the model\'s 5 km grid.', ['right whale', 'density', 'Eubalaena glacialis']),
    'risk': ('Relative vessel-strike risk', 'Whale density × vessel traffic (annual, monthly and speed-weighted), monthly and annual, and the share '
             'outside active Seasonal Management Areas. Relative indices, not strike probabilities.', ['vessel strike', 'risk', 'speed zones']),
    'traffic': ('Vessel traffic and speed', 'U.S. AIS transit counts and monthly track segments with speed-based lethality; Canadian AIS vessels per day; '
                'monthly shares of traffic.', ['AIS', 'vessel traffic', 'speed']),
    'cumulative': ('Cumulative stressor index and its stressors', 'Whale density × weighted vessel traffic, fixed fishing gear and wind lease stressors, '
                   'with the stressor layers and the fixed-gear landings behind them.', ['cumulative effects', 'fishing gear', 'wind energy']),
    'temperature': ('Ocean temperature (GLORYS12)', 'Bottom and surface temperature from the GLORYS12 reanalysis: era means and changes, trends, recent change '
                    'and water-year means, on the 5 km model grid, an 8 km range grid and the native grid.', ['ocean temperature', 'GLORYS12', 'climate']),
    'sdm': ('Species distribution model v1 (habitat suitability)', 'Seasonal relative habitat suitability from a presence–background model with '
            'target-group and random backgrounds. CC BY-NC 4.0.', ['species distribution model', 'habitat suitability']),
    'covariates': ('Bathymetry and habitat covariates (GEBCO)', 'Elevation, slope, hillshade and distance to the shelf break derived from the GEBCO grid.',
                   ['bathymetry', 'GEBCO']),
    'images': ('Georeferenced source images', 'Scans of published maps used to digitize hand-made layers.', ['historical chart', 'georeferenced image']),
}

# ---------------------------------------------------------------- inputs
cur.execute("SELECT path, bytes, sha256, ST_AsGeoJSON(footprint, 6), footprint IS NOT NULL FROM catalog.files "
            "WHERE kind='cog' AND vintage=%s ORDER BY path", (VINT,))
FILES = {p.split(f'/cogs/{VINT}/', 1)[1]: dict(bytes=b, sha=h, fp=json.loads(g) if g else None) for p, b, h, g, _ in cur.fetchall()}
cur.execute('SELECT variable, period, units, source_path FROM grid.layer WHERE vintage=%s', (VINT,))
LAYERS = {}                                   # COG path -> [(variable, period, units)]
for v, p, u, sp in cur.fetchall():
    c = CG.cog_rel(v, p, sp)                  # the mapping the API uses (layer_cog, layers_used)
    if c: LAYERS.setdefault(c[0], []).append((v, p, u))
cur.execute("SELECT ST_AsGeoJSON(ST_Envelope(ST_Extent(geom)), 9) FROM grid.cell"); GRID_BOX = json.loads(cur.fetchone()[0])['coordinates'][0]
GX0, GY0 = min(c[0] for c in GRID_BOX), min(c[1] for c in GRID_BOX); GX1, GY1 = max(c[0] for c in GRID_BOX), max(c[1] for c in GRID_BOX)
DISK = sorted(os.path.relpath(os.path.join(d, f), CDIR) for d, _, fs in os.walk(CDIR) for f in fs if f.endswith('.tif'))
con.close()

DT = {gdal.GDT_Byte: 'uint8', gdal.GDT_UInt16: 'uint16', gdal.GDT_Int16: 'int16', gdal.GDT_Int32: 'int32', gdal.GDT_UInt32: 'uint32',
      gdal.GDT_Float32: 'float32', gdal.GDT_Float64: 'float64'}
r6 = lambda x: float(f'{x:.6g}')


license_of = CR.file_license          # one rule for STAC and the report/ZIP downloads (credits.py)


def providers(ids):
    out = []
    for i in ids:
        s = CR.BY_ID[i]
        if i in (CR.PROJECT, CR.PROJECT_NC): continue
        out.append({'name': s['provider'], 'description': f"{s['name']}. Required credit: {s['credit']} License: {s['license_name']}.",
                    'roles': ['producer', 'licensor'], 'url': s['terms_url']})
    out.append({'name': 'Conklin Geospatial', 'description': 'North Atlantic Right Whale Exposure Explorer: processing, derived layers and hosting. '
                + CR.BY_ID[CR.PROJECT]['conditions'], 'roles': ['processor', 'host'], 'url': 'https://conklingeospatial.com'})
    return out


def lic_link(s):
    spdx = s['license_spdx']
    return {'rel': 'license', 'href': s['license_url'] or s['terms_url'], 'type': 'text/html',
            'title': s['license_name'] + ('' if spdx == 'other' else f' ({spdx})')}


def stats(b):
    # exact statistics, never stored: the build loop runs with GDAL_PAM_ENABLED=NO, set before the files are opened (PAM is
    # decided when a dataset opens, and a dataset opened with it on writes a .aux.xml with the statistics when it closes)
    try: mn, mx, mean, sd = b.ComputeStatistics(False)
    except RuntimeError: return None
    return {'minimum': r6(mn), 'maximum': r6(mx), 'mean': r6(mean), 'stddev': r6(sd)}


def item(rel):
    R = rule(rel); R.setdefault('kind', 'value'); R.setdefault('bands', None)
    iid = rel.split('/')[-1][:-4]
    ds = gdal.Open(CDIR + rel); srs = ds.GetSpatialRef(); gt = ds.GetGeoTransform()
    code = f'{srs.GetAuthorityName(None)}:{srs.GetAuthorityCode(None)}' if srs.GetAuthorityName(None) == 'EPSG' else None
    lay = LAYERS.get(rel, [])
    bands = []
    for i in range(1, ds.RasterCount + 1):
        b = ds.GetRasterBand(i); bd = {}
        if R['bands']: n, u, d = R['bands'][i - 1]; bd.update(name=n, description=d); bd.update({'unit': u} if u else {})
        elif R['kind'] == 'rgb': bd['name'] = ['red', 'green', 'blue'][i - 1]
        elif R['unit']: bd['unit'] = R['unit']
        if R['bands'] and b.GetDescription() and b.GetDescription() != bd['name']:
            raise ValueError(f'{rel} band {i} is {b.GetDescription()!r}, rule says {bd["name"]!r}')
        bd['data_type'] = DT[b.DataType]
        if b.GetNoDataValue() is not None: bd['nodata'] = b.GetNoDataValue() if not math.isnan(b.GetNoDataValue()) else 'nan'
        if R['kind'] != 'rgb':
            st = stats(b)
            if st: bd['statistics'] = st
        bd['raster:spatial_resolution'] = r6(abs(gt[1]))
        if len(lay) > 1:     # multi-band file: one grid layer per band (variable ends with the band name)
            v = [x for x in lay if x[0].endswith('__' + bd.get('name', ''))]
            if v: bd['rw:variable'] = v[0][0]
        bands.append(bd)
    fp = FILES[rel]['fp']
    xs = [c[0] for poly in fp['coordinates'] for c in poly[0]]; ys = [c[1] for poly in fp['coordinates'] for c in poly[0]]
    ids = CR.match('cog', rel); L = license_of(ids)
    props = {'title': R['title'], 'description': R['desc'] + (f' Units: {R["unit"]}.' if R['unit'] else ''),
             'datetime': None, 'start_datetime': R['t'][0], 'end_datetime': R['t'][1],
             'license': L['license_spdx'], 'providers': providers(ids),
             'rw:vintage': VINT, 'rw:period': R['period'], 'rw:path': rel}
    if len(lay) == 1: props['rw:variable'] = lay[0][0]
    elif lay: props['rw:variables'] = sorted(x[0] for x in lay)
    props.update({'proj:code': code, 'proj:wkt2': srs.ExportToWkt(['FORMAT=WKT2_2019']),
                  'proj:shape': [ds.RasterYSize, ds.RasterXSize], 'proj:transform': [gt[1], gt[2], gt[0], gt[4], gt[5], gt[3]],
                  'proj:bbox': [gt[0], gt[3] + ds.RasterYSize * gt[5], gt[0] + ds.RasterXSize * gt[1], gt[3]]})
    up = '../../../../'      # item folder -> site root (stac/<vintage>/<collection>/<item>/)
    q = {'url': f'/cogs/{VINT}/{rel}'}
    if R['kind'] != 'rgb':
        q['bidx'] = '1'
        st = bands[0].get('statistics')
        if bands[0]['data_type'] == 'uint8': q['rescale'] = '0,255'
        elif st and st['maximum'] > st['minimum']: q.update(rescale=f"{st['minimum']},{st['maximum']}", colormap_name='viridis')
    links = [{'rel': 'root', 'href': '../../../catalog.json', 'type': 'application/json'},
             {'rel': 'parent', 'href': '../collection.json', 'type': 'application/json'},
             {'rel': 'collection', 'href': '../collection.json', 'type': 'application/json'},
             lic_link(L),
             {'rel': 'xyz', 'href': up + 'cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?' + urllib.parse.urlencode(q, safe=','),
              'type': 'image/png', 'title': 'Map tiles (TiTiler, Web Mercator)' + (' with a viridis color ramp' if 'colormap_name' in q else '')}]
    if lay and lay[0][0] in DASH:
        links.append({'rel': 'alternate', 'href': up + '?' + urllib.parse.urlencode({'layer': lay[0][0], **({'month': R['period']} if R['period'] in MON else {})}),
                      'type': 'text/html', 'title': 'Open on the dashboard map'})
    asset = {'href': up + f'cogs/{VINT}/{rel}', 'type': COG_TYPE, 'roles': ['data'], 'title': R['title'],
             'file:size': os.path.getsize(CDIR + rel), 'file:checksum': '1220' + FILES[rel]['sha'], 'bands': bands}
    ds = None
    return R['coll'], {'type': 'Feature', 'stac_version': STAC_VERSION, 'stac_extensions': list(EXT.values()), 'id': iid,
                       'collection': f'rw-{R["coll"]}-{VINT}', 'geometry': fp, 'bbox': [min(xs), min(ys), max(xs), max(ys)],
                       'properties': props, 'links': links, 'assets': {'data': asset}}, ids


# the dashboard's grid layers (for the "Open on the dashboard map" link)
DASH = set(re.findall(r"\['[^']*', '([a-z0-9_]+)', '[^']*', '(?:seq|div)'", open(PROJ + '/infra/api/static/index.js', encoding='utf-8').read()))

# ---------------------------------------------------------------- build
t0 = time.time()
items = {}; srcs = {}
aux0 = sum(f.endswith('.aux.xml') for _, _, fs in os.walk(CDIR) for f in fs)
with gdal.config_options({'GDAL_PAM_ENABLED': 'NO'}):    # never write .aux.xml next to a published COG
    for rel in DISK:
        if rel not in FILES: continue      # reported by the count check below
        k, it, ids = item(rel)
        items.setdefault(k, []).append(it); srcs.setdefault(k, []).extend(i for i in ids if i not in srcs.get(k, []))
ids_all = [i['id'] for v in items.values() for i in v]
dup = sorted({x for x in ids_all if ids_all.count(x) > 1})
if dup: raise ValueError(f'duplicate item ids: {dup}')
written = set()


def write(rel, obj):
    p = OUT + '/' + rel; os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8', newline='\n') as fh: fh.write(json.dumps(obj, indent=1, ensure_ascii=False) + '\n')
    written.add(rel)


vcat = {'type': 'Catalog', 'stac_version': STAC_VERSION, 'id': f'rightwhale-{VINT}',
        'title': f'Exposure Explorer data, vintage {VINT}',
        'description': f'Every COG of the dashboard\'s data vintage {VINT} (AIS year, Duke model version, GLORYS month, OBIS download date), by theme.',
        'links': [{'rel': 'root', 'href': '../catalog.json', 'type': 'application/json'},
                  {'rel': 'parent', 'href': '../catalog.json', 'type': 'application/json'}]}
for k in COLLS:
    if k not in items: continue
    its = sorted(items[k], key=lambda i: i['id']); ids = srcs[k]
    lic = sorted({i['properties']['license'] for i in its})
    lics = {i['properties']['license']: i for i in its}
    title, desc, kw = COLLS[k]
    starts = sorted(i['properties']['start_datetime'] for i in its); ends = sorted(i['properties']['end_datetime'] for i in its)
    bb = [min(i['bbox'][0] for i in its), min(i['bbox'][1] for i in its), max(i['bbox'][2] for i in its), max(i['bbox'][3] for i in its)]
    col = {'type': 'Collection', 'stac_version': STAC_VERSION, 'stac_extensions': [], 'id': f'rw-{k}-{VINT}', 'title': title,
           'description': desc + f' Vintage {VINT}. Each item is one Cloud-Optimized GeoTIFF; open it in place over HTTP (GDAL /vsicurl/, QGIS, rasterio) '
                                 'or download it. Not a regulatory product; not for navigation.',
           'keywords': kw + ['North Atlantic right whale', 'Cloud-Optimized GeoTIFF'],
           'license': lic[0] if len(lic) == 1 else 'other',
           'providers': providers(ids),
           'extent': {'spatial': {'bbox': [[round(x, 6) for x in bb]]}, 'temporal': {'interval': [[starts[0], ends[-1]]]}},
           'summaries': {k2: v2 for k2, v2 in (('rw:period', sorted({i['properties']['rw:period'] for i in its})),
                                               ('proj:code', sorted({i['properties']['proj:code'] for i in its} - {None})),
                                               ('license', lic)) if v2},
           'item_assets': {'data': {'type': COG_TYPE, 'roles': ['data'], 'title': 'Cloud-Optimized GeoTIFF'}},
           'links': [{'rel': 'root', 'href': '../../catalog.json', 'type': 'application/json'},
                     {'rel': 'parent', 'href': '../catalog.json', 'type': 'application/json'}]
                    + [lic_link(license_of(CR.match('cog', i['properties']['rw:path']))) for i in lics.values()]
                    + [{'rel': 'item', 'href': f"./{i['id']}/{i['id']}.json", 'type': 'application/geo+json', 'title': i['properties']['title']} for i in its]}
    write(f'{VINT}/{k}/collection.json', col)
    for i in its: write(f"{VINT}/{k}/{i['id']}/{i['id']}.json", i)
    vcat['links'].append({'rel': 'child', 'href': f'./{k}/collection.json', 'type': 'application/json', 'title': title})
write(f'{VINT}/catalog.json', vcat)
vints = sorted({VINT} | {d for d in (os.listdir(PUB) if os.path.isdir(PUB) else []) if os.path.isfile(f'{PUB}/{d}/catalog.json')})
root = {'type': 'Catalog', 'stac_version': STAC_VERSION, 'id': 'rightwhale', 'title': 'North Atlantic Right Whale Exposure Explorer: data catalog',
        'description': 'Cloud-Optimized GeoTIFFs behind the North Atlantic Right Whale Exposure Explorer (Conklin Geospatial), one child catalog per data '
                       'vintage. Each item gives the layer\'s units, time span, footprint, size, checksum, license and required credits, a download '
                       'link and a map-tile link. Derived data CC BY 4.0, SDM layers CC BY-NC 4.0, upstream data under their own licenses; the site '
                       'is non-commercial. Not a regulatory product; not for navigation.',
        'links': [{'rel': 'root', 'href': './catalog.json', 'type': 'application/json'},
                  {'rel': 'about', 'href': '../?tab=about', 'type': 'text/html', 'title': 'The dashboard: sources and licenses'}]
                 + [{'rel': 'child', 'href': f'./{v}/catalog.json', 'type': 'application/json', 'title': f'Vintage {v}' + (' (current)' if v == VINT else '')}
                    for v in vints]}
write('catalog.json', root)
# JSON of this vintage that was not written now (a COG that went away): moved to _to_delete/, never deleted
gone = [os.path.relpath(os.path.join(d, f), OUT) for d, _, fs in os.walk(f'{OUT}/{VINT}') for f in fs if f.endswith('.json')]
gone = [g for g in gone if g not in written]
if gone and not VERIFY:
    for g in gone:
        dst = PROJ + f'/_to_delete/stac/{g}'; os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.move(f'{OUT}/{g}', dst)
log(f'STAC: {len(ids_all)} items in {len(items)} collections, vintage {VINT} -> {OUT} ({time.time() - t0:.0f} s)'
    + (f'; {len(gone)} stale file(s) moved to _to_delete/stac' if gone and not VERIFY else ''))

# ---------------------------------------------------------------- checks
res = []
def chk(what, ok, detail): res.append([time.strftime('%Y-%m-%d %H:%M'), 's36', what, 'PASS' if ok else 'FAIL', detail])


aux1 = sum(f.endswith('.aux.xml') for _, _, fs in os.walk(CDIR) for f in fs)
chk('nothing written next to the COGs (no .aux.xml)', aux1 == aux0 == 0, f'{aux0} before, {aux1} after')
chk('items = catalog.files COGs = COG files on disk', len(ids_all) == len(FILES) == len(DISK),
    f'{len(ids_all)} items, {len(FILES)} catalog.files rows, {len(DISK)} files on disk; not in catalog.files: {[d for d in DISK if d not in FILES][:3]}')
# every object read back from disk; every data href resolves to a file whose size and sha256 match (all files)
objs = {}
for rel in sorted(written):
    with open(OUT + '/' + rel, encoding='utf-8') as fh: objs[rel] = json.load(fh)
its = {r: o for r, o in objs.items() if o['type'] == 'Feature'}
bad = []
for r, o in its.items():
    a = o['assets']['data']; p = os.path.normpath(os.path.join(PUB, os.path.dirname(r), a['href']))     # as served: stac/ and cogs/ share the site root
    p = PROJ + '/Data/cogs/' + p.split('/cogs/', 1)[1] if '/cogs/' in p else p
    if not os.path.isfile(p) or os.path.getsize(p) != a['file:size'] or '1220' + sha256_file(p) != a['file:checksum']: bad.append(o['id'])
chk('every data href resolves to a file with the same size and sha256 (all items, local)', its and not bad, f'{len(its) - len(bad)} of {len(its)}; bad: {bad[:3]}')
# footprints: the 5 km grid COGs have exactly the grid's footprint; every other footprint is valid and overlaps the grid
bad5, badx, n5 = [], [], 0
for r, o in its.items():
    g = ogr.CreateGeometryFromJson(json.dumps(o['geometry'])); x0, x1, y0, y1 = g.GetEnvelope()
    if o['properties']['proj:shape'] == [H, W] and o['properties']['proj:transform'][:1] == [5000.0]:
        n5 += 1
        if max(abs(x0 - GX0), abs(x1 - GX1), abs(y0 - GY0), abs(y1 - GY1)) > 1e-4: bad5.append(o['id'])
    if not (g.IsValid() and -180 <= x0 and x1 <= 180 and -90 <= y0 and y1 <= 90 and x0 < GX1 and x1 > GX0 and y0 < GY1 and y1 > GY0
            and [round(v, 6) for v in o['bbox']] == [round(v, 6) for v in (x0, y0, x1, y1)]):
        badx.append(o['id'])
chk('footprints: 5 km grid COGs = the grid extent (within 0.0001°); all valid, bbox = footprint, overlapping the grid', not bad5 and not badx,
    f'{n5} on the 5 km grid ({len(bad5)} off: {bad5[:3]}); {len(badx)} invalid or outside: {badx[:3]}; grid {GX0:.2f}..{GX1:.2f} E, {GY0:.2f}..{GY1:.2f} N')
cols = {r: o for r, o in objs.items() if o['type'] == 'Collection'}
nolic = [o['id'] for o in list(cols.values()) + list(its.values())
         if not (o.get('license') or o['properties'].get('license')) or not (o.get('providers') or o.get('properties', {}).get('providers'))
         or not any(l['rel'] == 'license' for l in o['links'])]
chk('every collection and item has a license, providers and a license link', cols and not nolic, f'{len(cols)} collections, {len(its)} items; missing: {nolic[:3]}')
in_items = {(v, p) for o in its.values() for v in [o['properties'].get('rw:variable')] + o['properties'].get('rw:variables', []) if v
            for p in [o['properties']['rw:period']]}
want_v = {v for rel, lay in LAYERS.items() if rel in FILES for v, _, _ in lay}; got_v = {v for v, _ in in_items}
# the API links each COG to its item by cogs.stac_href (report downloads, DATA_LINKS.txt, the map's layer link): every item must be there
off = [r for r, o in its.items() if r != CG.stac_href(VINT, o['properties']['rw:path'])[len('/stac/'):]]      # r: path under the stac root
chk('every item is where the API links it (cogs.stac_href)', its and not off, f'{len(its) - len(off)} of {len(its)}; elsewhere: {off[:3]}')
chk('every grid layer with a COG is named in an item', want_v <= got_v, f'{len(want_v & got_v)} of {len(want_v)} variables; missing: {sorted(want_v - got_v)[:3]}')
# stac-validator (throwaway container; fetches the JSON schemas)
docker = shutil.which('docker') or next((d for d in ('/usr/local/bin/docker', '/opt/homebrew/bin/docker', os.path.expanduser('~/.orbstack/bin/docker'))
                                         if os.path.exists(d)), None)
try:
    pr = subprocess.run([docker, 'run', '--rm', '-v', f'{OUT}:/stac:ro', 'python:3.12-slim', 'sh', '-c',
                         f'pip install -q --root-user-action=ignore --disable-pip-version-check {VALIDATOR} >/dev/null 2>&1 && '
                         'stac-validator /stac/catalog.json --recursive'], capture_output=True, text=True, timeout=900)
    vr = json.JSONDecoder().raw_decode(pr.stdout[pr.stdout.find('['):])[0] if '[' in pr.stdout else []   # a JSON list, then a text summary
    nv = sum(1 for x in vr if x.get('valid_stac')); inval = [x.get('path', '?').replace('/stac/', '') + ': ' + str(x.get('error_message', ''))[:120]
                                                            for x in vr if not x.get('valid_stac')]
    chk('stac-validator: every object valid', pr.returncode == 0 and not inval and nv == len(objs),
        f'{VALIDATOR}: {nv} valid of {len(objs)} objects; exit {pr.returncode}; invalid: {inval[:2]} {pr.stderr[-200:] if pr.returncode and not inval else ""}')
except Exception as e:
    chk('stac-validator: every object valid', False, f'could not run ({type(e).__name__}: {e})')
# published = rebuilt (verification mode): byte-identical files, and none extra in the vintage folder
if VERIFY:
    diff = [r for r in sorted(written) if r != 'catalog.json' and not (os.path.isfile(f'{PUB}/{r}') and filecmp.cmp(f'{OUT}/{r}', f'{PUB}/{r}', shallow=False))]
    extra = [os.path.relpath(os.path.join(d, f), PUB) for d, _, fs in os.walk(f'{PUB}/{VINT}') for f in fs]
    extra = [e for e in extra if e not in written]
    rootok = os.path.isfile(f'{PUB}/catalog.json') and json.load(open(f'{PUB}/catalog.json'))['links'] == root['links']
    chk('published catalog = rebuilt catalog (byte-identical)', not diff and not extra and rootok,
        f'{len(written)} files; differ or missing: {len(diff)} {diff[:3]}; extra: {extra[:3]}; root ok: {rootok}')
# over HTTP (the published catalog through Caddy): one item per collection: the xyz tile at zoom 5 and the data file (Range;
# the whole file and its sha256 for the three smallest)
def hget(path, headers=None):
    c = http.client.HTTPConnection('127.0.0.1', 8080, timeout=60); c.request('GET', path, headers=headers or {})
    r = c.getresponse(); b = r.read(); h = {k.lower(): v for k, v in r.getheaders()}; c.close(); return r.status, h, b


def tile(lon, lat, z=5):
    n = 2 ** z; x = int((lon + 180) / 360 * n); la = math.radians(lat)
    return x, int((1 - math.log(math.tan(la) + 1 / math.cos(la)) / math.pi) / 2 * n)


bad = []; nchk = 0
try:
    st, h, b = hget('/stac/catalog.json')
    if st != 200 or 'json' not in h.get('content-type', '') or h.get('access-control-allow-origin') != '*': bad.append(f'root {st} {h.get("content-type")}')
    sample = [sorted(v, key=lambda i: i['assets']['data']['file:size'])[len(v) // 2] for k, v in sorted(items.items())]
    smallest = sorted((i for v in items.values() for i in v), key=lambda i: i['assets']['data']['file:size'])[:3]
    for it in sample:
        base = f"/stac/{VINT}/{it['collection'].split('-')[1]}/{it['id']}/"
        st, _, _ = hget(base + it['id'] + '.json')
        if st != 200: bad.append(f"{it['id']}: item {st}")
        g = ogr.CreateGeometryFromJson(json.dumps(it['geometry'])); box = ogr.CreateGeometryFromWkt(
            f'POLYGON(({GX0} {GY0},{GX1} {GY0},{GX1} {GY1},{GX0} {GY1},{GX0} {GY0}))')
        c = g.Intersection(box).PointOnSurface() if g.Intersects(box) else g.PointOnSurface()
        x, y = tile(c.GetX(), c.GetY())
        href = next(l['href'] for l in it['links'] if l['rel'] == 'xyz')
        u = urllib.parse.urljoin('http://h' + base, href.replace('{z}', '5').replace('{x}', str(x)).replace('{y}', str(y)))[len('http://h'):]
        st, h, b = hget(u); nchk += 1
        if st != 200 or not b.startswith(b'\x89PNG'): bad.append(f"{it['id']}: tile 5/{x}/{y} {st}")
        u = urllib.parse.urljoin('http://h' + base, it['assets']['data']['href'])[len('http://h'):]
        st, h, b = hget(u, {'Range': 'bytes=0-1023'})
        if st != 206 or h.get('content-range') != f"bytes 0-1023/{it['assets']['data']['file:size']}": bad.append(f"{it['id']}: data {st} {h.get('content-range')}")
    for it in smallest:
        base = f"/stac/{VINT}/{it['collection'].split('-')[1]}/{it['id']}/"
        st, h, b = hget(urllib.parse.urljoin('http://h' + base, it['assets']['data']['href'])[len('http://h'):])
        if st != 200 or '1220' + hashlib.sha256(b).hexdigest() != it['assets']['data']['file:checksum']: bad.append(f"{it['id']}: download {st}")
except Exception as e:
    bad.append(f'{type(e).__name__}: {e}')
chk('over HTTP: root JSON with CORS; one item per collection: item 200, xyz tile 200 (PNG), data Range 206 = file:size; 3 downloads = sha256',
    nchk == len(items) and not bad, f'{nchk} collections; ' + ('; '.join(bad[:4]) or 'ok') + ('' if not VERIFY else ' (published catalog)'))

for r in res: print(f'{r[3]:5s} {r[2]}: {r[4]}')
with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh: csv.writer(fh).writerows(res)
