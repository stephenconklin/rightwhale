// index.html page script (moved out of the page so the Content-Security-Policy can forbid inline scripts; code review SEC-10)
const O = location.origin;
const api = p => fetchJSON(O + p);                 // friendly errors (area_render.js)
let VINTAGE = null, charts = {};
// sources and licenses (/api/sources, workstream L): every map source carries the short credits of the data it draws, so the
// attribution control shows the credits of the visible layers; the About tab lists every source with its license
let SRC = null;
let HS_COG = null;      // the hillshade COG TiTiler draws (/api/health: its Web Mercator display copy when there is one; follow-up F)
const ATTR = (kind, name) => AreaRender.attribution(SRC, kind, name);
// change a source's tiles and its credit together (MapLibre re-reads the attribution from the source options on reload)
function setTilesAttr(id, tiles, attribution) { const s = map.getSource(id); s._options.attribution = attribution; s.setTiles(tiles); }

// friendly layer catalog: [label, variable, default period, kind]  kind: seq | div | pct
const LAYERS = [   // [label, variable, default period, kind, group]  kind: seq | div
  ['Whale density 2010–2019 (per 100 km²)', 'duke_density_2010_2019', '04', 'seq', 'Whales'],
  ['Whale density 2003–2009 (per 100 km²)', 'duke_density_2003_2009', '04', 'seq', 'Whales'],
  ['Model uncertainty (CV), 2010–2019', 'duke_cv_2010_2019', '04', 'seq', 'Whales'],
  ['Model uncertainty (CV), 2003–2009', 'duke_cv_2003_2009', '04', 'seq', 'Whales'],
  ['Density change, 2010–2019 minus 2003–2009 (per 100 km², annual mean)', 'change__narw_density_change_annual_2010s_minus_2000s', 'all', 'div', 'Whales'],
  ['Density change, winter (DJF), 2010–2019 minus 2003–2009 (per 100 km²)', 'change__narw_density_change_winter_djf_2010s_minus_2000s', 'all', 'div', 'Whales'],
  ['Density change, spring (MAM), 2010–2019 minus 2003–2009 (per 100 km²)', 'change__narw_density_change_spring_mam_2010s_minus_2000s', 'all', 'div', 'Whales'],
  ['Density change, summer (JJA), 2010–2019 minus 2003–2009 (per 100 km²)', 'change__narw_density_change_summer_jja_2010s_minus_2000s', 'all', 'div', 'Whales'],
  ['Density change, fall (SON), 2010–2019 minus 2003–2009 (per 100 km²)', 'change__narw_density_change_fall_son_2010s_minus_2000s', 'all', 'div', 'Whales'],
  ['Share-of-total density change, 2010–2019 minus 2003–2009 (percentage points, annual)', 'change__narw_density_sharechange_annual_2010s_minus_2000s_pc', 'all', 'div', 'Whales'],
  ['Relative risk (annual traffic)', 'risk__risk_index', '04', 'seq', 'Strike risk'],
  ['Relative risk, annual sum', 'risk__risk_index_annual_sum', 'annual', 'seq', 'Strike risk'],
  ['Relative risk (monthly traffic)', 'risk_monthly_traffic__risk_mt', '04', 'seq', 'Strike risk'],
  ['Relative risk (monthly traffic), annual sum', 'risk_monthly_traffic__risk_mt_annual_sum', 'annual', 'seq', 'Strike risk'],
  ['Speed-weighted risk', 'risk_speed__risk_speedweighted', '04', 'seq', 'Strike risk'],
  ['Speed-weighted risk, annual sum', 'risk_speed__risk_speedweighted_annual_sum', 'annual', 'seq', 'Strike risk'],
  ['Speed-weighted risk outside active SMAs (annual)', 'risk_speed__risk_speedweighted_outside_active_sma_annual', 'annual', 'seq', 'Strike risk'],
  ['Relative risk outside active SMAs (annual)', 'speedzones__risk_outside_active_sma_annual', 'annual', 'seq', 'Strike risk'],
  ['Share of cell inside an SMA', 'speedzones__sma_fraction_5km', 'all', 'seq', 'Strike risk'],
  ['U.S. AIS transits per year, 2025 (average 100 m cell)', 'ais_2025_mean_transits_5km', 'all', 'seq', 'Vessel traffic and speed'],
  ["Share of the cell's 2025 traffic in this month (AIS segments)", 'risk_monthly_traffic__traffic_share', '07', 'seq', 'Vessel traffic and speed'],
  ['Vessel track segments, all sizes (AIS 2025; count per 5 km cell per month)', 'ais_speed__ais_speed__seg_all', '07', 'seq', 'Vessel traffic and speed'],
  ['Vessel track segments, ≥ 65 ft (count per 5 km cell per month)', 'ais_speed__ais_speed__seg_ge65ft', '07', 'seq', 'Vessel traffic and speed'],
  ['Segments ≥ 65 ft above 10.5 kn (count per 5 km cell per month)', 'ais_speed__ais_speed__seg_ge65ft_over10kn', '07', 'seq', 'Vessel traffic and speed'],
  ['Lethality if struck, from vessel speed: all vessels (mean over track segments)', 'ais_speed__ais_speed__plethal_all', '07', 'seq', 'Vessel traffic and speed'],
  ['Lethality if struck, from vessel speed: ≥ 65 ft (mean over track segments)', 'ais_speed__ais_speed__plethal_ge65ft', '07', 'seq', 'Vessel traffic and speed'],
  ['Canadian AIS vessels per day, 2025 (average 1 km cell)', 'dfo_ais__dfo_ais_2025_vpd', '08', 'seq', 'Vessel traffic and speed'],
  ['Canadian AIS vessels per day, 2025 annual mean (average 1 km cell)', 'dfo_ais__dfo_ais_2025_vpd_annual', 'annual', 'seq', 'Vessel traffic and speed'],
  ['Cumulative index, range-wide (fixed references)', 'cumulative__cumulative_index_rangewide', '04', 'seq', 'Cumulative index'],
  ['Cumulative index, range-wide, annual', 'cumulative__cumulative_index_rangewide_annual', 'annual', 'seq', 'Cumulative index'],
  ['Stressor: vessel traffic (0–1, range-wide)', 'cumulative__stressor_vessel_traffic_rangewide_0to1', 'all', 'seq', 'Cumulative index'],
  ['Stressor: fixed fishing gear (0–1, range-wide; U.S. ME–NC only)', 'cumulative__stressor_fixed_gear_rangewide_0to1', 'all', 'seq', 'Cumulative index'],
  ['Stressor: wind lease coverage (0–1)', 'cumulative__stressor_wind_lease_rangewide_0to1', 'all', 'seq', 'Cumulative index'],
  ['Fixed-gear data coverage (1 = covered)', 'cumulative__fishing_gear_coverage_domain', 'all', 'seq', 'Cumulative index'],
  ['Gillnet (sink) landings per year, 2020–24 average (lbs, average 500 m cell)', 'cumulative__fishing_gillnet_sink_landings_lbs_2020_2024', 'all', 'seq', 'Cumulative index'],
  ['Lobster pot landings per year, 2020–24 average (lbs, average 500 m cell)', 'cumulative__fishing_pot_lobster_landings_lbs_2020_2024', 'all', 'seq', 'Cumulative index'],
  ['Other pot landings per year, 2020–24 average (lbs, average 500 m cell)', 'cumulative__fishing_pot_other_landings_lbs_2020_2024', 'all', 'seq', 'Cumulative index'],
  ['Bottom temperature change 2010–20 − 2003–10 (°C)', 'temperature__bottomt_annual_change_5km_cetmap', 'all', 'div', 'Temperature (GLORYS12)'],
  ['Bottom temperature trend 2004–2026 (°C/decade)', 'temperature__bottomt_trend_2004_2026_c_per_decade_5km_cetmap', 'all', 'div', 'Temperature (GLORYS12)'],
  ['Bottom temperature, recent change (WY2021–26 vs 2011–20)', 'temperature__bottomt_recent_change_wy2021_2026_vs_wy2011_202', 'all', 'div', 'Temperature (GLORYS12)'],
  ['Bottom temperature, mean 2010–2020 (°C)', 'temperature__bottomt_annual_2010_2020_mean_5km_cetmap', 'all', 'seq', 'Temperature (GLORYS12)'],
  ['Surface temperature change 2010–20 − 2003–10 (°C)', 'temperature__sst_annual_change_5km_cetmap', 'all', 'div', 'Temperature (GLORYS12)'],
  ['Surface temperature trend 2004–2026 (°C/decade)', 'temperature__sst_trend_2004_2026_c_per_decade_5km_cetmap', 'all', 'div', 'Temperature (GLORYS12)'],
  ['Surface temperature, recent change (WY2021–26 vs 2011–20)', 'temperature__sst_recent_change_wy2021_2026_vs_wy2011_2020_5k', 'all', 'div', 'Temperature (GLORYS12)'],
  ['Surface temperature, mean 2010–2020 (°C)', 'temperature__sst_annual_2010_2020_mean_5km_cetmap', 'all', 'seq', 'Temperature (GLORYS12)'],
  ['Depth (m)', 'covariates__cov_depth_m_5km', 'all', 'seq', 'Habitat and SDM'],
  ['Slope (degrees)', 'covariates__cov_slope_deg_5km', 'all', 'seq', 'Habitat and SDM'],
  ['Distance to the 200 m isobath (km; negative = deeper than 200 m)', 'covariates__cov_dist_shelfbreak200_km_5km', 'all', 'div', 'Habitat and SDM'],
  ['SDM v1 suitability, spring (target-group background)', 'sdm__sdm_suitability_tg_spring_mam', 'all', 'seq', 'Habitat and SDM'],
  ['SDM v1 suitability, summer (target-group background)', 'sdm__sdm_suitability_tg_summer_jja', 'all', 'seq', 'Habitat and SDM'],
  ['SDM v1 suitability, fall (target-group background)', 'sdm__sdm_suitability_tg_fall_son', 'all', 'seq', 'Habitat and SDM'],
  ['SDM v1 suitability, winter (target-group background)', 'sdm__sdm_suitability_tg_winter_djf', 'all', 'seq', 'Habitat and SDM'],
  ['SDM v1 suitability, spring (random background)', 'sdm__sdm_suitability_random_spring_mam', 'all', 'seq', 'Habitat and SDM'],
  ['SDM v1 suitability, summer (random background)', 'sdm__sdm_suitability_random_summer_jja', 'all', 'seq', 'Habitat and SDM'],
  ['SDM v1 suitability, fall (random background)', 'sdm__sdm_suitability_random_fall_son', 'all', 'seq', 'Habitat and SDM'],
  ['SDM v1 suitability, winter (random background)', 'sdm__sdm_suitability_random_winter_djf', 'all', 'seq', 'Habitat and SDM'],
];
const SEQ = ['#fff7bc','#fee391','#fec44f','#fe9929','#ec7014','#cc4c02','#a3190f','#67000d'];   // top classes dark red, not brown (design plan, finding 11)
const DIV = ['#2166ac','#4393c3','#92c5de','#d1e5f0','#fddbc7','#f4a582','#d6604d','#b2182b'];
const MONTHS = ['01','02','03','04','05','06','07','08','09','10','11','12'];
const MNAME = {'01':'Jan','02':'Feb','03':'Mar','04':'Apr','05':'May','06':'Jun','07':'Jul','08':'Aug','09':'Sep','10':'Oct','11':'Nov','12':'Dec','annual':'Annual','all':'—'};

// month colors of the sightings: Figure 1's order (Jan purple ... Dec blue; gray = no month), re-tuned 2026-12-07 so every pair of months
// differs by ΔE ≥ 11 (CAM02-UCS) in normal vision and in simulated deuteranopia and protanopia (was 0.2 for Jun/Sep in protanopia)
const MONTH_COLORS = ['#513b75', '#8013b5', '#c12063', '#d6223f', '#f45e17', '#ff9800', '#ffd32e', '#adcb67', '#6ca85d', '#1f6f2c', '#00897b', '#2572e3'];
const NO_MONTH = '#9e9e9e';
const MONTH_COLOR_EXPR = ['match', ['get', 'month'], ...MONTH_COLORS.flatMap((c, i) => [i + 1, c]), NO_MONTH];

