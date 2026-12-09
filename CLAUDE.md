# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is
The North Atlantic Right Whale Exposure Explorer: a scripted GIS analysis pipeline (QGIS/GDAL Python) that feeds a PostGIS database and COGs, and a web dashboard (MapLibre + FastAPI + Martin + TiTiler + Caddy) that is live at https://rightwhale.conklingeospatial.com (Oracle Cloud Arm VM). It is a portfolio project for a NOAA Fisheries GIS job, not a regulatory product.

Start from `Documents/README.md` (layout, every pipeline step, run order) and `Documents/ROADMAP.md` (what is done and what is next). The topic documents are the specs: `DATABASE.md`, `DASHBOARD.md`, `AREA_ANALYSIS.md`, `HOSTING_OCI.md`, `CLOUD_NATIVE_PLAN.md`, `METHODS.md`, `SDM.md`. Problems found and fixed go in `QA_LOG.md`; each day's work in `WORKLOG_<date>.md` (a table row per step: time, request, result).

## Commands
Run everything from the repository root. The `.sh` launchers are **zsh** scripts: don't run them with bash. `infra/oci/*.sh` are bash.

```
# dashboard stack (OrbStack on the Mac): http://127.0.0.1:8080
cd infra && docker compose --profile dashboard up -d
cd infra && docker compose --profile dashboard up -d --build api   # after ANY change under infra/api (the page is baked into the image)

# pipeline: QGIS's bundled Python, headless
Scripts/pipeline/rw.sh --verify                   # every step in verification mode (writes Data/_verify, compares; ~10 min)
Scripts/pipeline/rw.sh --verify --steps s04 s05   # selected steps (prefix match)
Scripts/pipeline/rw.sh --steps s35                # real mode: OVERWRITES Data/processed / reloads the database
Scripts/pipeline/rw.sh --verify --set KEY=VALUE --loud

# tests
zsh Scripts/tests/run_area_checks.sh > Data/_verify/area_checks.log 2>&1   # engine tests -> s35 -> API rebuild -> API tests (~5 min); exit 1 on any FAIL
Scripts/tests/py.sh Scripts/tests/test_area_analysis.py   # engine tests only (T1–T14)
Scripts/tests/py.sh Scripts/tests/test_area_api.py        # API tests only (A1–A25), against the running stack on :8080
Scripts/tests/py.sh some_script.py                        # any script with QGIS's Python (GDAL 3.13, pyarrow, geopandas, rasterio, duckdb)
node --check infra/api/static/index.js                    # syntax check for the static JS

# database (never print the passwords; read them only inside the container)
docker exec rightwhale-db-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT grid.current_vintage()"'

# deploy to the live server: ONLY with Steve's explicit go-ahead in the session, every time
infra/oci/deploy.sh --dry-run        # always first; then the real run (--no-db when the database has not changed)
```

There is no linter or formatter configured. The individual tests are not selectable by ID; run the file.

## Architecture
**Files first, then PostGIS.** Pipeline steps (`Scripts/pipeline/sNN_*.py`, order in `STEPS` in `run_all.py`) read `Data/raw/` (never edited) and write `Data/processed/`. Steps s30–s35 then load PostGIS, write COGs and build the dashboard SQL. The database is never edited by hand: anything in it must come from a step, or files and database drift apart.

