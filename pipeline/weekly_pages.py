"""Render the weekly edition, prior issues and district coverage into one Pages build."""
from html import escape
import json
from pathlib import Path
from string import Template

import reader_report
from search_pages import SEOUL, BASE, path_for
import weekly_data
import weekly_graph
import weekly_notes
import weekly_text as t


TEMPLATE = Template(Path(__file__).with_name('weekly.html').read_text(encoding='utf8'))


def row(item, gu, past):
    a = item['values'][gu]
    s, slug = a['sales'], SEOUL[gu]
    color = t.tone(a['now'])
    cells = ''.join(f'<span><span class="sr">{name} </span>{t.pct(a[key]).rstrip("%")}</span>'
                    for key, name in [('prior', '직전'), ('now','이번'), ('four','4주 누적')])
    if 'pct' in s:
        text = f'<p>{t.effects(s)}</p><p>{t.paired_text(s)}</p>'
        if s.get('share'):
            text += f'<p>{t.share_text(s)}</p>'
        if past:
            text += t.comparison_table(s, gu)
    else:
        text = f'<p>{t.scarce(s)}</p>'
    if past:
        more = t.local_validation(item, gu) + f'<a href="../{path_for(gu)}">{gu} 최신 자료 →</a>'
    else:
        more = f'<a href="{path_for(gu)}#weekly">{gu} 거래표와 예측 검증 →</a>'
    return (f'<details id="{slug}" data-rate="{a["now"]}">'
            f'<summary class="{color}"><strong>{gu}</strong>{cells}<i aria-hidden="true"></i></summary>'
            f'<div class="detail">{t.market(item, gu)}<h3>거래 구성의 영향 · {t.short(item["periods"][2])}까지</h3>'
            f'{text}{more}</div></details>')


def checks(item):
    checks = item['checks']
    total, recent, brokers, settled = (checks[k] for k in ('total', 'recent', 'brokers', 'settled'))
    n, eligible = total['n'], total['eligible']
    if not eligible:
        return '<p>계약 전 추정가를 공개한 뒤 비교할 수 있는 거래가 아직 없습니다.</p>'
    lines = []
    for label, s in [('최근 7일', recent), ('전체 기간', total), ('중개만', brokers), ('30일 경과', settled)]:
        enough = s['n'] >= weekly_data.MIN_CHECKS
        rate = f'{s["mape"]:.2f}%' if enough else '—'
        inside = f'{s["within10"]:,}건' if enough else '—'
        lines.append(f'<tr><th scope="row">{label}</th><td>{s["eligible"]:,}건</td>'
                     f'<td>{s["n"]:,}건</td><td>{rate}</td><td>{inside}</td></tr>')
    text = (f'<p><strong>{t.fmt(total["start"])} – {t.fmt(total["end"])}</strong> 계약 중 '
            f'{eligible:,}건을 확인했습니다. 조건이 맞은 거래는 <strong>{n:,}건({100*n/eligible:.1f}%)</strong>이고 '
            f'{eligible-n:,}건은 비교에서 빠졌습니다. 이 결과를 서울 전체에 적용하기는 어렵습니다.</p>'
            '<table class="checkTable"><caption>계약 전 공개 추정가와 실거래가 비교 · 전체 기간은 지도에 남은 최근 365일 이내</caption>'
            '<thead><tr><th scope="col">계약 구분</th><th scope="col">대상</th><th scope="col">검증</th>'
            '<th scope="col">평균 절대<br>오차율</th><th scope="col">±10%<br>이내</th></tr></thead>'
            '<tbody>'+''.join(lines)+'</tbody></table>'
            f'<p class="fine">최근 7일은 {t.fmt(recent["start"])} – {t.fmt(recent["end"])} 계약입니다. '
            f'‘중개만’은 전체 기간에서 직거래를 뺀 결과입니다. ‘30일 경과’는 신고 시차를 고려한 '
            f'{t.fmt(settled["start"])} – {t.fmt(settled["end"])} 계약입니다. '
            '표본이 서로 겹치며 검증이 10건 미만이면 오차를 표시하지 않습니다.</p>')
    if total['start'] > settled['end']:
        text += ('<p class="fine">30일 경과 구간은 추정가 기록을 시작하기 전입니다. '
                 '이 구간에서 비교할 수 있는 예측이 아직 없습니다.</p>')
    if n >= weekly_data.MIN_CHECKS:
        text += (f'<p>전체 기간에 비교한 {total["complexes"]:,}개 단지에서 추정가와 실거래가의 절대 차이는 '
                 f'평균 <strong>{t.price(round(total["mae"]))}</strong>입니다. '
                 f'{n:,}건 중 직거래는 {total["direct"]:,}건입니다.</p>')
    if recent['n'] >= weekly_data.MIN_CHECKS:
        high, low = recent['over'], recent['under']
        tie = recent['n']-high-low
        text += ('<h3>최근 계약에서는 어느 쪽으로 빗나갔나?</h3>'
                 f'<p>최근 7일 계약 {recent["n"]:,}건 중 추정가가 실거래가보다 <strong>높은 경우가 '
                 f'{high:,}건</strong>, 낮은 경우가 {low:,}건입니다. '
                 + (f'두 가격이 같았던 거래는 {tie:,}건입니다. ' if tie else '')
                 + '빨리 신고된 거래가 먼저 잡히므로 이 비율만으로 시장 방향을 판단하기 어렵습니다.</p>')
    return text


