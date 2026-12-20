"""Chronological turning point forecasts and regime-specific model combination."""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import zipfile

import numpy as np

import turns
from turns import fit, offset
import study as previous
from replay import before, qualifies, START

ARMS = ('rolling','fixed','priorExperts','light','tab','new','quarter','auto')
GRID = np.arange(21)/20
FAMILIES = ('free','signed')


def standardize(train, query):
    """Impute with the training mean only. Preserve the scale of the observed series."""
    mu = np.nanmean(train,axis=0)
    sd = np.maximum(np.nanstd(train,axis=0),1e-6)
    z = np.vstack([train,query])
    if np.isinf(z).any() or not np.isfinite(query).all() or not np.isfinite(mu).all():
        raise ValueError('Invalid turning point feature')
    return np.clip((np.where(np.isnan(z),mu,z)-mu)/sd,-3,3)


def fit_score(design, y, limited):
    """Separate signal responses after a falling index, sharing long-run slopes."""
    x = design[:-1]
    y = np.asarray(y)
    if not 0<sum(y)<len(y):
        raise ValueError('Need past examples of both directions')
    w = np.where(y==1,.5/y.mean(),.5/(1-y.mean()))
    rate = len(y)/4
    L = .25*np.linalg.eigvalsh((x.T*w)@x)[-1]+rate
    beta = np.zeros(x.shape[1])
    signs = np.tile(turns.SIGNS,2)
    for _ in range(2000):
        p = 1/(1+np.exp(-np.clip(x@beta,-30,30)))
        gradient = x.T@(w*(p-y))
        gradient[1:] += rate*beta[1:]
        next_beta = beta-gradient/L
        if limited:
            tail = next_beta[-len(signs):]
            tail[:] = signs*np.maximum(0,signs*tail)
        error = np.max(np.abs(next_beta-beta))
        beta = next_beta
        if error<1e-10:
            break
    else:
        raise ValueError('Nonconvergence')
    return float(1/(1+math.exp(-np.clip(design[-1]@beta,-30,30))))


def design(panel, data, signals, t):
    # Reproduce the previous prediction to check the cutoff and align the labels.
    base = previous.history.direction(panel,data,t,'balanced')
    used, observations, labels = [], [], []
    start,end = data['meta'][:,:2].T
    for r in panel['rows']:
        k = r['t']
        if k==t:
            query = np.array(r['x']+signals[t],dtype=float)
            break
        if k>t or r['end']>before(t,30):
            continue
        if k<START:
            if r['end']//100>offset(t//100,-3):
                continue
            target = r['indexReturn']
        else:
            mask = start==k
            if not mask.any() or not np.all(end[mask]==r['end']) or not np.isfinite(data['y'][mask]).all():
                raise ValueError('Inconsistent realized quarter')
            target = np.median(data['y'][mask])
        used.append(k)
        observations.append(r['x']+signals[k])
        labels.append(int(target>0))
    else:
        raise ValueError('Missing origin')
    if (used!=sorted(set(used)) or (used[0],used[-1],len(used),sum(labels))!=
            (base['first'],base['last'],base['quarters'],base['upTrain'])):
        raise ValueError('Timing mismatch')
    x = np.array(observations,dtype=float)
    z = standardize(x,query)
    falling = np.r_[x[:,0],query[0]]<0
    old,changes = np.split(z,[len(panel['columns'])],axis=1)
    rows = np.column_stack((np.ones(len(z)),old,falling.astype(float),
                            changes*(~falling)[:,None],changes*falling[:,None]))
    return rows,labels,base


def phase(negative, up):
    if negative:
        return 'rebound' if up else 'decline'
    return 'expansion' if up else 'downturn'


def classify(panel, data, signals, price, t):
    rows,y,base = design(panel,data,signals,t)
    prior = previous.directions(panel,data,t,base,price)[1]
    slope = next(r['x'][0] for r in panel['rows'] if r['t']==t)
    out = dict(long=base['p'],prior=prior['p'])
    for key in FAMILIES:
        out[key] = fit_score(rows,y,key=='signed')
    return dict(t=t,slope=slope,quarters=len(y),last=base['last'],scores=out)


