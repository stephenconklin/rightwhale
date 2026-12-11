"""Step 01. Download (or check) every raw source in Data/raw/. Run in QGIS Python.
MODE = 'check' (default): for every source, report whether the local copy exists, its size or feature count against the
        value recorded on 2026-12-04, and whether the source URL still answers. Writes Data/_verify/download_check.csv.
MODE = 'download': fetch sources whose local copy is missing (existing files are never overwritten unless FORCE = True).
Raw files are kept exactly as received. Sources that cannot be fetched by script are listed as MANUAL with instructions.
Other steps fetch their own data: fishing footprints (s05a region-wide, cached; s05 action area), DFO AIS density (s07c
rasters; s07a/s07b points, superseded), AIS vessel tracks (s17), NOAA OPR services (s01c), the SDM pulls (s40a, s40b), the
speed-zone sources (s14 inputs, listed here), eMOLT (listed here)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
exec(open(PIPE + '/rw_common.py').read())
import zipfile, urllib.parse

MODE = globals().get('MODE', 'check'); FORCE = globals().get('FORCE', False)
AG = lambda base, **kw: base + '/query?' + urllib.parse.urlencode(dict(dict(where='1=1', outFields='*', outSR='4326', f='geojson'), **kw))
BB_ATL = '-82.5,23.5,-56,48'
SRC = [
    # id, local path (relative to Data/raw), url, kind, recorded size/features, note
    ('D01', F('duke_zip'),
     f'https://seamap.env.duke.edu/seamap-models-files/Duke/EC/North_Atlantic_right_whale/v{DUKE_VERSION}/EC_North_Atlantic_right_whale_v{DUKE_VERSION}.zip',
     'zip', 751_791_194, 'extract to duke_narw/ (Rasters, Maps, Animations, report, paper)'),
    ('D02', 'critical_habitat/WhaleNorthAtlanticRight_20160127.zip',
     'https://www.arcgis.com/sharing/rest/content/items/3115892b737a447abe2affa7e773701c/data', 'zip', None, 'extract shapefile (2 units)'),
    ('D03', 'sma/narw_sma.geojson', AG('https://coast.noaa.gov/arcgis/rest/services/Hosted/NorthAtlanticRightWhaleSeasonalManagementAreas/FeatureServer/0'),
     'geojson', 10, 'display copy; analysis uses D21'),
    ('D04', F('ais_raw'), f'https://ocmgeodatastor1.blob.core.windows.net/marinecadastre/ais/aistransit/ais-transit-count-{AIS_YEAR}.tif',
     'file', None, 'COG, ~560 MB'),
    ('D05', F('obis'), 'OBIS', 'obis', OBIS_RECORDS, 'api.obis.org v3, paged by id'),
    ('D06', 'shipping/shipping_lanes_regs_atlantic.geojson',
     AG('https://encdirect.noaa.gov/arcgis/rest/services/NavigationChartData/MarineTransportation/FeatureServer/0', geometry=BB_ATL,
        geometryType='esriGeometryEnvelope', inSR='4326', spatialRel='esriSpatialRelIntersects'), 'geojson', 111, 'ENC Direct, refreshed weekly'),
    ('D07', F('wind'),
     AG('https://services7.arcgis.com/G5Ma95RzqJRPKsWL/arcgis/rest/services/Wind_Lease_Boundaries__BOEM_/FeatureServer/8'), 'geojson', 52, ''),
    ('D08', 'gebco/', 'MANUAL', 'manual', None,
     'GEBCO 2026 subsets from https://download.gebco.net (Grid: GEBCO 2026; formats GeoTIFF; Bathymetry + TID): N48 S22 W-82.5 E-56; '
     'N52 S47.9 W-72 E-52; N72 S15 W-103 E-10. Save the baskets (GEBCO_04_Dec_2026_*.zip) here and extract (this script extracts zips).'),
    ('D10', 'historical_chart/13267-12-2004.jpg', 'MANUAL', 'manual', None,
     'NOAA Historical Map & Chart Collection (historicalcharts.noaa.gov): chart 13267 Massachusetts Bay, 1:80,000, edition Dec 2004, full-resolution JPEG'),
    ('D12', 'gebco/gebco_undersea_features_point_features.geojson',
     AG('https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/Undersea_Features/FeatureServer/0', geometry=BB_ATL,
        geometryType='esriGeometryEnvelope', inSR='4326', spatialRel='esriSpatialRelIntersects'), 'geojson', 54, 'also layers 1 (lines, 20) and 2 (polygons, 8)'),
    ('D13', 'critical_habitat/dfo_narw_critical_habitat_2024.geojson',
     AG('https://egisp.dfo-mpo.gc.ca/arcgis/rest/services/open_data_donnees_ouvertes/dfo_sara_critical_habitat/MapServer/0',
        where="COMMON_E LIKE '%Right Whale%'"), 'geojson', 2, ''),
    ('D15a', 'reference/ne_10m_land/ne_10m_land.shp', 'https://naciscdn.org/naturalearth/10m/physical/ne_10m_land.zip', 'zipdir', None, ''),
    ('D15b', 'reference/ne_10m_admin_1_states_provinces_lines/ne_10m_admin_1_states_provinces_lines.shp',
     'https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_1_states_provinces_lines.zip', 'zipdir', None, ''),
    ('D15c', 'reference/ne_10m_admin_0_boundary_lines_land/ne_10m_admin_0_boundary_lines_land.shp',
     'https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_0_boundary_lines_land.zip', 'zipdir', None, ''),
    ('D15d', 'reference/ne_10m_populated_places_simple/ne_10m_populated_places_simple.shp',
     'https://naciscdn.org/naturalearth/10m/cultural/ne_10m_populated_places_simple.zip', 'zipdir', None, ''),
    ('D15e', 'reference/ne_10m_admin_1_states_provinces/ne_10m_admin_1_states_provinces.shp',
     'https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_1_states_provinces.zip', 'zipdir', None, 'state/province polygons, for map labels'),
    ('D15f', F('eez'), 'EEZ', 'eez', 2,
     'Marine Regions EEZ polygons (WFS MarineRegions:eez, mrgid 8456 U.S. contiguous and 8493 Canada), clipped to 84-40 W, 20-62 N; '
     'coverage domain for the region-wide fixed gear (s05a); CC-BY 4.0'),
    ('D16', 'reference/cb_2024_us_state_500k/cb_2024_us_state_500k.shp', 'https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_state_500k.zip', 'zipdir', None, ''),
    ('D17', 'reference/us_eez_maritime_boundaries.geojson',
     AG('https://maritimeboundaries.noaa.gov/arcgis/rest/services/MaritimeBoundaries/US_Maritime_Limits_Boundaries/MapServer/3', geometry=BB_ATL,
        geometryType='esriGeometryEnvelope', inSR='4326', spatialRel='esriSpatialRelIntersects'), 'geojson', 13, ''),
    ('D18', 'dfo_reports/CSAS_ResDoc_2025_059_NARW_important_habitat.pdf', 'MANUAL', 'manual', None,
     'Ratelle et al. 2025, DFO CSAS Res. Doc. 2025/059 (publications.gc.ca); Fig. 33 image extracted with `pdfimages -png` (p. 58)'),
    ('D14', f'dfo_ais/TIF_for_Download_Albers_{DFO_AIS_YEAR}.zip',
     'https://api-proxy.edh-cde.dfo-mpo.gc.ca/catalogue/records/eac8e835-e7c8-450d-96b0-ff42d416c815/attachments/TIF_for_Download_Albers_2025.zip',
     'file', 78_206_196, 'DFO NW Atlantic vessel density 2025 (open.canada.ca); extract to dfo_ais/tif_<year>/ (s07c). Other years: new record id on open.canada.ca'),
    ('D19', F('glorys_era').format(var='bottomT'), 'CMEMS', 'cmems', None,
     'copernicusmarine subset -i cmems_mod_glo_phy_my_0.083deg_P1M-m -x -103 -X -10 -y 15 -Y 72; bottomT and thetao (-z 0 -Z 1); '
     '2003-01..2020-12 and 2021-01..2026-09 (~/venvs/cmems, user login required)'),
    ('D20', 'nefsc_bottom_temp/duPontavice_bottom_temp_2003.nc', 'NEFSC', 'nefsc', None, 'run Data/raw/nefsc_bottom_temp/_download.py <folder> (ERDDAP, one file per year)'),
    ('D21', 'speed_zones/noaa_sma_opr.geojson', AG('https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/Seasonal_Management_Areas/FeatureServer/3'),
     'geojson', 10, ''),
    ('D22', F('gazette'), f'https://gazette.gc.ca/rp-pr/p1/{CA_GAZETTE_DATE[:4]}/{CA_GAZETTE_DATE}/html/notice-avis-eng.html', 'file', None,
     'Interim Order, Gulf of St. Lawrence, 2026 (coordinates typed into s14_speed_zones.py)'),
    ('D26', F('emolt'),
     'https://erddap.emolt.net/erddap/tabledap/eMOLT_RT.csv?tow_id,time,latitude,longitude,depth,temperature&segment_type=3'
     '&time%3E=2018-10-01T00:00:00Z&time%3C2026-10-01T00:00:00Z&latitude%3E=40.0&latitude%3C=45.5&longitude%3E=-72.0&longitude%3C=-65.0&orderByMean(%22tow_id%22)',
     'file', None, ''),
]


EEZ_WFS = ('https://geo.vliz.be/geoserver/MarineRegions/wfs?service=WFS&version=1.0.0&request=GetFeature&typeName=MarineRegions:eez'
           '&outputFormat=application/json&CQL_FILTER=mrgid%20IN%20(8456,8493)')


def responds(url):
    if url in ('MANUAL', 'OBIS', 'CMEMS', 'NEFSC', 'EEZ'):
        probe = {'OBIS': 'https://api.obis.org/v3/occurrence?scientificname=Eubalaena%20glacialis&size=1',
                 'CMEMS': 'https://data.marine.copernicus.eu/product/GLOBAL_MULTIYEAR_PHY_001_030',
                 'NEFSC': 'https://comet.nefsc.noaa.gov/erddap/griddap/duPontavice_bottom_temp.html',
                 'EEZ': EEZ_WFS + '&propertyName=mrgid,geoname'}.get(url)
        if not probe: return 'manual'
        url = probe
    r = subprocess.run(['curl', '-sS', '-g', '-L', '-o', '/dev/null', '-r', '0-1023', '--max-time', '45', '-w', '%{http_code}', url], capture_output=True, text=True)
    return r.stdout.strip() or r.stderr.strip()[:60]


def local_info(rel, kind):
    p = RAW + '/' + rel
    if not os.path.exists(p): return 'missing', None
    if kind in ('geojson', 'eez'):
        try: return 'present', len(json.load(open(p))['features'])
        except Exception: return 'present', None
    if kind == 'obis': return 'present', sum(1 for _ in open(p)) - 1
    if os.path.isdir(p): return 'present', len(os.listdir(p))
    return 'present', os.path.getsize(p)


def fetch(sid, rel, url, kind):
    p = RAW + '/' + rel
    if kind in ('manual', 'cmems', 'nefsc'):
        log(sid, 'not fetched by this script:', [s for s in SRC if s[0] == sid][0][5]); return
    if kind == 'eez':                                  # whole polygons are large (~32 MB); keep the NW Atlantic part
        tmp = p + '.full.geojson'
        curl(EEZ_WFS + '&propertyName=mrgid,geoname,sovereign1,the_geom', out=tmp, timeout=600)
        gdal.VectorTranslate(p, tmp, format='GeoJSON', clipSrc=[-84, 20, -40, 62], layerName='eez', makeValid=True)
        os.replace(tmp, PROJ + '/Data/_to_delete/' + os.path.basename(tmp)) if os.path.isdir(PROJ + '/Data/_to_delete') else None
        log(sid, 'downloaded', rel); return
    if kind == 'geojson':
        j = json.loads(curl(url, timeout=300)); os.makedirs(os.path.dirname(p), exist_ok=True); json.dump(j, open(p, 'w'))
    elif kind == 'obis':
        rows, after = [], None
        fields = 'id,decimalLatitude,decimalLongitude,eventDate,date_year,month,individualCount,dataset_id,datasetName,institutionCode,basisOfRecord,occurrenceStatus,coordinateUncertaintyInMeters,flags'
        while True:
            u = f'https://api.obis.org/v3/occurrence?scientificname=Eubalaena%20glacialis&size=10000&fields={fields}' + (f'&after={after}' if after else '')
            res = json.loads(curl(u, timeout=300)).get('results', [])
            if not res: break
            rows += res; after = res[-1]['id']
        cols = fields.split(',')
        write_csv(p, cols, [[r.get(c, '') for c in cols] for r in rows])
    else:
        curl(url, out=p if kind != 'zipdir' else p + '.zip', timeout=3600)
        if kind == 'zipdir':
            with zipfile.ZipFile(p + '.zip') as z: z.extractall(os.path.dirname(p))
        if kind == 'zip':
            with zipfile.ZipFile(p) as z: z.extractall(os.path.dirname(p))
    log(sid, 'downloaded', rel)


rows = []
for sid, rel, url, kind, rec, note in SRC:
    st, val = local_info(rel, kind)
    if MODE == 'download' and (st == 'missing' or FORCE):
        fetch(sid, rel, url, kind); st, val = local_info(rel, kind)
    ok = '' if rec is None or val is None else ('match' if val == rec else f'differs (recorded {rec})')
    rows.append([sid, rel, st, val, ok, responds(url), note])
    log(sid, rel, st, val, ok)
# GEBCO baskets: extract if the GeoTIFFs are missing
for z in sorted(f for f in os.listdir(RAW + '/gebco') if f.endswith('.zip')):
    with zipfile.ZipFile(RAW + '/gebco/' + z) as zz:
        names = [n for n in zz.namelist() if n.endswith('.tif')]
        target = RAW + '/gebco/' + ('range_n72_s15_w-103_e-10/' if any('n72.0' in n for n in names) else '')
        missing = [n for n in names if not os.path.exists(target + os.path.basename(n))]
        if missing and MODE == 'download': zz.extractall(target); log('extracted', z)
        rows.append(['D08', 'gebco/' + z, 'present', len(names), 'tifs extracted' if not missing else f'{len(missing)} tif(s) not extracted', 'manual', ''])
write_csv(PROJ + '/Data/_verify/download_check.csv', ['id', 'local', 'status', 'size_or_features', 'vs_recorded', 'url_http', 'note'], rows)
log('download check written: Data/_verify/download_check.csv')
