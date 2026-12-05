-- Analysis views for the dashboard (ROADMAP Phase 2, item 5). Re-run after every load: s32_db_views.py does this and
-- compares the results with the pipeline's own tables (an independent check of the database).
-- Cell fractions use exact polygon intersection in CetMap_NA (SRID 910001); the pipeline uses 10 x 10 supersampling,
-- so small differences (well under 1%) are expected.

-- fraction of each 5 km cell inside the action area
DROP MATERIALIZED VIEW IF EXISTS grid.mv_action_area_fraction CASCADE;
CREATE MATERIALIZED VIEW grid.mv_action_area_fraction AS
SELECT c.cell_id, ST_Area(ST_Intersection(c.geom_cm, a.g)) / ST_Area(c.geom_cm) AS frac
FROM grid.cell c
JOIN (SELECT ST_Transform(ST_Union(geom), 910001) AS g FROM science.action_area) a ON ST_Intersects(c.geom_cm, a.g);
CREATE UNIQUE INDEX ON grid.mv_action_area_fraction (cell_id);

-- fraction of each cell inside each critical-habitat unit
DROP MATERIALIZED VIEW IF EXISTS grid.mv_ch_unit_fraction CASCADE;
CREATE MATERIALIZED VIEW grid.mv_ch_unit_fraction AS
SELECT u.unit, c.cell_id, ST_Area(ST_Intersection(c.geom_cm, u.g)) / ST_Area(c.geom_cm) AS frac
FROM grid.cell c
JOIN (SELECT unit, ST_Transform(ST_Union(geom), 910001) AS g FROM regulatory.narw_critical_habitat_us_ca GROUP BY unit) u
  ON ST_Intersects(c.geom_cm, u.g);
CREATE INDEX ON grid.mv_ch_unit_fraction (cell_id);

-- monthly relative risk in the action area (cf. results.risk_index_monthly_action_area)
CREATE OR REPLACE VIEW results.v_risk_monthly_action_area AS
SELECT l.vintage, l.period::int AS month, sum(v.value * f.frac) AS risk_action_area
FROM grid.cell_value v JOIN grid.layer l USING (layer_id) JOIN grid.mv_action_area_fraction f USING (cell_id)
WHERE l.variable = 'risk__risk_index' AND l.period ~ '^[0-9]+$'
GROUP BY 1, 2;

-- monthly expected whales in the action area, 2010-2019 era (cf. results.action_area_monthly_abundance_2010_2019)
CREATE OR REPLACE VIEW results.v_whales_monthly_action_area AS
SELECT l.vintage, l.period::int AS month, sum(v.value / 100.0 * 25 * f.frac) AS expected_whales
FROM grid.cell_value v JOIN grid.layer l USING (layer_id) JOIN grid.mv_action_area_fraction f USING (cell_id)
WHERE l.variable = 'duke_density_2010_2019'
GROUP BY 1, 2;

-- monthly expected whales per critical-habitat unit and era (cf. results.critical_habitat_monthly_whales_traffic)
CREATE OR REPLACE VIEW results.v_whales_by_ch_unit AS
SELECT l.vintage, replace(replace(l.variable, 'duke_density_', ''), '_', '-') AS density_era, l.period::int AS month, f.unit,
       sum(v.value / 100.0 * 25 * f.frac) AS expected_whales
FROM grid.cell_value v JOIN grid.layer l USING (layer_id) JOIN grid.mv_ch_unit_fraction f USING (cell_id)
WHERE l.variable IN ('duke_density_2010_2019', 'duke_density_2003_2009')
GROUP BY 1, 2, 3, 4;

-- monthly risk with seasonal traffic vs annual traffic, action area (cf. results.risk_monthly_traffic__risk_monthly_traffic_summary)
CREATE OR REPLACE VIEW results.v_risk_traffic_comparison_action_area AS
SELECT l.vintage, l.period::int AS month,
       sum(v.value * f.frac) FILTER (WHERE l.variable = 'risk__risk_index') AS risk_annual_traffic,
       sum(v.value * f.frac) FILTER (WHERE l.variable = 'risk_monthly_traffic__risk_mt') AS risk_monthly_traffic
FROM grid.cell_value v JOIN grid.layer l USING (layer_id) JOIN grid.mv_action_area_fraction f USING (cell_id)
WHERE l.variable IN ('risk__risk_index', 'risk_monthly_traffic__risk_mt') AND l.period ~ '^[0-9]+$'
GROUP BY 1, 2;

-- OBIS sightings per Canadian 2026 zone class, 2015 onwards (cf. results.speedzones__gsl_sightings_by_zone_2015_2026, 'all' row)
CREATE OR REPLACE VIEW results.v_gsl_sightings_by_zone_class AS
SELECT z.zone_class, count(DISTINCT s.id) AS sightings
FROM obs.sightings_obis s
JOIN regulatory.speed_zones_ca_tc_2026 z ON ST_Contains(z.geom, s.geom)
WHERE s.date_year >= 2015
GROUP BY 1;

-- dashboard helper: one GeoJSON-ready row per cell for a layer (used by the API)
CREATE OR REPLACE FUNCTION grid.layer_cells(p_variable text, p_period text, p_vintage text)
RETURNS TABLE (cell_id int, value real, geom geometry) LANGUAGE sql STABLE AS $$
  SELECT v.cell_id, v.value, c.geom FROM grid.cell_value v JOIN grid.layer l USING (layer_id) JOIN grid.cell c USING (cell_id)
  WHERE l.variable = p_variable AND l.period = p_period AND l.vintage = p_vintage $$;
