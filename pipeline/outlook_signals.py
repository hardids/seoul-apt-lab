"""Publication-dated national indicators for the horizon models (Bank of Korea)."""
from io import BytesIO
import re
from urllib.parse import urljoin

from training import before

BOK = 'https://www.bok.or.kr'
POLICY = BOK+'/portal/singl/baseRate/list.do'


def policy_history(html):
    matches = re.findall(r'<td class="fb">(\d{4})</td>\s*<td>(\d{2})월 (\d{2})일</td>\s*<td>([0-9.]+)</td>',html)
    rows = [[int(y+m+d),float(r)] for y,m,d,r in reversed(matches)]
    if (len(rows)<30 or sorted({d for d,r in rows})!=[d for d,r in rows]
            or any(not 0<=r<20 for d,r in rows)):
        raise ValueError('Incomplete BOK policy history')
    return rows


def extract(text):
    text = re.sub(r'\s+', '', text)
    if '주택가격전망CSI' not in text:
        raise ValueError('Not a housing survey release')
    found = re.search(r'주택가격전망CSI(?:\(|는|와임금수준전망CSI[는도]각각)(\d{2,3})',text)
    inflation = re.findall(r'기대인플레이션율(?:\(향후1년\)|[1-9]\))?((?:\d\.\d){5,13})',text)
    if not found or not inflation:
        raise ValueError('Missing survey indicators')
    csi = int(found[1])
    values = {float(v[-3:]) for v in inflation}
    if not 30<csi<180 or len(values)!=1 or not 0<min(values)<12:
        raise ValueError('Ambiguous survey indicators')
    return csi, values.pop()


def releases(html):
    from bs4 import BeautifulSoup
    result = {}
    for li in BeautifulSoup(html,'html.parser').select('li.bbsRowCls'):
        title = li.select_one('a.title')
        if not title or '/B0000501/' not in title['href']:
            continue
        m = re.fullmatch(r'(20\d\d)년(\d{1,2})월소비자동향조사결과',
                         re.sub(r'\s+','',title.get_text()))
        if not m:
            continue
        ym = int(m[1])*100+int(m[2])
        day = int(re.sub(r'\D','',li.select_one('.date').get_text()))
        ident = int(re.search(r'nttId=(\d+)',title['href'])[1])
        if day//100!=ym or ym in result:
            raise ValueError('Ambiguous BOK survey date')
        result[ym] = [day,ident]
    if len(result)<3:
        raise ValueError('Missing BOK survey calendar')
    return result


def survey_report(session, fetch, ym, ident):
    from bs4 import BeautifulSoup
    from pypdf import PdfReader
    html = fetch(session,BOK+'/portal/bbs/B0000501/view.do',dict(menuNo=201263,nttId=ident))
    links = [a for a in BeautifulSoup(html,'html.parser').select('a[href]')
             if a['href'].startswith('/fileSrc/portal/') and a['href'].lower().endswith('.pdf')]
    if len(links)!=1:
        links = [a for a in links if re.search('소비자동향|CSI',re.sub(r'\s','',' '.join(
                 (a.get('title',''),a.get_text()))))]
    if len(links)!=1:
        raise ValueError('Missing national BOK report')
    blob = fetch(session,urljoin(BOK,links[0]['href']))
    doc = PdfReader(BytesIO(blob))
    text = ''.join(page.extract_text() for page in doc.pages)
    if f'{ym//100}년{ym%100}월' not in re.sub(r'\s+','',text):
        raise ValueError('Unexpected survey month')
    return extract(text)


def collect_signals(session,fetch,prior,asof):
    """An unavailable optional feed disables macro challengers, not the price site."""
    try:
        blob = fetch(session,POLICY,dict(dataSeCd='01',menuNo=200656))
        policy = policy_history(blob.decode('utf8'))
        old = prior['policy']
        if not old or policy[:len(old)]!=old:
            raise ValueError('Review changed BOK policy history')
        news = releases(fetch(session,BOK+'/portal/singl/newsData/listCont.do',
                        dict(menuNo=201263,searchKwd='월 소비자동향조사 결과',
                             pageUnit=12,pageIndex=1,searchCnd=1)))
        past = {row[0]:row for row in prior['survey']}
        # Keep publication days, including today's news for use starting tomorrow.
        for ym,(published,ident) in sorted(news.items()):
            if published>asof or ym<max(past):
                continue
            if ym in past and past[ym][1:3]==[published,ident]:
                continue
            past[ym] = [ym,published,ident,*survey_report(session,fetch,ym,ident)]
        if max(news)<max(past) or past[max(past)][1]<before(asof,52):
            raise ValueError('Stale BOK consumer survey')
        return dict(policy=policy,survey=[past[k] for k in sorted(past)],checked=asof)
    except Exception as exc:
        # Discard a partial update. A cached observation cannot masquerade as fresh.
        print('Horizon feed unavailable:',type(exc).__name__,str(exc)[:110],flush=True)
        return dict(prior,checked=None)
