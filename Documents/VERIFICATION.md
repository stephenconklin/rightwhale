# Verification of the scripted pipeline

Every step of the first pass was first run interactively in QGIS. Those steps are now scripts in `Scripts/pipeline/` (s00–s13). Each script was run in **verification mode**: it writes to `Data/_verify/processed/` and leaves `Data/processed/` untouched. Each output was then compared with the first-pass file. This page records the result of the clean, complete run on 2026-12-04 (20:48–21:00).

- Raw results, one row per output: `Data/_verify/verification_results.csv`
- Source check: `Data/_verify/download_check.csv`
- Layout renders: `Data/_verify/layout_render/`
- Development runs (superseded): `Data/_verify/dev_runs/`

## How to repeat it
In the QGIS Python console, with `RightWhaleMap.qgz` open:
```python
exec(open('/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline/run_all.py').read())
run(verify=True)                                    # all steps; or run(['s04'], verify=True) for one
run(['s05'], verify=True, params={'SPOT_CELLS': 10})  # s05 queries a live service; keep the spot check small
```
For each step, `run_all.py` lists the files that already exist in the output folder, runs the script, and then compares only the outputs the step wrote. It uses `verify_outputs.compare()` for this:

| Output type | What is compared |
|---|---|
| Rasters | Grid, NoData mask, maximum \|difference\|, number of cells beyond the tolerance, and band sums |
| CSV tables | Rows, numeric columns (relative difference) and text columns |
| GeoPackage layers | Feature count, total area or length, and symmetric difference (polygons) or Hausdorff distance (lines) |

