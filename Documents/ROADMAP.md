# Roadmap: data gaps → pipeline → PostGIS → dashboard → SDM

Status 2026-12-04: the core pipeline is scripted and verified (VERIFICATION.md), and the data gaps are listed (DATA_GAPS.md). This roadmap sets the order of the next work. Each phase ends with something that runs and can be checked.

## Decisions (2026-12-04)
- **Presentation date:** unknown. The current figures and outputs stay as a presentation-ready baseline, and new work runs alongside them without breaking them.
- **Dashboard:** live (option B).
  - **Hosting:** Jetstream2 (needs an NSF ACCESS allocation; see below), or locally on the Mac shared through ngrok for demos.
  - **Portability:** the whole stack is one Docker Compose file, so it runs unchanged in either place.
- **Database:** Docker (PostGIS image) rather than Postgres.app, so local and server match.
- **Code:** private GitHub repo on the free plan, which allows unlimited private repos with a limited feature set; Actions in private repos have a monthly minute quota. Data stays out of git.
- **Species distribution model:** a learning exercise covering each step (data prep, background and bias correction, covariates, fitting, spatial cross-validation, evaluation, prediction), with the results shown in the dashboard. Each step is written up as it is learned.
- **Jetstream2 access:** Steve's options are to be added as a user to an existing ACCESS allocation (e.g., a collaborator's) or to have an eligible PI request an Explore allocation (an abstract is enough). Until then, run locally and share through ngrok.

## Guiding decisions
- **Data stores.** PostGIS holds the vector data, observations, result tables, the 5 km cell table and the catalog. Rasters stay as COGs (Cloud-Optimized GeoTIFFs) on disk, catalogued in PostGIS. Raw downloads stay as received.
- **Pipeline writes files first, then loads PostGIS.** PostGIS becomes the source of truth only after one full refresh cycle has passed verification.
- **Versioned outputs.** Every refresh is stored as a new version (data year, source version, run ID) and never overwrites the last one. The dashboard can then show change across years.
- **Automation.** Everything is scripted and repeatable, and verified by the same checks used in VERIFICATION.md.

---

## Phase 0. Foundations (do first; ~1 session)
**Status 2026-12-04:**
- **Item 1, versions file:** done as `rw_config.py` (plain Python rather than YAML, so it works without extra packages). Wired into s01–s13.
- **Item 2, terminal runner:** done (`rw.sh` + `run_all.py` command line). Full verification run passed.
- **Item 3, git:** done (private repo stephenconklin/rightwhale).
- **Item 4, promotion:** done 2026-12-05; all PASS on re-check.
- **Item 5, later scripts into the pipeline:** done 2026-12-05 (s01b, s14–s23).

**Phase 0 complete.**
1. **Versions file** `Scripts/pipeline/rw_config.yaml`: one place for every data version, replacing the names written into ~15 scripts.
   - AIS year
   - Duke version
   - GLORYS end month
   - OBIS and wind pull dates
   - Canadian order year
   - Era definitions
   - Fishing years

   `check_data_updates.py` reports which entries are out of date.
2. **Runner outside QGIS.** Run steps with QGIS's bundled Python (`qgis_process`, or a standalone PyQGIS entry point) from the terminal. This removes the 3-minute limit on calls into the open QGIS session and makes runs scriptable from cron, `make` or a GitHub Action. `run_all.py` gains a command line (`--verify`, `--steps`, `--from`).
3. **Git.** Put `Scripts/`, `Documents/`, `RightWhaleMap/styles/` and the SQL database layout under git (github.com/stephenconklin). Data stays out of git through `.gitignore`; checksums in the catalog stand in for it.
4. **Promotion.** Decide whether the script versions replace the first-pass outputs (affects Southern New England and Labrador temperature numbers; see VERIFICATION.md). Recommended: promote, then update the quoted numbers.
5. **Bring the later scripts into the pipeline:** speed zones, coverage, AIS speed, speed-weighted risk, uncertainty, temperature trend, eMOLT, figures and metadata become s15+ with verify mode, so `run_all` covers everything.

## Phase 1. Data gaps (external requests start now; they take weeks)
**Status 2026-12-05:**
- **G1:** researched. Not in the 2006 CFR; the 2006 IMO proposal shows a 5-nmi precautionary circle then, and the chart agrees.
- **G2:** closed (DFO monthly GeoTIFFs, s07c).
- **G7:** done (s18b).
- **G13:** no archive exists; s01c saves dated snapshots of active Slow Zones.
- **G3/G4/G5-6:** request drafts in DATA_REQUESTS.md, for Steve to send.
- **New sources found:** NOAA speed-zone vessel metrics 2008–2026; proposed 2022 seasonal speed zones.
Send the requests early; the work continues while waiting.

