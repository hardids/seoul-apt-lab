"""Walk-forward comparison of indicators and retrained experts on identical outcomes."""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import zipfile

import numpy as np

import fit
from inputs import COLUMNS, offset
import replay as history
from replay import ARMS, START, aggregate, before, classification, qualifies

FAMILIES = ('previous', 'gateOnly', 'full', 'constrained', 'alternate', 'alternateConstrained')
SIGNS = np.array([-1,-1,-1,-1,-1,1,1,1,-1])


def constrained_score(x, up, query, explain=False):
    """Use the same balanced loss and L2 penalty. Project only the nine added slopes."""
    w = np.where(up == 1, .5/up.mean(), .5/(1-up.mean()))
    z = np.clip((np.vstack([x,query])-x.mean(axis=0))/np.maximum(x.std(axis=0),1e-6),-3,3)
    design = np.column_stack((np.ones(len(x)), z[:-1]))
    penalty = len(x)/4
    lipschitz = .25*np.linalg.eigvalsh((design.T*w) @ design)[-1]+penalty
    beta = np.zeros(design.shape[1])
    for _ in range(2000):
        p = 1/(1+np.exp(-np.clip(design@beta,-30,30)))
        gradient = design.T @ (w*(p-up))
        gradient[1:] += penalty*beta[1:]
        step = beta-gradient/lipschitz
        tail = step[-len(SIGNS):]
        tail[:] = SIGNS*np.maximum(0,SIGNS*tail)
        error = np.max(np.abs(step-beta))
        beta = step
        if error < 1e-10:
            break
    else:
        raise ValueError('Projected fit did not converge')
    contributions = np.r_[1.,z[-1]] * beta
    logit = contributions.sum()
    def score(value):
        return float(1/(1+math.exp(-np.clip(value,-30,30))))
    if not explain:
        return score(logit)
    # Post-fit diagnostic only. Replace a feature group by its training mean at
    # the query date while keeping model parameters and all other inputs fixed.
    groups = dict(pir=[0],khai=[1],gap=[2],rates=[3,4],income=[5,6,7],trend=[8],
                  burden=[0,1],all=list(range(9)))
    added = contributions[-len(SIGNS):]
    neutral = {k:score(logit-added[index].sum()) for k,index in groups.items()}
    return score(logit),neutral


def validate_dates(doc, panel):
    dates = [offset(198804,3*j)*100+1 for j in range(146)]
    if [r['t'] for r in panel['rows']] != dates or [r['t'] for r in doc['rows']] != dates:
        raise ValueError('Unexpected calendar')
    for row in doc['rows']+[doc['sensitivity']]:
        m = row['t']//100
        if any(row[k]!=offset(m,-lag) for k,lag in
               [('month',3),('quarter',7),('wages',10),('mortgage',5)]):
            raise ValueError('Check publication lags')
    alt = doc['sensitivity']
    first = doc['rows'][dates.index(20180401)]
    if alt['t']!=20180401 or alt['x'][1:]!=first['x'][1:]:
        raise ValueError('Only one PIR can differ')


def directions(panel, data, t, base, new):
    """Rebuild the exact sample used in the prior study, withholding immature targets."""
    start,end = data['meta'][:,:2].T
    train, labels, used = [], [], []
    query = None
    for r in panel['rows']:
        origin = r['t']
        if origin==t:
            query = np.array(r['x']+new[t],dtype=float)
            break
        if origin>t or r['end']>before(t,30):
            continue
        if origin<START:
            if r['end']//100>offset(t//100,-3):
                continue
            change = r['indexReturn']
        else:
            mask = start==origin
            if not mask.any() or not np.all(end[mask]==r['end']):
                raise ValueError('Different apartment horizons')
            change = np.median(data['y'][mask])
        train.append(r['x']+new[origin])
        labels.append(int(change>0))
        used.append(origin)
    if (query is None or not np.isfinite(query).all() or used!=sorted(set(used))
            or (len(used),sum(labels),used[0],used[-1]) !=
            (base['quarters'],base['upTrain'],base['first'],base['last'])):
        raise ValueError('Misaligned observations')
    x = np.array(train,dtype=float)
    # Neutral (zero after centering) for indicators that did not yet exist.
    x = np.where(np.isnan(x),np.nanmean(x,axis=0),x)
    if not np.isfinite(x).all() or len(query)!=len(history.COLUMNS)+len(COLUMNS):
        raise ValueError('Unknown feature set')
    y = np.asarray(labels)
    score,neutral = constrained_score(x,y,query,explain=True)
    return [dict(base,p=history.fit_balanced(x,y,query)),dict(base,p=score,neutral=neutral)]


