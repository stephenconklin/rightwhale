# Roadmap: North Atlantic Right Whale Exposure Explorer (RightWhale project)

Updated 2026-12-08. Phases 0–5 are done; the work now turns from building to presenting. The detailed plans for the finished phases are in git history (this file before 2026-12-06).

## Decisions (standing)
- **Purpose:** a practice analysis for a job presentation and portfolio; not a regulatory product. **Presentation date:** not yet set.
- **Dashboard:** live stack (PostGIS + Martin + TiTiler + FastAPI + Caddy) in one Docker Compose file; runs on the Mac (OrbStack), can move unchanged to Jetstream2 or a small server.
- **Hosting:** Oracle Cloud Always Free Arm VM `rightwhale` (us-ashburn-1, 2 OCPU / 12 GB, Ubuntu 24.04 arm64, reserved IP 129.159.176.123, 150 GB data volume at /srv/rightwhale), built 2026-12-07; dashboard deployed there the same day at https://rightwhale.conklingeospatial.com/ by `infra/oci/deploy.sh` (also the update script); rebuild scripts in `infra/oci/`; details in HOSTING_OCI.md.
- **Data stores:** PostGIS for vectors, observations, results and the 5 km grid; rasters as COGs on disk, cataloged; raw downloads kept as received. The pipeline writes files first, then loads PostGIS.
- **Versioning:** every data version is in `Scripts/pipeline/rw_config.py`; grid values keep every vintage.
- **Code:** private GitHub repo (stephenconklin/rightwhale), signed commits; data stays out of git.

## Done
| Phase | What | Where |
|---|---|---|
| 0 Foundations | versions file, headless runner (`rw.sh`), git, promotion of the scripted outputs, all steps in the pipeline | README, VERIFICATION.md |
| 1 Data gaps | G1 researched, G2 closed (DFO rasters), G7 monthly traffic, G13 DMA snapshots; NOAA speed-zone metrics and the 2022 proposal added; request drafts written | DATA_GAPS.md, DATA_REQUESTS.md |
| 2 PostGIS | schema, loader (s30), COGs (s31), views (s32), PostGIS project copy (s33) | DATABASE.md |
| 3 Dashboard | North Atlantic Right Whale Exposure Explorer: map (56 grid layers, 17 overlays + 2 source images: a Whale observations section and four overlay groups, symbols as legend, labels), month slider with Play and a time badge, OBIS sightings by month, charts, scenario, about; read-only role | DASHBOARD.md |
| 4 SDM v1 | presence–background (target-group vs random), spatial-block CV, temporal test, Duke benchmark; maps and response curves on the dashboard | SDM.md |
| 5 Area analysis | pick one of 98 ready-made areas (all modeled waters, SMAs, critical habitat, wind leases, Canadian zones, DFO habitat, 16 shipping approach corridors, Boston TSS before/after 2007) or draw one; whales with uncertainty, relative risk, vessel speeds, gear, cumulative index, overlap, sightings, environment and temperature by water year; summary sentences, printable report, data zip; tests T1–T14 and A1–A17; a "Show cells used" map layer | AREA_ANALYSIS.md |
| 5a Fixed gear region-wide | NOAA Fishing Footprints for all U.S. waters Maine–North Carolina (s05a); range-wide stressors and cumulative index (s05c) | AREA_ANALYSIS.md, "Fixed gear" |
| 5b Fixes before cloud-native (2026-12-08) | month slider also drives the community sightings and fades seasonal speed zones outside their season; layer notes say why whale-based and era layers end in 2019/2020; grid values stored for every ocean cell (not only the whale model), so temperature, SDM and traffic popups, zoom ≥ 7 cells and area results work beyond the model (risk per area over the modeled part; no whale or risk value changed). **Live site:** deployed 2026-12-08 (0c7fc74, database restored in 105 s, all checks passed) | DASHBOARD.md, AREA_ANALYSIS.md, DATABASE.md, QA_LOG.md |

## Next
### 6. Presentation (recommended next)
1. **Findings write-up:** 4–6 results, each with a map or chart and its caveat. Candidates:
   - the 2007 Boston TSS shift: annual relative risk per 1,000 km² in the corridor 257 → 166 (about −35%);
   - Nantucket Shoals: a large share of modeled whales in February (27% inside 70.0–68.8° W, 40.5–41.6° N; 34% inside 70.3–69.3° W, 40.3–41.4° N: define the area before quoting a figure), little of its risk inside active SMAs;
   - large-vessel speeds inside SMAs in fully active months vs outside them;
   - whale–gear overlap hotspots (now region-wide);
   - Gulf of Maine bottom-water cooling since 2023 (GLORYS, confirmed by eMOLT).
