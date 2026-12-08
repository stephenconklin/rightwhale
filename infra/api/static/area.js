// Area analysis on the dashboard: choose a ready-made area, pick one on the map, or draw a rectangle / polygon;
// results open in the "Area results" tab (rendered by area_render.js); report and data-bundle links; shareable URL.
// Uses globals from index.html: map, api, O, mk, ML, charts, HASH0.
(function () {
  const S = { mode: null, pts: [], start: null, res: null, sel: null, last: 0, keepView: false, def: null, cellTok: 0 };   // sel: {id} or {geometry, name}; last: when a mode ended
  // keepView: the page was opened with a map position (#zoom/lat/lon) as well as an area, so the first selection does not move the map
  // def: results for all modeled waters, shown on the Scenario tab when no area is chosen
  // cellTok: newest 'Show cells used' request, so a slow answer for an earlier selection is ignored
  const $ = id => document.getElementById(id);
  const EMPTY = { type: 'FeatureCollection', features: [] };

  // ---------- URL state: ?area=<id>, or &g=<base64url of rounded coordinates> for a drawn shape
  const b64e = s => btoa(unescape(encodeURIComponent(s))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const b64d = s => decodeURIComponent(escape(atob(s.replace(/-/g, '+').replace(/_/g, '/'))));
  function encodeGeom(g) { const r = c => c.map(p => [+p[0].toFixed(4), +p[1].toFixed(4)]); return b64e(JSON.stringify(g.coordinates.map(r))); }
  function decodeGeom(s) { return { type: 'Polygon', coordinates: JSON.parse(b64d(s)) }; }
  function setUrl() {
    const u = new URL(location.href); u.searchParams.delete('area'); u.searchParams.delete('g');
    if (S.sel && S.sel.id) u.searchParams.set('area', S.sel.id);
    if (S.sel && S.sel.geometry) u.searchParams.set('g', encodeGeom(S.sel.geometry));
    history.replaceState(null, '', u);
  }
  function linkParams() {
    if (!S.sel) return '';
    return S.sel.id ? 'area=' + encodeURIComponent(S.sel.id) : 'g=' + encodeGeom(S.sel.geometry);
  }

  // ---------- map layers: selected area + drawing sketch
  function initLayers() {
    // 'Show cells used': the 5 km cells the analysis counts, shaded by the share of each cell inside the area (under the outline)
    // cells and selection sit UNDER the reference overlays (critical habitat is the lowest), above the grid layer: a boundary
    // that coincides with the selected area's edge (picking that SMA or habitat unit) still shows, down the middle of the halo
    const below = map.getLayer('ch') ? 'ch' : undefined;
    map.addSource('acells', { type: 'geojson', data: EMPTY });
    map.addLayer({ id: 'acells-fill', type: 'fill', source: 'acells',
                   paint: { 'fill-color': '#00e5ff', 'fill-opacity': ['interpolate', ['linear'], ['get', 'f'], 0, 0.04, 1, 0.38] } }, below);
    map.addLayer({ id: 'acells-line', type: 'line', source: 'acells', paint: { 'line-color': '#00363f', 'line-width': 0.6, 'line-opacity': 0.7 } }, below);
    map.addSource('asel', { type: 'geojson', data: EMPTY });
    // selection style: bright cyan (as selected features in ArcGIS Pro) on a dark casing, visible on the yellow-orange-red ramps
    map.addLayer({ id: 'asel-fill', type: 'fill', source: 'asel', paint: { 'fill-color': '#00e5ff', 'fill-opacity': 0.08 } }, below);
    map.addLayer({ id: 'asel-case', type: 'line', source: 'asel', paint: { 'line-color': '#00363f', 'line-width': 7, 'line-opacity': 0.8 } }, below);
    map.addLayer({ id: 'asel-line', type: 'line', source: 'asel', paint: { 'line-color': '#00e5ff', 'line-width': 4 } }, below);
    map.addSource('adraw', { type: 'geojson', data: EMPTY });
    map.addLayer({ id: 'adraw-case', type: 'line', source: 'adraw', paint: { 'line-color': '#00363f', 'line-width': 4, 'line-opacity': 0.8 } });
    map.addLayer({ id: 'adraw-line', type: 'line', source: 'adraw', paint: { 'line-color': '#00e5ff', 'line-width': 2, 'line-dasharray': [2, 1] } });
    map.addLayer({ id: 'adraw-pts', type: 'circle', source: 'adraw', filter: ['==', ['geometry-type'], 'Point'],
                   paint: { 'circle-radius': 4, 'circle-color': '#fff', 'circle-stroke-color': '#00838f', 'circle-stroke-width': 2 } });
  }
  const showSel = g => map.getSource('asel').setData(g ? { type: 'Feature', geometry: g, properties: {} } : EMPTY);
  function sketch(coords, closed) {
    const f = [];
    if (coords.length > 1) f.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: closed ? [...coords, coords[0]] : coords } });
    coords.forEach(c => f.push({ type: 'Feature', geometry: { type: 'Point', coordinates: c } }));
    map.getSource('adraw').setData({ type: 'FeatureCollection', features: f });
  }
  function bboxOf(g) {
    let x0 = 180, y0 = 90, x1 = -180, y1 = -90;
    const walk = c => typeof c[0] === 'number' ? (x0 = Math.min(x0, c[0]), x1 = Math.max(x1, c[0]), y0 = Math.min(y0, c[1]), y1 = Math.max(y1, c[1])) : c.forEach(walk);
    walk(g.coordinates); return [[x0, y0], [x1, y1]];
  }

  // ---------- drawing modes
  function setMode(m, msg) {
    if (S.mode && !m) S.last = Date.now();
    S.mode = m; S.pts = []; S.start = null; sketch([]);
    map.getCanvas().style.cursor = m ? 'crosshair' : '';
    if (m) { map.doubleClickZoom.disable(); } else { map.doubleClickZoom.enable(); map.dragPan.enable(); }
    ['a-pick', 'a-rect', 'a-poly'].forEach(b => $(b).classList.toggle('on', $(b).dataset.mode === m));
    status(msg || '');
  }
  window.AREA_MODE = () => S.mode || (Date.now() - S.last < 400);   // other click handlers ignore clicks while a mode is on (and the click that ends it)
  function status(t, err) { $('a-status').textContent = t; $('a-status').className = 'note' + (err ? ' err' : ''); }

  function onDown(e) {
    if (S.mode !== 'rect') return;
    e.preventDefault(); map.dragPan.disable(); S.start = [e.lngLat.lng, e.lngLat.lat];
  }
  function rectCoords(a, b) { return [[a[0], a[1]], [b[0], a[1]], [b[0], b[1]], [a[0], b[1]]]; }
  function onMove(e) {
    const p = [e.lngLat.lng, e.lngLat.lat];
    if (S.mode === 'rect' && S.start) sketch(rectCoords(S.start, p), true);
    if (S.mode === 'poly' && S.pts.length) sketch([...S.pts, p], false);
  }
  function onUp(e) {
    if (S.mode !== 'rect' || !S.start) return;
    const a = S.start, b = [e.lngLat.lng, e.lngLat.lat]; map.dragPan.enable();
    if (Math.abs(a[0] - b[0]) < 0.01 || Math.abs(a[1] - b[1]) < 0.01) { S.start = null; sketch([]); return status('Drag to draw a larger rectangle.', true); }
    const c = rectCoords(a, b); finishShape([...c, c[0]], 'Drawn rectangle');
  }
  function onClick(e) {
    if (S.mode === 'poly') {
      const p = [e.lngLat.lng, e.lngLat.lat];
      if (S.pts.length >= 3) {                           // click near the first point closes the polygon
        const f = map.project(S.pts[0]); if (Math.hypot(f.x - e.point.x, f.y - e.point.y) < 10) return closePoly();
      }
      S.pts.push(p); sketch(S.pts, false);
      status(`${S.pts.length} point${S.pts.length > 1 ? 's' : ''}. Double-click or click the first point to finish; Backspace removes the last point; Esc cancels.`);
    } else if (S.mode === 'pick') pickAt(e.lngLat);
  }
  function closePoly() {
    if (S.pts.length < 3) return status('A polygon needs at least three points.', true);
    finishShape([...S.pts, S.pts[0]], 'Drawn polygon');
  }
  function onDbl(e) { if (S.mode === 'poly') { e.preventDefault(); if (S.pts.length > 3) S.pts.pop(); closePoly(); } }   // the dblclick also added a point
  function onKey(e) {
    if (!S.mode) return;
    if (e.key === 'Escape') setMode(null, 'Canceled.');
    if (e.key === 'Backspace' && S.mode === 'poly' && S.pts.length) { e.preventDefault(); S.pts.pop(); sketch(S.pts, false); }
    if (e.key === 'Enter' && S.mode === 'poly') closePoly();
  }
  function finishShape(ring, name) {
    const g = { type: 'Polygon', coordinates: [ring] };
    setMode(null); select({ geometry: g, name });
  }
  async function pickAt(ll) {
    const hits = await api(`/api/area_at?lon=${ll.lng}&lat=${ll.lat}`);
    if (!hits.length) return status('No ready-made area here. Click inside an SMA, critical habitat unit, wind lease, region or zone, or draw your own.', true);
    if (hits.length === 1) { setMode(null); return select({ id: hits[0].area_id }); }
    status('Several areas here; choose one:');
    const box = $('a-status'); const list = document.createElement('div');
    hits.forEach(h => { const b = document.createElement('button'); b.className = 'abtn'; b.textContent = h.name;
      b.onclick = () => { setMode(null); select({ id: h.area_id }); }; list.appendChild(b); });
    box.appendChild(list);
  }

  // ---------- selection -> results
  async function select(sel, fromUrl = false) {     // fromUrl: opened from a link, so stay on the tab the link asked for
    S.sel = sel; setUrl(); $('a-card').style.display = 'none';
    if (sel.id) $('area-sel').value = sel.id; else $('area-sel').value = '';
    const wait = sel.id ? 'Loading results…' : 'Analyzing the drawn area (a few seconds)…'; status(wait);
    $('area-empty').style.display = 'none'; $('area-results').innerHTML = `<p class="note loading" role="status">${wait}</p>`;
    try {
      let res;
      if (sel.id) res = await api('/api/area?id=' + encodeURIComponent(sel.id));
      else {
        res = await fetchJSON(O + '/api/area', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ geometry: sel.geometry, name: sel.name }) });
      }
      S.res = res; showSel(res.geometry); showCells();
      if (S.keepView) S.keepView = false; else map.fitBounds(bboxOf(res.geometry), { padding: window.mapPadding ? mapPadding() : 60, maxZoom: 9, duration: 600 });
      $('a-name').textContent = res.area.name;
      $('a-summary').textContent = '';
      const ovOn = id => { const c = $('ov-' + id); if (c && !c.checked) { c.checked = true; c.dispatchEvent(new Event('change', { bubbles: true })); const d = c && c.closest('details'); if (d) d.open = true; } };
      if (res.area.kind === 'port') {               // show the lanes inside the stepped analysis outline
        ovOn('ship');
        $('a-summary').textContent = 'Cyan outline: the analysis area (whole 5 km cells the lanes cross); brown lines: the lanes.';
      } else if (res.area.kind === 'tss') ovOn('tss');
      $('a-report').href = '/report?' + linkParams();
      $('a-card').style.display = ''; status('');
      AreaRender.renderArea($('area-results'), res, { weights: weights() });
      $('area-empty').style.display = 'none';
      const tab = t => document.querySelector(`nav button[data-tab="${t}"]`);
      if (tab('scenario').classList.contains('on')) drawScenarioArea();   // Scenario stays put and redraws for the new area
      else if (!fromUrl && !tab('area').classList.contains('on')) tab('area').click();   // otherwise show the results
    } catch (err) { status('Could not analyze the area. ' + err.message, true); $('area-results').innerHTML = ''; $('area-empty').style.display = ''; }
  }
  function clear() {
    S.sel = S.res = null; setUrl(); showSel(null); showCells(); setMode(null); $('a-card').style.display = 'none'; $('area-sel').value = '';
    $('area-results').innerHTML = ''; $('area-empty').style.display = '';
  }
  async function showCells() {        // 'Show cells used': fetched only while the box is ticked
    const tok = ++S.cellTok, note = $('a-cellnote'), src = map.getSource('acells');
    if (!$('a-cells').checked || !S.sel) { src.setData(EMPTY); note.textContent = ''; return; }
    note.textContent = 'loading…';
    try {
      const r = S.sel.id ? await fetch(O + '/api/area_cells?id=' + encodeURIComponent(S.sel.id))
                         : await fetch(O + '/api/area_cells', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ geometry: S.sel.geometry }) });
      const fc = await r.json();
      if (tok !== S.cellTok) return;                     // the selection changed while this was loading
      if (!r.ok) throw new Error(fc.detail || ('error ' + r.status));
      const shown = fc.features || [];
      src.setData({ type: 'FeatureCollection', features: shown });
      if (fc.all_model_cells) note.textContent = 'every cell of the model domain is counted (too many to draw).';
      else if (fc.too_many) note.textContent = `${fc.n_cells.toLocaleString()} cells: too many to draw; zoom to a smaller area.`;
      else if (!fc.n_cells) note.textContent = 'no model cells inside this area.';
      else {
        const whole = shown.filter(x => x.properties.f >= 0.98).length, part = shown.length - whole;
        note.textContent = `${Math.round(fc.cells_sum * 25).toLocaleString()} km² of ocean counted: ${whole.toLocaleString()} whole cells` +
          (part ? `, ${part.toLocaleString()} partly inside (paler = smaller share, counted by that share)` : '') + '.';
      }
    } catch (err) { if (tok === S.cellTok) { src.setData(EMPTY); note.textContent = 'could not load the cells: ' + err.message; } }
  }
  async function download() {
    if (!S.sel) return;
    status('Preparing the data bundle…');
    const r = S.sel.id ? await fetch(O + '/api/area/bundle?id=' + encodeURIComponent(S.sel.id))
                       : await fetch(O + '/api/area/bundle', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ geometry: S.sel.geometry, name: S.sel.name }) });
    if (!r.ok) return status('Download failed (' + r.status + ').', true);
    const blob = await r.blob(), a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = (r.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'right-whale-area.zip';
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); status('');
  }

  // ---------- Scenario tab: cumulative index of the selected area with the user's weights
  const weights = () => ({ vessel: +$('wv').value, gear: +$('wg').value, wind: +$('ww').value });
  const DEFAULT_AREA = 'all:model-domain';
  async function drawScenarioArea() {
    const w = weights(); ['wv', 'wg', 'ww'].forEach(k => $(k + '-v').textContent = $(k).value);
    let res = S.res, note = '';
    if (!res) {                                       // no area chosen: show all modeled waters
      if (!S.def) {
        $('cum-note').textContent = 'Loading all modeled waters…';
        try { S.def = await (await fetch(O + '/api/area?id=' + encodeURIComponent(DEFAULT_AREA))).json(); }
        catch (e) { $('cum-note').textContent = 'Could not load the default area: ' + e.message; return; }
        if (S.res) return drawScenarioArea();         // an area was chosen while loading
      }
      res = S.def; note = ' No area is chosen, so this shows all modeled waters (the whole 5 km grid); choose or draw an area above to see its index.';
    }
    if (!res.cumulative) {
      if (charts['c-cum']) { charts['c-cum'].destroy(); delete charts['c-cum']; }
      $('cum-note').textContent = res.area.in_model === false && res.area.on_grid
        ? `${res.area.name} lies outside the whale density model, so there is no cumulative index (it is expected whales × stressors). Choose or draw an area inside the model.`
        : `${res.area.name} has no cells on the 5 km analysis grid, so there is no cumulative index. Choose or draw an area on the grid.`; return;
    }
    const cm = res.cumulative.monthly, idx = (x, k) => (x.S_vessel || 0) * k.vessel + (x.S_gear || 0) * k.gear + (x.S_wind || 0) * k.wind;
    const d0 = res.cumulative.weights_default;
    mk('c-cum', { type: 'bar', data: { labels: ML, datasets: [
      { label: `Default weights (${d0.vessel}, ${d0.gear}, ${d0.wind})`, data: cm.map(x => idx(x, d0)), backgroundColor: '#cfd8dc' },
      { label: 'Your weights', data: cm.map(x => idx(x, w)), backgroundColor: '#00897b' } ] },
      options: { scales: { y: { title: { display: true, text: 'cumulative index' } } } } });
    const t0 = cm.reduce((a, x) => a + idx(x, d0), 0), t1 = cm.reduce((a, x) => a + idx(x, w), 0);
    const pk = cm.reduce((b, x, i) => idx(x, w) > idx(cm[b], w) ? i : b, 0);
    $('cum-note').textContent = `${res.area.name}: annual total ${t1.toFixed(1)} (${t0 ? ((t1 / t0 - 1) * 100).toFixed(0) : 0}% vs default); peak month ${AreaRender.MN[pk]}.` +
      (res.gear.coverage_pct >= 99.5 ? '' : res.gear.coverage_pct > 0 ? ` Fixed-gear data cover ${res.gear.coverage_pct.toFixed(0)}% of the area; the gear weight applies to that part only.`
        : ' There are no fixed-gear data for this area (Canadian or southeastern U.S. waters), so the gear weight has no effect.') + note;
    if (S.res && $('area-results').childElementCount) AreaRender.renderArea($('area-results'), S.res, { weights: w });
  }

  // ---------- start
  async function init() {
    initLayers();
    const areas = await api('/api/areas'); const sel = $('area-sel'); let grp = null, og;
    areas.forEach(a => {
      if (a.grp !== grp) { grp = a.grp; og = document.createElement('optgroup'); og.label = grp; sel.appendChild(og); }
      const o = document.createElement('option'); o.value = a.area_id; o.textContent = a.name + (a.on_grid === false ? ' (outside the grid)' : ''); og.appendChild(o);
    });
    sel.onchange = () => sel.value ? select({ id: sel.value }) : clear();
    $('a-pick').onclick = () => setMode(S.mode === 'pick' ? null : 'pick', 'Click a ready-made area on the map (SMA, critical habitat, wind lease, region or zone).');
    $('a-rect').onclick = () => setMode(S.mode === 'rect' ? null : 'rect', 'Press and drag on the map to draw a rectangle. Esc cancels.');
    $('a-poly').onclick = () => setMode(S.mode === 'poly' ? null : 'poly', 'Click to add points; double-click or click the first point to finish.');
    $('a-clear').onclick = clear;
    $('a-cells').onchange = showCells;
    $('a-open').onclick = () => document.querySelector('nav button[data-tab="area"]').click();
    $('a-zip').onclick = e => { e.preventDefault(); download(); };
    map.on('mousedown', onDown); map.on('mousemove', onMove); map.on('mouseup', onUp); map.on('click', onClick); map.on('dblclick', onDbl);
    document.addEventListener('keydown', onKey);
    ['wv', 'wg', 'ww'].forEach(k => $(k).addEventListener('input', drawScenarioArea));
    document.querySelector('nav button[data-tab="scenario"]').addEventListener('click', () => setTimeout(drawScenarioArea, 0));
    const p = new URLSearchParams(location.search);
    S.keepView = /^#[\d.]+\/[-\d.]+\/[-\d.]+/.test(HASH0) && (p.has('area') || p.has('g'));
    if (p.get('area')) select({ id: p.get('area') }, true);
    else if (p.get('g')) { try { select({ geometry: decodeGeom(p.get('g')), name: 'Drawn area' }, true); } catch (e) { status('The shape in the link could not be read.', true); } }
    else if (document.querySelector('nav button[data-tab="scenario"]').classList.contains('on')) drawScenarioArea();   // opened with ?tab=scenario
  }
  window.AreaUI = { init, drawScenarioArea, select };
})();