def gates(panel,data,t,features):
    base = history.direction(panel,data,t,'balanced')
    normal, limited = directions(panel,data,t,base,features[0])
    alt, alt_limit = directions(panel,data,t,base,features[1])
    return dict(previous=base,gateOnly=normal,full=normal,constrained=limited,
                alternate=alt,alternateConstrained=alt_limit)


def experts(folder, dates, data):
    """Read each CI shard only after verifying inputs, checksums, row keys and dates."""
    result = {}
    source = fit.signature()
    for family in ('published','alternate'):
        for i in range(3):
            targets = {t for t in dates[i::3] if family=='published' or t==20180401 or t>=20201001}
            with zipfile.ZipFile(folder/f'afford-{family}-{i}.zip') as z:
                meta = json.loads(z.read('manifest.json'))
                if (meta.get('source')!=source or meta.get('family')!=family or meta.get('shard')!=i
                        or set(meta['quarters'])!={str(t) for t in targets}
                        or sorted(z.namelist())!=sorted(['manifest.json']+[f'{t}.npy' for t in targets])):
                    raise ValueError('Unexpected expert panel or shard')
                for t in targets:
                    raw = z.read(f'{t}.npy')
                    if hashlib.sha256(raw).hexdigest()!=meta['quarters'][str(t)]:
                        raise ValueError('Damaged expert predictions')
                    values = np.load(io.BytesIO(raw),allow_pickle=False)
                    ids = np.flatnonzero(data['meta'][:,0]==t)
                    if values.shape!=(len(ids),5) or not np.isfinite(values).all():
                        raise ValueError('Incomplete expert predictions')
                    np.testing.assert_array_equal(ids,values[:,0])
                    result[family,t] = values[:,1:]
    for t in dates:
        result.setdefault(('alternate',t),result['published',t])
    return result


def fold(panel, data, t, older, fitted, features):
    old, values = older
    ids = np.flatnonzero(data['meta'][:,0]==t)
    if (old['latest']>before(t,30) or values.shape!=(len(ids),13)
            or not np.isfinite(values).all() or tuple(old['metrics'])!=ARMS):
        raise ValueError('Invalid previous forecasts')
    np.testing.assert_array_equal(ids,values[:,0])
    ref = data['reference'][ids]
    np.testing.assert_allclose(ref,values[:,2:4],rtol=0,atol=1e-12)
    candidates = gates(panel,data,t,features)
    output = {}
    for name in FAMILIES:
        gate = candidates[name]
        if name in ('previous','gateOnly'):
            experts_here = values[:,9:13]
        else:
            experts_here = fitted['alternate' if name.startswith('alternate') else 'published',t]
        down, up = experts_here[:,:2], experts_here[:,2:]
        p = gate['p']
        light, tab = ((1-p)*down+p*up).T
        soft = (light+tab)/2
        hard = (up if p>=.5 else down).mean(axis=1)
        output[name] = gate,np.column_stack((ref,light,tab,soft,hard,.75*ref[:,0]+.25*soft))
    # Only score after all forecasts have been made.
    y = data['y'][ids]
    np.testing.assert_allclose(y, values[:, 1], rtol=0, atol=1e-12)
    for name, (gate, estimates) in output.items():
        losses = 100*np.abs(np.expm1(estimates-y[:,None]))
        if not np.isfinite(losses).all():
            raise ValueError('Invalid model output')
        scores = []
        for gu in range(25):
            mask = data['meta'][ids, 2] == gu
            if not mask.any():
                raise ValueError('Empty district')
            scores.append([int(mask.sum()), *losses[mask].mean(axis=0).round(9).tolist()])
        output[name] = dict(t=t, **gate, actual=int(np.median(y)>0), n=len(y), scores=scores,
                            mape=losses.mean(axis=0).round(9).tolist(),
                            median_growth=(100*np.expm1(np.median(np.column_stack((y,estimates)),
                                                                   axis=0))).round(6).tolist())
    return output


