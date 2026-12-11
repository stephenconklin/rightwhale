"""One-off conversion, part 2: s17 (AIS speed, standalone), s23 (ISO metadata), s01b (data update check); writes s22 (figure export)."""
import os
exec(open('_make_s14_s21.py').read().split('\nconv(')[0])   # reuse HDR and conv()

conv('ais_speed_monthly.py', 's17_ais_speed_monthly.py',
     'Monthly vessel speed from AIS tracks. STANDALONE: run in the background with QGIS Python (see docstring below); not part of run_all.', [
    ("YEAR = int(sys.argv[1]) if len(sys.argv) > 1 else 2025",
     "exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rw_config.py')).read())   # AIS_YEAR\n"
     "YEAR = int(sys.argv[1]) if len(sys.argv) > 1 else AIS_YEAR", 1)])

conv('make_iso_metadata.py', 's23_iso_metadata.py', 'ISO 19115-2 record for the speed-weighted risk product (needs lxml).', [
    ("PROJ = os.environ.get('RW_PROJ', os.path.expanduser('~/mnt/RightWhale'))\nOUT = PROJ + '/Documents/metadata/narw_speedweighted_strike_risk_iso19115-2.xml'",
     "PROJ = os.environ.get('RW_PROJ', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale')\n"
     "OUT = PROJ + ('/Data/_verify/metadata/' if os.environ.get('RW_VERIFY') == '1' else '/Documents/metadata/') + 'narw_speedweighted_strike_risk_iso19115-2.xml'\n"
     "os.makedirs(os.path.dirname(OUT), exist_ok=True)", 1)])

conv('check_data_updates.py', 's01b_check_data_updates.py', 'Check every source for a newer release than the versions in rw_config.py.', [
    ("PROJ = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale'\n",
     "PROJ = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale'\n"
     "exec(open(PROJ + '/Scripts/pipeline/rw_config.py').read())   # versions currently used\n", 1),
    ("yr = 2025", "yr = AIS_YEAR", 1),
    ("'24,148 records (2026-12-04)'", "f'{OBIS_RECORDS:,} records ({OBIS_PULL})'", 1),
    ("(tot > 24148)", "(tot > OBIS_RECORDS)", 1)])
s = open('pipeline/s01b_check_data_updates.py').read()
n = s.count("'2026-09'"); s = s.replace("'2026-09'", 'GLORYS_EXT_END'); print('GLORYS_EXT_END replacements', n)
open('pipeline/s01b_check_data_updates.py', 'w').write(s)

open('pipeline/s22_export_figures.py', 'w').write('''"""Step 22. Export every print layout of the open project (PDF 300 dpi + PNG 200 dpi).
Real mode: Exports/figures/. Verification mode: Data/_verify/figures/, and each PNG is compared pixel by pixel with the one
in Exports/figures (share of pixels differing by more than 30/255), results to Data/_verify/verification_results.csv.
The layouts themselves are built by the authoring scripts Scripts/fig1..fig5 (run those only when a figure design changes)."""
PIPE = '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline'
exec(open(PIPE + '/rw_common.py').read())
import csv, time
from qgis.core import QgsProject, QgsLayoutExporter
OUTF = PROJ + ('/Data/_verify/figures' if VERIFY else '/Exports/figures'); os.makedirs(OUTF, exist_ok=True)
lays = QgsProject.instance().layoutManager().layouts()
if not lays: raise RuntimeError('no layouts: open RightWhaleMap.qgz first (rw.sh does this)')
res = []
for lo in lays:
    ex = QgsLayoutExporter(lo)
    ps = QgsLayoutExporter.PdfExportSettings(); ps.dpi = 300
    ims = QgsLayoutExporter.ImageExportSettings(); ims.dpi = 200
    r1 = ex.exportToPdf(f'{OUTF}/{lo.name()}.pdf', ps); r2 = ex.exportToImage(f'{OUTF}/{lo.name()}.png', ims)
    log(lo.name(), 'pdf', r1, 'png', r2)
    if r1 != 0 or r2 != 0: res.append(['FAIL', lo.name(), f'export result pdf={r1} png={r2}']); continue
    old = f'{PROJ}/Exports/figures/{lo.name()}.png'
    if VERIFY and os.path.exists(old):
        a = gdal.Open(old).ReadAsArray().astype(int); b = gdal.Open(f'{OUTF}/{lo.name()}.png').ReadAsArray().astype(int)
        if a.shape != b.shape: res.append(['DIFF', lo.name(), f'size {b.shape} vs {a.shape}']); continue
        frac = float((abs(a[:3] - b[:3]).max(0) > 30).mean())
        st = 'PASS' if frac < 0.001 else 'CLOSE' if frac < 0.01 else 'DIFF'
        res.append([st, lo.name(), f'share of pixels differing >30/255: {frac:.5f}'])
for st, n, d in res: print(f'{st:5s} figure {n}: {d}')
if res:
    with open(PROJ + '/Data/_verify/verification_results.csv', 'a', newline='') as fh:
        csv.writer(fh).writerows([[time.strftime('%Y-%m-%d %H:%M'), 's22', 'figure:' + n, st, d] for st, n, d in res])
''')
print('wrote s22_export_figures.py')
