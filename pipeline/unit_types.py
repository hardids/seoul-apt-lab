"""Display-only housing types from reviewed notices. No network in a daily build."""
import argparse
import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from unicodedata import normalize
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
# Public DATA.GO.KR files. Pair each list of notices with its own details file.
FILES = {
    '아파트': ('15101046', '15101047'),
    '도시형생활주택': ('15128104', '15128171'),
    '무순위·재공급': ('15128105', '15128172'),
}
LABEL = re.compile(r'[0-9A-Za-z가-힣-]{1,18}')
IDENTITY = ('자치구', '법정동', '단지명', '지번', '준공연도')
REFERENCE_FIELDS = (*IDENTITY, '전용면적', '타입', '구분', '자료ID', '자료명', '출처URL')
REFERENCE_KINDS = {'공급형 참고', '평형 안내', '평면도 참고'}


def read_csv(path):
    raw = path.read_bytes()
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('cp949')
    return csv.DictReader(text.splitlines(keepends=True))


def identity(row):
    return (*[row[field] for field in IDENTITY[:-1]], int(row['준공연도']))


def read_links(path=HERE / 'unit_links.csv'):
    links = {}
    for row in read_csv(path):
        key = identity(row)
        refs = row['공고번호'].split()
        if (key in links or not all(key) or not refs or len(set(refs)) != len(refs)
                or any(not re.fullmatch(r'[0-9]{10}', r) for r in refs)):
            raise ValueError(f'Invalid or duplicate unit link for {key}')
        links[key] = refs
    return links


def parse_unit(row, kind):
    if kind == '도시형생활주택':
        sqm, label = row['전용면적(제곱미터)'].strip(), row['타입'].strip()
    else:
        # The leading number in the full housing code is the private area.
        # The separate supply area column includes common areas. Never join on it.
        code = row['주택형' if kind == '아파트' else '모델타입'].strip()
        m = re.fullmatch(r'([0-9]+\.[0-9]{1,4})\s*([A-Za-z0-9-]*)', code)
        if not m:
            raise ValueError(f'Unrecognized housing code {code}')
        sqm, suffix = m.groups()
        label = str(int(Decimal(sqm))) + suffix
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]{1,4})?', sqm) or not LABEL.fullmatch(label):
        raise ValueError(f'Invalid type {sqm} {label}')
    return format(Decimal(sqm), '.4f'), label


def import_data(directory, links):
    """Manual refresh only. Never assign a complex to a notice by a fuzzy name."""
    wanted = {ref: key[0] for key, refs in links.items() for ref in refs if ref.isdigit()}
    catalog = {}
    for kind, (base, detail) in FILES.items():
        ids = {}
        for row in read_csv(directory / (base + '.csv')):
            ref = row['공고번호']
            if ref not in wanted:
                continue
            if kind == '도시형생활주택' and row['주택상세구분코드명'] != kind:
                raise ValueError(f'Non-sale or non-residential notice {ref}')
            address = normalize('NFKC', row['공급위치']).strip()
            if ref in catalog or not address.startswith('서울') or wanted[ref] not in address:
                raise ValueError(f'Check address for {ref}')
            ids[(row['주택관리번호'], ref)] = ref
            title = normalize('NFKC', row['주택명']).strip()
            catalog[ref] = dict(kind=kind, title=title, district=wanted[ref], units=[])
        for row in read_csv(directory / (detail + '.csv')):
            ref = ids.get((row['주택관리번호'], row['공고번호']))
            if ref:
                catalog[ref]['units'].append(parse_unit(row, kind))
    if wanted.keys() != catalog.keys():
        raise ValueError(f'Missing notices {wanted.keys() - catalog.keys()}')
    for ref, entry in catalog.items():
        if not entry['units']:
            raise ValueError(f'No housing types for {ref}')
        entry['units'] = sorted(set(entry['units']), key=lambda item: (Decimal(item[0]), item[1]))
    return catalog


