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
