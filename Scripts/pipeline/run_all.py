"""Run the RightWhale pipeline in order. Run inside QGIS (Python console or qgis_mcp), with RightWhaleMap.qgz open.

  exec(open('<...>/Scripts/pipeline/run_all.py').read())     # defines run(); nothing runs on import
  run()                         # every step in order, real mode: writes Data/processed (overwrites!)
  run(verify=True)              # every step in verification mode: writes Data/_verify/processed and compares each
                                # step's outputs with Data/processed; results -> Data/_verify/verification_results.csv
  run(['s04', 's05'], verify=True)    # selected steps only (prefix match)
  run(['s05'], verify=True, params={'SPOT_CELLS': 10})   # step settings
  run(verify=True, quiet=True)  # print only outputs that are not PASS

From Terminal (no open QGIS needed; no time limit), via the launcher that sets up QGIS's Python:
  Scripts/pipeline/rw.sh --verify                      # all steps, verification mode
  Scripts/pipeline/rw.sh --verify --steps s04 s05 --set SPOT_CELLS=10
  Scripts/pipeline/rw.sh --from s06                    # real mode, s06 to the end (overwrites Data/processed!)
The launcher loads RightWhaleMap.qgz read-only (s12/s13 need it) and never saves it.

A QGIS Python call can time out (qgis_mcp: ~3 min), so when driving QGIS remotely call run() one step at a time.

Order and what each step needs:
  s00_setup                 custom CRSs, project CRS                         (no outputs)
  s01_download_sources      check/download raw data (MODE='check' default)   -> Data/_verify/download_check.csv
  s02_action_area_density   Duke v12.2 rasters, action area                  -> density_month*, action_area*
  s03_ais_risk              AIS 2025 transit counts                          -> ais_2025_mean_transits_5km, risk/*
  s04_boston_tss            chart 13267 scan, 33 CFR 167.77                  -> boston_tss_* layers, exposure table
  s05_fishing_cumulative    fishing footprints (live service), BOEM wind     -> stressors, cumulative index
  s06_bathymetry            GEBCO 2026 GeoTIFFs                              -> covariates/*, contours
  s07a_dfo_ais_points       critical habitat, Duke grid                      -> Data/raw/dfo_ais/..._points.csv
  s07b_dfo_ais_sample       DFO AIS 2025 MapServer (slow, resumable; run in background with /usr/bin/python3)
  s07_critical_habitat      NOAA + DFO critical habitat, OBIS, DFO AIS       -> critical habitat tables and layers
  s08_reference_layers      Natural Earth, Census, EEZ, place labels         -> reference layers
  s09_dfo_2025_habitat      CSAS 2025/059 fig. 33                            -> dfo_2025_* layers
  s10_temperature_eras      GLORYS12 monthly, NEFSC bottom temperature       -> temperature/*
  s11_density_change        Duke era rasters                                 -> density change rasters
  s12_export_styles         open project                                     -> RightWhaleMap/styles/
  s13_build_project         styles/manifest                                  -> RightWhaleMap_rebuilt.qgz (+ checks)
Then the analysis and figure scripts in Scripts/ (they always write to Data/processed and Documents/; see README "Run order"):
  speed_zones, speed_zone_coverage, speed_zone_canada, ais_speed_monthly (background), risk_speed_weighted,
  uncertainty_ranges, temperature_trend, emolt_check, style_sightings, fig1..fig5 (+ export), make_iso_metadata,
  check_data_updates."""
import os, time, traceback

PIPE = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/RightWhale/Scripts/pipeline'
STEPS = ['s00_setup', 's01_download_sources', 's01b_check_data_updates', 's01c_noaa_services', 's02_action_area_density', 's03_ais_risk',
         's04_boston_tss', 's05a_fishing_regionwide', 's05_fishing_cumulative', 's05c_stressors_rangewide', 's06_bathymetry', 's07a_dfo_ais_points', 's07c_dfo_ais_raster', 's07_critical_habitat',
         's08_reference_layers', 's09_dfo_2025_habitat', 's10_temperature_eras', 's11_density_change',
         's14_speed_zones', 's15_speed_zone_coverage', 's16_speed_zone_canada', 's18_risk_speed_weighted', 's18b_risk_monthly_traffic',
         's19_uncertainty_ranges', 's20_temperature_trend', 's21_emolt_check', 's40a_obis_targetgroup', 's40b_inat_sightings', 's40_sdm', 's22_export_figures', 's23_iso_metadata',
         's12_export_styles', 's13_build_project', 's30_load_postgis', 's31_cogs', 's32_db_views', 's33_project_postgis', 's34_dashboard_db', 's35_area_catalog']
# s07b (DFO AIS sampler) and s17 (AIS track speeds) are long downloads run separately in the background; see their docstrings.
NO_COMPARE = {'s35_area_catalog', 's40a_obis_targetgroup', 's40b_inat_sightings', 's34_dashboard_db', 's33_project_postgis', 's32_db_views', 's30_load_postgis', 's31_cogs', 's01c_noaa_services', 's01b_check_data_updates', 's22_export_figures', 's23_iso_metadata', 's00_setup', 's01_download_sources', 's07a_dfo_ais_points', 's12_export_styles', 's13_build_project'}   # checked by other means


