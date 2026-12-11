"""Step 40a. Target-group background for the species distribution model (SDM): OBIS records of other baleen whales
(humpback, fin, minke, sei) in the right whale study region. They come largely from the same aerial and vessel surveys
as the right whale sightings, so their locations carry the same survey-effort bias; using them as background makes the
model compare where right whales were seen with where surveys found OTHER whales, instead of with random ocean.
Writes Data/raw/obis/obis_targetgroup_baleen_<OBIS_TG_PULL>.csv (existing file kept unless FORCE)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import urllib.parse
FORCE = globals().get('FORCE', False)
OUT = RAW + '/' + F('obis_tg')
SPECIES = ['Megaptera novaeangliae', 'Balaenoptera physalus', 'Balaenoptera acutorostrata', 'Balaenoptera borealis']
FIELDS = 'id,decimalLatitude,decimalLongitude,eventDate,date_year,month,scientificName,datasetName,basisOfRecord,coordinateUncertaintyInMeters'
GEOM = 'POLYGON((-82 24,-50 24,-50 52,-82 52,-82 24))'
if os.path.exists(OUT) and not FORCE:
    log('target-group file exists:', OUT)
else:
    rows = []
    for sp in SPECIES:
        after, n0 = None, len(rows)
        while True:
            u = ('https://api.obis.org/v3/occurrence?' + urllib.parse.urlencode({'scientificname': sp, 'geometry': GEOM, 'startdate': '2003-01-01',
                 'size': 10000, 'fields': FIELDS, **({'after': after} if after else {})}))
            res = json.loads(curl(u, timeout=300)).get('results', [])
            if not res: break
            rows += [[r.get(c, '') for c in FIELDS.split(',')] for r in res]; after = res[-1]['id']
        log(sp, len(rows) - n0, 'records')
    write_csv(OUT, FIELDS.split(','), rows)
    log('target-group records', len(rows), '->', OUT)