2. **Demo script (5 min) and a screen recording** of the dashboard (safe offline).
3. **Refresh figures 1–5** where newer results change them (s22 re-export); switch Figure 1 and the QGIS layout to the re-tuned month colors (DASHBOARD.md, phase 2). **Done for Figures 1, 2 and 5 on 2026-12-11:** dashboard month palette in Figures 1 and 5, the dashboard's sequential ramp in Figure 5A, and an "Independent analysis" footer on all five; no data had changed since the 2026-12-06 export (FIGURES.md). Figures 3 and 4 still show the removed example action area.
4. **Public hosting (optional):** security pass (done 2026-12-06, CODE_REVIEW_FINDINGS.md section 4: read-only transactions and a least-privilege role, request and rate limits, TiTiler locked down, CSP; no access control by decision; on a server add HTTPS and expose no admin ports), license check (iNaturalist per-record licenses, Duke model terms, Copernicus attribution), then a server behind Cloudflare. **Server ready 2026-12-07** (Oracle Cloud, HOSTING_OCI.md: Docker + Compose, ports 80/443 open, storage on the data volume, rebuild scripts in `infra/oci/`). **Deployed 2026-12-07** with `infra/oci/deploy.sh` (code by a GitHub deploy key, which turned out to have write access: to be replaced by a read-only one; arm64 images, COGs by rsync, database by pg_dump/pg_restore, HTTPS by Caddy + Let's Encrypt; all checks passed). License check done 2026-12-08 (item 9, workstream L: DATA_SOURCES.md "License audit"). Remaining: Cloudflare proxy (with a Cache Rule that makes `/tiles/*`, `/cog/tiles/*`, `/cogs/*`, `/stac/*`, `/pmtiles/*` and `/parquet/*` eligible for cache and respects the origin's `Cache-Control`: by default Cloudflare caches only listed file extensions, not tiles, `.pmtiles` or `.parquet`; add its IP ranges to `trusted_proxies` first), restrict SSH, monitoring alarm, backups.

