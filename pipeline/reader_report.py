"""Publish HTML analysis from the exact map transaction window, readable without JS."""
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
BANDS = ('1~3층', '4~9층', '10~15층', '16층 이상')
REPORT_SLOT = """<aside id="reportSponsor" aria-label="광고" hidden>
<small>광고</small>
<ins class="adsbygoogle" data-ad-client="ca-pub-7047311187553663" data-ad-slot="4200741361"></ins>
</aside>
<script defer src="sponsor.js?v=3"></script>"""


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
    # Compare unrounded medians. One condition may contain several sales in either period.
    prices = {key: (median(before[key]), median(after[key])) for key in pairs}
    changes = [100 * (b / a - 1) for a, b in prices.values()]
    up = sum(b > a for a, b in prices.values())
    down = sum(b < a for a, b in prices.values())
    # Choose a reproducible worked example by sample size alone, never by price movement.
    candidates = (k for k in pairs if min(len(before[k]), len(after[k])) >= 3)
    key = min(candidates, key=lambda k: (-min(len(before[k]), len(after[k])),
                                        -len(before[k])-len(after[k]), k), default=None)
    return {
        'count': len(pairs),
        'directions': (down, len(pairs) - up - down, up),
        'covered': [sum(len(b[key]) for key in pairs) for b in buckets],
        'example': (key, prices[key], (len(before[key]), len(after[key]))) if key else None,
        'matched': median(changes) if len(pairs) >= MIN_PAIRS else None,
        'unmatched': (100 * (median(trades[1]) / median(trades[0]) - 1)
                      if min(map(len, trades)) >= MIN_PAIRS else None),
        'volumes': [len(v) for v in trades],
    }


def example(stats, apts):
    if not stats['example']:
        return ''
    (i, area, band), (older, newer), (a, b) = stats['example']
    gu, dong, apt = map(escape, apts[i][:3])
    return (f'<h3>실제 거래로 계산해 보기</h3>'
            f'<p>{gu} {dong} <strong>{apt}</strong> 전용 {area:,}㎡, {BANDS[band]}의 '
            f'매매가격 중앙값은 앞 90일 {a}건에서 {price(older)}, 뒤 90일 {b}건에서 {price(newer)}입니다. '
            f'두 가격으로 계산한 변동률은 <strong>{change(100 * (newer / older - 1))}</strong>입니다. '
            f'이 거래 {a+b}건이 변동률 집계에서 차지하는 몫은 공통 조건 1개입니다.</p>'
            '<p class="fine">양쪽 모두 3건 이상 거래된 조건마다 두 건수 중 작은 값을 구하고, 그 값이 가장 큰 사례를 골랐습니다. '
            '건수가 같으면 두 기간의 총건수가 많은 조건을 우선합니다. 가격 변화의 크기는 선정에 쓰지 않습니다.</p>')


def breadth(stats, apts, *, city=False):
    """Publish both denominators — direction per condition and coverage per contract."""
    n = stats['count']
    if n < MIN_PAIRS:
        return ''
    counts = stats['directions']
    sections = list(zip(('하락', '보합', '상승'), ('fall', 'flat', 'gain'), counts))
    scale = ''.join(f'<i class="{css}" style="flex:{count}"></i>'
                    for _, css, count in sections)
    items = ''.join(f'<li class="{css}">{label} <b>{count:,}개</b> <span>{count/n:.1%}</span></li>'
                    for label, css, count in sections)
    a, b = stats['covered']
    va, vb = stats['volumes']
    heading = ('<section id="breadth"><h2>가격이 내린 조건은 몇 개일까요?</h2>' if city else
               '<div class="localStudy"><h3>공통 조건별 가격 방향</h3>')
    return (heading + f'<p>두 기간에 모두 거래가 있는 {n:,}개 조건을 비교했습니다. '
            '각 조건의 매매가격 중앙값이 같으면 보합으로 셌습니다.</p>'
            f'<figure class="direction"><figcaption>공통 조건 {n:,}개의 가격 변화</figcaption>'
            f'<div class="distribution" aria-hidden="true">{scale}</div><ul>{items}</ul></figure>'
            f'<p>앞 90일은 {va:,}건 중 <strong>{a:,}건({a/va:.1%})</strong>, '
            f'뒤 90일은 {vb:,}건 중 <strong>{b:,}건({b/vb:.1%})</strong>을 비교했습니다. '
            f'뒤 기간의 나머지 {vb-b:,}건은 앞 기간에 짝이 없어 가격 방향을 판단할 수 없습니다.</p>'
            '<p class="fine">같은 단지에서도 면적이나 층 구간이 다르면 별도로 셉니다. '
            '거래가 잦은 단지일수록 더 많은 조건이 포함될 수 있습니다. 반올림한 비율의 합계는 100%와 다를 수 있습니다.</p>'
            + example(stats, apts) + ('</section>' if city else '</div>'))


def publish(data, dest, *, weekly=None):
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
                change(matched), stats['count'], price(median(r[4] for r in rows)),
                breadth(stats, apts), weekly=weekly['districts'][gu] if weekly else '')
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
    if matched is not None:
        down, same, up = overall['directions']
        note += (f'<div class="marketShift"><strong>같은 조건에서 본 가격 변화</strong>'
                 f'<p>두 기간에 모두 거래된 {n:,}개 조건 중 {down:,}개는 내리고 {up:,}개는 올랐습니다. '
                 f'{same:,}개는 같았습니다. 변동률 중앙값은 <strong>{change(matched)}</strong>입니다.</p>'
                 f'<p class="readingDate">첫 기간 {prior}<br>다음 기간 {recent}<br>최근 30일 제외 · '
                 '같은 단지·전용면적·층 구간의 지상층 중개거래 기준</p>'
                 '<a class="plainLink" href="report.html#breadth">하락 비중과 비교한 거래 수 보기 →</a></div>')
    index = dest / 'index.html'
    source = index.read_text(encoding='utf8')
    if source.count(MARKER) != 1:
        raise ValueError('Missing map reading section')
    page = Template(TEMPLATE.read_text(encoding='utf8')).substitute(
        asof=last.strftime('%Y.%m.%d'), latest=date(meta['latest']).strftime('%Y.%m.%d'),
        total=total, complexes=f'{meta["complexes"]:,}', city_price=city_price,
        base=base, prior=prior, recent=recent, summary=summary,
        older=f'{overall["volumes"][0]:,}', newer=f'{overall["volumes"][1]:,}',
        district_rows='\n'.join(table), accuracy=accuracy, breadth=breadth(overall, apts, city=True),
        sponsor=REPORT_SLOT if matched is not None else '',
        excluded=f'{forecast["unmatched"]:,}', direct=f'{forecast["direct"]:,}')
    (dest / 'report.html').write_text(page, encoding='utf8')
    if weekly:
        note = weekly['teaser'] + note
    index.write_text(source.replace(MARKER, note), encoding='utf8')
    sitemap(dest, last, weekly_date=weekly['date'] if weekly else None)
