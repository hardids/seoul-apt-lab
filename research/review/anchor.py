"""Evaluate the same frozen predictions against lagged, already known prices."""
from bisect import bisect_left
import argparse
import gzip
import json
from pathlib import Path

import numpy as np

import audit
from make_panel import train_complex as tc, train_regional, old
from complex_outlook import adjustment, buckets, design, identity, paired, trends
from outlook import date, shift, stamp
from training import before


def periods(t):
    start = date(t)
    def border(j):
        return stamp(shift(start,j))
    edges = [border(i) for i in (-4,-1,20,23)]
    if before(edges[1],1)>before(t,30):
        raise ValueError('Unknown base price at origin')
    return edges


def selection(blocks,sales,days,macro,asof,names):
    info = {}
    for t in sorted({r[0] for r in blocks if r[0]>=20130401}):
        history = sales[bisect_left(days,before(t,1125)):bisect_left(days,t)]
        info[t] = dict(old.observed(macro['outlookSignals'],t),**old.conditions(history,t))
    rules = {}
    def observe(t,g,p):
        # Recover the chosen gu intercept and whether a unit adjustment is applied.
        # The historical selector fits and picks the rule before seeing this fold.
        adj = not np.array_equal(p[6],p[0])
        flat = p[6]-(p[1]-p[0]) if adj else p[6]
        np.testing.assert_allclose(flat,flat[0],atol=1e-12,rtol=0)
        rules[t,names.index(g)] = (float(flat[0]),adj)
    train_regional.replay(blocks,info,macro['regional'],asof,[],observe=observe)
    return rules


def score(rows):
    y,base,stress = np.asarray(rows).T
    loss = 100*np.abs(np.expm1(np.column_stack((base,stress))-y[:,None]))
    return dict(n=len(y),actual=float(np.median(y)),base=float(loss[:,0].mean()),
                stress=float(loss[:,1].mean()),medians=[float(np.median(base)),float(np.median(stress))])


def check(sales,bundle,macro,panel,blocks):
    names = macro['regional']['names']
    days = [r[1] for r in sales]
    def between(lo,hi):
        return sales[bisect_left(days,lo):bisect_left(days,hi)]
    rules = selection(blocks,sales,days,macro,bundle['meta']['last'],names)
    facts = {i:identity(bundle,i) for i in range(len(bundle['apts']))}
    output = []
    for row in panel['rows']:
        t = row['t']
        if t<20180101:
            continue
        begin,stop,left,right = periods(t)
        anchor = buckets(between(begin,stop))
        changes = trends(between(before(t,1125),t),t)
        x = design(facts,changes,t,changes)
        ids = sorted(anchor.keys() & x.keys())
        gu = np.array([names.index(facts[i][0]) for i in ids])
        slopes = tc.fit(blocks,t)['coef']
        origin = np.array([rules[t,g][0] for g in range(25)])
        np.testing.assert_allclose(row['center'],origin.mean(),atol=1e-11)
        base = np.array([origin[g]+(adjustment(x[i],slopes,24) if rules[t,g][1] else 0.)
                         for i,g in zip(ids,gu,strict=True)])
        _,stress = audit.pressure_guards(base,gu,row)
        # All predictions are now locked. Count any missing outcomes explicitly.
        target = buckets(between(left,right))
        matched = []
        for j,i in enumerate(ids):
            val,n = paired(target.get(i,{}),anchor[i])
            if n:
                matched.append([val,base[j],stress[j]])
        output.append(dict(t=t,edges=[begin,stop,left,right],offered=len(ids),**score(matched)))
    return output


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('sales','bundle','macro','output'):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    panel = json.loads(audit.DATA.read_text(encoding='utf8'))
    macro = json.loads(args.macro.read_text(encoding='utf8'))
    bundle = json.load(gzip.open(args.bundle))
    sales = tc.transactions(args.sales,bundle['apts'])
    tc.MONTHS = (24,)
    blocks = tc.panel(sales,bundle,macro,bundle['meta']['last'])[24]
    rows = check(sales,bundle,macro,panel,blocks)
    with args.output.open('x',encoding='utf8') as f:
        json.dump(rows,f,allow_nan=False,indent=1)
    print(len(rows),sum(row['n'] for row in rows))