def _inventory(ver_dir, gpkg):
    """Files (.tif/.csv) under the verify folder with their mtimes, plus layer names in the verify GeoPackage."""
    files = {}
    for root, _, fs in os.walk(ver_dir):
        for f in fs:
            if f.endswith(('.tif', '.csv')):
                p = os.path.join(root, f); files[os.path.relpath(p, ver_dir)] = os.path.getmtime(p)
    layers = {}
    if os.path.exists(gpkg):
        from osgeo import ogr
        ds = ogr.Open(gpkg)
        for i in range(ds.GetLayerCount()):
            n = ds.GetLayer(i).GetName(); layers[n] = None
        ds = None
        # GeoPackage keeps a last_change per table
        import sqlite3
        con = sqlite3.connect(gpkg)
        for n, t in con.execute('select table_name, last_change from gpkg_contents'): layers[n] = t
        con.close()
    return files, layers


def run(steps=None, verify=False, results=None, params=None, quiet=False):
    """params: extra settings passed to every selected step, e.g. {'SPOT_CELLS': 10} for s05, {'MODE': 'download'} for s01."""
    if verify: os.environ['RW_VERIFY'] = '1'
    else: os.environ.pop('RW_VERIFY', None)
    sel = [s for s in STEPS if steps is None or any(s.startswith(p) for p in steps)]
    # s30 reloads tables with DROP ... CASCADE, which removes the views and label tables that s32/s34 build: always rebuild them after s30,
    # and recompute the area catalog (s35), whose numbers come from the reloaded grid
    if 's30_load_postgis' in sel and not verify:
        sel += [d for d in ('s32_db_views', 's34_dashboard_db', 's35_area_catalog') if d not in sel]
        sel = [s for s in STEPS if s in sel]
    PROJ = os.path.dirname(os.path.dirname(PIPE))
    VER = PROJ + '/Data/_verify/processed'; VGPKG = VER + '/rightwhale.gpkg'
    summary = []
    for s in sel:
        ns = {'__name__': '__rw_step__', 'PIPE': PIPE}
        if params: ns.update(params)
        before = _inventory(VER, VGPKG) if verify else None
        t0 = time.time()
        try:
            exec(open(f'{PIPE}/{s}.py').read(), ns)
            status = 'ran'
        except Exception as e:
            status = f'ERROR {type(e).__name__}: {e}'; traceback.print_exc()
        dt = time.time() - t0
        line = [s, status, round(dt, 1)]
        if verify and status == 'ran' and s not in NO_COMPARE:
            after = _inventory(VER, VGPKG)
            new_files = sorted(k for k, m in after[0].items() if before[0].get(k) != m)
            new_layers = sorted(k for k, m in after[1].items() if before[1].get(k) != m)
            vo = {'__name__': '__rw_verify__'}
            exec(open(f'{PIPE}/verify_outputs.py').read(), vo)
            if results: vo['RES'] = results
            vo['QUIET'] = quiet
            out = vo['compare'](new_files + ['gpkg:' + n for n in new_layers], step=s[:3])
            from collections import Counter
            line.append(dict(Counter(r[3] for r in out)))
        summary.append(line); print('==', *line)
    return summary


# ---------------- command line (headless QGIS) ----------------
if __name__ == '__main__':
    import argparse, json as _json
    ap = argparse.ArgumentParser(description='Run the RightWhale pipeline headless.')
    ap.add_argument('--verify', action='store_true', help='write to Data/_verify and compare with Data/processed')
    ap.add_argument('--steps', nargs='*', help='step prefixes, e.g. s02 s05 (default: all)')
    ap.add_argument('--from', dest='start', help='run from this step to the end')
    ap.add_argument('--set', nargs='*', default=[], help='step settings KEY=VALUE (value parsed as JSON if possible)')
    ap.add_argument('--loud', action='store_true', help='print PASS results too')
    a = ap.parse_args()
    from qgis.core import QgsApplication, QgsProject
    QgsApplication.setPrefixPath(os.environ.get('QGIS_PREFIX_PATH', '/Applications/QGIS-final-4_4_0.app'), True)
    qgs = QgsApplication([], False); qgs.initQgis()
    PROJ_DIR = os.path.dirname(os.path.dirname(PIPE))
    QgsProject.instance().read(PROJ_DIR + '/RightWhaleMap/RightWhaleMap.qgz')   # read-only use; never written
    params = {}
    for kv in a.set:
        k, v = kv.split('=', 1)
        try: params[k] = _json.loads(v)
        except ValueError: params[k] = v
    steps = a.steps
    if a.start:
        i0 = next(i for i, s in enumerate(STEPS) if s.startswith(a.start))
        steps = STEPS[i0:]
    t0 = time.time()
    summary = run(steps, verify=a.verify, params=params or None, quiet=not a.loud)
    print(f'== done in {time.time() - t0:.0f} s')
    for line in summary: print('  ', *line)
    qgs.exitQgis()
