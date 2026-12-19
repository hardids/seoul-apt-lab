"""Build a self-contained Pages artifact using the latest validated window."""
import argparse
from collections import defaultdict
import datetime as dt
import gzip
import json
import os
from pathlib import Path
import shutil
from statistics import median

from blend import ensemble,WEIGHT,CONTEXT,POOL,CHECKSUM,MARKET_GROUPS
from signals import Signals
from district_selection import BASE,load_plan
from auto_selection import select_defaults
import math
from forecast_log import evaluate, VERSION

STATIC = ['index.html','icon.svg','app.js','market.js','map.js','accuracy.js','style.css','font-license.txt',
          'leaflet-LICENSE.txt','tabpfn-LICENSE.txt','font.woff2','leaflet.js','leaflet.css']
ROOT = Path(__file__).resolve().parent.parent


def read_gzip(path):
    with gzip.open(path,'rt',encoding='utf8') as f:
        return json.load(f)


def day(value):
    return dt.datetime.strptime(str(value),'%Y%m%d').date()


def band(floor):
    return sum(floor > cutoff for cutoff in (3,9,15))


def prepare(base, records):
    ids={tuple(v):i for i,v in enumerate(base['apts'])}
    coords={tuple(v[:4]):base['coords'][i] for i,v in enumerate(base['apts'])}
    for entry in json.loads((ROOT/'pipeline'/'locations.json').read_text(encoding='utf8')):
        coords[tuple(entry[:4])]=entry[4:]
    # Reserve the original IDs for the frozen backtest. New IDs are local to one build.
    for key in sorted({tuple(r[:5]) for r in records}-set(ids)):
        ids[key]=len(base['apts'])
        base['apts'].append(list(key))
        base['coords'].append(coords.get(key[:4]))
    live=[[ids[tuple(r[:5])],*r[5:]] for r in records]
    return sorted(live,key=lambda r:(-r[1],r[0],r[2],r[3],r[4]))


def estimate(apts, live, older, asof, rents, macro, plan, selection):
    """Fit on recent examples and use older sales only for their reference prices."""
    # Do not publish historical-only buildings or alter the IDs used in the map.
    catalog=apts.copy()
    ids={tuple(v):i for i,v in enumerate(catalog)}
    history=[]
    for row in older:
        key=tuple(row[:5])
        if key not in ids:
            ids[key]=len(catalog)
            catalog.append(list(key))
        history.append([ids[key],*row[5:]])
    recent=sorted((r for r in live if not r[5] and r[3]>0),
                  key=lambda r:(r[1],r[0],r[2],r[3],r[4]))
    history.extend(recent)
    signals=Signals(catalog,history,rents,macro)

    # Keep the separate retrospective holdout fixed to the common model.
    # The live choice can use contracts in that period, so never backfill it here.
    holdout={gu:dict(active=BASE) for gu in plan}
    # Match v1's eligibility. Hide the whole test window, including its first day.
    first=int((day(asof)-dt.timedelta(days=59)).strftime('%Y%m%d'))
    last=int((day(asof)-dt.timedelta(days=30)).strftime('%Y%m%d'))
    known={r[0] for r in recent if r[1]<first}
    test=[r for r in recent if first<=r[1]<=last and r[0] in known]
    if len(test)<100:
        raise ValueError('Insufficient holdout')
    results,light,tab,trained,uniform,reference=ensemble(
        catalog,history,[(r[0],r[2],band(r[3])) for r in test],first,signals,holdout,compare=True)
    errors=[abs(r[4]-p) for r,p in zip(test,results)]
    score=[len(test),round(median(errors)),round(sum(errors)/len(errors))]
    def mape(prices):
        return round(100*sum(abs(r[4]-p)/r[4] for p,r in zip(prices,test))/len(test),4)
    comparison=dict(lightGBM=mape(light),tabPFN=mape(tab),blend=mape(results),uniform=mape(uniform),previous=mape(reference))

    buckets=defaultdict(list)
    for r in recent:
        buckets[(r[0],r[2],band(r[3]))].append(r)
    cutoff=int((day(asof)+dt.timedelta(days=1)).strftime('%Y%m%d'))
    predictions,light,tab,count,uniform,trial=ensemble(catalog,history,list(buckets),cutoff,signals,plan)
    market=signals.summary(cutoff)
    ratios=defaultdict(dict)
    for gid,area,b in buckets:
        ratio=signals.ratio(gid,area,cutoff)
        if math.isfinite(ratio):
            ratios[gid][int(area)]=round(100*ratio,2)
    market.update(plan=plan,selection=selection,active=MARKET_GROUPS,ratioComplexes=len(ratios),rents=len(rents),
                  latestRent=max(r[5] for r in rents),report=macro['report'])
    estimates=defaultdict(list)
    for ((gid,area,b),rows),price,lgb,pfn,ref,alt in zip(buckets.items(),predictions,light,tab,uniform,trial,strict=True):
        if not 0 < price < 100000000:
            raise ValueError('Invalid estimate')
        estimates[gid].append([area,b,len(rows),round(median(r[4] for r in rows)),
                               rows[-1][1]%1000000,price,lgb,pfn,ref,alt])
    for units in estimates.values():
        units.sort(key=lambda r:(r[0],r[1]))
    if len(estimates)<2000 or sum(u[2] for units in estimates.values() for u in units)!=len(recent):
        raise ValueError('Incomplete prediction coverage')
    return estimates,count,score,[first,last,trained],comparison,len(recent),market,ratios


