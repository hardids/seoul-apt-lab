"""Public Seoul pure-jeonse contracts, BOK mortgage releases and REB weekly prices."""
import datetime as dt
import gzip
from io import BytesIO
import json
import math
from pathlib import Path
import re
import time
from urllib.parse import urljoin

import requests

from training import before
from outlook_signals import collect_signals
from regional_data import collect as collect_regional

ROOT=Path(__file__).resolve().parent.parent
BOK='https://www.bok.or.kr'
REB='https://www.reb.or.kr/r-one/portal/bbs/'
SEOUL='https://land.seoul.go.kr/land/rent/getRentPriceExcel.do'
MAX_OVERSIZED_RENTS = 10
MAX_OVERSIZED_SHARE = .001


def ymd(date):
    return int(date.strftime('%Y%m%d'))


def parse_rents(blob,gu,first,last):
    """The workbook uses continuation rows for the same unit across years."""
    import xlrd
    sheet=xlrd.open_workbook(file_contents=blob,on_demand=True).sheet_by_index(0)
    if sheet.row_values(0)[1:6]!=['지번','전용면적','계약일','계약기간','보증금']:
        raise ValueError(f'{gu}: unexpected rent workbook')
    prev=None
    rows=[]
    oversized=0
    for j in range(1,sheet.nrows):
        name,lot,area,dates,_,prices=map(lambda v:str(v).strip(),sheet.row_values(j)[:6])
        if name:
            m=re.fullmatch(r'(.+)\s*\[(\d{4})\]',name,re.S)
            prev=[gu,m[1].strip(),lot,int(m[2]),float(area)] if m and area else None
        if not dates or prev is None:
            continue
        for when,deposit in zip(dates.split(),prices.split(),strict=True):
            d=int('20'+when.replace('.',''))
            price=int(deposit.replace(',',''))
            if not first<=d<=last or price<=0 or not math.isfinite(prev[4]) or prev[4]<=0:
                raise ValueError(f'{gu}: invalid rent observation')
            # Isolated oversized units have occurred in the Seoul export. Keep
            # their identity through continuation rows, but never infer an area.
            if prev[4]>=1500:
                oversized+=1
                continue
            rows.append([*prev,d,price])
    if oversized:
        print(gu,oversized,'jeonse contracts excluded for oversized area',flush=True)
        if oversized>MAX_OVERSIZED_RENTS or oversized>MAX_OVERSIZED_SHARE*(len(rows)+oversized):
            raise ValueError(f'{gu}: too many oversized rent observations')
    if (len(rows)<100 or len({r[5]//100 for r in rows})<12
            or min(r[5] for r in rows)>before(first,-31)):
        raise ValueError(f'{gu}: incomplete jeonse workbook')
    return rows


def rate_links(html):
    from bs4 import BeautifulSoup
    result={}
    for li in BeautifulSoup(html,'html.parser').select('li.bbsRowCls'):
        title=li.select_one('a.title')
        if not title:continue
        m=re.search(r'(20\d{2})년\s*(\d+)월\s*금융기관\s*가중평균금리',title.get_text(strip=True))
        if not m:continue
        date=int(re.sub(r'\D','',li.select_one('.date').get_text()))
        ym=int(m[1])*100+int(m[2])
        ident=int(re.search(r'nttId=(\d+)',title['href'])[1])
        result[ym]=(date,ident)
    if len(result)<25:raise ValueError('Missing BOK rate releases')
    return result


def rate_value(blob,ym):
    from pypdf import PdfReader
    # Table I, deposit banks, loans newly originated. Last level precedes MoM delta.
    doc=PdfReader(BytesIO(blob))
    for page in list(doc.pages)[:4]:
        s=re.sub(r'\s','',page.extract_text()).replace('−','-')
        m=re.search(r'주택담보대출((?:\d\.\d{2}){5})([+-]?\d\.\d{2})금리차',s)
        if not m:continue
        vals=list(map(float,re.findall(r'\d\.\d{2}',m[1])))
        if (f'{ym//100}년{ym%100}월' not in s or '신규취급액' not in s
                or abs(vals[-1]-vals[-2]-float(m[2]))>.011 or not 0<vals[-1]<10):
            raise ValueError('Inconsistent BOK mortgage data')
        return vals[-1]
    raise ValueError(f'No new mortgage loan rate in BOK {ym}')


def release_calendar(data):
    result={}
    for item in data['data']:
        m=re.search(r'(20\d\d)년\s*(\d{1,2})월\s*(\d{1,2})일',item['bbsTit'])
        if not m:continue
        ref=dt.date(*map(int,m.groups()))
        pub=dt.date.fromisoformat(item['userDttm'])
        if 0<=(pub-ref).days<14:
            result[ymd(ref)]=ymd(pub)
    return result


def parse_weekly(blob,calendar,districts):
    import openpyxl
    workbook=openpyxl.load_workbook(BytesIO(blob),read_only=True,data_only=True)
    try:
        rows=workbook['매매지수'].iter_rows(values_only=True)
        next(rows)
        head=[str(v).strip() for v in next(rows)]
        start=head.index('서울')
        # Take only Seoul's section, not a same-named district elsewhere.
        cols={g:head.index(g[:-1],start,start+34) for g in districts}
        cols['서울']=start
        series=[]
        names=sorted(cols)
        history=[]
        for row in rows:
            if not isinstance(row[0],dt.date):continue
            ref=ymd(row[0])
            if ref>max(calendar):continue
            values={g:round(float(row[c]),6) for g,c in cols.items()}
            if any(not 0<v<1000 for v in values.values()):raise ValueError('Invalid REB index')
            history.append([ref,*(values[g] for g in names)])
            if ref in calendar:
                series.append([ref,calendar[ref],values])
        if len(series)<120 or series[-1][0]!=max(calendar):
            raise ValueError('Incomplete REB series')
        return series, dict(columns=names, rows=history)
    finally:
        workbook.close()


def fetch(session,url,params=None):
    # Seoul can close the connection between workbooks. Match the sales
    # collector's backoff while keeping other releases on their shorter retry.
    delays=(12,35,75,120,0) if url==SEOUL else (10,35,0)
    for delay in delays:
        try:
            r=session.get(url,params=params,timeout=(12,120))
            r.raise_for_status()
            return r.content
        except requests.RequestException as exc:
            if not delay:raise
            source=(params or {}).get('sggCd',url)
            print(f'{source} {type(exc).__name__}, retrying in {delay}s',flush=True)
            time.sleep(delay)


def macro(session,districts,seed):
    from bs4 import BeautifulSoup
    releases=rate_links(fetch(session,BOK+'/portal/singl/newsData/listCont.do',
        dict(menuNo=201263,searchKwd='금융기관 가중평균금리',pageUnit=50,pageIndex=1,searchCnd=1)))
    prior={r[0]:r for r in seed.get('rates',[])}
    rates=[]
    for ym,(date,ident) in sorted(releases.items())[-33:]:
        if ym in prior and prior[ym][1:3]==[date,ident]:
            rates.append(prior[ym])
            continue
        html=fetch(session,BOK+'/portal/bbs/B0000501/view.do',dict(menuNo=200690,nttId=ident))
        link=next(a for a in BeautifulSoup(html,'html.parser').select('a[href$=".pdf"]')
                  if '가중평균' in a.get_text(strip=True))
        if not link['href'].startswith('/fileSrc/portal/'):raise ValueError('Unexpected BOK report URL')
        rate=rate_value(fetch(session,urljoin(BOK,link['href'])),ym)
        rates.append([ym,date,ident,rate])
        time.sleep(1)
    press=json.loads(fetch(session,REB+'pres/searchBulletin.do',
                           dict(bbsCd='PRES',page=1,rows=165,listSubCd='PRES01')))
    calendar=release_calendar(press)
    notice=json.loads(fetch(session,REB+'rpt/selectBulletin.do',dict(bbsCd='RPT',seq=3140)))['data']
    report=next(f for f in notice['files'] if f['fileExt']=='xlsx' and '주간아파트' in f['viewFileNm'])
    seq=int(report['fileSeq'])
    if seed.get('report')==seq and seed['weekly'][-1][0]==max(calendar) and seed.get('indexHistory'):
        weekly=seed['weekly']
        history=seed['indexHistory']
    else:
        blob=fetch(session,REB+'rpt/downloadAttachFile.do',dict(bbsCd='RPT',seq=3140,fileSeq=seq))
        weekly,history=parse_weekly(blob,calendar,districts)
    return dict(rates=rates,weekly=weekly,report=seq,indexHistory=history)


def collect():
    with gzip.open('window.json.gz','rt',encoding='utf8') as f:
        window,_,_=json.load(f)
    with gzip.open(ROOT/'prices.bin','rt',encoding='utf8') as f:
        districts={r['properties']['SIG_CD']:r['properties']['SIG_KOR_NM']
                   for r in json.load(f)['districts']['features']}
    first,last=window['historyFirst'],window['last']
    seed=json.loads((ROOT/'market-series.json').read_text(encoding='utf8'))
    with requests.Session() as session:
        session.headers.update({'User-Agent':'SeoulAptLab/1.0 (+https://github.com/hardids/seoul-apt-lab)'})
        series=macro(session,districts.values(),seed)
        series['outlookSignals']=collect_signals(session,fetch,seed.get('outlookSignals',{}),last)
        series['regional']=collect_regional(session,fetch,seed.get('regional',{}),districts.values(),last)
        today=dt.datetime.strptime(str(last),'%Y%m%d').date()
        if series['rates'][-1][1]<ymd(today-dt.timedelta(days=52)) or series['weekly'][-1][1]<ymd(today-dt.timedelta(days=18)):
            raise ValueError('Stale external indicators')
        rents=[]
        for code,gu in sorted(districts.items()):
            blob=fetch(session,SEOUL,dict(sggCd=code,bjdongCd='',selectGubun=2,rentCd=1,rnCd='',
                       startDate=first,endDate=last,bldgNm='',selectJWGubun=1,bldgGbn='AP'))
            entries=parse_rents(blob,gu,first,last)
            rents.extend(entries)
            print(gu,len(entries),'jeonse contracts',flush=True)
            time.sleep(4)
    Path('market-series.json').write_text(json.dumps(series,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8')
    with gzip.open('rents.json.gz','wt',encoding='utf8',compresslevel=3) as f:
        json.dump([last,rents],f,ensure_ascii=False,separators=(',',':'))
    print(series['rates'][-1],series['weekly'][-1][:2],len(rents),flush=True)


if __name__=='__main__':
    collect()