def choose(records, t, state, p):
    """Only old forecast errors known by the forecast date can set the mixture."""
    mature = [r for r in records if r['t']<t and r['end']<=before(t,30)]
    same = [r for r in mature if r['phase']==state]
    others = [r for r in mature if r['phase']!=state]
    anchor = .1+.3*abs(2*p-1)
    penalty = 4*(GRID-anchor)**2
    objective = penalty.copy()
    if same:
        objective += np.sum([r['loss'] for r in same],axis=0)
    if others:
        # Borrow at most two quarters of evidence from other predicted phases.
        objective += min(2,len(others))*np.mean([r['loss'] for r in others],axis=0)
    if not np.isfinite(objective).all():
        raise ValueError('Invalid loss curve')
    idx = min(range(len(GRID)),key=lambda j:(objective[j],GRID[j]))
    return dict(weight=float(GRID[idx]),anchor=anchor,matched=len(same),mature=len(mature),
                lastEnd=max((r['end'] for r in mature),default=None))


def experts(folder,dates,data):
    results = {}
    digest = turns.signature()
    for shard in range(4):
        with zipfile.ZipFile(folder/f'turn-{shard}.zip') as z:
            m = json.loads(z.read('manifest.json'))
            targets = dates[shard::4]
            if (m['shard']!=shard or m['source']!=digest or set(map(str,targets))!=set(m['quarters'])
                    or sorted(z.namelist())!=sorted(['manifest.json']+[f'{t}.npy' for t in targets])):
                raise ValueError('Wrong forecast calendar or sources')
            for t in targets:
                raw = z.read(f'{t}.npy')
                if hashlib.sha256(raw).hexdigest()!=m['quarters'][str(t)]:
                    raise ValueError('Damaged forecast')
                v = np.load(io.BytesIO(raw),allow_pickle=False)
                ids = np.flatnonzero(data['meta'][:,0]==t)
                if v.shape!=(len(ids),5) or not np.isfinite(v).all():
                    raise ValueError('Missing expert forecasts')
                np.testing.assert_array_equal(ids,v[:,0])
                results[t] = v[:,1:]
    return results


def combine(p,predictions):
    return (1-p)*predictions[:,:2]+p*predictions[:,2:]


def forecast(panel,data,signals,price,t,old,new,history):
    ids = np.flatnonzero(data['meta'][:,0]==t)
    ref = data['reference'][ids]
    direction = classify(panel,data,signals,price,t)
    falling = direction['slope']<0
    out = {}
    for name in FAMILIES:
        p = direction['scores'][name]
        state = phase(falling,p>=.5)
        decision = choose(history[name],t,state,p)
        light,tab = combine(p,new).T
        prior = combine(p,old).mean(axis=1)
        candidate = (light+tab)/2
        auto = ref[:,0]+decision['weight']*(candidate-ref[:,0])
        estimates = np.column_stack((ref,prior,light,tab,candidate,.75*ref[:,0]+.25*candidate,auto))
        out[name] = (dict(phase=state,**decision),estimates)

    # Score the current fold after every prediction and weight is final.
    y = data['y'][ids]
    end, = np.unique(data['meta'][ids,1])
    actual = float(np.median(y))
    direction.update(actual=int(actual>0),realized=phase(falling,actual>0),end=int(end),n=len(ids),
                     growth=float(100*np.expm1(actual)),rollingUp=int(np.median(ref[:,0])>0))
    for name,(decision,estimates) in out.items():
        errors = 100*np.abs(np.expm1(estimates-y[:,None]))
        if not np.isfinite(errors).all():
            raise ValueError('Invalid out-of-time forecasts')
        detail = []
        for gu in range(25):
            mask = data['meta'][ids,2]==gu
            if not mask.any():
                raise ValueError('Empty district in test data')
            detail.append([int(mask.sum()),*errors[mask].mean(axis=0).round(9).tolist()])
        out[name] = dict(**decision,autoUp=int(np.median(estimates[:,-1])>0),
                         mape=errors.mean(axis=0).round(9).tolist(),districts=detail,
                         growth=(100*np.expm1(np.median(estimates,axis=0))).round(6).tolist())
        grid = ref[:,:1]+(estimates[:,5:6]-ref[:,:1])*GRID
        loss = 100*np.abs(np.expm1(grid-y[:,None])).mean(axis=0)
        np.testing.assert_allclose(loss[[0,5,20]],errors[:,[0,6,5]].mean(axis=0),rtol=1e-9)
        history[name].append(dict(t=t,end=int(end),phase=decision['phase'],loss=loss))
    return dict(**direction,models=out)