const OVERLAYS = [
  // [id, label, martin source, type, paint, visible, unofficial, filter]
  ['ch', 'Critical habitat (U.S. + Canada)', 'narw_critical_habitat_us_ca', 'line', {'line-color':'#c62828','line-width':1.6,'line-dasharray':[3,2]}, true],
  ['sma', 'U.S. Seasonal Management Areas', 'speed_zones_us_sma', 'line', {'line-color':'#1565c0','line-width':1.4}, true],
  ['ca', 'Canada 2026 Gulf of St. Lawrence zones', 'speed_zones_ca_tc_2026', 'line', {'line-color':'#6a1b9a','line-width':1.2}, false, true],
  ['tss', 'Boston TSS corridors (pre-2007 vs current)', 'boston_tss_corridors', 'line', {'line-color':'#00695c','line-width':1.5}, false, true],
  ['dfo', 'DFO 2025 important habitat (as digitized)', 'dfo_2025_important_habitat_digitized', 'line', {'line-color':'#ef6c00','line-width':1.2}, false, true,
    ['==', ['get', 'version'], 'as digitized']],
  ['dfo2', 'DFO 2025 important habitat (isobath-refined)', 'dfo_2025_important_habitat_digitized', 'line', {'line-color':'#bf360c','line-width':1.2,'line-dasharray':[3,1]}, false, true,
    ['==', ['get', 'version'], 'isobath-refined']],
  ['footprint', 'Duke model footprint (cells modeled Jun–Aug)', 'duke_model_footprint_jja', 'line', {'line-color':'#37474f','line-width':1.2}, false],
  ['seafeat', 'Seafloor feature lines and areas (GEBCO)', 'undersea_shapes', 'line', {'line-color':'#4f7f93','line-width':1,'line-dasharray':[2,1]}, false],
  ['wind', 'BOEM wind lease areas', 'wind_leases_boem', 'line', {'line-color':'#2e7d32','line-width':1.3}, true],
  ['ship', 'Shipping lanes, TSS, precautionary areas (NOAA ENC)', 'shipping_regs_enc', 'line', {'line-color':'#6d4c41','line-width':1}, true, false,
    ['!=', ['get', 'themelayer'], 'Speed Restrictions/Right Whales']],
  ['dma', 'DMA / Slow Zones (NOAA snapshot)', 'speed_zones_us_dma_snapshot', 'line', {'line-color':'#d81b60','line-width':1.6}, true],
  ['prop', '2022 proposed speed zones (withdrawn Jan 2025)', 'speed_zones_us_proposed_2022', 'line', {'line-color':'#0288d1','line-width':1.3,'line-dasharray':[2,2]}, false],
  ['eez', 'U.S. EEZ / maritime boundary', 'ref_us_eez_maritime_boundaries', 'line', {'line-color':'#455a64','line-width':1,'line-dasharray':[1,2]}, false],
  ['contours', 'Depth contours (50–4,000 m; 200 m bold)', 'ref_depth_contours', 'line',
    {'line-color':'#5f7d8c','line-width':['match', ['get', 'elev_m'], -200, 1.2, 0.5],'line-opacity':0.7}, false],
  ['survey', 'NEFSC aerial survey design (planned transect lines)', 'nefsc_aerial_survey_lines', 'line', {'line-color':'#8e24aa','line-width':1,'line-dasharray':[3,1]}, false],
  ['obs', 'OBIS sightings (survey records), colored by month', 'sightings', 'circle', {'circle-radius':['interpolate', ['linear'], ['zoom'], 4, 1.8, 9, 3.4], 'circle-color': MONTH_COLOR_EXPR, 'circle-opacity':0.9,
     'circle-stroke-color':'#ffffff', 'circle-stroke-width':0.6, 'circle-stroke-opacity':0.9}, true, false,
    ['==', ['get', 'source_group'], 'survey/other']],
  // iNaturalist: the circle is the published location uncertainty (~28 km; locations are obscured for this endangered species)
  ['inat', 'Community sightings (iNaturalist, location generalized ~28 km)', 'inat_sightings', 'circle',
    {'circle-radius': ['interpolate', ['exponential', 2], ['zoom'], 0, ['/', ['get', 'acc_m'], 58156], 12, ['/', ['get', 'acc_m'], 14.2]],
     'circle-color': '#00897b', 'circle-opacity': 0.12, 'circle-stroke-color': '#00695c', 'circle-stroke-width': 1, 'circle-stroke-opacity': 0.6}, false],
];

// a small symbol for each overlay row, drawn from the layer's own paint settings (so it always matches the map)
function swatch(id, type, paint) {
  const svg = inner => `<svg class="sw" viewBox="0 0 24 12" aria-hidden="true">${inner}</svg>`;
  if (id === 'obs') return svg([0, 3, 6, 9].map((m, i) => `<circle cx="${3.5 + i * 5.7}" cy="6" r="2.6" fill="${MONTH_COLORS[m]}"/>`).join(''));
  if (type === 'circle') {
    const c = typeof paint['circle-color'] === 'string' ? paint['circle-color'] : '#333', st = paint['circle-stroke-color'] || 'none';
    return svg(`<circle cx="12" cy="6" r="4.5" fill="${c}" fill-opacity="${Math.max(0.25, paint['circle-opacity'] || 1)}" stroke="${st}" stroke-width="1"/>`);
  }
  const col = typeof paint['line-color'] === 'string' ? paint['line-color'] : '#555';
  const w = typeof paint['line-width'] === 'number' ? Math.min(2.4, Math.max(1.3, paint['line-width'] * 1.3)) : 1.3;
  const da = Array.isArray(paint['line-dasharray']) ? ` stroke-dasharray="${paint['line-dasharray'].map(x => +(x * w).toFixed(2)).join(' ')}"` : '';
  return svg(`<line x1="1" y1="6" x2="23" y2="6" stroke="${col}" stroke-width="${w}"${da}/>`);
}
// one-line descriptions shown on hover (and to screen readers) for the overlays that are not self-explanatory
const OV_DESC = {
  obs: 'OBIS records from survey programs (NEFSC, DFO Maritimes and others); color = month of the record.',
  survey: 'Lines the NOAA NEFSC right whale aerial survey is designed to fly, in 17 named survey blocks (NOAA service, pulled 2026-12-05). The design, not flights actually flown; click a line for its block.',
  footprint: 'Outline of the cells the Duke density model predicts in all of June–August (2003–2009 and 2010–2019 eras); outside it the model has no summer prediction.',
  dfo: 'DFO 2025 science advice (CSAS Res. Doc. 2025/059, Fig. 33), traced from the report figure for this project; not an official boundary (about ±2 km).',
  dfo2: 'The traced DFO 2025 areas clipped to the 40–350 m depth band the report describes; not an official boundary.',
  seafeat: 'Named seafloor features (ridges, banks, basins, canyons) from GEBCO.',
};

const HASH0 = location.hash;   // the map position in the link, read before the map writes its own (area.js keeps it when an area is also given)
const map = new maplibregl.Map({
  container: 'map', center: [-66, 42.5], zoom: 4.6, hash: true, preserveDrawingBuffer: true,   // the map prints (print stylesheet)
  attributionControl: { compact: true, customAttribution: '<a href="/?tab=about" class="attr-about">Sources and licenses</a>' },
  style: { version: 8, glyphs: location.origin + '/static/fonts/{fontstack}/{range}.pbf',   // served locally (from demotiles.maplibre.org; OFL/Apache fonts)
    sources: {}, layers: [{ id: 'bg', type: 'background', paint: { 'background-color': '#dde8ef' } }] }
});
map.addControl(new maplibregl.NavigationControl(), 'top-right');
map.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-right');
document.getElementById('map').addEventListener('click', e => {      // the credits' "Sources and licenses" link opens the About tab
  if (!e.target.closest('a.attr-about')) return; e.preventDefault(); document.getElementById('about-link').click(); });

// 'ais2025_duke12.2_glorys2026-09_obis2026-12-04' -> 'Dec 2026' (the latest year-month in the version tag)
function asOf(tag) { const ym = [...String(tag).matchAll(/(\d{4})-(\d{2})/g)].map(m => m[1] + m[2]).sort().pop();
  return ym ? new Date(+ym.slice(0, 4), +ym.slice(4) - 1, 1).toLocaleDateString('en-US', { month: 'short', year: 'numeric' }) : tag; }
function mapMessage(t) { const e = document.getElementById('maperr'); e.textContent = t; e.hidden = !t; document.getElementById('maploading').hidden = true; }
function tiles(path) { return StaticTiles.urls(path); }   // static layers from the PMTiles archive, sightings from Martin (tilesrc.js)

