"""One-off conversion of the later analysis scripts into pipeline steps s14-s21 (run on the device, in Scripts/).
Each replacement must match exactly once or more as stated, so nothing changes silently."""
import os
S = os.path.dirname(os.path.abspath(__file__)) if '__file__' in globals() else '.'
HDR = ("PIPE = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline'\n"
       "exec(open(PIPE + '/rw_common.py').read())   # PROJ, RAW, PROC (output), IN (inputs), GPKG (output), GPKG_IN, CETMAP, data versions (rw_config)\n")


def conv(src, dst, title, pairs):
    s = open(src).read()
    for a, b, n in pairs:
        c = s.count(a)
        assert c == n, f'{src}: expected {n} x {a!r}, found {c}'
        s = s.replace(a, b)
    s = f'"""Step {dst[1:3]}. {title}\n(moved from Scripts/{os.path.basename(src)} on 2026-12-05; reads data versions from rw_config.py and honours RW_VERIFY)\n' + s.lstrip('"')
    open('pipeline/' + dst, 'w').write(s)
    print('wrote', dst)


conv('speed_zones.py', 's14_speed_zones.py', 'U.S. SMAs and Canadian Gulf of St. Lawrence zones into rightwhale.gpkg.', [
    ("PROJ = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale'\nGPKG = PROJ + '/Data/processed/rightwhale.gpkg'\nCET = QgsCoordinateReferenceSystem('USER:100000')\n",
     HDR + "CET = CETMAP\n", 1),
    ("GPKG + '|layername=ref_land_ne10m'", "GPKG_IN + '|layername=ref_land_ne10m'", 1),
    ("'speed_zones_ca_tc_2026'", "f'speed_zones_ca_tc_{CA_ORDER_YEAR}'", 1),
    ("PROJ + '/Data/raw/speed_zones/noaa_sma_opr.geojson'", "RAW + '/speed_zones/noaa_sma_opr.geojson'", 1)])

conv('speed_zone_coverage.py', 's15_speed_zone_coverage.py', 'Share of relative strike risk inside active U.S. SMAs, by month.', [
    ("PROJ = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale'\nGPKG = PROJ + '/Data/processed/rightwhale.gpkg'\nR = PROJ + '/Data/processed/risk/'\nOUTD = PROJ + '/Data/processed/speedzones/'; os.makedirs(OUTD, exist_ok=True)\n",
     HDR + "R = IN + '/risk/'\nOUTD = PROC + '/speedzones/'; os.makedirs(OUTD, exist_ok=True)\n", 1),
    ("src = ogr.Open(GPKG)", "src = ogr.Open(GPKG_IN)", 1),
    ("YEAR = 2025  # non-leap reference year for day counts", "YEAR = AIS_YEAR  # traffic year, used for day counts", 1)])

conv('speed_zone_canada.py', 's16_speed_zone_canada.py', 'Gulf of St. Lawrence sightings by Canadian zone class and month.', [
    ("PROJ = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale'\nGPKG = PROJ + '/Data/processed/rightwhale.gpkg'\nOUT = PROJ + '/Data/processed/speedzones/gsl_sightings_by_zone_2015_2026.csv'\n",
     HDR + "os.makedirs(PROC + '/speedzones', exist_ok=True)\nOUT = PROC + '/speedzones/gsl_sightings_by_zone_2015_2026.csv'\n", 1),
    ("QgsVectorLayer(GPKG + '|layername=speed_zones_ca_tc_2026'", "QgsVectorLayer(GPKG_IN + f'|layername=speed_zones_ca_tc_{CA_ORDER_YEAR}'", 1)])

conv('risk_speed_weighted.py', 's18_risk_speed_weighted.py', 'Speed-weighted relative strike risk (needs ais_speed from s17).', [
    ("PROJ = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale'\nR = PROJ + '/Data/processed/risk/'; S = PROJ + '/Data/processed/ais_speed/'; OUTD = PROJ + '/Data/processed/risk_speed/'\nos.makedirs(OUTD, exist_ok=True)\nGPKG = PROJ + '/Data/processed/rightwhale.gpkg'\n",
     HDR + "R = IN + '/risk/'; S = IN + '/ais_speed/'; OUTD = PROC + '/risk_speed/'\nos.makedirs(OUTD, exist_ok=True)\n", 1),
    ("src = ogr.Open(GPKG)", "src = ogr.Open(GPKG_IN)", 1),
    ("calendar.monthrange(2025, m)", "calendar.monthrange(AIS_YEAR, m)", 1),
    ("f'ais_speed_2025_{m:02d}.tif'", "f'ais_speed_{AIS_YEAR}_{m:02d}.tif'", 1)])

conv('uncertainty_ranges.py', 's19_uncertainty_ranges.py', 'Uncertainty bounds for monthly whales and risk (Duke SE and percentiles).', [
    ("PROJ = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale'\nD = PROJ + '/Data/raw/duke_narw/Rasters/2010-2019/NARW_v12.2_2010_2019_{k}_month{m:02d}.img'\nGPKG = PROJ + '/Data/processed/rightwhale.gpkg'\nOUT = PROJ + '/Data/processed/uncertainty/'\n",
     HDR + "D = DUKE.replace('{era}', '2010-2019').replace('{eraf}', '2010_2019').replace('{stat}', '{k}')\nOUT = PROC + '/uncertainty/'\n", 1),
    ("rd(PROJ + '/Data/processed/ais_2025_mean_transits_5km.tif')", "rd(IN + '/' + F('ais_5km'))", 1),
    ("src = ogr.Open(GPKG)", "src = ogr.Open(GPKG_IN)", 1)])

