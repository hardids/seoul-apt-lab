"""Attributable Korean analysis for one frozen release, with explicit sample limits."""
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from html import escape

from reader_report import price, MIN_PAIRS
from search_pages import SEOUL, path_for
from weekly_data import MIN_CHECKS, MIN_TRADES
from weekly_notes import source


def day(iso):
    return date.fromisoformat(iso)


def fmt(iso):
    return day(iso).strftime('%Y.%m.%d')


def short(iso):
    t = day(iso)
    return f'{t.month}월 {t.day}일'


def pct(x):
    if x is None:
        return '—'
    return f'{x:+.2f}%'.replace('-', '−') if round(x, 2) else '0.00%'


def won(x):
    return ('+' if x > 0 else '−' if x < 0 else '') + (price(abs(x)) if x else '0원')


def sign(x):
    return (x > 0) - (x < 0)


def tone(x):
    return 'gain' if x > 0 else 'fall' if x < 0 else 'flat'


def move(x):
    return '상승' if x > 0 else '하락' if x < 0 else '보합'


def counts(item):
    values = item['values']
    return [sum(sign(values[g]['now']) == d for g in SEOUL) for d in (1, 0, -1)]


def interval(item):
    bar = item['history'][-1]
    return (day(bar['end']) - day(bar['start'])).days


def headline(item):
    latest = item['values']['서울']['now']
    up, same, down = counts(item)
    stretch = 0
    for bar in reversed(item['history']):
        if sign(bar['pct']) != sign(latest) or (day(bar['end'])-day(bar['start'])).days != 7:
            break
        stretch += 1
    pace = f'{stretch}주 연속 ' if stretch >= 2 else ''
    if stretch == len(item['history']):
        pace = f'최근 {stretch}주 모두 '
    title = f'서울 매매지수 {pace}{move(latest)}'
    if latest and (up if latest < 0 else down):
        counter = f'{up}개 구는 상승' if latest < 0 else f'{down}개 구는 하락'
    elif same == len(SEOUL):
        counter = '25개 구 모두 보합'
    elif not latest:
        counter = f'{up}개 구 상승·{down}개 구 하락'
    else:
        counter = f'25개 구 중 {up or down}곳 {move(latest)}'
    return title, counter


def pace(row):
    x, prev = row['now'], row['prior']
    if not x:
        return f'직전 {move(prev)}에서 보합으로 바뀌었습니다.' if prev else '두 번 연속 보합입니다.'
    if sign(prev) != sign(x):
        return f'{move(prev)}에서 {move(x)}으로 돌아섰습니다.'
    gap = abs(abs(x)-abs(prev))
    if gap < .005:
        return f'{move(x)} 폭은 직전과 같습니다.'
    verb = '커졌습니다' if abs(x) > abs(prev) else '줄었습니다'
    return f'{move(x)} 폭은 {gap:.2f}%p {verb}.'


def intro(item):
    values = item['values']
    city = values['서울']
    same_interval = interval(item) == (day(item['history'][-2]['end'])-day(item['history'][-2]['start'])).days
    sentence = (f'{short(item["indexDate"])} 기준 서울 아파트 매매가격지수는 '
                f'직전 조사 대비 <strong class="{tone(city["now"])}">{pct(city["now"])}</strong>입니다. ')
    if same_interval:
        sentence += pace(city)
    else:
        sentence += f'이번 조사 간격은 {interval(item)}일로 직전과 다릅니다.'
    summary = []
    for extreme, label in [(min, '하락'), (max, '상승')]:
        rate = extreme(values[g]['now'] for g in SEOUL)
        if move(rate) != label:
            continue
        names = [g for g in SEOUL if values[g]['now'] == rate]
        group = '·'.join(names[:2]) + (f' 등 {len(names)}곳' if len(names) > 2 else '')
        summary.append(f'{group}({pct(rate)})의 {label}')
    if summary:
        sentence += ' ' + '과 '.join(summary) + '이 두드러졌습니다.'
    return sentence


