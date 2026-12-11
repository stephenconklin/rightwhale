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

Order (STEPS below; `rw.sh` without --verify OVERWRITES Data/processed and RELOADS the PostGIS database):
  setup, sources       s00 CRSs; s01 check/download raw data (MODE='check'); s01b update check; s01c NOAA OPR services
  whales, traffic      s02 action area + Duke density; s03 AIS 5 km + relative risk; s04 Boston TSS before/after 2007
  gear, cumulative     s05a region-wide gear (cached identify); s05 action-area stressors/index
  habitat, reference   s06 GEBCO covariates; s05c range-wide stressors/index (after s06: it masks land with s06's depth); s07a DFO points; s07c DFO rasters; s07 critical habitat; s08 reference layers;
                       s09 DFO 2025 habitat; s10 temperature eras; s11 density change
  zones, speed, risk   s14 speed zones; s15 SMA coverage; s16 Canadian zones; s18 speed-weighted risk; s18b monthly traffic;
                       s19 uncertainty
  temperature          s20 water-year trend/change; s21 eMOLT check
  SDM                  s40a target-group pull; s40b iNaturalist pull; s40c OBIS dataset licenses (writes infra/api/obis_datasets.csv); s40 model
  outputs, project     s22 figure export; s23 ISO metadata; s12 style export; s13 project rebuild check
  database, dashboard  s30 PostGIS load; s31 COGs; s31b Web Mercator display copies of the COGs the map draws (Data/cogs/_display); s32 views; s33 PostGIS project; s34 dashboard SQL + grants; s35 area catalog;
                       s38 GeoParquet bulk tables (Data/public/parquet; runs before s36, which lists them);
                       s36 STAC catalog of the COGs and the GeoParquet files (Data/public/stac); s37 PMTiles of the static overlays (Data/public/pmtiles)
                       (s32, s34, s35 are added whenever s30 runs; s31b whenever s30 or s31 runs; s38 whenever s35 runs; s36 whenever s30, s31 or s38 runs; s37 whenever s34 runs)
Not in STEPS (standalone background downloads): s07b (DFO points, superseded by s07c), s17 (AIS track speeds, ~1 h).
A step that raises stops the run unless keep_going=True (--keep-going); summary_failed() / the exit code report a raised step
or a recorded FAIL. Figure authoring scripts (Scripts/fig1..fig5, rw_layout, style_sightings) are outside the pipeline."""
import os, io, time, traceback, csv

# the pipeline folder: next to this file when run as a script (rw.sh); RW_PIPE or the Mac default when exec'd in QGIS (PIPE-14)
PIPE = (os.path.dirname(os.path.abspath(__file__)) if '__file__' in globals() else
        os.environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline'))
STEPS = ['s00_setup', 's01_download_sources', 's01b_check_data_updates', 's01c_noaa_services', 's02_action_area_density', 's03_ais_risk',
         's04_boston_tss', 's05a_fishing_regionwide', 's05_fishing_cumulative', 's06_bathymetry', 's05c_stressors_rangewide', 's07a_dfo_ais_points', 's07c_dfo_ais_raster', 's07_critical_habitat',
         's08_reference_layers', 's09_dfo_2025_habitat', 's10_temperature_eras', 's11_density_change',
         's14_speed_zones', 's15_speed_zone_coverage', 's16_speed_zone_canada', 's18_risk_speed_weighted', 's18b_risk_monthly_traffic',
         's19_uncertainty_ranges', 's20_temperature_trend', 's21_emolt_check', 's40a_obis_targetgroup', 's40b_inat_sightings', 's40c_obis_licenses', 's40_sdm', 's22_export_figures', 's23_iso_metadata',
         's12_export_styles', 's13_build_project', 's30_load_postgis', 's31_cogs', 's31b_display_cogs', 's32_db_views', 's33_project_postgis', 's34_dashboard_db', 's35_area_catalog', 's38_geoparquet', 's36_stac', 's37_pmtiles']
# s07b (DFO AIS sampler) and s17 (AIS track speeds) are long downloads run separately in the background; see their docstrings.
NO_COMPARE = {'s31b_display_cogs', 's35_area_catalog', 's38_geoparquet', 's36_stac', 's37_pmtiles', 's40c_obis_licenses', 's40a_obis_targetgroup', 's40b_inat_sightings', 's34_dashboard_db', 's33_project_postgis', 's32_db_views', 's30_load_postgis', 's31_cogs', 's01c_noaa_services', 's01b_check_data_updates', 's22_export_figures', 's23_iso_metadata', 's00_setup', 's01_download_sources', 's07a_dfo_ais_points', 's12_export_styles', 's13_build_project'}   # checked by other means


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


def run(steps=None, verify=False, results=None, params=None, quiet=False, keep_going=False):
    """params: extra settings passed to every selected step, e.g. {'SPOT_CELLS': 10} for s05, {'MODE': 'download'} for s01.
    A step that raises stops the run (later steps would build on missing or stale outputs), unless keep_going=True (PIPE-01).
    Returns the summary; summary_failed(summary) says whether any step raised or recorded a FAIL."""
    if verify: os.environ['RW_VERIFY'] = '1'
    else: os.environ.pop('RW_VERIFY', None)
    sel = [s for s in STEPS if steps is None or any(s.startswith(p) for p in steps)]
    # s30 reloads tables with DROP ... CASCADE, which removes the views and label tables that s32/s34 build: always rebuild them after s30,
    # and recompute the area catalog (s35), whose numbers come from the reloaded grid
    if 's30_load_postgis' in sel and not verify:
        sel += [d for d in ('s32_db_views', 's34_dashboard_db', 's35_area_catalog') if d not in sel]
    # the GeoParquet files (s38) hold the grid values (s30) and the area catalog (s35, which runs after every s30): rebuild after s35
    if 's35_area_catalog' in sel and not verify and 's38_geoparquet' not in sel:
        sel.append('s38_geoparquet')
    # the STAC catalog (s36) describes the COGs (s31) of the current vintage (s30) and the GeoParquet files (s38, its `tables`
    # collection): rebuild it after any of them, or it goes stale. s38 runs before s36 (STEPS order), so s36 stays the one writer
    if ('s30_load_postgis' in sel or 's31_cogs' in sel or 's38_geoparquet' in sel) and not verify and 's36_stac' not in sel:
        sel.append('s36_stac')
    # the map's Web Mercator display copies (s31b) are made from the COGs (s31) of the current vintage (s30, which can change it):
    # rebuild after either, or the map draws stale copies (s31b rebuilds only copies older than their COG)
    if ('s30_load_postgis' in sel or 's31_cogs' in sel) and not verify and 's31b_display_cogs' not in sel:
        sel.append('s31b_display_cogs')
    # the PMTiles of the static overlays (s37) are built from the tiles views (s34, which runs after every s30): rebuild after s34
    if 's34_dashboard_db' in sel and not verify and 's37_pmtiles' not in sel:
        sel.append('s37_pmtiles')
    sel = [s for s in STEPS if s in sel]
    PROJ = os.path.dirname(os.path.dirname(PIPE))
    VER = PROJ + '/Data/_verify/processed'; VGPKG = VER + '/rightwhale.gpkg'
    summary = []
    CSVF = PROJ + '/Data/_verify/verification_results.csv'
    for s in sel:
        csv_at = os.path.getsize(CSVF) if os.path.exists(CSVF) else 0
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
        csv_mid = os.path.getsize(CSVF) if os.path.exists(CSVF) else 0     # the step's own check rows end here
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
        # checks the step itself recorded (rows appended to verification_results.csv during the step)
        if csv_mid > csv_at:
            with open(CSVF, newline='') as fh:
                fh.seek(csv_at); recorded = [r[3] for r in csv.reader(io.StringIO(fh.read(csv_mid - csv_at))) if len(r) > 3]
            from collections import Counter
            line.append({'recorded': dict(Counter(recorded))})
        summary.append(line); print('==', *line)
        if status != 'ran' and not keep_going:
            print(f'== stopped after {s}: it raised an error (later steps not run; use keep_going=True / --keep-going to continue)')
            break
    return summary


def summary_failed(summary):
    """True if any step raised, or any check (compared or recorded by the step) is FAIL."""
    for line in summary:
        if line[1] != 'ran': return True
        for d in line[3:]:
            cnt = d.get('recorded', d) if isinstance(d, dict) else {}
            if cnt.get('FAIL'): return True
    return False


# ---------------- command line (headless QGIS) ----------------
if __name__ == '__main__':
    import argparse, json as _json
    ap = argparse.ArgumentParser(description='Run the RightWhale pipeline headless.')
    ap.add_argument('--verify', action='store_true', help='write to Data/_verify and compare with Data/processed')
    ap.add_argument('--steps', nargs='*', help='step prefixes, e.g. s02 s05 (default: all)')
    ap.add_argument('--from', dest='start', help='run from this step to the end')
    ap.add_argument('--set', nargs='*', default=[], help='step settings KEY=VALUE (value parsed as JSON if possible)')
    ap.add_argument('--loud', action='store_true', help='print PASS results too')
    ap.add_argument('--keep-going', action='store_true', help='run the remaining steps after a step raises')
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
    summary = run(steps, verify=a.verify, params=params or None, quiet=not a.loud, keep_going=a.keep_going)
    print(f'== done in {time.time() - t0:.0f} s')
    for line in summary: print('  ', *line)
    failed = summary_failed(summary)
    print('== result:', 'FAILED (a step raised or a check is FAIL)' if failed else 'ok')
    qgs.exitQgis()
    raise SystemExit(1 if failed else 0)   # non-zero exit for schedulers and scripts (PIPE-01)
