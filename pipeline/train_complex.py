"""Offline fit for the relative component. Input is the official MOLIT Seoul CSV export."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import csv
import datetime as dt
import gzip
import json
import math
from pathlib import Path

import numpy as np

from complex_outlook import (FEATURES, VERSION, LAG, adjustment, buckets, design,
                             identity, paired, trends)
from outlook import MONTHS, date, endpoints, features, predict, series, stamp, shift
from training import before


def transactions(root, apts):
    ids = {tuple(a):i for i,a in enumerate(apts)}
    rows = []
    counts = Counter()
    for y in range(2006,2027):
        files = sorted(root.glob(f'{y}*.csv.gz'))
        if [f.name for f in files] not in ([f'{y}.csv.gz'],[f'{y}-1.csv.gz',f'{y}-2.csv.gz']):
            raise ValueError(f'Expected one year or two half years for {y}')
        for path in files:
            with gzip.open(path,'rt',encoding='cp949',newline='') as f:
                reader = csv.reader(f)
                header = []
                for row in reader:
                    if row and row[0]=='NO':
                        head = row
                        break
                    if row:
                        header.append(row[0])
                else:
                    raise ValueError('Missing MOLIT columns')
                if ('실거래구분 : 아파트(매매)' not in header or '시도 : 서울특별시' not in header
                        or not any(s.startswith(f'계약일자 : {y}-') for s in header)):
                    raise ValueError('Unexpected MOLIT export filters')
                if [head[j] for j in (1,2,5,6,7,8,9,11,14,16,17)] != [
                    '시군구','번지','단지명','전용면적(㎡)','계약년월','계약일','거래금액(만원)','층','건축년도','해제사유발생일','거래유형']:
                    raise ValueError('Unexpected MOLIT schema')
                for r in reader:
                    if not r or r[16].strip() not in {'','-'} or r[17].strip()=='직거래':
                        continue
                    if r[17].strip() not in {'중개거래','-',''} or not r[14].isdigit():
                        continue
                    when = int(r[7])*100+int(r[8])
                    if when//10000!=y or not r[1].startswith('서울특별시 '):
                        raise ValueError('Unexpected region or year')
                    if len(files)==2 and (when//100%100<=6) != path.name.endswith('-1.csv.gz'):
                        raise ValueError('Overlapping half-year exports')
                    gu,dong = r[1].removeprefix('서울특별시 ').strip().split(' ',1)
                    i = ids.get((gu,dong,r[5].strip(),r[2].strip(),int(r[14])))
                    if i is None or not r[11].lstrip('-').isdigit() or int(r[11])<=0:
                        continue
                    area,price = float(r[6]),int(r[9].replace(',',''))
                    if not 0<area<1500 or not 0<price<100000000:
                        raise ValueError('Invalid transaction price or area')
                    rows.append((i,when,area,int(r[11]),price))
                    counts[y]+=1
        if counts[y]<1000:
            raise ValueError(f'Too few matched transactions in {y}')
        print(y,counts[y],flush=True)
    return sorted(rows,key=lambda r:r[1])


def panel(rows, bundle, macro, asof):
    facts = {i:identity(bundle,i) for i in range(len(bundle['apts']))}
    days = [row[1] for row in rows]
    def between(a,b):
        return rows[bisect_left(days,a):bisect_left(days,b)]
    dates,names,local,city = series(macro,bundle['meta']['counts'],asof)
    x = features(dates,local,city)
    ends = {m:endpoints(dates,m) for m in MONTHS}
    by_month = {m:[] for m in MONTHS}
    origin = dt.date(2009,4,1)
    while stamp(shift(origin,6))<=before(asof,LAG):
        start = stamp(origin)
        changes = trends(between(before(start,3*365+LAG),start),start)
        inputs = design(facts,changes,start,changes)
        anchor = buckets(between(start,stamp(shift(origin,3))))
        week = bisect_right(dates,origin-dt.timedelta(days=14))-1
        for m in MONTHS:
            stop = stamp(shift(origin,m+3))
            if stop>before(asof,LAG):
                continue
            target = buckets(between(stamp(shift(origin,m)),stop))
            # The original district forecast uses only indices available at the origin.
            district = (dict(zip(names,predict(dates,local,x,ends[m],week,m)[0]))
                        if start>=20180101 else dict.fromkeys(names,0))
            groups = defaultdict(list)
            for i in sorted(inputs.keys() & anchor.keys() & target.keys()):
                actual,n = paired(target[i],anchor[i])
                if n:
                    groups[facts[i][0]].append((i,inputs[i],actual))
            for gu, group in groups.items():
                if len(group)<2:
                    continue
                by_month[m].append((start,before(stop,1),gu,float(district[gu]),group))
        print('Quarter',start,len(inputs),flush=True)
        origin = shift(origin,3)
    return by_month


def fit(blocks, cutoff):
    # Realized outcomes must be at least one reporting lag old. Remove the
    # common gu/quarter movement from both sides before fitting slopes.
    xs,ys,weights,through = [],[],[],0
    last = before(cutoff,LAG)
    total = Counter()
    for start,end,gu,forecast,group in blocks:
        if end<=last:
            total[start]+=len(group)
    for start,end,gu,forecast,group in blocks:
        if end>last:
            continue
        x = np.asarray([g[1] for g in group])
        y = np.asarray([g[2] for g in group])
        y = np.clip(y-np.median(y),-.20,.20)
        xs.append(x-x.mean(axis=0))
        ys.append(y-y.mean())
        weights.extend([1/max(250,total[start])]*len(y))
        through = max(end,through)
    X,Y = np.vstack(xs),np.concatenate(ys)
    weight = np.asarray(weights)/sum(weights)
    sd = np.maximum(1e-6,np.sqrt(weight@(X*X)))
    z = X/sd
    cross = z.T*weight
    coef = np.linalg.solve(cross@z+np.eye(len(sd)),cross@Y)/sd
    return dict(coef=[round(float(v),10) for v in coef], trained=len(Y), through=through)


def validate(blocks, months):
    # Refits are quarterly. Cross-sectional comparisons and total return
    # comparisons are distinct since a district path also carries index error.
    scores, dates, ids = [],set(),set()
    coefs = {}
    for start,_,gu,forecast,group in blocks:
        if start<20180101:
            continue
        if start not in coefs:
            coefs[start] = fit(blocks,start)['coef']
        delta = np.array([adjustment(g[1],coefs[start],months) for g in group])
        actual = np.asarray([g[2] for g in group])
        new = forecast+delta
        base = forecast-actual
        err = new-actual
        adjusted = np.abs(np.expm1(err))
        old = np.abs(np.expm1(base))
        rel = actual-actual.mean()
        scores.extend(zip(adjusted,old,np.abs(delta-delta.mean()-rel),np.abs(rel),
                          np.abs(np.expm1(-err))))
        ids.update(g[0] for g in group)
        dates.add(start)
    e = 100*np.asarray(scores)
    avg = [round(float(t),4) for t in e.mean(axis=0)]
    return dict(first=min(dates),last=max(dates),quarters=len(dates),n=len(e),complexes=len(ids),
                mape=avg[0],baseline=avg[1],relative=avg[2],uniform=avg[3],
                error80=round(float(np.quantile(e[:,4],.80)),3))


def train(rows,bundle,macro):
    asof = bundle['meta']['last']
    blocks = panel(rows,bundle,macro,asof)
    periods = {}
    for m,groups in blocks.items():
        model = fit(groups,asof)
        model['validation'] = validate(groups,m)
        periods[str(m)] = model
    end = max(v['through'] for v in periods.values())
    return dict(version=VERSION,features=list(FEATURES),catalog=bundle['meta']['run'],
                asof=asof,first=rows[0][1],last=end,sales=sum(r[1]<=end for r in rows),periods=periods)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path,help='MOLIT csv.gz by year or half-year')
    parser.add_argument('bundle',type=Path,help='public prices.bin for the same catalog')
    parser.add_argument('macro',type=Path,help='matching market-series.json')
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    data = json.load(gzip.open(args.bundle))
    history = transactions(args.directory,data['apts'])
    model = train(history,data,json.loads(args.macro.read_text(encoding='utf8')))
    text = json.dumps(model,indent=2,ensure_ascii=False,allow_nan=False)+'\n'
    print(text)
    with args.output.open('x',encoding='utf8') as output:
        output.write(text)
