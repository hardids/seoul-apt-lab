"""Reproduce historical horizon scores from the same MOLIT exports as train_complex."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
import gzip
from itertools import groupby
import json
from pathlib import Path

import numpy as np

from complex_outlook import adjustment, LAG
from horizon_selection import (CODES, VERSION, anchor, blended, choose, conditions,
                               evidence, features, fit, market_paths, observed)
from training import before
import train_complex


def period(m, blocks, info, asof):
    history, replay, errors = [],[],[]
    by_gu = defaultdict(list)
    for start,items in groupby(blocks,key=lambda r:r[0]):
        if start<20130401:
            continue
        batch = list(items)
        end = batch[0][1]
        if end>before(asof,LAG):
            continue
        now = info[start]
        target = np.median([g[2] for *_,group in batch for g in group])
        if start>=20180101:
            coef = train_complex.fit(blocks,start)['coef']
            paths = market_paths(fit(history,start),now,m)
            for _,_,gu,base,group in batch:
                # Choose BEFORE adding outcomes for this date. A preceding
                # origin is often still pending for 12 or 24 months.
                earlier = [r for d,r in by_gu[gu] if d<=before(start,LAG)]
                chosen,_ = choose(evidence(earlier),dict(n=0,quarters=0))
                y = np.asarray([r[2] for r in group])
                local = np.array([adjustment(r[1],coef,m) for r in group])
                pred = np.stack([np.full_like(y,base),base+local,
                                 *(v+local for v in blended(base,paths))])
                loss = 100*np.abs(np.expm1(pred-y))
                by_gu[gu].append((end,(len(y),loss.mean(axis=1).tolist())))
                replay.append((start,chosen,len(y),loss[CODES.index(chosen)].sum(),
                               loss[0].sum(),loss[1].sum()))
                errors.append(100*np.abs(np.expm1(y-pred)))
        history.append((end,features(now),float(target)-anchor(now,m)))
    summary = {}
    for gu,records in sorted(by_gu.items()):
        summary[gu] = evidence([r for d,r in records])
    n = sum(r[2] for r in replay)
    def score(j):
        return round(float(sum(row[j] for row in replay)/n),4)
    def spread(x):
        return dict(zip(CODES,np.quantile(np.hstack(x),.8,axis=1).round(4).tolist()))
    dates = sorted({r[0] for r in replay})
    audit = dict(n=n,first=dates[0],last=dates[-1],quarters=len(dates),
                 selected=score(3),district=score(4),complex=score(5),
                 choices=dict(Counter(r[1] for r in replay)))
    return dict(model=fit(history,asof),districts=summary,replay=audit,error80=spread(errors))


def train(rows, bundle, macro, blocks=None):
    asof = bundle['meta']['last']
    if blocks is None:
        blocks = train_complex.panel(rows,bundle,macro,asof)
    days = [r[1] for r in rows]
    info = {}
    for start in sorted({r[0] for group in blocks.values() for r in group if r[0]>=20130401}):
        inputs = rows[bisect_left(days,before(start,3*365+LAG)):bisect_left(days,start)]
        info[start] = dict(observed(macro['outlookSignals'],start),**conditions(inputs,start))
    periods = {str(m):period(m,groups,info,asof) for m,groups in blocks.items()}
    return dict(version=VERSION,asof=asof,catalog=bundle['meta']['run'],periods=periods)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('bundle',type=Path)
    parser.add_argument('macro',type=Path)
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    data = json.load(gzip.open(args.bundle))
    trades = train_complex.transactions(args.directory,data['apts'])
    result = train(trades,data,json.loads(args.macro.read_text(encoding='utf8')))
    with args.output.open('x',encoding='utf8') as f:
        json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
        f.write('\n')
