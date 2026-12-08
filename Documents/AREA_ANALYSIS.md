# Area analysis: results spec (as built, 2026-12-05)

The dashboard lets a user **pick or draw an area** and get, for that area, monthly results with plain-language summaries, caveats, a printable report and a data download. The fixed "mock action area" view was first kept as a ready-made "example project area" and was **removed from the dashboard on 2026-12-06**. It remains in the pipeline only as the reference area (`science.action_area`) that ties the engine to the pipeline outputs in the tests. In the sections below, "example area" means that reference area.

Sections 1–5 define every number (definition, units, uncertainty, "what it is not"). They were written before the build and still hold, except where **section 8** records a change made during the build. Section 6 describes the build and section 9 the checks.

---

## 1. Choosing an area
| Way | Areas |
|---|---|
| Pick from a list | all modeled waters (the whole grid); shipping approach corridors (16 ports) and the Boston TSS corridors before/after 2007; each U.S. SMA; each critical habitat unit (U.S. Units 1–2, Canada Grand Manan and Roseway basins); BOEM wind leases (single lease, or all leases in a state/region); DFO 2025 habitat areas (unofficial). (The eight temperature analysis boxes were offered until 2026-12-06; see section 8.) |
| Click a shape on the map | any of the above while its overlay is on |
| Draw | polygon or rectangle on the map |
| Share | the area goes in the link (`?area=sma:cape-cod-bay`, or the drawn shape) |

Limits for drawn shapes: at most 500 vertices, area 1 km² – 2,000,000 km². Self-intersecting shapes are repaired (ST_MakeValid), not refused. A shape partly or wholly outside the analysis grid is allowed: grid results cover the part on the grid, and an area entirely off the grid still gets regulatory overlap and sightings (section 8).

## 2. How an area is summarized (method)
- All results use the 5 km Duke grid (CetMap_NA, equal-area).
- **Partial cells are weighted by the fraction of the cell inside the area** (exact intersection in the equal-area CRS). The current pipeline counts a cell only if its center is inside; the example area's totals will change slightly (documented as a method change).
- **Ocean cells = model or ocean** (`grid.cell.in_model OR grid.cell.ocean`, about 156,100 cells; `ocean` = GEBCO 2026 5 km mean depth < 0). Since 2026-12-08 the database stores grid values for all of them (model-domain cells only before, decided 2026-12-06 in review PIPE-07). That left temperature, SDM, traffic and gear beyond the whale model without popups, zoom ≥ 7 cells or area results.
  - Whale-based layers (density, risk, cumulative index) have values only inside the model, so their numbers are unchanged. Checked on all 98 ready-made areas: no whale or risk value changed, and 15 areas gained ocean area at coasts or beyond the model.
  - `ocean_km2` is the area's ocean on the grid. `model_km2` is the part inside the whale model, and **risk per 1,000 km² is divided by `model_km2`**, because risk outside the model is unknown, not zero. Coverage percentages are shares of `ocean_km2`.
  - **Areas wholly outside the model** (`in_model` false): whales, relative risk and the cumulative index are not estimated (null, not zero). The summary, the report and the Scenario tab say so, and temperature, SDM, traffic and sightings are reported as usual.
  - The 5 km grid ends at about 47.7° N, so most of the Gulf of St. Lawrence (the Canadian 2026 zones, the DFO potential feeding habitat) is off the grid.
- **Coverage is reported with every result:** ocean area, share of it inside the Duke model footprint that month, and for traffic, which AIS source applies (U.S. MarineCadastre or Canadian DFO).

## 3. Results
Monthly unless noted. "Expected" always means the model's expected value, not a count.

