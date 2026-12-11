# Cloud-native formats: plan and session prompt

Written 2026-12-08 and revised the same day after a second review against the code and the running stack. ROADMAP item 9.

**Goal:** serve and publish the project's data in cloud-native geospatial formats where they help, without changing any result or weakening the security hardening:

- **0. Static publishing and caching:** shared serving for everything below (including public COG downloads), plus cache headers on the tiles already served.
- **L. Licenses and credits:** one tracked source list with the license and the required credit for every source, used by the map, the report, the ZIP, STAC and the Parquet files.
- **A. STAC:** a catalog of the 324 COGs, with working download links.
- **R. COG downloads in the report, the PDF and the ZIP:** the COGs behind what the report shows.
- **C. PMTiles:** the 21 static vector overlays from one file. This is the largest runtime gain.
- **B. GeoParquet:** bulk, analysis-ready tables (the 5 km grid, the ready-made areas, the sightings).

Order: **0 → L → A → R → C → B**. Each ships on its own. COGs read from object storage (D) and Zarr (E) stay out of scope.

**How to use this file:** open `RightWhale.code-workspace` in VS Code, start a new Claude Code session at **high effort** (see "Effort" below) and paste the prompt from "The prompt" below. The repository's `CLAUDE.md` gives the session the commands and the rules. The work takes several sessions: when a session ends partway, start the next one with the same prompt. The ROADMAP item 9 status column shows where to resume.

## Decisions (Steve, 2026-12-08)
1. **Licenses:** every source's license will be complied with, so everything is served: the COGs, the GeoParquet files and the STAC catalog. Any compliance change (credits, notices, per-record licenses) is part of the work (workstream L).
2. **COG downloads:** yes. The COGs are downloadable on their own and as part of the area report, its printed PDF and the data ZIP (R).
3. **Timing:** there's plenty of time before the presentation, so all six workstreams get done.
4. **Commits:** commit (signed) as each piece passes its checks.

## Effort
Use **high** effort for the implementation sessions. This work touches security controls (Caddy routes, CSP, SRI) and must keep many files consistent: page layers, tile properties, the report, the ZIP and deploy. It has detailed checks to read and act on, and the license work needs careful reading of each provider's terms. Those are the cases where high effort's extra checking pays. Medium is enough only for a narrow follow-up with a clear fix (for example a doc correction or one failing check).

---

## What changed in the revision (2026-12-08)
| Change | Why |
|---|---|
| **New workstream 0:** one read-only `Data/public/` mount, one Caddy route group, one deploy rsync line, and cache headers on the existing `/tiles/*` and `/cog/tiles/*` routes | The first version built the mount, route, rsync and checks separately for STAC and for PMTiles. Doing it once means one security review. Martin sends no `Cache-Control` today, so every tile view goes back to PostGIS, and the planned Cloudflare proxy caches nothing without these headers |
| **C before B** | C removes the most work at run time. The start view (12 default overlays, land, 2 boundary sources and the label sources) asks Martin for up to about 19 vector tiles per tile position, each one a PostGIS query. One PMTiles source makes that one cacheable Range request |
| **B redefined:** bulk GeoParquet files (the grid, the ready-made areas) instead of Parquet copies inside the area download zip | The area zip holds 12-row tables, so Parquet adds nothing there. It would also have put pyarrow (about 40 MB, an extra arm64 dependency) into the API image. Bulk files are where GeoParquet pays: the grid is 14.8 M values (2.1 GB in PostGIS), and as one wide GeoParquet it's tens of MB that QGIS, geopandas or DuckDB can query over HTTP. They're built with the pipeline's Python, so the API doesn't change |
| **STAC: a root catalog over vintages, self-contained relative links, STAC 1.1** | The first version put the vintage in the Caddyfile root (`/srv/stac/<vintage>`), which meant a Caddyfile edit every data refresh. Relative links make the same files work at :8080 and on the domain |
| **C checks compare with what Martin serves today** | "Vertex counts within 1%" can't hold at low zooms: Martin's `ST_AsMVTGeom` also quantizes to the tile grid. The real baseline is today's tiles, plus geometric fidelity against PostGIS at the maximum zoom |
| **Martin's static views are dropped with the next data reload, not in their own deploy** | Dropping them changes the database, and a deploy then restores it: a few minutes of downtime for no user-visible gain. Unused read-only views cost nothing in the meantime |
| **`run_all` dependency rule extended** to the new steps | s36 (STAC) must follow s31 (COGs), and s37/s38 must follow s34. Otherwise a reload leaves stale catalogs |
| **Facts corrected** | `docker-compose.server.yml` doesn't override `web` volumes, so the new mount goes in the base file only. DuckDB 2.0.0 *is* in QGIS's Python (only the CLI is missing). There is now a `CLAUDE.md` |
| **After Steve's decisions:** new workstream L (licenses and credits), new workstream R (COG downloads in the report, PDF and ZIP), public `/cogs/` route in 0, sightings added to B, everything served | Decisions 1 and 2. L runs before anything new is published, so every new download carries its credits from the start. R uses the route from 0, the credits from L and the STAC links from A, so it follows them |

---

## Facts the plan relies on (checked 2026-12-08)

### Repository and runtime
- **Repository:** `~/Documents/ConklinGeospatial/Projects/GITHub/RightWhale`, private GitHub `stephenconklin/rightwhale`, branch `main`.
  - Commits are GPG-signed.
  - `Data/` is git-ignored.
  - `CLAUDE.md` (added 2026-12-08) has the commands and rules.
- **Python:** the pipeline and the tests run with QGIS's bundled Python 3.12 through `Scripts/tests/py.sh` and `Scripts/pipeline/rw.sh --steps sNN` (both zsh). It has:
  - GDAL 3.13.3, with the `PMTiles`, `MVT`, `Parquet`, `FlatGeobuf` and `COG` drivers
  - `pyarrow` 26.0.1, `geopandas` 1.2.0, `rasterio` 1.5.2 and `duckdb` 2.0.0
  - not `pystac` or `rio_cogeo`
- **Homebrew tools:** `ogr2ogr`, `gdalinfo`, `gh`, `docker`, `code`.
- **Not installed:** `tippecanoe`, `pmtiles` CLI, `duckdb` CLI, `rio`.

### Pipeline
- Order: `STEPS` in `Scripts/pipeline/run_all.py`. The last steps are s30–s35; `s36`–`s39` are free.
- When s30 runs (not in verify mode), `run_all` adds s32, s34 and s35. Steps checked by other means are in `NO_COMPARE`.
- `s31_cogs.py` writes COGs with DEFLATE, a predictor, `BLOCKSIZE=512` and `OVERVIEWS=AUTO`. It checks `LAYOUT=COG` and registers each file in `catalog.files` (kind `cog`).

### Database
- `grid.layer`: 363 rows, 99 variables, current vintage. Columns: `layer_id, variable, period, vintage, units, source_path, run_id, n_cells, sum_value`.
- `grid.cell`: 408 × 518 = 211,344 cells, about 45,000 `in_model` and 155,800 `ocean`. `grid.cell_value`: 33.8 M rows (cells `in_model OR ocean`, since 2026-12-08), database 3.4 GB.
- `catalog.files`: `file_id, run_id, path, kind, theme, variable, period, vintage, crs, units, bands, bytes, sha256, footprint, loaded_as, created`.
- Vintage: `ais2025_duke12.2_glorys2026-09_obis2026-12-04`. Read it from `/api/health` or `grid.current_vintage()`.
- COGs: `Data/cogs/<vintage>/…`, 324 files, 1.1 GB.

### Dashboard stack and caching (measured on the running stack)
- Caddy routes, in order:
  1. `/tiles/catalog` → 404
  2. `/tiles/*` → Martin
  3. `/cog/tiles/WebMercatorQuad/*` with a single `url=/cogs/…` → TiTiler
  4. any other `/cog/*` → 403
  5. everything else → API
  - There is no static file route. `encode gzip` applies site-wide.
