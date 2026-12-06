-- Dashboard support (ROADMAP Phase 3). Applied by s34_dashboard_db.py (idempotent).

-- web-mercator copy of the grid for fast vector tiles
ALTER TABLE grid.cell ADD COLUMN IF NOT EXISTS geom_3857 geometry(Polygon, 3857);
UPDATE grid.cell SET geom_3857 = ST_Transform(geom, 3857) WHERE geom_3857 IS NULL;
CREATE INDEX IF NOT EXISTS cell_geom3857_gix ON grid.cell USING gist (geom_3857);

-- Martin function source: /tiles/cell_tiles/{z}/{x}/{y}?variable=...&period=...&vintage=...
-- Returns the model-domain cells of one grid layer with their value (layer 'cells').
CREATE OR REPLACE FUNCTION grid.cell_tiles(z integer, x integer, y integer, query_params json)
RETURNS bytea LANGUAGE plpgsql STABLE PARALLEL SAFE AS $$
DECLARE mvt bytea; lid int; env geometry;
BEGIN
  SELECT layer_id INTO lid FROM grid.layer
   WHERE variable = query_params->>'variable'
     AND period = coalesce(query_params->>'period', 'annual')
     AND vintage = coalesce(query_params->>'vintage', (SELECT max(vintage) FROM grid.layer));
  IF lid IS NULL THEN RETURN NULL; END IF;
  env := ST_TileEnvelope(z, x, y);
  SELECT ST_AsMVT(t, 'cells', 4096, 'geom') INTO mvt FROM (
    SELECT c.cell_id, v.value, ST_AsMVTGeom(c.geom_3857, env, 4096, 8, true) AS geom
    FROM grid.cell_value v JOIN grid.cell c USING (cell_id)
    WHERE v.layer_id = lid AND c.geom_3857 && env) t;
  RETURN mvt;
END $$;

-- Speed-zone compliance (NOAA metrics, D30): share of distance by vessels >= 65 ft travelled above 10 kn, per SMA and season
CREATE OR REPLACE VIEW results.v_sma_compliance AS
SELECT zone_name, season_nov_oct AS season,
       sum(sog_class_dist_nm) AS dist_nm_ge65ft,
       sum(sog_class_dist_nm) FILTER (WHERE sog_class <> '≤10 knots') / nullif(sum(sog_class_dist_nm), 0) * 100 AS pct_dist_over_10kn,
       sum(sog_class_dist_nm) FILTER (WHERE sog_class IN ('12-15 knots', '>15 knots')) / nullif(sum(sog_class_dist_nm), 0) * 100 AS pct_dist_over_12kn
FROM results.speedzones__noaa_speedzone_distance_by_speed_class_2008_2026
WHERE vessel_size_class IN ('65-350 ft', '350+ ft')
GROUP BY 1, 2;

-- Cumulative-index scenario: I = E x (wv*D_vessel + wg*D_gear + ww*D_wind), summed over action-area cells per month.
-- With weights (1, 1, 0.3) this reproduces results.cumulative__cumulative_index_monthly (checked by s34).
CREATE OR REPLACE FUNCTION results.cumulative_scenario(wv double precision, wg double precision, ww double precision,
                                                       p_vintage text DEFAULT NULL)
RETURNS TABLE (month int, index_total double precision) LANGUAGE sql STABLE AS $$
  WITH vt AS (SELECT coalesce(p_vintage, (SELECT max(vintage) FROM grid.layer)) AS v),
  d AS (SELECT v.cell_id,
               max(v.value) FILTER (WHERE l.variable = 'cumulative__stressor_vessel_traffic_0to1') AS dv,
               max(v.value) FILTER (WHERE l.variable = 'cumulative__stressor_fixed_gear_0to1')    AS dg,
               max(v.value) FILTER (WHERE l.variable = 'cumulative__stressor_wind_lease_0to1')     AS dw
        FROM grid.cell_value v JOIN grid.layer l USING (layer_id), vt
        WHERE l.vintage = vt.v AND l.variable LIKE 'cumulative__stressor_%' GROUP BY v.cell_id)
  SELECT l.period::int, sum(v.value / 100.0 * 25 * (wv * coalesce(d.dv, 0) + wg * coalesce(d.dg, 0) + ww * coalesce(d.dw, 0)))
  FROM grid.cell_value v JOIN grid.layer l USING (layer_id) JOIN d USING (cell_id), vt
  WHERE l.variable = 'duke_density_2010_2019' AND l.vintage = vt.v
  GROUP BY 1 ORDER BY 1 $$;

