# PostGIS database (ROADMAP Phase 2)

The `rightwhale` database runs in Docker (OrbStack on the Mac; the same compose file works on a Linux server). It is loaded only by the pipeline. The files in `Data/processed` stay the source of truth, and the database is a queryable copy with history.

## Start, stop, connect
```
cd ~/Documents/ConklinGeospatial/Projects/RightWhale/infra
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
| s30_load_postgis | Loads GeoPackage layers, observations, result tables and the 5 km grid values. Records the run in `catalog.runs` and every file in `catalog.files`. 276 checks (counts and sums against the files) |
| s31_cogs | Every processed raster → `Data/cogs/<vintage>/…` (COG); registered in `catalog.files` (kind `cog`) |
| s32_db_views | (Re)creates `sql/02_views.sql` and compares the views with the pipeline's tables |
| s33_project_postgis | Writes `RightWhaleMap_postgis.qgz` and checks it renders like the working project |

Run them with `Scripts/pipeline/rw.sh --steps s30 s31 s32 s33` (they also run at the end of a full `rw.sh`). In verification mode, s30 only checks.

## Layout (`sql/01_schema.sql`)
| Schema | Holds |
|---|---|
| `catalog` | `runs` (one row per load, with git commit and the rw_config versions), `files` (every processed file and COG, with sha256 and footprint), `layers` (every loaded table; the `unofficial` flag marks digitized or hand-typed layers), `verification` |
| `reference` | land, boundaries, states, EEZ, contours, labels |
| `regulatory` | critical habitat (U.S. + Canada), U.S. SMAs, Canada 2026 zones, Boston TSS corridors |
| `science` | action area, DFO 2025 habitat (unofficial), Duke JJA footprint, temperature regions |
| `obs` | `sightings_obis` (24,148; `source_group` = survey/other, iNaturalist, Happywhale, SanctSound acoustic; `coordinateuncertaintyinmeters` kept), `sightings_inat` (405 iNaturalist research-grade, obscured locations; 322 also in OBIS), `emolt_tows` (points, EPSG:4326) |
| `grid` | `cell` (Duke 408 × 518 grid, 5 km, CetMap SRID 910001 + WGS84; `in_model` marks the ~45,000 cells the whale model covers); `layer` (one row per raster layer: variable × period × vintage, with cell count and sum); `cell_value` (layer_id, cell_id, value, model-domain cells only); view `v_cell_value` |
| `results` | each CSV from `Data/processed` as a table, e.g. `results.risk_index_monthly_action_area` |

- **Projections:** custom SRIDs 910001 (CetMap_NA, the Duke model's Albers) and 910002 (range LAEA).
- **Vintage:** the current tag is `ais2025_duke12.2_glorys2026-09_obis2026-12-04`, built from `rw_config.py`. Grid values are kept for every vintage, so later refreshes can be compared. Vector and result tables hold the current version and carry `vintage` and `run_id` columns.
- **Size design:** the first design stored text keys on every value row; that load reached 7.8 GB and was stopped. Using integer layer IDs, 4-byte values and model-domain cells only, the database is about 0.8 GB.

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

-- what was loaded, when, from which commit
SELECT run_id, started, vintage, git_commit, status, notes FROM catalog.runs ORDER BY run_id;
```

## Checks (2026-12-05)
- s30: 276/276 PASS.
- s31: 204 COGs, all valid and value-identical to their sources.
- s32: the views reproduce the pipeline within 0.5% (exact polygon fractions vs the pipeline's 10 × 10 supersampling):
  - whales in the action area: 0.49%
  - whales per critical-habitat unit: 0.24%
  - risk with monthly traffic: 0.02%
  - risk in the action area: 0.51% (CLOSE)
- s33: 20 layers re-pointed and all valid with the same feature counts; layouts render identically, except Fig 2 at 0.17% of pixels.
