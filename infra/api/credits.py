"""Sources, licenses and credits (cloud-native plan, workstream L; Documents/DATA_SOURCES.md "License audit").

One tracked list, sources.csv (next to this file), says for every data source its license, the exact credit its terms
require, the terms URL and what it feeds. obis_datasets.csv (written by pipeline step s40c) lists each OBIS dataset's
license and citation. Everything that shows or hands out data reads these two files, so a credit is never typed twice:
  * the API (/api/sources, /api/sources/obis_datasets.csv; the files are baked into the image, so the live server needs no
    database restore when a credit changes)
  * the area engine (area_analysis.py: the Sources list, LICENSES.txt in the data ZIP)
  * pipeline step s34 (loads both into catalog.sources / catalog.obis_datasets and checks that every grid variable, tile
    view and COG maps to a source), and later STAC (s36) and GeoParquet (s38)

`feeds` holds space-separated tokens: var:<glob> (grid.layer variable), cog:<glob> (COG path under the vintage folder),
tile:<view> (schema tiles), sightings:<source group>, api:<endpoint>, and `area` (behind every area-analysis result)."""
import csv, fnmatch, os

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = 'CG'                 # the project's own derived data (CC BY 4.0)
PROJECT_NC = 'CG-SDM'          # SDM layers (CC BY-NC 4.0: trained partly on CC BY-NC OBIS datasets)
FIELDS = ['source_id', 'name', 'provider', 'license_spdx', 'license_name', 'license_url', 'terms_url', 'credit', 'short_credit',
          'doi', 'conditions', 'checked', 'feeds']


def _read(name):
    with open(os.path.join(HERE, name), newline='', encoding='utf-8') as fh:
        return list(csv.DictReader(fh))


SOURCES = _read('sources.csv')
for _s in SOURCES:
    _s['feeds'] = _s['feeds'].split()
BY_ID = {s['source_id']: s for s in SOURCES}
OBIS_DATASETS = _read('obis_datasets.csv')


def match(kind, name):
    """Source ids that feed `kind:name` (kind var, cog, tile, sightings, api), in sources.csv order."""
    out = []
    for s in SOURCES:
        for f in s['feeds']:
            k, _, pat = f.partition(':')
            if k == kind and fnmatch.fnmatchcase(name, pat):
                out.append(s['source_id']); break
    return out


AREA_IDS = [s['source_id'] for s in SOURCES if 'area' in s['feeds']]


def file_license(ids):
    """The license row of a file fed by these sources (STAC items, the COG downloads in the report and the ZIP): the project's
    own (CC BY 4.0, or CC BY-NC 4.0 for the SDM) when the project derived it; otherwise the single upstream source's license
    (the Duke model files are redistributed unchanged)."""
    if PROJECT_NC in ids: return BY_ID[PROJECT_NC]
    if PROJECT in ids: return BY_ID[PROJECT]
    up = [BY_ID[i] for i in ids]
    if len({s['license_spdx'] for s in up}) == 1: return up[0]
    raise ValueError(f'sources with different licenses and no project row: {ids}')


def obis_csv():
    """obis_datasets.csv as text (the tracked file, unchanged)."""
    with open(os.path.join(HERE, 'obis_datasets.csv'), encoding='utf-8') as fh:
        return fh.read()


def public(s):
    """A source row as the API returns it (feeds as a list)."""
    return {k: s[k] for k in FIELDS}


def line(sid):
    """One 'Sources' line: name (provider) - credit. License: name. Terms: url."""
    s = BY_ID[sid]
    return f"{s['name']} ({s['provider']}). {s['credit']} License: {s['license_name']}. Terms: {s['terms_url']}"


def licenses_txt(ids, title='North Atlantic Right Whale Exposure Explorer: data licenses'):
    """LICENSES.txt for a download: the project's license, then each source's license, credit, conditions and terms URL."""
    p, nc = BY_ID[PROJECT], BY_ID[PROJECT_NC]
    out = [title, '=' * len(title), '',
           'This download is an independent analysis by Conklin Geospatial (https://conklingeospatial.com). Not a regulatory',
           'product; not for navigation. The site and its downloads are non-commercial.', '',
           f"Derived data (results, tables, figures): {p['license_name']} ({p['license_spdx']}), {p['license_url']}",
           f"  Credit: {p['credit']}",
           f"SDM v1 suitability (in results.json and the summary): {nc['license_name']} ({nc['license_spdx']}), {nc['license_url']}",
           f"  {nc['conditions']}",
           'Sighting records keep their own licenses: OBIS datasets are CC0, CC BY or CC BY-NC (each dataset, with its citation,',
           'is listed in obis_datasets.csv); iNaturalist observations are CC0, CC BY or CC BY-NC (per observation). CC BY-NC',
           'records may be used for non-commercial purposes only. OBIS asks that every dataset used be cited.', '',
           'Sources', '-------']
    for sid in ids:
        if sid in (PROJECT, PROJECT_NC): continue
        s = BY_ID[sid]
        out += [f"{s['source_id']}  {s['name']}", f"     Provider: {s['provider']}",
                f"     License:  {s['license_name']}" + (f" ({s['license_spdx']})" if s['license_spdx'] != 'other' else ''),
                f"     Credit:   {s['credit']}"]
        if s['conditions']: out.append(f"     Notes:    {s['conditions']}")
        out += [f"     Terms:    {s['terms_url']}", '']
    return '\n'.join(out) + '\n'
