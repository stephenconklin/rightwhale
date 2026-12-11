"""Shared print-layout helpers for the Right Whale project (run inside QGIS).

Usage in the QGIS Python console:
    exec(open('/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/rw_layout.py').read())
"""
import os
from qgis.core import (
    QgsProject, QgsPrintLayout, QgsLayoutItemMap, QgsLayoutItemLabel, QgsLayoutItemLegend,
    QgsLayoutItemScaleBar, QgsLayoutItemPicture, QgsLayoutItemShape, QgsLayoutItemMapGrid,
    QgsLayoutPoint, QgsLayoutSize, QgsLayoutExporter, QgsReadWriteContext, QgsTextFormat,
    QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsRectangle, QgsPointXY, QgsGeometry,
    QgsFillSymbol, QgsLegendStyle, QgsUnitTypes, Qgis, QgsLayoutMeasurement,
)
from qgis.PyQt.QtGui import QColor, QFont

PROJ = "/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale"
OUT = PROJ + "/Exports/figures"
PAGE_W, PAGE_H = 279.4, 215.9          # US Letter, landscape (mm)
FONT = "Helvetica"
NORTH_SVG = "/Applications/QGIS-final-4_4_0.app/Contents/Resources/qgis/svg/arrows/NorthArrow_02.svg"
AUTHOR = "Map: Stephen Conklin, Conklin Geospatial · 11 Dec 2026 · Independent analysis, not an official NOAA or DFO product"

P = QgsProject.instance()
WGS = QgsCoordinateReferenceSystem("EPSG:4326")


def L(name):
    hits = P.mapLayersByName(name)
    if not hits:
        raise KeyError(f"layer not found: {name}")
    return hits[0]


def tf(size, bold=False, italic=False, color="#222222"):
    t = QgsTextFormat()
    f = QFont(FONT); f.setBold(bold); f.setItalic(italic)
    t.setFont(f); t.setSize(size); t.setColor(QColor(color))
    return t


def text(layout, s, x, y, w, h, size=8, bold=False, italic=False, color="#222222", halign="left", html=False):
    lab = QgsLayoutItemLabel(layout)
    lab.setText(s)
    if html:
        lab.setMode(QgsLayoutItemLabel.Mode.ModeHtml)
    lab.setTextFormat(tf(size, bold, italic, color))
    from qgis.PyQt.QtCore import Qt
    lab.setHAlign({"left": Qt.AlignmentFlag.AlignLeft, "center": Qt.AlignmentFlag.AlignHCenter,
                   "right": Qt.AlignmentFlag.AlignRight}[halign])
    lab.attemptMove(QgsLayoutPoint(x, y)); lab.attemptResize(QgsLayoutSize(w, h))
    layout.addLayoutItem(lab)
    return lab


def rect(layout, x, y, w, h, fill="#ffffff", outline="#999999", width="0.2", style="solid"):
    s = QgsLayoutItemShape(layout)
    s.setShapeType(QgsLayoutItemShape.Shape.Rectangle)
    s.setSymbol(QgsFillSymbol.createSimple({"color": fill, "outline_color": outline, "outline_width": width, "outline_style": style}))
    s.attemptMove(QgsLayoutPoint(x, y)); s.attemptResize(QgsLayoutSize(w, h))
    layout.addLayoutItem(s)
    return s


def new_layout(name, title, subtitle, sources, projection_note):
    lm = P.layoutManager()
    old = lm.layoutByName(name)
    if old:
        lm.removeLayout(old)
    lay = QgsPrintLayout(P); lay.initializeDefaults(); lay.setName(name)
    lay.pageCollection().page(0).setPageSize(QgsLayoutSize(PAGE_W, PAGE_H))
    lm.addLayout(lay)
    text(lay, title, 10, 6, PAGE_W - 20, 9, size=15, bold=True)
    text(lay, subtitle, 10, 15, PAGE_W - 20, 7, size=9.5, color="#444444")
    rect(lay, 10, 23.2, PAGE_W - 20, 0.01, fill="#666666", outline="#666666", width="0.3")
    rect(lay, 10, PAGE_H - 15.5, PAGE_W - 20, 0.01, fill="#999999", outline="#999999", width="0.2")
    text(lay, "Sources: " + sources, 10, PAGE_H - 14.5, PAGE_W - 20, 7, size=6.3, color="#444444")
    text(lay, projection_note + "   |   " + AUTHOR, 10, PAGE_H - 7, PAGE_W - 20, 4, size=6.3, color="#444444")
    return lay