5. **Dashboard redesign** (plan: the claude.ai doc "Exposure Explorer: design audit and plan"; preview on the design canvas). **Phase 1 done 2026-12-07** (design tokens and type scale, focus rings and ARIA tabs, 32 px rows and segmented controls, phone bottom sheet), **phase 2** (map key card, overlay presets with Essentials as the start view, cartography, color-vision-safe month colors) and **phase 3** (logo from Steve's whale mark, header with "Data as of", chart theme, report tables, loading states and friendly errors, favicon and link preview, map print) the same evening; DASHBOARD.md. **Redesign done and live** (deployed 2026-12-07, with the cell popup: a chart and table for a clicked cell, and "Analyze this 5 km cell").

Decisions needed from Steve: presentation date and audience (hiring panel, technical GIS staff, general).

### 7. Analysis upgrades (as time or data allow)
- **Traffic from the 100 m AIS grid** for areas, removing the narrow-area understatement (bigger database, or reading the raster on the fly).
- **SDM v2** when NARWC sightings with effort arrive (presence–absence GAM, monthly maps, suitability × traffic).
- **Canadian fixed gear** (DFO data, if any is usable) and Canadian traffic in the same metric as the U.S.
- **Weight sensitivity** for the cumulative index across all areas (which rankings hold under other weights).

### 8. Reliability
- One-command check before a demo: `Scripts/pipeline/rw.sh --verify` plus `Scripts/tests/run_area_checks.sh`.
- Scheduled monthly data-update check (s01b) with a short report.

### 9. Cloud-native formats (planned 2026-12-08)
Plan, checked facts and a ready-to-paste session prompt: **Documents/CLOUD_NATIVE_PLAN.md** (run it in a new Claude Code session in VS Code on `RightWhale.code-workspace`).

| Workstream | What | Effort | Status |
|---|---|---|---|
| 0 Publishing + caching | one read-only `Data/public/` mount and Caddy route group (`/stac/`, `/pmtiles/`, `/parquet/`; Range, no browse); public COG downloads at `/cogs/` (TiTiler stays locked); `Cache-Control` on Martin and TiTiler tiles (none on Martin today); deploy.sh rsyncs `Data/public`; test A19 | 1–2 hours | **done 2026-12-08**, deployed (5222ad3; A19 passes; errors answer `no-store`) |
| L Licenses + credits | every source's license checked on the provider's terms; one tracked `sources.csv` → `catalog.sources` → `/api/sources`; credits on the map (attribution control), About, report/PDF, ZIP (`LICENSES.txt`), STAC and Parquet; derived data CC BY 4.0; test A23 | about half a session | **done 2026-12-08** (30 sources checked on the providers' terms; derived data CC BY 4.0, SDM layers CC BY-NC 4.0, site non-commercial: Steve's decisions after 35 of 141 OBIS datasets turned out CC BY-NC; list served from the API image, so no database restore; A23 passes) |
| A STAC | static STAC 1.1 catalog of the 324 COGs (root over vintages, relative links, working `/cogs/` download hrefs, licenses and providers), served at `/stac/`, linked from About; new step s36, test A20 | about half a session | **done 2026-12-08** on the Mac (324 items in 8 collections, stac-validator: all 334 objects valid; s31 now registers every COG with sha256 and footprint; A20 passes); deployed 2026-12-08 (0ccd2df, `--no-db`, all checks passed) |
| R COG downloads in report, PDF, ZIP | the COGs behind an area result (`layers_used` from the engine): links in the report, URLs printed in the PDF, area-clipped COGs plus `DATA_LINKS.txt` in the ZIP (links only above 50 MB); "Download this layer" on the map; test A24 | about one session | **done 2026-12-08** on the Mac (`layers_used`: 44 variables, 236 layers in 200 COGs plus the hillshade; 36 Duke SE/percentile COGs added, 360 COGs and STAC items; ZIP `cogs/` clipped with rasterio in the API (TiTiler drops nodata and band names), exact cell for cell; links only above 50 MB (all modeled waters); printed report carries every COG address; A24 passes); deployed 2026-12-08 (c376591, `--no-db`, all checks passed; a clipped ZIP takes about 9 s on the server) |
| C PMTiles | the 21 static vector sources from one content-hashed PMTiles file (one source instead of up to ~19 Martin sources at the start view); sightings and grid cells stay on Martin; checked against Martin's own tiles; new step s37, test A21 | one to two sessions | **done 2026-12-08**, deployed (da9df2b, `--no-db`, all checks passed; `static_c1221935.pmtiles`, 30 MB, zooms 0–12; tiles built by PostGIS with Martin's SQL, because GDAL's writer dropped an SMA polygon; s37 9/9 checks against Martin and PostGIS; start view 44 → 10 vector tile requests, 271 KB against 113 KB on a first visit; popups, presets, credits, pick-on-map and report unchanged; A21 passes) |
| B GeoParquet | bulk GeoParquet 1.1: the 5 km grid (one row per cell, one column per layer), the 98 ready-made areas and the licensed sightings (per-record license), listed in STAC; built by the pipeline (no API image change); new step s38, test A22 | half a session | **done 2026-12-08**, deployed (4deb398, `--no-db`, all checks passed; `Data/public/parquet/<vintage>/`: grid 156,088 cells × 363 layers, 75 MB; data dictionary; 98 areas; 24,462 sightings with per-record licenses, 1,604 CC BY-NC; GeoParquet 1.1, Hilbert-ordered row groups: a Cape Cod Bay query over HTTP fetches 2.2 of 75 MB; STAC `tables` collection; `/parquet/` cached a day, not a year, because the names are stable and a file can change within a vintage; s38 10/10, A22 passes, area checks engine 38/0, s35 98/0, API 24/0; opened and styled in QGIS over HTTP) |
| D COGs from object storage | not now: small gain with one server, touches a security rule; the `/cogs/` downloads (0) give users the same benefit | | deferred |
| E Zarr | not needed: PostGIS answers per-cell time series in milliseconds; the grid GeoParquet covers bulk analysis | | not planned |
| F Web Mercator display COGs (proposed and approved 2026-12-08) | display-only copies of the COGs the map draws (303 grid-layer COGs and the hillshade) in Web Mercator on the map's tile grid, so TiTiler stops reprojecting every tile; downloads, STAC and the ZIP keep the originals (CLOUD_NATIVE_PLAN.md "Follow-up F") | about half a session | **done 2026-12-08** on the Mac (new step s31b: zoom 7, every level warped tile by tile as TiTiler warps the original, every cell value checked, 730 MB; `/api/layer_cog` `display`, `/api/health` `hillshade`; test A25: tiles 100% identical at zooms 5–7; TiTiler per tile 37–66 ms → 7–12 ms, a new month at the start view 0.7–1.1 s → 0.2 s on the Mac); **deployed 2026-12-08** (1fe767f, `--no-db`, checks 0 failed) |

Order 0 → L → A → R → C → B; each ships on its own, and none needs a database restore. Run the sessions at high effort. Martin's 21 static views become unused after C and are dropped with the next data reload (no extra downtime). Parquet in the area download zip was dropped (2026-12-08 revision: 12-row tables, and it would have added pyarrow to the API image). Steve's decisions (2026-12-08): everything is served and every license is complied with (L does the compliance work); COGs are downloadable, including from the report, its PDF and the ZIP.

## Waiting on others
| Request | To | Status |
|---|---|---|
| 1 NARWC sightings + effort (G5/G6) | NARWC | draft ready, not sent |
| 2 Transport Canada zone GIS + 2026 activations (G3) | Transport Canada | draft ready, not sent |
| 3 DFO 2025 habitat polygons (G4) | DFO Maritimes Science | draft ready, not sent |
| 4 Fishing Footprints 2020–24 rasters (G8) | NOAA NEFSC Social Sciences Branch | draft ready, not sent |

Drafts are in DATA_REQUESTS.md; add your affiliation and email before sending.

## Risks
- **Presentation date unknown:** keep the dashboard demo-ready after every change (checks above).
- **Effort bias** in sightings and the SDM: it must stay visible in the dashboard and the talk.
- **Hosting:** licenses and security before anything goes public. OCI Always Free: idle instances can be reclaimed after 7 days and A1 capacity is often short (Pay As You Go avoids both; HOSTING_OCI.md).
- **External requests are slow:** send them early.
- **Duplicate truth:** files vs PostGIS; load only from the pipeline.