-- slim views published as map tiles (schema web); the full observation tables stay unpublished
CREATE SCHEMA IF NOT EXISTS web;
CREATE OR REPLACE VIEW web.sightings AS
SELECT row_number() OVER ()::int AS gid,
       coalesce(date_year::int, substring(eventdate FROM '([0-9]{4})')::int) AS year,
       coalesce(month::int,
                CASE WHEN eventdate ~ '^[0-9]{4}-[0-9]{2}' THEN substr(eventdate, 6, 2)::int
                     WHEN eventdate ~ '^[0-9]{1,2}/' THEN split_part(eventdate, '/', 1)::int END) AS month,
       geom,
       source_group,                                   -- 'survey/other', 'iNaturalist', 'Happywhale', 'SanctSound acoustic'
       coordinateuncertaintyinmeters::real AS unc_m
FROM obs.sightings_obis WHERE geom IS NOT NULL;

-- community sightings: iNaturalist research grade, Creative Commons-licensed records only (attribution shown in the map
-- popup). Locations are iNaturalist's public, obscured positions (~28 km); acc_m is drawn as a circle, never refined.
DROP VIEW IF EXISTS web.inat_sightings;
CREATE VIEW web.inat_sightings AS
SELECT row_number() OVER (ORDER BY inat_id)::int AS gid, inat_id::bigint AS inat_id, observed_on,
       substr(observed_on, 1, 4)::int AS year, substr(observed_on, 6, 2)::int AS month,
       coalesce(public_positional_accuracy_m, 0)::real AS acc_m, (obscured::text = 'True') AS obscured,
       license_code AS license, observer_login AS observer, url, geom
FROM obs.sightings_inat
WHERE geom IS NOT NULL AND license_code IS NOT NULL AND observed_on IS NOT NULL
  AND public_positional_accuracy_m <= 50000;   -- 10 records state 58-610 km (place = 'United States' etc.): no usable location

-- ---------------- map labels (published by Martin from schema web) ----------------
-- stored as tables (rebuilt by s34) so label points are not recomputed for every tile
-- label point of a polygon: centre of its largest inscribed circle, computed in CetMap_NA (equal-area metres)
CREATE OR REPLACE FUNCTION web.label_point(g geometry) RETURNS geometry LANGUAGE sql IMMUTABLE PARALLEL SAFE AS
$$ SELECT ST_Transform((ST_MaximumInscribedCircle(ST_Transform(g, 910001))).center, 4326) $$;

DROP TABLE IF EXISTS web.label_states;
CREATE TABLE web.label_states AS
SELECT row_number() OVER ()::int AS gid, name, postal, adm0_a3 AS country,
       round((ST_Area(geom::geography) / 1e6)::numeric)::int AS area_km2, web.label_point(geom) AS geom
FROM reference.ref_states_provinces_ne10m;

DROP TABLE IF EXISTS web.label_places;
CREATE TABLE web.label_places AS          -- 42 hand-placed points (approximate label positions, not survey positions)
SELECT row_number() OVER (ORDER BY priority, name)::int AS gid, name, class, map_scale, priority, ST_GeometryN(geom, 1) AS geom
FROM reference.ref_places_labels;

DROP TABLE IF EXISTS web.label_undersea;
CREATE TABLE web.label_undersea AS        -- GEBCO/IHO undersea feature names; skipped where a hand-placed label has the same name
SELECT row_number() OVER ()::int AS gid, u.name || ' ' || u.type AS name, u.type, ST_GeometryN(u.geom, 1) AS geom
FROM reference.ref_undersea_features_gebco u
WHERE NOT EXISTS (SELECT 1 FROM reference.ref_places_labels p WHERE p.name = u.name || ' ' || u.type);

