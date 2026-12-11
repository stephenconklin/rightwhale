"""Step 22. Export every print layout of the open project (PDF 300 dpi + PNG 200 dpi).
Real mode: Exports/figures/. Verification mode: Data/_verify/figures/, and each PNG is compared pixel by pixel with the one
in Exports/figures (share of pixels differing by more than 30/255), results to Data/_verify/verification_results.csv.
The layouts themselves are built by the authoring scripts Scripts/fig1..fig5 (run those only when a figure design changes)."""
PIPE = globals().get('PIPE') or __import__('os').environ.get('RW_PIPE', '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/pipeline')   # run_all passes PIPE (PIPE-14)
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
