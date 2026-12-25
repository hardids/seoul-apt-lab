"""Select horizon forecasts separately from the current-price model."""
from collections import defaultdict
import datetime as dt
import gzip
import json
import math
from pathlib import Path
from statistics import median

import numpy as np

from complex_outlook import LAG, buckets, contribution, paired
from forecast_log import STORE, daily_files, floor_band
from outlook import MONTHS, SCALE, date, shift, stamp
from regional_outlook import EXTRA, apply_regional
from training import before

MODEL = Path(__file__).with_name('horizon_model.json')
VERSION = 'horizon-v1'
CODES = ('district','complex','macro','cycle')
MIN_GAIN = .1  # percentage points
MIN_HISTORY = (8,200)
MIN_FORWARD = (4,100)


def observed(signals, asof):
    """Use the last strictly prior release. Never infer a missing release from a later one."""
    def policy(t):
        return max((day,r) for day,r in signals['policy'] if day<t)
    day,rate = policy(asof)
    _,prior = policy(stamp(shift(date(asof),-12)))
    ym,published,ref,csi,inflation = max(r for r in signals['survey'] if r[1]<asof)
    if not before(asof,52)<=published<asof or not 30<csi<180 or not 0<inflation<12:
        raise ValueError('Missing or stale consumer survey')
    return dict(policyDay=day,rate=rate,change=round(rate-prior,3),survey=ym,
                published=published,ref=ref,csi=csi,inflation=inflation)


def features(info):
    return [info['change'],info['rate']-info['inflation'],info['csi'],info['inflation']]


def anchor(info, m):
    return math.log1p(info['inflation']/100)*m/12


def conditions(rows, asof, minimum=50):
    """Compare the past year with two years earlier, and six-month turnover YoY."""
    end = before(asof,LAG)
    half,year,prior,two,three = (before(end,d) for d in (182,365,547,730,1095))
    recent,old = [],[]
    current = previous = 0
    for row in rows:
        _,day,area,floor,price = row
        if floor<=0 or price<=0 or area<=0 or not three<day<=end:
            continue
        if day>year:
            recent.append(row)
            current += day>half
        elif day<=two:
            old.append(row)
        elif day>prior:
            previous += 1
    now,then = buckets(recent),buckets(old)
    delta = [paired(now[i],then[i])[0] for i in now.keys() & then.keys()]
    clean = [v for v in delta if v is not None]
    if min(current,previous,len(clean))<minimum:
        raise ValueError('Insufficient sale history')
    return dict(growth=round(median(clean),6),pairs=len(clean),volume=current,prior=previous)


def fit(history, asof):
    # One observation per origin. Do not let thousands of simultaneous deals
    # create the illusion of thousands of independent interest rate decisions.
    ready = [r for r in history if r[0]<=before(asof,LAG)]
    if len(ready)<6:
        raise ValueError('Insufficient mature quarterly outcomes')
    x = np.array([r[1] for r in ready])
    y = np.array([r[2] for r in ready])
    mu,sd = x.mean(axis=0),np.maximum(x.std(axis=0),1e-5)
    z = np.clip((x-mu)/sd,-2,2)
    beta = np.linalg.solve(z.T@z+len(y)*np.eye(x.shape[1]),z.T@(y-y.mean()))
    return dict(n=len(ready),through=max(r[0] for r in ready),intercept=float(y.mean()/2),
                mean=mu.tolist(),sd=sd.tolist(),coef=beta.tolist())


def market_paths(model, info, m):
    z = np.clip((np.asarray(features(info))-model['mean'])/model['sd'],-2,2)
    drift = anchor(info,m)
    macro = drift+model['intercept']+float(z @ model['coef'])
    # A stress scenario, not a causal coefficient. No extra deduction without
    # both excess past gains and a decline in registered turnover.
    gain = max(0,info['growth']-anchor(info,24))
    loss = max(0,1-info['volume']/info['prior'])
    return macro,macro-gain*loss*m/24


def blended(local, paths):
    return [(local+p)/2 for p in paths]


def evidence(groups,codes=CODES):
    """Each input row holds a quarter's count and like-for-like candidate MAPEs."""
    if not groups:
        return dict(n=0,quarters=0)
    counts,scores = zip(*groups)
    def rates(a):
        return dict(zip(codes,[round(float(x),5) for x in a],strict=True))
    return dict(n=sum(counts),quarters=len(groups),
                mape=rates(np.average(scores,axis=0,weights=counts)),
                quarterly=rates(np.mean(scores,axis=0)))


def enough(scores, thresholds):
    return scores['quarters']>=thresholds[0] and scores['n']>=thresholds[1]


def choose(history, forward, available=True):
    # Future prices and historical changes are different targets. Never pool
    # the two error series. Once forward data mature they take precedence.
    actual = enough(forward,MIN_FORWARD)
    scores = forward if actual else history
    if not actual and not enough(scores,MIN_HISTORY):
        return 'district','insufficient'
    pooled,q = scores['mape'],scores['quarterly']
    allowed = CODES if available else CODES[:2]
    eligible = [k for k in allowed[1:] if pooled[k]<=pooled['district']-MIN_GAIN
                and q[k]<q['district']]
    return min(['district',*eligible],key=pooled.get),'forward' if actual else 'history'


def sales(data,older):
    # Retain the permanent key, including older complexes no longer in today's map.
    keys = [tuple(k) for k in data['apts']]
    rows = [(keys[i],20000000+d,a,f,p) for i,d,a,f,p,_,direct in data['live']
            if not direct and f>0 and p>0]
    rows.extend((tuple(r[:5]),*r[5:9]) for r in older
                if r[7]>0 and r[8]>0 and not r[9] and r[5]<data['meta']['first'])
    return rows


