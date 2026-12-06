# Data gaps and access problems (to work on)

These are places where the data we wanted was not available, could not be downloaded, or had to be rebuilt by hand. For each gap the entry gives what we used instead and how to close it. Priority reflects how much the gap affects the results or figures.

| # | Gap | Priority | Status (2026-12-06) |
|---|---|---|---|
| G1 | Pre-2007 Boston TSS has no GIS layer | High | Open (researched; digitized line in use) |
| G2 | Canadian vessel traffic: DFO service unreachable, different metric | High | **Closed** for data (DFO GeoTIFFs, s07c); metric difference remains |
| G3 | Canadian speed zones: no GIS from Transport Canada | Medium | Open (typed from the Interim Order) |
| G4 | DFO 2025 important habitat: published only as a figure | Medium | Open (digitized, unofficial) |
| G5 | No whale density for most Canadian waters | High (for any Canada-wide analysis) | Open |
| G6 | Sightings have no survey effort | Medium | Open |
| G7 | U.S. vessel traffic volume is annual only | Medium | **Done** (s18b monthly traffic) |
| G8 | Fishing gear: no vertical-line data, no bulk download | Low–Medium | Partly done (region-wide landings, s05a) |
| G9 | NOAA shoreline could not be downloaded | Low | Open |
| G10 | Manual or login-only downloads | Low (workflow) | Open |
| G11 | Region boxes for the first temperature tables were never recorded | Low (now fixed) | **Fixed** |
| G12 | Shelf feature names missing from the GEBCO gazetteer | Low | Open (hand-placed labels) |
| G13 | U.S. Dynamic Management Areas and Slow Zones not mapped | Low–Medium | Partly done (dated snapshots, s01c) |

---|---|---|
| G1 | Pre-2007 Boston TSS has no GIS layer | High |
| G2 | Canadian vessel traffic: DFO service unreachable, different metric | High |
| G3 | Canadian speed zones: no GIS from Transport Canada | Medium |
| G4 | DFO 2025 important habitat: published only as a figure | Medium |
| G5 | No whale density for most Canadian waters | High (for any Canada-wide analysis) |
| G6 | Sightings have no survey effort | Medium |
| G7 | U.S. vessel traffic volume is annual only | Medium |
| G8 | Fishing gear: no vertical-line data, no bulk download | Low–Medium |
| G9 | NOAA shoreline could not be downloaded | Low |
| G10 | Manual or login-only downloads | Low (workflow) |
| G11 | Region boxes for the first temperature tables were never recorded | Low (now fixed) |
| G12 | Shelf feature names missing from the GEBCO gazetteer | Low |
| G13 | U.S. Dynamic Management Areas and Slow Zones not mapped | Low–Medium |

---

### G1. Pre-2007 Boston Traffic Separation Scheme: no GIS layer (high)
- **Wanted:** an official shapefile or coordinate list of the Boston TSS as it was before the 1 July 2007 realignment.
- **Problem:** NOAA ENC Direct and the current 33 CFR 167.75–.77 carry only the current scheme, and no archived GIS layer turned up.
- **Used instead:**
  - The separation zone was digitized from the scanned NOAA historical chart 13267 (Dec 2004 edition, 1:80,000), georeferenced to graticule lines with RMS 2.65 m.
  - The digitized line matches the 1 nmi zone width within about 5%.
  - The eastern end runs off the chart edge and is assumed to join the current southbound leg.
