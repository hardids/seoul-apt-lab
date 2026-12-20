"""Supplementary six-month KB index validation, never used for price selection."""
import argparse
import json
import math
from pathlib import Path
import numpy as np

import compare
import turns
from turns import fit, offset
from prepare import features, load


def build(sources, history):
    doc = turns.sources()
    # Series break. For Apr 2026 use the old-definition YoY printed alongside
    # new M2 in the Jan 2026 report. No change reaches the 24-month study.
    entry, = [r for r in doc['m2'] if r[0]==202601]
    if entry[-1]!=4.6:
        raise ValueError('Review parallel definitions of M2')
    entry[-1] = 8.4
    price = {}
    credit = fit.load_credit()
    rows = []
    ym = 198804
    while ym<=202604:
        t = ym*100+1
        qm = offset(ym,-7)
        def value(name):
            return round(math.log(sources[name][qm]),8) if qm>=min(sources[name]) else None
        price[t] = [value('pir'),value('khai')]
        prior = features(history,t)
        moves = turns.pulse(t,price,doc,credit)
        end = offset(ym,5)
        target = math.log(history['sale'][end]/history['sale'][offset(ym,-1)])
        rows.append(dict(t=t,end=end,growth=round(target,10),x=[round(v,9) if v is not None else None
                                                             for v in prior]+moves))
        ym = offset(ym,3)
    return rows


def estimate(series,t):
    query, = [r for r in series if r['t']==t]
    known = [r for r in series if r['t']<t and r['end']<=offset(t//100,-3)]
    observations = np.asarray([r['x'] for r in known],dtype=float)
    labels = [int(r['growth']>0) for r in known]
    x = np.asarray(query['x'],dtype=float)
    z = compare.standardize(observations,x)
    falling = np.r_[observations[:,0],x[0]]<0
    old,changes = np.split(z,[11],axis=1)
    design = np.column_stack((np.ones(len(z)),old,falling.astype(float),
                              changes*(~falling)[:,None],changes*falling[:,None]))
    return dict(t=t,slope=float(x[0]),last=known[-1]['end'],quarters=len(known),
                scores=dict(momentum=float(x[0]>=0),
                            free=compare.fit_score(design,labels,False),
                            signed=compare.fit_score(design,labels,True)))


def audit(series):
    output = []
    for row in series:
        t = row['t']
        if t<20180101:
            continue
        f = estimate(series,t)
        output.append(dict(**f,actual=int(row['growth']>0),growth=100*math.expm1(row['growth'])))
    return dict(rows=output,stats={k:compare.hits(output,k) for k in ('momentum','free','signed')})


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('panel',type=Path)
    args = parser.parse_args()
    print(audit(json.loads(args.panel.read_text(encoding='utf8')))['stats'])