def replay(panel, data, archive, folder):
    dates = sorted(set(int(t) for t in data['meta'][:,0] if t>=20180101))
    saved = history.experts(archive)
    if len(dates)!=27 or set(dates)!=set(saved):
        raise ValueError('Missing evaluation fold')
    doc = json.loads(fit.PATH.read_text(encoding='utf8'))
    validate_dates(doc,panel)
    features = [fit.extended(doc,alt) for alt in (False,True)]
    fitted = experts(folder,dates,data)
    results = [fold(panel,data,t,saved[t],fitted,features) for t in dates]
    answer = {}
    for name in FAMILIES:
        rows = [result[name] for result in results]
        def evaluate(gu=None):
            periods = dict(full=aggregate(rows,gu),recent=aggregate(rows[-8:],gu))
            return dict(**periods, passed=[a for a in ARMS[2:] if qualifies(periods,a)])
        city = evaluate()
        if (city['full']['n'] != 28426 or city['recent']['n'] != 8737
                or abs(city['full']['mape']['rolling']-20.02659) > .000001
                or abs(city['recent']['mape']['rolling']-12.817928) > .000001):
            raise ValueError('Not the same publication benchmark')
        groups = {gu:evaluate(i) for i,gu in enumerate(data['names'].tolist())}
        direction_score = classification(rows)
        old = answer['previous']['direction']['full'] if answer else direction_score
        better = (direction_score['correctDown'] > old['correctDown']
                  and direction_score['correct'] >= old['correct'])
        eligible = {m:[g for g in groups if m in groups[g]['passed']] for m in city['passed']
                    if better and name in ('full','constrained')}
        answer[name] = dict(city=city,districts=groups,origins=rows,eligible=eligible,
                            direction=dict(full=direction_score,recent=classification(rows[-8:])),
                            up=aggregate([r for r in rows if r['actual']]),
                            down=aggregate([r for r in rows if not r['actual']]))
    baseline = answer['previous']
    check = baseline['direction']['full']
    if (check['correctDown']!=1 or check['correct']!=18 or check['down']!=8
            or abs(baseline['city']['full']['mape']['soft']-20.862656)>1e-5
            or abs(baseline['city']['recent']['mape']['soft']-13.144842)>1e-5):
        raise ValueError('Prior study did not reproduce')
    return answer


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path,help='Prior panel.json and credit-0.zip through credit-2.zip')
    parser.add_argument('predictions',type=Path,help='Six afford-*.zip shards')
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    with np.load(fit.PANEL,allow_pickle=False) as handle:
        data = dict(handle)
    panel = json.loads((args.archive/'panel.json').read_text(encoding='utf8'))
    result = replay(panel,data,args.archive,args.predictions)
    with args.output.open('x',encoding='utf8') as f:
        json.dump(result,f,ensure_ascii=False,indent=1,allow_nan=False)
    for name,b in result.items():
        print(name,b['direction']['full'],b['city']['passed'],b['eligible'])
        for w in ('full','recent'):
            print(w, {k:round(v,4) for k,v in b['city'][w]['mape'].items()})
