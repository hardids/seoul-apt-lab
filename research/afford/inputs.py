"""Create quarterly, trailing-only indicators of household housing affordability."""
import argparse
import csv
import json
import math
from pathlib import Path
import re
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'research/long_cycle'))
sys.path.insert(0,str(ROOT/'pipeline'))
from prepare import load as history, offset
from credit_regime import load_credit

KB = 'https://data-api.kbland.kr/bfmstat/weekMnthlyHuseTrnd/'
HF = 'https://houstat.hf.go.kr/research/portal/theme/themeStatPage.do'
BIS = 'https://stats.bis.org/api/v1/data/WS_LONG_CPI/M.KR.771'
FRED = 'https://fred.stlouisfed.org/data/LCEAPR03KRQ189N'
COLUMNS = ('logPIR','logKHAI','gap36','realShort','realMortgage','income12','median12',
           'earnings12','trendGap')
# Early quarters for which neither the series nor its required lookback exists.
FIRST = (20081001, 20041001, 19890401, 19910401, 20080701, 20091001, 20100701,
         19910101, 19910401)


def download(folder):
    import requests
    folder.mkdir(parents=True,exist_ok=True)
    params = dict(statblId='T186503126543136',dtadvsVal='OD',indexCall='Y',chkItms=['10001','10002'],
                  wrttimeType='B',wrttimeLastestVal='1',dtacycleCd='QY',wrttimeStartYear='2004',
                  wrttimeEndYear='2026',wrttimeStartQt='01',wrttimeEndQt='04',wrttimeOrder='A',
                  isSumavgYn='true')
    for name, url in [('mort.json',KB+'husScurlnPir'), ('hai.json',KB+'HAI'), ('kh.json',HF),
                      ('bis.csv',BIS+'?format=csv'), ('LCEAPR03KRQ189N.html',FRED)]:
        path = folder/name
        if not path.exists():
            reply = requests.post(url,data=params,timeout=30) if url==HF else requests.get(url,timeout=30)
            reply.raise_for_status()
            with path.open('xb') as f:
                f.write(reply.content)


def unique(rows):
    values = list(rows)
    if not values or len(dict(values)) != len(values) or not all(math.isfinite(v) for _,v in values):
        raise ValueError('Empty, duplicate or invalid series')
    return dict(values)


def load(folder, raw):
    historic = history(raw)
    def read(name):
        return (folder/name).read_text(encoding='utf8')
    pir = json.loads(read('mort.json'))['dataBody']['data']
    seoul, = [r for r in pir['데이터리스트'] if r['지역코드']=='1100000000' and r['지역명']=='서울']
    def kb(key):
        return unique((int(t),x[key]) for t,x in zip(pir['날짜리스트'],seoul['dataList'],strict=True))
    hai = json.loads(read('hai.json'))['dataBody']['data']['주담보월소득리스트']
    hf = json.loads(read('kh.json'))['data']['CHART_DATA']
    wages = re.findall(r'<th scope="row"[^>]*>([0-9-]{10})</th>\s*<td[^>]*>([^<]+)</td>',
                       read('LCEAPR03KRQ189N.html'))
    cpi = csv.DictReader(read('bis.csv').splitlines())
    d = dict(pir=kb('KB아파트PIR'),income=kb('가구소득'),home=kb('주택가격'),
             median=unique((int(r['기준날짜']),r['중위가구월소득금액']) for r in hai),
             khai=unique((int(r['YYYY'])*100+int(r['XX'])*3,float(r['DTA_VAL'])) for r in hf
                         if r['STATBL_ID']=='T186503126543136' and r['ITM_ITM_NM']=='서울'
                         and r['DTADVS_CD']=='OD'),
             cpi=unique((int(r['TIME_PERIOD'].replace('-','')),float(r['OBS_VALUE'])) for r in cpi
                        if (r['FREQ'],r['REF_AREA'],r['UNIT_MEASURE'])==('M','KR','771')),
             wages=unique((offset(int(t[:4]+t[5:7]),2),float(v.replace(',',''))) for t,v in wages
                          if v.strip() not in ('.','-','')),
             mortgage={ym:rate for ym,day,num,rate in load_credit()['mortgage']},
             sale=historic['sale'],rent=historic['rent'],short=historic['cd'])
    anomalous = [ym for ym,v in d['pir'].items() if abs(v-d['home'][ym]/d['income'][ym]) > .01]
    if anomalous != [201709]:
        raise ValueError(f'Review revised PIR inputs: {anomalous}')
    return d


def overheating(sale, month):
    # Fit a log-linear trend on earlier months only. A trailing 60-120 month
    # window is available from Jan 1991. Never fit a two-sided smoother.
    old = [math.log(sale[offset(month,-j)]) for j in range(120,0,-1) if offset(month,-j)>=198601]
    if len(old)<60:
        raise ValueError('Need five prior years for a trend')
    t = np.arange(-len(old),0,dtype=float)
    slope = np.dot(t-t.mean(),old-np.mean(old))/np.sum((t-t.mean())**2)
    return math.log(sale[month])-(np.mean(old)-slope*t.mean())


def features(source, t, correction=False):
    m = offset(t//100,-3)   # two complete months for market prices and CPI
    q = offset(t//100,-7)   # two complete quarters after quarter end
    w = offset(t//100,-10)  # three complete quarters after the wage reference
    loan = offset(t//100,-5)  # prior Feb/May/Aug/Nov with sufficient CPI lag
    def growth(key,ym,months=12):
        return math.log(source[key][ym]/source[key][offset(ym,-months)])
    def pir():
        ratio = source['pir'][q]
        if correction and q==201709:
            ratio = source['home'][q]/source['income'][q]
        return math.log(ratio)
    compute = [pir, lambda:math.log(source['khai'][q]),
               lambda:growth('sale',m,36)-growth('rent',m,36),
               lambda:source['short'][m]-source['cpi'][m],
               lambda:source['mortgage'][loan]-source['cpi'][loan],
               lambda:growth('income',q), lambda:growth('median',q),
               lambda:growth('wages',w), lambda:overheating(source['sale'],m)]
    vals = [round(fn(),8) if t>=first else None for first,fn in zip(FIRST,compute,strict=True)]
    return dict(t=t,month=m,quarter=q,wages=w,mortgage=loan,x=vals)


def build(source):
    dates = [offset(198804,3*j)*100+1 for j in range(146)]
    rows = [features(source,t) for t in dates]
    corrected = features(source,20180401,True)
    if corrected['quarter']!=201709 or dates[-1]!=20240701:
        raise ValueError('Unexpected data timeline')
    return dict(columns=COLUMNS, rows=rows, sensitivity=corrected)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sources',type=Path)
    parser.add_argument('historical',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--fetch',action='store_true')
    args = parser.parse_args()
    if args.fetch:
        download(args.sources)
    inputs = build(load(args.sources,args.historical))
    with args.output.open('x', encoding='utf8') as f:
        json.dump(inputs,f,allow_nan=False,separators=(',',':'))
        f.write('\n')