def add_references(links, catalog, path=HERE / 'unit_references.csv'):
    """Read reviewed private areas. Do not infer an official type from a supply label."""
    owners = {}
    rows = read_csv(path)
    if tuple(rows.fieldnames or ()) != REFERENCE_FIELDS:
        raise ValueError('Unexpected reference columns')
    for row in rows:
        key = identity(row)
        ref, kind = row['자료ID'], row['구분']
        title, url = row['자료명'], row['출처URL']
        parsed = urlsplit(url)
        area, label = row['전용면적'], row['타입']
        if (not all(key) or not re.fullmatch(r'ref-[a-z0-9-]+', ref) or kind not in REFERENCE_KINDS
                or parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
                or not title.strip() or not re.fullmatch(r'[0-9]+(?:\.[0-9]{1,3})?', area)
                or not LABEL.fullmatch(label)):
            raise ValueError(f'Invalid reference {ref} for {key}')
        if ref not in owners:
            if ref in catalog:
                raise ValueError(f'Duplicate reference {ref}')
            owners[ref] = key
            catalog[ref] = dict(kind=kind, title=title, district=key[0], url=url, units=[])
            links.setdefault(key, []).append(ref)
        item = catalog[ref]
        unit = (format(Decimal(area), '.4f'), label)
        if (owners[ref] != key or (item['kind'], item['title'], item['url']) != (kind, title, url)
                or unit in item['units']):
            raise ValueError(f'Conflicting or duplicate row in {ref}')
        item['units'].append(unit)


def add_existing(links, catalog, path=HERE / 'unit_existing.json'):
    """Reviewed older developments. Store the identity check once for all exact areas."""
    homes = json.loads(path.read_text(encoding='utf8'))
    for home in homes:
        key = tuple(home['apt'])
        code, ref = home['code'], home['id']
        gu, dong, name, lot, year = key
        if (not all(key) or not isinstance(year, int) or year >= 2020
                or not re.fullmatch(r'[0-9]+', code)
                or not re.fullmatch(r'ref-old-' + code + r'(-[0-9]+)?', ref)
                or ref in catalog or not home['name'].strip()):
            raise ValueError(f'Invalid existing complex {key}')
        units = set()
        for area, label in home['units']:
            if (not re.fullmatch(r'\d{1,3}\.\d{2}', area)
                    or not re.fullmatch(r'[0-9]{1,3}[A-Z0-9-]{0,6}', label)
                    or (area, label) in units):
                raise ValueError(f'Invalid or duplicate area in {ref}')
            units.add((area, label))
        evidence = home['check']
        if year != home['year']:
            raise ValueError(f'Completion year mismatch in {ref}')
        if evidence == 'lot':
            if lot != home['lot']:
                raise ValueError(f'Lot mismatch in {ref}')
            note = '지번과 준공연도 일치'
        elif evidence == 'road':
            if not home['road'] or home['road'] != home['officialRoad']:
                raise ValueError(f'Road mismatch in {ref}')
            note = '도로명주소와 준공연도 일치'
        elif evidence == 'count':
            if (not home['households'] or home['households'] != home['officialHouseholds']
                    or len({x[0] for x in units}) < 2):
                raise ValueError(f'Insufficient evidence in {ref}')
            note = (f"대표 지번이 달라 준공연도와 세대수({home['households']:,}세대), "
                    f"전용면적 {len({x[0] for x in units})}개를 대조했습니다.")
        else:
            raise ValueError(f'Unrecognized complex check in {ref}')
        if home.get('group'):
            note += ' · 통합 단지 자료'
        links.setdefault(key, []).append(ref)
        catalog[ref] = dict(kind='공급형 참고', district=gu, title=home['name']+' 공급면적별 평형 안내',
                            url='https://www.aldongsan.com/aptview.php?id='+code+'#quickAreaInfo',
                            units=[(x+'00', y) for x, y in sorted(units)], check=note)