def holdout(item):
    h = item['checks']['holdout']
    return (f'<p>{t.fmt(h["start"])} – {t.fmt(h["end"])}의 중개거래 {h["n"]:,}건을 학습에서 빼고 '
            '서울 공통 모델로 재현했습니다. 검증 기간 이전에 거래 이력이 있는 단지만 포함합니다.</p>'
            '<table><caption>동일한 과거 거래에서 계산한 평균 절대오차율</caption>'
            '<thead><tr><th scope="col">LightGBM</th><th scope="col">TabPFN</th><th scope="col">결합 모델</th>'
            f'</tr></thead><tbody><tr><td>{h["lightGBM"]:.2f}%</td><td>{h["tabPFN"]:.2f}%</td>'
            f'<td>{h["blend"]:.2f}%</td></tr></tbody></table>'
            '<p>당시 신고 시점을 모두 알 수 없고 검증 거래도 다릅니다. 위의 계약 전 공개 성적과 직접 비교해 모델의 우열을 정할 수 없습니다.</p>')


def history(items, index):
    if len(items) == 1:
        return ''
    prefix = '../' if index else ''
    lines = []
    for i, prior in enumerate(items):
        if i == index:
            continue
        label = ', '.join(t.headline(prior))
        path = 'weekly.html' if i == 0 else f'weekly/{prior["friday"]}.html'
        lines.append(f'<li><time datetime="{prior["asof"]}">{t.fmt(prior["asof"])}</time>'
                     f'<a href="{prefix}{path}">{label}</a></li>')
    return '<section id="past"><h2>다른 주의 분석</h2><ul>'+''.join(lines)+'</ul></section>'


