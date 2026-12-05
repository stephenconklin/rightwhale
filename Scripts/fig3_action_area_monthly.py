exec(open('/Users/stephenconklin/Documents/ConklinGeospatial/Projects/RightWhale/Scripts/rw_layout.py').read())
import csv
CET = P.crs()
LAEA = QgsCoordinateReferenceSystem("USER:100001")
rows = {int(r["month"]): r for r in csv.DictReader(open(PROJ + "/Data/processed/action_area_monthly_abundance_2010_2019.csv"))}
lay = new_layout(
    "Fig3_action_area_monthly_density",
    "Figure 3. Right whale density by month in the mock action area",
    "Massachusetts Bay to Southern New England. Modeled mean density, 2010–2019, and expected number of whales in the action area each month",
    "Duke MGEL NARW density model v12.2 (Roberts et al. 2024), 2010–2019 era, 5 km grid; NOAA Fisheries and DFO critical habitat; "
    "U.S. Census cartographic boundaries 1:500,000 (2024); action area defined for this exercise.",
    "Projection: Albers equal-area (Duke MGEL 'CetMap_NA': lat 34°N, lon 78°W, parallels 27.33°N and 40.67°N), WGS84")
months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
bbox = (-71.45, 40.3, -68.35, 42.9)
w, h, gx, gy, x0, y0 = 50, 55, 3, 3, 10, 27
first = None
for i, mo in enumerate(months):
    r, c = divmod(i, 4)
    x, y = x0 + c * (w + gx), y0 + r * (h + gy)
    m = add_map(lay, x, y, w, h, CET, bbox,
                ["Critical habitat outline (fig)", "Action area (mock)", "US states gray (fig)", f"{mo} density"], bg="#ffffff")
    first = first or m
    n = float(rows[i + 1]["expected_animals_mean"])
    rect(lay, x + 0.8, y + 0.8, 24, 5.6, fill="255,255,255,225", outline="#bbbbbb", width="0.1")
    text(lay, f"<b>{mo}</b> · {n:,.0f} whales", x + 1.6, y + 1.4, 23, 5, size=7, html=True)
add_scalebar(lay, first, x0 + 2, y0 + h - 9, 50, 1, size=5.5)
add_north(lay, first, x0 + w - 7, y0 + h - 9, size=6)
# right column
rx, rw = 223, 47
add_legend(lay, first, [("Jan density", "Density (animals / 100 km²)")], rx, y0, rw, size=6.8)
add_legend(lay, first, [("Action area (mock)", "Action area (mock)"),
                        ("Critical habitat outline (fig)", "Critical habitat (U.S. Unit 1)")], rx, y0 + 58, rw, size=6.8)
peak = max(rows.values(), key=lambda r: float(r["expected_animals_mean"]))
note = ("<b>Expected whales</b> = sum of density × cell area (25 km²) over the action area, from the 2010–2019 monthly means.<br><br>"
        f"Peak: {months[int(peak['month'])-1]}, {float(peak['expected_animals_mean']):,.0f} whales "
        f"({float(peak['pct_of_model_total']):.0f}% of all whales in the model area that month). "
        "January–May the area holds 55–71% of the modeled total.<br><br>"
        "Cape Cod Bay, December–May, is a single bay-wide survey estimate in the model (Ganley et al. 2019; Center for Coastal Studies), so it appears as one uniform block.<br><br>"
        "Model area covers U.S. waters and part of Canada; whales in the Gulf of St. Lawrence are not counted.")
text(lay, note, rx, y0 + 74, rw, 64, size=6.0, html=True)
loc = add_map(lay, rx, 150, rw, 42, LAEA, (-82, 26, -55, 50),
              ["Action area (mock)", "Critical habitat outline (fig)", "Land gray (fig)"], bg="#eef3f7")
text(lay, "Location", rx, 145.5, rw, 4, size=6.8, bold=True)
lay.refresh()
