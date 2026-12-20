"""Post-hoc check for overweighting an expert after very few mature forecasts."""
import argparse
import json
from pathlib import Path

import numpy as np

from compare import GRID, FAMILIES, combine, experts, fit, before


def attenuate(decision):
    # One 24-month horizon equals eight quarters. Dampen the learned
    # deviation from the initial confidence weight with this prior strength.
    n = decision['matched']
    return (n*decision['weight']+8*decision['anchor'])/(n+8)


def run(result, data, folder):
    rows = result['rows']
    dates = [r['t'] for r in rows]
    saved = experts(folder,dates,data)
    out = {}
    for name in FAMILIES:
        trace = []
        for i,r in enumerate(rows):
            t = r['t']
            v = r['models'][name]
            matured = [u for u in rows[:i] if u['end']<=before(t,30)]
            n = sum(u['models'][name]['phase']==v['phase'] for u in matured)
            if n!=v['matched'] or v['weight'] not in GRID:
                raise ValueError('Invalid weight history')
            w = attenuate(v)
            ids = data['meta'][:,0]==t
            ref = data['reference'][ids,0]
            candidate = combine(r['scores'][name],saved[t]).mean(axis=1)
            smooth = ref+w*(candidate-ref)
            y = data['y'][ids]
            delta = 100*np.abs(np.expm1(smooth-y))
            trace.append(dict(t=t,n=int(ids.sum()),weight=w,mape=float(delta.mean()),
                              impliedUp=bool(np.median(smooth)>0)))
        def score(members):
            return dict(n=sum(x['n'] for x in members),quarters=len(members),
                        mape=float(np.average([x['mape'] for x in members],weights=[x['n'] for x in members])),
                        quarterly=float(np.mean([x['mape'] for x in members])))
        out[name] = dict(full=score(trace),recent=score(trace[-8:]),
                         down=score([x for x,r in zip(trace,rows) if not r['actual']]),
                         rebound=score([x for x,r in zip(trace,rows) if r['realized']=='rebound']),
                         rows=trace)
    return out


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results',type=Path)
    parser.add_argument('predictions',type=Path)
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    with np.load(fit.PANEL,allow_pickle=False) as z:
        data = dict(z)
    result = run(json.loads(args.results.read_text(encoding='utf8')),data,args.predictions)
    with args.output.open('x',encoding='utf8') as f:
        json.dump(result,f,allow_nan=False)
    for k,v in result.items():
        print(k,{w:round(v[w]['mape'],4) for w in ('full','recent','down','rebound')})
