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

import lightgbm as lgb
import numpy as np
from forecast_log import evaluate

STATIC = ['index.html','icon.svg','app.js','map.js','accuracy.js','style.css','font-license.txt',
          'leaflet-LICENSE.txt','font.woff2','leaflet.js','leaflet.css']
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


def estimate(apts, live, asof):
    """Estimate log price per m², corrected by shrunk in-sample complex residuals."""
    locs={g:k for k,g in enumerate(sorted({tuple(a[:2]) for a in apts}))}
    def features(row, when):
        gid, _, area, floor, *_=row
        a=apts[gid]
        return [locs[tuple(a[:2])],area,band(floor),a[4],when//10000*12+when//100%100]
    train=sorted((r for r in live if not r[5] and r[3]>0),
                 key=lambda r:(r[1],r[0],r[2],r[3],r[4]))
    if len(train)<10000:
        raise ValueError('Insufficient training sample')
    x=np.array([features(r,r[1]) for r in train])
    y=np.log([r[4]/r[2] for r in train])
    def fit(x,y):
        model=lgb.train(dict(objective='regression',learning_rate=.065,num_leaves=63,
                             min_data_in_leaf=12,num_threads=3,verbosity=-1,
                             seed=2,deterministic=True,force_col_wise=True),
                        lgb.Dataset(x,label=y,categorical_feature=[0]),num_boost_round=320)
        residuals=defaultdict(list)
        for r,err in zip(train,y-model.predict(x,num_threads=3)):
            residuals[r[0]].append(err)
        offsets={k:median(v)*len(v)/(len(v)+1) for k,v in residuals.items()}
        def predict(rows, dates):
            logs=model.predict(np.array([features(r,d) for r,d in zip(rows,dates)]),num_threads=3)
            return [round(np.exp(v+offsets[r[0]])*r[2]) for r,v in zip(rows,logs)]
        return offsets,predict

    # The validation window ends 30 days before collection to allow for late reports.
    first=int((day(asof)-dt.timedelta(days=59)).strftime('%Y%m%d'))
    last=int((day(asof)-dt.timedelta(days=30)).strftime('%Y%m%d'))
    cut=sum(r[1]<first for r in train)
    known,check=fit(x[:cut],y[:cut])
    test=[r for r in train if first<=r[1]<=last and r[0] in known]
    if len(test)<100:
        raise ValueError('Insufficient holdout')
    errors=[abs(r[4]-p) for r,p in zip(test,check(test,[r[1] for r in test]))]
    score=[len(test),round(median(errors)),round(sum(errors)/len(errors))]
    _,predict=fit(x,y)
    buckets=defaultdict(list)
    for r in train:
        buckets[(r[0],r[2],band(r[3]))].append(r)
    predictions=predict([rows[-1] for rows in buckets.values()],[asof]*len(buckets))
    estimates=defaultdict(list)
    for ((gid,area,b),rows),price in zip(buckets.items(),predictions):
        if not 0 < price < 100000000:
            raise ValueError('Invalid estimate')
        estimates[gid].append([area,b,len(rows),round(median(r[4] for r in rows)),
                               rows[-1][1]%1000000,price])
    for units in estimates.values():
        units.sort(key=lambda r:(r[0],r[1]))
    if len(estimates)<2000 or sum(u[2] for units in estimates.values() for u in units)!=len(train):
        raise ValueError('Incomplete prediction coverage')
    return estimates,len(train),score,[first,last,cut]


def build(window, dest):
    meta,records=read_gzip(window)
    base=read_gzip(ROOT/'prices.bin')
    if len(meta['counts'])!=25 or sum(meta['counts'].values())!=len(records) or len(records)!=meta['total']:
        raise ValueError('Partial source')
    if day(meta['last'])-day(meta['first'])!=dt.timedelta(days=364):
        raise ValueError('Wrong time interval')
    live=prepare(base,records)
    est,count,score,validation=estimate(base['apts'],live,meta['last'])
    audit=evaluate(base['apts'],live)
    meta.update(run=os.getenv('GITHUB_RUN_ID','local'),attempt=int(os.getenv('GITHUB_RUN_ATTEMPT','1')),
                forward=audit['summary'],trained=count,estimates=len(est),mapped=sum(bool(base['coords'][i]) for i in est),
                validation=validation,score=score,complexes=len({r[0] for r in live}))
    # The original TabPFN backtest is deliberately not backfilled with fitted prices.
    base.update(live=[[i,d%1000000,a,f,p,None,direct] for i,d,a,f,p,direct in live],
                est=est,count=count,score=score,meta=meta,audit=audit)
    dest.mkdir(parents=True,exist_ok=True)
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

