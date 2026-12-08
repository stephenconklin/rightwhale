# Data Sources and Inventory

All downloads 2026-12-04 unless noted. Raw files are kept exactly as received in `Data/raw/`.

| ID | Layer | Source / provider | Version / date | Format | Native CRS | License / use | Local path |
|---|---|---|---|---|---|---|---|
| D01 | NARW density, SE, CV, 5%/95% per month, eras 2003-09, 2003-19, 2010-19 | Duke MGEL, https://seamap.env.duke.edu/models/Duke/EC | v12.2 (2024-03-20); predictions same as v12 | ERDAS .img, 5 km | CetMap_NA Albers Equal Area | CC BY 4.0; cite Roberts et al. 2024 | Data/raw/duke_narw/ |
| D02 | NARW critical habitat Units 1 and 2 | NOAA Fisheries (GARFO/SERO), ArcGIS Online item 3115892b737a447abe2affa7e773701c; InPort 65383 | 81 FR 4837, effective 2016-02-26 | Shapefile | EPSG:4326 | Public; legal boundary is 50 CFR 226.203 | Data/raw/critical_habitat/ |
| D03 | Vessel speed rule Seasonal Management Areas (display copy; superseded for analysis by D21) | NOAA OCM feature service (InPort 59134) | current service | GeoJSON | EPSG:4326 | Public | Data/raw/sma/narw_sma.geojson |
| D04 | AIS Vessel Transit Counts, all vessels | MarineCadastre.gov / NOAA OCM (InPort 79556) | 2025 annual, 100 m | COG GeoTIFF, UInt32 | EPSG:3857 | For coastal and ocean planning | Data/raw/ais/ais-transit-count-2025.tif |
| D05 | NARW occurrences | OBIS API v3 (incl. NEFSC aerial surveys, DFO Maritimes) | queried 2026-12-04; 24,148 records, 1909-2026 | CSV | EPSG:4326 | Per dataset (checked 2026-12-08): 90 CC0, 15 CC BY 4.0, 35 CC BY-NC 4.0 (1,395 records), 1 none stated (8 records); list in infra/api/obis_datasets.csv | Data/raw/obis/ |
| D06 | Shipping lanes, TSS, precautionary areas, ATBAs | NOAA Office of Coast Survey ENC Direct, MarineTransportation/FeatureServer/0 | refreshed weekly; pulled 2026-12-04 | GeoJSON | EPSG:4326 | Not for navigation | Data/raw/shipping/ |
| D07 | Offshore wind lease outlines | BOEM, Wind_Lease_Boundaries__BOEM_/FeatureServer/8 | pulled 2026-12-04; 52 leases | GeoJSON | EPSG:4326 | Public domain | Data/raw/wind/ |
| D08 | Bathymetry + TID grid | GEBCO 2026 Grid via download.gebco.net subsets: N48 S22 W-82.5 E-56; N52 S47.9 W-72 E-52; range-wide N72 S15 W-103 E-10 | GEBCO_2026, 15 arc-second | GeoTIFF Int16 | EPSG:4326 | Public domain; cite GEBCO Compilation Group (2026), doi:10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa | Data/raw/gebco/ |
| D09 | Fixed-gear fishing landings (Pot-Lobster, Pot-Other, Gillnet-Sink) | NOAA NMFS Fishing Footprints via Northeast Ocean Data MapServer (OceanUses/NOAA_NMFS_Fishing_Footprints, layers 78, 83, 89) | 2020-2024 annual average, 500 m | sampled by identify: action area (s05, 2026-12-04) and region-wide (s05a, 2026-12-05: 53,580 points, all three layers per request, cells without gear found from a rendered map image; cache in Data/raw/fishing_footprints/) | EPSG:3857 | Public, confidentiality-filtered; cite DePiper 2014, Benjamin et al. 2018 | Data/processed/cumulative/ |
| D12 | Undersea feature names | GEBCO/IHO gazetteer, Undersea_Features FeatureServer | pulled 2026-12-04 | GeoJSON | EPSG:4326 | No license stated; cite "IHO-IOC GEBCO Gazetteer of Undersea Feature Names, www.gebco.net" (checked 2026-12-08) | Data/raw/gebco/ |
| D13 | Canadian NARW critical habitat (Grand Manan Basin, Roseway Basin) | Fisheries and Oceans Canada, SARA Critical Habitat 2024 (egisp.dfo-mpo.gc.ca open_data_donnees_ouvertes/dfo_sara_critical_habitat MapServer/0) | 2024 compilation; Order SOR/2017-262 | GeoJSON | EPSG:4326 | Open Government Licence - Canada | Data/raw/critical_habitat/dfo_narw_critical_habitat_2024.geojson |
| D14 | **Superseded by D27 (2026-12-05).** Canadian AIS vessel density (all vessels, monthly, vessels/day) | DFO Maritimes + Transport Canada, NW Atlantic Vessel Density 2025 MapServer | 2025 | sampled by identify | EPSG:3857 | Open Government Licence - Canada | in Data/processed/critical_habitat_monthly_whales_traffic.csv |
| D15 | Reference: land, states/provinces, international boundary | Natural Earth 10m | v5 | shp | EPSG:4326 | Public domain | Data/raw/reference |
| D15f | EEZ polygons, U.S. (contiguous) and Canada, for the fixed-gear coverage domain | Marine Regions, WFS layer MarineRegions:eez (geo.vliz.be), mrgid 8456 and 8493, clipped to 84–40 W, 20–62 N | pulled 2026-12-05 | GeoJSON | EPSG:4326 | CC-BY 4.0 (Flanders Marine Institute) | Data/raw/reference/eez_us_canada_marineregions_2026-12-05.geojson |
| D15e | State/province polygons (for map labels) | Natural Earth 10m admin_1_states_provinces (naciscdn.org) | pulled 2026-12-05 | Shapefile | EPSG:4326 | Public domain | Data/raw/reference/ne_10m_admin_1_states_provinces/ |
| D16 | Reference: U.S. states 1:500k | U.S. Census cartographic boundary cb_2024_us_state_500k | 2024 | shp | EPSG:4269 | Public domain | Data/raw/reference |
| D17 | U.S. EEZ and maritime boundaries | NOAA Office of Coast Survey, US_Maritime_Limits_Boundaries MapServer/3 | pulled 2026-12-04 | GeoJSON | EPSG:4326 | Public domain | Data/raw/reference |
| D18 | DFO 2025 NARW important habitat + potential feeding habitat (UNOFFICIAL, digitized) | Ratelle et al. 2025, DFO CSAS Res. Doc. 2025/059, Fig. 33 | report Oct 2025 | digitized polygons | EPSG:4326 source figure | Open Government Licence - Canada (report); polygons are a derivative | rightwhale.gpkg: dfo_2025_important_habitat_digitized |
| D19 | GLORYS12V1 monthly bottom temperature (bottomT) and surface potential temperature (thetao 0.5 m) | Copernicus Marine Service, GLOBAL_MULTIYEAR_PHY_001_030, dataset cmems_mod_glo_phy_my_0.083deg_P1M-m, version 202311 | 2003-2020, extended 2021-01 to 2026-09 on 2026-12-04 (series now runs to Sep 2026) | netCDF | EPSG:4326, 1/12 deg | Copernicus Marine license (free, attribution) | Data/raw/glorys/ |
| D20 | NOAA NEFSC bias-corrected bottom temperature | du Pontavice et al. 2023 (doi:10.1016/j.pocean.2022.102948), ERDDAP comet.nefsc.noaa.gov duPontavice_bottom_temp | daily 2003-2020 | netCDF | EPSG:4326, 1/12 deg | Free use, not for legal use | Data/raw/nefsc_bottom_temp/ |
| D21 | U.S. Seasonal Management Areas (speed rule, 50 CFR 224.105), with active dates | NOAA Fisheries OPR feature service Seasonal_Management_Areas/FeatureServer/3 (InPort 70994) | last edit 2026-10-27; pulled 2026-12-04; 10 areas | GeoJSON | EPSG:4326 | Public | Data/raw/speed_zones/noaa_sma_opr.geojson |
| D22 | Canada 2026 vessel speed and navigation zones, Gulf of St. Lawrence (static zones, dynamic shipping zones A-E, SMA-1/2, Shediac Valley restricted area) | Interim Order for the Protection of North Atlantic Right Whales in the Gulf of St. Lawrence, 2026, Canada Gazette Part I, 25 Apr 2026, Schedule Parts 1-4 (coordinates typed into Scripts/speed_zones.py); active dates from Transport Canada notice of 22 Apr 2026. The DFO GPX copy and tc.canada.ca time out from this network. | 2026 order | coordinates in legal text | EPSG:4326 (NAD83 assumed equal at this scale) | Open Government Licence - Canada | Data/raw/speed_zones/gazette_2026-04-25.html |
| D23 | AIS vessel tracks, monthly GeoParquet (segment geometry, vessel length, duration) | MarineCadastre / NOAA OCM, ocmgeodatastor1.blob.core.windows.net/marinecadastre/aistrack/ | 2025-01 to 2025-12 (files dated 2026-11-24); 2026-01..06 also available | GeoParquet (streamed; temporary copy deleted after each month) | EPSG:4326 | Public domain (U.S. Government information; MarineCadastre terms of use, read by hand 2026-12-08); not CC0 | not stored; results in Data/processed/ais_speed/ |
| D24 | NARW population estimate | North Atlantic Right Whale Consortium report card, released 2026-11-16 | 382 whales in 2025 (revised 389 in 2024); 24 calves in 2025-26 season, not yet in the estimate | report | - | cite NARWC 2026 | - |
| D25 | Canadian vessel-strike risk assessment, Gulf of St. Lawrence 2020-2024 | DFO CSAS Science Advisory Report 2026/047 | Sep 2026 | PDF | - | Open Government Licence - Canada | for comparison only |
| D26 | eMOLT bottom temperatures (sensors on commercial fishing gear), real-time QC'd | NOAA NEFSC / eMOLT, erddap.emolt.net/erddap/tabledap/eMOLT_RT (segment_type 3 = on bottom), tow means | 2018-10 to 2026-09; pulled 2026-12-04 | CSV | EPSG:4326 | Public; acknowledge eMOLT and participating fishermen | Data/raw/emolt/emolt_rt_bottom_tow_means_2018_2026.csv |
| D27 | DFO NW Atlantic AIS vessel density, monthly GeoTIFFs (vessels per day, 1 km, Canada Albers NAD83), 2025 | open.canada.ca record eac8e835-e7c8-450d-96b0-ff42d416c815 (TIF_for_Download_Albers_2025.zip) | 2025 | GeoTIFF | NAD83 Albers (lon0 -96) | Open Government Licence - Canada | Data/raw/dfo_ais/tif_2025/ |
| D28 | Proposed seasonal speed zones (2022 proposed rule) | NOAA OPR, Proposed_Right_Whale_Seasonal_Speed_Zones_Original/FeatureServer/8 | pulled 2026-12-05; 5 zones | GeoJSON | EPSG:4326 | Public | Data/raw/noaa_services/ |
| D29 | Active DMAs / Right Whale Slow Zones (current only) | NOAA NEFSC_Dynamic_Management_Areas/FeatureServer/0 | dated snapshots | GeoJSON | EPSG:4326 | Public | Data/raw/noaa_services/dma_slow_zones_snapshot_<date>.geojson |
| D30 | Speed-zone vessel traffic metrics per active SMA and month, by size class and speed class, Nov 2008 - Oct 2026 | NOAA OPR, North_Atlantic_Right_Whale_Active_Speed_Zone_Vessel_Traffic_Metrics_Hosted_View | pulled 2026-12-05 | tables | - | Public | Data/raw/noaa_services/speedzone_metrics/; Data/processed/speedzones/noaa_speedzone_*.csv |
| D31 | NEFSC aerial survey design (planned lines, stratum) | NOAA North_Atlantic_Right_Whale_Aerial_Survey/FeatureServer/0-1 | pulled 2026-12-05 | GeoJSON | EPSG:4326 | Public | Data/raw/noaa_services/ |
| D32 | Target-group background (re-pulled 2026-12-05 as `…_2026-12-05b` with coordinateUncertaintyInMeters; same 64,465 records): OBIS humpback, fin, minke, sei whale occurrences, 2003+, -82..-50 E, 24..52 N | OBIS API v3 (s40a_obis_targetgroup.py) | pulled 2026-12-05; 64,465 records | CSV | EPSG:4326 | CC-BY / CC0 per dataset (OBIS) | Data/raw/obis/obis_targetgroup_baleen_2026-12-05b.csv (current, `OBIS_TG_PULL`); the first pull `…_2026-12-05.csv` is kept |
| D33 | iNaturalist research-grade right whale observations (taxon 41570) | iNaturalist API v1 (s40b_inat_sightings.py) | pulled 2026-12-05; 405 records (382 with obscured public locations, ~28 km; 334 CC-licensed; 322 also in D05 via GBIF/OBIS) | CSV | EPSG:4326 | Per observation: CC0, CC-BY, CC-BY-NC (most), some all rights reserved (not shown) | Data/raw/inaturalist/inat_eubalaena_glacialis_research_2026-12-05.csv |
| D10 | Historical chart showing pre-2007 Boston TSS | NOAA Office of Coast Survey Historical Map & Chart Collection (historicalcharts.noaa.gov) | Chart 13267 Massachusetts Bay, 1:80,000, edition Dec 2004 | JPEG scan 17317 x 13859 | Mercator, NAD83 (graticule) | Public domain | Data/raw/historical_chart/13267-12-2004.jpg |
| D11 | Coastline / land for clipping and display | Natural Earth 10m land (D15) and U.S. Census 1:500k (D16); NOAA CUSP and the composite shoreline could not be downloaded as files (CUSP stops at 70W) | resolved 2026-12-04 | see D15, D16 | | | |