- **Uncertainty:** probably tens of metres on the centreline (Hausdorff 56 m between the two digitizing methods). The bigger uncertainty is the assumed eastern continuation.
- **Research, 2026-12-05:**
  - **CFR:** the Boston TSS was only written into 33 CFR 167.75–.77 in December 2010 (75 FR 77534). The 2006 CFR has no coordinates for it.
  - **2006 U.S. proposal to the IMO (NAV 52/3):** gives the post-2007 scheme in NAD83 but not the pre-2007 scheme. It says the precautionary area (radius **5 nmi** then; 6.17 nmi in today's CFR) was unchanged in 2007.
  - **Check against the chart:** the digitized band's first full-width section is 4.45 nmi from the centre, consistent with a charted 5-nmi circle.
  - **Method unchanged:** both schemes stay clipped at 6.17 nmi so the corridors compare the same stretch of route.
  - **Remaining source for the original (1973) coordinates:** IMO *Ships' Routeing* (editions before 2007) or IMO circulars of that era. These are not free online; a library or IMO request is needed.
- **To close (original plan, superseded):**
  - The pre-2007 coordinates were expected to be in the **2006 annual edition of 33 CFR Part 167** (govinfo.gov, Code of Federal Regulations annual editions) and in the USCG rulemaking for the 2007 change (Federal Register 2006–07; IMO approval Dec 2006). Typing those coordinates would replace the digitized line with the legal one.
  - Another option is to ask NOAA Office of Coast Survey or the USCG First District for an archived ENC (US5MA*) from before July 2007.
  - Once a layer exists, compare it with the digitized line (s04 already computes Hausdorff distance and corridor overlap).

### G2. Canadian vessel traffic: DFO service unreachable and a different metric (high)
**Update 2026-12-05: CLOSED for traffic data.** open.canada.ca has DFO's monthly vessels-per-day GeoTIFFs (1 km, 2013–2025). `s07c_dfo_ais_raster.py` averages them to 5 km and s07 uses them. They agree with the earlier point samples within 1–11%. The metric difference (vessels/day vs transits) remains.
- **Wanted:** monthly AIS traffic for Canadian critical habitat and the Gulf of St. Lawrence, comparable to the U.S. transit counts.
- **Resolved (kept for the record; written before 2026-12-05):**
- **Problem:**
  - DFO's NW Atlantic Vessel Density 2025 is published only as a MapServer, with no download, so it has to be sampled point by point with `identify` (5,265 points × 12 months).
  - On 2026-12-04 the server (egisp.dfo-mpo.gc.ca), along with tc.canada.ca and notmar.gc.ca, stopped responding from this network. (Then: the re-sample with s07b was pending. Now: s07 uses the s07c rasters; the source is recorded in `critical_habitat_dfo_ais_source.txt`.)
  - The DFO metric is vessels per day, while the U.S. one is transits per 100 m cell per year. The two cannot be compared or summed across the border, and DFO has no data in U.S. Unit 2.
- **To close:**
  - ~~Re-run `s07b_dfo_ais_sample.py` when the server answers~~ (not needed since s07c).
  - ~~Look for the dataset on open.canada.ca~~ (done: D27, the GeoTIFFs).
  - For a consistent cross-border metric, MarineCadastre AIS tracks (D23) cover only U.S. waters. A common source such as Global Fishing Watch, Spire or exactEarth density, or DFO's own track data on request, would be needed.

### G3. Canadian speed zones: no GIS from Transport Canada (medium)
- **Wanted:** GIS polygons of the 2026 Gulf of St. Lawrence zones and the dates each dynamic zone was actually in force.
- **Problem:** Transport Canada publishes the zones as legal text and PDF maps. Its site and the NOTSHIP/NOTMAR notices timed out.
- **Used instead:**
  - The coordinates were typed from the Interim Order in the Canada Gazette, Part I (25 Apr 2026), and checked against the legal descriptions (zone D closes "along the coastline"; land was removed with Natural Earth).
  - Zone activations and closures during 2026 are not captured; zones are treated as in force for their seasonal window.
- **To close:**
  - Ask Transport Canada (Marine Safety, NARW program) for the shapefiles.
  - Check open.canada.ca for a "North Atlantic right whale vessel management" dataset.
  - Collect the 2026 dynamic-zone notices (NOTSHIPs) for the activation history.
  - **Annual task:** the Interim Order is reissued each spring, so the 2027 coordinates must be re-entered in `s14_speed_zones.py` and `CA_ORDER_YEAR` set in rw_config.py.

### G4. DFO 2025 important habitat: published only as a figure (medium)
- **Wanted:** GIS polygons of the important habitat and potential feeding habitat in Ratelle et al. (2025), DFO CSAS Res. Doc. 2025/059.
- **Problem:** the report publishes them only as a map figure (Fig. 33).
- **Used instead:**
  - The figure was georeferenced (residuals ≤ 0.3 km; pixel about 1.3 km) and the polygons digitized by colour.
  - They were refined to the 40–350 m isobaths, the depth band the report uses to define them.
  - Check against official Canadian critical habitat: centroids within 0.7–3.5 km.
  - The layer is labelled **unofficial** everywhere.
- **To close:**
  - Request the polygons from the authors or DFO Science (Maritimes Region).
  - Watch open.canada.ca and the DFO SARA critical habitat service. If the areas are designated under SARA, official polygons will follow.

### G5. No whale density for most Canadian waters (high for any Canada-wide analysis)
- **Wanted:** monthly density for the whole range, comparable to the Duke model.
- **Problem:** the Duke v12.2 model does not cover the Gulf of St. Lawrence and covers the Canadian basins only in August–September. Summer and fall totals therefore fall because whales leave the model area, not because the population drops.
- **Used instead:** OBIS sightings for the Gulf of St. Lawrence and the Canadian zones.
- **To close:**
  - Look for DFO or academic density and distribution models for the Gulf of St. Lawrence and Scotian Shelf (DFO CSAS 2025/059 and related papers).
  - Ask the Duke MGEL team about planned Canadian coverage.
  - The longer-term option is the planned species distribution model.

### G6. Sightings have no survey effort (medium)
- **Wanted:** sightings with the survey effort behind them, so presence can be told apart from where surveys were flown.
- **Problem:**
  - OBIS has records but no effort tracks.
  - Canadian aerial surveys only became intensive after 2015, which biases the comparison between eras.
  - 2025–26 records are sparse because of publication lag.
- **To close:**
  - Request effort-linked data from the North Atlantic Right Whale Consortium sightings database (by data request).
  - Request NOAA NEFSC aerial survey and DFO/TC surveillance effort.
  - Re-query OBIS each year (s01b tracks the record count).

### G7. U.S. vessel traffic volume is annual only (medium)
**Update 2026-12-05: DONE.** `s18b_risk_monthly_traffic.py` spreads each cell's annual transits over months by its share of the year's AIS track segments. Action-area traffic is strongly seasonal (2–3% of the year in Dec–Feb, 19% in July). With monthly traffic the action-area risk peak moves from April to May, and the annual total is about 36% lower.
- **Problem:**
  - MarineCadastre transit counts are annual, so monthly risk applies one year's traffic to every month. Speed is monthly, from the 2025 tracks.
  - Small craft without AIS are under-represented.
- **Closed by** s18b (above). The original plan was to count monthly transits from the monthly track files that s17 reads.

### G8. Fishing gear: no vertical-line data, no bulk download (low–medium)
- **Problem:**
  - Entanglement risk depends on vertical lines in the water, which are not public.
  - NOAA Fishing Footprints (landings) are available only through a MapServer (identify requests, one point at a time) and are confidentiality-filtered.
  - They cover U.S. Vessel Trip Reports (Maine to North Carolina). Canadian fixed gear (e.g. Gulf of St. Lawrence snow crab, a major entanglement concern) and U.S. Southeast gear have no equivalent here.
- **Progress (2026-12-05):** region-wide sampling done (s05a): a rendered map image marks cells with any gear, and one identify request returns all three gear types, so 53,580 requests (about 30 minutes) replaced ~540,000; coverage domain is U.S. waters (including internal waters) north of 33.85° N. No public bulk download of the 2020–2024 rasters was found (only the 2007–2012 revenue rasters on NEFSC FTP). Data request 4 drafted.
- **To close:**
  - Send data request 4 (NEFSC Social Sciences Branch: the 2020–2024 rasters as GeoTIFF).
  - Canadian gear: DFO fishing-effort or landings grids for the Gulf of St. Lawrence and Scotian Shelf, if any are public.
  - Look for the NOAA/GARFO vertical-line model outputs from the Atlantic Large Whale Take Reduction Team (Decision Support Tool), which may be available on request.

### G9. NOAA shoreline could not be downloaded (low)
- **Problem:** NOAA CUSP and the composite shoreline were not available as files for the whole area (CUSP stops at 70°W).
- **Used instead:** Natural Earth 10 m and Census 1:500k.
- **To close:** use CUSP for U.S. inshore detail if large-scale maps are needed, and the Canadian national hydro network (CanVec) for Canada.

### G10. Manual or login-only downloads (low; workflow)

| Source | What is manual |
|---|---|
| GEBCO 2026 subsets | Download baskets from the web app; no API used |
| Chart 13267 scan | Manual download |
| CSAS PDF | Manual download; figure extracted with `pdfimages` |
| GLORYS | Needs a Copernicus Marine login, stored locally in `~/.copernicusmarine` |

`s01_download_sources.py` lists each manual source with its exact settings.
- **To close:** GEBCO full grids can be downloaded directly as one global netCDF, which avoids the subset app at the cost of size. The other items stay manual.

### G11. First-run temperature region boxes were not recorded (low; fixed going forward)
- **Problem:** the regional tables from the first run used lon/lat boxes that were never written down.
- **Fix:** the boxes are now fixed in s10 and s20 and saved as `rightwhale.gpkg:temperature_regions`. The first-run Southern New England values cannot be reproduced exactly (VERIFICATION.md).

### G12. Shelf feature names missing from the GEBCO gazetteer (low)
- **Problem:** the GEBCO gazetteer has no Stellwagen Bank, Great South Channel or Nantucket Shoals.
- **Used instead:** 42 hand-placed labels (incl. 2 country labels) (`Data/raw/reference/place_labels_handplaced.csv`).
- **To close:** use names and positions from USGS GNIS (undersea features) and the Canadian Geographical Names Database.

### G13. U.S. Dynamic Management Areas and Slow Zones not mapped (low–medium)
**Update 2026-12-05:** NOAA's DMA service (NEFSC_Dynamic_Management_Areas) holds only the currently active zones, with no archive. `s01c_noaa_services.py` saves a dated snapshot each run; a daily scheduled run would build the archive. NOAA's speed-zone vessel metrics (transits and distance by speed class per SMA and month, 2008–2026) were found and fetched; they cover the mandatory zones, not the voluntary ones.
- **Problem:** these are voluntary and short-lived, so they were not attempted. Only mandatory SMAs are in the coverage analysis.
- **To close:** NOAA publishes current and historical Slow Zones (RSS and map service). An archive for 2025 would show how much risk outside SMAs fell under voluntary zones.