def profile_check(home, area_count):
    """Compare each reviewed profile with the transaction or public building register."""
    gu, dong, _, lot, year = home['apt']
    prefix = f'서울 {gu} {dong} '
    address = home['address']
    if not address.startswith(prefix) or not address[len(prefix):].strip():
        raise ValueError(f'Wrong neighborhood for {address}')
    same_lot = address == prefix + lot
    move_in = home['moveIn']
    if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', move_in):
        raise ValueError(f'Invalid move-in date for {address}')
    year_delta = abs(int(move_in[:4]) - year)
    road, register_road = home.get('roads', ('', ''))
    count, register_count = home.get('households', (0, 0))
    same_road = road.startswith(f'서울 {gu} ') and road == register_road
    same_count = isinstance(count, int) and count > 0 and count == register_count
    if 'typeCounts' in home:
        counts = dict(home['typeCounts'])
        if (not home.get('group') or len(counts) != len(home['typeCounts'])
                or not all(isinstance(n, int) and n > 0 for n in counts.values())
                or not {area for area, _ in home['units']} <= counts.keys()
                or sum(counts.values()) != count):
            raise ValueError(f'Inconsistent household breakdown for {address}')
    if ('roads' in home and not same_road) or ('households' in home and not same_count):
        raise ValueError(f'Inconsistent profile evidence for {address}')
    if not year_delta and same_lot:
        return '지번 일치 · 입주연도와 준공연도 일치'
    if not year_delta and same_road:
        return '도로명주소 일치 · 입주연도와 준공연도 일치'
    if not year_delta and same_count and area_count >= 2:
        scope = '해당 평형의 합산 세대수' if 'typeCounts' in home else '세대수'
        return f'대표 지번이 달라 준공연도와 {scope}({count:,}세대), 전용면적 {area_count}개를 대조했습니다.'
    if year_delta == 1 and same_lot and same_road and same_count and area_count >= 2:
        return (f"입주 {move_in} · 준공 {year}년. 지번, 도로명주소, 세대수({count:,}세대), "
                f"전용면적 {area_count}개를 대조했습니다.")
    raise ValueError(f'Insufficient profile evidence for {address}')


def add_profiles(links, catalog, path=HERE / 'unit_profiles.json'):
    """Retain source precision and all named candidates for the selected private areas."""
    seen = set()
    for home in json.loads(path.read_text(encoding='utf8')):
        key = tuple(home['apt'])
        code = home['code']
        if (len(key) != 5 or not all(key) or not isinstance(key[4], int)
                or not re.fullmatch(r'am\d+em\d+', code) or not home['name'].strip()):
            raise ValueError(f'Invalid profile for {key}')
        ref = 'ref-profile-' + code
        if home.get('group'):
            ref += '-' + str(home['group'])
        if ref in catalog or key in seen or not re.fullmatch(r'ref-profile-am\d+em\d+(-[1-9]\d*)?', ref):
            raise ValueError(f'Duplicate or invalid profile {ref}')
        seen.add(key)
        units = set()
        for area, label in home['units']:
            if (not re.fullmatch(r'\d{1,3}\.\d{4}', area) or not LABEL.fullmatch(label)
                    or (area, label) in units):
                raise ValueError(f'Invalid profile entry in {ref}')
            units.add((area, label))
        if not units:
            raise ValueError(f'Empty profile {ref}')
        note = profile_check(home, len({int(Decimal(x) * 1000) for x, _ in units}))
        if home.get('group'):
            note += ' · 통합 단지 자료'
        entry = dict(kind='공급형 참고', district=key[0], title=home['name']+' 공급면적별 평형 안내',
                     url='https://aptgin.com/home/popup/pp_danji/apt/'+code,
                     units=sorted(units), check=note)
        if 'guide' in home:
            title, url = home['guide']
            parsed = urlsplit(url)
            if (not title.strip() or parsed.scheme != 'https' or not parsed.hostname
                    or parsed.username or parsed.password):
                raise ValueError(f'Invalid type guide for {ref}')
            entry.update(kind='평면도 참고', title=home['name']+' 전용면적별 타입 안내',
                         guide=[title, url])
        links.setdefault(key, []).append(ref)
        catalog[ref] = entry