def hits(rows,key):
    actual = np.array([r['actual'] for r in rows],dtype=bool)
    falling = np.array([r['slope']<0 for r in rows])
    if key=='rolling':
        guess = np.array([r['rollingUp'] for r in rows],dtype=bool)
    elif key.endswith('Auto'):
        guess = np.array([r['models'][key[:-4]]['autoUp'] for r in rows],dtype=bool)
    else:
        guess = np.array([r['scores'][key]>=.5 for r in rows])
    return dict(n=len(rows),down=int(sum(~actual)),rebound=int(sum(actual&falling)),
                correct=int(sum(guess==actual)),correctDown=int(sum(~guess&~actual)),
                correctRebound=int(sum(guess&actual&falling)),correctUp=int(sum(guess&actual)),
                falseDown=int(sum(~guess&actual)),falseRebound=int(sum(guess&~actual&falling)),
                flaggedRebound=int(sum(guess&falling)),negative=int(sum(falling)))


def aggregate(rows,key,gu=None):
    array = np.array([r['models'][key]['districts'] for r in rows])
    if gu is not None:
        array = array[:,gu:gu+1]
    counts = array[:,:,0]
    weights = counts.sum(axis=1)
    quarterly = (array[:,:,1:]*counts[:,:,None]).sum(axis=1)/weights[:,None]
    def table(values):
        return dict(zip(ARMS,values.tolist(),strict=True))
    return dict(n=int(weights.sum()),quarters=len(rows),first=rows[0]['t'],last=rows[-1]['t'],
                mape=table(np.average(quarterly,axis=0,weights=weights).round(8)),
                quarterly=table(quarterly.mean(axis=0).round(8)),
                wins=table(np.sum(quarterly<quarterly[:,:1],axis=0)))


def qualified(score,prior):
    return (score['correctDown']>prior['correctDown'] and score['correctRebound']>prior['correctRebound']
            and score['correct']>=18)


def evaluate(rows,data):
    stats = {k:hits(rows,k) for k in ('long','prior','rolling',*FAMILIES,'freeAuto','signedAuto')}
    if (len(rows)!=27 or stats['prior']['correctDown']!=5 or stats['prior']['correct']!=11
            or stats['prior']['rebound']!=7 or stats['long']['correct']!=18):
        raise ValueError('Previous evaluation differs')
    summaries = {}
    for key in FAMILIES:
        def assess(gu=None):
            windows = dict(full=aggregate(rows,key,gu),recent=aggregate(rows[-8:],key,gu))
            return dict(**windows,pricePass=bool(qualifies(windows,'auto')))
        city = assess()
        if (city['full']['n']!=28426 or city['recent']['n']!=8737 or
            abs(city['full']['mape']['rolling']-20.02658959)>1e-6 or
            abs(city['recent']['mape']['rolling']-12.81792753)>1e-6):
            raise ValueError('Inconsistent benchmark')
        groups = {g:assess(i) for i,g in enumerate(data['names'].tolist())}
        ok = qualified(stats[key],stats['prior'])
        eligible = [g for g,d in groups.items() if ok and city['pricePass'] and d['pricePass']]
        states = {}
        for state in ('expansion','downturn','rebound','decline'):
            sub = [r for r in rows if r['models'][key]['phase']==state]
            if not sub:
                continue
            w = [r['models'][key]['weight'] for r in sub]
            states[state] = dict(n=len(sub),low=min(w),high=max(w),mean=sum(w)/len(w),
                                 correct=sum(r['realized']==state for r in sub))
        summaries[key] = dict(city=city,districts=groups,phase=states,eligible=eligible,directionPass=ok,
            down=aggregate([r for r in rows if not r['actual']],key),
            rebound=aggregate([r for r in rows if r['realized']=='rebound'],key))
    return dict(arms=ARMS,stats=stats,summary=summaries,rows=rows)


def run(panel,data,prior,folder):
    dates = sorted(set(int(k) for k in data['meta'][:,0] if k>=20180101))
    price,signals = turns.indicators()
    old = previous.experts(prior,dates,data)
    new = experts(folder,dates,data)
    memory = {key:[] for key in FAMILIES}
    rows = [forecast(panel,data,signals,price,t,old['published',t],new[t],memory) for t in dates]
    return evaluate(rows,data)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('panel',type=Path)
    parser.add_argument('prior',type=Path)
    parser.add_argument('folder',type=Path)
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    with np.load(fit.PANEL,allow_pickle=False) as z:
        data = dict(z)
    panel = json.loads(args.panel.read_text(encoding='utf8'))
    result = run(panel,data,args.prior,args.folder)
    with args.output.open('x',encoding='utf8') as f:
        json.dump(result,f,ensure_ascii=False,allow_nan=False)
    for k,v in result['summary'].items():
        print(k,result['stats'][k],v['eligible'])
        print('full',v['city']['full']['mape'])
        print('recent',v['city']['recent']['mape'])