- **Cache headers today:**
  - Martin tiles: an `ETag` only, no `Cache-Control`, so browsers revalidate and Martin re-queries PostGIS.
  - TiTiler tiles: `Cache-Control: public, max-age=3600`. Their URLs contain the vintage, so they could be cached far longer.
  - API: `no-cache` on `.js`/`.html`.
- **Compose:** the `web` service mounts only `./Caddyfile`. `docker-compose.server.yml` overrides `db` volumes and `web` ports, but **not** `web` volumes (Compose merges them), so a new `web` mount goes in `docker-compose.yml` only.
- CSP: `default-src 'self'; script-src 'self' https://cdn.jsdelivr.net; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; worker-src 'self' blob:; child-src blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`.

### Vector tile sources
- `sql/03_dashboard.sql` (about line 300) builds `tiles.<name>` views for 23 tables:
  - land and boundaries: `ref_land_ne10m, ref_states_provinces_lines_ne10m, ref_country_boundary_ne10m, ref_us_eez_maritime_boundaries, ref_depth_contours`
  - regulatory and ocean use: `narw_critical_habitat_us_ca, speed_zones_us_sma, speed_zones_ca_tc_2026, boston_tss_corridors, wind_leases_boem, shipping_regs_enc, speed_zones_us_dma_snapshot, speed_zones_us_proposed_2022`
  - science: `dfo_2025_important_habitat_digitized, duke_model_footprint_jja, nefsc_aerial_survey_lines, undersea_shapes`
  - sightings (**dynamic, stay on Martin**): `sightings, inat_sightings`
  - labels: `label_places, label_states, label_undersea, label_zones`
- **Size of the 21 static sources:** about 18 MB of geometry and 1.1 M vertices in total. The largest are `ref_depth_contours` (224 k vertices), `speed_zones_us_proposed_2022` (228 k), `wind_leases_boem` (207 k), `speed_zones_us_sma` (120 k), `shipping_regs_enc` (117 k) and `ref_land_ne10m` (110 k). One PMTiles file is the right size.
- **How `infra/api/static/index.js` uses them:**
  - `tiles(path)` returns `/tiles/<name>/{z}/{x}/{y}`.
  - Each overlay in `OVERLAYS` is its own source (`maxzoom: 12`). `land`, `stl` and `cbl` have `maxzoom: 10`.
  - Labels come from separate `L-<src>` sources (`lbl()`), so a layer drawn with labels is fetched twice.
  - The MapLibre `source-layer` is the table name.
  - The page uses no feature ids (`promoteId` or feature-state).
  - 12 overlays are visible by default.
- **Other readers:** `report.js` draws critical habitat, SMAs, wind leases and `label_places` from the same tiles. `area.js` (pick-on-map) and the popups read feature properties.
- **Must stay on Martin:** `sightings` and `inat_sightings` (they change with every OBIS and iNaturalist load, and the month slider filters them) and `grid.cell_tiles`.

### Deploy and tests
- **Deploy:** `infra/oci/deploy.sh [--dry-run] [--no-db] [--no-data]` (bash) deploys `origin/main`.
  - Step 6 rsyncs **only** `Data/cogs`. It runs before step 8 (`compose up`), so new data is on the server before new code goes live.
  - The database is restored only when its fingerprint changes (last ok load, area catalog time, grid layer count).
- **Tests:** `zsh Scripts/tests/run_area_checks.sh` runs the engine tests (38), s35 (98 areas), the API rebuild and the API tests (A1–A18). About 5 minutes; write its output to a log file.
- **Browser checks:** earlier sessions used headless Chrome over the DevTools protocol for screenshots and an axe-core scan.

---

## Workstreams

### 0. Static publishing and caching (about 1–2 hours; ships first)

**Goal.** One place for every static, publishable file, served read-only by Caddy, plus public COG downloads (decision 2). Also, cache headers so browsers (and later Cloudflare) stop re-requesting unchanged tiles. Nothing on the page changes.

**Design:**
- **Folder:** `Data/public/` with `stac/`, `pmtiles/` and `parquet/` (git-ignored like the rest of `Data/`). Pipeline steps write there. Nothing is hand-copied.
- **Compose:** add `../Data/public:/srv/public:ro` to `web` in `docker-compose.yml`. The server file merges it.
- **Caddy:** add one route group inside `route`, after the `/cog/*` block and before the API catch-all:
  ```
  @public path /stac/* /pmtiles/* /parquet/*
  handle @public {
      root * /srv/public          # paths are not stripped: /stac/x.json -> /srv/public/stac/x.json
      file_server {
          hide .*                 # no dotfiles; no `browse`, so a directory is a 404
      }
  }
  ```
- **COG downloads:** add `../Data/cogs:/srv/cogs:ro` to `web` (`deploy.sh` already copies `Data/cogs`), and a second read-only route next to `@public`:
  ```
  handle /cogs/* {
      root * /srv                 # /cogs/<vintage>/<path>.tif -> /srv/cogs/<vintage>/<path>.tif
      file_server {
          hide .* *.aux.xml
      }
  }
  ```
  - `/cogs/` (served files) is a different prefix from `/cog/` (TiTiler). Keep the TiTiler matcher and the `/cog/*` 403 exactly as they are.
  - Only `.tif` files are under the mount. Range requests let QGIS, GDAL and rasterio read a COG in place (`/vsicurl/https://…/cogs/…`) without downloading all of it.
