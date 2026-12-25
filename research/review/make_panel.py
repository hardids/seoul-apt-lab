"""Create an aggregate panel from the MOLIT export and reproduce the incumbent."""
import argparse
from bisect import bisect_left
from collections import defaultdict
import gzip
from itertools import groupby
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'pipeline'),str(ROOT/'research/turn')]
import turns
from turns import fit
import train_complex
import train_regional
import horizon_selection as old
from training import before


def assemble(blocks, data, info, macro, asof, short_panel):
    base = {}
    cycle = defaultdict(dict)
    def capture(t,g,pred):
        # Remove the complex-specific term to evaluate the fitted function
        # at a zero feature vector. The district-only choice has no such term.
        neutral = pred[6] if np.array_equal(pred[6],pred[0]) else pred[6]-(pred[1]-pred[0])
        np.testing.assert_allclose(neutral,neutral[0],atol=1e-12,rtol=0)
        gu = data['names'].tolist().index(g)
        mask = (data['meta'][:,0]==t)&(data['meta'][:,2]==gu)
        np.testing.assert_allclose(pred[6],data['reference'][mask,0],atol=1e-10,rtol=0)
        # Existing cycle and regional predictions already absorb half the pressure.
        gap = float(pred[2,0]-pred[3,0])
        applied = np.array_equal(pred[6],pred[3]) or np.array_equal(pred[6],pred[5])
        cycle[t][gu] = [2*gap, gap if applied else 0.]
        base.setdefault(t,{})[gu] = float(neutral[0])
    train_regional.replay(blocks[24],info,macro['regional'],asof,[],observe=capture)
    index = {r['t']:r for r in short_panel}
    features = ['sale6','sale24','saleMinusRent12','volume6YoY','policy12','mortgageDrop6',
                'pir12','khai12','m2Recovery6','loanRecovery6']
    by_month = {}
    for months,items in blocks.items():
        targets = {}
        for t,group in groupby(items,key=lambda r:r[0]):
            batch = list(group)
            if t>20240701:
                continue
            end, = {b[1] for b in batch}
            y = np.array([r[2] for *_,gu in batch for r in gu])
            targets[t] = dict(end=end,n=len(y),y=float(np.median(y)))
        by_month[months] = targets
    actual = blocks[24]
    ids = [r[0] for t,_,_,_,g in actual if t>=20180101 for r in g]
    np.testing.assert_array_equal([r[2] for *_,g in actual for r in g],data['y'])
    x = np.array([r[1] for *_,g in actual for r in g],dtype=np.float32)
    np.testing.assert_array_equal(x,data['x'][:,:6])
    keys = [(t,end,data['names'].tolist().index(gu)) for t,end,gu,_,g in actual for _ in g]
    np.testing.assert_array_equal(keys,data['meta'])
    rows = []
    for t in sorted(by_month[24]):
        j = index[t]['x']
        pulse = j[11:]
        common = np.unique(data['x'][data['meta'][:,0]==t][:,[11,6]],axis=0)
        if len(common)!=1:
            raise ValueError('Multiple city inputs')
        values = j[:3]+common[0].tolist()+[pulse[i] for i in (6,1,3,8,9)]
        if t>=20180101 and len(base[t])!=25:
            raise ValueError('Need a common reference for all districts')
        center = float(np.mean(list(base[t].values()))) if t in base else None
        stress = None
        if t in base:
            adjustments = [cycle[t][i] for i in range(25)]
            np.testing.assert_allclose([r[0] for r in adjustments],adjustments[0][0],atol=1e-12)
            stress = dict(pressure=adjustments[0][0],absorbed=[r[1] for r in adjustments])
        rows.append(dict(t=t,x=values,center=center,stress=stress,
                         targets={str(m):by_month[m][t] for m in (6,12,24)}))
    return dict(n=len(ids),apartments=len(set(ids)),features=features,rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('sales','bundle','macro','short_panel','output'):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    bundle = json.load(gzip.open(args.bundle))
    macro = json.loads(args.macro.read_text(encoding='utf8'))
    short_panel = json.loads(args.short_panel.read_text(encoding='utf8'))
    asof = bundle['meta']['last']
    sales = train_complex.transactions(args.sales,bundle['apts'])
    days = [r[1] for r in sales]
    train_complex.MONTHS = (6,12,24)
    blocks = train_complex.panel(sales,bundle,macro,asof)
    info = {}
    for t in sorted({r[0] for r in blocks[24] if r[0]>=20130401}):
        history = sales[bisect_left(days,before(t,1125)):bisect_left(days,t)]
        info[t] = dict(old.observed(macro['outlookSignals'],t),**old.conditions(history,t))
    with np.load(fit.PANEL,allow_pickle=False) as f:
        data = dict(f)
    panel = assemble(blocks,data,info,macro,asof,short_panel)
    with args.output.open('x',encoding='utf8') as f:
        json.dump(panel,f,ensure_ascii=False,allow_nan=False,indent=1)
    print(panel['n'],panel['apartments'],len(panel['rows']))


if __name__=='__main__':
    main()