map.on('load', async () => {
  try { const h = await api('/api/health'); VINTAGE = h.vintage; HS_COG = h.hillshade; StaticTiles.init(h); CogTiles.init(h);
        document.getElementById('vintage').textContent = 'Data as of ' + asOf(h.vintage); document.getElementById('vintage-full').textContent = h.vintage;
        SRC = await api('/api/sources').catch(() => null); drawSources(); }
  catch (e) { document.getElementById('vintage').textContent = 'Data service not answering';
              mapMessage('The data service is not answering right now (' + e.message.replace(/\.$/, '') + '). Try reloading the page in a minute.'); return; }
  // relief from the GEBCO hillshade COG (TiTiler): its Web Mercator display copy when /api/health names one (credited as the COG)
  const hs = HS_COG || `/cogs/${VINTAGE}/covariates/gebco2026_hillshade_1km_range_laea.tif`;
  map.addSource('hillshade', { type: 'raster', tileSize: 256,
    tiles: [O + '/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url=' + encodeURIComponent(hs) + '&rescale=0,255' + CogTiles.q()],
    attribution: ATTR('cog', 'covariates/gebco2026_hillshade_1km_range_laea.tif') });
  map.addLayer({ id: 'hillshade', type: 'raster', source: 'hillshade', paint: { 'raster-opacity': 0.35 } });
  map.addSource('land', { type: 'vector', tiles: tiles('ref_land_ne10m'), maxzoom: 10, attribution: ATTR('tile', 'ref_land_ne10m') });
  // low zooms: raster tiles from the layer's COG (TiTiler); zoom >= 7: vector cells (Martin)
  map.addSource('grid', { type: 'vector', tiles: [O + '/tiles/cell_tiles/{z}/{x}/{y}?variable=x'], maxzoom: 10 });
  map.addLayer({ id: 'grid', type: 'fill', source: 'grid', 'source-layer': 'cells', minzoom: 7, paint: { 'fill-color': '#ccc', 'fill-opacity': 0.65 } });
  map.addLayer({ id: 'land', type: 'fill', source: 'land', 'source-layer': 'ref_land_ne10m', paint: { 'fill-color': '#e8e4da', 'fill-outline-color': '#b9b3a6' } });
  // state/province and country boundaries (Natural Earth 10m)
  map.addSource('stl', { type: 'vector', tiles: tiles('ref_states_provinces_lines_ne10m'), maxzoom: 10, attribution: ATTR('tile', 'ref_states_provinces_lines_ne10m') });
  map.addLayer({ id: 'stl', type: 'line', source: 'stl', 'source-layer': 'ref_states_provinces_lines_ne10m',
    paint: { 'line-color': '#a39b8c', 'line-width': ['interpolate', ['linear'], ['zoom'], 4, 0.5, 9, 1.2], 'line-dasharray': [4, 2] } });
  map.addSource('cbl', { type: 'vector', tiles: tiles('ref_country_boundary_ne10m'), maxzoom: 10, attribution: ATTR('tile', 'ref_country_boundary_ne10m') });
  map.addLayer({ id: 'cbl', type: 'line', source: 'cbl', 'source-layer': 'ref_country_boundary_ne10m',
    paint: { 'line-color': '#7d7568', 'line-width': ['interpolate', ['linear'], ['zoom'], 4, 0.9, 9, 1.8], 'line-dasharray': [6, 2, 1, 2] } });
  const box = document.getElementById('overlays');
  const OV0 = (new URLSearchParams(location.search).get('ov') || '').split(',');   // deep link: ?ov=inat,obs
  for (let [id, label, src, type, paint, vis, unoff, filter] of OVERLAYS) {
    vis = vis || OV0.includes(id);
    map.addSource(id, { type: 'vector', tiles: tiles(src), maxzoom: 12, attribution: ATTR('tile', src) });
    map.addLayer({ id, type, source: id, 'source-layer': src, paint, layout: { visibility: vis ? 'visible' : 'none' }, ...(filter ? { filter } : {}) });
    const d = document.createElement('div'); d.className = 'chk';
    d.innerHTML = `<input type="checkbox" id="ov-${id}" ${vis ? 'checked' : ''}><label for="ov-${id}" style="margin:0;font-weight:400">${swatch(id, type, paint)}${label}${unoff ? `<span class="tag">${unoff === true ? 'unofficial' : unoff}</span>` : ''}${OV_DESC[id] ? '<span class="info" aria-hidden="true">ⓘ</span>' : ''}</label>`;
    if (OV_DESC[id]) { d.querySelector('label').title = OV_DESC[id]; d.querySelector('input').setAttribute('aria-description', OV_DESC[id]); }
    d.querySelector('input').onchange = e => { const v = e.target.checked ? 'visible' : 'none';
      map.setLayoutProperty(id, 'visibility', v);
      for (const x of ['lbl-' + id, id + '-hit']) if (map.getLayer(x)) map.setLayoutProperty(x, 'visibility', v); };
    box.appendChild(d);
  }
  addLabels(OVERLAYS, OV0);
  const IMAGES = [   // [id, label, COG path under the vintage]
    ['chart', 'Source image: NOAA chart 13267, Dec 2004', 'chart_13267_2004_georef_epsg3395.tif'],
    ['fig33', 'Source image: DFO CSAS 2025/059 Fig. 33', 'images/dfo_csas_2025_059_fig33.tif'],
  ];
  for (const [id, label, rel] of IMAGES) {
    map.addSource(id, { type: 'raster', tileSize: 256, tiles: [`${O}/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url=${encodeURIComponent('/cogs/' + VINTAGE + '/' + rel)}${CogTiles.q()}`],
                        attribution: ATTR('cog', rel) });
    map.addLayer({ id, type: 'raster', source: id, layout: { visibility: OV0.includes(id) ? 'visible' : 'none' }, paint: { 'raster-opacity': 0.75 } }, 'stl');
    const d = document.createElement('div'); d.className = 'chk';
    d.innerHTML = `<input type="checkbox" id="ov-${id}" ${OV0.includes(id) ? 'checked' : ''}><label for="ov-${id}" style="margin:0;font-weight:400">${label}<span class="tag img">image</span></label>`;
    d.querySelector('input').onchange = e => map.setLayoutProperty(id, 'visibility', e.target.checked ? 'visible' : 'none');
    box.appendChild(d);
  }
  buildGroups(); markPreset(); updateLegendKeys();
  await AreaUI.init();
  if (new URLSearchParams(location.search).has('debug')) {     // ?debug=1: rendered label counts and map errors in <body data-debug>
    const errs = []; map.on('error', e => errs.push(String(e.error && e.error.message || e.error).slice(0, 160)));
    setInterval(() => { const c = {}; map.getStyle().layers.filter(l => l.type === 'symbol').forEach(l => c[l.id] = map.queryRenderedFeatures({ layers: [l.id] }).length);
      document.body.dataset.debug = JSON.stringify({ zoom: +map.getZoom().toFixed(2), loaded: map.loaded(), tiles: map.areTilesLoaded(), counts: c, errors: errs.slice(0, 5) }); }, 2000);
  }
  await initLayers();
  await initTime();
  map.on('click', onCellClick);
  map.on('click', 'inat', e => {                       // iNaturalist attribution: date, observer, license, link
    if (window.AREA_MODE && AREA_MODE()) return;
    const div = document.createElement('div'); div.style.fontSize = '12px';
    e.features.slice(0, 5).forEach(f => {
      const p = f.properties, a = document.createElement('a'), row = document.createElement('div');
      // only iNaturalist's own pages are linked (a javascript: or other URL in the data would run on click; SEC-09)
      a.href = /^https:\/\/www\.inaturalist\.org\//.test(String(p.url)) ? p.url : 'https://www.inaturalist.org/observations/' + encodeURIComponent(p.inat_id);
      a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'iNaturalist ' + p.inat_id;
      row.append(`${p.observed_on} · ${p.observer} · ${String(p.license).toUpperCase()} · `, a); div.appendChild(row);
    });
    const n = document.createElement('div'); n.style.color = '#666';
    n.textContent = 'Location obscured by iNaturalist (~' + Math.round(e.features[0].properties.acc_m / 1000) + ' km); research grade.';
    div.appendChild(n); new maplibregl.Popup({ maxWidth: '340px' }).setLngLat(e.lngLat).setDOMContent(div).addTo(map);
  });
  // attribute popups for regulatory overlays
  const POPUP = {
    wind: p => `${p.project_name_1 ? p.project_name_1 + ' · ' : ''}${p.lease_number}: ${p.company} (${p.lease_type}, leased ${p.lease_date})`,
    dma: p => `${p.name}: DMA / Slow Zone, voluntary 10 kn, expires ${p.expdate} (NOAA snapshot ${p.snapshot_date})`,
    prop: p => `${p.ssz}: proposed seasonal speed zone ${p.st_mo}/${p.st_day}–${p.end_mo}/${p.end_day} (2022 proposal, withdrawn Jan 2025)`,
    ship: p => `${p.themelayer}${p.objnam ? ': ' + p.objnam : ''}`,
    sma: p => `${p.zone_name} SMA: ${p.rule || ''} ${p.start_mmdd || ''}–${p.end_mmdd || ''}`,
    ca: p => `${p.zone_name}: ${p.rule || ''} ${p.start_mmdd || ''}–${p.end_mmdd || ''}`,
    'survey-hit': p => `NEFSC aerial survey design: ${p.location} block, ${Math.round(p.miles).toLocaleString()} miles of planned transect lines (the design, not flights flown)`,
  };
  // the survey lines are 1 px wide: an invisible wider copy takes the clicks
  map.addLayer({ id: 'survey-hit', type: 'line', source: 'survey', 'source-layer': 'nefsc_aerial_survey_lines',
                 layout: { visibility: map.getLayoutProperty('survey', 'visibility') || 'visible' }, paint: { 'line-width': 10, 'line-opacity': 0 } });
  map.on('mouseenter', 'survey-hit', () => map.getCanvas().style.cursor = 'pointer');
  map.on('mouseleave', 'survey-hit', () => map.getCanvas().style.cursor = '');
  for (const [lid, fmt] of Object.entries(POPUP)) {
    map.on('click', lid, e => { if (window.AREA_MODE && AREA_MODE()) return; const d = document.createElement('div'); d.style.fontSize = '12px';
      [...new Set(e.features.map(f => fmt(f.properties)))].slice(0, 4).forEach(t => { const r = document.createElement('div'); r.textContent = t; d.appendChild(r); });
      new maplibregl.Popup({ maxWidth: '340px' }).setLngLat(e.lngLat).setDOMContent(d).addTo(map); });
  }
  map.on('mouseenter', 'inat', () => map.getCanvas().style.cursor = 'pointer');
  map.on('mouseleave', 'inat', () => map.getCanvas().style.cursor = '');
  map.on('mouseenter', 'grid', () => map.getCanvas().style.cursor = 'pointer');
  map.on('mouseleave', 'grid', () => map.getCanvas().style.cursor = '');
});

// ---------------- labels: places, states/provinces, seafloor names, and one label per overlay polygon ----------------
const FONT_R = ['Noto Sans Regular'], FONT_I = ['Noto Sans Italic'], FONT_B = ['Open Sans Semibold'];   // glyphs in static/fonts (ranges 0-255, 256-511, 8192-8447)
const BASE_LABELS = [];
function lbl(id, src, layout, paint, opts = {}) {
  // label sources credit their own data; label_zones only repeats names of the overlays, which credit themselves
  if (!map.getSource('L-' + src)) map.addSource('L-' + src, { type: 'vector', tiles: tiles(src), maxzoom: 12, attribution: src === 'label_zones' ? '' : ATTR('tile', src) });
  map.addLayer(Object.assign({ id, type: 'symbol', source: 'L-' + src, 'source-layer': src,
    layout: Object.assign({ 'text-font': FONT_R, 'text-size': 11, 'text-max-width': 9, 'text-padding': 3 }, layout),
    paint: Object.assign({ 'text-color': '#444', 'text-halo-color': 'rgba(255,255,255,0.85)', 'text-halo-width': 1.2 }, paint) }, opts));
  return id;
}
function addLabels(overlays, ov0) {
  const isc = c => ['==', ['get', 'class'], c], pri1 = ['==', ['get', 'priority'], 1];
  const major = ['all', pri1, ['!=', ['get', 'map_scale'], 'action']];
  BASE_LABELS.push(
    lbl('lbl-country', 'label_places', { 'text-field': ['get', 'name'], 'text-font': FONT_B, 'text-size': 13, 'text-letter-spacing': 0.25 },
        { 'text-color': '#6d675d' }, { filter: isc('country'), maxzoom: 6.5 }),
    lbl('lbl-states', 'label_states', { 'text-field': ['step', ['zoom'], ['get', 'postal'], 6, ['get', 'name']], 'text-transform': 'uppercase',
        'text-letter-spacing': 0.12, 'text-size': ['interpolate', ['linear'], ['zoom'], 4, 9, 8, 12] }, { 'text-color': '#8a8376' }, { minzoom: 4.5 }),
    lbl('lbl-water', 'label_places', { 'text-field': ['get', 'name'], 'text-font': FONT_I, 'text-letter-spacing': 0.05,
        'text-size': ['interpolate', ['linear'], ['zoom'], 5, 10, 9, 14] }, { 'text-color': '#2f6f8f' }, { filter: ['all', isc('water'), major], minzoom: 4.8 }),
    lbl('lbl-water2', 'label_places', { 'text-field': ['get', 'name'], 'text-font': FONT_I, 'text-size': 11 }, { 'text-color': '#2f6f8f' },
        { filter: ['all', isc('water'), ['!', major]], minzoom: 6.5 }),
    lbl('lbl-seafloor', 'label_places', { 'text-field': ['get', 'name'], 'text-font': FONT_I, 'text-size': ['interpolate', ['linear'], ['zoom'], 5, 10, 9, 13] },
        { 'text-color': '#3d6b80' }, { filter: ['all', isc('seafloor'), major], minzoom: 4.9 }),
    lbl('lbl-seafloor2', 'label_places', { 'text-field': ['get', 'name'], 'text-font': FONT_I, 'text-size': 11 }, { 'text-color': '#3d6b80' },
        { filter: ['all', isc('seafloor'), ['!', major]], minzoom: 7 }),
    lbl('lbl-undersea', 'label_undersea', { 'text-field': ['get', 'name'], 'text-font': FONT_I, 'text-size': 10 }, { 'text-color': '#6a8c9b' }, { minzoom: 6 }),
    lbl('lbl-places', 'label_places', { 'text-field': ['get', 'name'], 'symbol-sort-key': ['get', 'priority'] }, { 'text-color': '#333' },
        { filter: ['all', ['in', ['get', 'class'], ['literal', ['port', 'town', 'cape', 'island', 'waterway', 'region']]], major], minzoom: 4.9 }),
    lbl('lbl-places2', 'label_places', { 'text-field': ['get', 'name'], 'text-size': 10.5, 'symbol-sort-key': ['get', 'priority'] }, { 'text-color': '#333' },
        { filter: ['all', ['in', ['get', 'class'], ['literal', ['port', 'town', 'cape', 'island', 'waterway', 'region']]], ['!', major]], minzoom: 7 }));
  // polygon labels follow their overlay's checkbox
  for (const [id, , , , paint, vis] of overlays) {
    const col = paint['line-color']; if (!col) continue;
    lbl('lbl-' + id, 'label_zones', { 'text-field': ['get', 'label'], 'text-font': FONT_B, 'text-size': 10.5, 'text-max-width': 10,
        visibility: (vis || ov0.includes(id)) ? 'visible' : 'none' }, { 'text-color': col }, { filter: ['==', ['get', 'overlay'], id], minzoom: 7 });   // zone names from zoom 7: at range scale they crowded the data
  }
  const d = document.createElement('div'); d.className = 'chk';
  d.innerHTML = '<input type="checkbox" id="ov-labels" checked><label for="ov-labels" style="margin:0;font-weight:400"><span class="sw txt" aria-hidden="true">Aa</span>Place names, states/provinces, seafloor names</label>';
  d.querySelector('input').onchange = e => BASE_LABELS.concat(['stl', 'cbl']).forEach(l => map.setLayoutProperty(l, 'visibility', e.target.checked ? 'visible' : 'none'));
  document.getElementById('overlays').prepend(d);
}

// ---------------- overlay presets ----------------
const PRESETS = [   // [name, overlay ids (null = every overlay; source images stay off), tooltip]
  ['Essentials', ['ch', 'sma', 'dma', 'ship', 'wind', 'obs', 'labels'], 'Critical habitat, speed zones, shipping lanes, wind leases and OBIS sightings (the start view)'],
  ['Regulations', ['ch', 'sma', 'dma', 'ca', 'prop', 'eez', 'labels'], 'Critical habitat, U.S. and Canadian speed zones, the withdrawn 2022 proposal, the EEZ'],
  ['Shipping', ['ship', 'tss', 'sma', 'dma', 'wind', 'labels'], 'Shipping lanes and TSS, the Boston TSS before and after 2007, speed zones, wind leases'],
  ['Science', ['obs', 'survey', 'inat', 'dfo', 'dfo2', 'footprint', 'contours', 'seafeat', 'labels'], 'Sightings, survey design, DFO habitat, the model footprint, depth contours, seafloor features'],
  ['All', null, 'Every overlay'],
];
const OV_IDS = () => [...OVERLAYS.map(o => o[0]), 'labels'];
const ovBoxes = () => OV_IDS().map(id => document.getElementById('ov-' + id)).filter(Boolean);
function applyPreset(ids) {
  const want = new Set(ids || OV_IDS());
  ovBoxes().forEach(c => { const on = want.has(c.id.slice(3)); if (c.checked !== on) { c.checked = on; c.dispatchEvent(new Event('change', { bubbles: true })); } });
  document.querySelectorAll('details.ovg').forEach(d => d.open = [...d.querySelectorAll('.chk input')].some(c => c.checked));
  markPreset();
}
function markPreset() {
  const on = new Set(ovBoxes().filter(c => c.checked).map(c => c.id.slice(3)));
  document.querySelectorAll('#presets button').forEach((b, i) => { const want = PRESETS[i][1] || OV_IDS();
    b.setAttribute('aria-pressed', want.length === on.size && want.every(x => on.has(x))); });
}

