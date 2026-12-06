# Web dashboard (ROADMAP Phase 3)

A live dashboard served from the PostGIS database and the COGs, as one Docker Compose stack. It runs on the Mac (OrbStack) now and can move unchanged to a Linux server (Jetstream2).

## Start / stop / share
```
cd ~/Documents/ConklinGeospatial/Projects/RightWhale/infra
docker compose --profile dashboard up -d --build     # db + Martin + TiTiler + API + Caddy
open http://localhost:8080                           # the dashboard
docker compose --profile dashboard stop              # stop (data stays in the db volume)
ngrok http 8080                                      # share a temporary public link (needs an ngrok account)
```
Deep links: `/?tab=charts`, `/?tab=scenario`, `/?tab=about`, and `/?layer=<variable>` to open a grid layer (e.g. `/?layer=sdm__sdm_suitability_tg_summer_jja`), and `/?ov=inat,obs` to switch overlays on. The map position is kept in the URL (`#zoom/lat/lon`).

## Architecture
| Service | Image | Role |
|---|---|---|
| db | imresamu/postgis:17-3.5 | PostGIS (DATABASE.md) |
| martin | ghcr.io/maplibre/martin | Vector tiles: tables and views in `reference`, `regulatory`, `science`, `web`, plus the function `grid.cell_tiles` (any grid layer, by query parameters) |
| titiler | ghcr.io/developmentseed/titiler | Raster tiles from `Data/cogs` (hillshade relief; grid layers at zooms below 7, with an interval colormap) |
| api | built from `infra/api` (FastAPI) | JSON endpoints and the web page (`infra/api/static/index.html`; MapLibre GL JS + Chart.js from jsDelivr) |
| web | caddy:2 | Single entry point on 127.0.0.1:8080. Routes: `/tiles/*` → Martin, `/cog/*` → TiTiler, everything else → API |

The grid is drawn as raster tiles below zoom 7, because the 5 km vector cells made tiles of up to 1.4 MB there, and as vector cells from zoom 7. Clicking the map at any zoom shows the cell's values across months (`/api/cell_at`).

## Tabs
- **Map:**
  - 17 grid layers: density (two eras), relative risk (annual and monthly traffic), speed-weighted risk, cumulative index, U.S. and Canadian traffic, monthly traffic share, density change, bottom-temperature change, trend and recent change, depth.
  - Period picker.
  - Colour classes: quantiles of non-zero values above 0.1% of the maximum, or a diverging scale centred on 0.
  - Overlays: critical habitat, SMAs, Canada 2026 zones, action area, Boston TSS corridors, DFO 2025 habitat, OBIS sightings. Hand-made layers carry an **unofficial** tag.
- **Charts:**
  - Action area by month: whales; risk with annual vs monthly traffic.
  - Share of risk inside active SMAs: plain and speed-weighted.
  - Speed-zone compliance 2008–2026 for any SMA (NOAA metrics).
- **Scenario:** sliders for the cumulative-index stressor weights. The action-area index is recomputed in PostGIS (`results.cumulative_scenario`) and compared with the default weights.
- **About:** caveats and the database load history.

## API (`/api/docs` has the interactive list)
| Endpoint | Returns |
|---|---|
| health, layers | Vintage; grid variables and their periods |
| layer_stats, layer_cog | Colour breaks; COG path for the raster view |
| cell, cell_at | One cell's values across periods |
| action_area, sma_coverage, compliance, cumulative, ch_units, runs | Chart data |

## Checks (2026-12-05)
- **Every route through Caddy answered 200:** the 9 API endpoints, 19 Martin sources, the grid tile function, a TiTiler tile, and the page. A 204 means the tile has no features.
- **Rendering:** headless Chrome screenshots (Data/_verify/dashboard_*.png and Documents/images/) show the map, charts and scenario tabs with no console errors. Use `--headless=new --use-angle=swiftshader --enable-unsafe-swiftshader`; with `--disable-gpu` MapLibre gets no WebGL context and the page stays empty.
- **Database functions:** checked by s34. The scenario function reproduces the pipeline's cumulative index within 0.47%, and the tile function returns tiles.

