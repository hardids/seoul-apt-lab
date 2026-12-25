"""Publish a readable, script-free market note from the exact map transaction window."""
from collections import defaultdict
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from statistics import median
from string import Template
from urllib.parse import quote
from search_pages import SEOUL, path_for, profile, sitemap


TEMPLATE = Path(__file__).with_name('report.html')
MARKER = '<!-- daily-reading -->'
MIN_PAIRS = 10
LAG = 30
WINDOW = 90


def date(value):
    return datetime.strptime(str(value), '%Y%m%d').date()


def number(day):
    # The public bundle stores YYMMDD contracts. The release dates use YYYYMMDD.
    return int(day.strftime('%Y%m%d')) % 1000000


def period(first, last):
    return f'{first:%Y.%m.%d} – {last:%Y.%m.%d}'


def change(value):
    if value is None:
        return '표본 부족'
    return '0.0%' if abs(value) < 0.05 else f'{value:+.1f}%'.replace('-', '−')


def price(amount):
    whole, rest = divmod(amount, 10000)
    return (f'{int(whole)}억' if whole else '') + ((' ' if whole else '') + f'{rest:,g}만' if rest else '') + '원'


def compare(rows, start, split, end):
    """Give one vote to each common complex / exact area / floor band."""
    buckets = [defaultdict(list), defaultdict(list)]
    trades = [[], []]
    for i, day, sqm, floor, amount, _, direct in rows:
        if direct or floor < 1 or not start <= day <= end:
            continue
        window = int(day >= split)
        band = sum(floor > b for b in (3, 9, 15))
        buckets[window][i, sqm, band].append(amount)
        trades[window].append(amount)
    before, after = buckets
    pairs = before.keys() & after.keys()
    changes = [100 * (median(after[key]) / median(before[key]) - 1) for key in pairs]
    return {
        'count': len(pairs),
        'matched': median(changes) if len(pairs) >= MIN_PAIRS else None,
        'unmatched': (100 * (median(trades[1]) / median(trades[0]) - 1)
                      if min(map(len, trades)) >= MIN_PAIRS else None),
        'volumes': [len(v) for v in trades],
    }


def publish(data, dest):
    meta, live, apts = data['meta'], data['live'], data['apts']
    last = date(meta['last'])
    end = last - timedelta(days=LAG)
    split = end - timedelta(days=WINDOW-1)
    start = split - timedelta(days=WINDOW)
    windows = tuple(map(number, (start, split, end)))
    by_gu = defaultdict(list)
    for row in live:
        by_gu[apts[row[0]][0]].append(row)
    if (len(live) != meta['total'] or set(by_gu) != set(SEOUL) or
            {k: len(v) for k, v in by_gu.items()} != meta['counts']):
        raise ValueError('District counts do not match the map')
    overall = compare(live, *windows)
    base = period(date(meta['first']), last)
    recent = period(split, end)
    prior = period(start, split - timedelta(days=1))
    (dest/'district').mkdir(exist_ok=True)
    table = []
    for gu, rows in sorted(by_gu.items()):
        stats = compare(rows, *windows)
        matched = stats['matched']
        side = 'flat' if matched is None or abs(matched) < .05 else 'gain' if matched > 0 else 'fall'
        profile(dest, gu, rows, apts, last, base, prior, recent,
                change(matched), stats['count'], price(median(r[4] for r in rows)))
        table.append(
            f'<tr><th scope="row"><a href="{path_for(gu)}">{escape(gu)}</a></th>'
            f'<td>{len(rows):,}</td><td>{median(r[4] for r in rows)/10000:.2f}</td>'
            f'<td>{stats["count"]:,}</td><td class="{side}">{change(matched)}</td>'
            f'<td class="goMap"><a href="./?gu={quote(gu)}" aria-label="{escape(gu)} 가격 지도">지도</a></td></tr>')
    total = f'{len(live):,}'
    city_price = price(median(r[4] for r in live))
    forecast = meta['forward']
    if forecast['n']:
        accuracy = (f'계약일 전에 공개한 추정가와 조건이 맞는 거래는 {forecast["n"]:,}건'
                    f'({forecast["matchedComplexes"]:,}개 단지)입니다. '
                    f'평균 절대오차율은 <strong>{forecast["mape"]:.2f}%</strong>이고 '
                    f'실거래가의 ±10% 안에 든 거래는 {forecast["within10"]:,}건입니다.')
    else:
        accuracy = '아직 계약일 전 추정가와 비교할 수 있는 거래가 없습니다.'
    matched = overall['matched']
    n = overall['count']
    if matched is not None:
        summary = (f'두 기간에 모두 거래된 {n:,}개 조건의 가격 변동률 중앙값은 '
                   f'<strong>{change(matched)}</strong>입니다. '
                   f'같은 기간 지상층 중개거래 전체를 한데 모은 가격 중앙값은 '
                   f'{change(overall["unmatched"])} 변했습니다.')
    else:
        summary = '두 기간에 공통으로 거래된 조건이 10개 미만이어서 서울 변동률을 표시하지 않습니다.'
    note = (f'<p class="readingDate">{last:%Y.%m.%d} 기준 · 서울 25개 구</p>'
            f'<p>최근 365일 매매 {total}건의 중앙값은 {city_price}입니다. '
            '단지별 가격을 비교할 때는 거래된 집의 면적과 층이 달라졌는지도 살펴보세요.</p>')
    index = dest / 'index.html'
    source = index.read_text(encoding='utf8')
    if source.count(MARKER) != 1:
        raise ValueError('Missing map reading section')
    page = Template(TEMPLATE.read_text(encoding='utf8')).substitute(
        asof=last.strftime('%Y.%m.%d'), latest=date(meta['latest']).strftime('%Y.%m.%d'),
        total=total, complexes=f'{meta["complexes"]:,}', city_price=city_price,
        base=base, prior=prior, recent=recent, summary=summary,
        older=f'{overall["volumes"][0]:,}', newer=f'{overall["volumes"][1]:,}',
        district_rows='\n'.join(table), accuracy=accuracy,
        excluded=f'{forecast["unmatched"]:,}', direct=f'{forecast["direct"]:,}')
    (dest / 'report.html').write_text(page, encoding='utf8')
    index.write_text(source.replace(MARKER, note), encoding='utf8')
    sitemap(dest, last)
