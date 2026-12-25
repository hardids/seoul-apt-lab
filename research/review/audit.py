"""Replay stored experts and forecast the common price movement at three horizons."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'research/turn'),str(ROOT/'pipeline')]
import compare
from turns import fit
from training import before

ARMS = ('rolling','fixed','flat','auto','hard','oracle','direct','scaled','stack','cycle','stress')
NEW = ('direct','scaled','stack')
HORIZONS = ('6','12','24')
DATA = Path(__file__).with_name('horizons.json')


def ridge(x,y,q):
    x,y,q = np.array(x,float),np.array(y,float),np.array(q,float)
    center = np.nanmean(x,axis=0)
    if not np.isfinite(center).all() or not np.isfinite(q).all() or not np.isfinite(y).all():
        raise ValueError('Invalid training input')
    sd = np.maximum(np.nanstd(x,axis=0),1e-6)
    z = np.clip((np.where(np.isnan(x),center,x)-center)/sd,-3,3)
    b = np.linalg.solve(z.T@z + len(x)*np.eye(x.shape[1]),z.T@(y-y.mean()))
    return float(y.mean()/2 + np.clip((q-center)/sd,-3,3)@b)


def predict(rows, current, horizon, prior=None):
    t = current['t']
    eligible = [r for r in rows if r['t']<t and
                r['targets'][horizon]['end']<=before(t,30) and
                (prior is None or r['t'] in prior)]
    if len(eligible)<8:
        return None
    def values(r):
        return r['x']+([] if prior is None else prior[r['t']])
    y = [r['targets'][horizon]['y'] for r in eligible]
    return dict(estimate=ridge([values(r) for r in eligible],y,values(current)),
                n=len(y),last=max(r['targets'][horizon]['end'] for r in eligible))


def path(rows):
    first_stage = {}
    results = {}
    for i,r in enumerate(rows):
        t = r['t']
        if i and t<=rows[i-1]['t']:
            raise ValueError('Unordered data')
        h6,h12 = [predict(rows[:i],r,h) for h in ('6','12')]
        if h6 and h12:
            first_stage[t] = [h6['estimate'],h12['estimate']]
        if t<20180101:
            continue
        single = predict(rows[:i],r,'24')
        stack = predict(rows[:i],r,'24',first_stage)
        scaled = h6['estimate']+.5*h12['estimate']+.5*single['estimate']
        results[t] = dict(six=h6,year=h12,direct=single,stack=stack,scaled=scaled)
    return results


def split_squared_error(actual,forecast,meta):
    e = actual-forecast
    def means(groups):
        out = np.zeros_like(e)
        for g in np.unique(groups):
            block = groups==g
            out[block] = e[block].mean()
        return out
    city = means(meta[:,0])
    gu = means(meta[:,0].astype(np.int64)*100+meta[:,2])
    fractions = dict(city=float(city@city/(e@e)),district=float((gu-city)@(gu-city)/(e@e)),
                     residual=float((e-gu)@(e-gu)/(e@e)))
    np.testing.assert_allclose(sum(fractions.values()),1,atol=1e-12)
    return fractions


def directional(score, prior_down, direction):
    pred = np.array(score)
    down = np.array(direction)<0
    bounce = (np.array(direction)>0)&np.array(prior_down)
    return dict(down=int(sum(down&(pred<0))),rebound=int(sum(bounce&(pred>0))),
                all=int(sum(np.sign(pred)==np.sign(direction))),
                falseDown=int(sum((~down)&(pred<0))))


def evaluate_frame(rows,gu=None):
    if gu is None:
        n = np.array([r['n'] for r in rows])
        loss = np.array([r['errors'] for r in rows])
    else:
        n = np.array([r['groups'][gu][0] for r in rows])
        loss = np.array([r['groups'][gu][1:] for r in rows])
    def mapping(a):
        return dict(zip(ARMS,a.tolist(),strict=True))
    return dict(n=int(sum(n)),quarters=len(n),mape=mapping(np.average(loss,axis=0,weights=n)),
                quarterly=mapping(loss.mean(axis=0)),wins=mapping((loss<loss[:,:1]).sum(axis=0)))


def stability(rows):
    # All complexes from a given origin travel together. Circular moving blocks
    # prevent the end quarters from being underrepresented.
    n = np.asarray([r['n'] for r in rows],float)
    errors = np.array([r['errors'] for r in rows])
    diff = errors-errors[:,:1]
    def paired(ix):
        return (diff[ix]*n[ix,None]).sum(axis=1)/n[ix].sum(axis=1)[:,None]
    rng = np.random.default_rng(20261225)
    window = 8
    starts = rng.integers(len(n),size=(10000,4))
    ids = ((starts[:,:,None]+np.arange(window))%len(n)).reshape(len(starts),-1)[:,:len(n)]
    sample = paired(ids)
    leave = paired(np.array([np.r_[0:i,i+window:len(n)] for i in range(len(n)-window+1)]))
    def stats(j):
        return dict(range95=np.quantile(sample[:,j],[.025,.975]).tolist(),
                    leftRange=[float(leave[:,j].min()),float(leave[:,j].max())],
                    better=int((leave[:,j]<0).sum()),total=len(leave))
    return {k:stats(j) for j,k in enumerate(ARMS)}


def validate_manifest(data, panel, old):
    rows = panel['rows']
    if len(rows)!=62 or len(old['rows'])!=27 or len(data['y'])!=85757:
        raise ValueError('Different evaluation population')
    for r in rows:
        t = r['t']
        mask = data['meta'][:,0]==t
        q = r['targets']['24']
        if (q['n']!=sum(mask) or not np.all(q['end']==data['meta'][mask,1])
                or abs(q['y']-np.median(data['y'][mask]))>1e-10):
            raise ValueError('Inconsistent 24 month target')
        for h in HORIZONS:
            end = r['targets'][h]['end']
            if end//100!=compare.offset(t//100,int(h)+2):
                raise ValueError('Invalid target horizon')


def pressure_guards(base,gu,row):
    """Exploratory. Never subtract a previously embedded cycle term twice."""
    pulse = row['stress']
    pressure = max(0.,pulse['pressure'])
    absorbed = np.array(pulse['absorbed'])[gu]
    mechanical = base-np.maximum(0,.5*pressure-absorbed)
    # Require an increase in new loan rates during a run-up. When these two
    # conditions fail, preserve the existing forecast and any embedded pressure.
    rising = row['x'][0]>0
    rising_cost = row['x'][5]<0
    conditional = base-np.maximum(0,pressure-absorbed) if rising and rising_cost else base
    return mechanical,conditional


def evaluate(data,panel,old,folder):
    validate_manifest(data,panel,old)
    forecasts = path(panel['rows'])
    dates = list(forecasts)
    if [r['t'] for r in old['rows']]!=dates:
        raise ValueError('Wrong forecasts')
    expert = compare.experts(folder,dates,data)
    index = {r['t']:r for r in panel['rows']}
    rows = []
    for past in old['rows']:
        t = past['t']
        m = data['meta'][:,0]==t
        gu = data['meta'][m,2]
        base,fixed = data['reference'][m].T
        center = index[t]['center']
        dev = base-center
        f = forecasts[t]
        p = past['scores']['free']
        down = expert[t][:,:2].mean(axis=1)
        up = expert[t][:,2:].mean(axis=1)
        soft = (1-p)*down+p*up
        weight = past['models']['free']['weight']
        auto = base+weight*(soft-base)
        hard = up if p>=.5 else down
        direct = dev+f['direct']['estimate']
        scaled = dev+f['scaled']
        stacked = dev+f['stack']['estimate']

        cycle,stress = pressure_guards(base,gu,index[t])
        # The realized sign enters only the deliberately unachievable diagnostic.
        y = data['y'][m]
        actual = float(np.median(y))
        oracle = up if actual>0 else down
        est = np.column_stack((base,fixed,np.zeros_like(y),auto,hard,oracle,direct,scaled,stacked,cycle,stress))
        losses = 100*np.abs(np.expm1(est-y[:,None]))
        np.testing.assert_allclose(losses[:,3].mean(),past['models']['free']['mape'][-1],atol=1e-7)
        if not np.isfinite(losses).all():
            raise ValueError('Missing output')
        def per_gu(g):
            keep = gu==g
            if not keep.any():
                raise ValueError('Missing district')
            return [int(sum(keep)),*losses[keep].mean(axis=0).tolist()]
        # In these archived folds the up forecast exceeds the down forecast
        # at every observation. This threshold is for the expert mix only.
        threshold = None
        if np.all(up>down) and np.median(down)<0<np.median(up):
            lo,hi = 0.,1.
            for _ in range(42):
                mid = (lo+hi)/2
                if np.median(down+mid*(up-down))<0:
                    lo=mid
                else:
                    hi=mid
            threshold=hi
        rows.append(dict(t=t,n=len(y),actual=actual,priorDown=bool(past['slope']<0),
                         p=p,weight=weight,down=float(np.median(down)),up=float(np.median(up)),
                         crossing=threshold,center=center,forecasts=f,
                         median=np.median(est,axis=0).tolist(),
                         negatives=(est<0).sum(axis=0).tolist(),actualNegative=int(sum(y<0)),
                         errors=losses.mean(axis=0).tolist(),groups=[per_gu(i) for i in range(25)]))
    actual = [r['actual'] for r in rows]
    negative = [r['priorDown'] for r in rows]
    hits = {k:directional([r['median'][j] for r in rows],negative,actual) for j,k in enumerate(ARMS)}
    def assess(gu=None):
        windows = dict(full=evaluate_frame(rows,gu),recent=evaluate_frame(rows[-8:],gu))
        return dict(**windows,pricePass=[k for k in NEW if compare.qualifies(windows,k)])
    city = assess()
    for section,expected in [('full',20.02658959),('recent',12.81792753)]:
        if abs(city[section]['mape']['rolling']-expected)>1e-6:
            raise ValueError('Public baseline changed')
    groups = {g:assess(j) for j,g in enumerate(data['names'].tolist())}
    eligible = {}
    for k in city['pricePass']:
        if k=='stack' and hits[k]['down']>5 and hits[k]['rebound']>=7 and hits[k]['all']>=19:
            eligible[k] = [g for g in groups if k in groups[g]['pricePass']]
    m = data['meta'][:,0]>=dates[0]
    decomposition = split_squared_error(data['y'][m],data['reference'][m,0],data['meta'][m])
    previous = data['meta'][:,1]<=before(20201001,30)
    negative_dates = [t for t in sorted(set(data['meta'][previous,0].tolist()))
                      if np.median(data['y'][data['meta'][:,0]==t])<0]
    def down_sample(ts):
        ys = data['y'][np.isin(data['meta'][:,0],ts)]
        return dict(dates=ts,n=len(ys),median=float(np.median(ys)))
    down = [r for r in rows if r['actual']<0]
    bounce = [r for r in rows if r['priorDown'] and r['actual']>0]
    return dict(arms=ARMS,city=city,districts=groups,eligible=eligible,hits=hits,errors=decomposition,
                decline=evaluate_frame(down),rebound=evaluate_frame(bounce),
                trainDown=down_sample(negative_dates),testDown=down_sample([r['t'] for r in down]),
                stability=stability(rows),rows=rows)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('previous',type=Path,help='JSON from the turning point replay')
    parser.add_argument('experts',type=Path,help='Directory containing turn-0.zip to turn-3.zip')
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    with np.load(fit.PANEL,allow_pickle=False) as f:
        data = dict(f)
    panel = json.loads(DATA.read_text(encoding='utf8'))
    old = json.loads(args.previous.read_text(encoding='utf8'))
    result = evaluate(data,panel,old,args.experts)
    with args.output.open('x',encoding='utf8') as out:
        json.dump(result,out,ensure_ascii=False,allow_nan=False)
    for window in ('full','recent'):
        print(window,result['city'][window]['mape'])
    print(result['hits'],result['eligible'])
