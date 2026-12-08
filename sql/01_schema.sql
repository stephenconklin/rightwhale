-- RightWhale database layout (ROADMAP Phase 2). Runs once on first start of the db container (docker-entrypoint-initdb.d),
-- and is safe to re-run by hand (IF NOT EXISTS everywhere). Data is loaded only by Scripts/pipeline/s30_load_postgis.py.
-- Vector/table layers are created by the loader (ogr2ogr-style) in their theme schema; this file defines the fixed parts.

CREATE EXTENSION IF NOT EXISTS postgis;

-- Project map projections as database SRIDs (user range 900000+; PostGIS allows up to 998999)
INSERT INTO spatial_ref_sys (srid, auth_name, auth_srid, proj4text, srtext)
SELECT 910001, 'RW', 910001,
       '+proj=aea +lat_0=34 +lon_0=-78 +lat_1=27.3333333333333 +lat_2=40.6666666666667 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs',
       'PROJCS["CetMap_NA (Duke MGEL Albers Equal Area)",GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]],PROJECTION["Albers_Conic_Equal_Area"],PARAMETER["latitude_of_center",34],PARAMETER["longitude_of_center",-78],PARAMETER["standard_parallel_1",27.3333333333333],PARAMETER["standard_parallel_2",40.6666666666667],PARAMETER["false_easting",0],PARAMETER["false_northing",0],UNIT["metre",1]]'
WHERE NOT EXISTS (SELECT 1 FROM spatial_ref_sys WHERE srid = 910001);
INSERT INTO spatial_ref_sys (srid, auth_name, auth_srid, proj4text, srtext)
SELECT 910002, 'RW', 910002,
       '+proj=laea +lat_0=45 +lon_0=-56.5 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs',
       'PROJCS["NARW range LAEA (lat0 45, lon0 -56.5)",GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]],PROJECTION["Lambert_Azimuthal_Equal_Area"],PARAMETER["latitude_of_center",45],PARAMETER["longitude_of_center",-56.5],PARAMETER["false_easting",0],PARAMETER["false_northing",0],UNIT["metre",1]]'
WHERE NOT EXISTS (SELECT 1 FROM spatial_ref_sys WHERE srid = 910002);

CREATE SCHEMA IF NOT EXISTS catalog;     -- sources, runs, files (incl. COG catalog), verification
CREATE SCHEMA IF NOT EXISTS reference;   -- land, boundaries, EEZ, contours, labels
CREATE SCHEMA IF NOT EXISTS regulatory;  -- critical habitat, speed zones, TSS
CREATE SCHEMA IF NOT EXISTS science;     -- DFO 2025 habitat, model footprint, temperature regions, action area
CREATE SCHEMA IF NOT EXISTS obs;         -- sightings, eMOLT tows, survey effort (later)
CREATE SCHEMA IF NOT EXISTS grid;        -- the Duke 5 km analysis grid and its values
CREATE SCHEMA IF NOT EXISTS results;     -- the pipeline's result tables (CSV outputs)
CREATE SCHEMA IF NOT EXISTS staging;     -- loader workspace; emptied after each load

