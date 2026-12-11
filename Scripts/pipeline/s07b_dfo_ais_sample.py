"""Step 07b (plain Python 3, no QGIS needed; run in the background):
    python3 s07b_dfo_ais_sample.py <project folder>
Reads Data/raw/dfo_ais/dfo_ais_2025_points.csv and asks the DFO MapServer identify operation for the 12 monthly
'All Vessel Types' layers (ids 7-18, vessels per day) at each point. Resumable: points already in the output are skipped.
Service: egisp.dfo-mpo.gc.ca .../open_data_donnees_ouvertes/nw_atlantic_vessel_density_2025_ais_densite_des_navires_nw_atlantique_2025_sia/MapServer
Output: Data/raw/dfo_ais/dfo_ais_2025_identify_samples.csv (one row per point; m01..m12 empty where the layer has no data)."""
import csv, json, os, subprocess, sys, time
PROJ = sys.argv[1] if len(sys.argv) > 1 else '/Users/stephenconklin/Documents/ConklinGeospatial/Projects/GITHub/RightWhale'
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rw_config.py')).read())   # DFO_AIS_* and F()
SVC = DFO_AIS_SERVICE
PTS = PROJ + '/Data/raw/' + F('dfo_points')
OUT = PROJ + '/Data/raw/' + F('dfo_samples')
LAYERS = DFO_AIS_LAYERS   # Jan..Dec of DFO_AIS_YEAR


def identify(lon, lat):
    u = (f'{SVC}/identify?geometry={lon},{lat}&geometryType=esriGeometryPoint&sr=4326&layers=all:{",".join(map(str, LAYERS))}'
         f'&tolerance=0&mapExtent={lon - 0.5},{lat - 0.5},{lon + 0.5},{lat + 0.5}&imageDisplay=400,400,96&returnGeometry=false&f=json')
    for a in range(5):
        r = subprocess.run(['curl', '-sS', '-g', '-L', '--compressed', '--max-time', '60', u], capture_output=True)
        try:
            res = json.loads(r.stdout.decode('utf-8', 'replace'))['results']
            vals = {}
            for x in res:
                at = x['attributes']
                v = at.get('Pixel Value', at.get('Stretch.Pixel Value'))   # field name differs between service versions
                try: vals[x['layerId']] = float(v)
                except (TypeError, ValueError): pass
            if len(vals) < len(LAYERS):           # a partial answer is retried, never saved as blanks (PIPE-20)
                raise ValueError(f'{len(vals)} of {len(LAYERS)} layers answered')
            return [vals[l] for l in LAYERS]
        except Exception:
            time.sleep(3 * (a + 1))
    raise IOError(f'identify failed at {lon},{lat}')


pts = list(csv.DictReader(open(PTS)))
done = set()
if os.path.exists(OUT):
    done = {(r['unit'], r['row'], r['col'], r['pt']) for r in csv.DictReader(open(OUT))}
new = not os.path.exists(OUT)
with open(OUT, 'a', newline='') as fh:
    w = csv.writer(fh)
    if new: w.writerow(['unit', 'row', 'col', 'pt', 'cell_fraction', 'lon', 'lat'] + [f'm{m:02d}' for m in range(1, 13)])
    for i, p in enumerate(pts):
        if (p['unit'], p['row'], p['col'], p['pt']) in done: continue
        w.writerow([p[k] for k in ('unit', 'row', 'col', 'pt', 'cell_fraction', 'lon', 'lat')] + identify(float(p['lon']), float(p['lat']))); fh.flush()
        if i % 250 == 0: print(time.strftime('%H:%M:%S'), i, '/', len(pts), flush=True)
print('done', flush=True)
