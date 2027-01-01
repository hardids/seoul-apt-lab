"""Static district profiles and the URL-prefix sitemap, based on the validated public rollup."""
from collections import defaultdict
from datetime import timedelta
from html import escape
import json
from pathlib import Path
from statistics import median
from string import Template
from urllib.parse import quote
from xml.etree import ElementTree as ET

BASE = 'https://hardids.github.io/seoul-apt-lab/'
SEOUL = {
    '강남구':'gangnam', '강동구':'gangdong', '강북구':'gangbuk', '강서구':'gangseo',
    '관악구':'gwanak', '광진구':'gwangjin', '구로구':'guro', '금천구':'geumcheon',
    '노원구':'nowon', '도봉구':'dobong', '동대문구':'dongdaemun', '동작구':'dongjak',
    '마포구':'mapo', '서대문구':'seodaemun', '서초구':'seocho', '성동구':'seongdong',
    '성북구':'seongbuk', '송파구':'songpa', '양천구':'yangcheon', '영등포구':'yeongdeungpo',
    '용산구':'yongsan', '은평구':'eunpyeong', '종로구':'jongno', '중구':'jung', '중랑구':'jungnang',
}
TEMPLATE = Template(Path(__file__).with_name('district.html').read_text(encoding='utf8'))
AREAS = ['40㎡ 이하', '40㎡ 초과~60㎡', '60㎡ 초과~85㎡', '85㎡ 초과']


def path_for(gu):
    return f'district/{SEOUL[gu]}.html'


def breadcrumbs(gu, url):
    trail = [('서울아파트랩', BASE), ('구별 분석', BASE+'report.html'), (gu+' 아파트 실거래가', url)]
    return json.dumps({'@context': 'https://schema.org', '@type': 'BreadcrumbList',
                       'itemListElement': [
                           {'@type': 'ListItem', 'position': i, 'name': name, 'item': link}
                           for i, (name, link) in enumerate(trail, 1)]}, ensure_ascii=False)


def display(rows):
    return f'{median(r[4] for r in rows)/10000:.2f}' if len(rows) >= 5 else '—'


def line(label, rows, extra=''):
    return (f'<tr><th scope="row">{escape(label)}</th>{extra}'
            f'<td>{len(rows):,}</td><td>{display(rows)}</td></tr>')


def profile(dest, gu, rows, apts, last, base, prior, recent, change_text, pair_count, price_text, study, *, weekly=''):
    places, units, areas, months = (defaultdict(list) for _ in range(4))
    for row in rows:
        idx, date, area = row[:3]
        places[apts[idx][1]].append(row)
        units[idx].append(row)
        areas[sum(area > limit for limit in (40, 60, 85))].append(row)
        months[date//100].append(row)
    ranked = sorted(places, key=lambda d: (-len(places[d]), d))
    top = sorted(units, key=lambda k: (-len(units[k]), apts[k][1], apts[k][2], k))[:10]
    popular = max(range(4), key=lambda i: len(areas[i]))
    months_data = []
    edge = last.replace(day=1)
    for _ in range(6):
        edge = (edge - timedelta(days=1)).replace(day=1)
        values = months[int(edge.strftime('%y%m'))]
        months_data.append((edge.strftime('%Y.%m'), values))
    peak = max([1]+[len(values) for _, values in months_data])
    series = ''.join(line(month, values, f'<td class="volume"><span style="width:{100*len(values)/peak:.2f}%"></span></td>')
                     for month, values in months_data)
    path = path_for(gu)
    url = BASE + path
    price_move = (f'두 기간에 모두 거래된 조건은 {pair_count:,}개입니다. '
                  f'가격 변동률의 중앙값은 <strong>{change_text}</strong>입니다.'
                  if change_text != '표본 부족' else
                  f'두 기간에 모두 거래된 조건이 {pair_count:,}개로 10개 미만이어서 변동률을 표시하지 않습니다.')
    leaders = ''.join(line(apts[k][2], units[k], f'<td>{escape(apts[k][1])}</td>') for k in top)
    page = TEMPLATE.substitute(
        gu=escape(gu), url=url, weekly=weekly, map_url='../?gu='+quote(gu),
        crumbs=breadcrumbs(gu, url), asof=last.strftime('%Y.%m.%d'), base=base,
        total=f'{len(rows):,}', complexes=f'{len(units):,}', city_price=price_text,
        popular=AREAS[popular], popular_n=f'{len(areas[popular]):,}',
        top_dong=escape(ranked[0]), dong_n=f'{len(places[ranked[0]]):,}',
        direct=f'{sum(row[6] for row in rows):,}',
        series=series, prior=prior, recent=recent, price_move=price_move, study=study,
        area_rows=''.join(line(label, areas[i]) for i, label in enumerate(AREAS)),
        dong_rows=''.join(line(dong, places[dong]) for dong in ranked), complex_rows=leaders)
    (dest / path).write_text(page, encoding='utf8')


def sitemap(dest, last, *, weekly_date=None):
    xml = ET.Element('urlset', xmlns='http://www.sitemaps.org/schemas/sitemap/0.9')
    # Only canonical reading pages. No map filter variants, assets or verification files.
    daily = ['', 'report.html'] + [path_for(gu) for gu in sorted(SEOUL)]
    for path in daily + ['methods.html', 'privacy.html'] + (['weekly.html'] if weekly_date else []):
        node = ET.SubElement(xml, 'url')
        ET.SubElement(node, 'loc').text = BASE + path
        if path in daily:
            ET.SubElement(node, 'lastmod').text = last.isoformat()
        if path == 'weekly.html':
            ET.SubElement(node, 'lastmod').text = weekly_date
    ET.indent(xml)
    ET.ElementTree(xml).write(dest/'sitemap.xml', xml_declaration=True, encoding='utf-8')