-- ---------------- catalog ----------------
CREATE TABLE IF NOT EXISTS catalog.runs (
  run_id      serial PRIMARY KEY,
  started     timestamptz NOT NULL DEFAULT now(),
  finished    timestamptz,
  kind        text NOT NULL,                      -- 'load', 'cog', ...
  vintage     text NOT NULL,                      -- data versions tag, e.g. 'ais2025_duke12.2_glorys2026-09'
  git_commit  text,
  config      jsonb,                              -- rw_config.py values at load time
  status      text NOT NULL DEFAULT 'running',    -- running | ok | failed
  notes       text
);
-- sources and licenses: rebuilt by pipeline step s34 from infra/api/sources.csv (workstream L, 2026-12-08); same columns here
CREATE TABLE IF NOT EXISTS catalog.sources (
  source_id   text PRIMARY KEY,                   -- D01, D02 ... (DATA_SOURCES.md); CG / CG-SDM = the project's own derived data
  name text NOT NULL, provider text NOT NULL, license_spdx text NOT NULL, license_name text NOT NULL, license_url text,
  terms_url text NOT NULL, credit text NOT NULL, short_credit text, doi text, conditions text, checked date NOT NULL,
  feeds text[] NOT NULL                           -- var:/cog:/tile:/sightings:/api: patterns and 'area' (infra/api/credits.py)
);
CREATE TABLE IF NOT EXISTS catalog.files (
  file_id     serial PRIMARY KEY,
  run_id      int REFERENCES catalog.runs,
  path        text NOT NULL,                      -- relative to the project folder
  kind        text NOT NULL,                      -- raster | cog | table | vector
  theme       text, variable text, period text,
  vintage     text NOT NULL,
  crs         text, units text, bands int, bytes bigint, sha256 text,
  footprint   geometry(MultiPolygon, 4326),
  loaded_as   text,                               -- schema.table when loaded into the database
  created     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (path, vintage)
);
CREATE INDEX IF NOT EXISTS files_fp_gix ON catalog.files USING gist (footprint);
CREATE TABLE IF NOT EXISTS catalog.verification (
  run_id int REFERENCES catalog.runs, checked timestamptz, step text, output text, status text, detail text
);
CREATE TABLE IF NOT EXISTS catalog.layers (       -- every loaded table, with provenance
  table_name  text PRIMARY KEY,                   -- schema.table
  source_file text, source_layer text, vintage text, run_id int REFERENCES catalog.runs,
  features    int, geom_type text, unofficial boolean DEFAULT false, description text
);

-- ---------------- grid ----------------
CREATE TABLE IF NOT EXISTS grid.cell (
  cell_id  int PRIMARY KEY,                       -- row * 408 + col (Duke grid 408 wide x 518 tall)
  row      int NOT NULL, col int NOT NULL,
  geom_cm  geometry(Polygon, 910001) NOT NULL,    -- 5 km square in CetMap_NA
  geom     geometry(Polygon, 4326) NOT NULL,      -- same cell in WGS84 (for web maps)
  in_model boolean NOT NULL DEFAULT false,        -- valid in at least one month of the Duke model
  ocean    boolean NOT NULL DEFAULT false         -- GEBCO 2026 mean depth < 0 on the 5 km grid (s06 cov_depth_m_5km; set by s30)
);
CREATE INDEX IF NOT EXISTS cell_geom_gix ON grid.cell USING gist (geom);
CREATE INDEX IF NOT EXISTS cell_geomcm_gix ON grid.cell USING gist (geom_cm);
-- One row per loaded raster layer (variable x period x vintage); values in grid.cell_value for cells in the Duke model
-- or in the ocean (grid.cell.in_model OR ocean; model-domain cells only until 2026-12-08, which left temperature, SDM and
-- traffic beyond the whale model without values). Redesigned 2026-12-05: text keys per value row made the first load 7.8 GB.
CREATE TABLE IF NOT EXISTS grid.layer (
  layer_id    serial PRIMARY KEY,
  variable    text NOT NULL,
  period      text NOT NULL,                     -- '01'..'12', 'annual', 'all', or a water year 'wy2004'..'wy2026'
  vintage     text NOT NULL,
  units       text,
  source_path text,
  run_id      int REFERENCES catalog.runs,
  n_cells     int,
  sum_value   double precision,
  UNIQUE (variable, period, vintage)
);
CREATE TABLE IF NOT EXISTS grid.cell_value (
  layer_id int  NOT NULL REFERENCES grid.layer ON DELETE CASCADE,
  cell_id  int  NOT NULL,                         -- grid.cell.cell_id (no FK, for load speed; ids are generated from the grid)
  value    real NOT NULL,
  PRIMARY KEY (layer_id, cell_id)
);
CREATE OR REPLACE VIEW grid.v_cell_value AS
  SELECT l.variable, l.period, l.vintage, v.cell_id, v.value FROM grid.cell_value v JOIN grid.layer l USING (layer_id);
