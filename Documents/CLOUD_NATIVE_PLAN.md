# Cloud-native formats: plan and session prompt

Written 2026-12-08; facts checked against the repository, the running stack and the Mac that day. ROADMAP item 9.

**Goal:** serve and publish the project's data in cloud-native geospatial formats where they help, without changing any result or weakening the security hardening:

- **A. STAC:** a catalog of the 324 COGs.
- **B. GeoParquet:** in the area data download.
- **C. PMTiles:** for the static vector overlays.

COGs read from object storage (D) and Zarr (E) are deliberately left out (see "Not in scope").

**How to use this file:** open `RightWhale.code-workspace` in VS Code, start a new Claude Code session, and paste the prompt from the section "The prompt" below. The session works directly on the Mac, so it can run zsh, docker and git itself.

---

## Facts the plan relies on (checked 2026-12-08)

### Repository and runtime
- **Repository:** `~/Documents/ConklinGeospatial/Projects/RightWhale`, private GitHub `stephenconklin/rightwhale`, branch `main`.
  - Commits are GPG-signed.
  - `Data/` is git-ignored (outputs are rebuilt by the pipeline).
  - There is no CLAUDE.md.
- **Python:** the pipeline and the tests run with QGIS's bundled Python 3.12 through `Scripts/tests/py.sh` (tests) and `Scripts/pipeline/rw.sh --steps sNN` (pipeline). Both are **zsh** scripts, so don't run them with bash.
  - That Python has GDAL 3.13.3 (drivers: `Parquet`, `PMTiles`, `FlatGeobuf`), `pyarrow`, `geopandas` and `rasterio`.
  - It does not have `pystac` or `rio_cogeo`.
- **Homebrew tools:** `ogr2ogr`, `gdalinfo`, `gh`, `docker`, `code`.
- **Not installed:** `tippecanoe`, `pmtiles` CLI, `duckdb`, `rio`.

### Pipeline
- Order: `STEPS` in `Scripts/pipeline/run_all.py`.
- The last database steps are `s30_load_postgis`, `s31_cogs`, `s32_db_views`, `s33_project_postgis`, `s34_dashboard_db` and `s35_area_catalog`. `s36`–`s39` are free.
- Steps checked by other means are listed in `NO_COMPARE`.
- `s31_cogs.py` writes COGs with `gdal.Translate(format='COG', DEFLATE, BLOCKSIZE=512, …)`.
  - It checks each COG with `LAYOUT=COG` in `IMAGE_STRUCTURE`.
  - It registers each one in `catalog.files` (kind `cog`).

### Database
- `grid.layer` has 363 rows and 99 variables for the current vintage. Columns: `layer_id, variable, period, vintage, units, source_path, run_id, n_cells, sum_value`.
- `catalog.files` columns: `file_id, run_id, path, kind, theme, variable, period, vintage, crs, units, bands, bytes, sha256, footprint, loaded_as, created`.
- Data version tag: `ais2025_duke12.2_glorys2026-09_obis2026-12-04`. Read it from `/api/health` (`vintage`) or from `grid.current_vintage()`.
- COGs live in `Data/cogs/<vintage>/…`: 324 files, 1.1 GB.
- Database access: `docker exec rightwhale-db-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" …'`. Never print the passwords; `.env` and `infra/pg_service.conf` stay git-ignored.

### Dashboard stack (`infra/docker-compose.yml`, profile `dashboard`)
- **db:** PostGIS.
- **martin:** vector tiles, only the 23 views in schema `tiles` plus the function `grid.cell_tiles`.
- **titiler:** reads `../Data/cogs` mounted at `/cogs:ro`.
- **api:** FastAPI 0.115.14, Starlette 0.46.2, image `python:3.12.16-slim`, pip-installed `fastapi`, `uvicorn`, `psycopg`, `psycopg-pool`. The static page is baked into the image.
- **web:** Caddy 2.11.9 on 127.0.0.1:8080, which mounts only `./Caddyfile`.
- Rebuild after any change under `infra/api`: `cd infra && docker compose --profile dashboard up -d --build api`.
- Server overrides: `infra/docker-compose.server.yml`.

