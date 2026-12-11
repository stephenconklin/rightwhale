"""Step 01. Check every source for a newer release than the versions in rw_config.py.
(moved from Scripts/check_data_updates.py on 2026-12-05; reads data versions from rw_config.py and honours RW_VERIFY)
Check each project data source for a newer release than the copy in Data/raw (run in QGIS Python, or any Python with network).
Writes Documents/data_update_check_<date>.csv (RW_VERIFY=1: Data/_verify/) and prints a table. It only checks; downloads
are done by the per-source steps. Every 'in project' value comes from rw_config.py (code review PIPE-15).
Sources that publish only as reports (population estimate, Canadian interim orders, DFO science advice) are listed as manual checks."""
import csv, datetime, json, os, re, subprocess
PROJ = os.environ.get('RW_PROJ', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale')
exec(open(PROJ + '/Scripts/pipeline/rw_config.py').read())   # versions currently used
TODAY = datetime.date.today().isoformat()
CM = os.path.expanduser('~/venvs/cmems/bin/copernicusmarine')

def get(url, t=40):
    r = subprocess.run(['curl', '-sS', '-g', '-L', '-A', 'Mozilla/5.0', '--max-time', str(t), url], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ''
def head_ok(url):
    r = subprocess.run(['curl', '-sS', '-I', '-L', '--max-time', '30', '-o', '/dev/null', '-w', '%{http_code}', url], capture_output=True, text=True)
    return r.stdout.strip() == '200'

rows = []
def add(id_, name, local, latest, newer, how):
    rows.append([id_, name, local, latest, 'YES' if newer else ('no' if newer is False else 'check'), how])

# D01 Duke NARW model
t = get('https://seamap.env.duke.edu/models/Duke/EC')
plain = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', t))
m = re.search(r'North Atlantic right whale\s+Eubalaena glacialis\s+([\d.]+)\s+(\d{4}-\d{2}-\d{2})', plain)
v = m.group(1) if m else '?'
add('D01', 'Duke NARW density model', DUKE_VERSION, f'{v} ({m.group(2)})' if m else 'page not parsed', (v != DUKE_VERSION) if m else None,
    'seamap.env.duke.edu/models/Duke/EC; set DUKE_VERSION, re-run s02 onward')

# D04 AIS transit counts and AIS tracks
yr = AIS_YEAR
nxt = head_ok(f'https://ocmgeodatastor1.blob.core.windows.net/marinecadastre/ais/aistransit/ais-transit-count-{yr + 1}.tif')
add('D04', 'AIS Vessel Transit Counts (annual)', str(yr), str(yr + 1) if nxt else str(yr), nxt, 'download COG, rebuild ais_*_mean_transits_5km.tif, re-run risk')
idx = get('https://ocmgeodatastor1.blob.core.windows.net/marinecadastre/aistrack/index-aistrack.html')
months = sorted(set(re.findall(r'ais-track-(\d{4}-\d{2})\.parquet', idx)))
add('P11', 'AIS vessel tracks (monthly GeoParquet) for speed', f'{AIS_YEAR}-01..{AIS_YEAR}-12', months[-1] if months else '?',
    (months[-1] >= f'{AIS_YEAR + 1}-12') if months else None, 's17_ais_speed_monthly.py YEAR (background); use a full calendar year')

# D19 GLORYS
try:
    env = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME')}
    j = json.loads(subprocess.run([CM, 'describe', '-i', 'cmems_mod_glo_phy_my_0.083deg_P1M-m', '--disable-progress-bar'], capture_output=True, text=True, env=env, timeout=120).stdout)
    last = None
    for p in j['products']:
        for d in p['datasets']:
            for vv in d['versions']:
                for part in vv['parts']:
                    for s in part['services']:
                        for var in s.get('variables', []):
                            for c in var.get('coordinates', []):
                                if c['coordinate_id'] == 'time' and c.get('values'):
                                    last = max(last or 0, max(c['values']))
    lastd = datetime.datetime.utcfromtimestamp(last / 1000).strftime('%Y-%m') if last else '?'
    add('D19', 'GLORYS12 monthly temperature', GLORYS_EXT_END, lastd, lastd > GLORYS_EXT_END if last else None, 'copernicusmarine subset (see METHODS); set GLORYS_EXT_END, re-run s10, s20, s21')
except Exception as e:
    add('D19', 'GLORYS12 monthly temperature', GLORYS_EXT_END, f'error: {e}', None, 'run copernicusmarine describe by hand')

# D05 OBIS
t = get('https://api.obis.org/v3/occurrence?scientificname=Eubalaena%20glacialis&size=1')
try: tot = json.loads(t)['total']
except Exception: tot = None
add('D05', 'OBIS right whale occurrences', f'{OBIS_RECORDS:,} records ({OBIS_PULL})', f'{tot:,} records' if tot else '?', (tot > OBIS_RECORDS) if tot else None,
    're-query OBIS (s01 MODE=download), set OBIS_PULL/OBIS_RECORDS, re-run s07, s30-s35 and Fig 1')

# D03 U.S. SMAs (OPR feature service)
t = get('https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/Seasonal_Management_Areas/FeatureServer/3?f=json')
try:
    le = json.loads(t).get('editingInfo', {}).get('lastEditDate'); led = datetime.datetime.utcfromtimestamp(le / 1000).date().isoformat() if le else '?'
except Exception: led = '?'
add('D21', 'U.S. Seasonal Management Areas', f'downloaded {SMA_PULL}', f'last edit {led}', (led > SMA_PULL) if led != '?' else None,
    's14_speed_zones, s15_speed_zone_coverage; watch the 2026 ANPRM (91 FR 10580) for a proposed rule')

# GEBCO
t = get('https://www.gebco.net/data-products/gridded-bathymetry-data')
ys = sorted(set(int(y) for y in re.findall(r'GEBCO[_ ](20\d\d)', t)))
add('D08', 'GEBCO grid', str(GEBCO_YEAR), str(ys[-1]) if ys else '?', (ys[-1] > GEBCO_YEAR) if ys else None, 'download.gebco.net subsets; re-run s06 (covariates, hillshade)')

# Manual checks (publish as reports or legal notices)
for id_, name, local, how in [
    ('R01', 'NARW population estimate (NARW Consortium report card, each Oct-Nov)', '382 in 2025 (released 2026-11-16)', 'narwc.org report card; update Fig 1 context line'),
    ('R02', 'NOAA NEFSC population estimate (Linden)', '1990-2024 report (2025-12-02)', 'repository.library.noaa.gov'),
    ('D22', 'Transport Canada Gulf of St. Lawrence interim order (annual, ~April)', '2026 order (Canada Gazette I, 2026-04-25)', 'new order each spring; retype Schedule coordinates in s14_speed_zones.py, set CA_ORDER_YEAR'),
    ('D18', 'DFO important habitat science advice', 'CSAS Res. Doc. 2025/059', 'publications.gc.ca; check for official GIS release'),
    ('R03', 'DFO vessel-strike risk, Gulf of St. Lawrence', 'CSAS SAR 2026/047 (Sep 2026)', 'compare with Canadian zone results'),
    ('D09', 'NOAA NMFS Fishing Footprints', '2020-2024 average', 'Northeast Ocean Data; re-sample if a 2021-2025 layer appears'),
    ('D02', 'U.S. critical habitat', '81 FR 4837 (2016)', 'Federal Register; no revision as of 2026-12-04'),
]:
    add(id_, name, local, 'manual check', None, how)

out = PROJ + (f'/Data/_verify/data_update_check_{TODAY}.csv' if os.environ.get('RW_VERIFY') == '1' else f'/Documents/data_update_check_{TODAY}.csv')
with open(out, 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['id', 'source', 'in_project', 'latest_found', 'newer_available', 'how_to_update']); w.writerows(rows)
for r in rows: print(' | '.join(map(str, r)))
print('written', out)