| Gap | Action | Who does it | Lead time |
|---|---|---|---|
| G1 pre-2007 Boston TSS | Find the 2006 edition of 33 CFR 167.75–.77 on govinfo, type the coordinates, compare with the digitized line (s04 computes the comparison) | Claude | 1 session |
| G2 Canadian AIS | Re-run s07b when the DFO server answers (try another network/VPN); search open.canada.ca for a GeoTIFF version | Claude / Steve (network) | days |
| G3 Canadian zones GIS + 2026 activations | Email Transport Canada NARW program; collect 2026 NOTSHIPs | Steve (email) | weeks |
| G4 DFO 2025 habitat polygons | Email the CSAS 2025/059 authors / DFO Maritimes Science | Steve (email) | weeks |
| G5/G6 effort-linked sightings | NARWC sightings database data request (needed for an effort-corrected SDM); NEFSC aerial survey effort | Steve (request form) | 2–8 weeks |
| G7 monthly U.S. traffic | Count monthly transits per cell from the tracks already read by ais_speed_monthly | Claude | 1 session |
| G13 U.S. Slow Zones 2025 | Archive of NOAA Slow Zones; add to the coverage analysis | Claude | 1 session |
| G12 shelf names | GNIS / Canadian names for labels | Claude | small |

## Phase 2. PostGIS integration (~2–3 sessions)
**Status 2026-12-05: complete.**
- **Database:** Docker (`imresamu/postgis:17-3.5`) in OrbStack, `sql/01_schema.sql`.
- **Steps:** s30 load (276/276 PASS), s31 COGs (204), s32 views (match within 0.5%), s33 PostGIS project copy (all valid; renders match).
- **Docs:** DATABASE.md.
- **Change from the plan:** `grid.cell_value` uses integer layer IDs and model-domain cells (see DATABASE.md). Vector tables are replaced on each load; grid values keep every vintage.
1. **Install.** Docker Compose (`postgis/postgis:17-3.5`) is recommended because the same file later deploys the dashboard backend. Postgres.app is the alternative.
   - Credentials go in `~/.pg_service.conf` and `~/.pgpass`, which Steve sets up himself.
   - QGIS connects through the service name.
2. **Database layout** (`sql/schema.sql`, version-controlled):

   | Schema | Holds |
   |---|---|
   | `catalog` | sources, files (incl. COG catalog with footprint polygons and checksums), runs, verification, update checks |
   | `reference` | land, boundaries, EEZ, contours, labels |
   | `regulatory` | critical habitat, SMAs, Canadian zones, TSS (current and pre-2007) |
   | `science` | DFO 2025 habitat, Duke footprint, temperature regions |
   | `obs` | OBIS sightings, eMOLT tows, DFO AIS samples; later survey effort |
   | `grid` | `cell` (Duke 5 km polygons, ~45k valid) and `cell_value` (cell, month or period, variable, vintage, value), partitioned by variable |
   | `results` | the CSV tables as typed tables |

   Every analytical table carries `vintage` and `run_id`. Geometry is stored in EPSG:4326 plus CetMap for analysis (generated columns), with GiST indexes. Domains and foreign keys come from the GeoPackage data dictionary.
3. **Loader** `s20_load_postgis.py`:
   - loads into a staging schema with `ogr2ogr` / `COPY`
   - verifies counts, areas and sums against the files (the `verify_outputs` logic, pointed at SQL)
   - swaps into place in one transaction
   - is idempotent per vintage and writes a row to `catalog.runs`
4. **COG step** `s19_cogs.py`: converts processed rasters to COGs (DEFLATE, 512 tiles, overviews) in `rasters/<theme>/<variable>/<vintage>/`, and registers them in `catalog.files`.
5. **Views for the dashboard and analysis**, e.g. `v_risk_inside_sma_by_month`, `v_exposure_by_habitat_unit`, `v_sightings_by_zone`. These recreate the existing CSVs in SQL as a cross-check.
6. **QGIS on PostGIS.** Re-point the project's vector layers to PostGIS and store styles in the database's `layer_styles` table. s12/s13 still export a file-based rebuild kit.

