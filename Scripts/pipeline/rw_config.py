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

# BOEM wind lease outlines pull date
WIND_PULL = '2026-12-04'

# NOAA NMFS Fishing Footprints: landings period
FISHING_YEARS = '2020_2024'

# DFO / Transport Canada NW Atlantic AIS vessel density (s07a/s07b/s07); MapServer layer ids for Jan..Dec
DFO_AIS_YEAR = 2025
DFO_AIS_LAYERS = list(range(7, 19))
DFO_AIS_SERVICE = ('https://egisp.dfo-mpo.gc.ca/arcgis/rest/services/open_data_donnees_ouvertes/'
                   'nw_atlantic_vessel_density_2025_ais_densite_des_navires_nw_atlantique_2025_sia/MapServer')

# GLORYS12 monthly files: era file (s10) and the extension used by temperature_trend.py
GLORYS_ERA_FILE = '2003_2020'
GLORYS_EXT_END = '2026-09'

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
        'wind': f'wind/boem_wind_lease_outlines_{WIND_PULL}.geojson',
        'fishing': 'cumulative/fishing_{name}_landings_lbs_' + FISHING_YEARS + '.tif',
        'dfo_points': f'dfo_ais/dfo_ais_{DFO_AIS_YEAR}_points.csv',
        'dfo_samples': f'dfo_ais/dfo_ais_{DFO_AIS_YEAR}_identify_samples.csv',
        'glorys_era': 'glorys/glorys12_{var}_monthly_' + GLORYS_ERA_FILE + '.nc',
        'emolt': f'emolt/emolt_rt_bottom_tow_means_{EMOLT_RANGE}.csv',
        'gazette': f'speed_zones/gazette_{CA_GAZETTE_DATE}.html',
    }[key]
