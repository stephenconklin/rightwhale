-- Dashboard support (ROADMAP Phase 3). Applied by s34_dashboard_db.py (idempotent).
-- the tile-source views (end of this file) depend on web.* objects that are re-created below: drop them first
DROP SCHEMA IF EXISTS tiles CASCADE;


-- web-mercator copy of the grid for fast vector tiles
ALTER TABLE grid.cell ADD COLUMN IF NOT EXISTS geom_3857 geometry(Polygon, 3857);
UPDATE grid.cell SET geom_3857 = ST_Transform(geom, 3857) WHERE geom_3857 IS NULL;
CREATE INDEX IF NOT EXISTS cell_geom3857_gix ON grid.cell USING gist (geom_3857);

-- Martin function source: /tiles/cell_tiles/{z}/{x}/{y}?variable=...&period=...&vintage=...
-- Returns the model-domain cells of one grid layer with their value (layer 'cells').
-- Current vintage = the vintage of the latest successful load (catalog.runs), not the alphabetically largest tag, so a
-- partly loaded new vintage is never served (code review API-08). Falls back to max(vintage) before any run is recorded.
CREATE OR REPLACE FUNCTION grid.current_vintage() RETURNS text LANGUAGE sql STABLE PARALLEL SAFE AS $$
  SELECT coalesce((SELECT r.vintage FROM catalog.runs r
                    WHERE r.kind = 'load' AND r.status = 'ok' AND EXISTS (SELECT 1 FROM grid.layer l WHERE l.vintage = r.vintage)
                    ORDER BY r.run_id DESC LIMIT 1),
                  (SELECT max(vintage) FROM grid.layer))
$$;

CREATE OR REPLACE FUNCTION grid.cell_tiles(z integer, x integer, y integer, query_params json)
RETURNS bytea LANGUAGE plpgsql STABLE PARALLEL SAFE AS $$
DECLARE mvt bytea; lid int; env geometry;
BEGIN
  SELECT layer_id INTO lid FROM grid.layer
   WHERE variable = query_params->>'variable'
     AND period = coalesce(query_params->>'period', 'annual')
     AND vintage = coalesce(query_params->>'vintage', grid.current_vintage());
  IF lid IS NULL THEN RETURN NULL; END IF;
  -- below zoom 5 one tile would hold most of the grid; the dashboard draws the COG raster there (code review SEC-05)
  IF z < 5 THEN RETURN NULL; END IF;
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
  WITH vt AS (SELECT coalesce(p_vintage, grid.current_vintage()) AS v),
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
-- gid from the record's own id (no window function: location filters reach the spatial index, and ids are stable; SQL-04)
CREATE OR REPLACE VIEW web.sightings AS
SELECT hashtext(id::text) AS gid,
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
SELECT inat_id::int AS gid, inat_id::bigint AS inat_id, observed_on,                       -- stable id (SQL-04)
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

-- ---------------------------------------------------------------------------------------------------------------
-- Shipping approach corridors (2026-12-06). Individual lanes are narrower than the 5 km grid (traffic lanes ~2.9 km,
-- separation zones ~1.7 km), so each port's routing measures (traffic lanes, separation zones, precautionary areas,
-- recommended routes; fairways for the Nantucket-Ambrose route) are grouped, and the analysis area is EVERY 5 km CELL
-- the group crosses (whole cells, so a cell's average traffic and whales count in full). Membership: pieces whose
-- centroid lies in the corridor's envelope, plus precautionary areas within 500 m of a member (the junction areas,
-- e.g. south-east of Nantucket where the Boston and Nantucket-Ambrose lanes meet, count for both).
DROP TABLE IF EXISTS web.port_corridor_def CASCADE;
CREATE TABLE web.port_corridor_def (slug text PRIMARY KEY, name text NOT NULL, ord int NOT NULL, env geometry(MultiPolygon, 4326) NOT NULL,
                                    themes text[] NOT NULL);
