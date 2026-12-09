// report.html page script (moved out of the page so the Content-Security-Policy can forbid inline scripts; code review SEC-10)
const O = location.origin, P = new URLSearchParams(location.search);
const $ = id => document.getElementById(id);
Chart.defaults.devicePixelRatio = 2;                        // crisp charts when printed
function decodeGeom(s) { return { type: 'Polygon', coordinates: JSON.parse(decodeURIComponent(escape(atob(s.replace(/-/g, '+').replace(/_/g, '/'))))) }; }
const body = () => JSON.stringify({ geometry: decodeGeom(P.get('g')), name: P.get('name') || 'Drawn area' });

async function load() {
  if (P.get('area')) return fetchJSON(O + '/api/area?id=' + encodeURIComponent(P.get('area')));
  if (P.get('g')) {
    return fetchJSON(O + '/api/area', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body() });
  }
  throw new Error('no area in the link (use ?area=<id> or open the report from the dashboard)');
}

// the vector tables and the COG the report map draws (also listed in "Sources and licenses", workstream L)
const HILLSHADE = 'covariates/gebco2026_hillshade_1km_range_laea.tif';
const mapTables = res => ['ref_land_ne10m', 'ref_states_provinces_lines_ne10m', 'narw_critical_habitat_us_ca', 'speed_zones_us_sma', 'wind_leases_boem',
  'label_places', ...(res.area.kind === 'port' ? ['shipping_regs_enc'] : res.area.kind === 'tss' ? ['boston_tss_corridors'] : [])];

function drawMap(res, h, src) {
  const A = (kind, name) => AreaRender.attribution(src, kind, name);
  // credits in full (not collapsed), so they print with the map
  const map = new maplibregl.Map({ container: 'map', interactive: false, attributionControl: { compact: false }, preserveDrawingBuffer: true,
    style: { version: 8, glyphs: O + '/static/fonts/{fontstack}/{range}.pbf', sources: {}, layers: [{ id: 'bg', type: 'background', paint: { 'background-color': '#dde8ef' } }] } });
  const tiles = p => StaticTiles.urls(p);            // static layers from the PMTiles archive (tilesrc.js)
  map.on('load', () => {
    // relief: /api/health names the COG TiTiler draws (its Web Mercator display copy, follow-up F); else the hillshade COG the
    // area result lists (workstream R; its download link in the report stays that original)
    const hg = (res.layers_used || []).find(g => g.use === 'report map');
    const hs = h.hillshade || (hg ? hg.files[0].href : `/cogs/${h.vintage}/${HILLSHADE}`);
    map.addSource('hs', { type: 'raster', tileSize: 256, tiles: [O + '/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url=' + encodeURIComponent(hs) + '&rescale=0,255' + CogTiles.q()],
                          attribution: A('cog', HILLSHADE) });
    map.addLayer({ id: 'hs', type: 'raster', source: 'hs', paint: { 'raster-opacity': 0.35 } });
    const vec = (id, src, type, paint, extra = {}) => { map.addSource(id, { type: 'vector', tiles: tiles(src), maxzoom: StaticTiles.maxzoom(src, 12), attribution: A('tile', src) }); map.addLayer(Object.assign({ id, type, source: id, 'source-layer': src, paint }, extra)); };
    vec('land', 'ref_land_ne10m', 'fill', { 'fill-color': '#e8e4da', 'fill-outline-color': '#b9b3a6' });
    vec('stl', 'ref_states_provinces_lines_ne10m', 'line', { 'line-color': '#a39b8c', 'line-width': 0.6, 'line-dasharray': [4, 2] });
    vec('ch', 'narw_critical_habitat_us_ca', 'line', { 'line-color': '#c62828', 'line-width': 1.2, 'line-dasharray': [3, 2] });
    vec('sma', 'speed_zones_us_sma', 'line', { 'line-color': '#1565c0', 'line-width': 1.2 });
    vec('wind', 'wind_leases_boem', 'line', { 'line-color': '#2e7d32', 'line-width': 1 });
    map.addSource('area', { type: 'geojson', data: { type: 'Feature', geometry: res.geometry, properties: {} } });
    // the selection is a halo UNDER the reference boundaries, so a critical habitat or SMA line that coincides with the
    // selected area's edge (picking that SMA or habitat unit) still shows, running down the middle of the cyan band
    map.addLayer({ id: 'af', type: 'fill', source: 'area', paint: { 'fill-color': '#00e5ff', 'fill-opacity': 0.10 } }, 'ch');
    map.addLayer({ id: 'ac', type: 'line', source: 'area', paint: { 'line-color': '#00363f', 'line-width': 7, 'line-opacity': 0.8 } }, 'ch');
    map.addLayer({ id: 'al', type: 'line', source: 'area', paint: { 'line-color': '#00e5ff', 'line-width': 4 } }, 'ch');
    if (res.area.kind === 'port') {                 // corridors: draw the routing measures inside the cell outline
      vec('ship', 'shipping_regs_enc', 'line', { 'line-color': '#6d4c41', 'line-width': 1.1 },
          { filter: ['in', ['get', 'themelayer'], ['literal', ['Traffic Separation Schemes', 'Traffic Separation Schemes/Traffic Lanes',
                     'Precautionary Areas', 'Recommended Routes', 'Shipping Fairways Lanes and Zones']]] });
      document.querySelector('.maplegend').insertAdjacentHTML('beforeend', ' <span style="background:#6d4c41"></span>Traffic lanes, separation zones, precautionary areas');
    } else if (res.area.kind === 'tss') {
      vec('tssc', 'boston_tss_corridors', 'line', { 'line-color': '#00695c', 'line-width': 1.2, 'line-dasharray': [2, 1] });
      document.querySelector('.maplegend').insertAdjacentHTML('beforeend', ' <span style="background:#00695c"></span>Boston TSS corridors (pre-2007 and current)');
    }
    map.addSource('lp', { type: 'vector', tiles: tiles('label_places'), maxzoom: StaticTiles.maxzoom('label_places', 12), attribution: A('tile', 'label_places') });
    map.addLayer({ id: 'lp', type: 'symbol', source: 'lp', 'source-layer': 'label_places', filter: ['!=', ['get', 'map_scale'], 'action'],
      layout: { 'text-field': ['get', 'name'], 'text-font': ['Noto Sans Regular'], 'text-size': 10.5, 'text-max-width': 8 },
      paint: { 'text-color': '#444', 'text-halo-color': 'rgba(255,255,255,.85)', 'text-halo-width': 1.2 } });
    let x0 = 180, y0 = 90, x1 = -180, y1 = -90;
    const walk = c => typeof c[0] === 'number' ? (x0 = Math.min(x0, c[0]), x1 = Math.max(x1, c[0]), y0 = Math.min(y0, c[1]), y1 = Math.max(y1, c[1])) : c.forEach(walk);
    walk(res.geometry.coordinates);
    map.fitBounds([[x0, y0], [x1, y1]], { padding: 40, maxZoom: 9, duration: 0 });
  });
  return new Promise(ok => map.once('idle', ok));
}

