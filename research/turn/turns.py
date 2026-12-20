"""Make the turning point signals using only the available vintage at each origin."""
from pathlib import Path
import sys
import json
import math
import hashlib

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'research/afford'))
import fit
from inputs import offset

SOURCE = Path(__file__).with_name('monetary.json')
COLUMNS = ('pir3','pir12','khai3','khai12','cuts12','hikes12','mortgageDrop6',
           'm2YoY','m2Recovery6','loanRecovery6')
SIGNS = (-1,-1,-1,-1,1,-1,1,1,1,1)


def signature():
    content = SOURCE.read_text(encoding='utf8')+Path(__file__).read_text(encoding='utf8')
    return hashlib.sha256((fit.signature()+content).encode('utf8')).hexdigest()


def sources():
    doc = json.loads(SOURCE.read_text(encoding='utf8'))
    if (len(doc['m2'])!=77 or len(doc['policy'])!=62 or
        any(sorted(set(r[0] for r in doc[k]))!=[r[0] for r in doc[k]] for k in ('m2','policy'))):
        raise ValueError('Review monetary releases')
    return doc


def pulse(t, price, doc, credit):
    m = t//100
    if m%100 not in (1,4,7,10) or t%100!=1:
        raise ValueError('Quarterly origins only')
    def diff(i,n):
        key = offset(m,-n)*100+1
        now = price[t][i]
        prior = price.get(key,[None,None])[i]
        return None if now is None or prior is None else now-prior
    def published(rows, key, col):
        if key<rows[0][0]:
            return None
        match = [r for r in rows if r[0]==key and r[1]<t]
        if len(match)!=1:
            raise ValueError(f'Unavailable release {key} before {t}')
        return match[0][col]
    def change(a,b):
        return None if (a is None or b is None) else a-b
    known = [(day,value) for day,value in doc['policy'] if day<t]
    cuts = hikes = None
    if known and known[0][0]<t-10000:
        steps = [v-known[i-1][1] for i,(day,v) in enumerate(known) if day>=t-10000]
        cuts = sum(max(-x,0) for x in steps)
        hikes = sum(max(x,0) for x in steps)
    # At 1 July, the April M2, May loan rate and Q1 household credit
    # announcements must all have been published by June 30.
    money = [published(doc['m2'], offset(m,-lag),3) for lag in (3,9)]
    mortgage = [published(credit['mortgage'], offset(m,-lag),3) for lag in (2,8)]
    loans = []
    for lag in (4,10):
        ym = offset(m,-lag)
        loans.append(published(credit['loans'],ym//100*100+(ym%100)//3,4))
    vals = [diff(i,lag) for i in (0,1) for lag in (3,12)]
    vals.extend([cuts,hikes,change(mortgage[1],mortgage[0]),money[0],change(*money),change(*loans)])
    return [None if v is None else round(v,8) for v in vals]


def indicators():
    doc = sources()
    credit = fit.load_credit()
    base = fit.extended(json.loads(fit.PATH.read_text(encoding='utf8')))
    new = {t:pulse(t,base,doc,credit) for t in base}
    if not np.isfinite([v for k,v in new.items() if k>=20180101]).all():
        raise ValueError('Missing turning signals')
    return base,new


def combined():
    base,new = indicators()
    return {k:row+new[k] for k,row in base.items()}


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('shard',type=int,choices=range(4))
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    with np.load(fit.PANEL,allow_pickle=False) as f:
        data=dict(f)
    values=combined()
    origins=np.unique(data['meta'][data['meta'][:,0]>=20180101,0])
    if len(origins)!=27:
        raise ValueError('Review evaluation period')
    args.out.mkdir(exist_ok=True)
    manifest=dict(source=signature(),shard=args.shard,quarters={})
    for t in origins[args.shard::4]:
        scores=fit.run(data,int(t),values)
        dest=args.out/f'{t}.npy'
        np.save(dest,scores,allow_pickle=False)
        manifest['quarters'][str(t)]=hashlib.sha256(dest.read_bytes()).hexdigest()
        print('Forecasts',t,len(scores),flush=True)
    (args.out/'manifest.json').write_text(json.dumps(manifest),encoding='utf8')