### Vector tile sources
- `sql/03_dashboard.sql` (about line 300) builds `tiles.<name>` views for these 23 tables, in one list:
  - land and boundaries: `ref_land_ne10m, ref_states_provinces_lines_ne10m, ref_country_boundary_ne10m, ref_us_eez_maritime_boundaries, ref_depth_contours`
  - regulatory and ocean use: `narw_critical_habitat_us_ca, speed_zones_us_sma, speed_zones_ca_tc_2026, boston_tss_corridors, wind_leases_boem, shipping_regs_enc, speed_zones_us_dma_snapshot, speed_zones_us_proposed_2022`
  - science: `dfo_2025_important_habitat_digitized, duke_model_footprint_jja, nefsc_aerial_survey_lines, undersea_shapes`
  - sightings: `sightings, inat_sightings`
  - labels: `label_places, label_states, label_undersea, label_zones`
- `infra/api/static/index.js` loads them through `tiles(path)` → `/tiles/<name>/{z}/{x}/{y}`.
  - The MapLibre `source-layer` is the table name.
  - The overlays (`OVERLAYS`), labels (`lbl()` with `L-<src>` sources), land/`stl`/`cbl`, popups (`POPUP`, the iNaturalist popup), filters (`version`, `themelayer`, `source_group`, `month`, `overlay`, `class`, `priority`, `map_scale`, `elev_m`, `acc_m`) and the pick-on-map tool in `area.js` all read feature properties.
  - `report.js` draws critical habitat, SMAs and wind leases on the report map from the same tiles.
- **Dynamic sources that must stay on Martin:**
  - `sightings` and `inat_sightings`: they change with every OBIS / iNaturalist load, and the month slider filters them.
  - `cell_tiles` (the 5 km grid at zoom 7 and up): built per query from `variable`, `period` and `vintage`.

### Caddy (`infra/Caddyfile`)
- Routes, in order:
  1. `/tiles/catalog` → 404
  2. `/tiles/*` → martin
  3. `/cog/tiles/WebMercatorQuad/*` with a single `url=/cogs/…` → titiler
  4. any other `/cog/*` → blocked
  5. everything else → api
- There is no static file route yet.
- The Content-Security-Policy is `default-src 'self'; script-src 'self' https://cdn.jsdelivr.net; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; worker-src 'self' blob:; child-src blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`.

### Area data download
- `/api/area/bundle` (GET `?id=` / POST geometry) zips the output of `area_analysis.bundle_files(res, gj)`, a dict of filename → text:
  - `area.geojson`
  - `monthly_results.csv`
  - `overlap.csv`
  - `sightings_by_year.csv`
  - `results.json`
  - `summary.txt`
- `app.py` `_zip()` writes them with `zipfile.writestr`, which also accepts bytes.

### Deploy and tests
- **Deploy:** `infra/oci/deploy.sh [--dry-run] [--no-db] [--no-data]` deploys `origin/main` to the Oracle server at https://rightwhale.conklingeospatial.com. Data step 6 rsyncs **only** `Data/cogs`.
- **Tests:** `zsh Scripts/tests/run_area_checks.sh` runs engine tests (38), s35 (98 areas), the API rebuild and the API tests (`Scripts/tests/test_area_api.py`, A1–A18). It takes about 5 minutes; write its output to a log file.
- **Browser checks:** earlier sessions used headless Chrome (`/Applications/Google Chrome.app`) over the DevTools protocol for screenshots and an axe-core scan.

---

## Workstreams

### A. STAC catalog of the COGs (low effort, about half a session)

**Goal.** A static STAC 1.0 catalog that describes every COG: what it is, its units, period, data vintage, footprint and checksum, plus how to view it as tiles. It's served at `/stac/` and linked from the About tab. Nothing about the map changes.