// ---------------- the map key: grid ramp (applyLayer) plus a symbol for every overlay that is on ----------------
const KEY_NAME = { ch: 'Critical habitat', sma: 'Seasonal Management Area', dma: 'DMA / Slow Zone', ca: 'Canada 2026 zone', tss: 'Boston TSS corridor',
  dfo: 'DFO habitat (digitized)', dfo2: 'DFO habitat (isobath)', footprint: 'Model footprint (Jun–Aug)', seafeat: 'Seafloor feature', wind: 'Wind lease',
  ship: 'Shipping lane, TSS', prop: '2022 proposed zone', eez: 'EEZ / maritime boundary', contours: 'Depth contour', survey: 'Survey design line', inat: 'iNaturalist (~28 km)' };
const lum = h => { const c = [1, 3, 5].map(i => { const v = parseInt(h.slice(i, i + 2), 16) / 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };   // relative luminance, for text on a color
function updateLegendKeys() {
  const ul = document.getElementById('lc-keys'); if (!ul) return;
  ul.textContent = '';
  for (const [id, , , type, paint] of OVERLAYS) {
    const c = document.getElementById('ov-' + id); if (!c || !c.checked) continue;
    const li = document.createElement('li'), t = document.createElement('span');
    if (id === 'obs') {
      li.className = 'wide';
      const one = T.only ? `<svg class="sw" viewBox="0 0 24 12" aria-hidden="true"><circle cx="12" cy="6" r="3.6" fill="${MONTH_COLORS[T.m - 1]}"/></svg>` : swatch(id, type, paint);
      li.innerHTML = one;
      t.textContent = T.only ? `Sightings, ${FULL_MONTH[T.m - 1]}${T.trail ? ' (+ 2 months before, fainter)' : ''}` : 'Sightings, color = month';
      li.appendChild(t);
      if (!T.only) { const strip = document.createElement('div'); strip.className = 'mstrip'; strip.setAttribute('aria-hidden', 'true');
        MONTH_COLORS.forEach((col, i) => { const b = document.createElement('span'); b.style.background = col; b.textContent = ML[i]; b.style.color = lum(col) < 0.3 ? '#fff' : '#1d2a33'; strip.appendChild(b); });
        li.appendChild(strip); }
    } else {
      li.innerHTML = swatch(id, type, paint); t.textContent = KEY_NAME[id] || id;
      if (id === 'inat' && T.only) t.textContent += `, ${FULL_MONTH[T.m - 1]}${T.trail ? ' (+ 2 months before)' : ''}`;
      li.appendChild(t);
    }
    ul.appendChild(li);
  }
  const m = mapMonth();                           // one line for the speed-zone seasons, when any seasonal zone layer is on
  if (m && SEASON_ZONES.some(([id]) => document.getElementById('ov-' + id)?.checked)) {
    const li = document.createElement('li'); li.className = 'wide';
    li.innerHTML = '<svg class="sw" viewBox="0 0 24 12" aria-hidden="true"><line x1="2" y1="6" x2="22" y2="6" stroke="#1565c0" stroke-width="2" opacity="0.22"/></svg>';
    const t = document.createElement('span'); t.textContent = `Faded speed zone: not active in ${FULL_MONTH[m - 1]}`; li.appendChild(t); ul.appendChild(li);
  }
  ul.style.display = ul.children.length ? '' : 'none';
}
document.getElementById('panel').addEventListener('change', e => { if (e.target.id && e.target.id.startsWith('ov-')) { markPreset(); updateLegendKeys(); } });
(() => {
  const card = document.getElementById('legendcard'), tg = document.getElementById('lc-toggle');
  const set = open => { card.classList.toggle('collapsed', !open); tg.setAttribute('aria-expanded', open);
    tg.setAttribute('aria-label', open ? 'Hide the map key' : 'Show the map key'); tg.title = tg.getAttribute('aria-label'); };
  tg.onclick = () => set(card.classList.contains('collapsed'));
  set(!window.matchMedia('screen and (max-width: 900px)').matches);          // phones start with the ramp only
})();

// ---------------- overlay groups (collapsible); a source image sits under the layer digitized from it ----------------
const GROUPS = [
  ['Regulations and management', ['sma', 'dma', 'ca', 'ch', 'prop']],
  ['Shipping and ocean use', ['ship', 'tss', 'wind']],
  ['Science and analysis areas', ['dfo', 'dfo2', 'footprint']],
  ['Reference', ['labels', 'contours', 'seafeat', 'eez']],
];
const SOURCE_IMG = { tss: 'chart', dfo: 'fig33' };
function buildGroups() {
  const box = document.getElementById('overlays'), row = id => { const c = document.getElementById('ov-' + id); return c && c.closest('.chk'); };
  const dets = [];
  for (const [name, ids] of GROUPS) {
    const det = document.createElement('details'); det.className = 'ovg';
    const sum = document.createElement('summary'), all = document.createElement('input'), t = document.createElement('span'), cnt = document.createElement('span');
    all.type = 'checkbox'; all.className = 'ovg-all'; all.title = 'Switch all layers in this group (source images excluded)'; all.setAttribute('aria-label', 'All layers: ' + name);
    t.textContent = name; cnt.className = 'cnt';
    const gap = document.createElement('span'); gap.className = 'gap'; gap.setAttribute('aria-hidden', 'true');
    sum.append(gap, t, cnt); det.appendChild(sum);
    // the switch-all box sits beside the summary (not inside it: no control nested in another), drawn in the same row
    const wrap = document.createElement('div'); wrap.className = 'ovg-wrap'; wrap.append(all, det);
    const mains = [];
    for (const id of ids) {
      const r = row(id); if (!r) continue; mains.push(r.querySelector('input')); det.appendChild(r);
      const im = SOURCE_IMG[id] && row(SOURCE_IMG[id]); if (im) { im.classList.add('sub'); det.appendChild(im); }
    }
    const boxes = () => [...det.querySelectorAll('.chk input')];
    sum.title = 'Show or hide the layers in this group';
    const upd = () => { const on = boxes().filter(c => c.checked).length, n = boxes().length; cnt.textContent = on ? `· ${on} of ${n} on` : `· ${n} layer${n === 1 ? '' : 's'}`;
      all.checked = mains.length > 0 && mains.every(c => c.checked); all.indeterminate = !all.checked && mains.some(c => c.checked); };
    all.onchange = () => { mains.forEach(c => { if (c.checked !== all.checked) { c.checked = all.checked; c.dispatchEvent(new Event('change')); } }); upd(); };
    det.addEventListener('change', e => { if (e.target !== all) upd(); });
    upd(); det.open = boxes().some(c => c.checked);      // groups with a layer on (defaults or ?ov=) start open
    dets.push(wrap);
  }
  box.prepend(...dets);                                   // anything not in GROUPS stays below
  document.querySelectorAll('#overlays > .loading, #whales > .loading').forEach(e => e.remove());
  // presets: one click for a coherent set of overlays; the chip whose set matches what is on shows as pressed
  const pr = document.createElement('div'); pr.id = 'presets'; pr.setAttribute('role', 'group'); pr.setAttribute('aria-label', 'Overlay presets');
  PRESETS.forEach(([name, ids, tip]) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = name; b.title = tip;
    b.onclick = () => applyPreset(ids); pr.appendChild(b); });
  box.prepend(pr);
  // whale observations have their own section above the overlays (their month tools are added by initTime)
  const wb = document.getElementById('whales');
  ['obs', 'survey', 'inat'].forEach(id => { const r = row(id); if (r) wb.appendChild(r); });
}

let AVAIL = {};
async function initLayers() {
  const rows = await api('/api/layers'); rows.forEach(r => AVAIL[r.variable] = r.periods);
  const sel = document.getElementById('layer'); sel.textContent = '';
  let grp = null, og = null;      // options grouped by theme (value = index among available layers)
  LAYERS.filter(l => AVAIL[l[1]]).forEach((l, i) => {
    if (l[4] !== grp) { grp = l[4]; og = document.createElement('optgroup'); og.label = grp; sel.appendChild(og); }
    const o = document.createElement('option'); o.value = i; o.textContent = l[0]; og.appendChild(o); });
  const L0 = new URLSearchParams(location.search).get('layer');   // deep link: ?layer=<variable>
  if (L0) { const k = LAYERS.filter(l => AVAIL[l[1]]).findIndex(l => l[1] === L0); if (k >= 0) sel.value = k; }
  sel.onchange = () => { fillPeriods(); applyLayer(); updateTimeNote(); };
  document.getElementById('period').onchange = () => {            // a month chosen here moves the month slider too
    const v = document.getElementById('period').value; if (MONTHS.includes(v)) setMonth(+v, 'period'); applyLayer(); updateBadge(); };
  document.getElementById('pmask-on').onchange = applyLayer;      // applyLayer redraws the mask and the key's note
  document.getElementById('opacity').oninput = e => { map.setPaintProperty('grid', 'fill-opacity', +e.target.value); if (map.getLayer('gridr')) map.setPaintProperty('gridr', 'raster-opacity', +e.target.value); };
  fillPeriods(); applyLayer();
}
function current() { return LAYERS.filter(l => AVAIL[l[1]])[+document.getElementById('layer').value]; }
function fillPeriods() {
  const [, v, def] = current(); const ps = AVAIL[v]; const p = document.getElementById('period'); p.innerHTML = '';
  const want = ps.includes(mm(T.m)) ? mm(T.m) : def;              // monthly layers open on the slider's month
  ps.forEach(x => { const o = document.createElement('option'); o.value = x; o.textContent = MNAME[x] || x; if (x === want) o.selected = true; p.appendChild(o); });
}
// p-value masks for temperature change and trend layers (Welch t-test between eras; OLS trend with effective n)
const PMASK = {
  'temperature__bottomt_annual_change_5km_cetmap': 'temperature/bottomT_annual_change_pvalue_welch_range_laea_8km.tif',
  'temperature__sst_annual_change_5km_cetmap': 'temperature/sst_annual_change_pvalue_welch_range_laea_8km.tif',
  'temperature__bottomt_trend_2004_2026_c_per_decade_5km_cetmap': 'temperature/bottomT_trend_2004_2026_pvalue_5km_cetmap.tif',
  'temperature__sst_trend_2004_2026_c_per_decade_5km_cetmap': 'temperature/sst_trend_2004_2026_pvalue_5km_cetmap.tif',
};
function updatePmask() {
  const v = current()[1], rel = PMASK[v], on = document.getElementById('pmask-on').checked;
  document.getElementById('pmaskbox').style.display = rel ? '' : 'none';
  if (!rel) { if (map.getLayer('pmask')) map.setLayoutProperty('pmask', 'visibility', 'none'); return; }
  const cm = [[[-1, 0.05], [0, 0, 0, 0]], [[0.05, 2], [236, 236, 236, 205]]];
  const url = `${O}/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url=${encodeURIComponent('/cogs/' + VINTAGE + '/' + rel)}&colormap=${encodeURIComponent(JSON.stringify(cm))}${CogTiles.q()}`;
  if (map.getSource('pmask')) setTilesAttr('pmask', [url], ATTR('cog', rel));
  else { map.addSource('pmask', { type: 'raster', tileSize: 256, tiles: [url], attribution: ATTR('cog', rel) });
         map.addLayer({ id: 'pmask', type: 'raster', source: 'pmask', paint: { 'raster-resampling': 'nearest' } }, 'land'); }
  map.setLayoutProperty('pmask', 'visibility', on ? 'visible' : 'none');
}

// class statistics and COG lookups do not change within a page load (one vintage): ask the API once per URL
const MEMO = new Map();
const apiMemo = p => { if (!MEMO.has(p)) MEMO.set(p, api(p).catch(e => { MEMO.delete(p); throw e; })); return MEMO.get(p); };
let APPLY = 0, LAST_CM = null;        // LAST_CM: the raster colormap in use (the same for every month with shared classes)
async function applyLayer() {
  const my = ++APPLY;                                            // a newer call (e.g. the next month while playing) wins
  const [label, v, , kind] = current(); const per = document.getElementById('period').value;
  updatePmask();
  const pooled = MONTHS.includes(per) && monthly() && document.getElementById('t-fixed').checked;   // one scale for all 12 months
  const st = await apiMemo(`/api/layer_stats?variable=${encodeURIComponent(v)}` + (pooled ? '&pool=months' : `&period=${per}`));   // pooled: one request for all 12 months
  if (my !== APPLY) return;
  let breaks, cols;
  if (kind === 'div') { const m = st.q[6] !== null ? Math.max(Math.abs(st.q[0]), Math.abs(st.q[6])) : st.maxabs; breaks = [-0.75,-0.5,-0.25,0,0.25,0.5,0.75].map(f => f * m); cols = DIV; }
  else { const q = (st.qpos || st.q).filter(x => x !== null); breaks = [...new Set(q.map(x => +x.toPrecision(2)))]; cols = SEQ.slice(SEQ.length - breaks.length - 1); }
  const expr = ['step', ['get', 'value'], cols[0]]; breaks.forEach((b, i) => expr.push(b, cols[i + 1]));
  setTilesAttr('grid', [`${O}/tiles/cell_tiles/{z}/{x}/{y}?variable=${encodeURIComponent(v)}&period=${per}&vintage=${encodeURIComponent(VINTAGE)}`], ATTR('var', v));
  map.setPaintProperty('grid', 'fill-color', kind === 'seq' ? ['case', ['<=', ['get', 'value'], 0], 'rgba(0,0,0,0)', expr] : expr);
  // the same classes as a TiTiler interval colormap for the low-zoom raster view
  const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const edges = [-1e30, ...breaks, 1e30]; const cm = [];
  if (kind === 'seq') cm.push([[-1e30, 1e-30], [0, 0, 0, 0]]);
  for (let i = 0; i < edges.length - 1; i++) cm.push([[kind === 'seq' && i === 0 ? 1e-30 : edges[i], edges[i + 1]], [...rgb(cols[i]), 255]]);
  try {
    const c = await apiMemo(`/api/layer_cog?variable=${encodeURIComponent(v)}&period=${per}`);
    if (my !== APPLY) return;
    LAST_CM = pooled ? JSON.stringify(cm) : null;
    const url = `${O}/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url=${encodeURIComponent(c.display || c.path)}&bidx=${c.bidx}&colormap=${encodeURIComponent(JSON.stringify(cm))}${CogTiles.q()}`;
    if (map.getSource('gridr')) setTilesAttr('gridr', [url], ATTR('var', v));
    else { map.addSource('gridr', { type: 'raster', tileSize: 256, tiles: [url], attribution: ATTR('var', v) });
           map.addLayer({ id: 'gridr', type: 'raster', source: 'gridr', maxzoom: 7, paint: { 'raster-opacity': +document.getElementById('opacity').value, 'raster-resampling': 'nearest' } }, 'grid'); }
    map.setLayoutProperty('gridr', 'visibility', 'visible'); map.setLayerZoomRange('grid', 7, 24);
    layerDownload(c, per);
  } catch (e) { if (map.getLayer('gridr')) map.setLayoutProperty('gridr', 'visibility', 'none'); map.setLayerZoomRange('grid', 5, 24);   // cell tiles start at z5 (SEC-05)
                layerDownload(null); }
  const fmt = x => Math.abs(x) >= 100 ? x.toFixed(0) : Math.abs(x) >= 1 ? x.toFixed(1) : x.toPrecision(2);
  document.getElementById('legend').innerHTML = `<div class="bar">${cols.slice(0, breaks.length + 1).map(c => `<div style="background:${c}"></div>`).join('')}</div>
     <div class="ticks"><span>${kind === 'seq' ? '> 0' : fmt(-Math.abs(breaks[0]) * 4 / 3)}</span>${breaks.map(b => `<span>${fmt(b)}</span>`).join('')}<span></span></div>`;
  document.getElementById('lc-title').textContent = label; document.getElementById('lc-title').classList.remove('loading');
  map.once('idle', () => { document.getElementById('maploading').hidden = true; });   // the first grid layer has drawn
  document.getElementById('lc-note').textContent = [pooled ? 'Same classes for every month' : (MONTHS.includes(per) && monthly() ? 'Classes fitted to this month' : ''),
    kind === 'div' ? 'Centered on 0' : '', PMASK[v] && document.getElementById('pmask-on').checked ? 'Pale: change not significant (p ≥ 0.05)' : ''].filter(Boolean).join(' · ');
  document.getElementById('layernote').textContent = (pooled ? `${st.n.toLocaleString()} cell-months (all 12 months); range ${fmt(st.min)} to ${fmt(st.max)}.`
                                                               : `${st.n.toLocaleString()} cells; range ${fmt(st.min)} to ${fmt(st.max)}.`) +
    (kind === 'seq' ? ' Classes are quantiles of non-zero cells; zero cells transparent.' : ' Diverging scale centered on 0.') +
    (pooled ? ' The same classes for every month, so months compare directly.' : '') +
    (v.startsWith('sdm__') ? ' Relative suitability (0–1): not a probability of presence.' : '') + eraNote(v);
}
// "Download this layer (COG)" and its STAC item for the grid layer on the map, current period (workstream R): from /api/layer_cog,
// whose path is also the public download path (/cogs/<vintage>/...; the map's tiles may come from c.display, never the link); built as nodes, not HTML
function layerDownload(c, per) {
  const p = document.getElementById('layerdl'); p.replaceChildren();
  if (!c || !c.path) { p.hidden = true; return; }
  const a = (href, txt) => { const x = document.createElement('a'); x.href = href; x.textContent = txt; return x; };
  const lab = MONTHS.includes(per) ? MNAME[per] : per.startsWith('wy') ? 'WY' + per.slice(2) : '';
  p.append(a(c.path, 'Download this layer (COG' + (lab ? ', ' + lab : '') + ')'));
  if (c.band) p.append(` (band ${c.bidx}, ${c.band})`);
  if (c.stac) p.append(' · ', a(c.stac, 'STAC item'));
  p.hidden = false;
}
// why some layers end in 2019/2020: the whale model's eras end in 2019, and the temperature eras are matched to them on purpose
function eraNote(v) {
  if (/^temperature__.*(_annual_change_|_(spring|summer|fall|winter)_\w+_change_|_2010_2020_mean|_2003_2010_mean)/.test(v))
    return ' These years are matched to the whale model’s eras (2003–2009, 2010–2019), so ocean change and the whales’ shift are compared over the same years. ' +
           'For the full record to September 2026, see the trend 2004–2026 and the recent change (WY2021–2026) layers.';
  if (/^(duke_|change__narw_)/.test(v)) return ' The whale model’s latest era ends in 2019; no newer version of the model is public.';
  if (/^(risk|cumulative__cumulative_index|speedzones__risk)/.test(v))
    return ' Whales are the 2010–2019 model average (the latest the model offers), combined with 2025 traffic.';
  return '';
}
// ---------------- month slider: one month for the grid layer and the OBIS sightings; Play steps through the year ----------------
const mm = m => String(m).padStart(2, '0');
const M0 = +(new URLSearchParams(location.search).get('month') || 0);       // deep link: ?month=1..12
const T = { m: M0 >= 1 && M0 <= 12 ? M0 : 4, playing: false, only: false, trail: false, counts: null };
function monthly() { return (AVAIL[current()[1]] || []).includes('01'); }   // the grid layer has monthly values
function obsOn() { const c = document.getElementById('ov-obs'); return !!(c && c.checked); }
function inatOn() { const c = document.getElementById('ov-inat'); return !!(c && c.checked); }
// the month the map shows, or null: the grid layer's month, or the slider's month when sightings are shown by month
function mapMonth() {
  const per = document.getElementById('period').value;
  let gridMonth = false; try { gridMonth = monthly() && MONTHS.includes(per); } catch (e) { /* layer list not loaded yet */ }
  return gridMonth || ((obsOn() || inatOn()) && T.only) ? T.m : null;
}
// speed zones with an active season: [overlay id, start field, end field, 'mmdd' text ('11-01') or 'mo' (integer month)]
// zones are faded in months outside their season (active for at least part of the month counts as active, as in s15)
const SEASON_ZONES = [['sma', 'start_mmdd', 'end_mmdd', 'mmdd'], ['ca', 'start_mmdd', 'end_mmdd', 'mmdd'], ['prop', 'st_mo', 'end_mo', 'mo']];
function applySeasons() {
  const m = mapMonth();
  for (const [id, f0, f1, kind] of SEASON_ZONES) {
    if (!map.getLayer(id)) continue;
    const mo = f => kind === 'mmdd' ? ['to-number', ['slice', ['get', f], 0, 2]] : ['to-number', ['get', f]];
    const s = mo(f0), e = mo(f1);
    const active = ['case', ['<=', s, e], ['all', ['<=', s, m || 0], ['<=', m || 0, e]], ['any', ['>=', m || 0, s], ['<=', m || 0, e]]];
    map.setPaintProperty(id, 'line-opacity', m ? ['case', active, 1, 0.22] : 1);
  }
}
const FULL_MONTH = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
// the years behind each monthly grid layer, for the map's month badge (sightings span all years)
function layerYears(v) {
  if (/_2010_2019$/.test(v)) return 'Model average 2010–2019';
  if (/_2003_2009$/.test(v)) return 'Model average 2003–2009';
  if (/^risk.*traffic_share$/.test(v) || v.startsWith('ais_speed__')) return 'AIS 2025';
  if (v.startsWith('dfo_ais__')) return 'Canadian AIS 2025';
  if (v.startsWith('cumulative__')) return 'Whales 2010–2019 · traffic 2025 · gear 2020–24';
  if (v.startsWith('risk')) return 'Whales 2010–2019 · traffic 2025';
  return '';
}
// the time period a non-monthly grid layer shows, for the map badge: [title, years]; explicit per layer, guessed only as a fallback
const SEASON_OF = l => [['winter', 'Winter (Dec–Feb)'], ['spring', 'Spring (Mar–May)'], ['summer', 'Summer (Jun–Aug)'], ['fall', 'Fall (Sep–Nov)']]
  .find(([k]) => l.toLowerCase().includes(k))?.[1];
const PERIOD_RULES = [   // [variable pattern, title (or null = season from the label, else Annual), years]
  [/^change__narw_density/, null, 'Change 2010–2019 vs 2003–2009 (model eras)'],
  [/^speedzones__risk_outside_active_sma_annual$/, 'Annual', 'Whales 2010–2019 · traffic 2025'],
  [/^ais_2025_mean_transits/, 'Annual total', 'AIS 2025'],   // transits in all of 2025, averaged over the 100 m cells in each 5 km cell
  [/^cumulative__stressor_vessel_traffic/, 'Annual', 'AIS 2025'],
  [/^cumulative__stressor_fixed_gear|^cumulative__fishing_.*landings/, 'Annual average', 'Landings 2020–2024'],
  [/^speedzones__sma_fraction|^cumulative__fishing_gear_coverage|^cumulative__stressor_wind|^covariates__/, 'Fixed', 'no time period'],
  [/^temperature__.*_annual_change_/, 'Change between eras', '2010–2020 vs 2003–2010'],
  [/^temperature__.*_trend_2004_2026/, 'Trend per decade', '2004–2026'],
  [/^temperature__.*_recent_change_/, 'Recent change', 'WY2021–2026 vs WY2011–2020'],
  [/^temperature__.*_annual_2010_2020_mean/, 'Annual mean', '2010–2020'],
  [/^sdm__/, null, 'SDM v1'],
];
function gridPeriod(v, label, per) {
  if (/^wy\d{4}$/.test(per)) return ['Water year ' + per.slice(2), 'Oct–Sep'];
  const r = PERIOD_RULES.find(([re]) => re.test(v));
  if (r) return [r[1] || SEASON_OF(label) || 'Annual', r[2]];
  const yrs = layerYears(v);
  if (SEASON_OF(label)) return [SEASON_OF(label), yrs];
  if (per === 'annual' || /annual/i.test(label)) return ['Annual', yrs];
  return ['Whole period', yrs];
}
function updateBadge() {               // the time shown on the map: the grid layer's month or period, and the sightings' month
  const b = document.getElementById('monthbadge'); if (!b) return;
  const per = document.getElementById('period').value, [label, v] = current();
  applySeasons(); updateLegendKeys();                            // speed-zone seasons and the key follow the map's month
  const gridMonth = monthly() && MONTHS.includes(per), obsMonth = (obsOn() || inatOn()) && T.only;
  b.style.display = 'block';                                     // the stylesheet hides it until the first update
  const line = (t, cls) => { const e = document.createElement(cls ? 'small' : 'span'); e.textContent = t; if (cls) e.className = cls; b.appendChild(e); };
  b.textContent = '';
  if (gridMonth) {
    const yrs = layerYears(v);
    line(FULL_MONTH[T.m - 1]); line(!yrs ? 'All years' : obsMonth ? `${yrs} · sightings all years` : yrs, 'sub');
  } else {
    const [title, yrs] = gridPeriod(v, label, per);
    line(title); if (yrs) line(yrs, 'sub');
    if (obsMonth) line(`Sightings: ${FULL_MONTH[T.m - 1]}, all years`, 'obs');
  }
}
function setShow(v) {                   // sightings: 'all' months, the slider's 'month', or 'trail' (+ the two months before it)
  T.only = v !== 'all'; T.trail = v === 'trail';
  const r = document.querySelector(`input[name="obs-show"][value="${v}"]`); if (r) r.checked = true;
  applySightings();
}
function updateTimeNote() {
  document.getElementById('t-fixedbox').style.display = monthly() ? '' : 'none';
  document.getElementById('t-note').textContent = monthly()
    ? 'Moves the grid layer, the sightings (when shown by month) and the speed zones: zones outside their season are faded.'
    : ((obsOn() || inatOn()) ? 'This grid layer has no monthly values; the slider moves the sightings (and the speed-zone seasons when the sightings are shown by month).'
                             : 'This grid layer has no monthly values.');
  updateBadge();
}
function applySightings() {                       // month colors always; optionally only the slider's month (+ two fainter before it)
  const prev = k => ((T.m - 1 - k + 12) % 12) + 1;
  if (map.getLayer('inat')) {                     // community sightings follow the same month choice (records without a month drop out)
    const ms = T.trail ? [T.m, prev(1), prev(2)] : [T.m];
    map.setFilter('inat', T.only ? ['in', ['get', 'month'], ['literal', ms]] : null);
    map.setPaintProperty('inat', 'circle-opacity', T.only && T.trail ? ['match', ['get', 'month'], T.m, 0.12, 0.05] : 0.12);
    map.setPaintProperty('inat', 'circle-stroke-opacity', T.only && T.trail ? ['match', ['get', 'month'], T.m, 0.6, prev(1), 0.3, 0.15] : 0.6);
  }
  if (!map.getLayer('obs')) { updateBadge(); return; }
  const base = ['==', ['get', 'source_group'], 'survey/other'];
  if (!T.only) {
    map.setFilter('obs', base); map.setPaintProperty('obs', 'circle-opacity', 0.9); map.setPaintProperty('obs', 'circle-stroke-opacity', 0.9);
    map.setLayoutProperty('obs', 'circle-sort-key', 0);
  } else {
    const ms = T.trail ? [T.m, prev(1), prev(2)] : [T.m];
    map.setFilter('obs', ['all', base, ['in', ['get', 'month'], ['literal', ms]]]);
    map.setPaintProperty('obs', 'circle-opacity', T.trail ? ['match', ['get', 'month'], T.m, 0.9, prev(1), 0.4, 0.2] : 0.9);
    map.setPaintProperty('obs', 'circle-stroke-opacity', T.trail ? ['match', ['get', 'month'], T.m, 0.9, 0.2] : 0.9);
    map.setLayoutProperty('obs', 'circle-sort-key', T.trail ? ['match', ['get', 'month'], T.m, 2, prev(1), 1, 0] : 0);   // this month on top
  }
  document.querySelectorAll('#obs-legend .mbars button').forEach((b, i) => b.classList.toggle('on', T.only && i + 1 === T.m));
  updateBadge();
}
async function setMonth(m, src) {                 // src 'period': the Period menu already shows this month
  T.m = ((m - 1) % 12 + 12) % 12 + 1;
  document.getElementById('t-month').value = T.m; document.getElementById('t-label').textContent = MNAME[mm(T.m)];
  const sm = document.getElementById('obs-show-m'); if (sm) sm.textContent = MNAME[mm(T.m)];
  const u = new URL(location.href); u.searchParams.set('month', mm(T.m)); history.replaceState(null, '', u);
  applySightings();
  const p = document.getElementById('period');
  if (src !== 'period' && monthly() && p.value !== mm(T.m) && [...p.options].some(o => o.value === mm(T.m))) { p.value = mm(T.m); await applyLayer(); }
  updateBadge();
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
const mapIdle = ms => new Promise(r => { const t = setTimeout(r, ms); map.once('idle', () => { clearTimeout(t); r(); }); map.triggerRepaint(); });
// while playing, the next month's raster tiles load on a hidden layer during the pause, so the next frame comes from cache
async function prefetchNext() {
  if (!monthly() || !LAST_CM || map.getZoom() >= 7) return;      // vector cell tiles above z7 are not prefetched
  try {
    const c = await apiMemo(`/api/layer_cog?variable=${encodeURIComponent(current()[1])}&period=${mm(T.m % 12 + 1)}`);
    const url = `${O}/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url=${encodeURIComponent(c.display || c.path)}&bidx=${c.bidx}&colormap=${encodeURIComponent(LAST_CM)}${CogTiles.q()}`;
    if (map.getSource('gridpre')) setTilesAttr('gridpre', [url], ATTR('var', current()[1]));
    else { map.addSource('gridpre', { type: 'raster', tileSize: 256, tiles: [url], attribution: ATTR('var', current()[1]) });
           map.addLayer({ id: 'gridpre', type: 'raster', source: 'gridpre', maxzoom: 7, paint: { 'raster-opacity': 0 } }, 'gridr'); }
    map.setLayoutProperty('gridpre', 'visibility', 'visible');
  } catch (e) { /* prefetch is only a speed-up */ }
}
const ICON_PLAY = '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M3 1.5L12 7L3 12.5z"/></svg>', ICON_PAUSE = '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M3 1.5h3v11H3zM8 1.5h3v11H8z"/></svg>';
async function togglePlay() {
  const b = document.getElementById('t-play');
  T.playing = !T.playing; b.innerHTML = T.playing ? ICON_PAUSE : ICON_PLAY;
  b.setAttribute('aria-label', T.playing ? 'Pause' : 'Play through the months'); b.title = b.getAttribute('aria-label');
  if (!T.playing) { if (map.getLayer('gridpre')) map.setLayoutProperty('gridpre', 'visibility', 'none'); return; }
  if (obsOn() && !T.only) setShow('month');      // playing shows one month of sightings at a time ('All months' brings them back)
  while (T.playing) {
    await setMonth(T.m + 1);
    await mapIdle(8000);                           // the frame waits for its tiles rather than flashing blank
    if (T.playing) { prefetchNext(); await sleep(800); }
  }
}
async function initTime() {
  const sl = document.getElementById('t-month');
  sl.value = T.m; document.getElementById('t-label').textContent = MNAME[mm(T.m)];
  sl.oninput = () => setMonth(+sl.value);
  document.getElementById('t-play').onclick = togglePlay;
  document.getElementsByName('t-scale').forEach(r => r.onchange = applyLayer);
  const badge = document.createElement('div'); badge.id = 'monthbadge'; badge.setAttribute('aria-live', 'polite'); map.getContainer().appendChild(badge);
  // the sightings' month legend under the OBIS checkbox: bars = records per month (click = that month), options, caveat
  const row = document.getElementById('ov-obs').closest('.chk'), leg = document.createElement('div'); leg.id = 'obs-legend';
  let counts = [];
  try { counts = await api('/api/sighting_months'); } catch (e) { counts = []; }
  const byM = Object.fromEntries(counts.map(r => [r.month == null ? 'none' : +r.month, +r.n]));
  const total = counts.reduce((a, r) => a + +r.n, 0), mx = Math.max(1, ...MONTH_COLORS.map((_, i) => byM[i + 1] || 0));
  const bars = document.createElement('div'); bars.className = 'mbars';
  const labs = document.createElement('div'); labs.className = 'mlabels';
  MONTH_COLORS.forEach((c, i) => {
    const n = byM[i + 1] || 0, b = document.createElement('button');
    const pct = n ? Math.max(4, Math.round(100 * n / mx)) : 0;     // the whole column is the button; the fill shows the count
    b.type = 'button'; b.style.background = `linear-gradient(to top, ${c} ${pct}%, transparent ${pct}%)`; b.dataset.month = i + 1;
    b.title = `${MNAME[mm(i + 1)]}: ${n.toLocaleString()} records; click to show this month only`;
    b.setAttribute('aria-label', b.title);
    b.onclick = () => { if (!T.only) setShow('month'); setMonth(i + 1); };
    bars.appendChild(b);
    const l = document.createElement('span'); l.textContent = ML[i]; labs.appendChild(l);
  });
  const cap = document.createElement('p'); cap.className = 'seg-cap'; cap.id = 'obs-show-cap'; cap.textContent = 'Show sightings from';
  const show = document.createElement('div'); show.className = 'seg'; show.setAttribute('role', 'radiogroup'); show.setAttribute('aria-labelledby', 'obs-show-cap');
  [['all', 'All months', 'Every record, colored by month'], ['month', MNAME[mm(T.m)], "Only the slider's month"],
   ['trail', '+ 2 before', "The slider's month and the two months before it, fainter"]].forEach(([v, text, tip]) => {
    const l = document.createElement('label'), i = document.createElement('input'), t = document.createElement('span');
    i.type = 'radio'; i.name = 'obs-show'; i.value = v; i.checked = v === 'all'; i.onchange = () => setShow(v);
    t.textContent = text; if (v === 'month') t.id = 'obs-show-m'; l.title = tip; l.append(i, t); show.appendChild(l); });
  const note = document.createElement('p'); note.className = 'note';
  note.textContent = `Color = month of the record (${total.toLocaleString()} survey records` + (byM.none ? `; gray = no month, ${byM.none.toLocaleString()}` : '') +
    '). Records show where surveys looked as well as where whales were.';
  leg.append(bars, labs, cap, show, note);
  row.after(leg);
  // the month choice also drives the community sightings: the options show when either layer is on, the OBIS bars only with OBIS
  const showLeg = () => { leg.style.display = obsOn() || inatOn() ? '' : 'none';
    for (const e of [bars, labs, note]) e.style.display = obsOn() ? '' : 'none';
    updateTimeNote(); };
  for (const id of ['ov-obs', 'ov-inat']) { const c = document.getElementById(id); if (c) c.addEventListener('change', showLeg); }
  showLeg();
  applySightings();
}

// ---------- cell popup: the clicked 5 km cell's values as a chart and table, in the report's style ----------
// Non-monthly layers show their own value and, where the database has one, a related series for the same cell
const SERIES_OF = [   // [layer pattern, related variable with a series, chart title]
  [/^risk__risk_index_annual_sum$/, 'risk__risk_index', 'Relative risk by month (annual traffic)'],
  [/^risk_monthly_traffic__risk_mt_annual_sum$/, 'risk_monthly_traffic__risk_mt', 'Relative risk by month (monthly traffic)'],
  [/^risk_speed__risk_speedweighted_annual_sum$/, 'risk_speed__risk_speedweighted', 'Speed-weighted risk by month'],
  [/^cumulative__cumulative_index_rangewide_annual$/, 'cumulative__cumulative_index_rangewide', 'Cumulative index by month'],
  [/^dfo_ais__dfo_ais_2025_vpd_annual$/, 'dfo_ais__dfo_ais_2025_vpd', 'Canadian AIS vessels per day, by month'],
  [/^temperature__bottomt_/, 'temperature__bottomt_wy_mean_5km_cetmap', 'Bottom temperature by water year (°C, Oct–Sep mean)'],
  [/^temperature__sst_/, 'temperature__sst_wy_mean_5km_cetmap', 'Surface temperature by water year (°C, Oct–Sep mean)'],
];
const ERA_PAIR = { duke_density_2010_2019: ['duke_density_2003_2009', '2003–2009'], duke_density_2003_2009: ['duke_density_2010_2019', '2010–2019'] };
const perLabel = p => /^wy\d{4}$/.test(p) ? p.slice(2) : (MNAME[p] || p);
let CELL_POP = null;
async function onCellClick(e) {
  if (window.AREA_MODE && AREA_MODE()) return;                // drawing or picking an area
  // a click on a feature with its own popup (iNaturalist, wind, DMA, zones, shipping) does not also open the cell popup
  const own = ['inat', 'wind', 'dma', 'prop', 'ship', 'sma', 'ca', 'survey-hit'].filter(l => map.getLayer(l) && map.getLayoutProperty(l, 'visibility') !== 'none');
  if (own.length && map.queryRenderedFeatures(e.point, { layers: own }).length) return;
  const [label, v] = current(), per = document.getElementById('period').value, { lng, lat } = e.lngLat;
  const at = va => api(`/api/cell_at?lon=${lng}&lat=${lat}&variable=${encodeURIComponent(va)}`);
  let r; try { r = await at(v); } catch (err) { return; }
  if (!r.cell_id || !r.values.length) return;
  const monthlySeries = r.values.length === 12 && r.values[0].period === '01';
  const rel = monthlySeries ? null : SERIES_OF.find(([re]) => re.test(v)), pair = monthlySeries ? ERA_PAIR[v] : null;
  const [relVals, pairVals] = await Promise.all([rel ? at(rel[1]).then(x => x.values, () => []) : [], pair ? at(pair[0]).then(x => x.values, () => []) : []]);
  const { sig } = AreaRender, el = (tag, cls, text) => { const x = document.createElement(tag); if (cls) x.className = cls; if (text !== undefined) x.textContent = text; return x; };
  // built with textContent: nothing from the database is parsed as HTML (SEC-09)
  const box = el('div', 'cellpop'), ns = lat >= 0 ? 'N' : 'S', ew = lng < 0 ? 'W' : 'E';
  box.append(el('h3', '', label), el('p', 'cp-sub', `5 km cell ${r.cell_id} · ${Math.abs(lat).toFixed(2)}° ${ns}, ${Math.abs(lng).toFixed(2)}° ${ew}`));
  if (!monthlySeries) {                                             // the layer's own value for the period shown
    const x = r.values.find(y => y.period === per) || r.values[0], [title, yrs] = gridPeriod(v, label, per);
    const p = el('p', 'cp-value'); p.append(el('b', '', sig(+x.value)), ` ${title}${yrs ? ' · ' + yrs : ''}`); box.appendChild(p);
  }
  const series = monthlySeries ? r.values : relVals;
  let chart = null;
  if (series.length >= 3) {
    const title = monthlySeries ? (pair ? 'By month, both model eras' : 'By month') : rel[2];
    box.appendChild(el('h4', '', title));
    const wrap = el('div', 'cp-chart'), cv = document.createElement('canvas'); wrap.appendChild(cv); box.appendChild(wrap);
    const labels = series.map(x => perLabel(x.period)), hi = monthlySeries ? T.m - 1 : -1;
    cv.setAttribute('role', 'img');
    const mx = series.reduce((a, x) => +x.value > +a.value ? x : a, series[0]);
    cv.setAttribute('aria-label', `${title}: highest ${sig(+mx.value)} in ${perLabel(mx.period)}. The table below lists every value.`);
    const ds = [{ label: pair ? (v.endsWith('2010_2019') ? '2010–2019' : '2003–2009') : 'This cell', data: series.map(x => +x.value), borderColor: '#0b5d8c', backgroundColor: '#0b5d8c',
                  pointRadius: series.map((_, i) => i === hi ? 5 : 2.5), pointBackgroundColor: series.map((_, i) => i === hi ? '#ffffff' : '#0b5d8c'), pointBorderWidth: series.map((_, i) => i === hi ? 2.5 : 1) }];
    if (pairVals.length === series.length) ds.push({ label: pair[1], data: pairVals.map(x => +x.value), borderColor: '#90caf9', backgroundColor: '#90caf9', borderDash: [5, 3], pointRadius: 0 });
    // the table: the same numbers, with the report's precision rule per column
    const det = el('details', 'cp-table'), sum = el('summary', '', 'Values');
    det.appendChild(sum);
    const head = ['Period', pair ? ds[0].label : 'Value'].concat(ds.length > 1 ? [pair[1]] : []);
    AreaRender.table(det, head, series.map((x, i) => [perLabel(x.period), sig(+x.value)].concat(ds.length > 1 ? [sig(+pairVals[i].value)] : [])));
    box.appendChild(det);
    chart = () => new Chart(cv, { type: 'line', data: { labels, datasets: ds },
      options: { responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: 'index', intersect: false },
        plugins: { legend: { display: ds.length > 1, labels: { boxWidth: 12 } } },
        scales: { x: { ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: monthlySeries ? 12 : 8 } }, y: { beginAtZero: !/temperature/.test(v) } } } });
    if (monthlySeries) box.appendChild(el('p', 'cp-note', `Open circle: ${FULL_MONTH[T.m - 1]}, the slider's month.`));
  } else if (monthlySeries === false && !rel) box.appendChild(el('p', 'cp-note', 'This layer has one value per cell; there is no series to chart.'));
  if (r.geometry) {
    const b = el('button', 'cp-analyze', 'Analyze this 5 km cell'); b.type = 'button';
    b.onclick = () => { if (CELL_POP) CELL_POP.remove(); AreaUI.select({ geometry: r.geometry, name: `5 km cell ${r.cell_id}` }); };
    box.appendChild(b);
  }
  if (CELL_POP) CELL_POP.remove();
  if (window.sheetTo) sheetTo('peek');                         // phones: the sheet would cover the popup
  CELL_POP = new maplibregl.Popup({ maxWidth: '380px', className: 'cellpopup', focusAfterOpen: true }).setLngLat(e.lngLat).setDOMContent(box).addTo(map);
  if (chart) { const c = chart(); CELL_POP.on('close', () => c.destroy()); }
}