def bbox_in(crs, lonmin, latmin, lonmax, latmax):
    pts = []
    n = 40
    for i in range(n + 1):
        x = lonmin + (lonmax - lonmin) * i / n
        pts += [QgsPointXY(x, latmin), QgsPointXY(x, latmax)]
        y = latmin + (latmax - latmin) * i / n
        pts += [QgsPointXY(lonmin, y), QgsPointXY(lonmax, y)]
    tr = QgsCoordinateTransform(WGS, crs, P)
    g = QgsGeometry.fromMultiPointXY(pts); g.transform(tr)
    return g.boundingBox()


def add_map(layout, x, y, w, h, crs, lonlat_bbox, layers, bg="#ffffff", grid_deg=None, frame=True):
    m = QgsLayoutItemMap(layout)
    m.attemptMove(QgsLayoutPoint(x, y)); m.attemptResize(QgsLayoutSize(w, h))
    m.setCrs(crs)
    m.setLayers([L(n) if isinstance(n, str) else n for n in layers]); m.setKeepLayerSet(True)
    m.zoomToExtent(bbox_in(crs, *lonlat_bbox))
    m.setBackgroundColor(QColor(bg))
    m.setFrameEnabled(frame); m.setFrameStrokeColor(QColor("#555555"))
    m.setFrameStrokeWidth(QgsLayoutMeasurement(0.25))
    layout.addLayoutItem(m)
    if grid_deg:
        g = QgsLayoutItemMapGrid("graticule", m)
        g.setCrs(WGS)
        g.setIntervalX(grid_deg); g.setIntervalY(grid_deg)
        g.setStyle(QgsLayoutItemMapGrid.GridStyle.Solid)
        g.setGridLineColor(QColor(120, 120, 120, 110)); g.setGridLineWidth(0.12)
        g.setAnnotationEnabled(True)
        g.setAnnotationFormat(QgsLayoutItemMapGrid.AnnotationFormat.DecimalWithSuffix)
        g.setAnnotationPrecision(0)
        g.setAnnotationTextFormat(tf(5.5, color="#555555"))
        B = QgsLayoutItemMapGrid.BorderSide
        Pz = QgsLayoutItemMapGrid.AnnotationPosition
        D = QgsLayoutItemMapGrid.DisplayMode
        for side in (B.Left, B.Right, B.Top, B.Bottom):
            g.setAnnotationPosition(Pz.OutsideMapFrame, side)
        g.setAnnotationDisplay(D.LongitudeOnly, B.Bottom); g.setAnnotationDisplay(D.LongitudeOnly, B.Top)
        g.setAnnotationDisplay(D.LatitudeOnly, B.Left); g.setAnnotationDisplay(D.HideAll, B.Right)
        g.setAnnotationDisplay(D.HideAll, B.Top)
        g.setAnnotationFrameDistance(0.8)
        m.grids().addGrid(g)
    return m


def add_legend(layout, mapitem, entries, x, y, w, title="", size=7, cols=1,
               skip_labels=("0", "p < 0.05")):
    """entries: list of (layer_name, label) top to bottom."""
    lg = QgsLayoutItemLegend(layout)
    lg.setLinkedMap(mapitem)
    lg.setAutoUpdateModel(False)
    root = lg.model().rootGroup(); root.removeAllChildren()
    from qgis.core import QgsMapLayerLegendUtils, QgsSingleSymbolRenderer
    for name, label in entries:
        lyr = L(name)
        node = root.addLayer(lyr)
        node.setUseLayerName(False); node.setName(label)
        node.setCustomProperty("legend/title-label", label)   # persisted form; setName alone is lost on save in QGIS 4.4
        if hasattr(lyr, "renderer") and isinstance(lyr.renderer(), QgsSingleSymbolRenderer):
            QgsMapLayerLegendUtils.setLegendNodeUserLabel(node, 0, label)
            lg.model().refreshLayerLegend(node)
        # drop raster band-name rows and fully transparent classes ("0", "p < 0.05")
        from qgis.PyQt.QtCore import Qt
        nodes = lg.model().layerOriginalLegendNodes(node)
        keep = []
        for i, ln in enumerate(nodes):
            t = str(ln.data(Qt.ItemDataRole.DisplayRole) or "")
            if t.startswith("Band ") or t in skip_labels:
                continue
            keep.append(i)
        if len(keep) != len(nodes):
            QgsMapLayerLegendUtils.setLegendNodeOrder(node, keep)
            lg.model().refreshLayerLegend(node)
    lg.setTitle(title)
    lg.rstyle(QgsLegendStyle.Style.Title).setTextFormat(tf(size + 1, bold=True))
    lg.rstyle(QgsLegendStyle.Style.Subgroup).setTextFormat(tf(size, bold=True))
    lg.rstyle(QgsLegendStyle.Style.SymbolLabel).setTextFormat(tf(size - 0.5))
    lg.setSymbolWidth(5); lg.setSymbolHeight(3); lg.setColumnCount(cols)
    lg.setBoxSpace(1.5); lg.setFrameEnabled(False); lg.setBackgroundEnabled(False)
    lg.setWrapString("|")
    lg.attemptMove(QgsLayoutPoint(x, y)); lg.setResizeToContents(True)
    layout.addLayoutItem(lg)
    lg.refresh(); lg.adjustBoxSize()
    if lg.rect().width() > w:
        lg.setResizeToContents(False); lg.attemptResize(QgsLayoutSize(w, lg.rect().height()))
    return lg