def index_notices(links, catalog):
    """Index candidate types using the full complex identity and reported precision."""
    index, sources = {}, {}
    usage = Counter(ref for refs in links.values() for ref in refs)
    for ref, item in catalog.items():
        if not item['units'] or not item['title']:
            raise ValueError(f'Empty reference {ref}')
        if ref.startswith('ref-'):
            url = item['url']
        else:
            url = 'https://www.data.go.kr/data/' + FILES[item['kind']][1] + '/fileData.do'
        sources[ref] = [item['kind'], item['title'], url, usage[ref] > 1]
        if item.get('check'):
            sources[ref].append(item['check'])
            if item.get('guide'):
                sources[ref].append(item['guide'])
    for key, refs in links.items():
        types = defaultdict(list)
        for ref in refs:
            if ref not in catalog or catalog[ref]['district'] != key[0]:
                raise ValueError(f'Check notice {ref} for {key}')
            for area, label in catalog[ref]['units']:
                if (not re.fullmatch(r'\d+\.\d{4}', area) or not 0 < Decimal(area) < 1500
                        or not LABEL.fullmatch(label)):
                    raise ValueError(f'Bad housing type in {ref}')
                # Seoul reports up to three decimal places, dropping the fourth.
                # Keep every candidate. No two-place rounding or nearest neighbor.
                key_area = int(Decimal(area) * 1000)
                # Resolve per area so a partial notice can be supplemented elsewhere.
                types[key_area].append((label, area, ref))
        for area, rows in types.items():
            official = [row for row in rows if not row[2].startswith('ref-')]
            if official:
                types[area] = official
            elif len({catalog[row[2]]['kind'] for row in rows}) > 1:
                raise ValueError(f'Mixed reference scales for {key} at {area}')
        index[key] = types
    return index, sources


def resolve(apts, links, catalog):
    index, sources = index_notices(links, catalog)
    if len(set(map(tuple, apts))) != len(apts):
        raise ValueError('Apartment identity is not unique')
    mapped, used = {}, set()
    for i, key in enumerate(apts):
        groups = index.get(tuple(key))
        if not groups:
            continue
        by_area = {}
        for area, rows in sorted(groups.items()):
            # Same label can occur again in a later round. Retain its provenance.
            by_area[str(area)] = [list(item) for item in sorted(set(rows))]
            used.update(x[2] for x in rows)
        mapped[str(i)] = by_area
    return dict(byApt=mapped, sources={k: sources[k] for k in sorted(used)})


def build_unit_types(apts):
    links = read_links()
    catalog = json.loads((HERE / 'unit_notices.json').read_text(encoding='utf8'))
    add_references(links, catalog)
    add_existing(links, catalog)
    add_profiles(links, catalog)
    return resolve(apts, links, catalog)


def area_rows(types, i, area):
    key = Decimal(str(area)) * 1000
    if key != int(key):
        return []
    return types['byApt'].get(str(i), {}).get(str(int(key)), [])


def area_status(types, i, area):
    return label_status({row[0] for row in area_rows(types, i, area)})


def label_status(labels):
    count = len(labels)
    return 'unknown' if not count else ('single' if count == 1 else 'multiple')


