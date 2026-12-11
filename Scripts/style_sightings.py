"""Named styles for the OBIS sightings layer (run inside QGIS).
Styles: 'context', 'by month', 'by season', 'by year'. Layouts pick one with style_override()."""
from qgis.core import (QgsProject, QgsMarkerSymbol, QgsSingleSymbolRenderer, QgsCategorizedSymbolRenderer,
                       QgsRendererCategory, QgsGraduatedSymbolRenderer, QgsRendererRange)
from qgis.PyQt.QtGui import QColor

P = QgsProject.instance()
LAYER = "OBIS sightings 2010-2026 (fig)"
MONTH_EXPR = 'coalesce(to_int("month"), to_int(substr("eventDate", 6, 2)))'
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
# cyclic, season-anchored: winter purples/blues, spring magenta-red, summer orange-yellow, fall green-teal
MONTH_COLORS = ["#513b75", "#8013b5", "#c12063", "#d6223f", "#f45e17", "#ff9800",   # dashboard palette (2026-12-07):
                "#ffd32e", "#adcb67", "#6ca85d", "#1f6f2c", "#00897b", "#2572e3"]   # color-vision safe, DASHBOARD.md
SEASONS = [("Winter (Dec–Feb)", (12, 1, 2), "#2c7bb6"), ("Spring (Mar–May)", (3, 4, 5), "#d7191c"),
           ("Summer (Jun–Aug)", (6, 7, 8), "#fdae61"), ("Fall (Sep–Nov)", (9, 10, 11), "#1a9641")]


def dot(color, size=1.0, alpha=225, outline="0,0,0,110"):
    c = QColor(color)
    return QgsMarkerSymbol.createSimple({"name": "circle", "size": str(size), "color": f"{c.red()},{c.green()},{c.blue()},{alpha}",
                                         "outline_color": outline, "outline_width": "0.06"})


def build(lyr, counts):
    sm = lyr.styleManager()
    existing = set(sm.styles())
    def save(name):
        if name in existing:
            sm.removeStyle(name)  # never the current style: current stays 'default'
        sm.addStyleFromLayer(name)
    # context
    lyr.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple(
        {"name": "circle", "size": "0.55", "color": "25,25,25,95", "outline_style": "no"})))
    save("context")
    # by month: rarest months drawn last (on top) so they are not hidden
    order = sorted(range(12), key=lambda i: -counts.get(i + 1, 0))
    level = {i: lvl for lvl, i in enumerate(order)}
    cats = []
    for i in range(12):
        sym = dot(MONTH_COLORS[i]); sym.symbolLayer(0).setRenderingPass(level[i])
        cats.append(QgsRendererCategory(i + 1, sym, f"{MONTHS[i]} (n={counts.get(i + 1, 0):,})"))
    r = QgsCategorizedSymbolRenderer(MONTH_EXPR, cats); r.setUsingSymbolLevels(True)
    lyr.setRenderer(r)
    save("by month")
    # by season
    sc = []
    for label, ms, col in SEASONS:
        n = sum(counts.get(m, 0) for m in ms)
        sc.append(QgsRendererCategory(label.split(" ")[0], dot(col, 1.0), f"{label} (n={n:,})"))
    season_expr = (f"CASE WHEN {MONTH_EXPR} IN (12,1,2) THEN 'Winter' WHEN {MONTH_EXPR} IN (3,4,5) THEN 'Spring' "
                   f"WHEN {MONTH_EXPR} IN (6,7,8) THEN 'Summer' ELSE 'Fall' END")
    lyr.setRenderer(QgsCategorizedSymbolRenderer(season_expr, sc))
    save("by season")
    # by year (sequential, viridis-like)
    yc = ["#440154", "#3b528b", "#21918c", "#5ec962", "#fde725"]
    ranges = [(2010, 2012), (2013, 2015), (2016, 2018), (2019, 2021), (2022, 2026)]
    rr = [QgsRendererRange(a - 0.5, b + 0.5, dot(c, 1.0), f"{a}–{b}") for (a, b), c in zip(ranges, yc)]
    lyr.setRenderer(QgsGraduatedSymbolRenderer('to_int("date_year")', rr))
    save("by year")
    # leave the live layer drawing the context style (current style stays 'default')
    lyr.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple(
        {"name": "circle", "size": "0.55", "color": "25,25,25,95", "outline_style": "no"})))


def style_override(mapitem, style_name, layer_name=LAYER):
    lyr = P.mapLayersByName(layer_name)[0]
    xml = lyr.styleManager().style(style_name).xmlData()
    ov = dict(mapitem.layerStyleOverrides()); ov[lyr.id()] = xml
    mapitem.setKeepLayerStyles(True); mapitem.setLayerStyleOverrides(ov)


if __name__ == "__main__" or True:
    import csv
    counts = {}
    for row in csv.DictReader(open("/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Data/raw/obis/obis_eubalaena_glacialis_2026-12-04.csv")):
        try:
            if int(float(row["date_year"] or 0)) < 2010:
                continue
        except ValueError:
            continue
        m = row["month"].strip() if row["month"] else ""
        m = int(float(m)) if m else int(row["eventDate"][5:7])
        counts[m] = counts.get(m, 0) + 1
    SIGHT_COUNTS = counts
    build(P.mapLayersByName(LAYER)[0], counts)
