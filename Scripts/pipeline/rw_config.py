"""Data versions used by the pipeline: the ONE place to edit when sources are refreshed.
Read by rw_common.py (so every step sees these names) and by the standalone scripts (s07b).
Plain Python with no imports, so it also works with /usr/bin/python3.
When check_data_updates.py reports a newer release: download it (s01 MODE='download' or by hand), change the value here,
then re-run the affected steps (README "What runs when"). Old outputs keep their own names, so years do not overwrite each other."""

# Duke MGEL right whale density model
DUKE_VERSION = '12.2'

# MarineCadastre AIS: annual transit counts (s03) and monthly tracks (ais_speed_monthly.py)
AIS_YEAR = 2025

# OBIS pull (file name date) and the record count recorded at that pull (s01 check)
OBIS_PULL = '2026-12-04'
OBIS_RECORDS = 24148

# OBIS target-group (other baleen whales) pull date, for the SDM background (s40a)
OBIS_TG_PULL = '2026-12-05b'   # 'b': re-pull with coordinateUncertaintyInMeters (iNaturalist filter); first pull 2026-12-05 kept
INAT_PULL = '2026-12-05'        # iNaturalist research-grade right whale observations (s40b), dashboard layer

# U.S. Seasonal Management Areas (NOAA OPR feature service) download date, and the GEBCO grid release used (s01b compares
# the services against these)
SMA_PULL = '2026-12-04'
GEBCO_YEAR = 2026

# BOEM wind lease outlines pull date
WIND_PULL = '2026-12-04'

# NOAA NMFS Fishing Footprints: landings period
FISHING_YEARS = '2020_2024'
FISHING_SAMPLE = '2026-12-05'   # date of the region-wide identify sampling (s05a); cached in Data/raw/fishing_footprints
EEZ_PULL = '2026-12-05'         # Marine Regions EEZ polygons, U.S. and Canada (WFS MarineRegions:eez), clipped to the NW Atlantic

# DFO / Transport Canada NW Atlantic AIS vessel density (s07a/s07b/s07); MapServer layer ids for Jan..Dec
DFO_AIS_YEAR = 2025
DFO_AIS_LAYERS = list(range(7, 19))
DFO_AIS_SERVICE = ('https://egisp.dfo-mpo.gc.ca/arcgis/rest/services/open_data_donnees_ouvertes/'
                   'nw_atlantic_vessel_density_2025_ais_densite_des_navires_nw_atlantique_2025_sia/MapServer')

# GLORYS12 monthly files: era file (s10) and the extension used by temperature_trend.py
GLORYS_ERA_FILE = '2003_2020'
GLORYS_EXT_END = '2026-09'

# GLORYS extension file (temperature_trend / eMOLT) starts at this year; series end comes from GLORYS_EXT_END
GLORYS_EXT_START = '2021'
# Water-year windows for the trend and recent-change maps (s20); WY_END follows GLORYS_EXT_END (a WY ends in September)
TREND_WY_START = 2004
EARLY_WY = (2004, 2010)
BASE_WY = (2011, 2020)
RECENT_WY_START = 2021
WY_END = int(GLORYS_EXT_END[:4]) if int(GLORYS_EXT_END[5:7]) >= 9 else int(GLORYS_EXT_END[:4]) - 1

# Temperature eras (water years), matched to the Duke eras: label -> ((start year, month), (end year, month))
TEMP_ERAS = {'2003_2010': ((2003, 10), (2010, 9)), '2010_2020': ((2010, 10), (2020, 9))}

# eMOLT bottom-temperature extract (file name range)
EMOLT_RANGE = '2018_2026'

# Canada's Gulf of St. Lawrence Interim Order (reissued every spring; coordinates are typed into speed_zones.py)
CA_ORDER_YEAR = 2026
CA_GAZETTE_DATE = '2026-04-25'


# ---- file names derived from the versions (use these in scripts, not literal names) ----
def F(key):
    return {
        'duke_zip': f'duke_narw/EC_North_Atlantic_right_whale_v{DUKE_VERSION}.zip',
        'duke_raster': 'duke_narw/Rasters/{era}/NARW_v' + DUKE_VERSION + '_{eraf}_{stat}_month{m:02d}.img',
        'ais_raw': f'ais/ais-transit-count-{AIS_YEAR}.tif',
        'ais_5km': f'ais_{AIS_YEAR}_mean_transits_5km.tif',
        'obis': f'obis/obis_eubalaena_glacialis_{OBIS_PULL}.csv',
        'obis_tg': f'obis/obis_targetgroup_baleen_{OBIS_TG_PULL}.csv',
        'inat': f'inaturalist/inat_eubalaena_glacialis_research_{INAT_PULL}.csv',
        'wind': f'wind/boem_wind_lease_outlines_{WIND_PULL}.geojson',
        'fishing': 'cumulative/fishing_{name}_landings_lbs_' + FISHING_YEARS + '.tif',
        'fishing_cache': f'fishing_footprints/identify_{FISHING_YEARS}_sampled_{FISHING_SAMPLE}.csv',
        'eez': f'reference/eez_us_canada_marineregions_{EEZ_PULL}.geojson',
        'dfo_points': f'dfo_ais/dfo_ais_{DFO_AIS_YEAR}_points.csv',
        'dfo_samples': f'dfo_ais/dfo_ais_{DFO_AIS_YEAR}_identify_samples.csv',
        'glorys_era': 'glorys/glorys12_{var}_monthly_' + GLORYS_ERA_FILE + '.nc',
        'glorys_ext': 'glorys/glorys12_{var}_monthly_' + GLORYS_EXT_START + '_' + GLORYS_EXT_END + '.nc',
        'emolt': f'emolt/emolt_rt_bottom_tow_means_{EMOLT_RANGE}.csv',
        'gazette': f'speed_zones/gazette_{CA_GAZETTE_DATE}.html',
    }[key]
