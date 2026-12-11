exec(open('/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/rw_layout.py').read())
LAEA = QgsCoordinateReferenceSystem("USER:100001")
lay = new_layout(
    "Fig2_temperature_vs_density",
    "Figure 2. Bottom-water warming and the shift in right whale summer distribution",
    "Later period minus earlier period. A: sea-floor temperature, 2010–2020 vs 2003–2010. B: modeled whale density, June–August, 2010–19 vs 2003–09",
    "Copernicus Marine Service GLORYS12V1 reanalysis (GLOBAL_MULTIYEAR_PHY_001_030), water-year means Oct–Sep, 2004–2010 vs 2011–2020 (note: series through Sep 2026); "
    "Duke MGEL NARW density model v12.2 (Roberts et al. 2024), eras 2003–09 vs 2010–19; NOAA Fisheries and DFO critical habitat; eMOLT (NOAA NEFSC) bottom temperatures 2018–2026; Natural Earth.",
    "Projection: Lambert azimuthal equal-area (lat 45°N, lon 56.5°W), WGS84")
bbox = (-77.5, 35.0, -55.0, 49.5)
ref = ["Critical habitat outline (fig)", "International boundary", "Land gray (fig)"]
mw, mh, y0 = 127, 132, 33
text(lay, "A. Sea-floor temperature change (°C)", 10, 26, mw, 6, size=9, bold=True)
mA = add_map(lay, 10, y0, mw, mh, LAEA, bbox,
             ["Place names"] + ref + ["Bottom temp annual change NOT significant (p ≥ 0.05, Welch)",
                                      "Bottom temp change annual (range)"], bg="#ffffff", grid_deg=5)
text(lay, "B. Change in modeled June–August whale density (animals per 100 km²)", 142.4, 26, mw, 6, size=9, bold=True)
mB = add_map(lay, 142.4, y0, mw, mh, LAEA, bbox,
             ref + ["Density model footprint Jun-Aug (fig)", "Density change summer"], bg="#ffffff", grid_deg=5)
text(lay, "Gulf of St. Lawrence:\nnot covered by the\ndensity model", 228, 63, 40, 12, size=6.5, italic=True, color="#333333")
scale_box(lay, mA, 200, 2, 'tl'); scale_box(lay, mB, 200, 2, 'tl')
yl = y0 + mh + 3
colorbar(lay, "Bottom temp change annual (range)", 10, yl, 100, "Temperature change (°C)")
rect(lay, 114, yl + 4.5, 6, 3.2, fill="255,255,255,255", outline="#888888", width="0.1")
text(lay, "Faded = change not\nsignificant (p ≥ 0.05)", 121, yl + 3.6, 22, 8, size=5.6)
colorbar(lay, "Density change summer", 142.4, yl, 92, "Density change (animals per 100 km²)")
from qgis.core import QgsLayoutItemShape
rect(lay, 238, yl + 4.5, 6, 3.2, fill="0,0,0,0", outline="#333333", width="0.35", style="dot")
text(lay, "Model coverage\n(Jun–Aug)", 245, yl + 3.6, 25, 8, size=5.6)
rect(lay, 238, yl + 10.5, 6, 3.2, fill="0,0,0,0", outline="#d7301f", width="0.5", style="dash")
text(lay, "Critical habitat", 245, yl + 10.6, 25, 4, size=5.6)
notes = ("A: annual mean; faded cells changed by an amount not statistically different from year-to-year variation (Welch t-test on yearly means). "
         "B: white inside the dotted line = no change; areas outside it have no complete June–August model estimate. "
         "The two patterns coincide in space; this figure does not test cause (the literature links both to the copepod Calanus). "
         "<b>Since late 2023</b> cold Labrador Slope Water has returned: deep Gulf of Maine bottom water fell from 9.6 °C (Oct 2022–Sep 2023) to 7.3 °C (Oct 2025–Sep 2026), "
         "back to 2004–2010 levels (GLORYS12 through Sep 2026; eMOLT bottom sensors on fishing gear show an even larger drop). Panel A compares the two density eras; it does not describe current conditions.")
text(lay, notes, 10, yl + 16, 260, 11, size=6, color="#333333", html=True)
lay.refresh()