(async () => {
  try {
    const [res, h, src] = await Promise.all([load(), fetch(O + '/api/health').then(r => r.json()),
                                             fetch(O + '/api/sources').then(r => r.ok ? r.json() : null).catch(() => null)]);
    StaticTiles.init(h); CogTiles.init(h);                                 // the PMTiles archive /api/health names (workstream C)
    // the sources behind the report map that the area result does not already list (Natural Earth, labels, ...)
    if (src && res.licenses) {
      const have = new Set(res.licenses.map(x => x.source_id));
      for (const s of [...mapTables(res).flatMap(t => AreaRender.sourcesFor(src, 'tile', t)), ...AreaRender.sourcesFor(src, 'cog', HILLSHADE)])
        if (!have.has(s.source_id)) { have.add(s.source_id); res.licenses.push(s); }
    }
    document.title = 'Area report: ' + res.area.name + ' · North Atlantic Right Whale Exposure Explorer';
    $('r-title').textContent = res.area.name;
    $('r-meta').textContent = `${AreaRender.sig(res.area.area_km2)} km² · ${AreaRender.sig(res.area.ocean_km2)} km² of ocean on the 5 km analysis grid · data vintage ${res.area.vintage}`;
    $('r-date').textContent = new Date().toISOString().slice(0, 10);
    $('r-link').textContent = 'Link: ' + location.href;
    AreaRender.renderArea($('results'), res);
    AreaRender.renderDownloads($('results'), res, O);    // the COGs behind the results (workstream R), last: an appendix when printed
    await drawMap(res, h, src);
    $('b-print').disabled = false;
  } catch (e) { $('r-title').textContent = 'Report could not be made'; $('msg').textContent = e.message + ' You can go back to the dashboard and try again.'; }
})();
$('b-print').onclick = () => window.print();
$('b-zip').onclick = async e => {
  e.preventDefault();
  const r = P.get('area') ? await fetch(O + '/api/area/bundle?id=' + encodeURIComponent(P.get('area')))
                          : await fetch(O + '/api/area/bundle', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body() });
  if (!r.ok) return ($('msg').textContent = 'Download failed (' + r.status + ')');
  const a = document.createElement('a'); a.href = URL.createObjectURL(await r.blob());
  a.download = (r.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'right-whale-area.zip'; a.click();
};
$('b-back').href = '/?' + (P.get('area') ? 'area=' + encodeURIComponent(P.get('area')) : P.get('g') ? 'g=' + P.get('g') : '');