## Before making it public
- **Read-only access:** done 2026-12-05. The API and Martin connect as `rw_reader` (SELECT and EXECUTE only; password in infra/.env; grants re-applied by s34 after each load).
- **HTTPS:** on a server, put Caddy on a real domain (it obtains TLS certificates automatically) and keep port 5433 closed.
- **Content:** the OBIS layer shows individual sighting points (public data, CC BY/CC0 by dataset). NARWC data, if obtained, must only be shown aggregated (DATA_REQUESTS.md).
- **Licences:** credit the sources on the page: Duke MGEL (CC BY 4.0), MarineCadastre, DFO (OGL-Canada), Copernicus Marine, GEBCO, NOAA.

## Community sightings (iNaturalist)
- **Source:** `web.inat_sightings`, built from `obs.sightings_inat` (pulled by s40b).
- **Licensing:** only Creative Commons-licensed observations are published; all-rights-reserved ones are left out.
- **Coarse locations:** records whose stated accuracy is over 50 km (10, 58–610 km) or missing (2) are left out; 322 are shown.
- **Display:** each circle uses the record's public positional accuracy (~28 km), because iNaturalist obscures locations of this Critically Endangered species. The positions must not be refined.
- **Popup:** shows the date, observer, licence and a link to the observation, which gives the attribution CC-BY and CC-BY-NC require.
- **Separation:** the OBIS overlay now shows survey records only (`source_group = survey/other`), so iNaturalist, Happywhale and acoustic records are not drawn twice or at false precision.

## Labels and boundaries
- **Boundaries:** state/province lines and country boundaries (Natural Earth 10m) are drawn above the land, always on.
- **Label tables** (in schema `web`, rebuilt by s34 so label points are not recomputed per tile):

  | Table | Holds | Rows |
  |---|---|---|
  | `web.label_states` | state/province names; postal code below zoom 6, full name above | 55 |
  | `web.label_places` | the hand-placed place labels, approximate positions: ports, towns, capes, islands, water bodies, banks, regions, plus 2 country labels | 42 |
  | `web.label_undersea` | GEBCO/IHO undersea feature names (D12), skipping names already hand-placed | 53 |
  | `web.label_zones` | one label per overlay polygon (SMAs, critical habitat units, Canadian zones, DFO habitat, action area, TSS) | 31 |

  Polygon labels sit at the centre of the polygon's largest inscribed circle (`web.label_point`, computed in CetMap_NA).
- **Visibility:**
  - Polygon labels follow their overlay's checkbox.
  - The "Place names, states/provinces, seafloor names" checkbox switches the other labels and the boundary lines.
  - Labels appear by zoom: countries and states from the start; major water bodies at about 4.8; major places and banks at 4.9; polygon labels at 5.5; seafloor names at 6; minor names at 6.5–7.
- **Fonts:** the glyph files are served from `infra/api/static/fonts/`: Noto Sans Regular and Italic and Open Sans Semibold, ranges 0-255, 256-511 and 8192-8447, copied from demotiles.maplibre.org (OFL/Apache fonts). The dashboard no longer depends on an outside font server. A character outside those ranges would need another range file.
- **Debug:** `/?debug=1` writes rendered label counts and map errors into `<body data-debug>` every 2 s.
- **Testing:** headless Chrome screenshots are unreliable for symbol layers. Check labels in a real browser; the Claude desktop app's built-in browser can open http://127.0.0.1:8080.

## Overlays added 2026-12-05 evening
| Overlay | Table | Source | Notes |
|---|---|---|---|
| BOEM wind lease areas | `regulatory.wind_leases_boem` | D07 | popup: project, lease number, company, lease date; labels from zoom 7 |
| Shipping lanes, TSS, precautionary areas | `regulatory.shipping_regs_enc` | D06 (NOAA ENC Direct) | right-whale speed restriction polygons left out (same as the SMA overlay) |
| DMA / Slow Zones | `regulatory.speed_zones_us_dma_snapshot` | s01c snapshot | voluntary 10 kn; shows only the zones active at the last s01c run (popup gives the snapshot date). Re-run `rw.sh --steps s01c s08 s30 s34` to refresh |
| 2022 proposed speed zones | `regulatory.speed_zones_us_proposed_2022` | s01c | proposal withdrawn by NMFS on 15 Jan 2025; the 2008 rule (50 CFR 224.105) remains in effect |
| U.S. EEZ / maritime boundary | `reference.ref_us_eez_maritime_boundaries` | D17 | |
| Depth contours | `reference.ref_depth_contours` | GEBCO 2026 | 50, 100, 200 (bold), 1,000–4,000 m |
| NEFSC aerial survey track lines | `science.nefsc_aerial_survey_lines` | s01c | survey design, not flown effort |