INSERT INTO web.port_corridor_def (slug, name, ord, env, themes)
SELECT slug, name, ord, ST_Multi(env), themes FROM (VALUES
  ('mount-desert',  'Mount Desert Island / Frenchman Bay recommended routes, Maine', 1,  ST_MakeEnvelope(-68.40, 43.90, -67.80, 44.40, 4326), '{Recommended Routes}'::text[]),
  ('penobscot-bay', 'Penobscot Bay recommended route, Maine',                        2,  ST_MakeEnvelope(-69.20, 43.90, -68.80, 44.30, 4326), '{Recommended Routes}'),
  ('sheepscot',     'Sheepscot River recommended route, Maine',                      3,  ST_MakeEnvelope(-69.80, 43.70, -69.60, 43.95, 4326), '{Recommended Routes}'),
  ('portland-me',   'Portland, Maine approaches (TSS)',                              4,  ST_MakeEnvelope(-70.60, 43.00, -69.30, 43.90, 4326), '{L}'),
  ('boston',        'Boston approaches (TSS, 2007-)',                                5,  ST_MakeEnvelope(-71.00, 40.75, -68.90, 42.60, 4326), '{L}'),
  ('narragansett-buzzards', 'Narragansett Bay and Buzzards Bay approaches (TSS)',    6,  ST_MakeEnvelope(-72.20, 40.95, -70.60, 41.70, 4326), '{L,Recommended Routes}'),
  ('nantucket-ambrose', 'Nantucket to Ambrose route (TSS lanes and safety fairways)', 7,
       -- ST_Union, not ST_Collect: the rectangles overlap, and a collection of overlapping polygons is an invalid MultiPolygon
       -- (ST_Within is not reliable on it; SQL-02). The Ambrose end lies in this corridor and in new-york-nj: by design (both
       -- routes use the Ambrose approach; decided 2026-12-06), like the junction precautionary areas.
       ST_Union(ARRAY[ST_MakeEnvelope(-70.30, 40.30, -69.20, 40.70, 4326), ST_MakeEnvelope(-73.40, 40.36, -73.00, 40.56, 4326),
                      ST_MakeEnvelope(-73.20, 40.20, -70.10, 40.70, 4326)]), '{L,Shipping Fairways Lanes and Zones}'),
  ('western-lis',   'Western Long Island Sound recommended route',                   8,  ST_MakeEnvelope(-73.90, 40.75, -73.50, 41.00, 4326), '{Recommended Routes}'),
  ('new-york-nj',   'New York / New Jersey approaches (Ambrose TSS)',                9,  ST_MakeEnvelope(-74.10, 39.70, -73.00, 40.70, 4326), '{L}'),
  ('delaware-bay',  'Delaware Bay approaches (TSS)',                                 10, ST_MakeEnvelope(-75.30, 38.30, -74.30, 39.00, 4326), '{L}'),
  ('chesapeake-bay','Chesapeake Bay approaches (TSS)',                               11, ST_MakeEnvelope(-76.20, 36.60, -75.30, 37.20, 4326), '{L}'),
  ('cape-fear',     'Cape Fear River approaches, Wilmington NC (TSS)',               12, ST_MakeEnvelope(-78.60, 33.30, -77.70, 34.00, 4326), '{L}'),
  ('brunswick-ga',  'Brunswick (St. Simons Sound) approaches, Georgia',              13, ST_MakeEnvelope(-81.50, 30.80, -80.60, 31.30, 4326), '{L}'),
  ('jacksonville',  'Jacksonville (St. Johns River) approaches, Florida',            14, ST_MakeEnvelope(-81.50, 30.20, -80.60, 30.70, 4326), '{L}'),
  ('port-everglades','Port Everglades precautionary area, Florida',                  15, ST_MakeEnvelope(-80.20, 26.00, -80.00, 26.20, 4326), '{L}'),
  ('miami',         'Miami precautionary area, Florida',                             16, ST_MakeEnvelope(-80.20, 25.70, -80.00, 25.85, 4326), '{L}')
) v(slug, name, ord, env, themes);
-- 'L' = traffic separation schemes, traffic lanes and precautionary areas; the Gulf of Mexico fairway (off the grid) is left out
DROP TABLE IF EXISTS web.port_lanes CASCADE;
CREATE TABLE web.port_lanes AS
WITH lanes AS (SELECT fid, themelayer, geom FROM regulatory.shipping_regs_enc
               WHERE themelayer IN ('Traffic Separation Schemes', 'Traffic Separation Schemes/Traffic Lanes', 'Precautionary Areas',
                                    'Recommended Routes', 'Shipping Fairways Lanes and Zones')),
core AS (SELECT d.slug, l.fid, l.geom FROM web.port_corridor_def d JOIN lanes l
           ON ST_Within(ST_PointOnSurface(l.geom), d.env)
          AND l.themelayer = ANY (CASE WHEN 'L' = ANY (d.themes)
                                       THEN array_remove(d.themes, 'L') || ARRAY['Traffic Separation Schemes', 'Traffic Separation Schemes/Traffic Lanes', 'Precautionary Areas']
                                       ELSE d.themes END)),
junction AS (SELECT DISTINCT c.slug, l.fid, l.geom FROM core c JOIN lanes l
               ON l.themelayer = 'Precautionary Areas' AND ST_DWithin(l.geom::geography, c.geom::geography, 500)
             WHERE NOT EXISTS (SELECT 1 FROM core c2 WHERE c2.slug = c.slug AND c2.fid = l.fid))
SELECT slug, count(*) AS n_pieces, array_agg(fid ORDER BY fid) AS fids, ST_Multi(ST_Union(ST_MakeValid(geom))) AS geom
FROM (SELECT * FROM core UNION ALL SELECT * FROM junction) m GROUP BY slug;
CREATE INDEX ON web.port_lanes USING gist (geom);
-- the corridor: whole grid cells the lanes cross (interiors overlap; touching an edge is not enough)
DROP TABLE IF EXISTS web.port_corridors CASCADE;
CREATE TABLE web.port_corridors AS
SELECT p.slug, d.name, d.ord, count(*) AS n_cells,
       ST_Multi(ST_Transform(ST_Segmentize(ST_Union(c.geom_cm), 500), 4326)) AS geom