Statuses:
- **PASS**: identical within the tolerance (1e-4, relative to the layer's range).
- **CLOSE**: a few cells or a fraction of a percent differ; explained below.
- **DIFF**: a real difference, explained below.
- **NEW**: an output the first pass did not save.

## Summary (159 outputs)

| Step | Script | PASS | CLOSE | DIFF | NEW | Notes |
|---|---|---|---|---|---|---|
| s00 | setup (CRSs) | – | – | – | – | Checks that the CetMap_NA PROJ string matches the Duke raster |
| s01 | download_sources (check mode) | 23 sources present | | | | All endpoints answer (HTTP 200/206); all recorded feature counts match. Four sources are manual (GEBCO baskets, chart 13267, CSAS PDF; GLORYS needs a Copernicus login) |
| s02 | action area, monthly whales | 2 | | | | Exact |
| s03 | AIS 5 km, risk | 6 | 9 | | | 7 AIS cells differ by ≤ 0.97 transits (rounding at cell edges); monthly risk differs in 1–6 cells by ≤ 0.011; all sums identical |
| s04 | Boston TSS | | 2 | 2 | 1 | See below |
| s05 | fishing, stressors, cumulative index | 21 | | | | Exact. Live service spot check: 30 cells (10 per gear), 0 differ |
| s06 | bathymetry, covariates, contours | 9 | | 4 | | See below. All analysis inputs (5 km covariates, 500 m grids, contours) are exact |
| s07a | DFO AIS sample points | – | | | | 5,265 points, as in the first pass |
| s07 | critical habitat tables and layer | 2 | | 1 | | See below |
| s08 | reference layers | 7 | | | | Exact |
| s09 | DFO 2025 habitat (digitized) | 1 | | | | Color masks: 0 pixels differ |
| s10 | temperature eras | 62 | | 2 | 1 | All 62 grids are exact, including the p-value grids. Regional tables: see below |
| s11 | density change | 11 | | | | Exact |
| s12 | export styles | – | | | | 128 QML, 5 layout templates, 1 map theme |
| s13 | rebuild project | 13 | 3 | | | See below |
| **Total** | | **134** | **14** | **9** | **2** | |

## Headless run from Terminal (2026-12-04, 21:50–21:55)
After the data versions moved into `rw_config.py`, the whole pipeline was run with `Scripts/pipeline/rw.sh --verify --set SPOT_CELLS=10`: QGIS's bundled Python, no QGIS window, 261 s.
- **Steps s02–s11:** every result is identical to the run above (same PASS/CLOSE/DIFF/NEW counts and values).
- **Project rebuild (s13):** all checks pass, and all five layouts render pixel-identical. Both projects are read from file, so the leftovers from the live session (scale-bar box width, raster cell edges) are gone.
- **Fix made for headless runs:** custom map projections fall back to their stored definitions when the QGIS profile's user CRS database is not available.

Log: `Data/_verify/headless_full_run.log`

## Promotion (2026-12-05)
- **Snapshot:** the first-pass outputs were copied to `Data/_verify/firstpass_snapshot/` (962 MB) so they can be restored.
- **Promotion run:** `rw.sh` in real mode rewrote `Data/processed` from the scripts (157 s, exit 0).
- **Re-check:** `rw.sh --verify` against the promoted outputs gave **PASS on every output** (s02–s11 and the s13 project checks), so the pipeline gives identical results run to run. Logs: `promotion_run.log`, `post_promotion_verify.log`.
- **Later scripts (s14–s23):** moved into the pipeline, checked in verification mode against their earlier outputs, then promoted (`new_steps_verify.log`, `promotion_s14_s23.log`).
  - s14, s16, s19 and s21 PASS.
  - s15 and s18 are CLOSE: 1–2 cells, from the promoted risk inputs.
  - s20's regional tables are DIFF: the depth mask comes from the promoted 1 km bathymetry. Regional means move by ≤ 0.14 °C (Cape Cod Bay early era; most ≤ 0.02). The Fig 2 values still round to 9.6 and 7.3 °C.
  - s22 figures are CLOSE (0.1–0.8% of pixels).
- **Fig 4 text:** "14.4 vs 9.7" became "14.3 vs 9.7" (2010–19 whales in the pre-2007 corridor). The percentages (20%, 33%, March 41%, April 44%) are unchanged. Figures were re-exported; project rebuild check (s13) all PASS. Log: `figures_styles_rebuild.log`.

## Explained differences

**s04 Boston TSS (CLOSE ×2, DIFF ×2, NEW ×1).** The script measures chart graticule lines at sub-pixel precision, while the first pass used integer pixels.
- The affine fit improves from RMS 2.83 m to 2.65 m, so the georeferenced chart moves by up to 9.1 Mercator units (about 6.7 m on the ground). That shift is the georeference DIFF.
- The new GCP list is saved as `chart_13267_2004_gcps_subpixel.csv` (NEW).
- The pre-2007 centerline moves by up to 56 m (Hausdorff) and corridor area changes by 0.5%.
- In the exposure table, the annual reduction is 20.3% / 32.6% (2003–09 / 2010–19), against 20.4% / 32.8% in the first pass. The largest monthly change is February 2010–19, at 5.9% vs 6.1%.
- None of these changes alters a conclusion.

**s06 display basemaps (DIFF ×4).** These are the seamless 500 m regional elevation and hillshade (`_ext2`) and the 1 km range-wide elevation and hillshade.
- The first pass warped them with GDAL's default approximate transformer. The script uses an exact transformer (`errorThreshold=0`) so that reruns are reproducible.
- Elevation differs by 0.3–0.4 m on average, 3–5 m at the 99th percentile, and > 10 m in 0.03–0.17% of cells.
- Hillshade differs by about 0.1 gray level on average.
- These layers are drawn only as basemaps. No analysis uses them.

**s07 sightings by era (DIFF ×1).** Roseway Basin has 44 records for 1990–2009, against 45 in the first pass. All other units and the totals match. The script's de-duplication rule (rounded lon/lat to 3 decimals plus the full event date) and its intersect test differ from the first pass for one record on the polygon edge. The monthly whales and traffic table passes. Its DFO traffic columns still reuse the first-pass values because the DFO AIS service did not respond to the re-sample (see "Pending").

**s10 regional temperature tables (DIFF ×2).** All grids are exact. The first pass did not record the lon/lat boxes used for the regional summary tables, so the script uses the boxes in `temperature_regions` plus two added boxes (Gulf of Maine all depths; Labrador/Newfoundland shelf < 500 m).
- Most regional changes agree within 0.05 °C.
- Southern New England (wind areas) uses a smaller box: 175 cells, against 325 in the first pass.
  - Bottom change: 0.97 °C (first pass 1.06).
  - SST change: 0.65 °C (first pass 0.82).
  - SST winter change: 0.46 °C (first pass 0.72).
- Share of cells with significant warming (p < 0.05):

  | Region | Script | First pass |
  |---|---|---|
  | Gulf of Maine | 97% | 97% |
  | Roseway | 100% | 100% |
  | Southern Gulf of St. Lawrence | 25% | 26% |
  | Labrador/Newfoundland shelf, bottom | 23% | 34% |
  | Southern New England SST | 63% | 80% |

- Cross-check (`nefsc_vs_glorys_era_change.csv`, NEW): the NOAA NEFSC bottom temperature product and GLORYS agree on era change in the same cells:

  | Region | NEFSC (°C) | GLORYS (°C) |
  |---|---|---|
  | Gulf of Maine | 1.50 | 1.51 |
  | Cape Cod Bay | 1.13 | 1.13 |
  | Southern New England | 1.01 | 1.01 |
  | Great South Channel | 1.28 | 1.28 |

**s13 project rebuild (CLOSE ×3).** The script rebuilds the project from `RightWhaleMap/styles/manifest.json`, the QML styles and the layout templates into a separate file. It then compares that file with the open project:
- Layer count, validity, tree order, groups, visibility, feature counts, renderers, labeling, map themes and layout item types are all identical.
- Each layout was rendered at 60 dpi from both projects. The renders are pixel-identical to the saved `RightWhaleMap.qgz` read from disk (maximum difference 0).
- Against the live QGIS session, 0.01–0.9% of pixels differ, for two reasons. Raster cell edges land one pixel apart (Fig 4). The scale-bar background box in the live session is 5 mm wider than it needs to be, because its width was never recalculated after the label changed (Figs 1, 2). Reloading the saved project does the same in both cases.

## Problems found and fixed during verification
- **Legend labels were lost on save.** `rw_layout.add_legend` renamed legend entries with `node.setName()`, which QGIS 4.4 does not save, so on reload the legend showed the layer names again. It now also sets the `legend/title-label` custom property, and the four affected entries in the open project were fixed and saved.
- **Loading layout templates in QGIS 4.4 converts HTML-mode labels into empty HTML frames** and loses map style overrides. `s13` therefore places the template XML directly into the project file and keeps the original layer IDs.
- **The project file was out of date** compared with the open session (unsaved layout edits). It was saved before the final run.
- **METHODS corrections**: contours have no length filter (the log said pieces < 15 km were dropped). The DFO figure check offsets were also corrected; see METHODS.md section 3a.

## Later scripts (now pipeline steps)
The scripts written as scripts from the start moved into the pipeline on 2026-12-05 (s14–s23, s01b) and have a verification mode: speed zones (s14), speed-zone coverage (s15), Canadian zones (s16), AIS speed (s17, standalone), speed-weighted risk (s18), uncertainty ranges (s19), temperature trend (s20), eMOLT check (s21), figure export (s22), metadata (s23), data-update check (s01b; RW_VERIFY honoured since 2026-12-06). Only the figure authoring tools (`fig1`–`fig5`, `rw_layout.py`, `style_sightings.py`) stay outside the pipeline. README.md gives the run order.

## Full verification run, 2026-12-06 08:58 (before the code-review fixes; numbers as of that run)
`Scripts/pipeline/rw.sh --verify` (every step, 605 s; log `Data/_verify/full_verify_2026-12-06.log`):
- **File comparisons s02–s40:** 277 PASS, 0 DIFF, 0 FAIL.
- **s05a fixed gear:** rebuilt from the cache identical to Data/processed; live spot check of 40 cells (half without a gear pixel) against the NOAA service: 0 differ. s05's own spot check: 0 differ.
- **s30 database:** 381 PASS (317 grid layers, 97 variables; database 1.95 GB).
- **s31 COGs:** 278 up to date.
- **s32 views:** 1 CLOSE (risk in the action area, 0.51%: exact polygon fractions vs the pipeline's 10 × 10 supersampling; known).
- **s33 PostGIS project:** 24 PASS, 1 CLOSE (Fig 2 render, 0.17% of pixels; known).
- **s22 figures:** all five exported and compared. The "ERROR 6: PNG driver does not support update access" lines are GDAL notices from QGIS writing PNG metadata; the exports succeed.
- **s01 sources:** all present and responding, including D15f (Marine Regions EEZ), added to the check the same day. **s01b updates:** all automated sources current.
- **Area analysis** (separate, `Scripts/tests/run_area_checks.sh`, 2026-12-06 morning): engine 33/33, API 11/11 (later the same day: 35 + 3 notes and 15/15, see below).

## Full verification run after the code-review fixes (2026-12-06, afternoon)
After all review batches (Documents/CODE_REVIEW_FINDINGS.md), the real pipeline (`rw.sh`) was run and then `rw.sh --verify` (log `Data/_verify/review/final_verify2.log`, 480 s of steps):
- **Result ok:** 1,136 PASS, 2 CLOSE, 1 DIFF (the styles manifest, fixed afterwards as PIPE-31, below), 0 FAIL. The two CLOSEs are the known ones: risk in the action area (s32, 0.51%: exact polygon fractions vs 10 × 10 supersampling) and the Fig 2 render (s33, 0.17% of pixels).
- **Verify writes nothing real:** database tuple-change counter, catalog row counts and tracked file times identical before and after the run (`fp.sh`).
- **s30** 428 PASS (363 layers, 99 variables); **s31** 324 COGs checked; **s32** 4 PASS + 1 CLOSE; **s33** 24 PASS + 1 CLOSE; **s34** 10 PASS; **s35** 98 areas.
- **Two problems found by this run and fixed (PIPE-30, PIPE-31):** s05c ran before s06 although it uses s06's depth raster as its land mask, so the first real run after the s06 change built the range-wide cumulative index from the old mask (11 CLOSE, 9 cells); s05c now runs after s06 and the real run was repeated (s05c then 17 PASS). The styles manifest listed map-theme layers in no fixed order (s13 DIFF); they are now sorted, and s22 → s12 → s13 gives 17 PASS.
- **Area analysis** (`Scripts/tests/run_area_checks.sh`): engine 38 checks, 0 failed (35 PASS + 3 notes); API 15 of 15.
- **Dashboard in a browser** (http://127.0.0.1:8080): the map and grid layers load; Cape Cod Bay SMA gives its area results (rank 3 of 85); `/report?area=sma:cape-cod-bay` renders with 9 charts and no console errors; `/api/area/bundle?id=sma:cape-cod-bay` returns a 16 KB zip. The only failed requests are TiTiler tiles north of the grid (z5–6 tiles at 49–52° N), which answer 404 "tile not available" as intended.

## Pending
- **DFO AIS point sampling (s07b)** is no longer needed: Canadian traffic now comes from DFO's monthly GeoTIFFs (s07c, gap G2 closed 2026-12-05).
- **Promotion:** done 2026-12-05 (Data/processed holds the script outputs; first pass kept in Data/_verify/firstpass_snapshot).
