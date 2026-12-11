# PostGIS database (ROADMAP Phase 2)

The `rightwhale` database runs in Docker (OrbStack on the Mac; the same compose file works on a Linux server). It is loaded only by the pipeline. The files in `Data/processed` stay the source of truth, and the database is a queryable copy with history.

## Start, stop, connect
```
cd ~/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/infra
docker compose up -d db          # start (also on reboot: restart policy unless-stopped)
docker compose stop db           # stop; data persists in the Docker volume rightwhale_pgdata
python3 setup_db.py              # first time only: writes .env (random password) and pg_service.conf, starts the db
```
| Setting | Value |
|---|---|
| Host / port | 127.0.0.1:5433 (this Mac only) |
| Database / user | rightwhale / rw |
| Password | in `infra/.env` (git-ignored, never printed) |
| Service file | `infra/pg_service.conf` (service `rightwhale`) |

**QGIS:** set `PGSERVICEFILE` to `<project>/infra/pg_service.conf` (Settings → Options → System → Environment), or copy that file's `[rightwhale]` block into `~/.pg_service.conf`. Then:
- add a PostgreSQL connection with Service = `rightwhale`, or
- open `RightWhaleMap/RightWhaleMap_postgis.qgz`, the project copy whose vector layers read from PostGIS (made by s33).

## Loading (pipeline steps)
| Step | Does |
|---|---|
| s30_load_postgis | Loads GeoPackage layers, observations, result tables and the 5 km grid values. Records the run in `catalog.runs` and every file in `catalog.files`. 428 checks (counts and sums against the files; 2026-12-06). Tables whose columns are unchanged are refilled in place in one transaction, so dependent views and grants stay; a grid-layer name collision stops the load; layers of the vintage without a raster are deleted |
| s31_cogs | Every processed raster → `Data/cogs/<vintage>/…` (COG); every COG of the vintage folder registered in `catalog.files` (kind `cog`) with its size, sha256 and WGS 84 footprint (since 2026-12-08; before, COG rows had neither and the DFO Fig. 33 image was missing) |
| s32_db_views | (Re)creates `sql/02_views.sql` and compares the views with the pipeline's tables |
| s31b_display_cogs | Web Mercator display copies of the COGs the map draws → `Data/cogs/_display/<vintage>/` (follow-up F). Reads `grid.layer` (which COG each layer has) in a read-only session and writes nothing to the database: the copies are not data files, so they are not in `catalog.files` or STAC. Runs after s30 or s31 (DASHBOARD.md, "Raster tile speed") |
| s36_stac | STAC 1.1 catalog of the COGs of the current vintage → `Data/public/stac/` (served at `/stac/`), from `catalog.files`, `grid.layer` and the files; writes nothing to the database (DASHBOARD.md, "Data catalog (STAC)") |
| s37_pmtiles | The 21 static `tiles` views → one PMTiles archive `Data/public/pmtiles/static_<sha8>.pmtiles` (served at `/pmtiles/`), each tile built by PostGIS with the SQL Martin runs; writes `infra/api/pmtiles.json` (the file the page uses, via `/api/health`) and one `catalog.files` row (kind `pmtiles`). Runs after s30 or s34 (DASHBOARD.md, "PMTiles") |
| s38_geoparquet | GeoParquet 1.1 bulk tables → `Data/public/parquet/<vintage>/` (served at `/parquet/`): the grid (from `grid.cell`, `grid.layer`, `grid.cell_value` by binary COPY) and its data dictionary, the ready-made areas (`results.area_catalog` + `web.analysis_areas`), the redistributable sightings (`obs.sightings_obis` of datasets with `catalog.obis_datasets.redistribute`, and `web.inat_sightings`); registers the files in `catalog.files` (kind `parquet`). Runs after s35, before s36 (DASHBOARD.md, "Bulk data (GeoParquet)") |
| s35_area_catalog | Precomputes area-analysis results for the 98 ready-made areas, then replaces `results.area_catalog` in one transaction, and checks one against a fresh computation (AREA_ANALYSIS.md) |
| s33_project_postgis | Writes `RightWhaleMap_postgis.qgz` and checks it renders like the working project |

