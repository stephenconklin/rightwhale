"""Step 23. ISO 19115-2 record for the speed-weighted risk product (needs lxml).
(moved from Scripts/make_iso_metadata.py on 2026-12-05; reads data versions from rw_config.py and honours RW_VERIFY)
Write an ISO 19115-2 (gmi/gmd, NOAA InPort-style) metadata record for the speed-weighted relative strike-risk product.
Run as pipeline step s23 (run_all), or: python3 s23_iso_metadata.py (needs lxml and GDAL). Data versions come from rw_config.py,
the grid size and corners from the risk raster, and every number in the abstract and the data-quality reports from the
project CSVs, so the record stays in step with the data (code review PIPE-23). RW_PROJ overrides the project folder
(default: the Mac path below)."""
import csv, datetime, os, math
from lxml import etree as ET
from osgeo import gdal, osr

PROJ = os.environ.get('RW_PROJ', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale')
OUT = PROJ + ('/Data/_verify/metadata/' if os.environ.get('RW_VERIFY') == '1' else '/Documents/metadata/') + 'narw_speedweighted_strike_risk_iso19115-2.xml'
os.makedirs(os.path.dirname(OUT), exist_ok=True)
exec(open(PROJ + '/Scripts/pipeline/rw_config.py').read())     # DUKE_VERSION, AIS_YEAR, ...
_r = gdal.Open(PROJ + '/Data/processed/risk_speed/risk_speedweighted_annual_sum.tif')
GT_, NCOL, NROW, WKT_GRID = _r.GetGeoTransform(), _r.RasterXSize, _r.RasterYSize, _r.GetProjection(); _r = None
NS = {'gmi': 'http://www.isotc211.org/2005/gmi', 'gmd': 'http://www.isotc211.org/2005/gmd',
      'gco': 'http://www.isotc211.org/2005/gco', 'gml': 'http://www.opengis.net/gml/3.2',
      'gmx': 'http://www.isotc211.org/2005/gmx', 'xlink': 'http://www.w3.org/1999/xlink',
      'xsi': 'http://www.w3.org/2001/XMLSchema-instance'}
CL = 'https://data.noaa.gov/resources/iso19139/schema/resources/Codelist/gmxCodelists.xml#'


def q(t):
    p, n = t.split(':')
    return '{%s}%s' % (NS[p], n)


def E(parent, tag, text=None, attrs=None):
    e = ET.SubElement(parent, q(tag), {(q(k) if ':' in k else k): v for k, v in (attrs or {}).items()})
    if text is not None:
        e.text = str(text)
    return e


def cs(parent, tag, text):
    E(E(parent, tag), 'gco:CharacterString', text)


def code(parent, tag, listname, value):
    E(E(parent, tag), 'gmd:' + listname, value, {'codeList': CL + listname, 'codeListValue': value})


def date(parent, d, typ):
    cd = E(E(parent, 'gmd:date'), 'gmd:CI_Date')
    E(E(cd, 'gmd:date'), 'gco:Date', d)
    code(cd, 'gmd:dateType', 'CI_DateTypeCode', typ)


def party(parent, tag, name, org, role, url=None):
    rp = E(E(parent, tag), 'gmd:CI_ResponsibleParty')
    if name:
        cs(rp, 'gmd:individualName', name)
    cs(rp, 'gmd:organisationName', org)
    if url:
        ci = E(E(rp, 'gmd:contactInfo'), 'gmd:CI_Contact')
        E(E(E(E(ci, 'gmd:onlineResource'), 'gmd:CI_OnlineResource'), 'gmd:linkage'), 'gmd:URL', url)
    code(rp, 'gmd:role', 'CI_RoleCode', role)


def citation(parent, tag, title, d, dtype='publication', org=None, url=None):
    c = E(E(parent, tag), 'gmd:CI_Citation')
    cs(c, 'gmd:title', title)
    date(c, d, dtype)
    if org:
        party(c, 'gmd:citedResponsibleParty', None, org, 'originator', url=url)
    return c


def rd(p):
    return list(csv.DictReader(open(PROJ + p)))


sp = rd('/Data/processed/risk_speed/risk_speedweighted_monthly.csv')
unc = [r for r in rd('/Data/processed/uncertainty/monthly_abundance_and_risk_uncertainty_2010_2019.csv') if r['region'] == 'model domain']
aa = {int(r['month']): float(r['expected_animals_mean']) for r in rd('/Data/processed/action_area_monthly_abundance_2010_2019.csv')}
n_speed = sum(os.path.exists(PROJ + f'/Data/processed/ais_speed/ais_speed_{AIS_YEAR}_{m:02d}.tif') for m in range(1, 13))
STAMP = datetime.date.fromtimestamp(os.path.getmtime(PROJ + '/Data/processed/risk_speed/risk_speedweighted_monthly.csv')).isoformat()
# bounding box of the grid in lon/lat (edges densified)
_s = osr.SpatialReference(); _s.ImportFromWkt(WKT_GRID); _w = osr.SpatialReference(); _w.ImportFromEPSG(4326)
for _x in (_s, _w): _x.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
_ct = osr.CoordinateTransformation(_s, _w)
_edge = [(GT_[0] + GT_[1] * NCOL * i / 50, GT_[3] + GT_[5] * NROW * j) for i in range(51) for j in (0, 1)] + \
        [(GT_[0] + GT_[1] * NCOL * i, GT_[3] + GT_[5] * NROW * j / 50) for i in (0, 1) for j in range(51)]
_ll = [_ct.TransformPoint(x, y)[:2] for x, y in _edge]
BBOX = (min(p[0] for p in _ll), max(p[0] for p in _ll), min(p[1] for p in _ll), max(p[1] for p in _ll))
PL = lambda v: 1 / (1 + math.exp(-(-4.89 + 0.41 * v)))
tot = sum(float(r['risk_speedweighted_total']) for r in sp)
ins = sum(float(r['risk_speedweighted_total']) * float(r['pct_speedweighted_risk_in_active_sma']) / 100 for r in sp)
peak = max(sp, key=lambda r: float(r['risk_speedweighted_total']))
MONS = 'January February March April May June July August September October November December'.split()
TODAY = datetime.date.today().isoformat()

root = ET.Element(q('gmi:MI_Metadata'), nsmap=NS)
root.set(q('xsi:schemaLocation'), 'http://www.isotc211.org/2005/gmi https://data.noaa.gov/resources/iso19139/schema.xsd')
cs(root, 'gmd:fileIdentifier', f'conklingeospatial.rightwhale.narw_speedweighted_strike_risk_{AIS_YEAR}')
code(root, 'gmd:language', 'LanguageCode', 'eng')
code(root, 'gmd:characterSet', 'MD_CharacterSetCode', 'utf8')
code(root, 'gmd:hierarchyLevel', 'MD_ScopeCode', 'dataset')
party(root, 'gmd:contact', 'Stephen Conklin', 'Conklin Geospatial', 'pointOfContact', url='https://conklingeospatial.com')
E(E(root, 'gmd:dateStamp'), 'gco:Date', TODAY)
cs(root, 'gmd:metadataStandardName', 'ISO 19115-2 Geographic Information - Metadata - Part 2: Extensions for Imagery and Gridded Data')
cs(root, 'gmd:metadataStandardVersion', 'ISO 19115-2:2009(E)')

# --- spatial representation: the Duke 5 km grid (size and corners from the raster) ---
gr = E(E(root, 'gmd:spatialRepresentationInfo'), 'gmd:MD_Georectified')
E(E(gr, 'gmd:numberOfDimensions'), 'gco:Integer', 2)
for name, size in (('column', NCOL), ('row', NROW)):
    dm = E(E(gr, 'gmd:axisDimensionProperties'), 'gmd:MD_Dimension')
    code(dm, 'gmd:dimensionName', 'MD_DimensionNameTypeCode', name)
    E(E(dm, 'gmd:dimensionSize'), 'gco:Integer', size)
    E(E(dm, 'gmd:resolution'), 'gco:Measure', abs(GT_[1]), {'uom': 'm'})
code(gr, 'gmd:cellGeometry', 'MD_CellGeometryCode', 'area')
E(E(gr, 'gmd:transformationParameterAvailability'), 'gco:Boolean', 'true')
E(E(gr, 'gmd:checkPointAvailability'), 'gco:Boolean', 'false')
for gid, (x, y) in (('ul', (GT_[0], GT_[3])), ('lr', (GT_[0] + NCOL * GT_[1], GT_[3] + NROW * GT_[5]))):
    pt = E(E(gr, 'gmd:cornerPoints'), 'gml:Point', None, {'gml:id': 'corner_' + gid})
    E(pt, 'gml:pos', f'{x} {y}')
E(E(gr, 'gmd:pointInPixel'), 'gmd:MD_PixelOrientationCode', 'upperLeft')  # enumeration, not a codelist

# --- reference system: custom Albers (no EPSG code), given as WKT2 ---
WKT = ('PROJCRS["CetMap_NA (Duke MGEL Albers Equal Area)",BASEGEOGCRS["WGS 84",DATUM["World Geodetic System 1984",'
       'ELLIPSOID["WGS 84",6378137,298.257223563]]],CONVERSION["Albers",METHOD["Albers Equal Area",ID["EPSG",9822]],'
       'PARAMETER["Latitude of false origin",34],PARAMETER["Longitude of false origin",-78],'
       'PARAMETER["Latitude of 1st standard parallel",27.3333333333333],PARAMETER["Latitude of 2nd standard parallel",40.6666666666667],'
       'PARAMETER["Easting at false origin",0],PARAMETER["Northing at false origin",0]],CS[Cartesian,2],'
       'AXIS["(E)",east],AXIS["(N)",north],UNIT["metre",1]]')
rid = E(E(E(E(root, 'gmd:referenceSystemInfo'), 'gmd:MD_ReferenceSystem'), 'gmd:referenceSystemIdentifier'), 'gmd:RS_Identifier')
cs(rid, 'gmd:code', WKT)
cs(rid, 'gmd:codeSpace', 'OGC WKT2:2019')

# --- identification ---
di = E(E(root, 'gmd:identificationInfo'), 'gmd:MD_DataIdentification')
c = E(E(di, 'gmd:citation'), 'gmd:CI_Citation')
cs(c, 'gmd:title', 'North Atlantic right whale relative vessel-strike risk index, speed-weighted, U.S. Atlantic, '
                   f'5 km monthly (2010-2019 whale density x {AIS_YEAR} vessel traffic)')
cs(c, 'gmd:alternateTitle', 'NARW speed-weighted strike risk (North Atlantic Right Whale Exposure Explorer, product P14)')
date(c, TODAY, 'creation')
party(c, 'gmd:citedResponsibleParty', 'Stephen Conklin', 'Conklin Geospatial', 'originator', url='https://conklingeospatial.com')
cs(c, 'gmd:otherCitationDetails', 'Practice analysis prepared for a job presentation (GIS support, NOAA Fisheries Office of '
                                  'Protected Resources). Not an official NOAA or DFO product.')
abstract = (
    'Monthly and annual relative index of the risk that a vessel strike on a North Atlantic right whale (Eubalaena glacialis) '
    f'is lethal, on the 5 km grid of the Duke University Marine Geospatial Ecology Lab right whale density model (v{DUKE_VERSION}). '
    'For each cell and month: expected whales (density x 25 km2 / 100, 2010-2019 era) x mean annual vessel transits '
    f'(MarineCadastre AIS Vessel Transit Counts {AIS_YEAR}, all vessels, averaged from 100 m to 5 km) x mean probability that a strike '
    f'would be lethal at the speeds observed in that cell and month (MarineCadastre AIS vessel tracks {AIS_YEAR}; Vanderlaan and '
    'Taggart 2007, logit P = -4.89 + 0.41 x speed in knots). '
    f'Annual total {tot:,.0f} index units; peak month {MONS[int(peak["month"]) - 1]}. '
    f'{100 * ins / tot:.0f}% of the annual speed-weighted risk falls inside a U.S. Seasonal Management Area while it is active '
    '(50 CFR 224.105). The index ranks places and months; it is not a strike probability or a mortality estimate.')
cs(di, 'gmd:abstract', abstract)
cs(di, 'gmd:purpose', 'Show where and when right whales, vessel traffic and vessel speed overlap, and how that overlap '
                      'relates to existing speed-restriction zones, as a screening layer for ESA section 7-style analyses.')
code(di, 'gmd:status', 'MD_ProgressCode', 'completed')
party(di, 'gmd:pointOfContact', 'Stephen Conklin', 'Conklin Geospatial', 'pointOfContact', url='https://conklingeospatial.com')
mi = E(E(di, 'gmd:resourceMaintenance'), 'gmd:MD_MaintenanceInformation')
code(mi, 'gmd:maintenanceAndUpdateFrequency', 'MD_MaintenanceFrequencyCode', 'asNeeded')
cs(mi, 'gmd:maintenanceNote', 'Check sources with pipeline step s01b_check_data_updates; rebuild when a new AIS year (about April), '
                              'a new Duke model version or new speed-zone rules are released.')
for kws, ktype in ((['North Atlantic right whale', 'Eubalaena glacialis', 'vessel strike', 'ship strike', 'vessel speed',
                     'Seasonal Management Area', 'AIS', 'relative risk', 'Endangered Species Act', 'protected resources'], 'theme'),
                   (['Gulf of Maine', 'Cape Cod Bay', 'Nantucket Shoals', 'Great South Channel', 'Southern New England',
                     'Mid-Atlantic Bight', 'South Atlantic Bight', 'U.S. Atlantic'], 'place')):
    k = E(E(di, 'gmd:descriptiveKeywords'), 'gmd:MD_Keywords')
    for kw in kws:
        cs(k, 'gmd:keyword', kw)
    code(k, 'gmd:type', 'MD_KeywordTypeCode', ktype)
lc = E(E(di, 'gmd:resourceConstraints'), 'gmd:MD_LegalConstraints')
cs(lc, 'gmd:useLimitation', 'Relative index for screening and display only. Not for navigation, enforcement or take '
                            f'estimation. Whale density (2010-2019) and traffic ({AIS_YEAR}) are from different years; harbor and '
                            'canal cells score high partly because 5 km cells mix harbor traffic with coastal density. '
                            'The Gulf of St. Lawrence is outside the density model.')
code(lc, 'gmd:useConstraints', 'MD_RestrictionCode', 'otherRestrictions')
cs(lc, 'gmd:otherConstraints', 'Derived from CC BY 4.0 (Duke MGEL) and public-domain / CC0 (NOAA) sources; cite Roberts et '
                               'al. 2024 and MarineCadastre.gov. Derived product shared under CC BY 4.0.')
code(di, 'gmd:spatialRepresentationType', 'MD_SpatialRepresentationTypeCode', 'grid')
E(E(E(E(di, 'gmd:spatialResolution'), 'gmd:MD_Resolution'), 'gmd:distance'), 'gco:Distance', 5000, {'uom': 'm'})
code(di, 'gmd:language', 'LanguageCode', 'eng')
for t in ('biota', 'oceans', 'transportation'):
    E(E(di, 'gmd:topicCategory'), 'gmd:MD_TopicCategoryCode', t)
ex = E(E(di, 'gmd:extent'), 'gmd:EX_Extent')
cs(ex, 'gmd:description', 'Duke MGEL U.S. Atlantic model domain (Florida to the Gulf of Maine and the western Scotian Shelf)')
bb = E(E(ex, 'gmd:geographicElement'), 'gmd:EX_GeographicBoundingBox')
for t, v in (('westBoundLongitude', round(BBOX[0], 2)), ('eastBoundLongitude', round(BBOX[1], 2)), ('southBoundLatitude', round(BBOX[2], 2)), ('northBoundLatitude', round(BBOX[3], 2))):
    E(E(bb, 'gmd:' + t), 'gco:Decimal', v)
for gid, desc, b, e in (('density_era', 'Whale density: Duke 2010-2019 era (Oct 2010 - Sep 2020), monthly climatology', '2010-10-01', '2020-09-30'),
                        ('traffic_year', f'Vessel traffic and speed: calendar year {AIS_YEAR}', f'{AIS_YEAR}-01-01', f'{AIS_YEAR}-12-31')):
    tp = E(E(E(E(ex, 'gmd:temporalElement'), 'gmd:EX_TemporalExtent'), 'gmd:extent'), 'gml:TimePeriod', None, {'gml:id': gid})
    E(tp, 'gml:description', desc)
    E(tp, 'gml:beginPosition', b)
    E(tp, 'gml:endPosition', e)

# --- content ---
ci = E(E(root, 'gmd:contentInfo'), 'gmd:MD_CoverageDescription')
E(E(ci, 'gmd:attributeDescription'), 'gco:RecordType', 'relative strike-risk index (unitless)')
code(ci, 'gmd:contentType', 'MD_CoverageContentTypeCode', 'modelResult')
band = E(E(ci, 'gmd:dimension'), 'gmd:MD_Band')
cs(band, 'gmd:descriptor', 'Expected whales per 5 km cell x mean AIS transits x mean P(lethal | strike). '
                           'NoData = -9999 (outside the density model); 0 = no modeled whales or no traffic.')

# --- distribution ---
dist = E(E(root, 'gmd:distributionInfo'), 'gmd:MD_Distribution')
fm = E(E(dist, 'gmd:distributionFormat'), 'gmd:MD_Format')
cs(fm, 'gmd:name', 'GeoTIFF (Float32, DEFLATE); CSV')
cs(fm, 'gmd:version', 'GDAL 3.13')
to = E(E(dist, 'gmd:transferOptions'), 'gmd:MD_DigitalTransferOptions')
for f, d in (('Data/processed/risk_speed/risk_speedweighted_month01.tif ... risk_speedweighted_month12.tif', 'Monthly speed-weighted risk (12 files)'),
             ('Data/processed/risk_speed/risk_speedweighted_annual_sum.tif', 'Annual sum (only cells modeled in all 12 months; each monthly file has every cell modeled that month)'),
             ('Data/processed/risk_speed/risk_speedweighted_outside_active_sma_annual.tif', 'Annual risk not covered by an active U.S. SMA'),
             ('Data/processed/risk_speed/risk_speedweighted_monthly.csv', 'Monthly totals, share inside active SMAs, share of fast large vessels')):
    ol = E(E(to, 'gmd:onLine'), 'gmd:CI_OnlineResource')
    E(E(ol, 'gmd:linkage'), 'gmd:URL', f)
    cs(ol, 'gmd:description', d)

# --- data quality and lineage ---
dq = E(E(root, 'gmd:dataQualityInfo'), 'gmd:DQ_DataQuality')
code(E(E(dq, 'gmd:scope'), 'gmd:DQ_Scope'), 'gmd:level', 'MD_ScopeCode', 'dataset')
_fast_in = [float(r['pct_ge65ft_segments_over_10kn_inside_active_sma']) for r in sp if float(r['pct_risk_in_active_sma']) > 0]
_pl = [float(r['mean_plethal_domain']) for r in sp]
_ci = [float(r['cv_pct_if_cells_independent']) for r in unc]; _cc = [float(r['cv_pct_if_cells_fully_correlated']) for r in unc]
_tot = {int(r['month']): float(r['risk_index_total']) for r in sp}
for name, result in (
        ('Monthly totals', f'Unweighted monthly model risk totals (risk_index): Jan {_tot[1]:,.1f}; Apr {_tot[4]:,.1f}. Action-area expected whales in April {aa[4]:.1f}.'),
        ('Lethality curve', f'Logit -4.89 + 0.41 v gives P = {PL(8.6):.2f} at 8.6 kn, {PL(11.8):.2f} at 11.8 kn and {PL(15):.2f} at 15 kn (Vanderlaan and Taggart 2007 anchor points 0.21, 0.50, 0.79).'),
        ('AIS speed plausibility', f'Vessels >= 65 ft over 10.5 kn (10-kn rule + 0.5 kn margin for segment-average speeds) inside active SMAs: '
                                   f'{min(_fast_in):.0f}-{max(_fast_in):.0f}% by month; domain mean P(lethal) {min(_pl):.2f}-{max(_pl):.2f} by month.'),
        ('Density uncertainty', f'Duke per-cell SE and 5th/95th percentiles give a model-domain CV between about {min(_ci):.0f}-{max(_ci):.0f}% (cells independent) '
                                f'and {min(_cc):.0f}-{max(_cc):.0f}% (cells fully correlated) by month; the true value lies between. Traffic and speed uncertainty are not quantified.'),
        ('Completeness', f'{n_speed} of 12 months of {AIS_YEAR} AIS track speeds present; {len(sp)} monthly rows in the speed-weighted risk table. The Gulf of St. Lawrence is outside the density model.')):
    rep = E(E(dq, 'gmd:report'), 'gmd:DQ_QuantitativeAttributeAccuracy')
    cs(rep, 'gmd:nameOfMeasure', name)
    cr = E(E(rep, 'gmd:result'), 'gmd:DQ_ConformanceResult')
    citation(cr, 'gmd:specification', 'Project QA log (Documents/QA_LOG.md)', TODAY, 'revision')
    cs(cr, 'gmd:explanation', result)
    E(E(cr, 'gmd:pass'), 'gco:Boolean', 'true' if not (name == 'Completeness' and (n_speed < 12 or len(sp) < 12)) else 'false')
li = E(E(dq, 'gmd:lineage'), 'gmd:LI_Lineage')
cs(li, 'gmd:statement', 'Built in QGIS 4.4 (PyQGIS, GDAL 3.13, NumPy) on the native Duke 5 km grid, so whale density is never '
                        'resampled. Full processing log: Documents/METHODS.md; pipeline in Scripts/pipeline/.')
for desc in (
        f'AIS Vessel Transit Counts {AIS_YEAR} (100 m, EPSG:3857) averaged to the 5 km grid (mean, not sum, because Web Mercator cells are about 73 m on the ground at 42 N).',
        'Monthly relative risk = Duke 2010-2019 monthly density / 100 x 25 x mean transits.',
        f'AIS vessel-track segments {AIS_YEAR} (monthly GeoParquet): speed = segment length (Albers) / duration; segments under 1 kn or over 35 kn dropped; densified to 500 m and counted once per 5 km cell; P(lethal) summed per cell (pipeline step s17_ais_speed_monthly).',
        'Speed-weighted risk = monthly risk x mean P(lethal) per cell, using the monthly domain mean where a cell has no track segments (pipeline step s18_risk_speed_weighted).',
        'U.S. SMAs rasterized at 500 m to cell fractions and weighted by the fraction of each month they are active (pipeline step s15_speed_zone_coverage).'):
    ps = E(E(li, 'gmd:processStep'), 'gmd:LI_ProcessStep')
    cs(ps, 'gmd:description', desc)
    E(E(ps, 'gmd:dateTime'), 'gco:DateTime', STAMP + 'T00:00:00')
for desc, title, d, org, url in (   # source publication dates: update with the source (not in rw_config)
        ('Whale density', f'Duke MGEL North Atlantic right whale density model v{DUKE_VERSION} (Roberts et al. 2024, Mar Ecol Prog Ser 732:167-192, doi:10.3354/meps14547)', '2024-03-20', 'Duke University Marine Geospatial Ecology Lab', 'https://seamap.env.duke.edu/models/Duke/EC'),
        ('Vessel transits', f'AIS Vessel Transit Counts {AIS_YEAR} (InPort 79556)', '2026-04-01', 'NOAA Office for Coastal Management / MarineCadastre.gov', 'https://marinecadastre.gov/data'),
        ('Vessel speed', f'AIS Vessel Tracks {AIS_YEAR}, monthly GeoParquet (InPort 79504)', '2026-11-24', 'NOAA Office for Coastal Management / MarineCadastre.gov', 'https://ocmgeodatastor1.blob.core.windows.net/marinecadastre/aistrack/index-aistrack.html'),
        ('Speed-restriction zones', 'North Atlantic Right Whale Seasonal Management Areas (InPort 70994; 50 CFR 224.105)', '2026-10-27', 'NOAA Fisheries Office of Protected Resources', 'https://www.fisheries.noaa.gov/inport/item/70994'),
        ('Lethality curve', 'Vanderlaan ASM, Taggart CT (2007) Vessel collisions with whales: the probability of lethal injury based on vessel speed. Mar Mamm Sci 23(1):144-156', '2007-01-01', 'Vanderlaan and Taggart', None)):
    src = E(E(li, 'gmd:source'), 'gmd:LI_Source')
    cs(src, 'gmd:description', desc)
    citation(src, 'gmd:sourceCitation', title, d, org=org, url=url)

os.makedirs(os.path.dirname(OUT), exist_ok=True)
ET.ElementTree(root).write(OUT, xml_declaration=True, encoding='UTF-8', pretty_print=True)
print('written', OUT, os.path.getsize(OUT), 'bytes')
