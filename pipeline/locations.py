"""Apply address-checked map points using stable transaction identities."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REVIEW = ROOT / 'location_review.csv'


def fixes(path=REVIEW):
    points = {}
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        if next(reader) != ['자치구','법정동','단지명','지번','준공연도','도로명주소','위도','경도','위치 출처']:
            raise ValueError('Unexpected coordinate review columns')
        for gu, dong, name, lot, year, road, lat, lon, source in reader:
            key = gu, dong, name, lot, int(year)
            lat, lon = float(lat), float(lon)
            if (key in points or not all(key) or not road.startswith('서울특별시 '+gu+' ')
                    or not source.startswith('https://') or not (37.4 < lat < 37.75 and 126.7 < lon < 127.2)):
                raise ValueError(f'Invalid reviewed location {key}')
            points[key] = [lat, lon]
    return points


def apply_locations(data):
    """Preserve existing IDs and prices, including the frozen backtest."""
    coords = data['coords']
    if len(coords) != len(data['apts']):
        raise ValueError('Apartment and location counts differ')
    supplemental = {tuple(r[:4]): r[4:] for r in json.loads((ROOT/'locations.json').read_text(encoding='utf8'))}
    reviewed = fixes()
    for i, apt in enumerate(data['apts']):
        coords[i] = reviewed.get(tuple(apt)) or coords[i] or supplemental.get(tuple(apt[:4]))
