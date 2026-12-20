"""Build Seoul index returns and lagged financial conditions for an offline replay."""
import argparse
import datetime as dt
import json
import math
from pathlib import Path
import re

import numpy as np

KB = 'https://data-api.kbland.kr/bfmstat/weekMnthlyHuseTrnd/priceIndexOnlyMonthAptExcel'
FRED = 'https://fred.stlouisfed.org/data/'
SERIES = {'cd':'IR3TIB01KRM156N', 'call':'IRSTCI01KRM156N', 'usd':'EXKOUS',
          'equity':'SPASTT01KRM661N', 'national':'QKRN628BIS', 'credit':'QKRHAM770A',
          'discount':'INTDSRKRM193N'}
COLUMNS = ['sale6', 'sale24', 'saleMinusRent12', 'rent24', 'equity12', 'wonPerDollar12',
           'discountChange12', 'cdChange12', 'termSpread', 'national12', 'debtRatioChange12']


def download(root):
    import requests
    root.mkdir(exist_ok=True, parents=True)
    for key, code in [('sale','01'), ('rent','02'), *SERIES.items()]:
        dst = root/(key+'.source')
        if dst.exists():
            continue
        if key in ('sale','rent'):
            params = {'매매전세코드':code, '매물종별구분':'01', '월간주간구분코드':'01', '지역코드':''}
            r = requests.get(KB, params=params, timeout=35)
        else:
            r = requests.get(FRED+code, timeout=35)
        r.raise_for_status()
        with dst.open('xb') as f:
            f.write(r.content)


def load(root):
    output = {}
    for key in ['sale','rent',*SERIES]:
        v = (root/(key+'.source')).read_text(encoding='utf8')
        if key in ('sale', 'rent'):
            data = json.loads(v)['dataBody']['data']
            seoul, = [g for g in data['데이터리스트'] if g['지역코드'] == '1100000000']
            if seoul['지역명'] != '서울':
                raise ValueError('Check KB region')
            values = [(int(row['기준날짜']), row['데이터']) for row in seoul['dataList']]
        else:
            raw = re.findall(r'<th scope="row"[^>]*>([0-9-]{10})</th>\s*<td[^>]*>([^<]+)</td>', v)
            values = [(int(s[:4]+s[5:7]), float(x.replace(',', ''))) for s,x in raw
                      if x.strip() not in ('.','-','')]
        if not values or len(dict(values)) != len(values) or not all(math.isfinite(x) and x>0 for _,x in values):
            raise ValueError('Invalid observations for '+key)
        output[key] = dict(values)
    return output


def offset(ym, n):
    y,m = divmod(ym,100)
    year,month = divmod(y*12+m-1+n,12)
    return 100*year+month+1


def features(s, t):
    # Monthly observation through month t-3, quarterly through quarter t-3.
    # FRED dates BIS values at the beginning of each quarter.
    last = offset(t//100,-3)
    q = offset(t//100,-9)
    def delta(key, lag=12, at=last):
        return s[key][at]-s[key][offset(at,-lag)]
    def growth(key, lag=12, at=last):
        return math.log(s[key][at]/s[key][offset(at,-lag)])
    return [growth('sale',6), growth('sale',24), growth('sale')-growth('rent'),
            growth('rent',24), growth('equity'), growth('usd'), delta('discount'),
            delta('cd') if last >= 199201 else None,
            s['cd'][last]-s['call'][last] if last >= 199101 else None,
            growth('national',12,q), delta('credit',12,q)]


def index_target(s,t):
    def level(lag):
        return np.mean([s['sale'][offset(t//100,lag+j)] for j in range(3)])
    return math.log(level(24)/level(0))


def panel(s):
    # Cover every usable quarter. No 2-year forward index after 2024 Q3 is used.
    rows = []
    t = 19880401
    while t <= 20240701:
        first_unseen = offset(t//100,27)
        end = int((dt.date(first_unseen//100, first_unseen%100, 1)-dt.timedelta(days=1)).strftime('%Y%m%d'))
        values = features(s,t)
        rows.append(dict(t=t, end=end, monthly=offset(t//100,-3), quarterly=offset(t//100,-9),
                         x=[round(z,9) if z is not None else None for z in values],
                         indexReturn=round(index_target(s,t),9)))
        t = offset(t//100,3)*100+1
    return dict(columns=COLUMNS, rows=rows, sources={k:[min(v),max(v),len(v)] for k,v in s.items()})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('raw', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    if args.fetch:
        download(args.raw)
    result = panel(load(args.raw))
    with args.output.open('x', encoding='utf8') as f:
        json.dump(result, f, ensure_ascii=False, allow_nan=False, indent=1)
