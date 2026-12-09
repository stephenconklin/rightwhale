# Web dashboard: North Atlantic Right Whale Exposure Explorer (ROADMAP Phase 3)

Name (2026-12-06): **North Atlantic Right Whale Exposure Explorer**: where right whales overlap ship traffic, fishing gear and wind leases, and how their ocean is changing. "Exposure" (overlap of whales with stressors) rather than "risk", because the indices are relative, not strike probabilities. Previously "North Atlantic right whale — vessel-strike risk".

A live dashboard served from the PostGIS database and the COGs, as one Docker Compose stack. It runs on the Mac (OrbStack) now and can move unchanged to a Linux server (Jetstream2).

## Start / stop / share
```
cd ~/Documents/ConklinGeospatial/Projects/RightWhale/infra
docker compose --profile dashboard up -d --build     # db + Martin + TiTiler + API + Caddy
open http://localhost:8080                           # the dashboard
docker compose --profile dashboard stop              # stop (data stays in the db volume)
ngrok http 8080                                      # share a temporary public link (needs an ngrok account)
```
**Hosted copy:** https://rightwhale.conklingeospatial.com/ (Oracle Cloud server, since 2026-12-07). Update it after a change with `infra/oci/deploy.sh` (commit and push first; HOSTING_OCI.md section 8).
Deep links: `/?tab=charts`, `/?tab=scenario`, `/?tab=about`, and `/?layer=<variable>` to open a grid layer (e.g. `/?layer=sdm__sdm_suitability_tg_summer_jja`), `/?ov=inat,obs` to switch overlays on, `/?area=<id>` to open a ready-made area (e.g. `/?area=sma:cape-cod-bay`) and `/?g=<shape>` for a drawn one (the area tools write these links). The map position is kept in the URL (`#zoom/lat/lon`).

## Architecture
| Service | Image | Role |
|---|---|---|
| db | imresamu/postgis:17-3.5 | PostGIS (DATABASE.md) |
| martin | ghcr.io/maplibre/martin 2.0.0 (pinned by digest) | Vector tiles: only the 23 views in schema `tiles` (one per layer the page draws, built by `sql/03_dashboard.sql`), plus the function `grid.cell_tiles` (any grid layer, by query parameters; empty below zoom 5). A new table elsewhere is never published by accident. Since workstream C (2026-12-08) the page asks Martin only for `sightings`, `inat_sightings` and `cell_tiles`; the 21 static layers come from the PMTiles archive (see "PMTiles" below) |
| titiler | ghcr.io/developmentseed/titiler 2.5.1 (pinned) | Raster tiles from `Data/cogs` (hillshade relief; grid layers at zooms below 7, with an interval colormap). On an internal Docker network with no outbound access; Caddy passes only `/cog/tiles/WebMercatorQuad/…` with a single `url=/cogs/…`. Two worker processes (`WEB_CONCURRENCY=2`; see "Raster tile speed" below) |
| api | built from `infra/api` (FastAPI, python:3.12.16-slim) | JSON endpoints and the web page (`static/index.html` + `app.css` + `index.js`; MapLibre GL JS, Chart.js and pmtiles from jsDelivr with SRI hashes) |
| web | caddy 2.11.9 (pinned) | Single entry point on 127.0.0.1:8080. Routes: `/tiles/*` → Martin (`/tiles/catalog` blocked), `/cog/tiles/…` → TiTiler (checked, see below), `/stac/`, `/pmtiles/`, `/parquet/` → files in `Data/public`, `/cogs/` → COG downloads from `Data/cogs` (read-only `file_server`, Range requests, no listings, no dotfiles), everything else → API. Caching: Martin tiles 1 hour, TiTiler tiles 1 year (`immutable`) when the URL carries the COG version `v=` from `/api/health`, else 1 day, COGs 1 day, STAC 5 minutes, PMTiles and Parquet 1 year (`immutable`: versioned names); errors `no-store`. CORS `*` on `/stac/`, `/parquet/`, `/cogs/`. Request bodies ≤ 256 KB; Content-Security-Policy (no inline scripts), X-Frame-Options |

