exec(open('/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/rw_layout.py').read())
import csv
from qgis.PyQt.QtCore import Qt
CET = QgsCoordinateReferenceSystem("USER:100000")
SZ = PROJ + "/Data/processed/speedzones/"; RS = PROJ + "/Data/processed/risk_speed/"
sp = {int(r["month"]): r for r in csv.DictReader(open(RS + "risk_speedweighted_monthly.csv"))}
gs = {r["month"]: r for r in csv.DictReader(open(SZ + "gsl_sightings_by_zone_2015_2026.csv"))}
tot = sum(float(r["risk_speedweighted_total"]) for r in sp.values())
ins = sum(float(r["risk_speedweighted_total"]) * float(r["pct_speedweighted_risk_in_active_sma"]) / 100 for r in sp.values())
pct_in = 100 * ins / tot
lay = new_layout(
    "Fig5_speed_zones_vs_risk",
    "Figure 5. Where vessel speed limits apply compared with where strike risk and right whales are",
    "A: U.S. relative strike risk that falls outside an active Seasonal Management Area (10-knot limit). B: Canada's 2026 Gulf of St. Lawrence zones with right whale sightings",
    "NOAA Fisheries Seasonal Management Areas (50 CFR 224.105; OPR feature service); Transport Canada Interim Order, Gulf of St. Lawrence, 2026 (Canada Gazette I, 25 Apr 2026); "
    "Duke MGEL NARW density model v12.2, 2010–2019; MarineCadastre AIS transit counts and vessel tracks 2025; Vanderlaan & Taggart 2007 lethality curve; OBIS sightings; Natural Earth; U.S. Census.",
    "Projection: Albers equal-area (Duke MGEL 'CetMap_NA'), WGS84")
text(lay, "A. U.S. East Coast: annual speed-weighted risk not covered by an active SMA", 10, 26, 128, 5, size=8, bold=True)
mA = add_map(lay, 10, 32, 128, 147,   # 147 mm: longitude labels clear the colour-bar title
             CET, (-81.8, 28.6, -65.2, 45.0),
             ["U.S. Seasonal Management Areas (10 kn)", "US states gray (fig)", "Land gray (fig)", "Speed-weighted risk outside active SMAs (annual)"],
             bg="#f2f5f8", grid_deg=4)
scale_box(lay, mA, 200, 2, 'br')
colorbar(lay, "Speed-weighted risk outside active SMAs (annual)", 10, 184, 100, "Relative risk outside active SMAs (annual sum)", size=6.0, sw_h=2.8)
rect(lay, 114, 189, 6, 3.2, fill="0,0,0,0", outline="#111111", width="0.5")
text(lay, "U.S. SMA\n(label: active dates)", 121, 188, 22, 8, size=5.6)
text(lay, "B. Gulf of St. Lawrence: 2026 zones and sightings by month (2010–2026)", 145, 26, 125, 5, size=8, bold=True)
mB = add_map(lay, 145, 32, 125, 80, CET, (-66.6, 45.7, -59.2, 50.4),
             ["OBIS sightings 2010-2026 (fig)", "Canada 2026 speed zones (Transport Canada)", "Land gray (fig)"], bg="#f2f5f8", grid_deg=2)
scale_box(lay, mB, 100, 2, "bl", size=5.5, arrow=4.5)
style_override(mB, "by month")
add_legend(lay, mB, [("Canada 2026 speed zones (Transport Canada)", "Canada 2026 zones")], 145, 116.5, 74, size=5.6)
y0 = 123.1
mc = [(i, MONTH_COLORS[i - 1]) for i in range(1, 13)]
for k, (i, c) in enumerate(mc):
    rect(lay, 220 + (k % 6) * 8.3, y0 + 1.9 + (k // 6) * 5, 2.6, 2.6, fill=c, outline="#333333", width="0.1")
    lab = text(lay, MONTHS[i - 1], 223 + (k % 6) * 8.3, y0 + 1.9 + (k // 6) * 5, 6, 2.6, size=5.3)
    lab.setVAlign(Qt.AlignmentFlag.AlignVCenter)   # label centred on its swatch
text(lay, "Sighting month", 220, y0 - 2.5, 50, 4, size=6, bold=True)
def tbl(ms):
    r = "".join(f"<tr><td>{MONTHS[m - 1]}</td><td align='right'>{float(sp[m]['pct_speedweighted_risk_in_active_sma']):.0f}%</td>"
                f"<td align='right'>{(gs[str(m)]['pct_outside'] + '% (' + gs[str(m)]['sightings_gsl_2015_2026'] + ')') if str(m) in gs else 'no sightings'}</td></tr>" for m in ms)
    return ("<table cellspacing='0' cellpadding='0.6'><tr><th align='left'>Month&nbsp;</th><th align='right'>U.S. risk in<br>active SMA</th>"
            "<th align='right'>&nbsp;Gulf sightings outside<br>zones (n)</th></tr>" + r + "</table>")
html = (f"<b>Results</b> &nbsp;U.S. (risk weighted by the chance that a strike at the vessel's speed is lethal): <b>{pct_in:.0f}%</b> of the year's risk falls inside an SMA while it is active. "
        f"Of the {100 - pct_in:.0f}% outside, 29% is on Nantucket Shoals and south of Nantucket, 21% in the mid-Atlantic beyond the 20-nmi port SMAs and "
        "7% in the Boston Harbor approaches (partly a harbor-cell artifact). No U.S. SMA is active in August–October. Inside active SMAs 7–19% of large-vessel (≥65 ft) "
        "track segments exceed 10.5 kn (12–14% in the Dec–Apr peak), against 38–48% where whales occur outside them.<br>"
        "Canada: 91% of 2015–2026 Gulf sightings fall in a zone, but in October–November most fall south of the southern static zone, "
        "toward Prince Edward Island and Cabot Strait, and the static zones end on November 15.")
text(lay, html, 145, 150.5, 125, 20, size=5.8, html=True)
text(lay, tbl(range(1, 7)), 145, 172, 61, 22, size=5.4, html=True)
text(lay, tbl(range(7, 13)), 208, 172, 62, 22, size=5.4, html=True)
text(lay, "Relative indices; density 2010–19, traffic 2025. Canadian sightings follow survey effort. Map B shows all 2010–2026 sightings; the table uses 2015–2026.",
     145, 194, 125, 5, size=5.4, italic=True, color="#444444")
lay.refresh()
