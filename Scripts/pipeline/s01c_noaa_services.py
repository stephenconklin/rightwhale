"""Step 01c. Fetch NOAA Fisheries Office of Protected Resources layers found on 2026-12-05 (services2.arcgis.com/C8EMgrsFcRFL6LrL):
  * Proposed_Right_Whale_Seasonal_Speed_Zones_Original/8: proposed seasonal speed zones (2022 proposed rule, 87 FR 46921)
  * NEFSC_Dynamic_Management_Areas/0: currently active DMAs / Slow Zones. The service has NO history, so each run saves a
    dated snapshot; a scheduled daily run would build the archive that DATA_GAPS G13 needs.
  * North_Atlantic_Right_Whale_Aerial_Survey/0-1: NEFSC aerial survey design (planned lines and stratum; not flown effort)
  * North_Atlantic_Right_Whale_Active_Speed_Zone_Vessel_Traffic_Metrics_Hosted_View: per active SMA and month, transits,
    distance and hours by vessel size class (tables *_02_*, Nov-Oct years 2008-09 .. 2025-26). The distance-by-speed-class
    tables (*_01_*, 47,520 rows each) are fetched only when FETCH_SPEED_CLASS = True.
Raw files go to Data/raw/noaa_services/ (snapshots are never overwritten; the others are re-fetched only if missing or FORCE).
Verification mode (RW_VERIFY=1) downloads nothing into Data/raw: it reads the files already there (latest DMA snapshot) and
fails if one is missing."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import datetime
FORCE = globals().get('FORCE', False); FETCH_SPEED_CLASS = globals().get('FETCH_SPEED_CLASS', False)
B = 'https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/'
D = RAW + '/noaa_services/'; os.makedirs(D, exist_ok=True)
today = datetime.date.today().isoformat()


def fetch(url, out, snapshot=False):
    if VERIFY:   # never write Data/raw in verification mode
        if snapshot:
            import glob as _g; snaps = sorted(_g.glob(D + 'dma_slow_zones_snapshot_*.geojson'))
            if not snaps: raise FileNotFoundError('no DMA snapshot in ' + D + ' (run s01c in real mode)')
            out = snaps[-1]
        if not os.path.exists(out): raise FileNotFoundError(out + ' missing (run s01c in real mode)')
        return len(json.load(open(out))['features'])
    if os.path.exists(out) and not FORCE and not snapshot:
        return len(json.load(open(out))['features'])
    if snapshot and os.path.exists(out):
        return len(json.load(open(out))['features'])
    return len(arcgis_query_geojson(url, out=out)['features'])


n = {}
n['proposed_ssz'] = fetch(B + 'Proposed_Right_Whale_Seasonal_Speed_Zones_Original/FeatureServer/8', D + 'proposed_seasonal_speed_zones_2022.geojson')
n['dma_snapshot'] = fetch(B + 'NEFSC_Dynamic_Management_Areas/FeatureServer/0', D + f'dma_slow_zones_snapshot_{today}.geojson', snapshot=True)
n['aerial_lines'] = fetch(B + 'North_Atlantic_Right_Whale_Aerial_Survey/FeatureServer/0', D + 'nefsc_aerial_survey_lines.geojson')
n['aerial_strata'] = fetch(B + 'North_Atlantic_Right_Whale_Aerial_Survey/FeatureServer/1', D + 'nefsc_aerial_survey_strata.geojson')
M = B + 'North_Atlantic_Right_Whale_Active_Speed_Zone_Vessel_Traffic_Metrics_Hosted_View/FeatureServer'
svc = json.loads(curl(M + '?f=json'))
rows, rows01 = [], []
for l in svc.get('layers', []):
    name = l['name']; season = name[-9:]                      # e.g. 2024_2025 (November to October)
    if '_02_' in name:
        out = D + f'speedzone_metrics/{name}.geojson'
        fetch(f'{M}/{l["id"]}', out)
        for f in json.load(open(out))['features']:
            p = f['properties']; rows.append([season, p['month'], p['zone_name'], p['vessel_size_class'], p['transit_count'], p['dist_nm'], p['op_hrs']])
    elif '_01_' in name and FETCH_SPEED_CLASS:
        out = D + f'speedzone_metrics/{name}.geojson'
        fetch(f'{M}/{l["id"]}', out)
        for f in json.load(open(out))['features']:
            p = f['properties']; rows01.append([season, p['month'], p['zone_name'], p['vessel_type'], p['vessel_size_class'], p['sog_class'], p['sog_class_dist_nm']])
write_csv(PROC + '/speedzones/noaa_speedzone_transits_by_size_2008_2026.csv',
          ['season_nov_oct', 'month', 'zone_name', 'vessel_size_class', 'transit_count', 'dist_nm', 'op_hrs'], rows)
if rows01:
    write_csv(PROC + '/speedzones/noaa_speedzone_distance_by_speed_class_2008_2026.csv',
              ['season_nov_oct', 'month', 'zone_name', 'vessel_type', 'vessel_size_class', 'sog_class', 'sog_class_dist_nm'], rows01)
log('NOAA services:', n, 'speed-zone metric rows', len(rows), 'speed-class rows', len(rows01))