DROP TABLE IF EXISTS web.label_zones;
CREATE TABLE web.label_zones AS           -- one label per polygon; overlay = the dashboard overlay id it belongs to
SELECT row_number() OVER ()::int AS gid, * FROM (
  SELECT 'sma' AS overlay, zone_name || ' SMA' AS label, web.label_point(geom) AS geom FROM regulatory.speed_zones_us_sma
  UNION ALL
  SELECT 'ch', CASE WHEN country = 'USA' THEN regexp_replace(unit, '^Unit ([0-9]+) (.*)$', 'Critical habitat Unit \1: \2')
                    ELSE 'Critical habitat: ' || replace(unit, ' (Bassin)', '') END, web.label_point(geom)
  FROM regulatory.narw_critical_habitat_us_ca
  UNION ALL
  SELECT 'ca', zone_name, web.label_point(geom) FROM regulatory.speed_zones_ca_tc_2026
  UNION ALL
  SELECT CASE WHEN version = 'isobath-refined' THEN 'dfo2' ELSE 'dfo' END, category || ' (DFO 2025, ' || version || ')', web.label_point(geom)
  FROM science.dfo_2025_important_habitat_digitized
  UNION ALL
  SELECT 'aa', 'Example project area (mock)', web.label_point(geom) FROM science.action_area
  UNION ALL
  SELECT 'tss', 'Boston TSS ' || scheme, web.label_point(geom) FROM regulatory.boston_tss_corridors
  UNION ALL
  SELECT 'wind', coalesce(nullif(project_name_1, ''), lease_number), web.label_point(geom) FROM regulatory.wind_leases_boem
  WHERE ST_Intersects(geom, ST_MakeEnvelope(-82, 24, -50, 52, 4326))
  UNION ALL
  SELECT 'prop', ssz || ' (proposed 2022, withdrawn)', web.label_point(geom) FROM regulatory.speed_zones_us_proposed_2022
  UNION ALL
  SELECT 'dma', name || ' Slow Zone (to ' || initcap(substr(expdate, 1, 6)) || ')', web.label_point(geom) FROM regulatory.speed_zones_us_dma_snapshot
  UNION ALL
  SELECT 'ship', objnam, web.label_point(geom) FROM regulatory.shipping_regs_enc
  WHERE objnam IS NOT NULL AND themelayer <> 'Speed Restrictions/Right Whales'
  UNION ALL
  SELECT 'survey', location, ST_LineInterpolatePoint(ST_GeometryN(geom, 1), 0.5) FROM science.nefsc_aerial_survey_lines
  UNION ALL
  SELECT 'regions', region, web.label_point(geom) FROM science.temperature_regions
  UNION ALL
  SELECT 'seafeat', name || ' ' || type, ST_LineInterpolatePoint(ST_GeometryN(geom, 1), 0.5) FROM reference.ref_undersea_features_gebco_lines
  UNION ALL
  SELECT 'seafeat', name || ' ' || type, web.label_point(geom) FROM reference.ref_undersea_features_gebco_polygons
) z;
ALTER TABLE web.label_states ALTER COLUMN geom TYPE geometry(Point, 4326); ALTER TABLE web.label_states ADD PRIMARY KEY (gid); CREATE INDEX ON web.label_states USING gist (geom);
ALTER TABLE web.label_places ALTER COLUMN geom TYPE geometry(Point, 4326); ALTER TABLE web.label_places ADD PRIMARY KEY (gid); CREATE INDEX ON web.label_places USING gist (geom);
ALTER TABLE web.label_undersea ALTER COLUMN geom TYPE geometry(Point, 4326); ALTER TABLE web.label_undersea ADD PRIMARY KEY (gid); CREATE INDEX ON web.label_undersea USING gist (geom);
ALTER TABLE web.label_zones ALTER COLUMN geom TYPE geometry(Point, 4326); ALTER TABLE web.label_zones ADD PRIMARY KEY (gid); CREATE INDEX ON web.label_zones USING gist (geom);

-- GEBCO undersea feature lines and area outlines as one line layer for the map
DROP TABLE IF EXISTS web.undersea_shapes;
CREATE TABLE web.undersea_shapes AS
SELECT row_number() OVER ()::int AS gid, name || ' ' || type AS name, kind, geom::geometry(MultiLineString, 4326) AS geom FROM (
  SELECT name, type, 'line' AS kind, ST_Multi(geom) AS geom FROM reference.ref_undersea_features_gebco_lines
  UNION ALL
  SELECT name, type, 'area', ST_Multi(ST_Boundary(geom)) FROM reference.ref_undersea_features_gebco_polygons) u;
ALTER TABLE web.undersea_shapes ADD PRIMARY KEY (gid); CREATE INDEX ON web.undersea_shapes USING gist (geom);

-- ---------------- area analysis: catalog of ready-made areas (Documents/AREA_ANALYSIS.md) ----------------
CREATE OR REPLACE FUNCTION web.slug(t text) RETURNS text LANGUAGE sql IMMUTABLE AS
$$ SELECT trim(BOTH '-' FROM lower(regexp_replace(coalesce(t, ''), '[^A-Za-z0-9]+', '-', 'g'))) $$;
CREATE OR REPLACE FUNCTION web.polys(g geometry) RETURNS geometry LANGUAGE sql IMMUTABLE AS
$$ SELECT ST_Multi(ST_CollectionExtract(ST_MakeValid(g), 3)) $$;

