"""Where a grid layer's COG and its STAC item are (cloud-native plan, workstreams A and R; Documents/CLOUD_NATIVE_PLAN.md).

One mapping, shared so that nothing is guessed twice:
  * the API (app.py: /api/layer_cog for the map and its download link; the area result's layers_used; the clipped COGs in
    the data ZIP)
  * the area engine (area_analysis.layers_used)
  * pipeline step s36 (the STAC catalog), which checks that every item it writes sits where stac_href() says

COGs live in Data/cogs/<vintage>/<rel> (step s31), are served at /cogs/<vintage>/<rel> (Caddy) and are mounted read-only at
/cogs in the TiTiler and API containers, so '/cogs/<vintage>/<rel>' is both the public URL path and the container path.
STAC items are at /stac/<vintage>/<collection>/<stem>/<stem>.json (step s36).

Display copies (cloud-native follow-up F, step s31b): every COG the map draws as raster tiles (each grid layer's COG and the
hillshade) also has a copy in Web Mercator on the map's tile grid at Data/cogs/_display/<vintage>/<rel>, served to TiTiler as
/cogs/_display/<vintage>/<rel>, so TiTiler no longer reprojects every tile. They are for the map only: downloads, STAC, the
area ZIP and catalog.files keep the originals. The folder sits beside the vintage folders, so nothing that walks
Data/cogs/<vintage>/ picks the copies up."""
import posixpath

HILLSHADE = 'covariates/gebco2026_hillshade_1km_range_laea.tif'   # the relief under the dashboard and the report map
DISPLAY = '_display'          # Data/cogs/_display/<vintage>/: the map's Web Mercator display copies (step s31b)


def cog_rel(variable, period, source_path):
    """(path under the vintage folder, band name or None) of a grid layer's COG, or None when the layer has no COG.
    Duke model layers come from the raw model files and are written by s31 as duke/<variable>_month<MM>.tif. Every other
    layer comes from Data/processed/<rel>; a multi-band file holds one grid layer per band, and the variable then ends with
    '__<band description>' (e.g. ais_speed__ais_speed__seg_ge65ft -> band 'seg_ge65ft' of ais_speed/ais_speed_2025_MM.tif)."""
    if variable.startswith('duke_'):
        return f'duke/{variable}_month{period}.tif', None
    if not (source_path or '').startswith('Data/processed/'):
        return None
    rel = source_path[len('Data/processed/'):]
    rest = variable.split('__', 1)[-1]
    return rel, (rest.split('__')[-1] if '__' in rest else None)


# STAC collection of a COG, by its folder (s36 checks its RULES give the same collection for every item)
_COLL = {'duke': 'whales', 'change': 'whales', 'risk': 'risk', 'risk_monthly_traffic': 'risk', 'risk_speed': 'risk',
         'speedzones': 'risk', 'ais_speed': 'traffic', 'dfo_ais': 'traffic', 'cumulative': 'cumulative',
         'temperature': 'temperature', 'sdm': 'sdm', 'covariates': 'covariates', 'images': 'images'}


def stac_collection(rel):
    if rel.startswith('risk_monthly_traffic/traffic_share_'): return 'traffic'   # the traffic shares sit with the risk files
    if '/' in rel: return _COLL.get(rel.split('/', 1)[0])
    if rel.startswith('ais_'): return 'traffic'
    if rel.startswith('chart_'): return 'images'
    return None


def cog_href(vintage, rel):
    """Public URL path of a COG (also its path inside the TiTiler and API containers)."""
    return f'/cogs/{vintage}/{rel}'


def display_href(vintage, rel):
    """Public URL path (and TiTiler/API container path) of a COG's Web Mercator display copy (step s31b). It may not exist:
    the API checks the file and falls back to cog_href()."""
    return f'/cogs/{DISPLAY}/{vintage}/{rel}'


def stac_href(vintage, rel):
    """Public URL path of a COG's STAC item."""
    stem = posixpath.basename(rel)[:-4]
    return f'/stac/{vintage}/{stac_collection(rel)}/{stem}/{stem}.json'