- **Versions:** every data version (Duke model, AIS year, GLORYS, OBIS pull, …) lives only in `Scripts/pipeline/rw_config.py`. `F(key)` builds file names from it. Together they make the **vintage** tag (e.g. `ais2025_duke12.2_glorys2026-09_obis2026-12-04`). Grid values keep every vintage. COGs live in `Data/cogs/<vintage>/`. The dashboard serves `grid.current_vintage()`, the latest load with status `ok`, so a half-loaded vintage is never shown.
- **Verification mode** (`--verify`, `RW_VERIFY=1`): steps write to `Data/_verify/` and `verify_outputs.py` compares them with `Data/processed`. Steps checked by other means are in `NO_COMPARE`. Verification runs must stay read-only.
- **Step coupling:** s30 reloads tables with `DROP … CASCADE`, so `run_all` always adds s32 (views), s34 (dashboard SQL, grants, `tiles` schema) and s35 (area catalog) after s30, s38 (GeoParquet bulk tables) after s35, s31b (the map's Web Mercator display copies of the COGs) after s30 or s31, s36 (STAC catalog of the COGs and the GeoParquet files) after s30, s31 or s38, and s37 (PMTiles of the static overlays) after s30 or s34. s38 sits before s36 in `STEPS`, so s36 stays the one writer of the catalog. A new step that depends on the reload must be added to that rule too.
- **Shared code:** `rw_common.py` (paths, CRSs, Duke grid, helpers). `infra/api/area_analysis.py` is the area engine for **both** the API and pipeline step s35 (which imports it by path to precompute the 98 ready-made areas), so a change there affects both. Run the full area checks.
- **CRSs:** the Duke grid uses custom SRIDs 910001 (CetMap_NA Albers) and 910002 (range LAEA), registered by s00 and in the database. `grid.cell` is 408 × 518 cells of 5 km; `in_model` marks the ~45,000 modeled cells and `ocean` the ~156,000 ocean cells. `grid.cell_value` (~34 M rows) holds values for cells `in_model OR ocean`, keyed by integer `layer_id`/`cell_id` for size. Whale-based layers exist only inside the model; the area engine divides risk per area by the modeled part (`model_km2`).
- **Old scripts:** the scripts directly in `Scripts/` (not `pipeline/`) are superseded by pipeline steps, apart from the figure authoring tools (`fig1`–`fig5`, `rw_layout.py`, `style_sightings.py`). Don't run them.

**Dashboard request path** (`infra/docker-compose.yml`, profile `dashboard`; Caddy is the single entry point):
- `/tiles/*` goes to **Martin**. It publishes only the views in schema `tiles` (one per layer the page draws, listed in `sql/03_dashboard.sql`) plus the function `grid.cell_tiles` (5 km cells by `variable`/`period`/`vintage`, zoom 7 and up). `/tiles/catalog` returns 404. Since workstream C the page reads the 21 static views from one PMTiles archive (step s37, named in `infra/api/pmtiles.json` and `/api/health`) and asks Martin only for the sightings and the grid cells; s37 builds every tile with Martin's SQL and checks it against Martin's tiles (test A21).
- `/cog/tiles/WebMercatorQuad/*` with exactly one `url=/cogs/…` goes to **TiTiler**, which sits on an internal network with no outbound access. It serves the grid below zoom 7 and the hillshade, from Web Mercator display copies in `Data/cogs/_display/<vintage>/` (step s31b; `/api/layer_cog` `display`, `/api/health` `hillshade`; test A25) so it does not reproject; downloads, STAC, the area ZIP and `catalog.files` keep the originals. Every other `/cog/*` path returns 403.
- `/stac/`, `/pmtiles/`, `/parquet/` (from `Data/public`, written by the pipeline) and `/cogs/` (COG downloads from `Data/cogs`) are read-only `file_server` routes with Range requests and no listings. Each path has its own `Cache-Control`; `handle_errors` makes every error `no-store`, so a 404 is never cached. TiTiler tiles whose URL carries the COG version (`v=` from `/api/health` `cogs_version`, a hash over the vintage's COGs and display copies, added by `CogTiles` in `static/tilesrc.js`) are cached a year, others a day; a new TiTiler URL in the page must add `CogTiles.q()` (test A19). Test A19 checks all of this. Step s36 writes the STAC catalog of the COGs to `Data/public/stac` (test A20); step s38 writes the GeoParquet files to `Data/public/parquet/<vintage>/` (stable names, so `/parquet/` is cached a day, not a year; test A22).
- Everything else goes to the **FastAPI** app (`infra/api/app.py`), which serves JSON plus `static/` (index, report, area tools). The API connects as the read-only role. It mounts `Data/cogs` read-only at `/cogs` and clips COGs into the area ZIP with rasterio (`clip.py`). `infra/api/cogs.py` is the one mapping from a grid layer to its COG and STAC item (API, engine and s36).
- On the server, `docker-compose.server.yml` adds HTTPS (Caddy + Let's Encrypt on `RW_SITE`). `deploy.sh` deploys `origin/main` (refuses unpushed or uncommitted `infra/`/`sql/` changes), rsyncs `Data/cogs` and `Data/public`, and restores the database by `pg_dump`/`pg_restore` only when its fingerprint changed. A restore takes the site down for a few minutes.

## Rules that are easy to break
- **Security controls (code review 2026-12-06, `CODE_REVIEW_FINDINGS.md`):** keep all of these.
  - The CSP: no inline scripts; third-party scripts only from cdn.jsdelivr.net, pinned, with an SRI `integrity` hash.
  - Caddy's route order and the blocked routes.
  - Martin publishes only from schema `tiles`.
  - The read-only `READER_USER` role for the API and Martin, and the request and rate limits.
  - Ports bound to 127.0.0.1 on the Mac, and images pinned by digest.
  - New Caddy routes go before the API catch-all, are read-only `file_server` routes with explicit roots, and have no directory browsing.
- **Secrets:** `infra/.env` and `infra/pg_service.conf` are git-ignored. Never print or copy them.
- **Python:** pipeline and test work uses QGIS's Python through `rw.sh`/`py.sh`. Install nothing into it. Run one-off tools in throwaway Docker containers, or ask before a `brew install`.
- **Git:** commits are GPG-signed; never use `--no-gpg-sign` and never force-push. `Data/` is git-ignored except a few hand-made inputs listed in `.gitignore`.
- **Deleting:** never delete files in the project. Move obsolete ones into `_to_delete/` and say so.
- **Tests:** never weaken a test to make it pass. Find and fix the cause.
- **Docs:** when behavior changes, update the topic document, the ROADMAP status and today's work log. Write plain American English with short sentences and numbers with their units. `ROADMAP.md` is mirrored in a claude.ai Project: sync it if reachable, otherwise tell Steve.