def add_scalebar(layout, mapitem, x, y, km_per_seg, nseg=2, size=6.5):
    s = QgsLayoutItemScaleBar(layout)
    s.setLinkedMap(mapitem); s.applyDefaultSettings()
    s.setStyle("Single Box")
    s.setUnits(Qgis.DistanceUnit.Kilometers); s.setUnitLabel("km")
    s.setUnitsPerSegment(km_per_seg); s.setNumberOfSegments(nseg); s.setNumberOfSegmentsLeft(0)
    s.setHeight(1.5); s.setTextFormat(tf(size))
    s.setBackgroundEnabled(True); s.setBackgroundColor(QColor(255, 255, 255, 220))
    s.attemptMove(QgsLayoutPoint(x, y))
    layout.addLayoutItem(s); s.update()
    return s


def add_north(layout, mapitem, x, y, size=8):
    p = QgsLayoutItemPicture(layout)
    p.setPicturePath(NORTH_SVG)
    p.setLinkedMap(mapitem)
    p.setNorthMode(QgsLayoutItemPicture.NorthMode.TrueNorth)
    p.attemptMove(QgsLayoutPoint(x, y)); p.attemptResize(QgsLayoutSize(size, size))
    layout.addLayoutItem(p)
    return p


def scale_box(layout, mapitem, km_per_seg, nseg=2, corner="bl", size=6.0, inset=2.0, pad=1.2, arrow=5.5):
    """Scale bar and a small true-north arrow together in one white box, inside a corner of the map frame.
    corner: 'bl', 'br', 'tl' or 'tr'. Returns (box, scalebar, arrow)."""
    s = QgsLayoutItemScaleBar(layout)
    s.setLinkedMap(mapitem); s.applyDefaultSettings()
    s.setStyle("Single Box")
    s.setUnits(Qgis.DistanceUnit.Kilometers); s.setUnitLabel("km")
    s.setUnitsPerSegment(km_per_seg); s.setNumberOfSegments(nseg); s.setNumberOfSegmentsLeft(0)
    s.setHeight(1.2); s.setTextFormat(tf(size)); s.setBoxContentSpace(0.4); s.setLabelBarSpace(0.8)
    s.setBackgroundEnabled(False); s.setFrameEnabled(False)
    layout.addLayoutItem(s); s.update()
    s.attemptResize(QgsLayoutSize(1, 1)); s.refreshItemSize()   # shrink to its content (the item never shrinks by itself)
    sw, sh = s.sizeWithUnits().width(), s.sizeWithUnits().height()
    bw, bh = pad + sw + pad + arrow + pad, max(sh, arrow) + 2 * pad
    mp, ms = mapitem.positionWithUnits(), mapitem.sizeWithUnits()
    x = mp.x() + inset if corner[1] == "l" else mp.x() + ms.width() - inset - bw
    y = mp.y() + inset if corner[0] == "t" else mp.y() + ms.height() - inset - bh
    box = rect(layout, x, y, bw, bh, fill="255,255,255,225", outline="#9a9a9a", width="0.15")
    box.setZValue(s.zValue() - 1)
    s.attemptMove(QgsLayoutPoint(x + pad, y + (bh - sh) / 2))
    n = QgsLayoutItemPicture(layout)
    n.setPicturePath(NORTH_SVG); n.setLinkedMap(mapitem)
    n.setNorthMode(QgsLayoutItemPicture.NorthMode.TrueNorth)
    n.attemptMove(QgsLayoutPoint(x + pad + sw + pad, y + (bh - arrow) / 2)); n.attemptResize(QgsLayoutSize(arrow, arrow))
    layout.addLayoutItem(n)
    for it in (box, s, n):
        it.setId(f"scalebox_{mapitem.id() or mapitem.displayName()}")
    return box, s, n