conv('temperature_trend.py', 's20_temperature_trend.py', 'GLORYS water-year means, trend and recent change, regional series.', [
    ("PROJ = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale'\nRAW = PROJ + '/Data/raw/glorys/'; OUT = PROJ + '/Data/processed/temperature/'\nGPKG = PROJ + '/Data/processed/rightwhale.gpkg'\n"
     "FILES = {'bottomT': ('glorys12_bottomT_monthly_2003_2020.nc', 'glorys12_bottomT_monthly_2021_2026-09.nc', 'bottomT'),\n         'sst': ('glorys12_sst_monthly_2003_2020.nc', 'glorys12_sst_monthly_2021_2026-09.nc', 'thetao')}\nWY = np.arange(2004, 2027)\n",
     HDR + "RAW = RAW + '/glorys/'; OUT = PROC + '/temperature/'; os.makedirs(OUT, exist_ok=True)\n"
     "_g = lambda k, v: F(k).format(var=v).split('/')[-1]\n"
     "FILES = {'bottomT': (_g('glorys_era', 'bottomT'), _g('glorys_ext', 'bottomT'), 'bottomT'),\n         'sst': (_g('glorys_era', 'sst'), _g('glorys_ext', 'sst'), 'thetao')}\n"
     "WY = np.arange(TREND_WY_START, WY_END + 1)\nYTAG = f'{WY[0]}_{WY[-1]}'\nRTAG = f'wy{RECENT_WY_START}_{WY[-1]}_vs_wy{BASE_WY[0]}_{BASE_WY[1]}'\n", 1),
    ("PROJ + '/Data/processed/covariates/gebco2026_elev_1km_range_laea.tif'", "IN + '/covariates/gebco2026_elev_1km_range_laea.tif'", 1),
    ("like8 = OUT + 'bottomT_annual_change_range_laea_8km.tif'; like5 = OUT + 'bottomT_annual_change_5km_cetmap.tif'",
     "like8 = IN + '/temperature/bottomT_annual_change_range_laea_8km.tif'; like5 = IN + '/temperature/bottomT_annual_change_5km_cetmap.tif'", 1),
    ("f'{var}_wy_means_2004_2026_native.tif'", "f'{var}_wy_means_{YTAG}_native.tif'", 1),
    ("Y[WY >= 2021]", "Y[WY >= RECENT_WY_START]", 1),
    ("v[WY >= 2021]", "v[WY >= RECENT_WY_START]", 1),
    ("(WY >= 2011) & (WY <= 2020)", "(WY >= BASE_WY[0]) & (WY <= BASE_WY[1])", 2),
    ("(WY >= 2004) & (WY <= 2010)", "(WY >= EARLY_WY[0]) & (WY <= EARLY_WY[1])", 1),
    ("(('trend_2004_2026_C_per_decade', s), ('trend_2004_2026_pvalue', p), ('recent_change_wy2021_2026_vs_wy2011_2020', rec))",
     "((f'trend_{YTAG}_C_per_decade', s), (f'trend_{YTAG}_pvalue', p), (f'recent_change_{RTAG}', rec))", 1),
    ("'mean_wy2004_2010', 'mean_wy2011_2020', 'mean_wy2021_2026'",
     "f'mean_wy{EARLY_WY[0]}_{EARLY_WY[1]}', f'mean_wy{BASE_WY[0]}_{BASE_WY[1]}', f'mean_wy{RECENT_WY_START}_{WY[-1]}'", 1),
    ("QgsCoordinateReferenceSystem('USER:100000')", "CETMAP", 1)])

conv('emolt_check.py', 's21_emolt_check.py', 'GLORYS bottom temperature vs eMOLT bottom sensors.', [
    ("PROJ = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale'\nRAW = PROJ + '/Data/raw/glorys/'; OUT = PROJ + '/Data/processed/temperature/'\nE = PROJ + '/Data/raw/emolt/emolt_rt_bottom_tow_means_2018_2026.csv'\n",
     HDR + "E = RAW + '/' + F('emolt')\nRAW = RAW + '/glorys/'; OUT = PROC + '/temperature/'; os.makedirs(OUT, exist_ok=True)\nCLIM = TEMP_ERAS['2010_2020']   # climatology period ((y, m), (y, m))\n", 1),
    ("for f in ('glorys12_bottomT_monthly_2003_2020.nc', 'glorys12_bottomT_monthly_2021_2026-09.nc'):",
     "for f in (F('glorys_era').format(var='bottomT').split('/')[-1], F('glorys_ext').format(var='bottomT').split('/')[-1]):", 1),
    ("ys = [y for y in range(2010, 2021) if (2010, 10) <= (y, m) <= (2020, 9)]",
     "ys = [y for y in range(CLIM[0][0], CLIM[1][0] + 1) if CLIM[0] <= (y, m) <= CLIM[1]]", 1)])
