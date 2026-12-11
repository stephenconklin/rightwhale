"""Step 40c. License and citation of every OBIS dataset behind the project's OBIS records (cloud-native plan, workstream L).

OBIS asks users to "cite all datasets you have used" and to respect each dataset's license (manual.obis.org/citing.html,
policy.html). The OBIS CSV pulls carry a dataset id (right whale pull, s01) or only a dataset name (target-group pull, s40a),
so the licenses are read from the OBIS API:
  * right whale records (F('obis')): /v3/dataset/<id> for every dataset_id in the file
  * SDM target-group background (F('obis_tg'), humpback/fin/minke/sei): /v3/dataset?taxonid=...&geometry=...&startdate=2003-01-01,
    the same query area and dates as s40a. All datasets that query returns are listed (a superset of the ones used).
The API answers are cached in Data/raw/obis/obis_dataset_metadata_<OBIS_PULL>.json (kept unless FORCE), so a rerun is offline.

Writes the tracked list infra/api/obis_datasets.csv (the API image serves it at /api/sources/obis_datasets.csv and puts it in
every area data ZIP; s34 loads it into catalog.obis_datasets). Columns: dataset_id, title, license (CC0-1.0 | CC-BY-4.0 | CC-BY-NC-4.0 | none), redistribute
(no when no license is stated: shown on the map, never in bulk downloads; Steve, 2026-12-08), used_for, narw_records,
citation, url. Verification mode (RW_VERIFY=1): writes Data/_verify/obis_datasets.csv and compares it with the tracked file."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import urllib.request, urllib.parse, re, collections
import pandas as pd
FORCE = globals().get('FORCE', False)
CACHE = RAW + f'/obis/obis_dataset_metadata_{OBIS_PULL}.json'
TRACKED = PROJ + '/infra/api/obis_datasets.csv'
OUT = PROJ + '/Data/_verify/obis_datasets.csv' if VERIFY else TRACKED
TG_TAXA = '137092,137091,137087,137088'                 # Megaptera novaeangliae, Balaenoptera physalus, B. acutorostrata, B. borealis
TG_GEOM = 'POLYGON((-82 24,-50 24,-50 52,-82 52,-82 24))'  # = s40a's query


def get(u):
    req = urllib.request.Request(u, headers={'User-Agent': 'RightWhale-practice-project (github.com/stephenconklin)'})
    return json.load(urllib.request.urlopen(req, timeout=120))


def license_of(text):
    """SPDX id from OBIS's intellectualrights text (OBIS accepts CC0, CC BY and CC BY-NC only)."""
    t = (text or '').lower()
    if re.search(r'non.?commercial|by-nc', t): return 'CC-BY-NC-4.0'
    if re.search(r'cc0|public domain', t): return 'CC0-1.0'
    if re.search(r'attribution|cc-by|cc by', t): return 'CC-BY-4.0'
    return 'none'


narw = pd.read_csv(RAW + '/' + F('obis'), usecols=['dataset_id'], low_memory=False)['dataset_id'].dropna().astype(str)
counts = narw.value_counts().to_dict()
if os.path.exists(CACHE) and not FORCE:
    meta = json.load(open(CACHE)); log('OBIS dataset metadata from cache:', CACHE)
else:
    meta = {'narw': {}, 'tg': []}
    for i, d in enumerate(sorted(counts)):
        meta['narw'][d] = (get('https://api.obis.org/v3/dataset/' + d).get('results') or [{}])[0]
        time.sleep(0.2)
    q = urllib.parse.urlencode({'taxonid': TG_TAXA, 'geometry': TG_GEOM, 'startdate': '2003-01-01', 'size': 1000})
    meta['tg'] = get('https://api.obis.org/v3/dataset?' + q)['results']
    if not VERIFY:
        with open(CACHE, 'w') as fh: json.dump(meta, fh)
    log('OBIS dataset metadata fetched:', len(meta['narw']), 'right whale datasets,', len(meta['tg']), 'target-group datasets')

rows = {}
def add(x, use, n=0):
    d = x.get('id')
    if not d: return
    r = rows.setdefault(d, {'dataset_id': d, 'title': (x.get('title') or '').strip(), 'license': license_of(x.get('intellectualrights')),
                            'used_for': set(), 'narw_records': 0, 'citation': ' '.join((x.get('citation') or '').split()),
                            'url': 'https://obis.org/dataset/' + d})
    r['used_for'].add(use); r['narw_records'] += n
for d, x in meta['narw'].items(): add(x, 'right whale records (map, area sightings, SDM presences)', counts.get(d, 0))
for x in meta['tg']: add(x, 'SDM target-group background')
missing = sorted(set(counts) - set(rows))
out = []
for r in sorted(rows.values(), key=lambda r: (-r['narw_records'], r['title'])):
    r['redistribute'] = 'no' if r['license'] == 'none' else 'yes'
    r['used_for'] = '; '.join(sorted(r['used_for']))
    out.append([r[k] for k in ('dataset_id', 'title', 'license', 'redistribute', 'used_for', 'narw_records', 'citation', 'url')])
write_csv(OUT, ['dataset_id', 'title', 'license', 'redistribute', 'used_for', 'narw_records', 'citation', 'url'], out)
lic = collections.Counter(r[2] for r in out if r[5]); recs = collections.Counter()
for r in out: recs[r[2]] += r[5]
res = [['PASS' if not missing else 'FAIL', 'every right whale dataset id has OBIS metadata', f'{len(counts)} ids; missing: {missing[:5]}'],
       ['PASS' if sum(recs.values()) == len(narw) else 'FAIL', 'right whale records covered', f'{sum(recs.values())} of {len(narw)}'],
       ['INFO', 'right whale datasets by license', f'{dict(lic)}; records {dict(recs)}'],
       ['INFO', 'target-group datasets listed', str(sum(1 for r in out if 'target-group' in r[4]))]]
if VERIFY and os.path.exists(TRACKED):
    same = open(OUT).read() == open(TRACKED).read()
    res.append(['PASS' if same else 'DIFF', 'obis_datasets.csv equals the tracked infra/api/obis_datasets.csv', ''])
for st, o, d in res: print(f'{st:5s} {o}: {d}')
with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh:
    csv.writer(fh).writerows([[time.strftime('%Y-%m-%d %H:%M'), 's40c', o, st, d] for st, o, d in res])
