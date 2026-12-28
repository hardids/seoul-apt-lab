"""Small initial layer derived from the same unfiltered sales as the price map."""
from collections import defaultdict
import gzip
import json
import re
from statistics import median


def compact(data):
    sales = defaultdict(list)
    for row in data['live']:
        if data['coords'][row[0]]:
            sales[row[0]].append(row[4])
    # Stable ties follow first occurrence in live, just like map.js.
    rows = []
    for i, prices in sorted(sales.items(), key=lambda pair: -len(pair[1])):
        gu, dong, name = data['apts'][i][:3]
        rows.append([i, data['coords'][i], median(prices), len(prices), gu, dong, name])
    centers = {}
    for feature in data['districts']['features']:
        geom = feature['geometry']
        polygons = [geom['coordinates']] if geom['type'] == 'Polygon' else geom['coordinates']
        xy = [pt for polygon in polygons for ring in polygon for pt in ring]
        centers[feature['properties']['SIG_KOR_NM']] = [
            (min(axis) + max(axis)) / 2 for axis in zip(*xy)][::-1]
    meta = data['meta']
    return dict(release=f"{meta['run']}-{meta['attempt']}", centers=centers, rows=rows)


def publish(data, dest):
    payload = compact(data)
    key = payload['release']
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', key) or not payload['rows'] or len(payload['centers']) != 25:
        raise ValueError('Invalid initial map layer')
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
    (dest / 'map-start.bin').write_bytes(gzip.compress(raw, compresslevel=6, mtime=0))
    index = dest / 'index.html'
    html = index.read_text(encoding='utf8')
    marker = '<!-- map-start -->'
    if html.count(marker) != 1:
        raise ValueError('Missing map preload location')
    link = (f'<link id="mapStart" rel="preload" href="map-start.bin?v={key}" '
            f'data-release="{key}" as="fetch" crossorigin fetchpriority="high">')
    index.write_text(html.replace(marker, link), encoding='utf8')