def breadth(item):
    """Distinguish the number of districts moving from the size of their moves."""
    rates = {g:item['values'][g] for g in SEOUL}
    up, same, down = counts(item)
    def magnitude(values):
        total = sum(Decimal(str(abs(x))) for x in values)
        return (total/len(values)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
    groups = {d: [a['now'] for a in rates.values() if sign(a['now']) == d] for d in (1,-1)}
    if up and down:
        positive, negative = (magnitude(groups[d]) for d in (1, -1))
        if up == down:
            head = f'상승과 하락이 {up}곳씩, 움직인 폭은?'
        else:
            head = f'{up}곳이 오르고 {down}곳이 내린 서울'
        opening = (f'오른 {up}개 구의 평균 상승 폭은 <strong>{positive:.2f}%</strong>, '
                   f'내린 {down}개 구의 평균 하락 폭은 <strong>{negative:.2f}%</strong>입니다. ')
    elif up or down:
        head = f'{up or down}개 구가 같은 방향으로 움직였습니다'
        direction = 1 if up else -1
        opening = (f'{move(direction)}한 구의 평균 변동 폭은 '
                   f'<strong>{magnitude(groups[direction]):.2f}%</strong>입니다. 보합은 {same}곳입니다. ')
    else:
        head, opening = '서울 25개 구 모두 보합', '표시 단위로 반올림한 변동률이 모두 0.00%입니다. '
    raised = [g for g, a in rates.items() if a['now'] > 0 and a['prior'] <= 0]
    fell = [g for g, a in rates.items() if a['now'] < 0 and a['prior'] >= 0]
    still = [g for g, a in rates.items() if a['now'] < 0 and a['prior'] < 0]
    if still:
        mild = sum(rates[g]['now'] > rates[g]['prior'] for g in still)
        opening += (f'두 차례 연속 내린 {len(still)}곳 중 {mild}곳에서는 하락 폭이 줄었습니다. '
                    if mild else f'두 차례 연속 내린 {len(still)}곳은 모두 하락 폭이 같거나 커졌습니다. ')
    def group(places):
        return '·'.join(places[:3]) + (f' 등 {len(places)}곳' if len(places)>3 else '')
    if fell:
        opening += f'이번에 하락으로 바뀐 곳은 {group(fell)}입니다. '
    if raised:
        opening += f'이번에 상승으로 바뀐 곳은 {group(raised)}입니다.'
    return (f'<h2>{head}</h2><p>{opening.strip()}</p>'
            '<p class="fine">상승·하락 폭은 각 구에 같은 가중치를 둔 단순평균입니다. '
            '서울 전체 변동률은 한국부동산원의 서울 지수로 별도 계산합니다.</p>')


def windows(item):
    a, b, c = item['periods']
    prev = (day(b)-timedelta(days=1)).strftime('%Y.%m.%d')
    return f'{fmt(a)} – {prev}', f'{fmt(b)} – {fmt(c)}'


def mention(item, gu):
    notes = item['notes']
    record = notes['places'].get(gu) if notes else None
    if not record:
        return ''
    where = escape('·'.join(record['dongs']))
    category = ' '+escape(record['kind']) if record['kind'] else ''
    action = move(item['values'][gu]['now'])
    return (f'<p><a href="{escape(source(notes["seq"]))}">한국부동산원</a>은 '
            f'{short(item["indexDate"])} 조사에서 {gu}의 {action} 지역으로 '
            f'<strong>{where}{category}</strong> 등을 짚었습니다.</p>')


def market(item, gu):
    a = item['values'][gu]
    lead = (f'{short(item["indexDate"])} 기준 {gu} 매매지수 변동률은 '
            f'<strong class="{tone(a["now"])}">{pct(a["now"])}</strong>입니다. '
            f'직전 조사에서는 {pct(a["prior"])}였습니다. ')
    if all((day(t['end']) - day(t['start'])).days == 7 for t in item['history'][-2:]):
        lead += pace(a)
    else:
        lead += f'직전 조사와 {interval(item)}일 간격입니다.'
    if a['four'] is not None:
        lead += f' 4주 전과 비교하면 {pct(a["four"])}입니다.'
    return '<p>'+lead+'</p>'+mention(item, gu)


def share_text(s):
    mix = s.get('share')
    if not mix:
        return ''
    a, b = mix['n']
    x, y = (100*n/t for n, t in zip(mix['n'], s['n']))
    verb = '늘었습니다' if x < y else '줄었습니다'
    sentence = (f'거래 비중이 가장 크게 달라진 곳은 <strong>{escape(mix["name"])}</strong>입니다. '
                f'앞 8주에는 {a:,}건({x:.1f}%), 뒤 8주에는 {b:,}건({y:.1f}%)이 거래돼 비중이 {abs(y-x):.1f}%p {verb}.')
    if mix.get('effect'):
        level = '높았' if mix['gap'] > 0 else '낮았'
        sentence += (f' 이 동의 거래가는 나머지 동보다 두 기간 평균 {price(abs(mix["gap"]))} {level}습니다. '
                     f'두 집단의 가격 차이를 고정하면 비중 변화가 구 평균에 미친 효과는 '
                     f'<strong>{won(mix["effect"])}</strong>입니다.')
    return sentence


def paired_text(s):
    n = s['paired']
    if s['matched'] is None:
        return f'공통 조건이 {n:,}개여서 {MIN_PAIRS}개 이상일 때 표시하는 변동률은 생략했습니다.'
    a, b = s['covered']
    return (f'같은 단지·전용면적·층 구간으로 묶으면 양쪽에 모두 거래가 있는 조건은 {n:,}개입니다. '
            f'앞 기간 {a:,}건과 뒤 기간 {b:,}건을 비교한 조건별 변동률 중앙값은 '
            f'<strong>{pct(s["matched"])}</strong>입니다.')


def scarce(s):
    return (f'두 기간에 신고된 지상층 중개거래가 각각 {s["n"][0]:,}건, {s["n"][1]:,}건입니다. '
            f'한 기간이라도 {MIN_TRADES}건 미만이면 거래 구성에 따른 해석을 보류합니다.')


def effects(s):
    a, b = s['sizeEffect'], s['unitEffect']
    if a*b < 0:
        positive = '면적' if a > 0 else '㎡당 가격'
        negative = '면적' if a < 0 else '㎡당 가격'
        why = f'{positive} 변화는 평균을 높였고 {negative} 변화는 낮췄습니다.'
    elif a*b > 0:
        why = '더 넓은 집이 거래되고 ㎡당 가격도 올랐습니다.' if a > 0 else '평균 면적이 줄고 ㎡당 가격도 내렸습니다.'
    else:
        why = '금액은 만 원 단위로 반올림했습니다.'
    return (f'평균 거래가 변화는 <strong>{won(s["delta"])}({pct(s["pct"])})</strong>입니다. '
            f'이 가운데 평균 면적 변화분은 {won(a)}, ㎡당 가격 변화분은 {won(b)}입니다. {why}')


def comparison_table(s, title):
    lines = [('거래 수', '건', 'n', ',d'), ('평균 거래가', '', 'price', ''),
             ('평균 전용면적', '㎡', 'area', '.2f'), ('㎡당 가격', '만 원', 'perSqm', ',d')]
    rows = ''
    for label, unit, key, pattern in lines:
        cells = [price(v) if key == 'price' else format(v, pattern)+unit for v in s[key]]
        rows += f'<tr><th scope="row">{label}</th><td>{cells[0]}</td><td>{cells[1]}</td></tr>'
    return (f'<table class="salesBreak"><caption>{title} · 지상층 중개거래</caption>'
            '<thead><tr><th scope="col">항목</th><th scope="col">앞 8주</th><th scope="col">뒤 8주</th>'
            f'</tr></thead><tbody>{rows}</tbody></table>')


def feature(item, prefix):
    """Select the largest disagreement by an explicit, deterministic rule."""
    candidates = [(g, item['values'][g]['sales']) for g in SEOUL]
    paired = [(g, s) for g, s in candidates if s.get('matched') is not None]
    if not paired:
        return ''
    opposite = [(g, s) for g, s in paired if s['matched']*s['pct'] < 0]
    g, s = min(opposite or paired, key=lambda p: (-abs(p[1]['matched']-p[1]['pct']), p[0]))
    if opposite:
        title = f'{g}, 평균은 {move(s["pct"])} · 같은 조건은 {move(s["matched"])}'
        method = f'두 수치의 방향이 엇갈린 {len(opposite)}개 구 중 격차가 가장 큰 곳입니다.'
    else:
        title = f'{g}에서 평균과 같은 조건의 거래를 비교하면'
        method = f'비교 가능한 {len(paired)}개 구 중 두 수치의 격차가 가장 큰 곳입니다.'
    who = share_text(s)
    link = f'{prefix}{path_for(g)}#weekly' if not prefix else '#'+SEOUL[g]
    return (f'<aside class="case"><p class="eyebrow">거래 사례</p><h3>{title}</h3>'
            f'<p>{g} 전체 평균은 {pct(s["pct"])} 변했습니다. {paired_text(s)}</p>'
            + (f'<p>{who}</p>' if who else f'<p>{effects(s)}</p>')
            + f'<p class="fine">{method} 두 지표에는 표본과 집계 방식의 차이가 모두 반영됩니다.</p>'
              f'<a href="{link}">{g} 분석 자세히 보기 →</a></aside>')


def local_validation(item, gu):
    a = item['checks']['byDistrict'][gu]
    n = a['n']
    if not a['eligible']:
        return ''
    sentence = f'{gu}에서 비교 대상 {a["eligible"]:,}건 중 조건이 일치한 계약은 {n:,}건입니다. '
    if n < MIN_CHECKS:
        sentence += f'검증 건수가 {MIN_CHECKS}건 미만이어서 오차율은 표시하지 않습니다.'
    else:
        sentence += (f'평균 절대오차율은 <strong>{a["mape"]:.2f}%</strong>, '
                     f'실거래가의 ±10% 안에 든 계약은 {a["within10"]:,}건입니다. '
                     f'직거래 {a["direct"]:,}건을 포함한 표본입니다.')
    total = item['checks']['total']
    return (f'<h3>계약 전에 공개한 추정가 검증</h3><p>{sentence}</p>'
            f'<p class="fine">{fmt(total["start"])} – {fmt(total["end"])} 계약 기준 · '
            '최근 신고가 추가되면 결과가 달라질 수 있습니다.</p>')


def profile_block(item, gu):
    s = item['values'][gu]['sales']
    a, b = windows(item)
    link = f'../weekly.html#{SEOUL[gu]}'
    result = (f'<section id="weekly"><p class="overline">주간 분석 &nbsp; / &nbsp; {fmt(item["asof"])} 발행</p>'
              f'<h2>{gu} 매매가격은 어떻게 움직였나</h2>{market(item, gu)}'
              f'<h3>거래된 집이 달라진 영향</h3>'
              f'<p class="fine">앞 8주 {a}<br>뒤 8주 {b}<br>신고 시차를 고려해 최근 30일을 제외했습니다. '
              '주간지수와 비교 기간이 다릅니다.</p>')
    if 'pct' not in s:
        result += '<p>'+scarce(s)+'</p>'
    else:
        result += comparison_table(s, gu) + f'<p>{effects(s)}</p><p>{paired_text(s)}</p>'
        mix = share_text(s)
        if mix:
            result += f'<p>{mix}</p>'
        result += ('<p class="fine">㎡당 가격에는 단지와 입지 차이도 반영됩니다. 동별 비중 효과는 면적·단가 분석과 겹치므로 '
                   '더하지 않습니다. 이 계산만으로 이번 주 지수가 움직인 원인을 단정할 수 없습니다.</p>')
    return (result + local_validation(item, gu) + f'<div class="links"><a href="{link}">다른 구와 비교하기 →</a>'
            '<a href="../weekly.html#method">분석 기준과 출처</a></div></section>')