// ---------- tabs (ARIA tabs: arrow keys, Home and End move between them) ----------
const TABS = [...document.querySelectorAll('nav [role=tab]')];
TABS.forEach(b => b.onclick = () => {
  TABS.forEach(x => { const on = x === b; x.classList.toggle('on', on); x.setAttribute('aria-selected', on); x.tabIndex = on ? 0 : -1; });
  document.querySelectorAll('section[role=tabpanel]').forEach(s => s.classList.toggle('on', s.id === 'tab-' + b.dataset.tab));
  document.body.classList.toggle('wide', b.dataset.tab === 'area'); setTimeout(() => map.resize(), 50);
  if (window.sheetAtLeast) sheetAtLeast(b.dataset.tab === 'map' ? 'peek' : 'half');
  if (b.dataset.tab === 'charts') drawCharts();
  if (b.dataset.tab === 'about') drawRuns();
});
document.querySelector('nav[role=tablist]').addEventListener('keydown', e => {
  const i = TABS.indexOf(document.activeElement); if (i < 0) return;
  const j = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: TABS.length - 1 }[e.key]; if (j === undefined) return;
  e.preventDefault(); const t = TABS[(j + TABS.length) % TABS.length]; t.focus(); t.click();
});

document.getElementById('about-link').onclick = e => { e.preventDefault(); document.getElementById('tabbtn-about').click();
  if (window.sheetAtLeast) sheetAtLeast('half'); document.getElementById('tabbtn-about').focus(); };