## License audit (checked 2026-12-08; cloud-native plan workstream L)
Every source behind something the dashboard shows or hands out was checked on the provider's own terms page. The authority is the tracked list `infra/api/sources.csv`: license (SPDX id where one exists), the exact required credit, conditions, the terms URL and what each source feeds (grid variables, COGs, tile views). Pipeline step s34 loads it into `catalog.sources` and checks that every grid variable, tile view and COG maps to an upstream source. The API serves it at `/api/sources`; the map credits, the About tab, the report, the data ZIP (`LICENSES.txt`) and later STAC and GeoParquet all read it. Step s40c writes `infra/api/obis_datasets.csv`: the license and citation of each of the 141 OBIS datasets behind the right whale records and the 313 datasets of the SDM background query (OBIS asks that every dataset used be cited).

**Decisions (Steve, 2026-12-08):**
- The project's derived data are **CC BY 4.0** (credit Conklin Geospatial), except the 8 SDM suitability layers: **CC BY-NC 4.0**. The SDM is trained partly on CC BY-NC OBIS datasets (94 of 8,112 presence records and at least 1,015 of about 18,150 background records, 2010–2019). No result changed.
- The site and its downloads are **non-commercial**. CC BY-NC sighting records (1,395 OBIS records, including Happywhale; 219 iNaturalist observations) stay on the map and in the area counts, flagged with their license.
- The one OBIS dataset without a license (BioGoMx, 8 records) is shown but never redistributed (`redistribute = no`; the GeoParquet download, workstream B, leaves it out).

