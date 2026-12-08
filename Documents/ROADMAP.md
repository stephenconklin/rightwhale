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

## Next
### 6. Presentation (recommended next)
1. **Findings write-up:** 4–6 results, each with a map or chart and its caveat. Candidates:
   - the 2007 Boston TSS shift: annual relative risk per 1,000 km² in the corridor 257 → 166 (about −35%);
   - Nantucket Shoals: a large share of modeled whales in February (27% inside 70.0–68.8° W, 40.5–41.6° N; 34% inside 70.3–69.3° W, 40.3–41.4° N: define the area before quoting a figure), little of its risk inside active SMAs;
   - large-vessel speeds inside SMAs in fully active months vs outside them;
   - whale–gear overlap hotspots (now region-wide);
   - Gulf of Maine bottom-water cooling since 2023 (GLORYS, confirmed by eMOLT).
2. **Demo script (5 min) and a screen recording** of the dashboard (safe offline).
3. **Refresh figures 1–5** where newer results change them (s22 re-export); switch Figure 1 and the QGIS layout to the re-tuned month colors (DASHBOARD.md, phase 2).
4. **Public hosting (optional):** security pass (done 2026-12-06, CODE_REVIEW_FINDINGS.md section 4: read-only transactions and a least-privilege role, request and rate limits, TiTiler locked down, CSP; no access control by decision; on a server add HTTPS and expose no admin ports), license check (iNaturalist per-record licenses, Duke model terms, Copernicus attribution), then a server behind Cloudflare. **Server ready 2026-12-07** (Oracle Cloud, HOSTING_OCI.md: Docker + Compose, ports 80/443 open, storage on the data volume, rebuild scripts in `infra/oci/`). **Deployed 2026-12-07** with `infra/oci/deploy.sh` (code by a GitHub deploy key, which turned out to have write access: to be replaced by a read-only one; arm64 images, COGs by rsync, database by pg_dump/pg_restore, HTTPS by Caddy + Let's Encrypt; all checks passed). Remaining: license check before sharing the link, Cloudflare proxy, restrict SSH, monitoring alarm, backups.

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
| A STAC | static STAC 1.0 catalog of the 324 COGs (from `catalog.files` + `grid.layer`), served at `/stac/`, linked from About; new step s36, test A19 | about half a session | not started |
| B GeoParquet | `area.parquet` (GeoParquet 1.1) and Parquet tables in the area data download, next to the CSVs; `pyarrow` in the API image; test A20 | half to one session | not started |
| C PMTiles | the 21 static vector sources from one PMTiles file served by Caddy (Range requests, same origin); sightings and grid cells stay on Martin; new step s37, test A21 | one to two sessions | not started |
| D COGs from object storage | not now: small gain with one server, touches a security rule | | deferred |
| E Zarr | not needed: PostGIS answers per-cell time series in milliseconds | | not planned |

Order A → B → C; each ships on its own. A and B deploy without a database restore; removing Martin's static views (end of C) restores it.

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
