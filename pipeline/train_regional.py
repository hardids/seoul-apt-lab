"""Reproduce a like-for-like 24-month comparison and the time-ordered promotion rule."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
import csv
import gzip
from itertools import groupby
import json
from pathlib import Path

import numpy as np

import horizon_selection as old
import train_complex
from complex_outlook import LAG, adjustment
from regional_data import period
from regional_outlook import MIN_FIT, NAMES, VERSION, approved, improves, inputs, predict
from training import before


def ridge(x,y,center):
    mean=x.mean(axis=0) if center else np.zeros(x.shape[1])
    sd=np.maximum(x.std(axis=0),1e-5)
    z=np.clip((x-mean)/sd,-2,2)
    offset=float(y.mean()) if center else 0.
    beta=np.linalg.solve(z.T@z+len(z)*np.eye(z.shape[1]),z.T@(y-offset))
    return dict(mean=mean.tolist(),sd=sd.tolist(),coef=beta.tolist(),intercept=offset/2)


def fit(records,asof):
    ready=[r for r in records if r[0]<=before(asof,LAG)]
    if len(ready)<MIN_FIT:
        return None
    end,x,y,local,changes=zip(*ready)
    city=ridge(np.stack(x),np.asarray(y),True)
    cross=ridge(np.vstack(local),np.concatenate(changes),False)
    return dict(n=len(end),through=max(end),city=city,local=cross)


def benchmark(group):
    # The incumbent is selected anew at every historical origin. Comparisons with
    # that fixed candidate and with the old rolling selector are intentionally separate.
    scores=old.evidence([(n,loss[:4]) for _,_,n,loss in group])
    active=old.choose(scores,dict(n=0,quarters=0))[0]
    labels=['previous','incumbent','regional']
    def report(sample):
        n=sum(r[2] for r in sample)
        result=dict(n=n,quarters=len(sample))
        if sample:
            errors=np.stack([r[3][[4,old.CODES.index(active),5]] for r in sample])
            def values(v):
                return dict(zip(labels,v.round(6).tolist()))
            result.update(mape=values(np.average(errors,axis=0,weights=[r[2] for r in sample])),
                          quarterly=values(errors.mean(axis=0)))
        return result
    return dict(reference=active,all=report(group),recent=report(group[-8:]))


def planned(path,names):
    """Optional sensitivity check. Never replace historical plans with completed units."""
    if not path:
        return []
    rows=[]
    with path.open(encoding='cp949',newline='') as f:
        for r in csv.DictReader(f):
            if r['공급지역명']=='서울':
                gu=next(g for g in names if ' '+g+' ' in r['공급위치'])
                rows.append((int(r['모집공고일'].replace('-','')),r['입주예정월'].replace('-',''),
                             gu,int(r['공급규모'])))
    return rows


def supply_test(notices,start):
    # Announcements are only available from February 2020. Allow nearly 2 years
    # of history, then compare upcoming 24-month presales only as a separate arm.
    units=Counter()
    if start>=20220101:
        for posted,target,g,n in notices:
            if posted<start and period(start,0)<=target<period(start,-24):
                units[g]+=n
    return units


def replay(blocks,info,regional,asof,notices,*,observe=None):
    names=regional['names']
    by_gu=defaultdict(list)
    history,market,losses,spreads=[],[],[],[]
    choices=Counter()
    for start,items in groupby(blocks,key=lambda r:r[0]):
        if start<20130401:
            continue
        batch=list(items)
        end=batch[0][1]
        if end>before(asof,LAG):
            continue
        now=info[start]
        x=old.features(now)
        drift=old.anchor(now,24)
        target=float(np.median([r[2] for *_,group in batch for r in group]))
        if start>=20150401:
            city,local,_=inputs(regional,start)
        if start>=20180101:
            # No labels are appended before the forecast and selection are complete.
            slope=train_complex.fit(blocks,start)['coef']
            plain,cycle=old.market_paths(old.fit(history,start),now,24)
            model=fit(market,start)
            metro,deltas=(predict(model,x,city,local,drift,plain-cycle) if model else
                          (cycle,np.zeros(len(names))))
            units=supply_test(notices,start)
            for _,_,g,base,group in batch:
                eligible=[r for r in by_gu[g] if r[1]<=before(start,LAG)]
                audit=benchmark(eligible)
                code=audit['reference']
                switch=approved(audit,old.MIN_GAIN)
                choices['regional' if switch else code]+=1
                y=np.array([r[2] for r in group])
                adj=np.array([adjustment(r[1],slope,24) for r in group])
                initial=[np.full_like(y,base),base+adj,*[v+adj for v in old.blended(base,(plain,cycle))]]
                previous=initial[old.CODES.index(code)]
                trial=(base+metro)/2+adj+deltas[names.index(g)]
                supply=trial-min(.02,units[g]/100000)
                predictions=np.stack([*initial,previous,trial,trial if switch else previous,supply])
                if observe is not None:
                    observe(start,g,predictions)
                errors=100*np.abs(np.expm1(predictions-y))
                record=(start,end,len(y),errors.mean(axis=1))
                by_gu[g].append(record)
                losses.append(record)
                spreads.append(100*np.abs(np.expm1(y-trial)))
        if start>=20150401:
            marks={g:np.median([r[2] for r in group]) for _,_,g,_,group in batch}
            vals=np.array([marks.get(g,np.nan) for g in names])
            good=np.isfinite(vals)
            centered=np.clip(vals[good]-np.median(vals[good]),-.2,.2)
            market.append((end,np.r_[x,city],target-drift,local[good],centered))
        history.append((end,x,target-drift))
    districts={g:benchmark(by_gu[g]) for g in names}
    result=report(losses,by_gu,districts,choices,bool(notices))
    return dict(version=VERSION,asof=asof,variables=list(NAMES),names=names,
                **fit(market,asof),**result,districts=districts,
                error80=round(float(np.quantile(np.hstack(spreads),.8)),4))


def report(losses,groups,districts,choices,with_supply):
    selected={g for g,a in districts.items() if approved(a,old.MIN_GAIN)}
    trace=[]
    for g,records in groups.items():
        current=old.CODES.index(districts[g]['reference'])
        for t,_,n,v in records:
            trace.append((t,n,[v[0],v[1],v[4],v[6],v[current],v[5],v[5] if g in selected else v[current],v[7]]))
    dates=sorted({r[0] for r in losses})
    def compare(start):
        subset=[r for r in trace if r[0]>=start]
        counts=np.asarray([r[1] for r in subset])
        dates=np.array([r[0] for r in subset])
        errors=np.asarray([r[2] for r in subset])
        keys=['district','complex','previous','selected','fixed','trial','eligibleOnly','supply']
        def table(v):
            row=dict(zip(keys,v.round(6).tolist()))
            if not with_supply or start<20220101:
                row.pop('supply')
            return row
        yearly=[np.average(errors[dates==t],axis=0,weights=counts[dates==t]) for t in sorted(set(dates))]
        return dict(n=int(counts.sum()),quarters=len(yearly),first=start,last=int(max(dates)),
                    mape=table(np.average(errors,axis=0,weights=counts)),
                    quarterly=table(np.mean(yearly,axis=0)))
    full=compare(dates[0])
    recent=compare(dates[-8])
    accepted=improves(dict(full=full,recent=recent))
    stats=full['mape']
    audit=dict(n=full['n'],first=dates[0],last=dates[-1],quarters=len(dates),
               choices=dict(choices),**{k:round(stats[k],4) for k in ('district','complex','previous','selected')})
    return dict(accepted=accepted,replay=audit,validation=dict(full=full,recent=recent,
                **({'withNotices':compare(20220101)} if with_supply else {})))


def train(rows,bundle,macro,notices):
    asof=bundle['meta']['last']
    blocks=train_complex.panel(rows,bundle,macro,asof)[24]
    days=[r[1] for r in rows]
    info={}
    for start in sorted({r[0] for r in blocks if r[0]>=20130401}):
        history=rows[bisect_left(days,before(start,3*365+LAG)):bisect_left(days,start)]
        info[start]=dict(old.observed(macro['outlookSignals'],start),**old.conditions(history,start))
    return dict(catalog=bundle['meta']['run'],**replay(blocks,info,macro['regional'],asof,notices))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('bundle',type=Path)
    parser.add_argument('macro',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--notices',type=Path)
    args=parser.parse_args()
    bundle=json.load(gzip.open(args.bundle))
    macro=json.loads(args.macro.read_text(encoding='utf8'))
    rows=train_complex.transactions(args.directory,bundle['apts'])
    result=train(rows,bundle,macro,planned(args.notices,macro['regional']['names']))
    with args.output.open('x',encoding='utf8') as f:
        json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
        f.write('\n')