FROM web.port_lanes p JOIN web.port_corridor_def d USING (slug)
JOIN grid.cell c ON c.geom_cm && ST_Transform(p.geom, 910001)
               AND ST_Relate(c.geom_cm, ST_Transform(p.geom, 910001), '2********')
GROUP BY p.slug, d.name, d.ord;
CREATE INDEX ON web.port_corridors USING gist (geom);
-- routing pieces on the east coast (west of -82 is the Gulf) that no corridor uses: should be none (checked in s34)
CREATE OR REPLACE VIEW web.v_port_lanes_unassigned AS
SELECT l.fid, l.themelayer, coalesce(l.inform, l.objnam) AS info, ST_AsText(ST_PointOnSurface(l.geom)) AS pt
FROM regulatory.shipping_regs_enc l
WHERE l.themelayer IN ('Traffic Separation Schemes', 'Traffic Separation Schemes/Traffic Lanes', 'Precautionary Areas',
                       'Recommended Routes', 'Shipping Fairways Lanes and Zones')
  AND ST_X(ST_PointOnSurface(l.geom)) > -82
  AND NOT EXISTS (SELECT 1 FROM web.port_lanes p WHERE l.fid = ANY (p.fids));

DROP TABLE IF EXISTS web.analysis_areas;
CREATE TABLE web.analysis_areas AS
SELECT * FROM (
  -- the whole model grid (a box around every Duke model cell; land and non-model cells carry no values), the Scenario default
  SELECT 'all:model-domain' AS area_id, 'all' AS kind, 'All modelled waters (whole 5 km grid)' AS name,
         'Whole model domain' AS grp, 0 AS ord,
         (SELECT web.polys(ST_Transform(ST_Segmentize(ST_Envelope(ST_Collect(geom_cm)), 5000), 4326)) FROM grid.cell WHERE in_model) AS geom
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
  SELECT 'ca:' || web.slug(zone_name), 'ca', 'Canada 2026: ' || zone_name, 'Canadian speed zones (2026, unofficial)', 6, web.polys(geom)
  FROM regulatory.speed_zones_ca_tc_2026
  UNION ALL
  SELECT 'port:' || slug, 'port', name, 'Shipping approach corridors (all 5 km cells the lanes cross)', 8, geom FROM web.port_corridors
  UNION ALL
  SELECT 'tss:' || web.slug(scheme), 'tss', 'Boston TSS corridor, ' || scheme || ' (2.5 nmi each side of the centreline)', 'Boston TSS corridors, before and after 2007', 9,
         web.polys(geom) FROM regulatory.boston_tss_corridors
  UNION ALL
  -- one area per category and version (pieces dissolved); the id comes from those attributes, not from fid order, so a
  -- reload keeps it (the '-1' suffix keeps earlier links working; SQL-06)
  SELECT 'dfo:' || web.slug(category || ' ' || version) || '-1', 'dfo',
         category || ' (DFO 2025, ' || version || ') 1', 'DFO 2025 habitat (unofficial)', 7, web.polys(geom)
  FROM (SELECT category, version, ST_Union(geom) AS geom FROM science.dfo_2025_important_habitat_digitized GROUP BY 1, 2) d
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

-- ---------------- vector-tile sources (code review SEC-05, 2026-12-06) ----------------
-- Martin publishes ONLY the views in schema tiles (plus grid.cell_tiles), so a table added to any other schema is never
-- served by accident. One view per layer the dashboard and report draw; the view keeps the table's name, so tile URLs
-- do not change. Views run with their owner's rights: the read-only role needs SELECT on these views only.
CREATE SCHEMA tiles;   -- dropped at the top of this file
DO $$
DECLARE n text; s text;
BEGIN
  FOREACH n IN ARRAY ARRAY['ref_land_ne10m', 'ref_states_provinces_lines_ne10m', 'ref_country_boundary_ne10m', 'ref_us_eez_maritime_boundaries',
                           'ref_depth_contours', 'narw_critical_habitat_us_ca', 'speed_zones_us_sma', 'speed_zones_ca_tc_2026',
                           'boston_tss_corridors', 'wind_leases_boem', 'shipping_regs_enc', 'speed_zones_us_dma_snapshot',
                           'speed_zones_us_proposed_2022', 'dfo_2025_important_habitat_digitized', 'duke_model_footprint_jja',
                           'nefsc_aerial_survey_lines', 'undersea_shapes', 'sightings', 'inat_sightings',
                           'label_places', 'label_states', 'label_undersea', 'label_zones'] LOOP
    SELECT table_schema INTO s FROM information_schema.tables
     WHERE table_name = n AND table_schema IN ('reference', 'regulatory', 'science', 'web') ORDER BY table_schema LIMIT 1;
    IF s IS NULL THEN RAISE EXCEPTION 'tile source % not found', n; END IF;
    EXECUTE format('CREATE VIEW tiles.%I AS SELECT * FROM %I.%I', n, s, n);
  END LOOP;
END $$;
