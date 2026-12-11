"""Step 40b. iNaturalist research-grade North Atlantic right whale observations (taxon 41570), for the dashboard's
"community sightings" layer and for cross-checking the iNaturalist records already inside the OBIS download.

Why a separate pull when OBIS already carries ~80% of them (dataset "iNaturalist research-grade observations")?
OBIS keeps no observation ID, observer or licence, which the dashboard needs for attribution and licence filtering.

Locations: right whales are IUCN Critically Endangered, so iNaturalist obscures every public location to a random
point inside a ~0.2 x 0.2 degree cell (public_positional_accuracy ~ 28 km). These coordinates are kept as published:
they are NOT to be refined, and they are too coarse for the 5 km grid (s40 drops records with uncertainty > 5 km).

Writes Data/raw/inaturalist/inat_eubalaena_glacialis_research_<INAT_PULL>.csv (existing file kept unless FORCE).
API: https://api.inaturalist.org/v1/observations, 1 request per second (iNaturalist's recommended rate)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import urllib.request, time
import pandas as pd
FORCE = globals().get('FORCE', False)
OUT = RAW + '/' + F('inat')
TAXON = 41570
COLS = ['inat_id', 'observed_on', 'time_observed_at', 'latitude', 'longitude', 'obscured', 'taxon_geoprivacy', 'geoprivacy',
        'public_positional_accuracy_m', 'quality_grade', 'license_code', 'observer_login', 'n_photos', 'place_guess', 'url']


def get(u):
    req = urllib.request.Request(u, headers={'User-Agent': 'RightWhale-practice-project (github.com/stephenconklin)'})
    return json.load(urllib.request.urlopen(req, timeout=60))


if os.path.exists(OUT) and not FORCE:
    log('iNaturalist file exists:', OUT)
else:
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    rows, idb = [], 0
    while True:
        d = get(f'https://api.inaturalist.org/v1/observations?taxon_id={TAXON}&quality_grade=research&per_page=200'
                f'&order_by=id&order=asc&id_above={idb}')
        res = d.get('results', [])
        if not res: break
        for o in res:
            lat, lon = (o['location'].split(',') if o.get('location') else ('', ''))
            rows.append([o['id'], o.get('observed_on') or '', o.get('time_observed_at') or '', lat, lon, o.get('obscured'),
                         o.get('taxon_geoprivacy') or '', o.get('geoprivacy') or '', o.get('public_positional_accuracy') or '',
                         o.get('quality_grade'), o.get('license_code') or '', (o.get('user') or {}).get('login', ''),
                         len(o.get('photos') or []), (o.get('place_guess') or '').replace('\n', ' '), o.get('uri') or ''])
        idb = res[-1]['id']; time.sleep(1)
    write_csv(OUT, COLS, rows)
    log('iNaturalist research-grade observations', len(rows), '->', OUT)

df = pd.read_csv(OUT)
log('rows', len(df), '| obscured', int(df['obscured'].astype(str).eq('True').sum()),
    '| licensed (CC)', int(df['license_code'].notna().sum()), '| no location', int(df['latitude'].isna().sum()),
    '| median public accuracy m', float(df['public_positional_accuracy_m'].median()))