**Design (defaults; the starred one needs Steve's decision):**
- **New pipeline step `s36_stac.py`, after `s35`.**
  - It reads `catalog.files` (kind `cog`, current vintage), joined with `grid.layer` for units and period.
  - It writes `Data/stac/<vintage>/` with: `catalog.json`, then one collection per theme (whales, risk, traffic, cumulative, temperature, SDM, covariates, images), then one item per COG.
  - Each item carries:
    - `datetime` (or `start_datetime` / `end_datetime` from the period: a month of the model years, a water year, an era, or a year)
    - `proj:epsg` / `proj:wkt2` from `crs`
    - `bbox` and `geometry` from `footprint` (in WGS 84)
    - `file:checksum` from `sha256` (multihash) and `file:size` from `bytes`
    - the raster extension (`raster:bands` with `unit`, `nodata`, `data_type` read with GDAL)
    - `rw:variable`, `rw:period` and `rw:vintage` properties
  - Write the JSON with the standard library; don't install pystac into QGIS's Python.
- **Asset `href`*.** The raw COGs are not publicly downloadable today: Caddy blocks every `/cog/*` path except tiles.
  - Option 1 (default): the asset `href` is the path relative to the data folder, marked as not public, plus a `tiles` link with the TiTiler XYZ template, which works through the existing route.
  - Option 2: expose read-only COG downloads at `/data/cogs/…` (Caddy `file_server` with Range support). That's 1.1 GB, and Oracle includes 10 TB of outbound transfer a month free, but it's a security-surface change. **Ask Steve before choosing option 2.**
- **Serving.** Mount `../Data/stac` read-only into `web` at `/srv/stac`, and add `handle_path /stac/* { root * /srv/stac/<vintage>; file_server }` *before* the API catch-all.
  - Add `Cache-Control: public, max-age=300` and the right `Content-Type` (`application/json` for `.json`).
  - Keep every existing route and header.
  - Add the same mount in `docker-compose.server.yml` if the server file overrides volumes, and add `Data/stac` to deploy.sh step 6 (incremental rsync, nothing deleted).
- **Validation.** Run `stac-validator` in a throwaway container, so nothing is installed on the Mac:
  `docker run --rm -v "$PWD/Data/stac:/stac:ro" python:3.12-slim sh -c "pip install -q stac-validator && stac-validator /stac/<vintage>/catalog.json --recursive"`

**Checks:**
- `s36` itself: the item count equals the `catalog.files` COG count (324); every item validates; every footprint lies inside the grid's extent; every `tiles` link returns 200 for one tile at zoom 5.
- New API-side test **A19**: `/stac/catalog.json` returns 200 with the JSON content type; three sample items (a monthly density layer, a water-year temperature, the hillshade) resolve and their tile links return 200.
- The test suite still passes.

**Docs:** a "Data catalog (STAC)" section in `Documents/DASHBOARD.md` and `Documents/DATABASE.md` (or `METHODS.md`), the README's data-access paragraph, and an About tab link ("Data catalog (STAC)").

### B. GeoParquet in the area data download (low to medium effort, half to one session)

**Goal.** The zip also contains `area.parquet` (GeoParquet 1.1, WKB geometry, EPSG:4326) and Parquet versions of the three tables (`monthly_results.parquet`, `overlap.parquet`, `sightings_by_year.parquet`) with proper column types. The CSV, GeoJSON, JSON and summary files stay as they are; many readers still want CSV.

**Design:**
- Add `pyarrow` to the API image.
  - Pin the version (`pyarrow==<current>.*`, with an arm64 wheel for linux/aarch64, because the server is Arm).
  - Check the size cost (about 40 MB) and that the image still builds on both the Mac and the server (deploy.sh checks arm64 for base images only, so check the wheel yourself: `pip download --platform manylinux2014_aarch64 --only-binary=:all: pyarrow==…`).
- In `area_analysis.py`, build the tables from the same data that make the CSVs, so the numbers are identical by construction, and return bytes from `bundle_files` for the Parquet entries.
  - Write GeoParquet `geo` metadata yourself (version 1.1.0, `primary_column: geometry`, `encoding: WKB`, `geometry_types`, `crs` as PROJJSON for EPSG:4326, `bbox`), or use a small, well-tested helper.
  - Validate the output with the official schema or by reading it back with GDAL (`ogrinfo` with the Parquet driver) and geopandas (`gpd.read_parquet`).
- `README` / `summary.txt` in the zip: one line on what the Parquet files are and how to open them (QGIS 3.36+, geopandas, DuckDB).

**Checks:**
- New test **A20**: for one ready-made area and one drawn polygon, unzip the bundle; read each Parquet with pyarrow; check the row counts and values against the CSVs (equal within float formatting); read `area.parquet` with GDAL from QGIS's Python and compare its geometry with `area.geojson` (equal within 1e-7 degrees); check the `geo` metadata keys.
- The test suite still passes.
- One manual check: open `area.parquet` in QGIS.

**Docs:** `Documents/AREA_ANALYSIS.md` ("Data bundle"), `Documents/DASHBOARD.md`.

### C. PMTiles for the static vector overlays (medium effort, one to two sessions)

**Goal.** The 21 static vector sources (every source in the list above except `sightings` and `inat_sightings`) come from one PMTiles file served by Caddy from the same site. Martin keeps the sightings and the grid cells. Map appearance, popups, labels, filters, pick-on-map and the report map are unchanged.

**Design:**
- **New pipeline step `s37_pmtiles.py`, after `s36`.**
  - It exports the 21 tables from PostGIS to `Data/pmtiles/<vintage>/static.pmtiles`, one layer per table, **with the table name as the layer name** (so `source-layer` stays the same).
  - Use GDAL's PMTiles/MVT writer from QGIS's Python (`gdal.VectorTranslate` with `format='PMTiles'` and dataset creation options).
    - Set the per-layer zoom ranges with the `CONF` option, matching what the page needs (it currently asks Martin for zooms up to 12, land up to 10).
    - Raise `MAX_SIZE` and `MAX_FEATURES` so no tile is silently thinned. GDAL's defaults (500 KB, 200,000 features) can drop or simplify features.
    - Keep simplification off or minimal for the regulatory layers.
  - If GDAL can't meet the checks below, use tippecanoe instead (`brew install tippecanoe`, with `--no-feature-limit --no-tile-size-limit --no-line-simplification` for the regulatory layers). Say so in the docs.
  - Register the file in `catalog.files` (kind `pmtiles`, with sha256 and bytes).
  - Give it a versioned name: `static_<vintage>_<sha8>.pmtiles`, or a `latest.json` pointer, so browsers can cache it for a long time.
- **Feature properties.** Before exporting, list every property that `index.js`, `area.js` and `report.js` read (the `paint` / `filter` / `text-field` expressions, the `POPUP` formatters, the iNaturalist popup, pick-on-map). Make sure each one survives with the same name and type. MVT encodes numbers as int, float or double; dates must stay strings.
- **Serving.** Mount `../Data/pmtiles` read-only into `web` at `/srv/pmtiles` and add `handle_path /pmtiles/* { root * /srv/pmtiles; file_server }` before the API catch-all.
  - Caddy's `file_server` answers Range requests (206), which PMTiles needs.
  - Long cache (`public, max-age=31536000, immutable`) for versioned file names.
  - Same origin, so the CSP doesn't change.
  - Add `Data/pmtiles` to deploy.sh step 6 and to the server compose file.
- **Page.**
  - Load `pmtiles` (the JS library, pinned version) from jsDelivr with an SRI `integrity` hash, like MapLibre and Chart.js. Call `maplibregl.addProtocol('pmtiles', new pmtiles.Protocol().tile)`.
  - Replace the 21 `tiles(src)` sources with one vector source `static` (`url: 'pmtiles://' + O + '/pmtiles/<file>'`), keeping every layer id, `source-layer`, paint, filter and minzoom/maxzoom. The label sources (`L-<src>`) also point at it.
  - Keep `tiles()` for `sightings`, `inat_sightings` and `cell_tiles`.
  - Do the same in `report.js` for the report map.
  - The file name comes from a small endpoint or from `/api/health` (add a `pmtiles` field), so the page never hard-codes a vintage.
- **Martin.** Remove the 21 static views from the `tiles` schema list in `sql/03_dashboard.sql` only after the page no longer uses them. Keep the views the page still needs.
  - That changes the database, so the next deploy restores it (a few minutes of downtime). Doing it in a separate, later commit is fine.

**Checks:**
- **Inside `s37`, per layer:**
  - Every feature id in PostGIS appears in the PMTiles at the layer's maximum zoom (decode the tiles that cover each table's extent with GDAL's MVT/PMTiles reader, collect the ids, compare sets). No id is missing or extra.
  - Every property listed above is present.
  - At the lowest zoom of each layer, no tile that has features in PostGIS is empty.
  - The regulatory boundaries (SMAs, critical habitat, Canadian zones, DMAs, wind leases, TSS) keep their vertex counts within 1%, or the step reports the simplification.
- **Test A21:** `/pmtiles/<file>` returns 206 for a Range request, the PMTiles header is valid (magic `PMTiles`, version 3), and its metadata lists exactly the 21 layer names.
- **Browser, before and after the change:** screenshots at zoom 4.6, 6.5 and 8.2 (same view, `?month=04`). Then click checks:
  - an SMA popup, a wind lease popup, a DMA popup, the survey-line popup and the iNaturalist popup
  - pick-on-map on Cape Cod Bay SMA (the area analysis must give the same numbers)
  - the overlay presets
  - the report map for `sma:cape-cod-bay`
  - an axe scan
  - a check that the page makes no `/tiles/<static table>/` requests any more (DevTools network log)
- The test suite still passes, and the map key still shows every symbol.

**Docs:** `Documents/DASHBOARD.md` (architecture table and a "PMTiles" section), `Documents/DATABASE.md` (tiles schema), `Documents/HOSTING_OCI.md` (deploy step 6 now copies `Data/stac` and `Data/pmtiles`), `infra/oci/deploy.sh` header comment.

### Not in scope (recorded so they aren't redone)
- **D. COGs from object storage.**
  - TiTiler could read the COGs from an Oracle bucket over HTTPS. But with one server the gain is small, and it means reworking the Caddy rule that only lets TiTiler open `/cogs/…`, which is a security control.
  - Revisit when the data outgrows the server's disk or TiTiler needs to scale out.
- **E. Zarr.**
  - PostGIS already answers the per-cell time series (cell popup) in milliseconds; a Zarr cube adds a second source of truth.

---

## The prompt

Copy everything inside the fence into a new Claude Code session opened on `RightWhale.code-workspace`.

```text
You are continuing work on Steve Conklin's RightWhale project: the North Atlantic Right Whale Exposure Explorer, a
practice analysis for a job portfolio. Repository: ~/Documents/ConklinGeospatial/Projects/RightWhale (private GitHub
stephenconklin/rightwhale, branch main). Live site: https://rightwhale.conklingeospatial.com (Oracle Cloud Arm server).

TASK
Implement the cloud-native formats plan in Documents/CLOUD_NATIVE_PLAN.md, workstreams A (STAC catalog of the COGs),
B (GeoParquet in the area data download) and C (PMTiles for the static vector overlays), in that order. Do NOT do
D (COGs from object storage) or E (Zarr). Read these first, completely: Documents/CLOUD_NATIVE_PLAN.md,
Documents/ROADMAP.md, Documents/DASHBOARD.md, Documents/DATABASE.md, Documents/HOSTING_OCI.md,
Documents/AREA_ANALYSIS.md (the "Data bundle" part), infra/Caddyfile, infra/docker-compose.yml,
infra/docker-compose.server.yml, infra/oci/deploy.sh, Scripts/pipeline/run_all.py, Scripts/pipeline/s31_cogs.py,
Scripts/tests/run_area_checks.sh, Scripts/tests/test_area_api.py. Then re-check the plan's "Facts" section against the
code and the running stack, and tell me in a few lines anything that has changed before you start building.

WORKING RULES (security and process; these are not optional)
- Plan first: for each workstream, write a short plan (files to change, checks), then build. Use a task list.
- Never print, copy or commit secrets: infra/.env, infra/pg_service.conf and passwords stay where they are and
  git-ignored. Database access only as the plan shows (docker exec … psql with the container's own env).
- Keep every security control: the Content-Security-Policy (no inline scripts; third-party scripts only from
  cdn.jsdelivr.net with an SRI integrity hash), Caddy's route order and blocked routes (/tiles/catalog 404, /cog/*
  only the tile route), services bound to 127.0.0.1 on the Mac, the read-only database role, rate limits. New routes
  go before the API catch-all and are read-only file_server routes with explicit roots.
- Do not expose raw COG downloads (plan A, option 2) without asking me first.
- Git: small, signed commits (GPG signing stays on; never use --no-gpg-sign), one or more per workstream, pushed to
  origin main when its checks pass. Never force-push. Never commit Data/ (it is git-ignored).
- Deleting files in the project folder: don't. Move anything obsolete into _to_delete/ and tell me.
- Deploying to the live site (infra/oci/deploy.sh) needs my explicit go-ahead in this session each time. When I give
  it: run --dry-run first and show me the summary; use --no-db when the database has not changed (the test suite
  re-runs s35, which changes the fingerprint without changing values); a deploy that removes Martin views changes the
  database and restores it (a few minutes of downtime): say so before running it.
- Never weaken a test to make it pass. If a check fails, find out why, fix the cause, and tell me what it was.
- Use QGIS's Python (Scripts/tests/py.sh, Scripts/pipeline/rw.sh --steps sNN; both are zsh) for pipeline work, so
  GDAL, pyarrow and geopandas match the pipeline. Install nothing into QGIS's Python; one-off tools run in throwaway
  Docker containers (e.g. stac-validator), or ask me before a brew install (tippecanoe is the PMTiles fallback).
- After any change under infra/api, rebuild: cd infra && docker compose --profile dashboard up -d --build api.
  After Caddyfile or compose changes: docker compose --profile dashboard up -d (Caddy reads a single-file bind mount;
  if it does not pick up an edited Caddyfile, recreate the web container, as deploy.sh does).

VERIFICATION (each workstream, before its commit)
1. The checks listed for it in the plan (pipeline self-checks, new API tests A19 STAC / A20 GeoParquet / A21 PMTiles,
   numbers identical to the existing outputs).
2. zsh Scripts/tests/run_area_checks.sh > a log file; read the summary: engine 38/0, s35 98 areas / 0 failed, API all
   pass (18 + the new ones). It takes about 5 minutes.
3. In a browser (headless Chrome via the DevTools protocol is fine): the dashboard loads with no console errors; for C,
   before/after screenshots at zoom 4.6, 6.5 and 8.2 with ?month=04, the popups, pick-on-map on Cape Cod Bay SMA,
   presets, the report map, and an axe-core scan with no serious or critical issues. Show me the screenshots.
4. Run the relevant Python and JS through a syntax check (node --check for the static JS).

DOCUMENTATION (each workstream)
- Update the documents the plan names, Documents/ROADMAP.md item 9 (status per workstream), and today's work log
  (Documents/WORKLOG_<date>.md, a table row per step: time, request, what was done, checks). Keep the existing style:
  plain American English, short sentences, numbers with their units.
- If the claude.ai Project copy of the roadmap is reachable from this session, sync Documents/ROADMAP.md to it;
  otherwise say so and I will sync it.

WHEN DONE
Give me a short summary per workstream: what changed, the check results, anything you could not do and why, the
commits, and whether the live site still needs a deploy (and whether that deploy restores the database).
```

---

## Status
- 2026-12-08: plan written and checked against the code and the running stack. Not started.