// printing the map view: a heading with the layer, period and link (the print stylesheet hides the panel)
window.addEventListener('beforeprint', () => {
  const h = document.getElementById('print-head'), badge = document.getElementById('monthbadge'); h.textContent = '';
  const b = document.createElement('b'); b.textContent = 'North Atlantic Right Whale Exposure Explorer'; h.append(b, document.createElement('br'));
  const cur = document.getElementById('layer').selectedOptions[0];
  h.append(`${cur ? cur.textContent : ''} · ${badge ? [...badge.children].map(x => x.textContent).join(', ') : ''} · ${document.getElementById('vintage').textContent} · printed ${new Date().toLocaleDateString('en-US', { dateStyle: 'medium' })}`,
           document.createElement('br'), location.href);
});

// ---------- panel: collapsible on wide screens, a bottom sheet (peek, half, full) on phones ----------
(() => {
  const body = document.body, aside = document.getElementById('panel'), handle = document.getElementById('sheet-handle'), tog = document.getElementById('panel-toggle');
  const phone = window.matchMedia('screen and (max-width: 900px)'), ORDER = ['peek', 'half', 'full'];
  const set = st => { body.dataset.sheet = st; handle.setAttribute('aria-label', `Resize the panel (now ${st === 'peek' ? 'minimized' : st === 'half' ? 'half height' : 'full height'})`);
                      setTimeout(() => map.resize(), 260); };
  // on phones the sheet covers the lower map, so zooming to an area keeps it in the open part
  window.mapPadding = () => { if (!phone.matches) return 60; const h = Math.min(innerHeight * 0.5, aside.getBoundingClientRect().height);
    return { top: 70, left: 24, right: 56, bottom: Math.round(h) + 24 }; };
  window.sheetTo = st => { if (phone.matches) set(st); };          // e.g. lower the sheet so a map popup is not hidden
  window.sheetAtLeast = st => { if (phone.matches && ORDER.indexOf(body.dataset.sheet) < ORDER.indexOf(st)) set(st); };
  set('half');
  // on phones a tab change scrolls the sheet to the tabs, so the chosen view's content is in sight
  TABS.forEach(t => t.addEventListener('click', () => { if (!phone.matches) return; const nav = document.querySelector('nav[role=tablist]');
    if (aside.scrollTop > nav.offsetTop - 28 || aside.scrollTop + aside.clientHeight < nav.offsetTop + 200) aside.scrollTo({ top: nav.offsetTop - 28 }); }));
  handle.onclick = () => { if (!moved) set(ORDER[(ORDER.indexOf(body.dataset.sheet) + 1) % 3]); };
  handle.addEventListener('keydown', e => { const i = ORDER.indexOf(body.dataset.sheet);
    if (e.key === 'ArrowUp') { e.preventDefault(); set(ORDER[Math.min(2, i + 1)]); } if (e.key === 'ArrowDown') { e.preventDefault(); set(ORDER[Math.max(0, i - 1)]); } });
  // drag the handle; on release the sheet snaps to the nearest of the three heights
  let y0 = null, h0 = 0, moved = false;
  handle.addEventListener('pointerdown', e => { y0 = e.clientY; h0 = aside.getBoundingClientRect().height; moved = false; handle.setPointerCapture(e.pointerId); aside.classList.add('dragging'); });
  handle.addEventListener('pointermove', e => { if (y0 === null) return; const dy = y0 - e.clientY; if (Math.abs(dy) > 4) moved = true;
    if (moved) aside.style.height = Math.max(96, Math.min(innerHeight - 48, h0 + dy)) + 'px'; });
  handle.addEventListener('pointerup', () => { if (y0 === null) return; y0 = null; aside.classList.remove('dragging');
    if (!moved) return; const h = aside.getBoundingClientRect().height; aside.style.height = '';
    const hs = { peek: 132, half: innerHeight * 0.5, full: innerHeight - 48 };
    set(ORDER.reduce((a, k) => Math.abs(hs[k] - h) < Math.abs(hs[a] - h) ? k : a, 'peek')); });
  tog.onclick = () => { const c = body.classList.toggle('collapsed'); tog.textContent = c ? 'Show panel' : 'Hide panel'; tog.setAttribute('aria-expanded', !c);
    setTimeout(() => map.resize(), 50); };
})();
const ML = ['J','F','M','A','M','J','J','A','S','O','N','D'];
function mk(id, cfg) { if (charts[id]) charts[id].destroy(); charts[id] = new Chart(document.getElementById(id), cfg); }