## Phase 3. Web dashboard (design now, build after Phase 2)
**Status 2026-12-05: prototype running locally** (DASHBOARD.md).
- **Stack:** Martin + TiTiler + FastAPI + Caddy on :8080.
- **Tabs:** map (17 grid layers, 7 overlays), charts (action area, SMA coverage, 2008–2026 compliance), weight-slider scenario, about.
- **Checks:** all routes PASS; screenshots in Documents/images.
- **Read-only role** `rw_reader` for Martin and the API: done. SDM layers added (Phase 4).
- **Next:** share through ngrok (Steve) or deploy to Jetstream2 once an allocation exists.
**Architecture (recommended):**
- **Data:** PostGIS + COGs.
- **Map tiles:**
  - vector tiles from PostGIS (Martin or pg_tileserv)
  - raster tiles from COGs (TiTiler)
- **Analysis API:** FastAPI with endpoints for time series, zonal summaries, scenario queries ("risk outside SMAs if zone X were active in month Y").
- **Front end:** MapLibre GL JS + a chart library. Layout: map, layer and time controls, linked charts, and a methods/caveats panel built from METHODS.md and DATA_GAPS.md.
- **Two deployment options**

  | Option | How it works | Trade-offs |
  |---|---|---|
  | **A. Static** | Export PMTiles and COGs to Cloudflare R2 or Pages; precomputed JSON for charts | No server, nearly free, fast. Fixed queries only |
  | **B. Live** | Small VPS (Docker Compose: PostGIS + Martin + TiTiler + FastAPI) behind Cloudflare | Live queries and scenarios. ~$10–25/month, plus a server to maintain |

  Hybrid is possible: static public site, live API for the analysis pages.
- **Content:** each figure becomes an interactive view: range and habitat, temperature vs density, monthly action-area density, risk and the Boston TSS, speed zones vs risk, cumulative index with weight sliders, uncertainty, data currency and provenance.
- Unofficial layers (digitized DFO habitat, pre-2007 TSS) carry visible "unofficial / derived" labels.

## Phase 4. Species distribution modeling (after Phase 2; data request from Phase 1 helps)
**Status 2026-12-05: v1 done** (SDM.md): presence–background model (maxnet form) with target-group vs random background; spatial-block CV, temporal test and Duke benchmark; seasonal suitability COGs in PostGIS and the dashboard. Next (v2): NARWC effort data and GAMs, more covariates, monthly maps, response-curve charts, suitability × traffic.

**Goal (decided):** learn the full SDM workflow and show the results in the dashboard. Reaching into Canadian waters and testing drivers (bottom temperature, prey) are possible extensions once v1 works.

**Approach:**
- **Response data:**
  - Now: OBIS presence (effort-biased). Use a presence–background model (MaxEnt via `maxnet` in R or `elapid` in Python) with target-group or effort-based background to correct for survey effort.
  - With NARWC effort data: a presence–absence or count GAM (`mgcv`), which is far stronger.
- **Covariates** (monthly, 5 km grid, from `grid.cell_value`):
  - depth, slope, distance to the shelf break
  - bottom temperature and SST (GLORYS)
  - mixed-layer depth and salinity (GLORYS)
  - chlorophyll (Copernicus BGC)
  - optional *Calanus* prey index (literature models / ECOMON)
- **Validation:**
  - spatial block cross-validation (`blockCV`)
  - compare with Duke density in U.S. waters as an independent benchmark
  - hold out recent years (2023–26) to test the shift
- **Outputs:**
  - monthly suitability COGs for the whole range
  - partial-dependence plots
  - range-wide risk = suitability × traffic (Canada included)

  All go to PostGIS / COGs and appear in the dashboard.
- **Tools:** R (RStudio is connected), or Python in the analysis environment. Use whichever produces the cleanest scripted pipeline.

## Risks and roadblocks
- **Presentation date.** What has to be ready for it may differ from the long-term order above.
- **Hosting and cost:** depends on the static vs live choice. Copernicus and fishing-footprint terms allow redistribution with attribution; AIS and OBIS are open. Check licences before publishing everything.
- **Canadian servers unreachable from this network:** blocks G2, may need another network.
- **External requests (NARWC, DFO, TC) are slow.** Start them early.
- **Effort bias:** a presence-only SDM without effort data can show survey effort rather than whales. This must be stated in the dashboard.
- **Running long jobs:** the 3-minute QGIS call limit means long runs need the Phase 0 runner.
- **Duplicate truth:** files vs PostGIS needs a strict "load only from the pipeline" rule.

## Suggested order of sessions
1. Phase 0 (versions file, runner, git, promotion decision) + send the Phase 1 requests
2. G1 CFR coordinates, G7 monthly transits, G13 Slow Zones
3. PostGIS install, schema, loader, COGs; QGIS re-pointed
4. Dashboard prototype (live stack in Docker Compose, run locally and shared through ngrok), then deploy to Jetstream2 once an allocation exists
5. SDM v1 (presence–background, OBIS), then v2 when effort data arrives