- **Grid layer list:** 53 layers in six groups (Whales; Strike risk; Vessel traffic and speed; Cumulative index; Temperature; Habitat and SDM), up from 22.
- **Popups:** a click on a feature with its own popup (iNaturalist, wind, DMA, proposed zones, shipping, SMA, Canadian zones) no longer also opens the grid-cell popup.

## Added 2026-12-05, late evening (first pass, to refine later)
- **Model uncertainty:** grid layers `duke_cv_2010_2019` and `duke_cv_2003_2009` (Duke coefficient of variation, monthly; s30), with COGs in `duke/` (s31).
- **Significance fading:** for the bottom and surface temperature change (2010–20 minus 2003–10) and trend (WY2004–26) layers, a checkbox greys out cells with p ≥ 0.05. It is drawn by TiTiler from the p-value COG (`PMASK` in index.html).
  - Era change uses the Welch t-test p-values (8 km range grid); the trend uses the OLS trend p-values with effective n (5 km grid).
  - There is no multiple-testing correction yet (a possible refinement: false discovery rate).
  - The recent-change layers have no p-value, so the checkbox is hidden for them.
- **New overlays:**
  - temperature analysis regions (`science.temperature_regions`);
  - Duke model footprint, June–August (`science.duke_model_footprint_jja`);
  - GEBCO seafloor feature lines and area outlines (`web.undersea_shapes`, from the new s08 layers `ref_undersea_features_gebco_lines` / `_polygons`);
  - DFO 2025 habitat, now as two overlays: "as digitized" and "isobath-refined" (until now both were drawn as one).
- **Image overlays:** NOAA chart 13267 (2004, georeferenced) and DFO CSAS 2025/059 Fig. 33, as RGB COGs through TiTiler. s31 now builds `images/dfo_csas_2025_059_fig33.tif`; the source has a world file only, so EPSG:4326 is set explicitly.
- **Charts tab:** SDM v1 response curves, one panel per covariate, target-group vs random background (`/api/sdm_response`, from `results.sdm__sdm_response_curves`).
- **API fix:** `/api/layer_cog` now finds the band of multi-band COGs (the AIS speed files), through TiTiler's `/cog/info`. Those layers now have a low-zoom raster view too.
- **Runner fix:** `run_all.py` now adds s32 and s34 whenever s30 runs, because s30's `DROP … CASCADE` removes the views and label tables they build. A run of s30 + s31 + s34 without s32 had broken `/api/action_area` (Charts tab empty).
- **404s in the browser console:** TiTiler answers 404 for tiles outside a COG's footprint. MapLibre ignores them.

## Overlay groups
The overlays are in five collapsible groups (`GROUPS` in index.html):
1. **Regulations and management:** SMAs, DMA/Slow Zones, Canadian zones, critical habitat, 2022 proposed zones (withdrawn).
2. **Shipping and ocean use:** ENC shipping layers; Boston TSS corridors, with *Source image: NOAA chart 13267 (2004)* indented beneath; wind leases.
3. **Whale observations:** OBIS survey records, iNaturalist, NEFSC survey lines.
4. **Science and analysis areas:** action area; DFO habitat as digitized, with *Source image: DFO Fig. 33* beneath; DFO isobath-refined; model footprint; temperature regions.
5. **Reference:** place names/boundaries, contours, seafloor lines/areas, EEZ.

How the panel behaves:
- A source image sits under the layer that was digitized from it (`SOURCE_IMG`), indented with a connecting line.
- Each heading shows how many layers are on and has a toggle-all checkbox. Toggle-all leaves source images alone; a partly-on group shows a dash.
- A group starts open when any of its layers is on, whether by default or through `?ov=`.
- The page is served with `Cache-Control: no-cache`, so browsers pick up dashboard updates on reload.