### 3.1 Whales (Duke model v12.2, 2010–2019)
| Result | Definition | Units | Uncertainty shown | What it is not |
|---|---|---|---|---|
| Expected whales | Σ density × cell ocean area × fraction inside (density per 100 km²) | animals (model expected value) | Rough bracket from summed per-cell 5th/95th percentiles (cells assumed fully correlated, so too wide), and an "independent cells" bracket (too narrow); the truth lies between | Not a count or census; months differ in model footprint |
| Share of modeled whales | expected whales in area ÷ expected whales in the whole model domain, same month | % | as above | Not share of the population: whales outside the footprint (Gulf of St. Lawrence, most of Canada) are not in the denominator |
| Peak months | months with the highest expected whales | – | – | – |
| Model uncertainty (CV) | area-weighted mean CV of cells | ratio | – | – |
| Change since 2003–2009 | expected whales (2010–19) − (2003–09) | animals | – | Reflects distribution shift as much as population change |

### 3.2 Vessel strike risk (relative)
| Result | Definition | Units | What it is not |
|---|---|---|---|
| Relative risk (annual traffic) | Σ expected whales per cell × mean AIS transits per 100 m cell (2025, all vessels); annual traffic used every month | index | Not a probability of a strike or a death; compares places and months only |
| Relative risk (monthly traffic) | as above, with each cell's traffic scaled by its month's share of 2025 track segments | index | as above |
| Speed-weighted risk | as above × mean P(lethal) of observed speeds (Vanderlaan & Taggart 2007) | index | as above; P(lethal) is per segment, not per vessel-hour |
| Share of risk inside active SMAs | share of the area's risk in cells inside an SMA that is active that month (active days pro-rated) | % | Compliance is not assumed |

Risk values are only comparable with other areas and months on this dashboard, so the results also give each area's **rank among the ready-made areas** by annual relative risk per 1,000 km² of ocean (section 8).