def export(layout, base):
    os.makedirs(OUT, exist_ok=True)
    ex = QgsLayoutExporter(layout)
    ps = QgsLayoutExporter.PdfExportSettings(); ps.dpi = 300; ps.rasterizeWholeImage = False
    r1 = ex.exportToPdf(f"{OUT}/{base}.pdf", ps)
    im = QgsLayoutExporter.ImageExportSettings(); im.dpi = 200
    r2 = ex.exportToImage(f"{OUT}/{base}.png", im)
    layout.saveAsTemplate(f"{PROJ}/RightWhaleMap/Layouts/{base}.qpt", QgsReadWriteContext())
    return r1, r2


def colorbar(layout, layer_name, x, y, w, title, size=6.3, sw_h=3.2, skip_labels=("p < 0.05",)):
    """Horizontal discrete colour bar built from a pseudocolour layer's colour-ramp items."""
    lyr = L(layer_name)
    items = [it for it in lyr.renderer().shader().rasterShaderFunction().colorRampItemList()
             if it.color.alpha() > 0 and it.label not in skip_labels]
    text(layout, title, x, y, w, 4, size=size + 0.7, bold=True)
    n = len(items); sw = w / n
    for i, it in enumerate(items):
        c = it.color
        rect(layout, x + i * sw, y + 4.5, sw, sw_h, fill=f"{c.red()},{c.green()},{c.blue()},{c.alpha()}", outline="#888888", width="0.1")
        lab = it.label if it.label else ""
        text(layout, lab, x + i * sw - 2, y + 4.5 + sw_h + 0.6, sw + 4, 7, size=size - 0.8, halign="center")
    return y + 4.5 + sw_h + 7


# --- Sightings-by-month styling (styles are stored on the layer by style_sightings.py) ---
SIGHT_LAYER = "OBIS sightings 2010-2026 (fig)"
MONTH_EXPR = 'coalesce(to_int("month"), to_int(substr("eventDate", 6, 2)))'
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTH_COLORS = ["#513b75", "#8013b5", "#c12063", "#d6223f", "#f45e17", "#ff9800",   # dashboard palette (2026-12-07):
                "#ffd32e", "#adcb67", "#6ca85d", "#1f6f2c", "#00897b", "#2572e3"]   # color-vision safe, DASHBOARD.md


def style_override(mapitem, style_name, layer_name=SIGHT_LAYER):
    """Draw one layer in a layout map with a named style, leaving the live layer untouched."""
    lyr = L(layer_name)
    xml = lyr.styleManager().style(style_name).xmlData()
    ov = dict(mapitem.layerStyleOverrides()); ov[lyr.id()] = xml
    mapitem.setKeepLayerStyles(True); mapitem.setLayerStyleOverrides(ov)


def month_counts(layer_name=SIGHT_LAYER):
    from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils
    lyr = L(layer_name); e = QgsExpression(MONTH_EXPR)
    ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(lyr))
    c = {m: 0 for m in range(1, 13)}
    for f in lyr.getFeatures():
        ctx.setFeature(f); v = e.evaluate(ctx)
        if v:
            c[int(v)] += 1
    return c


def month_wheel(layout, cx, cy, counts, title, r=14.0, dmax=7.0, label_r=None, size=5.6):
    """Circular month key: Jan at top, clockwise; dot area proportional to record count."""
    import math
    label_r = label_r or r + 8.5
    nmax = max(counts.values())
    ring = QgsLayoutItemShape(layout); ring.setShapeType(QgsLayoutItemShape.Shape.Ellipse)
    ring.setSymbol(QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#bbbbbb", "outline_width": "0.15"}))
    ring.attemptMove(QgsLayoutPoint(cx - r, cy - r)); ring.attemptResize(QgsLayoutSize(2 * r, 2 * r))
    layout.addLayoutItem(ring)
    for i in range(12):
        a = math.radians(90 - i * 30)
        n = counts.get(i + 1, 0)
        d = max(dmax * math.sqrt(n / nmax), 1.2)
        x, y = cx + r * math.cos(a), cy - r * math.sin(a)
        s = QgsLayoutItemShape(layout); s.setShapeType(QgsLayoutItemShape.Shape.Ellipse)
        s.setSymbol(QgsFillSymbol.createSimple({"color": MONTH_COLORS[i], "outline_color": "#333333", "outline_width": "0.1"}))
        s.attemptMove(QgsLayoutPoint(x - d / 2, y - d / 2)); s.attemptResize(QgsLayoutSize(d, d))
        layout.addLayoutItem(s)
        lx, ly = cx + label_r * math.cos(a), cy - label_r * math.sin(a)
        text(layout, f"{MONTHS[i]}<br>{n:,}", lx - 7, ly - 3.2, 14, 6.4, size=size, halign="center", html=True)
    text(layout, title, cx - 32, cy - label_r - 8, 64, 5, size=7, bold=True)