def build(window, dest):
    meta,records,older=read_gzip(window)
    base=read_gzip(ROOT/'prices.bin')
    if len(meta['counts'])!=25 or sum(meta['counts'].values())!=len(records) or len(records)!=meta['total']:
        raise ValueError('Partial source')
    if day(meta['last'])-day(meta['first'])!=dt.timedelta(days=364):
        raise ValueError('Wrong time interval')
    if (day(meta['last'])-day(meta['historyFirst'])!=dt.timedelta(days=819)
            or not len(older)==meta['older'] or {r[0] for r in older}!=set(meta['counts'])
            or any(not meta['historyFirst']<=r[5]<meta['first'] or r[7]<=0 or r[9] for r in older)):
        raise ValueError('Invalid reference history')
    live=prepare(base,records)
    stamp,rents=read_gzip(window.parent/'rents.json.gz')
    macro=json.loads((window.parent/'market-series.json').read_text(encoding='utf8'))
    if stamp!=meta['last'] or {r[0] for r in rents}!=set(meta['counts']):
        raise ValueError('Missing rental districts or wrong collection date')
    evidence=[]
    audit=evaluate(base['apts'],live,evidence=evidence)
    published=json.loads((ROOT/'last-published.json').read_text(encoding='utf8'))
    plan,selection=select_defaults(load_plan(),evidence,meta['last'],published)
    est,count,score,validation,comparison,recent,market,ratios=estimate(
        base['apts'],live,older,meta['last'],rents,macro,plan,selection)
    meta.update(run=os.getenv('GITHUB_RUN_ID','local'),attempt=int(os.getenv('GITHUB_RUN_ATTEMPT','1')),
                forward=audit['summary'],trained=count,estimates=len(est),mapped=sum(bool(base['coords'][i]) for i in est),
                model=VERSION,validation=validation,score=score,mape=comparison['blend'],eligibleRecent=recent,
                market=market,componentMAPE=comparison,tabPFN=dict(version='v2',weight=WEIGHT,context=CONTEXT,
                    pool=POOL,sha256=CHECKSUM,prices=sum(map(len,est.values()))),
                complexes=len({r[0] for r in live}))
    # The original TabPFN backtest is deliberately not backfilled with fitted prices.
    base.update(live=[[i,d%1000000,a,f,p,None,direct] for i,d,a,f,p,direct in live],
                est=est,count=count,score=score,meta=meta,audit=audit,jeonse=ratios)
    dest.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(window.parent/'market-series.json',dest/'market-series.json')
    for asset in STATIC:
        shutil.copyfile(ROOT/asset,dest/asset)
    data=json.dumps(base,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
    (dest/'prices.bin').write_bytes(gzip.compress(data,compresslevel=6,mtime=0))
    (dest/'status.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    if len(read_gzip(dest/'prices.bin')['live'])!=meta['total']:
        raise ValueError('Incomplete output')
    print(json.dumps(meta,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--window',type=Path,default=Path('window.json.gz'))
    parser.add_argument('--dest',type=Path,default=Path('_site'))
    args=parser.parse_args()
    build(args.window,args.dest)