**MarineCadastre (D04, D23):** the terms page (https://hub.marinecadastre.gov/pages/disclaimer) is script-rendered, so Steve read it in a browser on 2026-12-08. The data are public domain, on three conditions: don't claim them as your own or claim copyright in them, don't imply government endorsement or affiliation, and don't present modified data as official government material. The project meets all three: it credits the source, claims CC BY 4.0 only for its own derived layers, and states that it is an independent analysis, not a regulatory product.

**Not confirmed:** Happywhale's own site could not be read; its records carry the CC BY-NC 4.0 license of its OBIS datasets.

**Not served, not in the list:** D03 (superseded by D21), D11 (resolved to D15/D16), D14 (superseded by D27), D16 (U.S. Census states, used only in the QGIS project figures), D24 and D25 (reports cited for comparison).

| ID | License | Conditions | Terms checked |
|---|---|---|---|
| CG | Creative Commons Attribution 4.0 International (CC-BY-4.0) | Independent analysis; not a regulatory product; not for navigation. The SDM layers are CC BY-NC 4.0 (row CG-SDM). Sighting records keep their own licenses. | [2026-12-08](https://rightwhale.conklingeospatial.com/?tab=about) |
| CG-SDM | Creative Commons Attribution-NonCommercial 4.0 International (CC-BY-NC-4.0) | Non-commercial use only: trained partly on CC BY-NC 4.0 OBIS datasets (94 of 8,112 presence and at least 1,015 of about 18,150 background records, 2010-2019). | [2026-12-08](https://rightwhale.conklingeospatial.com/?tab=about) |
| D01 | Creative Commons Attribution 4.0 International (CC-BY-4.0) | Attribution; the provider asks that the 2024 journal publication be cited. | [2026-12-08](https://seamap.env.duke.edu/models/Duke/EC/) |
| D04 | Public domain (U.S. Government information, MarineCadastre terms of use); use constraint: for coastal and ocean planning | Data use constraint: for coastal and ocean planning. Small craft without AIS are missing. MarineCadastre terms of use (dated 1 July 2020): "The information on government servers is in the public domain, unless specifically annotated otherwise, and may be used freely by the user so long as the user does not 1) claim the information is the user’s own (e.g., by claiming copyright for an organization or the government), 2) use the information in a manner that implies an endorsement by or affiliation with the government, or 3) modify the information in content and then present it as official government material." Provided “as is”. | [2026-12-08](https://www.fisheries.noaa.gov/inport/item/79556) |
| D23 | Public domain (U.S. Government information, MarineCadastre terms of use) | MarineCadastre terms of use (dated 1 July 2020): "The information on government servers is in the public domain, unless specifically annotated otherwise, and may be used freely by the user so long as the user does not 1) claim the information is the user’s own (e.g., by claiming copyright for an organization or the government), 2) use the information in a manner that implies an endorsement by or affiliation with the government, or 3) modify the information in content and then present it as official government material." Provided “as is”. Terms read by hand in a browser (the page is script-rendered). | [2026-12-08](https://hub.marinecadastre.gov/pages/disclaimer) |
| D27 | Open Government Licence - Canada (OGL-Canada-2.0) | No official status or endorsement implied. | [2026-12-08](https://open.canada.ca/data/en/dataset/eac8e835-e7c8-450d-96b0-ff42d416c815) |
| D09 | U.S. Government work (no license stated) | Data comply with Magnuson-Stevens Act confidentiality through aggregation; values were read from the map service at 4 points per 5 km cell. | [2026-12-08](https://www.northeastoceandata.org/data-explorer/?commercial-fishing|fishing-footprints) |
| D15f | Creative Commons Attribution 4.0 International (CC-BY-4.0) | Not for legal, economic or navigational purposes. The provider asks that its products not be offered for download elsewhere: only a derived raster (gear coverage domain) is served here. | [2026-12-08](https://www.marineregions.org/disclaimer.php) |
| D07 | U.S. Government work, public information | For informational and planning purposes only. | [2026-12-08](https://www.boem.gov/renewable-energy/mapping-and-data/renewable-energy-gis-data) |
| D19 | Copernicus Marine Service licence (free, attribution) | Value-added products allowed for any purpose with this credit; provided as is. | [2026-12-08](https://marine.copernicus.eu/user-corner/service-commitments-and-licence) |
| D08 | Public domain (GEBCO terms of use: acknowledge the source) | Not for navigation or any purpose involving safety at sea; no official status or endorsement implied. | [2026-12-08](https://www.gebco.net/data-products/gridded-bathymetry/terms-of-use) |
| D12 | No license stated; citation required when used or reproduced | GEBCO's data sets are not to be used for navigation. | [2026-12-08](https://www.gebco.net/data-products/undersea-feature-names) |
| D02 | U.S. Government work (not subject to copyright in the United States) | Approximate representation, not an official record; the legal boundary is 50 CFR 226.203. Provided as is. | [2026-12-08](https://www.fisheries.noaa.gov/inport/item/65383) |
| D13 | Open Government Licence - Canada (OGL-Canada-2.0) | For general guidance only; the legal description is SOR/2017-262. | [2026-12-08](https://open.canada.ca/data/en/dataset/db177a8c-5d7d-49eb-8290-31e6a45d786c) |
| D21 | U.S. Government work (not subject to copyright in the United States) | Approximate representation, not an official record. Provided as is. | [2026-12-08](https://www.fisheries.noaa.gov/inport/item/70994) |
| D29 | U.S. Government work (not subject to copyright in the United States) | Not for navigational purposes. Voluntary zones; a dated snapshot. | [2026-12-08](https://www.arcgis.com/home/item.html?id=162316e221d544e195be8cedd89e5c5b) |
| D28 | U.S. Government work (not subject to copyright in the United States) | NOT an official record of the regulated area boundaries. The user assumes the entire risk related to use of these data. | [2026-12-08](https://www.arcgis.com/home/item.html?id=ea52b3ccef004557b4d56b4e8bd980f6) |
| D30 | U.S. Government work (not subject to copyright in the United States) | Caution is advised when interpreting the vessel traffic statistics (provider note). | [2026-12-08](https://www.arcgis.com/home/item.html?id=4345b3e869c44b99b8da78f7ca19a44c) |
| D31 | Public domain (U.S. Government work; CC0 1.0 worldwide) (CC0-1.0) | The survey design, not a comprehensive record of flights. | [2026-12-08](https://www.arcgis.com/home/item.html?id=0bc4920626c74209b6c56e7ac7eac95c) |
| D22 | Reproduction of Federal Law Order (SI/97-5): reproduce without charge or permission, with due diligence, not as an official version | Unofficial: typed from the legal text; not an official version. | [2026-12-08](https://laws-lois.justice.gc.ca/eng/regulations/SI-97-5/page-1.html) |
| D06 | Public domain (Coast Survey data: CC0 1.0) (CC0-1.0) | Not for navigation. Intended for coastal and ocean use planning. | [2026-12-08](https://www.fisheries.noaa.gov/inport/item/39986) |
| D17 | Public domain (Coast Survey data: CC0 1.0) (CC0-1.0) | Where the digital product and the paper charts differ, the paper charts take precedence. | [2026-12-08](https://nauticalcharts.noaa.gov/data/us-maritime-limits-and-boundaries.html) |
| D18 | Open Government Licence - Canada (OGL-Canada-2.0) | Unofficial: polygons traced from a report figure (about ±2 km); not DFO boundaries. No official status or endorsement implied. | [2026-12-08](https://csas-scas.dfo-mpo.gc.ca/publications-publications/d519da2d-22c7-46d9-9f86-edc0414cde07?lang=en) |
| D10 | U.S. Government work; free to download and use for commercial or educational purposes | Historical charts are not for navigation. | [2026-12-08](https://historicalcharts.noaa.gov/about.php) |
| D15 | Public domain | None (crediting is optional). | [2026-12-08](https://www.naturalearthdata.com/about/terms-of-use/) |
| D05 | Per dataset: CC0 1.0 (90 datasets), CC BY 4.0 (15), CC BY-NC 4.0 (35), none stated (1) | CC BY-NC 4.0 datasets (1,395 records, including Happywhale): non-commercial use only. One dataset (BioGoMx, 8 records) states no license: shown, not redistributed. | [2026-12-08](https://manual.obis.org/citing.html) |
| D32 | Per dataset: CC0 1.0, CC BY 4.0 or CC BY-NC 4.0 | Used only to train the SDM (background); records are not redistributed. Includes CC BY-NC datasets. | [2026-12-08](https://manual.obis.org/citing.html) |
| D33 | Per observation: CC0 1.0, CC BY 4.0, or CC BY-NC 4.0 (with -SA or -ND variants); all-rights-reserved records are not shown | CC BY-NC records (219 of 334 shown): non-commercial use only. Locations obscured by iNaturalist to about 28 km. | [2026-12-08](https://help.inaturalist.org/en/support/solutions/articles/151000175695) |
| D26 | Free use and redistribution; not intended for legal use (ERDDAP license attribute) | Comparison only (Documents/METHODS.md); not served. | [2026-12-08](https://erddap.emolt.net/erddap/info/eMOLT_RT/index.html) |
| D20 | Free use and redistribution; not intended for legal use (ERDDAP license attribute) | Cross-check only; not served. | [2026-12-08](https://comet.nefsc.noaa.gov/erddap/info/duPontavice_bottom_temp/index.html) |

## Derived data
| ID | Layer | Built from | Path |
|---|---|---|---|
| P01 | action_area | box -71.3,40.4,-68.5,42.8 | Data/processed/rightwhale.gpkg |
| P02 | Monthly expected animals in action area | D01 2010-2019 + P01 | Data/processed/action_area_monthly_abundance_2010_2019.csv |
| P03 | AIS mean transits on 5 km grid | D04 | Data/processed/ais_2025_mean_transits_5km.tif |
| P04 | Monthly + annual relative strike risk | D01 + P03 | Data/processed/risk/ ; summary Data/processed/risk_index_monthly_action_area.csv |
| P05 | Georeferenced chart 13267 (2004) | D10 | Data/processed/chart_13267_2004_georef_epsg3395.tif |
| P06 | Boston TSS centerlines and 5-nmi corridors, pre-2007 vs current | D10 + 33 CFR 167.77 | rightwhale.gpkg: boston_tss_centerlines, boston_tss_corridors |
| P07 | Boston TSS exposure comparison | D01 + P06 | Data/processed/boston_tss_exposure_comparison.csv |
| P08 | Stressor rasters (vessel, fixed gear, wind) 0-1 | D04, D09, D07 | Data/processed/cumulative/ |
| P09 | Cumulative index monthly/annual + sensitivity | D01 + P08 | Data/processed/cumulative/ |
| P10 | Depth, slope, distance to 200 m isobath (5 km); hillshade and elevation (500 m) | D08 | Data/processed/covariates/ |
| P11 | Monthly vessel speed and lethality weights on 5 km grid (segments, sum P(lethal), >=65 ft counts, >10.5 kn counts: the 10-kn rule plus a 0.5-kn margin for segment-average speeds) | D23 | Data/processed/ais_speed/ais_speed_2025_MM.tif |
| P12 | U.S. and Canadian speed-zone polygons | D21, D22 | rightwhale.gpkg: speed_zones_us_sma, speed_zones_ca_tc_2026 |
| P13 | Risk inside vs outside active SMAs; risk outside SMAs (annual) | P04 + P12 | Data/processed/speedzones/ |
| P14 | Speed-weighted relative strike risk | P04 + P11 | Data/processed/risk_speed/ |
| P15 | Uncertainty bounds for monthly whales and risk | D01 SE, 5%, 95% + P03 | Data/processed/uncertainty/ |
| P16 | Temperature trend WY2004-2026, recent change WY2021-26 vs WY2011-20, regional series; region boxes | D19 | Data/processed/temperature/*trend*, *recent_change*, regional_temperature_wy_series.csv, regional_temperature_trend.csv; rightwhale.gpkg: temperature_regions |
| P17 | GLORYS vs eMOLT in-situ comparison | D19 + D26 | Data/processed/temperature/emolt_vs_glorys_summary.csv, emolt_vs_glorys_wy_anomalies.csv |
| P18 | ISO 19115-2 metadata record (speed-weighted risk) | P14 | Documents/metadata/narw_speedweighted_strike_risk_iso19115-2.xml; schemas mirrored in Data/raw/iso_schemas/ |
| P19 | Data currency check | all sources | Documents/data_update_check_<date>.csv |
| P20 | DFO AIS 2025 sample points (5,265) and identify samples (monthly vessels/day) | D13, D01 grid, DFO AIS 2025 MapServer layers 7-18 | Data/raw/dfo_ais/dfo_ais_2025_points.csv, dfo_ais_2025_identify_samples.csv (s07a, s07b) |
| P21 | Hand-placed map labels (42 points incl. 2 country labels: name, class, scale, priority) | first-pass label layer | Data/raw/reference/place_labels_handplaced.csv -> rightwhale.gpkg:ref_places_labels (s08) |
| P22 | Chart 13267 GCPs at sub-pixel precision | D10 | Data/processed/chart_13267_2004_gcps_subpixel.csv (s04) |
| P23 | NEFSC vs GLORYS era-change cross-check | D19, D20 | Data/processed/temperature/nefsc_vs_glorys_era_change.csv (s10) |
| P24 | Project rebuild kit: QML per layer, layout templates, manifest | RightWhaleMap.qgz | RightWhaleMap/styles/ (s12; rebuilt by s13) |
| P25 | Fixed-gear landings region-wide (Maine–North Carolina) and gear coverage domain | D09 (identify sampling, cached) | Data/processed/cumulative/fishing_*_landings_lbs_2020_2024.tif, fishing_gear_coverage_domain.tif, fishing_regionwide_summary.csv (s05a) |
| P26 | Range-wide stressors (fixed references) and range-wide cumulative index | P03, P25, D07 | Data/processed/cumulative/stressor_*_rangewide_0to1.tif, cumulative_index_rangewide_*.tif, stressor_rangewide_references.csv (s05c) |
| P27 | Canadian vessel density on the 5 km grid, monthly | D27 | Data/processed/dfo_ais/dfo_ais_2025_vpd_month*.tif, _annual.tif, summary CSV (s07c) |
| P28 | Relative risk with monthly traffic | P04 + D23 | Data/processed/risk_monthly_traffic/ (s18b) |
| P29 | Water-year temperature means on the 5 km grid, WY2004–2026 | D19 | Data/processed/temperature/{bottomT,sst}_wy_mean_5km_cetmap_wy<YYYY>.tif (s20) |
| P30 | SDM v1 suitability maps, metrics, response curves, sensitivity | D05, D32, D33, P10, D19 | Data/processed/sdm/ (s40) |
| P31 | Cloud-optimized GeoTIFFs of every processed raster (dashboard tiles) | all rasters | Data/cogs/<vintage>/ (s31) |

Raw data can be checked or re-downloaded with `Scripts/pipeline/s01_download_sources.py`. The default check mode writes Data/_verify/download_check.csv; `MODE='download'` fetches missing files. Manual sources (GEBCO baskets, chart 13267 scan, CSAS PDF, GLORYS with a Copernicus login) are listed in the script with instructions.

Data we could not obtain or had to rebuild by hand (pre-2007 Boston TSS, Canadian traffic, zones and habitat, survey effort and others) are listed with next steps in DATA_GAPS.md.

## Keeping the data current
Run pipeline step s01b (`Scripts/pipeline/rw.sh --steps s01b`; formerly `Scripts/check_data_updates.py`). It checks Duke (model version), MarineCadastre (next annual transit-count file and latest monthly tracks), Copernicus (latest GLORYS month), OBIS (record count), the NOAA SMA service (last edit) and GEBCO (grid year), lists the report-only sources to check by hand (population estimate each Oct-Nov; Transport Canada interim order each April; DFO science advice), and writes `Documents/data_update_check_<date>.csv`. Each row names the scripts to re-run.

| Source | Usual release | Next expected |
|---|---|---|
| NARW population estimate (NARWC) | Oct-Nov annually | Nov 2027 (2026 estimate) |
| Transport Canada GSL interim order | April annually | Apr 2027 |
| AIS transit counts (MarineCadastre) | ~April for prior year | Apr 2027 (2026 counts) |
| GLORYS12 monthly | monthly, ~2-3 month lag | ongoing |
| GEBCO grid | annually (spring) | GEBCO 2027 |
| Duke NARW model | irregular | none announced |
| U.S. speed rule | ANPRM Mar 2026 (91 FR 10580) | proposed rule, date unknown |

## Citations
- E.U. Copernicus Marine Service Information: Global Ocean Physics Reanalysis (GLORYS12V1), GLOBAL_MULTIYEAR_PHY_001_030.
- du Pontavice H, et al. (2023) Ocean model-based covariates improve a marine fish stock assessment when observations are limited. Prog. Oceanogr. doi:10.1016/j.pocean.2022.102948.
- Record NR, et al. (2019) Rapid climate-driven circulation changes threaten conservation of endangered North Atlantic right whales. Oceanography 32(2).
- Meyer-Gutbrod EL, Greene CH, Davies KTA, Johns DG (2021) Ocean regime shift is driving collapse of the North Atlantic right whale population. Oceanography 34(3).
- Fisheries and Oceans Canada. Critical Habitat of the North Atlantic Right Whale (Eubalaena glacialis) Order, SOR/2017-262.
- Ratelle SM, Vanderlaan ASM, et al. (2025) Important Habitats of the North Atlantic Right Whale in Eastern Canadian Waters. DFO CSAS Res. Doc. 2025/059.
- Natural Earth (public domain), naturalearthdata.com.
- Roberts JJ, Yack TM, Fujioka E, Halpin PN, et al. (2024) North Atlantic right whale density surface model for the US Atlantic evaluated with passive acoustic monitoring. Mar Ecol Prog Ser. doi:10.3354/meps14547
- Roberts JJ et al. (2016) Habitat-based cetacean density models for the U.S. Atlantic and Gulf of Mexico. Sci Rep 6:22615.
- GEBCO Compilation Group (2026) GEBCO 2026 Grid. doi:10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa
- DePiper GS (2014) Statistically assessing the precision of self-reported VTR fishing locations. NOAA Tech Memo NMFS-NE-229.
- Benjamin S, Lee MY, DePiper G (2018) Visualizing fishing data as rasters. NEFSC Ref Doc 18-12.
- Vanderlaan ASM, Taggart CT (2007) Vessel collisions with whales: the probability of lethal injury based on vessel speed. Mar Mamm Sci 23(1):144-156.
- Santer BD et al. (2000) Statistical significance of trends and trend differences in layer-average atmospheric temperature time series. J Geophys Res 105(D6):7337-7356.
- NMFS (2026) Advance notice of proposed rulemaking to amend the North Atlantic Right Whale Vessel Strike Reduction Rule. 91 FR 10580, 4 Mar 2026.
- Transport Canada (2026) Interim Order for the Protection of North Atlantic Right Whales (Eubalaena glacialis) in the Gulf of St. Lawrence, 2026. Canada Gazette Part I, 25 Apr 2026.
- Garrison LP et al. (2022) Vessel strike mortality risk for North Atlantic right whales. NOAA Tech Memo NMFS-SEFSC-757.
- Halpern BS et al. (2015) Spatial and temporal changes in cumulative human impacts on the world's ocean. Nat Commun 6:7615.
- 33 CFR 167.75-167.77, In the approach to Boston, MA (75 FR 77534, Dec 13, 2010).
- NOAA/USCG (2007) Boston TSS realignment, effective 2007-07-01; projected 58% reduction in right whale strike risk.
