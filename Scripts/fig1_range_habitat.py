exec(open('/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/rw_layout.py').read())
LAEA = QgsCoordinateReferenceSystem("USER:100001")
lay = new_layout(
    "Fig1_range_habitat",
    "Figure 1. North Atlantic right whale protected and important habitat, U.S. and Canada",
    "Legally designated critical habitat (U.S. ESA 2016; Canada SARA 2017) compared with Canada's 2025 science-based important habitat, with recent sightings for context",
    "NOAA Fisheries critical habitat (81 FR 4837, 2016); Fisheries and Oceans Canada SARA critical habitat (SOR/2017-262); "
    "Ratelle et al. 2025, DFO CSAS Res. Doc. 2025/059, Fig. 33 (digitized here); OBIS sightings 2010–2026 (accessed 4 Dec 2026); "
    "GEBCO 2026 Grid; Natural Earth; NOAA U.S. maritime limits; population: North Atlantic Right Whale Consortium 2026 report card.",
    "Projection: Lambert azimuthal equal-area (lat 45°N, lon 56.5°W), WGS84")
layers = ["Place names", "U.S. EEZ / maritime boundary", "International boundary", "State / province lines",
          "Right whale critical habitat (U.S. + Canada)", "OBIS sightings 2010-2026 (fig)",
          "DFO 2025 important habitat (isobath-refined, unofficial)", "Land (Natural Earth 10m)",
          "GEBCO 2026 hillshade range-wide (1 km)", "GEBCO 2026 elevation range-wide (1 km)"]
m = add_map(lay, 10, 26, 190, 167,   # 167 mm: longitude labels clear the sources rule
            LAEA, (-82, 25, -42, 56), layers, grid_deg=5)
lx = 205
add_legend(lay, m, [
    ("Right whale critical habitat (U.S. + Canada)", "Critical habitat (legally designated)"),
    ("DFO 2025 important habitat (isobath-refined, unofficial)", "Canada 2025 science advice (digitized, unofficial)"),
    ("U.S. EEZ / maritime boundary", "U.S. EEZ boundary")], lx, 26, 64, title="Legend", size=7)
facts = ("<b>Population</b>: about 382 whales in 2025 (NARW Consortium, Nov 2026); 24 calves born in the 2025–26 season<br><br>"
         "<b>Designated critical habitat (area)</b><br>"
         "U.S. Unit 1, NE foraging: 73,170 km²<br>U.S. Unit 2, SE calving: 28,980 km²<br>"
         "Canada, Grand Manan Basin: 740 km²<br>Canada, Roseway Basin: 3,310 km²<br><br>"
         "<b>Canada 2025 science advice (not designated)</b><br>"
         "Important habitat: ~278,000 km²<br>Potential feeding habitat: ~184,000 km²<br><br>"
         "<b>Reading this map</b><br>Dot color shows month of record. Sightings reflect where surveys were flown as well as where whales are; "
         "survey effort in the Gulf of St. Lawrence rose sharply after 2015.<br><br>"
         "Canada 2025 areas were traced from a report figure and clipped to the 40–350 m depth band "
         "the report describes; positional uncertainty about ±2 km. Shown for context only.")
text(lay, facts, lx, 123, 64, 74, size=6.8, html=True)
style_override(m, "by month")
mc = month_counts()
month_wheel(lay, lx + 32, 98, mc, f"Sightings 2010–2026 by month (n = {sum(mc.values()):,})", r=11, dmax=5.5, label_r=18)
text(lay, "Dot area<br>∝ records", lx + 22, 98 - 3.5, 20, 7, size=5.6, italic=True, color="#555555", halign="center", html=True)
scale_box(lay, m, 250, 2, 'br')
lay.refresh()