`run_all.py` adds s32, s34 and s35 whenever s30 runs, because a table whose columns change is re-created with CASCADE, s31b whenever s30 or s31 runs (the map's display copies of the COGs), s38 whenever s35 runs (the GeoParquet files hold the grid and the area catalog), and s36 whenever s30, s31 or s38 runs, so the STAC catalog never describes stale COGs or Parquet files. Run them with `Scripts/pipeline/rw.sh --steps s30 s31 s32 s33` (they also run at the end of a full `rw.sh`). **Verification mode writes nothing to the database** (read-only sessions; since 2026-12-06): s30, s32, s34 and s35 only check, s31 checks the existing COGs, s33 writes its project copy to `Data/_verify/`.

## Layout (`sql/01_schema.sql`)
| Schema | Holds |
|---|---|
| `catalog` | `runs` (one row per load, with git commit and the rw_config versions), `files` (every processed file and COG, with sha256 and footprint), `layers` (every loaded table; the `unofficial` flag marks digitized or hand-typed layers), `verification`, `sources` (every data source: license, required credit, terms URL, what it feeds; rebuilt by s34 from `infra/api/sources.csv`) and `obis_datasets` (license and citation per OBIS dataset; s34 from `infra/api/obis_datasets.csv`, written by s40c). The reader role cannot read them: the API serves the same files from its image |
| `reference` | land, boundaries, states, EEZ, contours, labels |
| `regulatory` | critical habitat (U.S. + Canada), U.S. SMAs, Canada 2026 zones, Boston TSS corridors, BOEM wind leases, NOAA ENC shipping layers, DMA/Slow Zone snapshot, 2022 proposed speed zones (schema chosen by `rw_common.schema_for`) |
| `science` | action area, DFO 2025 habitat (unofficial), Duke JJA footprint, temperature regions, NEFSC aerial survey lines and strata |
| `tiles` | one view per vector layer the dashboard draws (23); Martin publishes only this schema (rebuilt by s34). Since cloud-native workstream C (2026-12-08) the page reads the 21 static views from the PMTiles archive that s37 builds from them; Martin serves only `sightings` and `inat_sightings` (plus `grid.cell_tiles`). The 21 static views stay in place, unused, until the next data reload: they are removed from `sql/03_dashboard.sql` in that reload's commit, so their removal rides on the database restore that happens anyway |
| `obs` | `sightings_obis` (24,148; `source_group` = survey/other, iNaturalist, Happywhale, SanctSound acoustic; `coordinateuncertaintyinmeters` kept), `sightings_inat` (405 iNaturalist research-grade, obscured locations; 322 also in OBIS), `emolt_tows` (points, EPSG:4326) |
| `grid` | `cell` (Duke 408 × 518 grid, 5 km, CetMap SRID 910001 + WGS84; `in_model` marks the ~45,200 cells the whale model covers, `ocean` the ~155,800 cells with GEBCO 5 km mean depth < 0, set by s30); `layer` (one row per raster layer: variable × period × vintage, with cell count and sum); `cell_value` (layer_id, cell_id, value; cells in the model or the ocean, since 2026-12-08: about 33.8 M rows); view `v_cell_value` |
| `results` | each CSV from `Data/processed` as a table, e.g. `results.risk_index_monthly_action_area` |

- **Projections:** custom SRIDs 910001 (CetMap_NA, the Duke model's Albers) and 910002 (range LAEA).
- **Vintage:** the current tag is `ais2025_duke12.2_glorys2026-09_obis2026-12-04`, built from `rw_config.py`. The dashboard serves `grid.current_vintage()`: the vintage of the latest load with status `ok` in `catalog.runs`, so a partly loaded new vintage is never shown. Grid values are kept for every vintage, so later refreshes can be compared. Vector and result tables hold the current version and carry `vintage` and `run_id` columns.
- **Size design:** the first design stored text keys on every value row; that load reached 7.8 GB and was stopped. Using integer layer IDs, 4-byte values and model-domain cells only, the database was about 0.8 GB at first; with the Duke uncertainty layers, SDM, gear and area tables it is about 2.1 GB (2,127 MB, 2026-12-06: 363 grid layers, 99 variables). Storing values for ocean cells beyond the whale model too (2026-12-08) took `cell_value` from 14.8 M to 33.8 M rows and the database to about 3.4 GB.

## Area analysis tables (`sql/03_dashboard.sql`, s35)
| Object | Holds |
|---|---|
| `web.analysis_areas` | 98 ready-made areas: `area_id` (`kind:slug`), kind, name, group, order, geometry (4326). Kinds: all 1, sma 10, ca 10, ch 4, wind 39 (grouped by lease number), windstate 12 (state names normalized), dfo 4 (one per category and version; ids from those attributes), port 16, tss 2. The example area and the 8 temperature regions were removed 2026-12-06 |
| `web.mgmt_pieces` | critical habitat, SMA (all and per zone, key `sma:<zone>`) and wind-lease shapes, subdivided to ≤ 128 vertices in SRID 910001 (7,254 pieces), for fast clipping |
| `web.port_corridor_def`, `web.port_lanes`, `web.port_corridors`, view `web.v_port_lanes_unassigned` | shipping approach corridors: definitions (envelope, layers), the grouped routing pieces (with ENC fids), the whole-cell corridor polygons; unassigned pieces (should be none) |
| `results.area_catalog` | one row per ready-made area: area and ocean km², on_grid, annual risk per 1,000 km², peak expected whales, full results (`summary` jsonb), vintage, computed_at |
| grid layers `temperature__{bottomt,sst}_wy_mean_5km_cetmap`, periods `wy2004`…`wy2026` | GLORYS12 water-year means on the 5 km grid (s20), for the area analysis's temperature-by-year chart |
| grid layers `duke_*_se`, `_p05`, `_p95` (2010–2019) | Duke standard error and 5th/95th percentiles, used for the uncertainty ranges |

## Data catalog (STAC)
The COGs are described by a static STAC catalog (step s36; DASHBOARD.md, "Data catalog (STAC)"), at `/stac/catalog.json`. Its item metadata comes from `catalog.files` (path, size, sha256, footprint), `grid.layer` (which variable and period each COG holds; `catalog.files.variable`/`period`/`units` stay empty for COGs) and the files themselves (bands, nodata, statistics, projection). The database is not changed by s36, and the reader role still cannot read `catalog.files`. Its `tables` collection (workstream B) describes the GeoParquet files of s38 from the files' own Parquet metadata.

## Example queries
```sql
-- April relative risk in the action area, by vintage
SELECT * FROM results.v_risk_monthly_action_area WHERE month = 4;

-- risk with monthly vs annual traffic, action area
SELECT month, round(risk_annual_traffic) AS annual, round(risk_monthly_traffic) AS monthly
FROM results.v_risk_traffic_comparison_action_area ORDER BY month;

-- cells in the top 1% of annual risk, with their location (for a map)
SELECT c.cell_id, v.value, ST_AsGeoJSON(c.geom) FROM grid.v_cell_value v JOIN grid.cell c USING (cell_id)
WHERE v.variable = 'risk__risk_index_annual_sum'
  AND v.value > (SELECT percentile_cont(0.99) WITHIN GROUP (ORDER BY value) FROM grid.v_cell_value WHERE variable = 'risk__risk_index_annual_sum');

-- OBIS sightings per Canadian zone class since 2015
SELECT * FROM results.v_gsl_sightings_by_zone_class;

-- ready-made areas ranked by annual relative risk per 1,000 km² of ocean
SELECT name, round(risk_annual_per_1000km2::numeric,1) FROM results.area_catalog WHERE on_grid ORDER BY 2 DESC LIMIT 10;

-- what was loaded, when, from which commit
SELECT run_id, started, vintage, git_commit, status, notes FROM catalog.runs ORDER BY run_id;   -- as the owner; the dashboard's /api/runs shows no commits or notes
```

## Checks (after the code-review fixes, real run 2026-12-06 12:00: s30 428/428 PASS, 363 grid layers, 99 variables; s31 324 COGs; s32 4 PASS + 1 known CLOSE, including the new Gulf of St. Lawrence zone-class comparison; s34 10 PASS. Details below are from 2026-12-05.)
- s30: 276/276 PASS.
- s31: 204 COGs, all valid and value-identical to their sources.
- s32: the views reproduce the pipeline within 0.5% (exact polygon fractions vs the pipeline's 10 × 10 supersampling):
  - whales in the action area: 0.49%
  - whales per critical-habitat unit: 0.24%
  - risk with monthly traffic: 0.02%
  - risk in the action area: 0.51% (CLOSE)
- s33: 20 layers re-pointed and all valid with the same feature counts; layouts render identically, except Fig 2 at 0.17% of pixels.
