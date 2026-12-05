exec(open('/Users/stephenconklin/Documents/ConklinGeospatial/Projects/RightWhale/Scripts/rw_layout.py').read())
import csv
CET = P.crs()
tss = {(r["era"], r["month"]): r for r in csv.DictReader(open(PROJ + "/Data/processed/boston_tss_exposure_comparison.csv"))}
def red(era, month):
    r = tss[(era, month)]
    return float(r["whales_in_pre2007_corridor"]), float(r["whales_in_current_corridor"]), float(r["pct_reduction"])
lay = new_layout(
    "Fig4_strike_risk_and_boston_tss",
    "Figure 4. Relative vessel-strike risk in the action area and the 2007 Boston shipping-lane shift",
    "Risk index = expected whales per 5 km cell × mean annual vessel transits per cell, summed over 12 months. A relative ranking, not a strike probability",
    "Duke MGEL NARW density model v12.2, 2010–2019 and 2003–2009 eras; MarineCadastre.gov AIS Vessel Transit Counts 2025; NOAA Office of Coast Survey ENC shipping lanes; "
    "33 CFR 167.77 (current Boston TSS); NOAA chart 13267, Dec 2004 (pre-2007 TSS, digitized); BOEM wind lease outlines; NOAA Fisheries critical habitat; U.S. Census 1:500,000.",
    "Projection: Albers equal-area (Duke MGEL 'CetMap_NA'), WGS84")
bbox = (-71.45, 40.3, -68.35, 42.9)
m = add_map(lay, 10, 27, 147, 165, CET, bbox,
            ["Place names", "TSS separation-zone centerlines", "Action area (mock)", "Critical habitat outline (fig)",
             "BOEM wind lease outlines", "Shipping lanes TSS (fig)", "US states gray (fig)", "Risk annual sum"],
            bg="#f2f5f8", grid_deg=1)
add_scalebar(lay, m, 13, 182, 25, 2)
add_north(lay, m, 147, 181, size=8)
rx, rw = 163, 107
text(lay, "Inset: Boston shipping lanes before and after 2007", rx, 26, rw, 4, size=7.5, bold=True)
text(lay, "Background: April whale density, 2010–2019 mean (key below the inset)", rx, 30.2, rw, 4, size=6.2, italic=True)
ins = add_map(lay, rx, 34, rw, 64, CET, (-71.05, 41.85, -69.75, 42.55),
              ["TSS corridors outline (fig)", "Critical habitat outline (fig)",
               "US states gray (fig)", "Apr density"], bg="#ffffff")
add_scalebar(lay, ins, rx + 2, 34 + 64 - 9, 10, 2, size=5.5)
colorbar(lay, "Apr density", rx, 100, rw, "Inset: whale density, April 2010–2019 (animals per 100 km²)", size=6.0, sw_h=2.8)
y = colorbar(lay, "Risk annual sum", rx, 116, rw, "Main map: relative strike risk index (annual sum)", size=6.0, sw_h=2.8)
add_legend(lay, m, [("TSS corridors outline (fig)", "Boston shipping lanes"),
                    ("Shipping lanes TSS (fig)", "Shipping lanes and precautionary areas"),
                    ("BOEM wind lease outlines", "Offshore wind leases"),
                    ("Critical habitat outline (fig)", "Critical habitat"),
                    ("Action area (mock)", "Action area (mock)")], rx, y + 1, rw, size=6.3, cols=2)
o10, c10, p10 = red("2010-2019", "annual"); o03, c03, p03 = red("2003-2009", "annual")
_, _, pm = red("2010-2019", "3"); _, _, pa = red("2010-2019", "4")
txt = ("<b>Whales exposed in the lane corridor</b> (sum of monthly expected whales within 2.5 nmi of the lane centerline)<br>"
       f"2003–2009 whale distribution: pre-2007 lanes {o03:.1f} vs current lanes {c03:.1f} → <b>{p03:.0f}% fewer</b><br>"
       f"2010–2019 whale distribution: {o10:.1f} vs {c10:.1f} → <b>{p10:.0f}% fewer</b> (March {pm:.0f}%, April {pa:.0f}%)<br>"
       "NOAA's 2007 estimate, from 1979–2004 sightings: up to 58% lower risk to right whales.<br><br>"
       "<b>Limits</b>: density (2010–19) and traffic (2025) come from different years; harbor and canal cells score high partly because "
       "5 km cells mix dense harbor traffic with coastal density; Cape Cod Bay, Dec–May, is a single bay-wide estimate in the model. "
       "Pre-2007 lane east of 70°W assumed to continue straight to the current southbound leg.")
text(lay, txt, rx, 160, rw, 38, size=6.0, html=True)
lay.refresh()