def forward_group(item, rows, m, lo, hi):
    """All candidates receive exactly the same base unit price and subsequent trades."""
    key = str(m)
    details = {tuple(k):v for k,v in item['complexOutlook']['rows']}
    units = {(tuple(k),a,band):price for k,prices in item['rows'] for a,band,price,*_ in prices}
    errors = defaultdict(list)
    for apt,day,area,floor,price in rows:
        if not lo<=day<=hi:
            continue
        base = units.get((apt,area,floor_band(floor)))
        if base is None:
            continue
        factors = details[apt]['candidates'][key]
        selection=item['complexOutlook']['summary']['selection']
        rule=selection['periods'][key]['districts'][apt[0]]
        labels=rule.get('codes',list(CODES))
        if (len(factors)!=len(labels) or min(factors)<=0 or
                (labels!=list(CODES) and (m!=24 or labels!=[*CODES,EXTRA]))):
            raise ValueError('Incomplete archived challenger set')
        preds = [(base*f+SCALE//2)//SCALE for f in factors]
        errors[apt[0]].append([100*abs(p-price)/price for p in preds])
    return {gu:(len(v),np.mean(v,axis=0).tolist()) for gu,v in errors.items()}


def forward(rows, meta, store):
    """One verified release per quarter. Do not count a transaction twice per horizon."""
    groups = {str(m):defaultdict(list) for m in MONTHS}
    seen = set()
    end = before(meta['last'],LAG)
    prior = dict.fromkeys(MONTHS,0)
    for published,path in sorted(daily_files(store).items()):
        quarter = (published//10000,(published//100%100-1)//3)
        if quarter in seen:
            continue
        windows = {}
        for m in MONTHS:
            center = stamp(shift(date(published),m))
            lo,hi = before(center,45),before(center,-45)
            if meta['historyFirst']<=lo and prior[m]<lo and hi<=end:
                windows[m] = lo,hi
        if not windows:
            continue
        with gzip.open(path,'rt',encoding='utf8') as fh:
            item = json.load(fh)
        summary = item.get('complexOutlook',{}).get('summary',{}).get('selection',{})
        if summary.get('version')!=VERSION or not summary.get('signals'):
            continue
        if (stamp(dt.datetime.fromisoformat(item['published']).date())!=published
                or item['end']>published or item['outlook']['scale']!=SCALE
                or summary['codes']!=list(CODES)):
            raise ValueError('Unexpected horizon snapshot')
        seen.add(quarter)
        for m,(lo,hi) in windows.items():
            # The forecast horizon is measured from the data date. An older release
            # held up in deployment is not a new forecast.
            if item['outlook']['periods'][str(m)]['target']!=stamp(shift(date(published),m)):
                continue
            for gu,score in forward_group(item,rows,m,lo,hi).items():
                groups[str(m)][gu].append(score)
            prior[m] = hi
    # Preserve the original four-way scores across releases. Only compare the
    # new challenger on the subset containing all five recorded predictions.
    def summarize(items):
        baseline=evidence([(n,v[:len(CODES)]) for n,v in items])
        paired=[(n,v) for n,v in items if len(v)==len(CODES)+1]
        if paired:
            baseline['paired']=evidence(paired,(*CODES,EXTRA))
        return baseline
    return {k:{g:summarize(v) for g,v in gu.items()} for k,gu in groups.items()}


def selections(data, older, macro, store=STORE):
    meta = data['meta']
    asof = meta['last']
    model = json.loads(MODEL.read_text(encoding='utf8'))
    if model['version']!=VERSION or model['asof']>asof:
        raise ValueError('Unexpected horizon vintage')
    rows = sales(data,older)
    feed = macro.get('outlookSignals',{})
    info = None
    if feed.get('checked')==asof:
        try:
            info = dict(observed(feed,asof),**conditions(rows,asof))
        except (KeyError,ValueError,TypeError) as exc:
            print('Cannot use horizon signals:',exc)
    real = forward(rows,meta,store)
    result = {}
    for m in MONTHS:
        key = str(m)
        stats = model['periods'][key]
        if stats['model']['through']>before(asof,LAG):
            raise ValueError('Horizon fit includes pending outcomes')
        paths = market_paths(stats['model'],info,m) if info else []
        active = {}
        for gu in sorted(meta['counts']):
            history = stats['districts'][gu]
            actual = real[key].get(gu,dict(n=0,quarters=0))
            code,source = choose(history,actual,info is not None)
            district = meta['outlook']['periods'][key]['districts'][gu]['factor']
            pivots = [district,district]+[round(SCALE*math.exp(v))
                       for v in blended(math.log(district/SCALE),paths)]
            active[gu] = dict(active=code,source=source,history=history,forward=actual,
                              pivots=pivots,error80=stats['error80'][code])
        result[key] = dict(replay=stats['replay'],districts=active,through=stats['model']['through'])
        if m==24 and info and macro.get('regional'):
            apply_regional(result[key],macro['regional'],asof,features(info),anchor(info,m),
                           paths[0]-paths[1],CODES,MIN_GAIN,MIN_FORWARD)
    from downside import prepare
    risk = prepare(meta,macro,info,rows,store) if 'indexHistory' in macro else None
    return dict(version=VERSION,codes=list(CODES),signals=info,periods=result,risk24=risk,
                minGain=MIN_GAIN,minHistory=list(MIN_HISTORY),minForward=list(MIN_FORWARD))