let chartsDone = false;
async function drawCharts() {
  if (chartsDone) return; chartsDone = true;
  const sm = await api('/api/sma_coverage');
  mk('c-sma', { type: 'bar', data: { labels: ML, datasets: [
      { label: '% of risk in active SMAs', data: sm.map(r => r.pct_in_active_sma), backgroundColor: '#90caf9' },
      { label: '% of speed-weighted risk', data: sm.map(r => r.pct_speedweighted_risk_in_active_sma), backgroundColor: '#1565c0' } ] },
    options: { scales: { y: { max: 100, title: { display: true, text: '%' } } } } });
  const comp = await api('/api/compliance'); const zones = [...new Set(comp.map(r => r.zone_name))];
  const zs = document.getElementById('zone'); zones.forEach(z => { const o = document.createElement('option'); o.textContent = z; if (z === 'Great South Channel') o.selected = true; zs.appendChild(o); });
  const drawComp = () => { const rows = comp.filter(r => r.zone_name === zs.value);
    mk('c-comp', { type: 'line', data: { labels: rows.map(r => r.season.replace('_', '–').replace(/20(\d\d)$/, '$1')), datasets: [
        { label: '> 10 kn', data: rows.map(r => r.pct_dist_over_10kn), borderColor: '#c62828', backgroundColor: '#c62828' },
        { label: '> 12 kn', data: rows.map(r => r.pct_dist_over_12kn), borderColor: '#f48fb1', backgroundColor: '#f48fb1' } ] },
      options: { scales: { y: { min: 0, title: { display: true, text: '% of ≥ 65 ft distance' } } } } }); };
  zs.onchange = drawComp; drawComp();
  const rc = await api('/api/sdm_response'); const NAMES = { log_depth_m: 'log(depth + 1), m', log_slope_deg: 'log(slope + 1), °',
    dist_shelfbreak_km: 'distance to 200 m isobath, km', bottomT_C: 'bottom temperature, °C', sst_C: 'surface temperature, °C' };
  const box2 = document.getElementById('sdm-curves');
  for (const cov of [...new Set(rc.map(r => r.covariate))]) {
    const cv = document.createElement('canvas'); cv.id = 'c-sdm-' + cov; cv.height = 170; box2.appendChild(cv);
    const ds = ['tg', 'random'].map((b, i) => ({ label: b === 'tg' ? 'target-group' : 'random', borderColor: i ? '#9e9e9e' : '#00695c', backgroundColor: i ? '#9e9e9e' : '#00695c',
      pointRadius: 0, borderDash: i ? [4, 3] : [], data: rc.filter(r => r.covariate === cov && r.background === b).map(r => ({ x: r.value, y: r.suitability })) }));
    mk(cv.id, { type: 'line', data: { datasets: ds }, options: { parsing: false, plugins: { title: { display: true, text: NAMES[cov] || cov }, legend: { labels: { boxWidth: 10 } } },
      scales: { x: { type: 'linear' }, y: { min: 0, max: 1, title: { display: true, text: 'suitability' } } } } });
  }
}