def coverage(data):
    """Count actual observations, not all advertised units in the catalog."""
    types = data['unitTypes']
    def describe(items):
        rows, sources = [], Counter()
        for i, a in items:
            hits = area_rows(types, i, a)
            labels = set(row[0] for row in hits)
            if hits:
                sources['reference' if hits[0][2].startswith('ref-') else 'notice'] += 1
                if any(re.search('[a-zA-Z]', label) for label in labels):
                    sources['withLetter'] += 1
            rows.append((i, label_status(labels)))
        counts = Counter(status for _, status in rows)
        return dict(total=len(rows), single=counts['single'], multiple=counts['multiple'],
                    unknown=counts['unknown'], notice=sources['notice'], reference=sources['reference'],
                    withLetter=sources['withLetter'],
                    complexes=len({i for i, _ in rows}),
                    withMatch=len({i for i, s in rows if s != 'unknown'}),
                    districts=len({data['apts'][i][0] for i, s in rows if s != 'unknown'}))
    trades = [(r[0], r[2]) for r in data['live']]
    return dict(live=describe(trades), areas=describe(set(trades)),
                before2020=describe((i,a) for i,a in trades if 0 < data['apts'][i][4] < 2020),
                estimates=describe((int(i), u[0]) for i, units in data['est'].items() for u in units),
                history=describe((r[0], r[2]) for r in data['hist']))


def publication_report(data):
    """Recount the final deployment, separately from private browser notes and model metrics."""
    meta = data['meta']
    overall = coverage(data)
    district = defaultdict(Counter)
    for i, _, sqm, *_ in data['live']:
        gu = data['apts'][i][0]
        c = district[gu]
        c['total'] += 1
        hits = area_rows(data['unitTypes'], i, sqm)
        if hits:
            c['reference' if hits[0][2].startswith('ref-') else 'notice'] += 1
            c['withLetter'] += int(any(re.search('[a-zA-Z]', label) for label, *_ in hits))
            c['multiple'] += int(len({label for label, *_ in hits}) > 1)
        else:
            c['unknown'] += 1
    fields = ('total', 'notice', 'reference', 'unknown', 'withLetter', 'multiple')
    districts = {g: {f: district[g][f] for f in fields} for g in sorted(district)}
    if any(sum(c[f] for c in districts.values()) != overall['live'][f] for f in fields):
        raise ValueError('Inconsistent district coverage')
    if any(c['single'] + c['multiple'] != c['notice'] + c['reference']
           or c['total'] != c['unknown'] + c['single'] + c['multiple'] for c in overall.values()):
        raise ValueError('Inconsistent coverage totals')
    return dict(run=meta['run'], attempt=meta.get('attempt'), last=meta.get('last'),
                registered=len(data['unitTypes']['byApt']), **overall, byDistrict=districts)


def write_report(data, dest):
    report = publication_report(data)
    (dest/'unit-coverage.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n',
                                           encoding='utf8')
    return report


def export_missing(data, dest):
    """A review template in decreasing transaction order, never a fabricated type list."""
    counts = Counter((r[0], r[2]) for r in data['live'])
    with dest.open('x', encoding='utf-8-sig', newline='') as out:
        writer = csv.writer(out, lineterminator='\n')
        writer.writerow(REFERENCE_FIELDS)
        for (i, area), _ in counts.most_common():
            if not area_rows(data['unitTypes'], i, area):
                writer.writerow([*data['apts'][i], area, '', '', '', '', ''])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--refresh', type=Path, help='directory with the six portal CSV files')
    parser.add_argument('--report', type=Path, help='generated _site/prices.bin')
    parser.add_argument('--missing', type=Path, help='write a new CSV for review with --report')
    args = parser.parse_args()
    if args.missing and not args.report:
        parser.error('--missing requires --report')
    if args.refresh:
        links = read_links()
        catalog = import_data(args.refresh, links)
        index_notices(links, catalog)
        lines = [json.dumps(k) + ':' + json.dumps(catalog[k], ensure_ascii=False, separators=(',', ':'))
                 for k in sorted(catalog)]
        (HERE / 'unit_notices.json').write_text('{\n' + ',\n'.join(lines) + '\n}\n', encoding='utf8')
    if args.report:
        with gzip.open(args.report, 'rt', encoding='utf8') as fh:
            data = json.load(fh)
        if data['unitTypes'] != build_unit_types(data['apts']):
            raise ValueError('Catalog mismatch')
        print(json.dumps(coverage(data), indent=2))
        if args.missing:
            export_missing(data, args.missing)
