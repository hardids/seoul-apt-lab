"""Paired replay. Hold both regime experts fixed and change the direction model only."""
import argparse
import io
import json
import math
from pathlib import Path
import sys
import zipfile

import numpy as np

from prepare import COLUMNS, offset

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'pipeline'))
sys.path.insert(0, str(ROOT/'research'/'regime'))
from credit_regime import probability
from evaluate_regime import ARMS, PANEL, signature
from score_regime import aggregate, classification, qualifies
from training import before

FAMILIES = ('previous','short','long','balanced','adaptive')
START = 20090401


def experts(folder):
    """Read previous run's predictions, without extracting any executable content."""
    results = {}
    for i in range(3):
        with zipfile.ZipFile(folder/f'credit-{i}.zip') as z:
            batch = json.loads(z.read(f'credit-{i}.json'))
            if batch['panel'] != signature():
                raise ValueError('Expert source has changed')
            for row in batch['results']:
                t = row['t']
                if t in results or row['window'] != 'credit':
                    raise ValueError('Unexpected expert fold')
                array = np.load(io.BytesIO(z.read(f'credit-{t}.npy')), allow_pickle=False)
                results[t] = (row, array)
    return results


def fit_balanced(x, up, query):
    """Inverse-class-frequency weights, each class receiving half the mass."""
    w = np.where(up == 1, .5/up.mean(), .5/(1-up.mean()))
    center = x.mean(axis=0)
    scale = np.maximum(x.std(axis=0), 1e-6)
    z = np.clip((np.vstack([x, query])-center)/scale, -3, 3)
    design = np.column_stack((np.ones(len(x)), z[:-1]))
    penalty = np.diag([0.] + [len(x)/4] * x.shape[1])
    beta = np.zeros(design.shape[1])
    for _ in range(50):
        p = 1/(1+np.exp(-np.clip(design @ beta, -30, 30)))
        hessian = (design.T*(w*p*(1-p))) @ design + penalty
        step = np.linalg.solve(hessian, design.T @ (w*(p-up)) + penalty @ beta)
        beta -= step
        if np.max(np.abs(step)) < 1e-9:
            break
    else:
        raise ValueError('Balanced logistic fit did not converge')
    return float(1/(1+math.exp(-np.clip(np.r_[1., z[-1]] @ beta, -30, 30))))