async function drawRuns() {
  const r = await api('/api/runs');
  const el = document.getElementById('runs'); el.textContent = '';      // text only (SEC-09); the API no longer sends commits or notes (SEC-11)
  r.forEach((x, i) => { if (i) el.append(document.createElement('br')); el.append(`run ${x.run_id}: ${String(x.started).slice(0, 16)} · ${x.status} · ${x.vintage}`); });
}
// About tab: every source with its license and required credit (from /api/sources; the same list as LICENSES.txt in the ZIP)
function drawSources() {
  const box = document.getElementById('sources'); if (!box) return;
  if (!SRC) { box.textContent = 'The list of sources could not be loaded.'; return; }
  box.replaceChildren();
  const R = AreaRender, p = SRC.project, nc = SRC.project_nc, ob = SRC.obis_datasets, lic = ob.right_whale_datasets_by_license || {};
  const intro = document.createElement('p');
  intro.innerHTML = `This site and its downloads are non-commercial. Derived data (risk, traffic, cumulative index, temperature and other grids, area results): ` +
    `${R.link(p.license_url, p.license_name)}, credit “${R.esc(p.credit)}” SDM suitability layers: ${R.link(nc.license_url, nc.license_name)}, ` +
    `because the model is trained partly on CC BY-NC records. Sighting records keep their own licenses: the ${(lic['CC0-1.0'] || 0) + (lic['CC-BY-4.0'] || 0) + (lic['CC-BY-NC-4.0'] || 0) + (lic.none || 0)} OBIS datasets of right whale records ` +
    `are CC0 (${lic['CC0-1.0'] || 0}), CC BY (${lic['CC-BY-4.0'] || 0}) or CC BY-NC (${lic['CC-BY-NC-4.0'] || 0}; non-commercial use only)` +
    `${lic.none ? `, and ${lic.none} states no license (shown, not redistributed)` : ''}; every OBIS dataset used, with its citation: ` +
    `<a href="${R.esc(ob.url)}">obis_datasets.csv</a>. iNaturalist observations carry each observer's license (map popup).`;
  box.appendChild(intro);
  // one block per source (the panel is too narrow for a three-column table): name and provider, license and notes, credit, terms
  const list = document.createElement('ul'); list.className = 'srclist';
  for (const s of SRC.sources.filter(s => s.source_id !== p.source_id && s.source_id !== nc.source_id)) {
    const li = document.createElement('li');
    li.innerHTML = `<b>${R.esc(s.name)}</b> <span class="srcprov">${R.esc(s.provider)}</span><br>` +
      `License: ${R.link(s.license_url, s.license_name)}${s.conditions ? ` · ${R.esc(s.conditions)}` : ''}<br>` +
      `<span class="srccredit">Credit: ${R.esc(s.credit)}</span><br>` +
      `<span class="srcprov">Terms: ${R.link(s.terms_url, s.terms_url)} (checked ${R.esc(s.checked)})</span>`;
    list.appendChild(li);
  }
  box.appendChild(list);
}

// open a tab from the link, e.g. /?tab=charts
const T0 = new URLSearchParams(location.search).get('tab');
if (T0) { const b = [...document.querySelectorAll('nav button[data-tab]')].find(x => x.dataset.tab === T0); if (b) b.click(); }   // no selector built from the URL (SEC-12)

// ---------------- welcome guide and guided tour (Documents/DASHBOARD.md, "Welcome and tour") ----------------
// The welcome card opens on a first visit only: not when the link opens an area, a drawn shape or a tab (a shared link or a demo),
// not after "Don't show this at start" (remembered in this browser), and not with ?welcome=0; ?welcome=1 always opens it.
const W_KEY = 'rw-welcome-off-v1';
const store = { get: k => { try { return localStorage.getItem(k); } catch (e) { return null; } },
                set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* private mode: the card just shows again */ } } };
function openWelcome() {
  const d = document.getElementById('welcome'); if (d.open) return;
  document.getElementById('w-off').checked = true;          // closing it once is enough; clearing the box keeps it coming back
  const v = document.getElementById('vintage').textContent.replace(/^Data as of /, ''); if (/\d{4}/.test(v)) document.getElementById('w-asof').textContent = v;
  d.showModal();
}
(() => {
  const d = document.getElementById('welcome');
  d.addEventListener('close', () => store.set(W_KEY, document.getElementById('w-off').checked ? '1' : '0'));
  document.getElementById('w-explore').onclick = () => d.close('explore');
  document.getElementById('w-tour').onclick = () => { d.close('tour'); startTour(); };
  document.getElementById('w-show').onclick = () => { d.close('finding'); showFinding(); };
  document.getElementById('guide-link').onclick = e => { e.preventDefault(); openWelcome(); };
  document.getElementById('about-guide').onclick = () => openWelcome();
  const p = new URLSearchParams(location.search);
  const want = p.get('welcome') === '1' || (p.get('welcome') !== '0' && !p.has('area') && !p.has('g') && !p.has('tab') && store.get(W_KEY) !== '1');
  if (want) openWelcome();
})();
// "Show me": Cape Cod Bay SMA in April, whale density, with its area results (14.7% of all modeled whales in April, 2026-12 vintage)
function showFinding() {
  const sel = document.getElementById('layer'), k = [...sel.options].findIndex(o => /^Whale density 2010–2019/.test(o.textContent));
  if (k >= 0 && sel.selectedIndex !== k) { sel.selectedIndex = k; sel.dispatchEvent(new Event('change')); }
  setMonth(4);
  if (window.AreaUI) AreaUI.select({ id: 'sma:cape-cod-bay' });
}
const TOUR = [
  { sel: '#layer', sheet: 'half', title: 'Choose what the grid shows',
    text: 'Each 5 km cell can show modeled whale density, relative strike risk, vessel traffic and speed, the cumulative index, or ocean temperature. Units and years are in each name.' },
  { sel: '#timebox', sheet: 'half', title: 'Step through the year',
    text: 'Drag the slider or press Play. The grid layer and the OBIS sightings change together, and the badge at the top left of the map names the month and the years behind it.',
    tip: 'Tip: "Compare months" keeps one color scale for all 12 months, so April and September are directly comparable.' },
  { sel: '#legendcard', sheet: 'peek', title: 'Read the map',
    text: 'The key explains the colors and every overlay that is on. Presets in the panel switch whole sets: Essentials, Regulations, Shipping, Science or All.' },
  { sel: null, sheet: 'peek', title: 'Look at one place',
    text: 'Click any cell for its values as a chart and table, with the other model era for comparison. "Analyze this 5 km cell" runs the full analysis on it.' },
  { sel: '.areabox', sheet: 'half', title: 'Analyze an area',
    text: 'Pick one of 98 ready-made areas, from Seasonal Management Areas to shipping approaches, or draw your own. Results cover whales with uncertainty, relative risk, vessel speeds, gear, overlap and temperature, with a printable report and a data download.' },
  { sel: '#tabbtn-about', sheet: 'half', title: 'Check the method',
    text: 'Methods, data sources, limitations and the data version. Read it before quoting a number: the risk layers are relative indices, and sightings reflect survey effort.' },
];
let TOUR_I = -1, TOUR_FROM = null;
const phoneNow = () => window.matchMedia('screen and (max-width: 900px)').matches;
function tourTarget(s) {
  if (s.sel) { const e = document.querySelector(s.sel); if (e && e.getBoundingClientRect().width) return e.getBoundingClientRect(); }
  const m = document.getElementById('main').getBoundingClientRect();            // the map: a box in its open part
  const cx = m.left + m.width / 2, cy = phoneNow() ? innerHeight * 0.4 : m.top + m.height / 2, w = Math.min(260, m.width * 0.5), h = 170;
  return { left: cx - w / 2, top: cy - h / 2, width: w, height: h, right: cx + w / 2, bottom: cy + h / 2 };
}
function placeTour() {
  if (TOUR_I < 0) return;
  const r = tourTarget(TOUR[TOUR_I]), spot = document.getElementById('tour-spot'), card = document.getElementById('tour-card'), pad = 6;
  const L = r.left - pad, T0 = r.top - pad, Wd = r.width + 2 * pad, Ht = r.height + 2 * pad;
  Object.assign(spot.style, { left: L + 'px', top: T0 + 'px', width: Wd + 'px', height: Ht + 'px' });
  // the dim layer covers the screen except a hole over the control (even-odd path), so only the control can be clicked
  document.getElementById('tour-dim').style.clipPath =
    `path(evenodd, 'M0 0H${innerWidth}V${innerHeight}H0Z M${L} ${T0}h${Wd}v${Ht}h${-Wd}Z')`;
  const ch = card.offsetHeight, cw = card.offsetWidth, clampY = y => Math.max(12, Math.min(innerHeight - ch - 12, y));
  if (phoneNow()) {                                     // above the target when it is low on the screen, else below it
    card.style.top = (r.top > innerHeight / 2 ? Math.max(12, r.top - ch - 16) : Math.min(innerHeight - ch - 12, r.bottom + 16)) + 'px';
  } else if (innerWidth - r.right > cw + 32) { card.style.left = (r.right + 20) + 'px'; card.style.top = clampY(r.top + r.height / 2 - ch / 2) + 'px'; }
  else { card.style.left = Math.max(12, Math.min(innerWidth - cw - 12, r.left)) + 'px'; card.style.top = (r.bottom + ch + 28 < innerHeight ? r.bottom + 16 : Math.max(12, r.top - ch - 16)) + 'px'; }
}
function tourStep(i) {
  TOUR_I = i; const s = TOUR[i], card = document.getElementById('tour-card');
  document.getElementById('tour-step').textContent = `Step ${i + 1} of ${TOUR.length}`;
  const dots = card.querySelector('.tc-dots'); dots.textContent = '';
  TOUR.forEach((_, j) => { const d = document.createElement('i'); if (j <= i) d.className = 'on'; dots.appendChild(d); });
  document.getElementById('tour-title').textContent = s.title;
  document.getElementById('tour-text').textContent = s.text;
  document.getElementById('tour-tip').textContent = s.tip || '';
  document.getElementById('tour-back').disabled = i === 0;
  document.getElementById('tour-next').textContent = i === TOUR.length - 1 ? 'Finish' : 'Next';
  if (window.sheetTo) sheetTo(s.sheet);
  const el = s.sel && document.querySelector(s.sel);
  if (el && el.closest('aside') && !el.closest('.topbar')) el.scrollIntoView({ block: 'center' });
  if (el && el.closest('.topbar')) document.getElementById('panel').scrollTop = 0;
  document.getElementById('tour-spot').hidden = false; document.getElementById('tour-dim').hidden = false; card.hidden = false;
  placeTour(); setTimeout(placeTour, 280);                  // again after the phone sheet has moved
  document.getElementById('tour-next').focus();
}
function startTour() {
  TOUR_FROM = document.activeElement;
  document.getElementById('tabbtn-map').click();            // the tour points at the Map tab's controls
  if (document.body.classList.contains('collapsed')) document.getElementById('panel-toggle').click();
  tourStep(0);
}
function endTour() {
  TOUR_I = -1; document.getElementById('tour-spot').hidden = true; document.getElementById('tour-dim').hidden = true; document.getElementById('tour-card').hidden = true;
  if (window.sheetTo) sheetTo('half');
  (TOUR_FROM && document.contains(TOUR_FROM) && TOUR_FROM !== document.body ? TOUR_FROM : document.getElementById('guide-link')).focus();
}
document.getElementById('tour-next').onclick = () => TOUR_I < TOUR.length - 1 ? tourStep(TOUR_I + 1) : endTour();
document.getElementById('tour-back').onclick = () => TOUR_I > 0 && tourStep(TOUR_I - 1);
document.getElementById('tour-skip').onclick = endTour;
document.getElementById('tour-card').addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); endTour(); } });
window.addEventListener('resize', placeTour);
