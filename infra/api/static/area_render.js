// Area analysis results renderer, shared by the dashboard (Area results tab) and the printable report (/report).
// Input: the JSON from /api/area (see Documents/AREA_ANALYSIS.md for every definition). Needs Chart.js.
// Messages a reader can act on, for any failed request (used by the dashboard and the report)
window.friendlyError = function (status, detail) {
  if (!status) return 'Could not reach the server. Check your connection and try again.';
  if (status === 429) return 'Too many requests at once. Wait a minute and try again.';
  if (status === 413) return 'The shape is too large to send. Draw a simpler one.';
  if (status >= 500) return `The server had a problem (error ${status}). Try again in a moment.`;
  return detail ? String(detail) : `The request was not accepted (error ${status}).`;
};
window.fetchJSON = async function (url, opts) {     // fetch + JSON with friendly errors
  let r; try { r = await fetch(url, opts); } catch (e) { throw new Error(friendlyError(0)); }
  let j = null; try { j = await r.json(); } catch (e) { /* not JSON (e.g. a proxy error page) */ }
  if (!r.ok) throw new Error(friendlyError(r.status, j && typeof j.detail === 'string' ? j.detail : null));
  return j;
};
// Chart theme shared by the dashboard and the report: the page font, muted labels, light gridlines
if (window.Chart) {
  const d = Chart.defaults;
  d.font.family = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif'; d.font.size = 12; d.color = '#56636b';
  d.borderColor = '#d5dde2'; d.scale.grid.color = '#eef1f3'; d.scale.border.color = '#d5dde2'; d.scale.ticks.color = '#56636b';
  d.plugins.legend.labels.boxWidth = 12; d.plugins.legend.labels.boxHeight = 12;
  Object.assign(d.plugins.tooltip, { backgroundColor: '#1d2a33', padding: 8, cornerRadius: 4, titleFont: { weight: '600' }, boxPadding: 4 });
  d.elements.line.borderWidth = 2; d.elements.point.radius = 2.5; d.elements.bar.borderRadius = 2;
}
(function () {
  const MN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const C = { whale: '#0b5d8c', whale2: '#90caf9', risk: '#d84315', risk2: '#ef9a9a', sw: '#6a1b9a', sma: '#1565c0', ch: '#c62828',
              wind: '#2e7d32', grey: '#9e9e9e', vessel: '#6d4c41', gear: '#ef6c00', surv: '#37474f', inat: '#00897b', hw: '#7e57c2', ac: '#bdbdbd' };
  const charts = [];

  // ---------- formatting
  function sig(x, n = 3) {
    if (x === null || x === undefined || Number.isNaN(x)) return '–';
    if (x === 0) return '0';
    const a = Math.abs(x);
    if (a >= 1000) return Math.round(x).toLocaleString();
    return (+x.toPrecision(n)).toLocaleString(undefined, { maximumFractionDigits: 6 });
  }
  const pct = (x, d = 1) => (x === null || x === undefined) ? '–' : x.toFixed(d) + '%';
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const link = (u, t) => /^https?:\/\//.test(String(u)) ? `<a href="${esc(u)}" rel="noopener">${esc(t)}</a>` : esc(t);   // only http(s) links
  const el = (tag, html, cls) => { const e = document.createElement(tag); if (html !== undefined) e.innerHTML = html; if (cls) e.className = cls; return e; };

  function chart(parent, title, note, cfg, height = 190) {
    const box = el('div', '', 'ar-chart');
    box.appendChild(el('h4', esc(title)));
    if (note) box.appendChild(el('p', note, 'ar-note'));
    const wrap = el('div'); wrap.style.position = 'relative'; wrap.style.height = height + 'px';
    const cv = document.createElement('canvas'); wrap.appendChild(cv); box.appendChild(wrap); parent.appendChild(box);
    cfg.options = Object.assign({ responsive: true, maintainAspectRatio: false, animation: false,
      interaction: { mode: 'index', intersect: false }, plugins: { legend: { labels: { boxWidth: 10, font: { size: 12 } } } } }, cfg.options || {});
    charts.push(new Chart(cv, cfg));
  }
  // Tables: number columns right-aligned; in a column of plain numbers, one precision for every row
  // (the decimals its largest value needs at 3 significant figures, 0–3), and '< 0.1'-style for nonzero values that would round to 0
  function table(parent, head, rows, cls = 'ar-table') {
    const t = el('table', '', cls);
    const txt = h => String(h).replace(/<[^>]*>/g, '').trim();
    const NUM = /^[-−]?[\d,]*\.?\d+%?$/, PLAIN = /^[-−]?[\d,]*\.?\d+$/, kv = cls.includes('ar-kv');
    const numCol = head.map((_, j) => j > 0 && !kv && rows.length > 0 && rows.every(r => txt(r[j]) === '–' || NUM.test(txt(r[j]))) && rows.some(r => txt(r[j]) !== '–'));
    numCol.forEach((isNum, j) => {
      if (!isNum || !rows.every(r => txt(r[j]) === '–' || PLAIN.test(txt(r[j])))) return;
      const xs = rows.map(r => txt(r[j])).filter(v => v !== '–').map(v => +v.replace(/,/g, '').replace('−', '-'));
      const mx = Math.max(...xs.map(Math.abs)); if (!mx) return;
      const d = Math.min(3, Math.max(0, 2 - Math.floor(Math.log10(mx))));
      rows.forEach(r => { const v = txt(r[j]); if (v === '–') return; const x = +v.replace(/,/g, '').replace('−', '-');
        r[j] = x !== 0 && Math.abs(x) < 0.5 * 10 ** -d ? '< ' + (10 ** -d).toFixed(d) : x.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }); });
    });
    t.appendChild(el('thead', '<tr>' + head.map((h, j) => `<th${numCol[j] ? ' class="num"' : ''}>${esc(h)}</th>`).join('') + '</tr>'));
    const tb = el('tbody'); rows.forEach(r => tb.appendChild(el('tr', r.map((c, j) => `<td${numCol[j] ? ' class="num"' : ''}>${c}</td>`).join('')))); t.appendChild(tb);
    parent.appendChild(t); return t;
  }

  function section(parent, title, intro) {
    const s = el('div', '', 'ar-section'); s.appendChild(el('h3', esc(title)));
    if (intro) s.appendChild(el('p', intro, 'ar-note')); parent.appendChild(s); return s;
  }

  // ---------- main
  function renderArea(root, res, opts = {}) {
    charts.splice(0).forEach(c => c.destroy());
    root.innerHTML = '';
    const a = res.area, w = res.whales, r = res.risk, v = res.vessels, cu = res.cumulative;
    const W = opts.weights || (cu && cu.weights_default) || { vessel: 1, gear: 1, wind: 0.3 };

    // header
    const h = el('div', '', 'ar-head');
    h.appendChild(el('h2', esc(a.name)));
    h.appendChild(el('p', `${sig(a.area_km2)} km² · ${sig(a.ocean_km2)} km² of ocean on the 5 km grid (${a.n_cells.toLocaleString()} cell${a.n_cells === 1 ? '' : 's'}) · data ${esc(a.vintage)}`, 'ar-note'));
    root.appendChild(h);

    // summary
    const s = section(root, 'Summary');
    const ul = el('ul', '', 'ar-summary'); res.summary.forEach(t => ul.appendChild(el('li', esc(t)))); s.appendChild(ul);
    if (res.rank) s.appendChild(el('p', `Rank <b>${res.rank.rank}</b> of ${res.rank.of} ready-made areas by ${esc(res.rank.basis)}.`, 'ar-note'));

    if (!a.on_grid) {
      s.appendChild(el('p', 'Grid-based results (whales, risk, vessels, cumulative index, temperature) are not available for this area.', 'ar-note'));
    } else {
      // key numbers
      const pk = w.peak_months[0], pm = pk ? w.monthly[+pk - 1] : null;
      const rp = r.peak_months[0], rm = rp ? r.monthly[+rp - 1] : null;
      const ov = g => res.overlap.filter(o => o.group === g).reduce((t, o) => t + (o.pct_of_area || 0), 0);
      const kv = [
        ['Peak month, expected whales', pm ? `${MN[+pk - 1]}: ${sig(pm.expected)} (rough range ${sig(pm.range_correlated[0])}–${sig(pm.range_correlated[1])})` : '–'],
        ['Average month, expected whales (mean of 12 months)', sig(w.annual_mean)],
        ['Peak month, share of modeled whales', pm ? pct(pm.share_of_model_pct) : '–'],
        ['Peak month, relative strike risk', rm ? `${MN[+rp - 1]}: ${sig(rm.risk_annual_traffic)} (index)` : '–'],
        ['Share of risk inside active SMAs (peak-risk month)', rm ? pct(rm.pct_in_active_sma, 0) : '–'],
        ['Area in critical habitat / SMAs / wind leases', `${pct(ov('Critical habitat'))} / ${pct(ov('U.S. Seasonal Management Area'))} / ${pct(ov('Wind lease areas'))}`],
        ['Vessel transits per year, 2025 AIS (average 100 m cell)', `${sig(v.ais_mean_transits)} (U.S. AIS covers ${pct(v.ais_coverage_pct, 0)} of the area)`],
        ['Fixed-gear data coverage', pct(res.gear.coverage_pct, 0)],
      ];
      table(s, ['Key numbers', 'Value'], kv.map(([k, x]) => [esc(k), x]), 'ar-table ar-kv');

      // outside the whale model (a.in_model false): whales, relative risk and the cumulative index are unknown there, not zero
      const inM = a.in_model !== false;
      if (!inM) section(root, 'Whales and relative risk', 'This area lies outside the Duke whale density model, so expected whales, relative strike risk and the cumulative index are not estimated here (unknown, not zero). Ocean temperature, habitat suitability (SDM), vessel traffic and sighting records are shown below.');
      if (inM) {
      // whales
      const sw = section(root, 'Whales (Duke model v12.2)', 'Expected numbers are model values, not counts. The shaded band is the rough range (per-cell 5th–95th percentiles summed: too wide); the dashed lines the independent-cells range (too narrow).');
      chart(sw, 'Expected whales by month', null, { type: 'line', data: { labels: MN, datasets: [
        { label: 'Expected (2010–2019)', data: w.monthly.map(x => x.expected), borderColor: C.whale, backgroundColor: C.whale, borderWidth: 2 },
        { label: 'Rough range, high', data: w.monthly.map(x => x.range_correlated && x.range_correlated[1]), borderColor: 'transparent', backgroundColor: 'rgba(11,93,140,.12)', pointRadius: 0, fill: '+1' },
        { label: 'Rough range, low', data: w.monthly.map(x => x.range_correlated && x.range_correlated[0]), borderColor: 'transparent', pointRadius: 0, fill: false },
        { label: 'Independent-cells range', data: w.monthly.map(x => x.range_independent && x.range_independent[1]), borderColor: C.whale, borderDash: [3, 3], borderWidth: 1, pointRadius: 0 },
        { label: '(low)', data: w.monthly.map(x => x.range_independent && x.range_independent[0]), borderColor: C.whale, borderDash: [3, 3], borderWidth: 1, pointRadius: 0 },
        { label: 'Expected (2003–2009)', data: w.monthly.map(x => x.expected_2003_2009), borderColor: C.whale2, backgroundColor: C.whale2, borderDash: [6, 3] } ] },
        options: { plugins: { legend: { labels: { boxWidth: 10, font: { size: 12 }, filter: i => !['Rough range, low', '(low)'].includes(i.text) } } },
                   scales: { y: { min: 0, title: { display: true, text: 'whales' } } } } });
      const ins = w.inside;
      chart(sw, 'Expected whales inside management areas', 'The part of this area inside each layer (areas can overlap each other).', { type: 'line', data: { labels: MN, datasets: [
        { label: 'Whole area', data: w.monthly.map(x => x.expected), borderColor: C.grey, backgroundColor: C.grey, borderDash: [4, 3] },
        { label: 'In critical habitat', data: ins.critical_habitat.map(x => x.expected), borderColor: C.ch, backgroundColor: C.ch },
        { label: 'In an SMA (any season)', data: ins.sma_any_season.map(x => x.expected), borderColor: C.sma, backgroundColor: C.sma },
        { label: 'In wind lease areas', data: ins.wind_leases.map(x => x.expected), borderColor: C.wind, backgroundColor: C.wind } ] },
        options: { scales: { y: { min: 0, title: { display: true, text: 'whales' } } } } });
      table(sw, ['Month', 'Expected', 'Rough range', 'Share of all modeled whales', 'Area with model values', 'Mean model CV (uncertainty)'],
        w.monthly.map((x, i) => [MN[i], sig(x.expected), x.range_correlated ? `${sig(x.range_correlated[0])}–${sig(x.range_correlated[1])}` : '–',
                                 pct(x.share_of_model_pct), pct(x.model_coverage_pct, 0), sig(x.cv_mean)]));

      // risk
      const sr = section(root, 'Relative vessel-strike risk', 'Expected whales × vessel transits (2025 AIS). An index for comparing places and months: not a probability of a strike or a death.');
      chart(sr, 'Relative risk by month', null, { type: 'line', data: { labels: MN, datasets: [
        { label: 'Annual traffic', data: r.monthly.map(x => x.risk_annual_traffic), borderColor: C.risk, backgroundColor: C.risk },
        { label: 'Monthly traffic', data: r.monthly.map(x => x.risk_monthly_traffic), borderColor: C.risk2, backgroundColor: C.risk2, borderDash: [5, 3] },
        { label: 'Speed-weighted', data: r.monthly.map(x => x.risk_speed_weighted), borderColor: C.sw, backgroundColor: C.sw } ] },
        options: { scales: { y: { min: 0, title: { display: true, text: 'index' } } } } });
      chart(sr, 'Share of the area’s risk inside active SMAs', 'SMA active days pro-rated within each month (2025 calendar).', { type: 'bar', data: { labels: MN, datasets: [
        { label: 'Risk', data: r.monthly.map(x => x.pct_in_active_sma), backgroundColor: '#90caf9' },
        { label: 'Speed-weighted risk', data: r.monthly.map(x => x.pct_speed_weighted_in_active_sma), backgroundColor: C.sma } ] },
        options: { scales: { y: { min: 0, max: 100, title: { display: true, text: '%' } } } } }, 170);

      }

      // vessels
      const act = v.active_sma || {};
      const sv = section(root, 'Vessel traffic and speed (2025 AIS)', 'U.S. AIS track segments (speed = segment length / duration). The 10-knot rule applies to vessels 65 ft or longer inside active SMAs, so the dashed line (months the SMA is active all month) is the one to read for the rule' +
        (act.pct_ge65ft_over_10kn != null ? `: ${pct(act.pct_ge65ft_over_10kn)} of ${sig(act.segments_ge65ft)} segments above 10.5 kn.` : '.'));
      chart(sv, 'Large vessels (≥ 65 ft): track segments and share above 10.5 kn', null, { type: 'bar', data: { labels: MN, datasets: [
        { label: 'Segments ≥ 65 ft', data: v.monthly.map(x => x.segments_ge65ft), backgroundColor: '#bcaaa4', yAxisID: 'y' },
        { type: 'line', label: '% of ≥ 65 ft segments above 10.5 kn (whole area)', data: v.monthly.map(x => x.pct_ge65ft_over_10kn), borderColor: C.risk, backgroundColor: C.risk, yAxisID: 'y1' },
        { type: 'line', label: '% of ≥ 65 ft segments above 10.5 kn inside SMAs (months fully active)', data: v.monthly.map(x => x.pct_ge65ft_over_10kn_in_active_sma), borderColor: C.sma, backgroundColor: C.sma, borderDash: [4, 2], pointRadius: 4, pointStyle: 'rectRot', yAxisID: 'y1', spanGaps: false } ] },
        options: { scales: { y: { min: 0, title: { display: true, text: 'segments' } }, y1: { min: 0, max: 100, position: 'right', grid: { drawOnChartArea: false }, title: { display: true, text: '%' } } } } });
      if (v.monthly.some(x => x.dfo_coverage_pct > 0))
        table(sv, ['Month', 'DFO / Transport Canada 2025: vessels per day (average 1 km cell; a different metric from U.S. transits)', 'Covers'], v.monthly.map((x, i) => [MN[i], sig(x.dfo_vessels_per_day_mean), pct(x.dfo_coverage_pct, 0)]));

      // cumulative
      const sc = section(root, 'Cumulative index', `Expected whales × weighted stressors (0–1, fixed range-wide references). Weights: vessels ${W.vessel}, fixed gear ${W.gear}, wind ${W.wind} (stated assumptions).` +
        (res.gear.coverage_pct >= 99.5 ? '' : res.gear.coverage_pct > 0 ? ` Fixed-gear data cover ${pct(res.gear.coverage_pct, 0)} of the area (U.S. waters, Maine to North Carolina); gear is left out elsewhere.` : ' There are no fixed-gear data here (Canadian or southeastern U.S. waters), so gear is left out; that does not mean there is no gear.'));
      if (inM) chart(sc, 'Cumulative index by month, by stressor', null, { type: 'bar', data: { labels: MN, datasets: [
        { label: 'Vessel traffic', data: cu.monthly.map(x => (x.S_vessel || 0) * W.vessel), backgroundColor: C.vessel },
        { label: 'Fixed gear', data: cu.monthly.map(x => (x.S_gear || 0) * W.gear), backgroundColor: C.gear },
        { label: 'Wind leases', data: cu.monthly.map(x => (x.S_wind || 0) * W.wind), backgroundColor: C.wind } ] },
        options: { scales: { x: { stacked: true }, y: { stacked: true, min: 0, title: { display: true, text: 'index' } } } } });
      const lb = res.gear.landings_lbs_per_year;
      if (res.gear.coverage_pct > 0)
        table(sc, ['Fixed-gear landings (2020–24 annual average, estimated for the covered part)', 'lbs/yr'],
          [['Lobster pots', sig(lb.lob)], ['Other pots', sig(lb.pot)], ['Sink gillnets', sig(lb.gill)]]);
    }

    // overlap
    const so = section(root, 'Overlap with management and ocean-use areas', 'Share of the whole area (land included).');
    if (res.overlap.length) table(so, ['Layer', 'Name', 'km²', '% of area', 'Detail'],
      res.overlap.map(o => [esc(o.group), esc(o.name) + (o.note ? `<br><span class="ar-note">${esc(o.note)}</span>` : ''), sig(o.km2), pct(o.pct_of_area), esc(o.detail || '')]));
    else so.appendChild(el('p', 'No overlap with the mapped management or ocean-use layers.', 'ar-note'));
    if (res.wind_leases && res.wind_leases.length)
      so.appendChild(el('p', 'Wind leases touched: ' + res.wind_leases.map(x => esc((x.project ? x.project + ' ' : '') + x.lease_number + ' (' + x.company + ')')).join('; '), 'ar-note'));

    // sightings
    const sg = section(root, 'Sighting records', 'Not effort-corrected: more records can mean more searching. iNaturalist locations are generalized by about 28 km; acoustic records are detection-days at a hydrophone.');
    const by = res.sightings.by_year;
    if (by.length) chart(sg, 'Records by year and source', null, { type: 'bar', data: { labels: by.map(x => x.year), datasets: [
        { label: 'Survey and other', data: by.map(x => x.survey_other), backgroundColor: C.surv },
        { label: 'iNaturalist', data: by.map(x => x.inaturalist), backgroundColor: C.inat },
        { label: 'Happywhale', data: by.map(x => x.happywhale), backgroundColor: C.hw },
        { label: 'Acoustic detection-days', data: by.map(x => x.acoustic_days), backgroundColor: C.ac } ] },
        options: { scales: { x: { stacked: true }, y: { stacked: true, min: 0, title: { display: true, text: 'records' } } } } }, 170);
    else sg.appendChild(el('p', 'No sighting records inside this area.', 'ar-note'));

    // environment
    if (a.on_grid && res.environment) {
      const e = res.environment;
      const se = section(root, 'Environment and habitat', 'GLORYS12 reanalysis (a model) and GEBCO 2026; significance shares do not correct for testing many cells.');
      table(se, ['Measure', 'Value'], [
        ['Depth, mean (min to max of 5 km cells)', `${sig(e.depth_m.mean)} m (${sig(e.depth_m.min)} to ${sig(e.depth_m.max)})`],
        ['Distance to the 200 m isobath, mean', `${sig(e.dist_to_200m_isobath_km_mean)} km (negative = seaward)`],
        ['Bottom temperature trend WY2004–2026', `${e.bottom_temp_trend_c_per_decade ?? '–'} °C/decade (significant on ${pct(e.bottom_trend_significant_pct, 0)} of the area)`],
        ['Surface temperature trend WY2004–2026', `${e.surface_temp_trend_c_per_decade ?? '–'} °C/decade (significant on ${pct(e.surface_trend_significant_pct, 0)})`],
        ['Bottom / surface change, 2010–20 vs 2003–10', `${e.bottom_temp_change_eras_c ?? '–'} / ${e.surface_temp_change_eras_c ?? '–'} °C`],
        ['Bottom / surface change, WY2021–26 vs 2011–20', `${e.bottom_temp_recent_change_c ?? '–'} / ${e.surface_temp_recent_change_c ?? '–'} °C`],
        ['SDM v1 suitability (target-group), winter / spring / summer / fall',
         ['winter_djf', 'spring_mam', 'summer_jja', 'fall_son'].map(k => sig(res.sdm[k], 2)).join(' / ') + ' <span class="ar-note">(learning exercise, 0–1)</span>'],
      ].map(([k, x]) => [esc(k), x]), 'ar-table ar-kv');
      const ts = e.temperature_by_water_year;
      if (ts && ts.rows && ts.rows.length) {
        const deep = (ts.deep_share_pct || 0) > 0 && ts.rows.some(x => x.bottom_deep_c != null);
        const ds = [
          { label: 'Bottom, whole area', data: ts.rows.map(x => x.bottom_c), borderColor: '#1565c0', backgroundColor: '#1565c0', pointRadius: 2 },
          { label: 'Surface, whole area', data: ts.rows.map(x => x.surface_c), borderColor: '#ef6c00', backgroundColor: '#ef6c00', pointRadius: 2 }];
        if (deep) ds.push({ label: `Bottom, water deeper than ${ts.deep_threshold_m} m (${pct(ts.deep_share_pct, 0)} of the area)`,
          data: ts.rows.map(x => x.bottom_deep_c), borderColor: '#0d1b4c', backgroundColor: '#0d1b4c', borderDash: [5, 3], pointRadius: 2 });
        chart(se, 'Ocean temperature by water year (October–September)',
          'GLORYS12 reanalysis (a data-assimilating model), area-weighted means of the 5 km cells. Water year 2026 = Oct 2025–Sep 2026.' +
          (deep ? '' : ' No part of this area is deeper than ' + ts.deep_threshold_m + ' m.'),
          { type: 'line', data: { labels: ts.rows.map(x => 'WY' + String(x.water_year).slice(2)), datasets: ds },
            options: { scales: { y: { title: { display: true, text: '°C' } } } } }, 200);
      }
    }

    // caveats and sources
    const sc2 = section(root, 'Limitations');
    const cl = el('ul', '', 'ar-small'); res.caveats.forEach(t => cl.appendChild(el('li', esc(t)))); sc2.appendChild(cl);
    // sources and licenses (workstream L): from the tracked source list, the same rows as LICENSES.txt in the data ZIP
    const ss = section(root, 'Sources and licenses', 'Derived results: CC BY 4.0, Conklin Geospatial (SDM suitability: CC BY-NC 4.0, trained partly on CC BY-NC records). ' +
      'Each source keeps its own license and requires the credit shown. Non-commercial site; not a regulatory product; not for navigation.');
    if (res.licenses && res.licenses.length) {
      table(ss, ['Source', 'License', 'Required credit'], res.licenses.map(x => [
        `<b>${esc(x.name)}</b><br><span class="ar-note">${esc(x.provider)}</span>`,
        link(x.license_url, x.license_name) + (x.conditions ? `<br><span class="ar-note">${esc(x.conditions)}</span>` : ''),
        esc(x.credit) + (x.terms_url ? `<br><span class="ar-note">Terms: ${link(x.terms_url, x.terms_url)}</span>` : '')]), 'ar-table ar-sources');
    } else {
      const sl = el('ul', '', 'ar-small'); res.sources.forEach(t => sl.appendChild(el('li', esc(t)))); ss.appendChild(sl);
    }
    ss.appendChild(el('p', 'Method and definitions: Documents/AREA_ANALYSIS.md. Area results use the 5 km grid; edge cells count by the fraction inside; land is excluded.', 'ar-note'));
  }

  // ---------- data downloads (workstream R): the COGs behind the result, from res.layers_used (the API's list; nothing guessed)
  // One row per layer: its periods' full COGs and STAC items, units, sources and license. Links are absolute (origin + path),
  // so the printed report shows working addresses (report.html prints a.dl URLs after their text).
  const PL = p => /^\d\d$/.test(p) ? MN[+p - 1] : p.startsWith('wy') ? 'WY' + p.slice(2) : p;
  function renderDownloads(root, res, origin) {
    const L = res.layers_used || [];
    if (!L.length) return;
    const s = section(root, 'Data downloads', 'The rasters behind these results, as Cloud-Optimized GeoTIFFs (COGs): the full files, which GIS software can also open in place over HTTP ' +
      `(QGIS: Add Raster Layer, protocol HTTP(S); GDAL: /vsicurl/), and their entries in the <a href="${esc(origin)}/stac/catalog.json" class="dl">STAC catalog</a>. ` +
      'The data download (zip) holds the same rasters clipped to this area and DATA_LINKS.txt with every address. Multi-band files: read the band named.');
    s.classList.add('ar-dl');
    const a = (href, txt, cls) => `<a href="${esc(origin + href)}" class="${cls}" rel="noopener">${esc(txt)}</a>`;
    table(s, ['Layer', 'Units', 'Source and license', 'COG (full file)', 'STAC item'], L.map(g => [
      `<b>${esc(g.title)}</b>` + (g.band ? `<br><span class="ar-note">band ${esc(g.band)}</span>` : '') + (g.use !== 'analysis' ? `<br><span class="ar-note">${esc(g.use)}</span>` : ''),
      esc(g.units),
      (g.sources.map(x => esc(x.name)).join('; ') || 'Conklin Geospatial') + `<br><span class="ar-note">${link(g.license.url, g.license.name)}</span>`,
      g.files.map(f => a(f.href, PL(f.period), 'dl')).join(' '),
      g.files.map(f => a(f.stac, PL(f.period), 'stac')).join(' ')]), 'ar-table ar-downloads');
  }

  // credits for map sources from /api/sources: kind 'var' (grid variable), 'cog' (path under the vintage folder) or 'tile' (view);
  // the same var:/cog:/tile: glob patterns as infra/api/credits.py (fnmatch: * matches any text, ? one character)
  const globRe = g => new RegExp('^' + g.replace(/[.+^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*').replace(/\?/g, '.') + '$');
  function sourcesFor(src, kind, name) {
    return ((src && src.sources) || []).filter(s => s.feeds.some(f => { const i = f.indexOf(':');
      return i > 0 && f.slice(0, i) === kind && globRe(f.slice(i + 1)).test(name); }));
  }
  const attribution = (src, kind, name) => [...new Set(sourcesFor(src, kind, name).map(s => esc(s.short_credit)))].join(' · ');   // once each
  window.AreaRender = { renderArea, renderDownloads, sig, pct, MN, table, sourcesFor, attribution, esc, link };
})();