The grid is drawn as raster tiles below zoom 7, because the 5 km vector cells made tiles of up to 1.4 MB there, and as vector cells from zoom 7. Clicking the map at any zoom opens the cell popup (chart and table of the cell's values; see "Cell popup" below; `/api/cell_at`).

## Tabs
- **Area bar** (above the tabs, every tab): pick, click or draw an area (see "Area box above the tabs").
- **Map** (current state, 2026-12-06; the sections below record how it grew):
  - **56 grid layers** in six groups: Whales (10), Strike risk (9), Vessel traffic and speed (9), Cumulative index (9), Temperature (GLORYS12) (8; with significance fading), Habitat and SDM (11).
  - Period picker; color classes are quantiles of non-zero values above 0.1% of the maximum, or a diverging scale centered on 0.
  - **17 overlays, plus 2 source images and a labels switch, in five collapsible groups** (with open/closed chevrons and counts). Hand-made layers carry an **unofficial** tag.
  - Labels for states/provinces, places, seafloor features and overlay polygons.
- **Charts:**
  - (The action-area chart moved to the **Area results** tab; see "Area analysis" below.)
  - Share of risk inside active SMAs: plain and speed-weighted.
  - Speed-zone compliance 2008–2026 for any SMA (NOAA metrics).
  - SDM v1 response curves.
- **Scenario:** sliders for the cumulative-index stressor weights, applied to the selected area (default: all modeled waters) and compared with the default weights.
- **Results** (was *Area results*): see "Area analysis" below.
- **About:** caveats and the database load history.

## API (current, 2026-12-06)
`/api/docs` and `/api/openapi.json` are served only when the API container runs with `API_DOCS=1` (off by default, so a shared link does not publish the API map).

| Endpoint | Returns |
|---|---|
| health, layers | Current vintage (latest successful load in `catalog.runs`); grid variables and their periods |
| layer_stats, layer_cog | Color breaks; COG path for the raster view |
| cell, cell_at | One cell's values across periods; `cell_at` also returns the cell's outline (from `geom_cm`, 1 m inside its edges, densified), used by *Analyze this 5 km cell* (test A18) |
| sma_coverage, compliance, ch_units, sdm_response | Chart data |
| runs | Load history: run id, times, vintage, status (no commits or notes) |
| areas, area_at, area, area/bundle | Area analysis (below) |
| sources, sources/obis_datasets.csv | Every data source with its license, exact required credit, conditions, terms URL and what it feeds; every OBIS dataset with its license and citation (2026-12-08, below) |

## Checks (2026-12-05)
- **Every route through Caddy answered 200:** the 9 API endpoints, 19 Martin sources, the grid tile function, a TiTiler tile, and the page. A 204 means the tile has no features.
- **Rendering:** headless Chrome screenshots (Data/_verify/dashboard_*.png and Documents/images/) show the map, charts and scenario tabs with no console errors. Use `--headless=new --use-angle=swiftshader --enable-unsafe-swiftshader`; with `--disable-gpu` MapLibre gets no WebGL context and the page stays empty.
- **Database functions:** checked by s34. The scenario function reproduces the pipeline's cumulative index within 0.47%, and the tile function returns tiles.

## Before making it public
- **Read-only access** (hardened 2026-12-06, code review): the API's pooled connections open every transaction READ ONLY; the API and Martin connect as `rw_reader`, which s34 limits to what they read (grid, results, web, regulatory, science, tiles, and `catalog.runs`; no `obs`, `reference` or TEMP), with default privileges so reloaded tables stay readable.
- **Abuse limits:** drawn shapes are validated before any SQL; bodies ≤ 256 KB; 2 analyses at a time per API worker (503), 10 per client per minute (429, by the right-most public X-Forwarded-For address), 40 s per statement and 90 s per analysis (408); a pool of 8 connections per worker and 8 for Martin.
- **Access control:** none by decision (code review SEC-06, 2026-12-06): anyone with the ngrok link can use the dashboard. Stop ngrok after a demo.
- **HTTPS:** on a server, put Caddy on a real domain (it obtains TLS certificates automatically) and keep port 5433 closed.
- **Content:** the OBIS layer shows individual sighting points (public data, CC BY/CC0 by dataset). NARWC data, if obtained, must only be shown aggregated (DATA_REQUESTS.md).
- **Licenses:** credit the sources on the page: Duke MGEL (CC BY 4.0), MarineCadastre, DFO (OGL-Canada), Copernicus Marine, GEBCO, NOAA.

## Community sightings (iNaturalist)
- **Source:** `web.inat_sightings`, built from `obs.sightings_inat` (pulled by s40b).
- **Licensing:** only Creative Commons-licensed observations are published; all-rights-reserved ones are left out.
- **Coarse locations:** records whose stated accuracy is over 50 km (10, 58–610 km) or missing (2) are left out; 322 are shown.
- **Display:** each circle uses the record's public positional accuracy (~28 km), because iNaturalist obscures locations of this Critically Endangered species. The positions must not be refined.
- **Popup:** shows the date, observer, license and a link to the observation, which gives the attribution CC-BY and CC-BY-NC require.
- **Separation:** the OBIS overlay now shows survey records only (`source_group = survey/other`), so iNaturalist, Happywhale and acoustic records are not drawn twice or at false precision.

## Labels and boundaries
- **Boundaries:** state/province lines and country boundaries (Natural Earth 10m) are drawn above the land, always on.
- **Label tables** (in schema `web`, rebuilt by s34 so label points are not recomputed per tile):

  | Table | Holds | Rows |
  |---|---|---|
  | `web.label_states` | state/province names; postal code below zoom 6, full name above | 55 |
  | `web.label_places` | the hand-placed place labels, approximate positions: ports, towns, capes, islands, water bodies, banks, regions, plus 2 country labels | 42 |
  | `web.label_undersea` | GEBCO/IHO undersea feature names (D12), skipping names already hand-placed | 53 |
  | `web.label_zones` | one label per overlay polygon: wind 46, seafloor features 28, survey 17, SMAs 10, Canadian zones 10, DMA 7, shipping 7, proposed zones 5, critical habitat 4, DFO habitat 2 + 2, Boston TSS 2 | 140 |

  Polygon labels sit at the center of the polygon's largest inscribed circle (`web.label_point`, computed in CetMap_NA).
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

- **Grid layer list (historical, 2026-12-05; 56 now, see Tabs):** 53 layers in six groups (Whales; Strike risk; Vessel traffic and speed; Cumulative index; Temperature; Habitat and SDM), up from 22.
- **Popups:** a click on a feature with its own popup (iNaturalist, wind, DMA, proposed zones, shipping, SMA, Canadian zones) no longer also opens the grid-cell popup.

## Added 2026-12-05, late evening (first pass, to refine later)
- **Model uncertainty:** grid layers `duke_cv_2010_2019` and `duke_cv_2003_2009` (Duke coefficient of variation, monthly; s30), with COGs in `duke/` (s31).
- **Significance fading:** for the bottom and surface temperature change (2010–20 minus 2003–10) and trend (WY2004–26) layers, a checkbox grays out cells with p ≥ 0.05. It is drawn by TiTiler from the p-value COG (`PMASK` in index.html).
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
The overlays are in four collapsible groups (`GROUPS` in static/index.js); whale observations have their own section above them (2026-12-07):
1. **Regulations and management:** SMAs, DMA/Slow Zones, Canadian zones, critical habitat, 2022 proposed zones (withdrawn).
2. **Shipping and ocean use:** ENC shipping layers; Boston TSS corridors, with *Source image: NOAA chart 13267 (2004)* indented beneath; wind leases.
3. **Science and analysis areas:** DFO habitat as digitized, with *Source image: DFO Fig. 33* beneath; DFO isobath-refined; Duke model footprint. (The action area and temperature regions were removed on 2026-12-06.)
4. **Reference:** place names/boundaries, contours, seafloor lines/areas, EEZ.

**Whale observations** (own section between the grid layer and the overlays): OBIS survey records colored by month, with their month tools; NEFSC aerial survey design (planned transect lines; click a line for its survey block and planned miles; an invisible 10 px line takes the clicks); iNaturalist.

**Symbols and descriptions (2026-12-07):** every overlay row has a small symbol drawn from the layer's own paint settings (`swatch()` in index.js: line color, width and dashes; circles; the month colors for OBIS; "Aa" for place names), so the panel works as the legend. Layers that are not self-explanatory (OBIS, survey design, Duke footprint, both DFO versions, seafloor features) have an ⓘ and a one-line description on hover (`OV_DESC`).

How the panel behaves:
- A source image sits under the layer that was digitized from it (`SOURCE_IMG`), indented with a connecting line.
- Each heading shows how many layers are on and has a toggle-all checkbox. Toggle-all leaves source images alone; a partly-on group shows a dash.
- A group starts open when any of its layers is on, whether by default or through `?ov=`.
- **Default overlays (2026-12-07; replaced the same evening by the Essentials preset, see "Redesign, phase 2"):** on at start: SMAs, DMA/Slow Zones, Canadian zones, critical habitat; ENC shipping layers, wind leases; OBIS sightings; DFO habitat (both versions), Duke footprint; place names, contours, seafloor features, EEZ. Off: 2022 proposed zones, Boston TSS corridors, iNaturalist, NEFSC survey lines (off from 2026-12-07 12:25), both source images. Set by the `visible` flag in `OVERLAYS` (`static/index.js`); `?ov=` adds layers on top.
- The page is served with `Cache-Control: no-cache`, so browsers pick up dashboard updates on reload.

## Redesign, phase 1: design system, accessibility, phone layout (2026-12-07)
Plan and audit: the claude.ai doc "Exposure Explorer: design audit and plan" (18 findings, 3 phases). Phase 1 changes no numbers and no API.
- **Stylesheet** moved out of the page into `static/app.css` (same-origin, allowed by the CSP). Design tokens as CSS variables at its top: colors (ink #1d2a33, muted #56636b at 6.2:1, line, surface-2 #f4f6f8 for the area bar instead of cream, accent #0b5d8c), a five-size type scale (title 20, section 15, label 13, body 14, note 12 px; nothing smaller), 4/8/12/16/24/32 px spacing, 32 px rows. Buttons, menus and inputs use the page's system font (they fell back to Arial before). Charts use the same font, 12 px, muted labels.
- **Controls:** every overlay and observation row is a 32 px row and the whole row toggles; group headers 36 px with a chevron; the group "switch all" box sits beside the summary (not inside it: no nested controls) and is labeled "All layers: <group>"; selects 36 px; Play is a 36 px round accent button with play/pause icons; **segmented controls** (native radios underneath, so arrow keys work) for *Grid layer color scale: Compare months · Fit this month* and *Show sightings from: All months · <month> · + 2 before*; the month bars are full-height column buttons (the fill shows the count); area buttons *Pick on map · Rectangle · Polygon · Clear*.
- **Accessibility:** a visible focus ring (2 px accent, 2 px offset) on every control; ARIA tabs (`role=tablist/tab/tabpanel`, one tab in the Tab order, ←/→/Home/End move and open tabs); `<main>` landmark around the map, the panel is a labeled `<aside>`; headings in order (h1, then h2 for sections); scenario sliders labeled. The tab "Area results" is now **Results**.
- **Hide panel / Show panel** button on the map (top right, wide screens) gives the map the full width.
- **Phone and narrow tablet (≤ 900 px):** the map fills the screen and the panel becomes a **bottom sheet** with a handle: minimized (132 px), half (50%) and full height; tap the handle to cycle, drag it to snap to the nearest height, or ↑/↓ on it. Only the tabs stick at the top of the sheet. Opening a tab other than Map raises the sheet to half and scrolls to the tabs; zooming to an area leaves room for the sheet so the area shows above it.
- **Checks:** no text under 12 px and one font family on all controls (measured in the browser); no visible target under 24 px (desktop and 390 px); keyboard walk through the tabs; axe-core 4.10 on all five tabs: no critical or serious issues (one minor: an empty table header in the area results); screenshots at 1440, 768 and 390 px in `Data/_verify/phase1/`; run_area_checks.
- Phases 2 and 3 followed the same evening (next sections).

## Redesign, phase 2: map key, presets, cartography, month colors (2026-12-07)
- **Map key** (a card at the map's bottom left; `#legendcard`): the grid layer's name, its color ramp with class breaks, a note (*Same classes for every month* / *Classes fitted to this month* / *Centered on 0* / *Pale: change not significant*), and a symbol for every overlay that is on (`updateLegendKeys()`, names in `KEY_NAME`); the sightings show *color = month* with a J–D strip, or the one month the slider shows. The ramp left the sidebar (the class note stays there). A chevron hides the key list; on phones the card sits under the time badge and starts with the ramp only.
- **Overlay presets** above the overlay groups: *Essentials* (critical habitat, SMAs, DMA / Slow Zones, shipping lanes, wind leases, OBIS sightings, place names: **the start view**), *Regulations* (adds Canadian zones, the 2022 proposal, EEZ), *Shipping* (shipping lanes, Boston TSS corridors, speed zones, wind), *Science* (sightings, survey design, iNaturalist, DFO habitat, model footprint, contours, seafloor features), *All*. The chip whose set matches what is on shows as pressed; any manual change clears it. `?ov=` still adds layers to the start view.
- **Cartography:** grid layer at 65% opacity (slider default); the top two sequential classes dark red (#a3190f, #67000d) instead of brown; OBIS dots smaller (1.8 px at zoom 4 to 3.4 px at zoom 9) with a white outline; overlay zone names from zoom 7 (were 5.5).
- **Month colors re-tuned** for color-vision safety, same order (Jan purple … Dec blue): `#513b75 #8013b5 #c12063 #d6223f #f45e17 #ff9800 #ffd32e #adcb67 #6ca85d #1f6f2c #00897b #2572e3`. Every pair of months now differs by ΔE ≥ 11.3 (CAM02-UCS) in normal vision and in simulated deuteranopia and protanopia (colorspacious, full severity); before, the worst pairs were 0.2 (Jun/Sep, protanopia), 3.8 (May/Sep, deuteranopia) and 9.1 (Apr/May, normal). Found by optimization that stays as close as possible to the old colors. **Figures 1 and the QGIS layout (`Scripts/style_sightings.py`, `Scripts/rw_layout.py`) still use the old palette** until the figure refresh.
- **Checks:** axe-core: no violations; no text under 12 px; no target under 24 px; presets (Essentials pressed at start, Science sets its layers, a manual change clears the chip); screenshots at zoom 4.6, 6.5 and 8.2 and on a phone in `Data/_verify/phase1/p2_*`. Trade-off seen at zoom 8: red April dots on the dark-red top class rely on their white outline.

## Redesign, phase 3: header, logo, charts, tables, loading states, print (2026-12-07)
- **Logo:** Steve's right whale mark (`NA-Right-Whale-Dashboard-Logo.png` in the project root, 2048 px with transparency) cut into `static/logo-header.png` (header, report), `favicon-32.png`, `favicon-192.png`, `apple-touch-icon.png` (white background), and a 1200 × 630 link-preview image `og-image.png` (logo, title, purpose, a Gulf of Maine map crop).
- **Header:** logo + title (two lines at 400 px), one purpose sentence, and a line *Relative indices, not strike probabilities · Data as of Dec 2026 · About · Conklin Geospatial*. "Data as of" is the latest year-month in the data version tag (`asOf()` in index.js); the full tag moved to About ("Data version and loads"). The About link opens the tab. Phones show only the logo and title.
- **Link preview and icons:** description, theme color, Open Graph and Twitter card tags (title, description, image with size and alt text; absolute URLs on rightwhale.conklingeospatial.com).
- **Charts:** one theme for the dashboard and the report, set once in `area_render.js` (page font, 12 px, muted labels, very light gridlines, dark tooltips, 2 px lines, rounded bars); dataset colors already match the map's layer colors.
- **Tables (results and report):** number columns are right-aligned with tabular figures; in a column of plain numbers every row uses one precision, the decimals its largest value needs at 3 significant figures (0–3); a nonzero value that would round to zero shows as `< 0.1` (or `< 1`, …). Percent columns keep their own decimals. Key-number tables are left as they are. The "Key numbers" table has a "Value" header.
- **Loading and errors:** "Loading layers…" in the layer menu, Whale observations and Overlays until the API answers; a "Loading the map…" pill and a "Loading the grid layer…" key title until the first grid layer has drawn; results show "Loading results…" / "Analyzing the drawn area…" in the Results tab; the report says "Preparing the report…". All requests go through `fetchJSON()` (area_render.js), which turns failures into messages a reader can act on: no connection, too many requests (429), shape too large (413), server problem (5xx), or the API's own explanation (400/404/422). If the API does not answer at all, a red notice on the map says so.
- **Print (map view):** a print stylesheet prints one landscape page: a heading (title; layer · month or period · data date · print date; the link), the map, its time badge and full key; no panel or controls. The map is created with `preserveDrawingBuffer` so its canvas prints. The phone layout applies to screens only (`screen and (max-width: 900px)`), so a print never picks it up.
- **Checks:** axe: no violations on Map, Results, Charts, About after the header fix; no text under 12 px; title in 2 lines at 400 px; slow-network test (2.5 s latency) shows the loading texts; the report printed to PDF (7 letter pages) and the map view (1 landscape page), checked page by page; tables checked against the API (Cape Cod Bay Jun–Nov expected whales are true zeros). Files in `Data/_verify/phase1/p3_*`.

## Welcome guide and guided tour (2026-12-08)
Designed on the redesign canvas (row "Welcome and guided tour"), then built. Front end only.
- **Welcome card** (`<dialog id="welcome">`, opened with `showModal()`: focus stays inside, Esc closes, the page behind is inert): logo and title; a one-sentence lead; *What's on the map* (data sources) and *How to read it* (relative indices, not strike probabilities; sightings reflect survey effort); *Start here* (Play the months, Click any 5 km cell, Analyze an area); a small **featured finding** strip ("in April, Cape Cod Bay's speed zone holds about 15% of all modeled right whales, its peak month": 14.7% and 61.5 expected whales in the April results) with **Show me** (whale density 2010–2019, April, Cape Cod Bay SMA results); buttons **Take the 1-minute tour** (focused first) and **Explore the map**; a footer with the credit, data date and where to find it again.
- **When it opens:** on a first visit only. "Don't show this at start" starts checked and is remembered in the browser (`localStorage` key `rw-welcome-off-v1`; private browsing just shows it again). Never when the link opens an area (`?area=`), a drawn shape (`?g=`) or a tab (`?tab=`), so shared links and demos go straight to the content; `?welcome=0` suppresses it, `?welcome=1` forces it. **Reopen:** "Guide" in the header, or "Open the welcome guide" at the top of the About tab (phones hide the header line, so About is the way there).
- **Tour** (`TOUR` in index.js, six steps): grid layer menu → month slider and Play (with the "Compare months" tip) → map key and presets → a cell on the map (step 4 highlights the open map) → Analyze an area → About tab. A dim layer covers the screen except a hole over the control (`clip-path` even-odd path, so it works in every renderer; only the highlighted control can be clicked) with a white ring; a card beside the control (right of it on wide screens, above or below it on phones) with step count and dots, text, Back / Next (Finish on the last) and Skip tour. Focus moves to Next on each step; Esc or Skip ends the tour and returns focus. On phones each step sets the sheet height it needs (half for panel controls, minimized for the key and the map) and scrolls the control into view.
- **Wording (2026-12-08):** "caveats" became **"limitations"** in everything a visitor reads (the About tab's "Read with care" heading is now *Limitations*; the area results and report section; `summary.txt` and `README.txt` in the data download). JSON field names (`caveats`) are unchanged. "Practice analysis by Stephen Conklin (Conklin Geospatial)" became **"An independent analysis by Conklin Geospatial"**, linked to https://conklingeospatial.com (header, About tab, welcome footer, report footer, meta description; in plain-text files "Independent analysis by Conklin Geospatial, https://conklingeospatial.com"). "Not a regulatory product; not for navigation" stays. Stored ready-made results get the current limitations and sources when served (`_stored()` in app.py), so wording changes need no catalog recompute or database restore.
- **Checks:** welcome opens on a fresh browser with focus on the tour button, fits a 900 px laptop screen (741 px) and a 390 × 844 phone without scrolling (after tightening the phone layout: one line per *Start here* item, no heading, short footer); stays closed with `?area=`; remembered after closing; all six tour steps place the hole and the card in view without overlap on laptop and phone; clicks outside the hole hit the dim layer; Esc ends the tour; Show me opens Cape Cod Bay in April on the Results tab; axe-core: no violations on the welcome, the tour card or the page; run_area_checks: engine 38/0, catalog 98/0, API 18/18. The headless screenshots do not draw the dialog's backdrop (the browser's top layer); its style and hit-testing were checked instead.

## Cell popup: the clicked cell's values as a chart and table (2026-12-07)
Clicking a 5 km cell (anywhere a feature with its own popup is not under the pointer) opens a popup in the report's style:
- the layer name (with its units) and the cell (id, latitude and longitude);
- **monthly layers:** a 12-month line chart with the slider's month as an open circle; for whale density, the other model era is drawn dashed (2003–2009 or 2010–2019) with a legend;
- **non-monthly layers:** the cell's value in large type with its period (from `gridPeriod()`), and a related series for the same cell where one exists (`SERIES_OF` in index.js): the annual risk, speed-weighted risk, cumulative index and Canadian AIS sums show their **monthly** values; every bottom or surface temperature layer shows that cell's **temperature by water year, 2004–2026** (the `*_wy_mean_5km_cetmap` grid layers). Static layers (depth, SMA share, coverage, SDM) show the value only;
- **Values:** a collapsible table of the charted numbers with the report's number rules (right-aligned, one precision per column, `< 0.01` for tiny nonzero values; `AreaRender.table`). The chart has a text alternative (highest value and month);
- **Analyze this 5 km cell:** runs the area analysis for that one cell (Results tab, report and data zip as for any area). The outline comes from the API in the grid's own projection, 1 m inside the edges, so exactly that cell is counted (an outline from the cell's four corners left ~1e-5 slivers on two neighbors).
- On phones the bottom sheet drops to its minimized height when the popup opens, so the popup is not hidden; the popup draws above the map key.
- Checks: popups for density (monthly, both eras), relative risk annual sum (monthly series), bottom temperature trend (water-year series), SMA share (value only); axe on the popup: no violations; "Analyze" on a phone; test A18 (12 values, outline ~5 km around the point, same cell in both eras, none off the grid, analysis counts only that cell).

## Selection drawn as a halo under the boundaries (2026-12-07)
On the dashboard map and the report map, the selected area (cyan line on a dark casing, now 4 px on 7 px) and the "Show cells used" layer are drawn **below** the reference overlays (critical habitat is the lowest) and above the grid layer. When the selection's edge coincides with a boundary (picking an SMA or a critical habitat unit), that boundary still shows, down the middle of the cyan band.

## Label clarity pass (2026-12-07)
Labels now say what each number is per (time base, spatial base, count vs percent), checked against how each value is computed:
landings *per year, 2020–24 average (lbs, average 500 m cell)*; AIS transits *per year, 2025 (average 100 m cell)*; segment layers *count per 5 km cell per month*;
*Lethality if struck, from vessel speed (mean over track segments)* (not a strike probability); *Share of the cell's 2025 traffic in this month*;
Canadian AIS *vessels per day (average 1 km cell)*; distance to the 200 m isobath *negative = deeper than 200 m*; density change *2010–2019 minus 2003–2009 (per 100 km²)*;
area results *Average month, expected whales (mean of 12 months)*, *Share of risk inside active SMAs (peak-risk month)*, *Share of all modeled whales*, *Area with model values*,
*Mean model CV*, *% of ≥ 65 ft segments above 10.5 kn*; SDM legend note *Relative suitability (0–1): not a probability of presence*. Values unchanged.

## Month slider and sightings by month (2026-12-07)
- **Month slider** (under Period): Jan–Dec with ▶ Play. It sets the month of a monthly grid layer (whale density, risk, traffic, cumulative index) and of the OBIS sightings; the Period menu and the slider stay in step, a monthly layer opens on the slider's month, and the link carries `?month=MM`. Play steps a month about every 2.5 s, loops, and waits for each month's tiles instead of flashing blank; the next month's raster tiles are fetched during the pause (below zoom 7), and class statistics and COG lookups are asked once per page.
- **Grid layer color scale** (monthly grid layers only; the sightings keep their month colors): *same for every month* (default; classes from all 12 months pooled, `/api/layer_stats?…&pool=months`, so a color means the same value in every month and September looks pale) or *fitted to this month* (classes per month, as before: detail within a month, but colors do not compare across months). Was a tick box until 2026-12-07 afternoon; its effect was hard to see, so it became a labeled choice.
- **Time badge** at the map's top left, always shown: the grid layer's time period in large type and its years in small gray below.
  - Monthly layers: the full month name (*March*) with the layer's years (*Model average 2010–2019*, *AIS 2025*, *Whales 2010–2019 · traffic 2025*; `layerYears()` in index.js), plus *sightings all years* when the sightings show that month too.
  - Other layers (`PERIOD_RULES` / `gridPeriod()`): *Annual* (risk sums), *Annual total* (AIS transits: all of 2025, averaged over the 100 m cells in each 5 km cell), *Annual average* (landings 2020–2024), *Annual mean* (temperature 2010–2020), a season (*Winter (Dec–Feb)*; density-change and SDM layers), *Change between eras*, *Trend per decade*, *Recent change* (temperature), or *Fixed / no time period* (depth, slope, SMA share, coverage, wind stressor).
  - When the grid layer is not monthly but the sightings show one month, a line below adds *Sightings: March, all years*.
- **Annual or static grid layers:** the slider then moves the sightings only, and says so.
- **OBIS sightings colored by month** (Figure 1's order, re-tuned for color-vision safety in phase 2; gray = no month), with a white outline (a thin dark one until phase 2). Under the OBIS checkbox, while it is on: a 12-bar chart of records per month in the same colors (`/api/sighting_months`; click a bar for that month), and **Show sightings from: All months / <the slider's month> / + 2 before** (the last is a trail: the slider's month and the two before it, fainter; the current month is drawn on top), with the note that records show survey effort as well as whales. Play switches to *The slider's month*; *All months* brings every record back.
- **Speed:** each month change rebuilds the sightings layer in MapLibre (about 1 s; 12 per-month layers were tried and were not clearly faster).
- **Community sightings by month (2026-12-08):** the iNaturalist layer follows the same *Show sightings from* choice as OBIS (the slider's month, or it and the two months before, fainter). Records without a month drop out in month mode. The options show while either sightings layer is on; the OBIS bars and note only while OBIS is on. The key and the time badge name the month.
- **Speed-zone seasons (2026-12-08):** whenever the map shows a month (a monthly grid layer, or sightings shown by month; `mapMonth()`), the U.S. SMAs, the Canadian Gulf of St. Lawrence zones and the 2022 proposed zones are drawn faded (22% opacity) in months outside their season (`SEASON_ZONES`, `applySeasons()` in index.js; seasons from `start_mmdd`/`end_mmdd` and `st_mo`/`end_mo`). A zone active for at least part of the month counts as active, as in s15. The map key adds *Faded speed zone: not active in <month>*. Annual layers with sightings shown for all months draw every zone at full strength. The DMA layer is a dated snapshot and is not faded.
- **Why some layers end in 2019/2020 (2026-12-08):** the layer note explains it (`eraNote()`). The whale model's latest era is 2010–2019 (no newer public version). The temperature era layers (2003–2010, 2010–2020) are matched to those eras on purpose, and the note points to the full-record layers (trend 2004–2026, recent change WY2021–2026). Risk and cumulative layers note that they pair 2010–2019 whales with 2025 traffic.

## Area analysis (pick or draw an area)
Replaces the fixed action-area chart. Definitions, method and checks: AREA_ANALYSIS.md.
- **Choose an area** (box at the top of the sidebar):
  - **Picker:** 98 ready-made areas in groups (all modeled waters, shipping corridors, Boston TSS before/after, U.S. SMAs, Canada 2026 zones, critical habitat, wind leases singly or by state, DFO 2025 habitat). Only areas with a precomputed catalog row are listed.
  - **Pick on map:** click a point; if several areas contain it, a list appears.
  - **Rectangle:** drag.
  - **Polygon:** click the vertices. Finish with a double-click, Enter or a click on the first point. Backspace removes the last point and Esc cancels.
  - While drawing or picking, map clicks don't open cell popups.
- **Area card:** name, area, the two headline numbers, buttons for results, report and data.
- **Show cells used** (tick box on the area card): draws the 5 km cells the analysis counted for the selected area, shaded by the share of each cell inside it (paler = smaller share; a cell counts by that share), under the cyan outline. The note gives the ocean area counted and the numbers of whole and partly covered cells; every counted cell is drawn. It is fetched only while ticked, follows every new selection and clears with Clear. For all modeled waters it says every model cell is counted rather than drawing 41,799 cells.
- **Area results tab:** summary sentences, rank among the ready-made areas, key numbers, monthly charts (whales with uncertainty range, risk three ways, share in active SMAs, vessels, cumulative index by stressor), overlap table, wind leases, sightings by year and source, environment, caveats and sources. The sidebar widens to 620 px on this tab.
- **Scenario tab:** the stressor-weight sliders now recompute the cumulative index for the selected area.
- **Report** (`/report?area=…` or `/report?g=…&name=…`): printable page (US Letter) with map and legend, the same sections as the tab, and a footer stating that it is a practice analysis. "Save as PDF / print" uses the browser's print dialog.
- **Data (zip), 8 files:** `area.geojson`, `results.json`, `summary.txt`, `monthly_results.csv`, `overlap.csv`, `sightings_by_year.csv`, `temperature_by_water_year.csv`, `README.txt` (column definitions).
- **Endpoints:**

| Endpoint | Returns |
|---|---|
| `GET /api/areas` | the ready-made areas (id, name, group) |
| `GET /api/area_at?lon=&lat=` | ready-made areas containing a point |
| `GET /api/area?id=` | precomputed results (`results.area_catalog`) plus rank |
| `POST /api/area` | results for a GeoJSON Polygon/MultiPolygon (`{"geometry":…, "name":…}`) |
| `GET/POST /api/area/bundle` | the zip |
| `GET /api/area_cells?id=` / `POST /api/area_cells` | the cells the analysis counts, as GeoJSON with `f` (fraction inside), `n_cells`, `cells_sum`, `too_many` (> 6,000 cells); ready-made areas cached per vintage; POST has the drawn-shape checks, shares the 2 analysis slots and has its own limit of 20 per client per minute |
| `GET /report` | the report page |

- **Code:** `infra/api/area_analysis.py` (engine, shared with s35), `static/area.js` (choosing and drawing), `static/area_render.js` (results, used by the tab and the report), `static/report.html`.
- **Rebuild after changing any of these:** `docker compose --profile dashboard up -d --build api` (static files are copied into the image). JavaScript and HTML are served no-cache.

## Fixed gear everywhere in U.S. waters (2026-12-05, late)
- The three landings layers now cover all U.S. waters from Maine to North Carolina (step 05a), not just the example area. Canadian and southeastern U.S. cells show no value (unknown).
- New grid layers (Cumulative index group): **range-wide cumulative index** (monthly and annual, fixed references), the three **range-wide stressors**, and **fixed-gear data coverage**. The example area's own-scaling index stayed, labeled "example area only" (superseded 2026-12-06: removed from the dashboard).
- Area results: gear landings in the summary, coverage stated whenever an area is only partly covered, and "no fixed-gear data … that does not mean there is no gear" where none applies.

## Fixes 2026-12-06
- **Scenario tab with no area chosen** (superseded later the same day: the default is now All modeled waters): it showed the example project area (and said so) instead of an empty chart. An area with no grid cells (e.g. the Canadian Gulf of St. Lawrence zones) gets a note instead of a chart. Opening `/?tab=scenario` draws it straight away.
- **Map position in links:** `#zoom/lat/lon` was already applied and kept up to date. The headless test browser had made it look broken. Real bug: a link with an area (`?area=` or `?g=`) zoomed to the area and ignored its map position. Now the link's position wins when it has one (read before the map writes its own: `HASH0`), and the map still zooms to the area when it does not.
- **Overlay groups:** a chevron shows whether each group is closed (points right) or open (points down); it applies to nested groups too. The heading shows "· n layers" when none is on, or "· k of n on".
- **Shipping approach corridors:** 16 ready-made areas, one per port (whole 5 km cells the lanes cross), plus the Boston TSS corridors before and after 2007. Picking one switches on the shipping overlay so the lanes show inside the stepped outline. Pick-on-map lists them. See AREA_ANALYSIS.md, "Shipping approach corridors".
- **Narrow-area caveat** for any area mostly made of partly covered cells (e.g. a single lane drawn by hand).
- **Selected-area style:** bright cyan outline (#00e5ff, as ArcGIS Pro's selection color) on a dark casing, with a faint cyan fill, on the map, the drawing sketch and the report map; orange was hard to see on the yellow-orange-red ramps. The report map of a shipping corridor also draws its lanes (and the Boston TSS corridors for those areas), with legend entries.

## Example area removed (2026-12-06)
The mock Section 7 "example project area" is gone from the dashboard: area picker, overlay, polygon label, Scenario default, the two example-area cumulative-index layers, and the unused `/api/action_area` and `/api/cumulative` endpoints. It stays in the pipeline (`science.action_area`, Figures 3–5, s02–s05 outputs) as the reference area that the tests compare the engine with. The Scenario tab now defaults to **All modeled waters** (`all:model-domain`), a ready-made area covering the whole grid, which is not ranked and not listed by pick-on-map.

## Temperature analysis boxes labeled as examples (2026-12-06; superseded the same day, next section)
The eight temperature regions are simple lon/lat boxes drawn for this project (s20, 2026-12-04), not official boundaries. On the dashboard they are now "Temperature analysis boxes (examples, not official boundaries)" with an **example** tag in the overlay list, "(example box)" on their map labels, "(example analysis box)" in the area picker, an explaining popup, a note on the About tab, and a sentence in their area results and reports. Their area ids (`region:…`) are unchanged, so old links still work.

## Temperature analysis boxes replaced by a temperature-by-year chart (2026-12-06)
The eight temperature analysis boxes are no longer on the dashboard (overlay, labels, area picker); they stay in the pipeline behind the regional temperature tables. Instead, every area's results and report have **Ocean temperature by water year**: GLORYS12 bottom and surface temperature for WY2004–2026, plus bottom temperature in water deeper than 150 m where the area has any. The data zip has `temperature_by_water_year.csv`. Ready-made areas: 98.

## Area box above the tabs (2026-12-06)
"Analyze an area" moved from the Map tab to a bar above the tabs, pinned with them while the sidebar scrolls, on every tab. It holds the area picker, Pick on map / Draw rectangle / Draw polygon / Clear, and the current area's name with Results, Report (PDF) and Data (zip). Choosing or drawing an area shows the Area results tab, except on the Scenario tab, which stays and redraws for the new area; a link with an area (`?area=`, `?g=`) keeps the tab the link asks for. The summary card on the Map tab and the duplicate report/zip links on the Area results tab are gone.

## Checks (2026-12-06)
After the code-review fixes and the API rebuild, checked in a browser at http://127.0.0.1:8080: the map, grid layers and overlays load; picking Cape Cod Bay SMA shows its area results; its report page renders all charts with no console errors; the data zip downloads (8 files). Tiles outside the raster's extent answer 404 "tile not available" (Caddy replaces TiTiler's error body), which MapLibre ignores. API tests 15 of 15; see VERIFICATION.md.

## Sources, licenses and credits (2026-12-08, cloud-native workstream L)
- **One list:** `infra/api/sources.csv` (30 rows: the project's own CC BY 4.0 and CC BY-NC 4.0 rows, then each source) and `infra/api/obis_datasets.csv` (349 OBIS datasets, written by step s40c). `infra/api/credits.py` reads both for the API, the area engine and s34. The files are baked into the API image, so a credit change reaches the live site with a normal deploy, without a database restore (the server's database changes only by restore, and its fingerprint does not include these tables).
- **Map credits:** every MapLibre source carries the short credits of what it draws (`attribution`, matched by the `var:`/`cog:`/`tile:` patterns of the list), so the compact attribution control (the ⓘ at the bottom right) lists the credits of the visible layers only. The grid source's credit changes with the chosen layer (`setTilesAttr()` in index.js). The control ends with a *Sources and licenses* link that opens the About tab. Label sources credit their own data; `label_zones` only repeats overlay names, so it carries none. When opened, the control stays clear of the map key.
- **About tab:** *Sources and licenses*: the site is non-commercial; derived data CC BY 4.0, SDM layers CC BY-NC 4.0; OBIS datasets by license with the link to `obis_datasets.csv`; then one block per source (license, conditions, required credit, terms URL and the date it was checked).
- **Results tab and report:** a *Sources and licenses* table (source, license, required credit, terms) for the sources behind the area result (`licenses` in the API answer). The report adds the sources of its own map (Natural Earth, place labels, routing layers) and shows the map credits in full, so they print. Printed PDF checked (9 pages; the credits and the section are in the text).
- **Checks:** test A23; in headless Chrome the credits change when the Canada 2026 zones are switched on and off and when the grid layer changes to an SDM layer (the CC BY-NC credit appears, the Duke credit goes); no script errors (TiTiler 404s outside COG footprints only); axe: no violations on the About tab and the report.

## Data catalog (STAC) (2026-12-08, cloud-native workstream A)
- **What:** a static STAC 1.1.0 catalog of every COG of the current vintage (324 files, 1.1 GB; 360 since workstream R added the Duke SE and percentile COGs), at **`/stac/catalog.json`** (live: https://rightwhale.conklingeospatial.com/stac/catalog.json). Linked from the About tab (*Data catalog (STAC)*). Written by pipeline step **s36** into `Data/public/stac/` and served read-only by Caddy (workstream 0: CORS `*`, 5-minute cache); `deploy.sh` copies it with `Data/public`.
- **Layout:** root `catalog.json` (one child per vintage folder) → `<vintage>/catalog.json` → 8 collections (`whales` 58, `risk` 42, `traffic` 38, `cumulative` 36, `temperature` 128, `sdm` 8, `covariates` 12, `images` 2) → one item per COG (`<vintage>/<collection>/<id>/<id>.json`). Every link and href is relative, so the same files work on the Mac and on the domain, and a new vintage needs no Caddy change.
- **Each item:** title and description, time span (`start_datetime`/`end_datetime`: e.g. the Duke era for whale density, the water year for temperature, AIS 2025 for traffic), `rw:variable` / `rw:period` / `rw:vintage` (the dashboard's grid layer; `rw:variables` per band for multi-band files), footprint and bbox in WGS 84, `bands` (unit, nodata, data type, exact statistics), projection (`proj:wkt2`, shape, transform; `proj:code` is null for the custom CetMap_NA and range-LAEA CRSs), `file:size` and `file:checksum` (sha256 multihash), `license` and `providers` (exact credits from `infra/api/sources.csv`), and links: `data` asset → `/cogs/<vintage>/<path>` (the download), `xyz` → the TiTiler tile template (viridis ramp over the file's range), `license`, and *Open on the dashboard map* (`/?layer=…&month=…`) for the 56 dashboard layers.
- **Licenses:** an item has the project's license when the project derived it (rule in `credits.file_license`, shared with the report and ZIP downloads) (CC BY 4.0; SDM CC BY-NC 4.0), otherwise its single upstream source's (the Duke density and CV files are redistributed unchanged: CC BY 4.0). Upstream producers are listed as providers with their required credit.
- **Use it:** STAC Browser (https://radiantearth.github.io/stac-browser/, "external" URL), pystac, or QGIS 3.40+ (STAC data source). A COG opens in place: `gdalinfo /vsicurl/https://rightwhale.conklingeospatial.com/cogs/<vintage>/<path>.tif`.
- **Checks:** s36 (items = `catalog.files` = files on disk; every object passes `stac-validator` 3.10.1 in a throwaway container; every href → a file with the same size and sha256; 5 km grid footprints = the grid's; license and providers everywhere; every grid layer with a COG named; one xyz tile and one Range read per collection; no file written next to the COGs); verification mode rebuilds the catalog in `Data/_verify/public/stac` and checks the published copy is byte-identical. API test **A20** follows the links from the root to three sample items. Browser: About tab link opens the catalog; axe: no violations.

## COG downloads in the report, the PDF and the ZIP (2026-12-08, cloud-native workstream R)
- **Which rasters:** every grid layer an area result is computed from, plus the hillshade of the report map. The engine returns them as `layers_used` (AREA_ANALYSIS.md section 6): 44 variables, 236 layers in 200 COGs, plus the hillshade. The report, the ZIP and test A24 all read that list.
- **New COGs:** the engine reads the Duke standard error and 5th/95th percentiles (2010–2019), which had no COG. s31 now writes them (36 files, `duke/duke_{se,p05,p95}_2010_2019_monthMM.tif`, copied unchanged from the model files like density and CV), and s36 catalogs them: **360 COGs**, 360 STAC items (`whales` 94).
- **Report page:** a *Data downloads* section at the end (links to each full COG and its STAC item, with units, sources and license). Printed: on a new page, every COG's full address on its own line (AREA_ANALYSIS.md section 5).
- **ZIP:** `cogs/` with the COGs clipped to the area (exact cells, rasterio in the API), `DATA_LINKS.txt` with every address, a *Rasters* section in `LICENSES.txt`; links only above 50 MB (AREA_ANALYSIS.md "Data bundle").
- **Map:** under the layer note, *Download this layer (COG, month)* and *STAC item* for the grid layer and period on the map (multi-band files name the band). They come from `/api/layer_cog`, which now also returns `stac` and `band`.
- **API image:** rasterio 1.5.2 (its wheel bundles GDAL 3.12; plus `libexpat1`) for the clipping: image 404 MB. The API container mounts `Data/cogs` read-only at `/cogs`, the same path TiTiler uses. `infra/api/cogs.py` (layer → COG → STAC item) and `clip.py` are new.
- **Checks:** test A24; A8/A9 now expect `DATA_LINKS.txt` and `cogs/`; s36 checks every item is where the API links it. Browser (headless Chrome): the report printed to PDF holds the 237 COG addresses and *Sources and licenses*; the map shows the layer links; no script errors.

## Raster tile speed (2026-12-08)
- **Finding:** after the workstream C deploy Steve saw grid layers below zoom 7 take 5 s or more per month. Measured on the live site in headless Chrome, with and without the PMTiles archive (the page then falls back to Martin), in the same minutes: the start view took 3.4–8.7 s either way, and the time went to TiTiler (30–69 grid and hillshade tiles, median 1.3–1.8 s each); Martin's and the archive's vector tiles took 0.1–0.2 s. PMTiles was not the cause, and GeoParquet (workstream B) is a download format the map does not read. On the server (no network) one TiTiler tile takes 0.08 s, but 32 at once took 2.7 s: TiTiler ran one gunicorn worker (the image reads `WEB_CONCURRENCY`, default 1; our `WORKERS_PER_CORE` was never read), so it drew the tiles one after another on one of the 2 cores while the other stayed idle.
- **Changes:** TiTiler runs 2 workers (`WEB_CONCURRENCY=2` in `docker-compose.yml`, about 300 MB each). `/api/health` gives `cogs_version`, a 12-character hash of the vintage's COG files (path, size, modification time; recomputed at most once a minute), and the page adds it to every TiTiler tile URL as `v=…` (`CogTiles` in `static/tilesrc.js`). Caddy sends `public, max-age=31536000, immutable` for TiTiler tiles with a well-formed `v=` and 1 day otherwise (STAC `xyz` links, older pages): a COG rebuilt within a vintage, or newly copied to the server, changes the token and so every tile URL. A month viewed once then comes from the browser cache. Test A19 checks the token against `Data/cogs`, both cache headers, `no-store` on a missing versioned tile, and that every TiTiler URL in the page scripts carries the token; `deploy.sh` checks the year-long cache and 2 TiTiler workers on the server.
- **Second finding, the main one (measured after the TiTiler deploy, live):** a month change at low zoom took about 5 s, of which 3.2–3.4 s waited for `/api/layer_stats?…&pool=months` before the first tile was asked for. With *Compare months* (the default) the page asked for the pooled class breaks again for every month (the period was in the URL), and the API recomputed percentiles over about 500,000 cell-months each time, although the answer is the same for every month. The tiles themselves took about 1.5 s with 2 TiTiler workers. Fix: the page asks for pooled stats without a period, so its memo answers every later month; the API keeps every `layer_stats` answer in memory, keyed by the data load (current vintage and its highest `run_id`, checked at most once a minute), so the first visitor pays once per layer and API worker. On the Mac a month change went from waiting on the stats to 0.7–1.0 s; going back to a month already shown takes 0.04 s (browser cache). Test A17 checks pooled stats are the same with any or no period and when asked again. Live after the deploy (0ba394f): a month change at low zoom 1.5–1.8 s (was about 5 s), a month already shown 0.02 s, `layer_stats` 0.19 s once computed (about 5 s the first time per layer in each of the 3 API workers), the start view about 5 s, most of it TiTiler's 69 grid and hillshade tiles.
- **Next, if still too slow:** display copies of the grid COGs in Web Mercator, tiled on the map's tile grid, so TiTiler no longer reprojects every tile from the Albers grid (the download COGs stay as they are).

## PMTiles: the static overlays from one file (2026-12-08, cloud-native workstream C)
- **What:** the 21 static vector layers the dashboard and the report draw (land, state/province and country lines, EEZ, depth contours, critical habitat, SMAs, Canadian zones, Boston TSS, wind leases, ENC shipping, DMAs, 2022 proposed zones, DFO habitat, Duke footprint, survey lines, seafloor features, and the four label layers) are one PMTiles v3 archive, `Data/public/pmtiles/static_<sha8>.pmtiles` (about 30 MB, zooms 0–12; land and boundaries 0–10), served by Caddy at `/pmtiles/` with Range requests and a year's cache (the name carries the content hash). Martin keeps the OBIS and iNaturalist sightings (they change with every load) and the grid cells.
- **Built by** pipeline step **s37** (added by `run_all` after s30 or s34). Each tile is made by PostGIS with the SQL Martin runs for a table (`ST_AsMVTGeom`, extent 4096, buffer 64, clipped; every column as a property), so each layer holds exactly what Martin served. Features are in table order, the order Martin's queries return them in; it decides which of two labels of equal priority the map places, so s37 turns off plain index scans for its batched queries (QA_LOG). The layers of a tile are concatenated, tiles are gzip-compressed and identical tiles stored once. The archive is written by s37's own PMTiles writer (standard library). GDAL's PMTiles writer was tried first and dropped the main polygon of the Cape Cod Bay SMA at zoom 9 (QA_LOG), so it is not used. The build is deterministic (same database, same bytes) and takes about 6 minutes.
- **Which file the page uses:** s37 writes `infra/api/pmtiles.json` (file, sha256, size, layers, max zoom per layer). It is baked into the API image and returned by `/api/health` (`pmtiles`), so the page and the archive it names are deployed together; the server's database changes only by a restore, so the name cannot come from `catalog.files` there. `deploy.sh` stops if the named archive is missing on the Mac, or on the server with `--no-data`, and checks it by a Range request after the deploy. s37 keeps the previous archive next to the new one (pages already open keep working); older ones are moved to `_to_delete/pmtiles`.
- **Page:** `static/tilesrc.js` (loaded by the dashboard and the report, after the pinned `pmtiles@4.5.0` script with its SRI hash) registers a `pmtiles://` protocol with MapLibre. Every overlay keeps its own source, layer ids, `source-layer`, paint, filters and zoom ranges, so the map credits still follow the visible layers (workstream L), popups, presets, the map key and pick-on-map are unchanged. All those sources read the same archive: the protocol fetches each tile once and gives every source its own copy (about 600 tiles kept in memory), so the label sources no longer fetch their table a second time. Without an archive in `/api/health` every layer comes from Martin as before.
- **Martin's static views** stay in schema `tiles`, unused, until the next data reload; they are removed from `sql/03_dashboard.sql` in that reload's commit, so the change rides on the restore that happens anyway (DATABASE.md).
- **Martin's tile cache (Mac):** Martin keeps tiles in memory across a database reload, so after a local s30 it served stale tiles until restarted. s37 checks this and restarts the local Martin container when needed. On the server a restore restarts Martin anyway.
- **Checks (s37, 9 checks):** read back (every tile equals what was built), metadata (the 21 layers), GDAL's own PMTiles reader, Martin current, same as Martin (sampled tiles at zoom 0, 6 and the maximum: features, properties, areas/lengths within 1%), feature order (every tile in table order), every source feature present at the maximum zoom (74 slivers of 0–3 m that Martin drops too), the 196 regulatory polygons within one tile pixel (19.1 m) of PostGIS at zoom 12 (three NOAA ENC polygons differ from PostGIS exactly as Martin's tiles do), and no empty tiles at zoom 0 and 4. Verification mode rebuilds the archive and checks the published copy byte for byte. Test A21 checks `/api/health`, the Range request (206, no encoding, one-year cache), the header and metadata, a tile read by GDAL over HTTP against Martin's, and the pinned script on both pages.
- **Measured (2026-12-08, headless Chrome, 1440 × 900, start view at zoom 4.6):** vector tile requests 44 → 10 (40 Martin requests for the 10 static sources shown → 6 Range requests to the archive; the 4 sightings requests are unchanged). Bytes go the other way on a first visit: 271 KB from the archive against about 113 KB from Martin, because each archive tile carries all 21 layers, including the depth contours and DFO habitat that are off at the start (they are most of the 4 zoom-4 tiles). The archive is cached for a year, so turning on any other static overlay, panning back or a second visit costs no request. Popups (SMA, wind, DMA, survey, iNaturalist), the 5 presets (same rendered feature counts), map credits, pick-on-map (Cape Cod Bay SMA), the report map and the map key are the same; axe finds no violations; 7 of 12 screenshots are identical pixel for pixel and 5 differ by 1 or 2 of 255 levels in 1 to 343 pixels (overlapping semi-transparent lines drawn in another order, where Martin itself reads by index). A first build showed one real change, a label (*Gloucester* for *Cape Ann* at zoom 8.2), from feature order; fixed (QA_LOG). If the first-visit bytes matter, the off-by-default layers could go into a second archive.