DROP TABLE IF EXISTS web.analysis_areas;
CREATE TABLE web.analysis_areas AS
SELECT * FROM (
  SELECT 'example:action-area' AS area_id, 'example' AS kind, 'Example project area (mock Section 7 action area)' AS name,
         'Example' AS grp, 0 AS ord, web.polys(geom) AS geom FROM science.action_area
  UNION ALL
  SELECT 'sma:' || web.slug(zone_name), 'sma', zone_name || ' SMA (' || start_mmdd || ' to ' || end_mmdd || ')', 'U.S. Seasonal Management Areas', 1, web.polys(geom)
  FROM regulatory.speed_zones_us_sma
  UNION ALL
  SELECT 'ch:' || web.slug(unit), 'ch', CASE WHEN country = 'USA' THEN 'Critical habitat ' || unit ELSE 'Critical habitat (Canada): ' || replace(unit, ' (Bassin)', '') END,
         'Critical habitat', 2, web.polys(geom) FROM regulatory.narw_critical_habitat_us_ca
  UNION ALL
  SELECT 'windstate:' || web.slug(st), 'windstate', 'All wind leases off ' || st, 'Wind leases, by state', 3, web.polys(ST_Union(ST_MakeValid(geom)))
  FROM (SELECT geom, CASE replace(trim(state), 'Massachussets', 'Massachusetts')     -- BOEM spelling and format variants
                       WHEN 'NY/NJ' THEN 'New York / New Jersey' WHEN 'Delaware/Maryland' THEN 'Delaware / Maryland'
                       ELSE replace(trim(state), 'Massachussets', 'Massachusetts') END AS st
        FROM regulatory.wind_leases_boem WHERE state IS NOT NULL AND ST_Intersects(geom, ST_MakeEnvelope(-82, 24, -60, 47, 4326))) w GROUP BY st
  UNION ALL
  SELECT 'wind:' || web.slug(lease_number), 'wind', coalesce(nullif(max(project_name_1), '') || ' (' || lease_number || ')', lease_number || ' (' || max(company) || ')'),
         'Wind leases', 4, web.polys(ST_Union(ST_MakeValid(geom))) FROM regulatory.wind_leases_boem    -- some leases have several rows
  WHERE ST_Intersects(geom, ST_MakeEnvelope(-82, 24, -60, 47, 4326)) GROUP BY lease_number
  UNION ALL
  SELECT 'region:' || web.slug(region), 'region', region, 'Temperature analysis regions', 5, web.polys(geom) FROM science.temperature_regions
  UNION ALL
  SELECT 'ca:' || web.slug(zone_name), 'ca', 'Canada 2026: ' || zone_name, 'Canadian speed zones (2026, unofficial)', 6, web.polys(geom)
  FROM regulatory.speed_zones_ca_tc_2026
  UNION ALL
  SELECT 'dfo:' || web.slug(category || ' ' || version) || '-' || row_number() OVER (PARTITION BY category, version ORDER BY fid), 'dfo',
         category || ' (DFO 2025, ' || version || ') ' || row_number() OVER (PARTITION BY category, version ORDER BY fid), 'DFO 2025 habitat (unofficial)', 7, web.polys(geom)
  FROM science.dfo_2025_important_habitat_digitized
) a WHERE geom IS NOT NULL AND NOT ST_IsEmpty(geom);
ALTER TABLE web.analysis_areas ADD PRIMARY KEY (area_id);
ALTER TABLE web.analysis_areas ALTER COLUMN geom TYPE geometry(MultiPolygon, 4326);
ALTER TABLE web.analysis_areas ADD COLUMN area_km2 real;
UPDATE web.analysis_areas SET area_km2 = ST_Area(geom::geography) / 1e6;
CREATE INDEX ON web.analysis_areas USING gist (geom);

-- management areas dissolved and cut into small pieces (CetMap_NA), so the area analysis can intersect them quickly;
-- pieces of one key do not overlap, so areas of intersections can be summed
DROP TABLE IF EXISTS web.mgmt_pieces;
CREATE TABLE web.mgmt_pieces AS
WITH src AS (
  SELECT 'ch' AS key, ST_Union(ST_MakeValid(geom)) AS g FROM regulatory.narw_critical_habitat_us_ca
  UNION ALL SELECT 'sma', ST_Union(ST_MakeValid(geom)) FROM regulatory.speed_zones_us_sma
  UNION ALL SELECT 'wind', ST_Union(ST_MakeValid(geom)) FROM regulatory.wind_leases_boem WHERE ST_Intersects(geom, ST_MakeEnvelope(-82, 24, -60, 47, 4326))
  UNION ALL SELECT 'sma:' || zone_name, ST_Union(ST_MakeValid(geom)) FROM regulatory.speed_zones_us_sma GROUP BY zone_name)
SELECT key, ST_Subdivide(ST_Transform(ST_CollectionExtract(ST_MakeValid(g), 3), 910001), 128)::geometry(Polygon, 910001) AS geom_cm FROM src;
CREATE INDEX ON web.mgmt_pieces USING gist (geom_cm); CREATE INDEX ON web.mgmt_pieces (key);
