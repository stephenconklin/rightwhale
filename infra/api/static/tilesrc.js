// Vector tile sources for the dashboard and the report (cloud-native workstream C, CLOUD_NATIVE_PLAN.md).
// The 21 static layers (land, boundaries, regulatory and science overlays, labels) come from one PMTiles archive served by
// Caddy at /pmtiles/<file>, read with HTTP Range requests; the sightings and the grid cells stay on Martin (/tiles/...).
// /api/health names the archive and its layers (infra/api/pmtiles.json, written by pipeline step s37), so the page never
// hard-codes the file. Each overlay keeps its own MapLibre source, so the map credits still follow the visible layers
// (workstream L); every source that reads the archive asks the protocol below, which fetches each tile once and gives
// each source its own copy. Without an archive in /api/health every layer comes from Martin, as before.
window.StaticTiles = (() => {
  const O = location.origin, archives = {}, cache = new Map(), MAX = 600;   // tiles kept in memory (a few MB)
  let file = null, layers = new Set(), maxz = {};
  function tile(params) {
    const m = /^pmtiles:\/\/(.+)\/(\d+)\/(\d+)\/(\d+)$/.exec(params.url);
    if (!m) return Promise.reject(new Error('not a PMTiles tile URL: ' + params.url));
    let p = cache.get(params.url);
    if (p) { cache.delete(params.url); cache.set(params.url, p); }          // most recently used last
    else {
      const pm = archives[m[1]] || (archives[m[1]] = new pmtiles.PMTiles(m[1]));
      p = pm.getZxy(+m[2], +m[3], +m[4]).then(r => (r && r.data) || new ArrayBuffer(0));   // no tile = no features here
      p.catch(() => cache.delete(params.url));                               // a failed fetch is tried again next time
      cache.set(params.url, p);
      if (cache.size > MAX) cache.delete(cache.keys().next().value);
    }
    // a copy for each caller: MapLibre hands the buffer to its worker, which detaches it
    return p.then(d => ({ data: d.slice(0) }));
  }
  return {
    // h: the /api/health answer; returns true when the static layers come from the archive
    init(h) {
      const pm = h && h.pmtiles;
      if (!pm || !pm.file || typeof pmtiles === 'undefined') return false;
      file = O + '/pmtiles/' + encodeURIComponent(pm.file); layers = new Set(pm.layers || []); maxz = pm.maxzoom || {};
      if (!StaticTiles._registered) { maplibregl.addProtocol('pmtiles', tile); StaticTiles._registered = true; }
      return true;
    },
    // tile URL templates for a vector source: the archive for its layers, Martin for everything else
    urls(src) { return file && layers.has(src) ? ['pmtiles://' + file + '/{z}/{x}/{y}'] : [O + '/tiles/' + src + '/{z}/{x}/{y}']; },
    // the archive's highest zoom for a layer (the source's maxzoom, so MapLibre overzooms it), else the given default
    maxzoom(src, dflt) { return file && layers.has(src) && maxz[src] != null ? Math.min(maxz[src], dflt) : dflt; },
    get file() { return file; },
  };
})();

// Raster tiles from TiTiler: /api/health gives a COG version token (a hash of the vintage's COG files, sizes and times).
// Every TiTiler tile URL carries it as v=..., so the URL changes whenever a COG does, and Caddy lets the browser keep
// those tiles for a year (2026-12-08). Without a token the URLs are as before (1-day cache).
window.CogTiles = (() => {
  let v = null;
  return {
    init(h) { v = h && /^[0-9a-f]{12}$/.test(h.cogs_version || '') ? h.cogs_version : null; },
    q() { return v ? '&v=' + v : ''; },       // append to a TiTiler tile URL
  };
})();