def render(items, index, paths):
    item = items[index]
    prefix = '../' if index else ''
    ref, date = item['indexDate'], item['asof']
    title, counter = t.headline(item)
    counts = t.counts(item)
    lead = (f'{t.fmt(ref)} 기준 서울 아파트 매매지수 변동률은 {t.pct(item["values"]["서울"]["now"])}입니다. '
            f'상승 {counts[0]}곳, 보합 {counts[1]}곳, 하락 {counts[2]}곳의 실거래 구성과 계약 전 추정가의 오차를 분석합니다.')
    note = item['notes']
    named = len(note['places']) if note else 0
    coverage = (f'한국부동산원 발표와 대조한 {named}개 구에는 구체적인 동 이름도 표시합니다.' if named
                else '이번 호에는 거래 자료로 확인할 수 있는 요인만 실었습니다.')
    bulletin = (f'<a href="{escape(weekly_notes.source(note["seq"]))}">이번 조사 보도자료</a>에서 '
                '조사일·발표일·구별 매매 변동률과 동 이름이 확인되는 내용만 인용했습니다.' if named else '')
    since = (t.day(date)-t.day(item['published'])).days
    delay = (f'<p class="warning">발행일 기준 가장 최근에 확인된 발표는 {t.fmt(item["published"])}입니다. '
             '지도의 변동률은 해당 조사 기준입니다.</p>' if since >= 7 else '')
    archive_banner = ('<p class="archive">지난 호입니다. 발행 당시 집계를 유지합니다. '
                      '<a href="../weekly.html">최신 분석 읽기 →</a></p>' if index else '')
    a, b = t.windows(item)
    city = item['values']['서울']['sales']
    sales = (t.comparison_table(city, '서울 전체') + f'<p>{t.effects(city)}</p><p>{t.paired_text(city)}</p>'
             if 'pct' in city else '<p>'+t.scarce(city)+'</p>')
    url = BASE + (f'weekly/{item["friday"]}.html' if index else 'weekly.html')
    schema = {'@context':'https://schema.org', '@type':'Article', 'inLanguage':'ko-KR',
              'headline':title+', '+counter, 'datePublished':date, 'dateModified':date,
              'author':{'@type':'Organization', 'name':'서울아파트랩', 'url':'https://hardids.github.io/'},
              'mainEntityOfPage':url, 'description':lead}
    return TEMPLATE.substitute(
        title=f'{title}, {counter} | 서울 아파트 주간 분석 {t.fmt(date)}', description=lead,
        url=url, prefix=prefix, home=prefix or './', current='' if index else 'aria-current="page"',
        schema=json.dumps(schema, ensure_ascii=False).replace('<', r'\u003c'), archive_banner=archive_banner,
        date=date, asof=t.fmt(date), headline=title, counter=counter, intro=t.intro(item),
        chart=weekly_graph.trend(item), ref=t.fmt(ref), map=weekly_graph.region(paths, item),
        legend=weekly_graph.legend(item), delay=delay, short_ref=t.short(ref),
        past_link='<a href="#past">다른 호</a>' if len(items)>1 else '', before=a, after=b,
        breadth=t.breadth(item), transactions=sales, case=t.feature(item, prefix), mention_coverage=coverage,
        districts='\n'.join(row(item, g, bool(index)) for g in SEOUL),
        checks=checks(item), holdout=holdout(item), release=t.fmt(item['published']), bulletin=bulletin,
        record=f'{prefix}weekly/{item["friday"]}.json', archives=history(items, index))


def publish(data, dest):
    items = weekly_data.editions(data, weekly_data.load(dest/'market-series.json'))
    current = items[0]
    paths = weekly_graph.boundaries(data['districts'])
    archive = dest/'weekly'
    archive.mkdir(exist_ok=True)
    for i, item in enumerate(items):
        output = archive/(item['friday']+'.html') if i else dest/'weekly.html'
        output.write_text(render(items, i, paths), encoding='utf8')
        (archive/(item['friday']+'.json')).write_text(weekly_data.encode(item), encoding='utf8')
    (dest/'weekly.json').write_text(weekly_data.encode(current), encoding='utf8')
    teaser = (f'<div class="marketShift"><strong>주간 분석 · {t.fmt(current["asof"])}</strong>'
              '<p>'+', '.join(t.headline(current))+'</p>'
              '<a class="plainLink" href="weekly.html">자치구별 변동 요인과 예측 검증 보기 →</a></div>')
    reader_report.publish(data, dest, weekly=dict(teaser=teaser, date=current['asof'],
                                                  districts={g:t.profile_block(current, g) for g in SEOUL}))
