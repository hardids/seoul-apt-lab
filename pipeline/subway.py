"""Nearest subway point for each apartment, computed once per published map."""
import csv
import math
from pathlib import Path

SNAPSHOT = Path(__file__).with_name('subway_stations.csv')
UPDATED = 20261212  # Seoul TOPIS OA-21232, see README.md
RADIUS_M = 6371008.8
# Operational names of lines in the source, which also uses infrastructure names.
LINES = {
    '경인선': '1호선', '경부선': '1호선', '장항선': '1호선', '일산선': '3호선',
    '진접선': '4호선', '과천선': '4호선', '안산선': '4호선', '별내선': '8호선',
    '분당선': '수인분당선', '수인선': '수인분당선', '공항철도1호선': '공항철도',
    '중앙선': '경의중앙선', '수도권 광역급행철도': 'GTX-A',
}
NAMES = {'0432': '총신대입구(이수)', '1268': '한국항공대', '2730': '자양', '9000': '운정중앙'}


def station_points(source=SNAPSHOT):
    points = {}
    seen = set()
    with source.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        if next(reader) != ['station_id', 'name', 'route', 'lat', 'lon']:
            raise ValueError('Unexpected subway columns')
        for key, name, line, lat, lon in reader:
            lat, lon = float(lat), float(lon)
            if (len(key) != 4 or not key.isdigit() or key in seen or not name or not line
                    or not (36 < lat < 39 and 126 < lon < 129)):
                raise ValueError(f'Invalid subway point {key}')
            seen.add(key)
            if key == '9006':  # GTX-A passes through Samseong without stopping. Keep line 2.
                if (name, line) != ('삼성', '수도권 광역급행철도'):
                    raise ValueError('Review GTX-A Samseong stop')
                continue
            name = NAMES.get(key, name.split('(')[0].strip())
            line = line.split('(')[0].strip()
            if line == '경원선':
                line = '경의중앙선' if '1008' <= key <= '1013' else '1호선'
            points[key] = [name if name.endswith('역') else name+'역', LINES.get(line, line), lat, lon]
    if not points:
        raise ValueError('Missing subway points')
    return points


def unit_vector(lat, lon):
    lat, lon = math.radians(lat), math.radians(lon)
    return math.cos(lat)*math.cos(lon), math.cos(lat)*math.sin(lon), math.sin(lat)


def build_subway(coords, points=None):
    points = station_points() if points is None else points
    # Chord lengths have the same ordering as arc lengths. Break exact ties by station ID.
    vectors = [(key, unit_vector(*row[2:])) for key, row in points.items()]
    nearest = []
    for position in coords:
        if not position:
            nearest.append(None)
            continue
        lat, lon = position
        if not (37 < lat < 38 and 126 < lon < 128):
            raise ValueError(f'Invalid Seoul apartment location {position}')
        origin = unit_vector(lat, lon)
        chord, key = min((math.dist(origin, v), key) for key, v in vectors)
        # ceil keeps inclusive upper limits exact: 500.01 m must fail the 500 m filter.
        meters = math.ceil(2 * RADIUS_M * math.asin(min(1, chord / 2)))
        nearest.append([key, meters])
    used = {row[0] for row in nearest if row}
    return dict(source='OA-21232', updated=UPDATED, stationPoints=len(points),
                stations={k: points[k] for k in sorted(used)}, nearest=nearest)


def coverage(data):
    nearest = data['subway']['nearest']

    def counts(ids):
        ids = set(map(int, ids))
        distances = [nearest[i][1] for i in ids if nearest[i] is not None]
        return dict(total=len(ids), mapped=len(distances), within500m=sum(d <= 500 for d in distances),
                    within1km=sum(d <= 1000 for d in distances))

    return dict(source=data['subway']['source'], updated=data['subway']['updated'],
                stationPoints=data['subway']['stationPoints'], all=counts(range(len(data['apts']))),
                live=counts(row[0] for row in data['live']), estimates=counts(data['est']))