def direction(panel, data, t, mode):
    if mode not in ('short','long','balanced') or panel['columns'] != COLUMNS:
        raise ValueError('Unexpected model or features')
    start, end = data['meta'][:, :2].T
    cutoff = before(t, 30)
    train = []
    labels = []
    used = []
    query = None
    for r in panel['rows']:
        origin = r['t']
        if origin > t:
            continue
        if r['monthly'] != offset(origin//100,-3) or r['quarterly'] != offset(origin//100,-9):
            raise ValueError('Check publication allowance')
        if origin == t:
            query = r['x']
            continue
        if r['end'] > cutoff or (mode == 'short' and origin < START):
            continue
        if origin < START:
            # End of the target quarter must precede the origin by two full months.
            if r['end']//100 > offset(t//100, -3):
                continue
            delta = r['indexReturn']
        else:
            mask = start == origin
            if not mask.any() or not np.all(end[mask] == r['end']):
                raise ValueError('Inconsistent target window')
            delta = np.median(data['y'][mask])
        train.append(r['x'])
        labels.append(int(delta > 0))
        used.append(origin)
    x = np.asarray(train, dtype=float)
    y = np.asarray(labels)
    if (query is None or len(y)<8 or not 0 < y.sum() < len(y) or sorted(set(used)) != used
            or len(query) != len(COLUMNS) or not np.isfinite(query).all()):
        raise ValueError('Incomplete or unordered training data')
    # Interbank and overnight rates start in 1991. Only the unavailable early
    # features are imputed. A later gap is an error, not an excuse to backfill.
    for i,j in zip(*np.where(~np.isfinite(x))):
        if j not in (7,8) or offset(used[i]//100,-3) >= (199201 if j == 7 else 199101):
            raise ValueError('Unexpected missing financial feature')
    x = np.where(np.isnan(x), np.nanmean(x, axis=0), x)
    classifier = fit_balanced if mode == 'balanced' else probability
    return dict(p=classifier(x, y, np.asarray(query)), quarters=len(y), upTrain=int(y.sum()),
                first=used[0], last=used[-1], early=sum(t0<START for t0 in used))


def past_predictions(panel, data):
    """Inner walk-forward predictions. Outcome availability is checked in adjust()."""
    points = []
    start = data['meta'][:,0]
    for row in panel['rows']:
        t = row['t']
        if t < 19960101:
            continue
        score = direction(panel, data, t, 'balanced')['p']
        label = row['indexReturn'] if t < START else np.median(data['y'][start == t])
        points.append((t, row['end'], score, int(label>0)))
    return points


def adjust(gate, t, prior):
    # Estimate the cutoff from *completed* inner forecasts only. Optimize the
    # mean of sensitivity and specificity. Break ties toward the neutral cutoff.
    eligible = [(p,y) for origin,end,p,y in prior if origin < t and end <= before(t,30)
                and end//100 <= offset(t//100,-3)]
    pred, actual = np.array(eligible).T
    if min(sum(actual),len(actual)-sum(actual)) < 4:
        raise ValueError('Not enough previously scored forecasts')
    def balanced_score(c):
        return .5*(np.mean(pred[actual==1] >= c) + np.mean(pred[actual==0] < c))
    grid = np.arange(1,20)/20
    cut = max(grid, key=lambda c:(round(balanced_score(c), 10), -abs(c-.5)))
    u = gate['p']
    # Recenter log odds so the historical threshold maps to .5. This is
    # a decision score rather than a calibrated event probability.
    adjusted = u*(1-cut)/(u*(1-cut)+(1-u)*cut)
    return dict(gate, raw=u, threshold=float(cut), calibrationN=len(eligible), p=float(adjusted))


def fold(panel, data, t, archive, prior):
    old, values = archive
    ids = np.flatnonzero(data['meta'][:, 0] == t)
    if (old['latest'] > before(t, 30) or values.shape != (len(ids), 13)
            or not np.isfinite(values).all() or tuple(old['metrics']) != ARMS):
        raise ValueError('Invalid expert artifact')
    np.testing.assert_array_equal(ids, values[:, 0])
    ref = data['reference'][ids]
    np.testing.assert_allclose(ref, values[:, 2:4], rtol=0, atol=1e-12)
    down, up = values[:, 9:11], values[:, 11:13]
    output = {}
    for name in FAMILIES:
        if name == 'previous':
            gate = dict(p=old['p'], quarters=old['quarters'], upTrain=old['upTrain'], early=0)
        elif name == 'adaptive':
            gate = adjust(output['balanced'][0], t, prior)
        else:
            gate = direction(panel, data, t, name)
        p = gate['p']
        light, tab = ((1-p)*down+p*up).T
        soft = (light+tab)/2
        hard = (up if p >= .5 else down).mean(axis=1)
        estimates = np.column_stack((ref,light,tab,soft,hard,.75*ref[:,0]+.25*soft))
        if name == 'previous':
            # Prior expert arrays use float32. Validate all seven original outputs.
            np.testing.assert_allclose(estimates, values[:, 2:9], rtol=0, atol=2e-7)
            estimates = values[:, 2:9]
        output[name] = gate, estimates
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
        if name == 'previous':
            np.testing.assert_allclose(scores, old['scores'], rtol=0, atol=1e-8)
        output[name] = dict(t=t, **gate, actual=int(np.median(y)>0), n=len(y), scores=scores,
                            mape=losses.mean(axis=0).round(9).tolist(),
                            median_growth=(100*np.expm1(np.median(np.column_stack((y,estimates)),
                                                                   axis=0))).round(6).tolist())
    return output


def replay(panel, data, saved):
    dates = sorted(set(int(t) for t in data['meta'][:,0] if t >= 20180101))
    if len(dates) != 27 or set(dates) != set(saved) or len(panel['rows']) != 146:
        raise ValueError('Incomplete evaluation')
    prior = past_predictions(panel,data)
    results = [fold(panel,data,t,saved[t],prior) for t in dates]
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
                    if better and name in ('long','balanced','adaptive')}
        answer[name] = dict(city=city,districts=groups,origins=rows,eligible=eligible,
                            direction=dict(full=direction_score,recent=classification(rows[-8:])),
                            up=aggregate([r for r in rows if r['actual']]),
                            down=aggregate([r for r in rows if not r['actual']]))
    return answer


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('panel', type=Path)
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    with np.load(PANEL, allow_pickle=False) as handle:
        data = dict(handle)
    result = replay(json.loads(args.panel.read_text(encoding='utf8')), data, experts(args.archive))
    with args.output.open('x',encoding='utf8') as f:
        json.dump(result, f, ensure_ascii=False, indent=1, allow_nan=False)
    for name,b in result.items():
        print(name,b['direction']['full'],b['city']['passed'],b['eligible'])
        for w in ('full','recent'):
            print(w, {k:round(v,4) for k,v in b['city'][w]['mape'].items()})