### 3.3 Vessel activity
| Result | Definition | Units | Notes |
|---|---|---|---|
| Vessel transits | area-weighted mean of 2025 AIS mean transits per 100 m cell | transits/yr per 100 m cell | U.S. waters (MarineCadastre); Canadian waters use DFO vessels/day, reported separately (different metric) |
| Large vessels above 10.5 kn | share of ≥ 65 ft track segments faster than 10.5 kn | % | 2025 AIS tracks; the speed rule's limit is 10 kn for ≥ 65 ft vessels inside active SMAs. A segment's speed is an average over its length, so 0.5 kn is allowed as a margin (decided 2026-12-06; s17's band keeps the name `seg_ge65ft_over10kn`) |
| Mean P(lethal), ≥ 65 ft | area-weighted mean | 0–1 | |

### 3.4 Regulatory and management overlap (not monthly)
- **Coverage** (% of the area's ocean area, and km²): critical habitat; each SMA, with its active dates; TSS and precautionary areas; wind leases; DMA/Slow Zones at the latest snapshot (dated).
- **The 2022 proposed zones** are reported separately, labeled "withdrawn Jan 2025".

### 3.5 Cumulative index
- **Formula:** Σ cells of expected whales × (w_vessel·D_vessel + w_gear·D_gear + w_wind·D_wind).
- **Weights:** 1, 1, 0.3 by default, adjustable on the Scenario tab.
- **Change (decided):** stressors D are rescaled 0–1 against a **fixed range-wide reference** (the 99th percentile over the whole model domain), not the selected area's own 99th percentile, so values are comparable between areas. Existing figures change slightly; documented.
- **What it is not:** weights are stated assumptions, not expert-elicited; the index ranks combined pressure.

### 3.6 Context (supporting evidence)
| Result | Notes |
|---|---|
| Sightings by year and source (OBIS survey records; iNaturalist; Happywhale/acoustic counted separately) | Not effort-corrected: more sightings can mean more searching |
| Bottom and surface temperature trend 2004–2026, area mean, with the share of the area where the trend is significant (p < 0.05) | GLORYS12 model; the significance share ignores multiple testing |
| SDM v1 suitability (target-group) by season, area mean | Learning-exercise model; relative |

## 4. Summary sentences (generated from the numbers)
Each section opens with one or two sentences, worded to carry their own caveat. Examples (the numbers are illustrative only, not results):
- "The Duke model expects about **41 right whales** in this area in **May** (rough range 28–60), **19%** of the whales it models that month. Numbers peak in April–May."
- "Relative strike risk peaks in **May**. **64%** of it falls inside SMAs active that month."
- "**48%** of the area is designated critical habitat; **12%** is inside wind lease areas."
- "Large vessels exceeded 10 knots on **6%** of their track segments here in 2025."

The rules for the wording:
- round sensibly;
- never call an index a probability;
- always name the model and era;
- say "model expects", never "there are".

## 5. Report (download)
- **Printable report page** (`/report?area=…`, "Save as PDF"), 3–5 pages:
  1. title, area name or "drawn area", date, data vintage;
  2. map of the area with its key overlays;
  3. summary sentences;
  4. monthly charts (whales, risk, vessel activity);
  5. tables (monthly numbers; regulatory overlap);
  6. caveats;
  7. methods summary and data sources with versions;
  8. a footer stating that it is a practice analysis, not a regulatory product.
  9. **Data downloads** (2026-12-08, cloud-native workstream R): the rasters behind the result, from `layers_used` in the API answer. One row per layer: name, units, sources and license, and per period a link to the full COG (`/cogs/<vintage>/…`) and to its STAC item. Printed, it starts on a new page and becomes a list: each layer's line, then one full COG address per line (CSS `a.dl::after { content: " " attr(href) }` in report.html, absolute addresses from `location.origin`; no script, so the CSP is unchanged). The STAC items are not printed one by one; the section prints the catalog's address. Cape Cod Bay SMA prints to 15 pages, the downloads on the last 5 (237 COG addresses).
- **Data bundle (zip):**
  - 11 files plus a `cogs/` folder: `area.geojson`;
  - `monthly_results.csv`;
  - `overlap.csv`;
  - `sightings_by_year.csv`;
  - `temperature_by_water_year.csv`;
  - `summary.txt` (the summary sentences and caveats);
  - `results.json` (everything, as the API returns it);
  - `README.txt`, with the column definitions, units and sources;
  - `LICENSES.txt` (2026-12-08): the bundle's own license (derived results CC BY 4.0, SDM numbers CC BY-NC 4.0, non-commercial site), then each source of the result with its license, exact required credit, conditions and terms URL;
  - `obis_datasets.csv` (2026-12-08): every OBIS dataset behind the sighting records and the SDM, with its license and citation (OBIS asks that every dataset used be cited).
  - `DATA_LINKS.txt` (2026-12-08, workstream R): for every layer behind the result, its title, variable, units, license and sources, then per period the full COG's address and its STAC item's address, and how to open a COG in place (QGIS, GDAL `/vsicurl/`, rasterio). Addresses use the site the bundle was downloaded from.
  - `cogs/` (2026-12-08, workstream R): every COG behind the result **clipped to the area**: one file per COG (a multi-band file keeps all its bands; 201 files for an area on the grid: 200 grid COGs and the report map's hillshade), in the same folders as on the server. Each is the full COG's window covering the area's bounding box plus one 5 km cell (5 km of margin for finer rasters), in the COG's own CRS and cells: whole pixels copied unchanged (no resampling), same data type, nodata and band names, written as a COG. Its GDAL metadata names the source (`RW_SOURCE_COG`) and the window (`RW_SOURCE_WINDOW` = column, row, width, height). Clipped by the API with rasterio (`infra/api/clip.py`; COGs mounted read-only in the API container). TiTiler's `/cog/bbox` was tried first, as the plan asked: it returns the right cells, CRS and transform, but its GeoTIFF has no nodata value and no band names, which the six-band AIS speed files need.
  - **Size cap:** the windows' uncompressed size is added up before anything is read. Above 50 MB (all modeled waters: 169 MB), the ZIP has no `cogs/` folder, and `README.txt` and `DATA_LINKS.txt` say why and give the links. Clipping takes the area-analysis slots (2 per worker; 503 when busy), for the ready-made areas too. Cape Cod Bay SMA: 834 KB, about 4 s on the Mac.
  - `LICENSES.txt` adds a *Rasters* section: each layer's license (as its STAC item: the project's for derived layers, the Duke model's CC BY 4.0 for its files) and sources.
  - The Sources lines of `README.txt` and `summary.txt`, `LICENSES.txt` and the results' `licenses` list all come from `infra/api/sources.csv` (credits.py), so they always match. The Results tab and the report show the same list as a *Sources and licenses* table.

## 6. How it is built
| Part | File | What it does |
|---|---|---|
| Engine | `infra/api/area_analysis.py` | One module shared by the API and the pipeline: geometry checks, cell weights, all results, summary sentences, caveats, sources, zip contents |
| Ready-made areas | `sql/03_dashboard.sql`: `web.analysis_areas`, 98 areas (2026-12-06): all modeled waters 1, U.S. SMAs 10, critical habitat units 4, Canada 2026 zones 10, wind leases 39, wind leases by state 12, DFO 2025 habitat 4, shipping corridors 16, Boston TSS corridors 2 | `web.mgmt_pieces`: critical habitat, SMA and wind-lease shapes cut into 7,254 pieces of ≤ 128 vertices for fast clipping |
| Precomputed results | `Scripts/pipeline/s35_area_catalog.py` → `results.area_catalog` (one JSON per ready-made area; ~100 s for 98) | s35 re-computes one stored area (Cape Cod Bay SMA) and checks it equals the stored result |
| Fixed-gear landings, region-wide | `Scripts/pipeline/s05a_fishing_regionwide.py` → `fishing_*_landings_lbs_2020_2024.tif` (now region-wide), `fishing_gear_coverage_domain.tif` | see "Fixed gear" below |
| Fixed stressor references | `Scripts/pipeline/s05c_stressors_rangewide.py` → `stressor_*_rangewide_0to1.tif`, `stressor_rangewide_references.csv`, `cumulative_index_rangewide_month*.tif` (map layer) | vessel: 99th percentile of log1p(transits) over all 45,219 model cells; gear: 99th percentile of log1p(landings) over the cells with landings of that gear. `s05` and its outputs are unchanged |
| Duke uncertainty grids | `s30_load_postgis.py` | se, p05, p95 for 2010–2019 loaded as grid layers; also COGs since 2026-12-08 (s31), so they can be downloaded |
| Rasters behind a result | `area_analysis.layers_used()`, `infra/api/cogs.py`, `infra/api/clip.py` | `layers_used` in every result: each grid layer the engine reads (`V`: 44 variables, 236 layers, 200 COGs) grouped by variable, each period with its COG path, download path and STAC item, plus the hillshade (`use: report map`); license and sources by the COG (`credits.file_license`, the same rule as STAC). `cogs.py` holds the one layer → COG → STAC item mapping (used by the API, the engine and s36, which checks every item is where `stac_href()` says). The API refreshes `layers_used` for stored results (like the caveats), so no database restore is needed |
| API | `infra/api/app.py` | `GET /api/areas`, `GET /api/area_at?lon=&lat=`, `GET /api/area?id=`, `POST /api/area`, `GET/POST /api/area/bundle`, `GET/POST /api/area_cells` (the counted cells for the map's "Show cells used": the same `cells()` call as the analysis, via `cell_features()`), `GET /report`. Read-only connections (transaction level) as a least-privilege role; drawn shapes validated in Python before any SQL (lon −100…−30, lat 0…75, ≤ 500 vertices, span ≤ 45° × 30°, finite numbers); request bodies capped at 256 KB by Caddy; 2 analyses at a time per worker (503 when busy), 10 per client per minute (429), 40 s per statement and 90 s per request (408); names sanitised; bad shapes → 400 with a plain message (code review 2026-12-06) |
| Front end | `static/area.js` (picker, pick-on-map, rectangle, polygon, URL state), `static/area_render.js` (results panel, shared with the report), `static/report.html` (printable report) | |

**Cell weights.** The area (repaired, polygons only, densified every 0.02° so long straight edges follow the earth when reprojected) is cut into pieces and intersected with the grid in the equal-area CRS (SRID 910001). Each cell's weight is the exact share of its area inside. Model or ocean cells count (`in_model OR ocean`; see above). Clipped results (inside critical habitat, inside an SMA, inside wind leases) use the same method on area ∩ zone.

**Speed.** Ready-made areas come from the catalog (about 0.02 s). A drawn area is computed live (about 0.3 s through the API for a 7,000 km² box).

## 7. Decided (2026-12-05)
- Cumulative stressors: fixed range-wide reference.
- Partial cells: area-fraction weights. A cell counts only if more than a millionth of it (25 m²) is inside (`MIN_F`): below that the overlap is floating-point noise from reprojecting an edge that runs along a cell edge (port corridors gave 1–7 billionths of a cell); real overlaps start near a millionth. Before 2026-12-06 the cut-off was 1e-9, so corridors listed noise cells (Boston "444 cells" instead of 316); see QA_LOG.
- The mock action area stays as one ready-made choice, renamed and no longer drawn by default. **Superseded 2026-12-06:** removed from the dashboard (picker, overlay, labels, Scenario default, layer list); kept in the pipeline as the reference area for the tests. "All modeled waters" (a box around the whole grid; not ranked and not offered by pick-on-map) is the Scenario default.

## 8. Changes made during the build
- **Large vessels above 10 kn inside active SMAs** uses only months when the SMA is active all month. In part-month zones the monthly AIS speeds mix the in-season and out-of-season halves; the first version showed May at 35% for Cape Cod Bay, almost all from the open second half. The whole-area figure (all months) is reported separately.
- **Share of risk inside active SMAs** pro-rates each zone by its active days in the month (e.g. a zone active 1–15 May counts at 15/31).
- **Off-grid areas** (e.g. most of the DFO habitat areas in Canada outside the Duke model) are not an error: the results give overlap and sightings and say the grid results are empty.
- **Rank** compares the area's annual relative risk per 1,000 km² of ocean with the ready-made areas that are on the grid (85 of 98); 1 = highest. It is not a ranking of all possible areas.
- **Fixed-gear data** were first sampled only for the 2,197 example-area cells. Since 2026-12-05 they cover the whole U.S. Northeast/Mid-Atlantic (step 05a; next subsection). Results give the share of the area with gear data; where there is none, gear is left out of the cumulative index and the summary says that this does not mean there is no gear.
- **Gear reference changed** with the region-wide data: the 99th percentile of log1p(landings) over cells with landings of that gear (previously over the 2,197 example-area cells, zeros included). Gear stressor values, and so the cumulative index, changed for every area.
- **Rounding:** results are stored at 4 significant figures.
- **Minimum area:** 1 km², not 25 km².

### Fixed gear (step 05a)
- **Source:** NOAA NMFS Fishing Footprints, 2020–2024 average landings per 500 m cell (Pot – Lobster, Pot – Other, Gillnet – Sink), from the Northeast Ocean Data map service. There is no bulk download or raster query, so values are read one point at a time with `identify`.
- **Coverage domain (23,794 of 45,219 model cells):** cells whose center is in the U.S. EEZ (Marine Regions), or in neither EEZ but nearer the U.S. one, north of 33.85° N (the North Carolina–South Carolina line). The data come from Greater Atlantic Region Vessel Trip Reports, so Canadian and U.S. Southeast waters are unknown, not zero. The "nearer" rule matters: the EEZ polygons start at the baselines, so Cape Cod Bay, Massachusetts Bay, Buzzards Bay and Narragansett Bay (internal waters) are in neither polygon.
- **Sampling:** 4 points per cell (as step 05), all three layers in one request. A rendered image of the three layers (8,192 × 7,022 px, 0.0017° per pixel, dilated by one pixel) marks the 12,389 cells that contain any gear; the others are 0 without requests. 53,580 points in about 30 minutes (22–33 requests/s, 8 connections), instead of ~540,000 requests one layer at a time.
- **Results:** landings in 9,624 cells (lobster pots), 7,718 (other pots), 3,031 (sink gillnets).
- **Checks:**
  - All 2,197 example-area cells equal step 05's values (sampled a day earlier, one layer per request): max difference 0.0004 lbs.
  - Every example-area cell with landings is marked by the image (the step stops if one is not).
  - 1,006 unmarked cells had been sampled point by point anyway (see QA_LOG): none has landings.
  - Verification mode re-requests random cells, marked and unmarked, from the live service; test T11 checks the area results against the rasters.

### Shipping approach corridors (2026-12-06)
- **Why:** traffic lanes are ~2.9 km wide, separation zones ~1.7 km, recommended routes ~0.7 km (median, NOAA ENC), all narrower than a 5 km cell. Grid values are cell averages spread evenly over the cell, so a lane drawn as an area would get only its area share of the cell's traffic, although the traffic is concentrated in the lane.
- **What:** for each port (16 from Maine to Miami; the Gulf of Mexico fairway is off the grid), the traffic lanes, separation zones, precautionary areas, recommended routes and (Nantucket–Ambrose) safety fairways are grouped, and the analysis area is **every 5 km cell they cross** (interiors overlapping). Precautionary areas where two systems meet count for both (south-east of Nantucket: Boston and Nantucket–Ambrose; off Ambrose: New York and Nantucket–Ambrose).
- **Shown as:** the stepped cell outline (the area the numbers describe), with the lanes switched on inside it. A smooth outline would not match the numbers.
- **Checks:** s34 fails if any east-coast routing piece is in no corridor (a first version missed the three main Boston lanes, which run diagonally out of their box) and checks each corridor's area equals its cells × 25 km²; test T12.
- **Also:** the two Boston TSS corridors (pre-2007 and current, 2.5 nmi each side of the centerline) are ready-made areas for the before/after comparison. Annual relative risk per 1,000 km²: pre-2007 256.8, current 165.6.
- **Narrow-area caveat:** any area (drawn ones too) with more than half of its ocean area in cells it covers by less than 98% gets a sentence saying traffic and risk may be understated (`partial_cell_share_pct`, `narrow` in the results).

### Temperature by water year (2026-12-06)
- **What:** for any area, GLORYS12 bottom and surface temperature for each water year (October–September) 2004–2026, area-weighted over its 5 km cells, plus bottom temperature over the part deeper than 150 m when there is one (with its share of the area). Shown as a chart in the area results and report, in `temperature_by_water_year.csv` in the data zip, and as a summary sentence (warmest year and latest year in the deep part) when at least 5% of the area is deeper than 150 m.
- **Data:** s20 writes each water-year mean on the 5 km grid (bilinear from the 1/12° model, as the other 5 km temperature layers); s30 loads them as `temperature__{bottomt,sst}_wy_mean_5km_cetmap` with periods `wy2004`…`wy2026`. Depth from the 5 km GEBCO covariate.
- **Replaces** the eight temperature analysis boxes on the dashboard. The boxes were drawn for the first regional temperature summaries (s10, s20, 2026-12-04) and remain in the pipeline (`science.temperature_regions`, `regional_temperature_*.csv`), which the written temperature findings cite. On the dashboard they duplicated official areas and drawable shapes and were arbitrary; the yearly series now works for any area instead.

### Pipeline steps use different cell methods
The checks found that the existing pipeline steps don't all count cells the same way. The engine uses exact fractions throughout. The differences are small and recorded here rather than changed in the pipeline:
| Step | Method | Effect |
|---|---|---|
| s02, s03 | cell counted if its center is inside | example-area whales differ by ≤ 0.25% (boundary cells) |
| s15, s18b | 10 × 10 supersampled fractions | ≤ 0.4 index units |
| s15 | multiplies the area fraction by the zone fraction (exact only if independent) | ≤ 0.7 pp in SMA risk shares |
| s18 | counts a cell in an active SMA only if > 50% inside and active | part-month zones drop out: up to 1.6 pp (speed-weighted share), 1.0 pp (vessels > 10 kn) |

## 9. Checks
`Scripts/tests/run_area_checks.sh` runs the engine tests (as the read-only role), s35, rebuilds the API and runs the API tests, and exits non-zero if any part fails. Results: `Data/_verify/area_analysis_tests.csv` (written as each check runs) and `.log`. Latest (2026-12-06, after the code-review fixes): engine 35 PASS + 3 NOTE, API 15/15.
| Test | Check | Result |
|---|---|---|
| T1 | example area vs pipeline (s02, s03, s15, s18b): whales, shares, 95th percentiles, risk, SMA share; gear part of the cumulative index vs a numpy sum over s05's cells | all within rounding (≤ 0.05 whales; ≤ 0.7 pp; gear 0.016%) |
| T2 | whole grid = 100% of modeled whales and of risk | 100.0% every month |
| T3 | shape on land | no ocean cells, no grid results, clear sentence |
| T4, T4b | Cape Cod Bay SMA vs an independent GDAL rasterisation of exact fractions | whales 0.023%; SMA risk share 0.04 pp |
| T5 | off-grid area | overlap and sightings, empty grid results |
| T6 | two halves of a box sum to the whole | 0.098% |
| T7 | area-fraction vs center counting, example area | 0.25% (boundary cells only) |
| T8 | too many vertices; too small; bow-tie shape | clear errors; bow-tie repaired |
| T9 | summary sentences: present; "probability" never used for the risk index | 0 offending sentences |
| T10 | whole grid SMA shares vs GDAL exact reference (risk, speed-weighted risk, vessels > 10.5 kn); vs s15/s18 as notes | ≤ 0.07 pp; notes as in section 8 |
| T12 | shipping approach corridors: Boston corridor whales vs an independent SQL sum over its cells; whole cells; a single lane drawn as an area gets the narrow-area caveat | 0.007%; 0% partly covered; lane 100% partly covered, caveat shown |
| T13 | temperature by water year: whole grid vs the 5 km rasters; Gulf of Maine deep box, deep-water series vs the s20 regional series (native grid); deep-water sentence only when ≥ 5% of the area is deeper than 150 m | see `Data/_verify/area_analysis_tests.csv` |
| T11 | fixed gear: whole-grid landings = raster sums; Roseway Basin (Canada) has no gear data and says so; example area fully covered | sums exact (0.000%); grid coverage 52.6% of ocean area; Roseway 0%; example area 100% |
| T10b | monthly speed-weighted risk has values in exactly the cells of plain risk, every month (review PIPE-04) | 0 cells differ |
| T14 | Cape Cod Bay SMA: area iNaturalist count = records of the map's iNaturalist layer inside it (review API-05) | equal |
| A17 | API for the month slider: pooled class statistics (`pool=months`) cover exactly the 12 monthly layers (n and max), an unknown pool → 400, OBIS records in all 12 months | 1/1 (2026-12-07) |
| A16 | API: "Show cells used" lists exactly the counted cells (same number of cells; Σ fraction × 25 km² = ocean km²) for Cape Cod Bay SMA, the Boston corridor (all whole cells), CH Unit 1, a wind lease and a drawn box; all modeled waters flagged; unknown id 404; malformed shape 400 | 1/1 (2026-12-06) |
| A24 | API (workstream R): Cape Cod Bay SMA and a drawn pentagon: `layers_used` names every engine variable and the hillshade; every COG is on disk and answers a Range request (206), every STAC item exists; the ZIP's `cogs/` has exactly one file per COG, and each equals its window of the full COG cell for cell (read with GDAL; same CRS, transform, nodata, band names and data type; COG layout); `DATA_LINKS.txt` and `LICENSES.txt` list every layer; all modeled waters gets links only (66 KB); the report code renders the downloads and has the print CSS; `/api/layer_cog` gives the download and STAC item for a Duke SE layer, an AIS speed band and a risk month | pass (474 layer files, 201 COGs) |
| A1–A15 | API: list, precomputed area, area at a point, drawn area, errors (400), name sanitising, zip contents (8 files, 12 monthly rows), drawn-shape zip, report page, drawn ready-made area vs stored, all modeled waters; every ready-made area opens (A13), no overlap share above 100% (A14), 7 malformed shapes → 400 (A15) | 15/15 (2026-12-06); drawn vs stored 0.07% |

Browser checks (built-in browser, 2026-12-05): picker, pick-on-map (4 choices at one point), rectangle, polygon (double-click, Enter, first point, Backspace, Esc), Area results tab, Scenario tab using the selected area, report for a ready-made area and for a drawn area (8 charts, no page errors), zip download for a drawn area.