- **Cache headers**, added with path matchers in the existing `header` block:

  | Path | `Cache-Control` | CORS | Why |
  |---|---|---|---|
  | `/tiles/*` | `public, max-age=3600` | none | Martin's static views change only with a reload, and the sightings only with an OBIS load |
  | `/cog/tiles/*` | `public, max-age=86400` (override TiTiler's 3600) | none | the URL contains the vintage |
  | `/pmtiles/*`, `/parquet/*` | `public, max-age=31536000, immutable` | `/parquet/*` only: `Access-Control-Allow-Origin: *` | file names carry a content hash or vintage. The CORS header is read-only and lets DuckDB-WASM and STAC Browser read the files |
  | `/stac/*` | `public, max-age=300` | `Access-Control-Allow-Origin: *` | |
  | `/cogs/*` | `public, max-age=86400` | `Access-Control-Allow-Origin: *` | the path contains the vintage, but s31 can rebuild a file within a vintage (FORCE), so one day rather than a year |
- **Overriding TiTiler's header:** TiTiler sets its own `Cache-Control`, so set the override as `header_down Cache-Control …` in its `reverse_proxy`, or as a deferred header (`>Cache-Control`). A plain `header` would lose to the upstream value. Check the response with curl.
- **Range requests and compression:** `.pmtiles` and `.parquet` must not be gzip-encoded, because PMTiles and Parquet readers need exact byte ranges. Check that Caddy's default `encode` content-type list skips them (served as `application/octet-stream`). If it doesn't, exclude `/pmtiles/*` and `/parquet/*` from `encode`. `.json` should still be gzipped.
- **Deploy:** in `deploy.sh` step 6, rsync `Data/public/` next to `Data/cogs/`: incremental, nothing deleted without `--delete-data`, and still before `compose up`. Add it to the dry-run summary.

**Checks (new API test A19):**
- `/stac/`, `/pmtiles/`, `/parquet/`, `/cogs/` and `/cogs/<vintage>/` (directories) return 404.
- A COG under `/cogs/` returns 200, and a Range read of its header returns 206. GDAL opens it over `/vsicurl/` and reads the same values as the local file.
- `/cog/info` and any other TiTiler path except tiles still return 403.
- A dotfile returns 404, and a path with `..` doesn't escape the root.
- A small test file under each prefix returns 200.
- A `Range: bytes=0-99` request returns 206 with `Content-Range` and no `Content-Encoding`.
- Every path gets the `Cache-Control` and CORS headers in the table above.
- `/tiles/…` and `/cog/tiles/…` carry the new `Cache-Control`.
- The full test suite still passes.

**Docs:** `DASHBOARD.md` (architecture table: the `web` route and headers), `HOSTING_OCI.md` (deploy step 6), and the `deploy.sh` header comment. In ROADMAP 6.4 (Cloudflare), note that `.pmtiles`, `.parquet` and `.json` need a Cache Rule, because Cloudflare doesn't cache those extensions by default.

### L. Licenses and credits (about half a session; before anything new is published)

**Goal.** Every source's license is checked against the provider's own terms and recorded once. Every place that shows or hands out data carries the credits and notices those terms require: the dashboard map, the About tab, the area report and its PDF, the data ZIP, STAC and the Parquet files.

**Design:**
- **Check each license at the source.** `Documents/DATA_SOURCES.md` (36 rows, a "License / use" column) is the starting point, not the authority. For each row, read the provider's current terms page and record:
  - the license, as an SPDX id where one exists (`CC-BY-4.0`, `CC0-1.0`, `OGL-Canada-2.0`, public domain as `other` plus a note)
  - the exact credit text or citation the terms require, and the DOI
  - any condition: no-derivatives, non-commercial, share-alike, a "not for navigation" notice, "unofficial" for hand-digitized layers
  - the URL of the terms
  - Fill the blank cells (for example D12, undersea feature names). Sources that need particular care:
    - Duke MGEL model: CC BY 4.0, cite Roberts et al. 2024.
    - Copernicus Marine (GLORYS): the license's required attribution statement.
    - GEBCO: the citation with DOI.
    - Government of Canada sources (DFO, Transport Canada): the Open Government Licence – Canada attribution statement.
    - Marine Regions: CC BY.
    - OBIS: the license and citation of each dataset behind the records.
    - iNaturalist: each record's own license and observer. Records without a reusable license are already filtered out (code review API-05); check that still holds and that CC BY-NC records are flagged as non-commercial.
    - NOAA ENC: "not for navigation".
    - DFO 2025 habitat: hand-digitized from a report figure. Check the report's terms and keep it labeled unofficial.
- **One tracked source list:** `Scripts/pipeline/sources.csv` (id, name, provider, license_spdx, license_url, credit, doi, notes, and the layers, variables and COG themes each source feeds).
  - A pipeline step loads it into `catalog.sources`. Add it to s34, which already runs after every reload.
  - The API serves it at `/api/sources`.
  - Everything below reads from that table, so a credit is never typed twice.
- **The project's own derived data** (risk grids, indices, SDM, area results): license it **CC BY 4.0**, credit "Conklin Geospatial", and list its upstream sources.
  - This fits the sources' terms as recorded so far (CC BY, OGL-Canada, public domain).
  - If any source turns out to need different terms (for example non-commercial or share-alike), stop and tell Steve before choosing.
  - Sightings keep each record's own license and aren't relicensed.
- **Where credits appear:**
  - **Map:** set `attribution` on every MapLibre source (grid COG and cell tiles, each overlay, the hillshade). Turn on a compact attribution control, so the credits shown follow the visible layers. Do the same on the report map.
  - **About tab:** a "Sources and licenses" table from `/api/sources`, and the project's own license.
  - **Report page and printed PDF:** a "Sources and licenses" section listing only the sources behind what the report shows. The print CSS must keep it on paper.
  - **ZIP:** `LICENSES.txt` (each source's license, credit and terms URL, plus the project license). Generate the `Sources` lines in `README.txt` and `summary.txt` from the table.
  - **STAC and Parquet:** `license` and `providers` per collection (and per item where a source differs); Parquet file metadata (`license`, `credit` keys). These are used by A and B.
- Record the checks in `DATA_SOURCES.md` (a "checked 2026-12-xx" column) and in `QA_LOG.md`.

**Checks (new test A23):**
- Every row in `catalog.sources` has a license, a credit and a terms URL.
- Every grid variable, overlay and COG theme maps to at least one source.
- `/api/sources` returns the table.
- The ZIP for a ready-made area and for a drawn area contains `LICENSES.txt` naming every source in its `Sources` list.
- The report HTML contains the "Sources and licenses" section.
- In the browser, the attribution control changes when an overlay is switched on.
- The full test suite still passes.

**Docs:** `DATA_SOURCES.md` (the license audit), `DASHBOARD.md` (credits), `AREA_ANALYSIS.md` ("Data bundle"), `METHODS.md` (the project license).

### A. STAC catalog of the COGs (about half a session)

**Goal.** A static STAC catalog that describes every COG: what it is, its units, period, vintage, footprint and checksum, and how to view it as tiles. It's served at `/stac/catalog.json` and linked from the About tab.

**Design:**
- **New step `s36_stac.py`**, after s35. Add it to the `run_all` rule: it also runs whenever s30 or s31 runs. Add it to `NO_COMPARE` (it is checked by its own tests).
- **Inputs:** `catalog.files` (kind `cog`, current vintage), joined with `grid.layer` for units and period. Nodata and data type are read from each file with GDAL.
- **Layout (self-contained, relative links):**
  - `Data/public/stac/catalog.json`: the root, with one child per vintage folder present.
  - `<vintage>/catalog.json`.
  - One collection per theme (whales, risk, traffic, cumulative, temperature, SDM, covariates, images).
  - One item per COG.
  - Rewrite the root on every run. Older vintage folders stay.
- **Spec:** STAC **1.1.0**. Use core `bands` with the raster extension v2 for `unit`, `nodata` and `data_type`, plus the projection and file extensions:
  - `proj:code` and `proj:wkt2`; the WKT is needed for the custom CetMap SRIDs 910001/910002
  - `file:checksum` (sha256 multihash) and `file:size`
- **Item contents:**
  - `datetime`, or `start_datetime`/`end_datetime`, from the period
  - `bbox` and `geometry` from `footprint`, in WGS 84
  - `rw:variable`, `rw:period` and `rw:vintage`
  - a collection-level `item_assets` and `summaries`
- **Writing:** use the standard library's `json`. Don't install pystac.
- **Asset `href`:** the `data` asset (roles `data`, type `image/tiff; application=geotiff; profile=cloud-optimized`) points at the public download route from workstream 0, `/cogs/<vintage>/<path>`.
  - The href is relative to the item, so the catalog works unchanged on the Mac and on the server.
  - Each item also gets an `xyz` link with the TiTiler tile template.
  - `license` and `providers` come from `catalog.sources` (L).
- **Validation:** run `stac-validator` in a throwaway container:
  `docker run --rm -v "$PWD/Data/public/stac:/stac:ro" python:3.12-slim sh -c "pip install -q stac-validator && stac-validator /stac/catalog.json --recursive"`

**Checks:**
- `s36` itself:
  - the item count equals the `catalog.files` COG count (324) and the count of files on disk
  - every item validates
  - every footprint lies inside the grid extent
  - for one item per collection, the `xyz` link returns 200 for one zoom-5 tile
  - every `data` href resolves to a file that exists, and its size and sha256 match the item (for all 324 files on disk; for a sample of them over HTTP)
  - every collection has `license` and `providers`
- New test **A20:**
  - `/stac/catalog.json` returns 200 with a JSON content type and the CORS header
  - the vintage child and three sample items resolve by following relative links: a monthly density layer, a water-year temperature and the hillshade
  - their tile links return 200
- The full test suite still passes.

**Docs:** a "Data catalog (STAC)" section in `DASHBOARD.md` and `DATABASE.md`, the README data-access paragraph, and an About tab link.

### R. COG downloads in the report, the PDF and the ZIP (about one session)

**Goal (decision 2).** Whoever reads an area result can get the rasters behind it:
- from the report page, as links
- from its printed PDF, as visible URLs
- from the data ZIP, as the files themselves

The dashboard map also offers the COG of the grid layer it shows.

**Which COGs.** "The rasters behind it" means:
- every grid layer (variable × period) the area result was computed from
- the hillshade on the report map
- on the dashboard, the grid layer currently on the map

The area engine already knows which layers it read. Make it return that list in the result (`layers_used`: variable, period, COG path), so the report, the ZIP and the tests all use one list and nothing is guessed in the page.

**Design:**
- **Report page:** a "Data downloads" section with a table (layer, period, units, source and license from L). Each row has a link to the full COG (`/cogs/<vintage>/…`) and to its STAC item (`/stac/…`).
  - The print CSS prints each link's URL after its text (`a[href]::after { content: " " attr(href) }` in the stylesheet, not inline, so the CSP is unchanged). The printed PDF then carries working addresses.
  - Show the full origin in print (`https://rightwhale.conklingeospatial.com/cogs/…`), taken from `location.origin`.
- **ZIP:**
  - a `cogs/` folder with each layer **clipped to the area** (bounding box plus one 5 km cell), in the COG's own CRS and cells (no resampling), with nodata kept
  - `DATA_LINKS.txt`: the full-COG and STAC URLs for every layer, plus how to open a COG in place in QGIS (`/vsicurl/`)
  - The bundle README explains both.
  - **Clipping without adding GDAL to the API image:** the API asks TiTiler for the crop over the internal `tiler` network, which the API is already on: `/cog/bbox/…` or `/cog/feature` with `format=tif`, `dst_crs` set to the COG's CRS, the window's native width and height, and `resampling=nearest`. Caddy still blocks those endpoints from outside.
    - If TiTiler can't return exactly the source cells, use the `rasterio` wheel in the API image instead (check the arm64 wheel and the image size). Say which was used and why.
  - **Size cap:** if the clipped files for an area would exceed 50 MB (the very large areas, such as all modeled waters), the ZIP holds `DATA_LINKS.txt` only, and the README says so. The ZIP is built in memory by 3 API workers on a 12 GB server, so the cap protects the server. Keep the request and rate limits as they are.
- **Dashboard:** in the layer panel, a "Download this layer (COG)" link for the layer on the map (current period), plus its STAC item.
- **Credits:** each download row and `LICENSES.txt` name the source and license of the layer (from L).

**Checks (new test A24):**
- For a ready-made area (Cape Cod Bay SMA) and a drawn polygon:
  - `layers_used` is not empty and every path exists
  - the report HTML has a download link for each layer, and each link returns 200
  - the ZIP's `cogs/` has one file per layer
  - every clipped file's cells equal the full COG's cells in the same window, read locally with GDAL from QGIS's Python (exactly; same CRS, transform and nodata)
  - `DATA_LINKS.txt` lists every layer
- For all modeled waters, the ZIP takes the links-only path and stays under the cap.
- Printed report: print it to PDF in headless Chrome and check the text contains the `/cogs/` URLs and the "Sources and licenses" section.
- The full test suite still passes. Extend A8 and A9 to expect the new ZIP files; don't loosen anything they check today.

**Docs:** `AREA_ANALYSIS.md` ("Data bundle" and the report), `DASHBOARD.md`.

### C. PMTiles for the static vector overlays (one to two sessions)

**Goal.** The 21 static vector sources (all of the list above except `sightings` and `inat_sightings`) come from one PMTiles file served by Caddy from the same origin. Martin keeps the sightings and the grid cells. Map appearance, popups, labels, filters, pick-on-map and the report map don't change.

**Design:**
- **New step `s37_pmtiles.py`**, after s36. It runs whenever s30 or s34 runs, and is in `NO_COMPARE`.
  - It exports the 21 `tiles.*` views (the same SQL Martin serves) to one PMTiles file. Each layer is named after its table, so `source-layer` stays the same.
  - Use GDAL's PMTiles writer from QGIS's Python (`gdal.VectorTranslate(format='PMTiles')`):
    - set per-layer zoom ranges with `CONF`, matching the page (overlays to 12, land and boundaries to 10)
    - raise `MAX_SIZE` and `MAX_FEATURES` so no tile is silently thinned (GDAL's defaults, 500 KB and 200,000 features, can drop features)
    - keep simplification minimal for regulatory layers
  - If GDAL can't pass the checks below, use tippecanoe instead (ask before `brew install tippecanoe`; `--no-feature-limit --no-tile-size-limit` for regulatory layers). Say so in the docs.
  - **Name:** `Data/public/pmtiles/static_<sha8>.pmtiles` (content hash, so it can be cached for a year). Register it in `catalog.files` (kind `pmtiles`, sha256, bytes).
  - Keep the previous file until the deploy after next, so pages that are already open keep working.
- **Feature properties:** first list every property `index.js`, `area.js` and `report.js` read: paint, filter and `text-field` expressions, the `POPUP` formatters, the iNaturalist popup and pick-on-map. Make sure each one survives with the same name and type. Dates stay strings.
- **Page:**
  - Load the `pmtiles` JS library (pinned version) from jsDelivr with an SRI hash. Call `maplibregl.addProtocol('pmtiles', new pmtiles.Protocol().tile)`.
  - Use **one** vector source `static` (`pmtiles://` + the file URL) for all 21 layers.
  - The `L-<src>` label sources for static tables point at it too, which removes the double fetch.
  - Keep every layer id, `source-layer`, paint, filter and min/max zoom. Keep `tiles()` for `sightings`, `inat_sightings` and `cell_tiles`.
  - Make the same change in `report.js`.
  - The file name comes from `/api/health` (a new `pmtiles` field, read from `catalog.files`), so the page never hard-codes it. `index.js` already reads health before adding sources.
- **Martin:** leave the 21 static views in place for now (unused, read-only, harmless). Remove them from the list in `sql/03_dashboard.sql` in the same commit as the next real data reload, so their removal rides on a database restore that happens anyway.

**Checks:**
- **Inside `s37`:**
  - **Same as Martin today:** for a sample of tiles per layer (its extent at the minimum, a middle and the maximum zoom), fetch Martin's tile and decode both with GDAL's MVT reader. Each layer must have the same feature count, the same property names and values, and polygon areas or line lengths within 1% per feature. Record and explain any differences in the step log.
  - **Fidelity at the maximum zoom:** every source feature is present (match by a primary-key property or the MVT id). Regulatory polygons (SMAs, critical habitat, Canadian zones, DMAs, wind leases, TSS) match PostGIS within one tile pixel, by Hausdorff distance and area.
  - **No empty tiles:** at each layer's minimum zoom, no tile that has features in PostGIS is empty.
- **Test A21:**
  - `/pmtiles/<file>` answers a Range request with 206 and no `Content-Encoding`
  - the header is valid (magic `PMTiles`, version 3)
  - the metadata lists exactly the 21 layer names
  - `/api/health` names the same file
- **Browser, before and after:**
  - screenshots at zoom 4.6, 6.5 and 8.2 (same view, `?month=04`)
  - popups: SMA, wind lease, DMA, survey line and iNaturalist
  - pick-on-map on Cape Cod Bay SMA (same numbers)
  - the overlay presets, the report map for `sma:cape-cod-bay`, and the map key
  - an axe scan
  - the network log shows no `/tiles/<static table>/` requests, and the count of tile requests at the start view (before and after; report both numbers)
- The full test suite still passes.

**Docs:** `DASHBOARD.md` (architecture and a "PMTiles" section), `DATABASE.md` (the `tiles` schema: static views kept until the next reload), and `HOSTING_OCI.md`.

### B. GeoParquet: bulk analysis-ready tables (half a session)

**Goal.** Let analysts query the project's results without the dashboard: open them in QGIS 3.36+, geopandas or DuckDB, locally or straight over HTTP with Range requests. The area download zip stays as it is (CSV, GeoJSON, JSON, summary).

**Design:**
- **New step `s38_geoparquet.py`**, after s37. It runs whenever s30 or s35 runs, and is in `NO_COMPARE`.
- **Writing:** use QGIS's Python (`geopandas.to_parquet(schema_version='1.1.0', write_covering_bbox=True, compression='zstd')`, or pyarrow with the `geo` metadata written by the step). The API image doesn't change.
- **Files**, in `Data/public/parquet/<vintage>/`:
  - `grid_<vintage>.parquet`:
    - one row per cell with data (`in_model OR ocean`, about 156,100): `cell_id`, the cell polygon in EPSG:4326 and one float32 column per grid layer (363, named `<variable>__<period>`)
    - rows sorted along a space-filling curve, so the bbox covering column lets readers skip row groups
  - `grid_layers_<vintage>.parquet`: one row per layer (`layer_id`, `variable`, `period`, `units`, `n_cells`, `sum_value`), the data dictionary for the wide file.
  - `areas_<vintage>.parquet`: the 98 ready-made areas with their geometry and headline results from `results.area_catalog`.
  - `sightings_<vintage>.parquet`: the OBIS and iNaturalist records the dashboard shows. Each record carries its own `license`, `rights_holder`/`observer`, `dataset_id`/`citation` and source URL. Only records whose license allows redistribution go in; this is the same filter the map uses (L). CC BY-NC records are kept and flagged.
- **Licenses (from L):** file-level metadata (`license`, `credit`, the sources list), and `LICENSE.txt` next to the files in `Data/public/parquet/<vintage>/`.
- **STAC:** s36 adds a `tables` collection whose items point at these files, using the table extension for columns. If s38 runs after s36, it re-runs the collection part. Keep one writer.
- **Publishing:** served at `/parquet/` (decision 1). `deploy.sh` copies `Data/public/` in full.

**Checks:**
- New test **A22**:
  - read each file with pyarrow, with GDAL's Parquet driver and with DuckDB (all in QGIS's Python)
  - check the `geo` metadata keys (version 1.1.0, `primary_column`, `encoding: WKB`, PROJJSON `crs`, bbox covering)
  - for every layer column, the non-null count and the sum equal `grid.layer.n_cells` and `sum_value` (float32 tolerance)
  - the 98 areas match `results.area_catalog`
  - the sightings count equals the map's licensed records, every row has a license, and no record without a reusable license is present
  - remote read: GDAL `/vsicurl/http://127.0.0.1:8080/parquet/…` with a bbox filter returns the same cells as a local read and fetches far less than the whole file (check the GDAL HTTP byte count)
- The full test suite still passes.
- One manual check: open the grid file in QGIS and style one column.

**Docs:** a "Bulk data (GeoParquet)" section in `DASHBOARD.md` and `METHODS.md` (how to open the files, with a DuckDB and a QGIS example), and the README data-access paragraph.

### Follow-up F. Web Mercator display copies of the grid COGs (planned 2026-12-08; approved by Steve 2026-12-08)

Proposed 2026-12-08 as a short note; this is the full plan, written after a prototype the same day. Steve approved building it on 2026-12-08.

**Why.** After the 2026-12-08 speed fixes (DASHBOARD.md "Raster tile speed": 2 TiTiler workers, year-long caching of versioned tiles, class breaks computed once), the remaining wait at zooms below 7 is TiTiler drawing tiles: about 1.5 s for a new month at the start view, and most of the 5 s first view (69 grid and hillshade tiles). On the server one tile takes about 0.08 s, mostly because TiTiler reprojects the 5 km grid from the CetMap Albers CRS (SRID 910001) into Web Mercator for every tile.

**Goal.** Make the map's low-zoom raster tiles (grid layers below zoom 7, and the hillshade at every zoom) about 3 times
cheaper for TiTiler to draw, by giving it copies already in Web Mercator on the map's tile grid, so it no longer
reprojects every tile. Nothing that users download changes.

**Measured (prototype, 2026-12-08, Mac, throwaway TiTiler 2.5.1 container, 1 worker, 1 CPU; files in the session scratchpad):**

| | today (reprojected per tile) | Web Mercator copy | file |
|---|---|---|---|
| whale density, April (5 km grid, CetMap Albers) | 43 ms per tile with data | 14 ms (copy at zoom 6) | 0.18 MB → 0.45 MB (zoom 6), 0.74 MB (zoom 7); 0.16–0.26 s to write |
| GEBCO hillshade (1 km, range LAEA) | 64 ms per tile | 24 ms (copy at zoom 7, its native resolution) | 44 MB → 57 MB; 8 s to write |

- Rendered density tiles, copy at zoom 6 against today's, zooms 4–6 (45 tiles with data): 21 identical; 0.12% of pixels
  differ on average, at cell edges. Hillshade (bilinear twice): mean difference 4 of 255 grey levels (median 1, 95th
  percentile 17, max 125), about 1.4 levels at the map's 35% opacity.
- On the server a density tile takes about 76 ms today (2 TiTiler workers since 2026-12-08). Expected (not measured): a new
  month at low zoom about 1.5 s → 0.6–0.8 s; TiTiler's share of a first view about 3–4 s → 1–1.5 s.

**Facts (checked 2026-12-08):**
- `Data/cogs/<vintage>/` holds 360 COGs: 303 on the 5 km grid (408 × 518, 93 MB in all) and 57 others (1.08 GB: range-wide
  layers, GLORYS native, the hillshade, source images).
- The map draws a grid layer from the COG `/api/layer_cog` names (`cogs.cog_rel`; multi-band files: band by description);
  the same answer's `path` is also the "Download this layer (COG)" link (`layerDownload` in `index.js`).
- The hillshade: `index.js` builds `/cogs/<vintage>/covariates/gebco2026_hillshade_1km_range_laea.tif`; `report.js` takes
  the hillshade's download `href` from the area result's `layers_used`.
- Things that walk `Data/cogs/<vintage>/` and would pick up anything put inside it: s31 (registration in `catalog.files`,
  its file count), s36 (STAC: every `.tif` on disk), test A24 (its COG list), the COG version token (`app.cog_version`, test
  A19). Hence the copies go beside the vintage folder, not inside it.
- TiTiler mounts all of `Data/cogs` at `/cogs`; Caddy lets TiTiler open any `url=/cogs/…` (no `..`, one `url`): a sibling
  folder needs no mount or security-rule change. `deploy.sh` rsyncs all of `Data/cogs`. Caddy's `/cogs/` download route
  would serve the copies too (harmless: public data; not linked anywhere).

**Design:**
- **Folder:** `Data/cogs/_display/<vintage>/<rel>`, the same `<rel>` as the original (URL `/cogs/_display/<vintage>/<rel>`).
  The leading underscore keeps it apart from vintage names.
- **New pipeline step `s31b_display_cogs.py`**, right after s31 in `STEPS`; `run_all` adds it whenever s30 or s31 runs
  (like s36); in `NO_COMPARE` (own checks).
  - Which files: every COG `/api/layer_cog` can return for the current vintage (each `grid.layer` row through
    `cogs.cog_rel`, distinct files), plus the hillshade (`cogs.HILLSHADE`). Not the source images (chart, Fig. 33).
  - How: `gdal.Translate(format='COG', TILING_SCHEME=GoogleMapsCompatible, ZOOM_LEVEL=6, RESAMPLING=NEAREST,
    COMPRESS=DEFLATE, PREDICTOR=3 for floats, ADD_ALPHA=NO)`, nodata and band descriptions kept. Overview resampling: the
    same rule as s31 (NEAREST for p-values, masks, fractions, class-like; AVERAGE otherwise) unless the prototype tile
    comparison shows NEAREST is closer to today's tiles at zooms 4–5: decide by measurement, record in QA_LOG. Hillshade:
    `ZOOM_LEVEL=7`, BILINEAR, PREDICTOR=2.
  - Rebuilt only when the original is newer than the copy (or FORCE): an unchanged copy keeps its modification time, so
    the COG version token, and the browsers' year-long tile cache, stay valid.
  - Copies whose original no longer exists, or of an older vintage, are moved to `_to_delete/` (never deleted).
  - Not registered in `catalog.files` (they are not data files), so the database does not change: deploys stay `--no-db`.
  - Verification mode: rebuilds into `Data/_verify/cogs_display/<vintage>/` and checks the published copies byte for byte
    (GDAL's COG writer is deterministic: confirm in the prototype; if not, compare values).
- **API (`app.py`):**
  - `/api/layer_cog` adds `display` = `/cogs/_display/<vintage>/<rel>` when that file exists in the mount, else null; `path`
    (download), `stac`, `bidx`, `band` unchanged.
  - `/api/health` adds `hillshade` = the display copy's path if it exists, else the original's.
  - `cog_version` hashes `/cogs/<vintage>` and `/cogs/_display/<vintage>` (so new copies change the tile URLs).
- **Page:** `index.js` grid raster and month prefetch use `c.display || c.path` for tiles; `layerDownload` keeps `c.path`.
  Hillshade from `h.hillshade` (fallback: today's path). `report.js` hillshade tiles from `h.hillshade` (its `layers_used`
  download link stays the original). Without copies (e.g. not yet rsynced) everything falls back to today's COGs.

**Checks:**
- **s31b:** every expected copy exists, is a COG with the GoogleMapsCompatible tiling scheme and EPSG:3857, has the original's
  band count, band descriptions and nodata. **Values:** for every 5 km cell with data in every copied file, the display pixel
  at the cell centre equals the cell's value (exact: at zoom 6 a pixel is at most 2.4 km wide and lies inside one 5 km cell).
  Hillshade: mean absolute difference against the original at sample points within a stated tolerance. Count, time and MB
  written.
- **New API test A25:** `/api/layer_cog` gives `display` for a few layers (a Duke month, a multi-band traffic band, a
  temperature water year) and the file answers; `/api/health` `hillshade` is the display copy; rendered TiTiler tiles of the
  copy against the original at zooms 4–6: at least 99% of pixels identical per tile (cell edges only); the download `path`
  is still the original (A24 unchanged); the COG version token in A19 covers `_display`.
- **Browser (headless Chrome):** the C before/after screenshot set, popups, presets, pick-on-map, report map, axe; pixel diff
  against today (expect only cell-edge and faint hillshade differences; look at them).
- **Timing:** the TiTiler benchmark on the Mac and on the server (one at a time, 32 at once), and the live page timing
  (start view, month changes) before and after the deploy, in the work log.
- `zsh Scripts/tests/run_area_checks.sh`: engine 38/0, s35 98/0, API all pass; s31b in verification mode: byte-identical.

**Costs:** about 140 MB of copies on the 5 km grid at zoom 6 plus 57 MB for the hillshade (about 0.2 GB beside 1.1 GB);
1–1.5 minutes added to a pipeline run that includes s31 (twice that in verification mode); the first deploy after the
build uploads about 0.2 GB once, later deploys only changed copies; browsers fetch each tile once more after that deploy.

**Docs:** DASHBOARD.md ("Raster tile speed": the copies and the numbers; the titiler row), README.md (s31b row, run order,
data layout), DATABASE.md (steps table), HOSTING_OCI.md (data size), CLAUDE.md (step coupling: s31b after s30 or s31; the
`_display` folder in the request path), ROADMAP.md item 9 row F, CLOUD_NATIVE_PLAN.md (this section and Status), QA_LOG.md
(the overview-resampling decision and any problem found), today's work log.

**Order of work:**
1. Wait until workstream B is committed, pushed and (if Steve wants) deployed; `git pull`; working tree clean.
2. Prototype the open choices on one Duke month, one multi-band file and the hillshade: overview resampling, byte-for-byte
   determinism, the cell-centre value check. Measure before building.
3. Before captures: browser screenshot set, the Mac TiTiler benchmark, the live page timing.
4. Build s31b, run_all rule, API, page, tests; run s31b real, then verify.
5. Checks above; docs; signed commit; push.
6. Deploy only with Steve's go-ahead: `--dry-run --no-db`, then the real run; live timing after.

**As built (2026-12-08).** The plan held, with these changes, all found by the prototype and the checks (QA_LOG.md, 2026-12-08):
- **Base zoom 7, not 6.** With zoom 6, TiTiler upsamples the copy for the zoom-7 tiles the map asks for between zoom 6.5 and 7, and the worst of those tiles was 91% identical to today's. Zoom 7 costs twice the disk.
- **No overview resampling at all** (the open choice NEAREST/AVERAGE): both left the AIS tiles at zooms 4–5 only 88–91% identical. Every level of a copy is instead filled map tile by map tile, each tile warped from the original on its own bounds exactly as TiTiler warps it. Whole-level warps were not enough: GDAL chooses the original's overview per warp, and for the 1 km hillshade that choice depends on the tile's latitude. A25's tiles are now 100.00% identical at zooms 5–7.
- **Own extent:** GDAL's COG writer (`TILING_SCHEME`) cut off a corner sliver of the 5 km grid (1–14 pixels in 3 tiles); s31b takes the extent from every edge pixel of the original. The copy is then written by the COG driver with `TILING_SCHEME` and `OVERVIEWS=FORCE_USE_EXISTING`, which keeps the levels and records the scheme.
- **Hillshade nearest, not bilinear:** nearest is what TiTiler drew; the bilinear prototype differed by 4.6 grey levels on average.
- **Worker processes:** the per-tile warps (about 55,000) hold Python's GIL, so s31b runs `build`/`check` from a small module (`display_cogs.py`) in 7 processes: about 4 minutes for all copies (threads: 8 minutes). The plan expected 1–1.5 minutes.
- **Size:** 730 MB, not about 0.2 GB (zoom 7, and the temperature fields compress poorly).
- **Facts corrected:** 13 of the 303 grid COGs have no nodata value (the 12 six-band AIS speed files and the SMA fraction; 0 means no traffic). Their copies keep that; outside the grid the copy holds 0, which the page's sequential colormap draws transparent, as before. The page also draws two other COGs through TiTiler that the plan did not list (the p-value masks, at every zoom, and the source images); they keep the originals.
- Known small differences, recorded rather than fitted: the hillshade at zooms 5–6, where TiTiler's GDAL 3.12 and the pipeline's GDAL 3.13 pick different overviews of the original for some tiles, and the multi-band AIS files at zooms 3–4 (1–2% of pixels, from TiTiler's approximate per-tile reprojection).

**Session prompt (paste into a new Claude Code session on `RightWhale.code-workspace`, after B is done):**

```text
Continue Steve Conklin's RightWhale project. CLAUDE.md has the commands, architecture and rules: follow them.
TASK: build follow-up F, Web Mercator display copies of the grid COGs, exactly as planned in
Documents/CLOUD_NATIVE_PLAN.md, section "Proposed follow-up: F" (if that section is still the short proposal, the full plan
is in /private/tmp/claude-501/s/188759088052/scratchpad/F_display_cogs_plan.md: copy it into the plan first and commit).
Steve approved building it (2026-12-08). Read first: the F section, DASHBOARD.md "Raster tile speed", Scripts/pipeline/s31_cogs.py,
s36_stac.py, run_all.py, infra/api/cogs.py, app.py (layer_cog, health, cog_version), static/index.js (applyLayer,
prefetchNext, layerDownload, hillshade), static/report.js, Scripts/tests/test_area_api.py (A19, A24). Re-check the plan's
facts against the code and say what changed. Follow its "Order of work": prototype the open choices first, measure before
and after, keep everything that users download unchanged, no database change. Deploy only with my go-ahead in the session
(--dry-run --no-db first). Docs as the plan lists. Summarize with the before/after timings.
```

### Not in scope (recorded so they aren't redone)
- **D. COGs from object storage.** With one server the gain is small, and it means reworking the Caddy rule that lets TiTiler open only `/cogs/…`, which is a security control.
  - Users get the same benefit from the COG downloads served by this server (workstream 0).
  - Revisit object storage when the data outgrows the server's disk or TiTiler needs to scale out.
- **E. Zarr.** PostGIS already answers the per-cell time series (cell popup) in milliseconds. A Zarr cube would add a second source of truth. The wide grid GeoParquet (B) covers bulk analysis.
- **Parquet inside the area download zip.** Those tables are 12 to about 100 rows, so CSV serves them. It would add pyarrow to the API image.

---

## The prompt

Copy everything inside the fence into a new Claude Code session opened on `RightWhale.code-workspace`.

```text
You are continuing work on Steve Conklin's RightWhale project (North Atlantic Right Whale Exposure Explorer). CLAUDE.md
in the repository root has the commands, the architecture and the working rules: follow it.

TASK
Implement Documents/CLOUD_NATIVE_PLAN.md, workstreams in this order: 0 (static publishing, COG downloads, caching),
L (licenses and credits), A (STAC), R (COG downloads in the report, PDF and ZIP), C (PMTiles), B (GeoParquet bulk
tables). The plan's "Decisions" section is settled: everything is served, all licenses are complied with. Do NOT do
D (object storage), E (Zarr) or F (Web Mercator display COGs: a proposed follow-up that needs Steve's go-ahead), and
do not add Parquet to the area download zip. If ROADMAP item 9 shows some
workstreams done, continue with the first one not done.
Read first, completely: Documents/CLOUD_NATIVE_PLAN.md, Documents/ROADMAP.md, Documents/DASHBOARD.md,
Documents/DATABASE.md, Documents/HOSTING_OCI.md, Documents/DATA_SOURCES.md, Documents/AREA_ANALYSIS.md ("Data
bundle"), infra/Caddyfile, infra/docker-compose.yml, infra/docker-compose.server.yml, infra/oci/deploy.sh,
Scripts/pipeline/run_all.py, Scripts/pipeline/s31_cogs.py, Scripts/tests/run_area_checks.sh,
Scripts/tests/test_area_api.py, infra/api/area_analysis.py (bundle_files), and for L, R and C also
infra/api/static/index.js, report.js and report.html. Then re-check the plan's "Facts" section against the code and
the running stack and tell me in a few lines what has changed before you build.

RULES FOR THIS WORK (in addition to CLAUDE.md)
- Plan each workstream briefly (files, checks), keep a task list, then build. Each workstream ships on its own: its
  checks pass, it is committed (signed) and pushed before the next one starts.
- New Caddy routes: read-only file_server, explicit root, no browse, before the API catch-all; keep every existing
  route, block and header. New third-party JS (pmtiles) only from cdn.jsdelivr.net, pinned, with an SRI hash.
- Licenses (L): check every license on the provider's own terms page (web), not from memory or from DATA_SOURCES.md
  alone; quote the required credit text exactly. If any source's terms conflict with serving it, or with CC BY 4.0
  for the project's derived data, stop and tell me before building on it.
- The /cogs/ download route serves the COG folder read-only; TiTiler's own routes stay locked exactly as now.
- Do not drop Martin's static views in this work (plan C: they go with the next data reload).
- Deploying (infra/oci/deploy.sh) needs my explicit go-ahead in this session each time: --dry-run first and show me
  the summary; --no-db unless the database really changed. None of these workstreams should need a database restore:
  if one does, stop and tell me why.
- One-off tools (stac-validator) run in throwaway Docker containers; ask before any brew install (tippecanoe is the
  PMTiles fallback).

VERIFICATION (each workstream, before its commit)
1. The checks the plan lists for it, including the new API tests (A19 publishing, A23 licenses, A20 STAC, A24
   downloads, A21 PMTiles, A22 GeoParquet).
2. zsh Scripts/tests/run_area_checks.sh > Data/_verify/area_checks_<workstream>.log 2>&1; read the summary (engine
   38/0, s35 98 areas / 0 failed, API all pass).
3. Browser (headless Chrome over DevTools is fine): no console errors; for C the before/after screenshots, popups,
   pick-on-map, presets, report map, axe scan and tile-request counts the plan lists; for L the attribution control;
   for R the report printed to PDF. Show me the screenshots.
4. node --check for changed static JS; a Caddyfile validation (caddy validate in a throwaway container) for Caddy
   changes.

DOCUMENTATION (each workstream)
The documents the plan names, ROADMAP.md item 9 (status per workstream), and today's work log. If the claude.ai
Project copy of the roadmap is reachable, sync ROADMAP.md to it; otherwise say so.

WHEN DONE
A short summary per workstream: what changed, check results (with the before/after tile-request counts for C),
anything not done and why, the commits, and whether the live site needs a deploy.
```

---

## Status
- 2026-12-08: plan written and checked against the code and the running stack.
- 2026-12-08: revised after a second review: workstream 0 added, order 0 → A → C → B, B redefined as bulk GeoParquet, STAC root over vintages, C checked against Martin's tiles, Martin view removal deferred to the next reload.
- 2026-12-08: Steve's decisions added: everything is served, licenses complied with (new workstream L), COGs downloadable on their own and in the report, PDF and ZIP (new workstream R); order 0 → L → A → R → C → B; high effort for the sessions. Not started.
- 2026-12-08: **workstream 0 done** on the Mac: Caddy routes `/stac/`, `/pmtiles/`, `/parquet/` (from `Data/public`) and `/cogs/` (from `Data/cogs`), cache headers (Martin 1 hour, TiTiler 1 day via `header_down`, COGs 1 day, STAC 5 minutes, PMTiles/Parquet 1 year), CORS on STAC/Parquet/COGs, and `handle_errors` that sets `no-store` (without it a 404 for a file not yet published got the 1-year `immutable` header). deploy.sh rsyncs `Data/public`, creates the mount folders and checks a COG Range request. A19 passes (API 19/0, engine 38/0, s35 98/0). Deployed 5222ad3 (`--no-db`; all checks passed, including a COG Range request 206). Next: workstream L in a fresh session.
- 2026-12-08: **workstream L done** on the Mac. License audit of every source on the providers' terms pages (DATA_SOURCES.md "License audit"). Conflict found and decided by Steve: 35 of the 141 OBIS datasets are CC BY-NC 4.0 and the SDM is trained partly on them, so the SDM layers are CC BY-NC 4.0 and the rest of the derived data CC BY 4.0; the site is non-commercial; the one dataset without a license is shown, not redistributed. **Design change from the plan:** the tracked list lives at `infra/api/sources.csv` (not `Scripts/pipeline/`), with `infra/api/obis_datasets.csv` (new step s40c), and the API serves `/api/sources` from these files in its image instead of from `catalog.sources`: the server's database changes only by a restore, and the fingerprint would not trigger one for a credit change. s34 still loads both into `catalog.sources` / `catalog.obis_datasets` (for s36/s38) and checks that every grid variable, tile view and COG maps to a source. Credits: map attribution per source (follows the visible layers and the grid layer), About tab, Results/report *Sources and licenses* table, `LICENSES.txt` and `obis_datasets.csv` in the ZIP. Test A23; area checks engine 38/0, s35 98/0, API 20/0. Fact found for A: `images/dfo_csas_2025_059_fig33.tif` is on disk but not in `catalog.files` (323 vs 324). Next: workstream A.
- 2026-12-08: **workstream A done** on the Mac. New step s36 writes a STAC 1.1.0 catalog to `Data/public/stac` (root → vintage → 8 collections → 324 items; relative links; `data` asset → `/cogs/…`, `xyz` → TiTiler; bands with unit, nodata, data type and exact statistics; `proj:wkt2`; `file:checksum`/`file:size`; license and providers from `sources.csv`; *Open on the dashboard map* links). No output timestamps, so verification mode rebuilds it in `Data/_verify` and checks the published copy byte for byte. `run_all` adds s36 after s30 or s31. **Fact corrections:** `catalog.files` COG rows had no `sha256`, `footprint`, `variable`, `period` or `units` (only processed rasters had them), and the Fig. 33 image was not registered: s31 now registers every COG of the vintage with size, sha256 and a WGS 84 footprint (324 rows), and s36 takes variable/period from `grid.layer` (units from `grid.layer` are mostly empty, so units come from s36's file-name rules). The plan's check "every footprint inside the grid extent" cannot hold: 57 COGs are range-wide (8 km/1 km range LAEA, GLORYS native) or are source images; s36 checks instead that the 267 COGs on the 5 km grid have exactly its footprint (within 0.0001°) and every other footprint is valid and overlaps it. STAC 1.1 puts `unit`, `nodata`, `data_type` and `statistics` in core `bands` (common metadata); the raster extension v2 adds `raster:spatial_resolution`. Homebrew `gdalinfo` no longer starts (missing abseil library); QGIS's GDAL is used. Checks: s36 9/9 in verify mode (stac-validator 3.10.1: 334 of 334 valid), A20; area checks engine 38/0, s35 98/0, API 21/0; browser: About link opens the catalog, axe no violations. Deployed 0ccd2df (`--no-db`; 334 catalog files copied, 0 COGs; all deploy checks passed; live catalog followed root → item → COG download (sha256 matches) → xyz tile 200). Next: workstream R in a fresh session.
- 2026-12-08: **workstream R done** on the Mac. The engine returns `layers_used` (every grid layer it reads, grouped by variable, with each period's COG, download path and STAC item, license and sources, plus the report map's hillshade); the API refreshes it for stored results, so no database restore. **Fact found:** the engine reads the Duke SE and 5th/95th percentiles, which had no COG: s31 now writes them (36 files; 360 COGs, 360 STAC items). **Design choice:** clipping with rasterio 1.5.2 in the API image (COGs mounted read-only), because TiTiler's `/cog/bbox` returns the right cells but no nodata value and no band names; one clipped file per COG (a multi-band file keeps its bands), not per layer. Printed report: COG addresses only (237, one per line); STAC items are not printed one by one (the catalog address is). Shared `infra/api/cogs.py` (layer → COG → STAC item; s36 checks every item is where it says) and `credits.file_license` (moved from s36). Checks: s31 37/0 and s36 10/10; A24 (+A8/A9 extended); area checks (see the work log); report printed to PDF in headless Chrome (15 pages, 237 `/cogs/` addresses, *Sources and licenses*). Deployed c376591 (`--no-db`; all deploy checks passed; live ZIP with 201 clipped COGs, about 9 s on the server). Next: workstream C in a fresh session.
- 2026-12-08: **workstream C done** on the Mac. New step s37 builds `Data/public/pmtiles/static_<sha8>.pmtiles` (now `static_c1221935`, 30.0 MB, zooms 0–12, land and boundaries 0–10) from the 21 static `tiles` views; the page reads them through a shared `pmtiles://` protocol (`static/tilesrc.js`, pinned `pmtiles@4.5.0` with SRI); sightings and grid cells stay on Martin. **Design changes from the plan:** (1) tiles are made by PostGIS with Martin's own SQL and written by s37's own PMTiles writer, because GDAL's writer dropped the Cape Cod Bay SMA's main polygon at zoom 9 (tippecanoe not needed); (2) the page keeps one source per overlay over one shared fetch instead of one `static` source, so the workstream L credits, popups, presets and filters stay as they are; (3) the archive's name comes from `infra/api/pmtiles.json` in the API image (`/api/health`), not `catalog.files`, because the server's database changes only by a restore (s37 still registers the file there). **Facts found:** Martin's tile cache outlives a reload on the Mac (s37 checks and restarts it); Martin's feature order is table order for most layers, not fixed for the larger ones (its SQL has no `ORDER BY`), and it decides label collisions, so s37 builds in table order and checks it; three NOAA ENC polygons differ from PostGIS at zoom 12 exactly as Martin's tiles do. Checks: s37 9/9 (verify 10/10, byte-identical); A21; area checks engine 38/0, s35 98/0, API 23/0; headless Chrome: start view 44 → 10 vector tile requests (271 KB vs 113 KB on a first visit, then cached a year), popups, presets, credits, pick-on-map, report and map key unchanged, axe clean. Deployed da9df2b (`--no-db`; all deploy checks passed; live start view 10 vector tile requests, popups, presets and pick-on-map as on the Mac). Next: workstream B in a fresh session.
- 2026-12-08: **workstream B done** on the Mac (not deployed). New step s38 writes GeoParquet 1.1 to `Data/public/parquet/<vintage>/`: `grid_` (156,088 cells × 363 float32 layer columns, 75 MB), `grid_layers_` (data dictionary with units, licenses and COG/STAC links), `areas_` (98 areas, headline results, no SDM values), `sightings_` (24,140 OBIS records of licensed datasets + 322 iNaturalist; per-record SPDX license, credit, noncommercial flag) and `LICENSE.txt`. Written with pyarrow (own `geo` metadata, bbox covering, OGC:CRS84), rows in Hilbert order, 8,192 per row group, zstd with BYTE_STREAM_SPLIT floats (122 → 75 MB). s36 lists them in a ninth STAC collection, `tables` (table extension); s36's file-name rules moved to `cog_rules.py`, shared with s38 for units and descriptions (COG items byte-identical). **Design changes from the plan:** (1) stable vintage names and a one-day cache for `/parquet/*` instead of a year (`immutable`), because a file can change within a vintage (Caddyfile, A19); (2) s38 runs before s36 in `STEPS` (added after s35; s36 after s30, s31 or s38), so s36 stays the catalog's one writer; (3) checks compare values cell by cell too (a sample), not only counts and sums. Checks: s38 10/10 (verify: byte-identical), s36 11/11 (stac-validator 374/374), A22; area checks engine 38/0, s35 98/0, API 24/0; DuckDB 2.0.1 over HTTP in a throwaway container; geopandas bbox read; QGIS 4.4 opened the grid file over HTTP and styled April density (screenshot). deploy.sh checks the grid file by a Range request. Needs a deploy (`--no-db`: Caddyfile and Data/public only; the database is unchanged).
- 2026-12-08: **workstream B deployed** (4deb398, `--no-db`; Data/public rsynced, 379 files, 89 MB; Caddy restarted with the new Caddyfile; all deploy checks passed, including the GeoParquet Range request with a day's cache). Live check: STAC root → `tables` → grid item → DuckDB over HTTPS: 103 Cape Cod Bay cells in 1.1 s. All six workstreams of the plan are done and live.
- 2026-12-08: **follow-up F** planned in full (prototype on the Mac: 3 times cheaper tiles) and approved by Steve. Building it.
- 2026-12-08: **follow-up F done** on the Mac (see "As built" in its section): step s31b writes 304 display copies (730 MB) to `Data/cogs/_display/<vintage>/`; `/api/layer_cog` `display`, `/api/health` `hillshade`, `cogs_version` over both folders; the page draws the copies and links the originals. Checks: s31b 5/5 (every cell value exact), verify 6/6 (byte-identical rebuild); A25; area checks engine 38/0, s35 98/0, API 25/0; headless Chrome: popups, presets, credits, pick-on-map, report and axe unchanged, screenshots differ only in the hillshade's texture at zoom 5–6. Mac: TiTiler per tile 37–66 ms → 7–12 ms; a new month at the start view 0.67–1.14 s → 0.17–0.19 s. Deployed 2026-12-08 (1fe767f, `--no-db`: no database change; deploy checks 0 failed, display tile cached a year).
