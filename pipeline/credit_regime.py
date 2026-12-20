"""Real-time information set and an expanding, quarterly Seoul direction model."""
import json
import math
from pathlib import Path

import numpy as np

from training import before

SOURCE = Path(__file__).with_name('credit_history.json')
BASE = ('policyChange', 'policy', 'pastGrowth', 'logTurnoverRatio')
EXTRA = ('mortgage', 'mortgageChange', 'householdLoansYoY', 'policyPulse',
         'debtServiceGap')


def load_credit():
    return json.loads(SOURCE.read_text(encoding='utf8'))


def observed(data, t, past_growth):
    """The latest releases strictly before a quarterly origin, never a future revision."""
    if t % 10000 not in (101, 401, 701, 1001):
        raise ValueError('Expected the first day of a quarter')
    y, m = t//10000, t//100 % 100
    # At 1 April, for example, take February mortgage rates and Q4 loan growth.
    month = (y - int(m == 1))*100 + (m-3) % 12 + 1
    quarter = (y - int(m <= 4))*100 + ((m-1)//3 - 2) % 4 + 1

    def release(key, stamp):
        records = [r for r in data[key] if r[0] == stamp and r[1] < t]
        if len(records) != 1:
            raise ValueError(f'Missing or duplicate {key} vintage {stamp} at {t}')
        return records[0]

    _, rate_day, _, rate = release('mortgage', month)
    _, _, _, previous = release('mortgage', month - 100)
    _, loan_day, _, balance, growth, _ = release('loans', quarter)
    if not (before(t, 50) <= rate_day < t and before(t, 95) <= loan_day < t
            and min(rate, previous, balance) > 0 and -30 < growth < 50):
        raise ValueError('Unexpected release, stale credit inputs or implausible level')
    recent = [(date, sign) for date, sign, *_ in data['events'] if t-10000 <= date < t]
    if any(sign not in (-1, 1) for _, sign in recent):
        raise ValueError('Unknown policy direction')
    pulse = sum(sign for _, sign in recent)
    # Change in fixed-payment cost per won borrowed at a 20-year term.
    # Scale the two-year price trend to one year and compare it with loan growth.
    def payment(annual):
        r = annual / 1200
        return r/(1 - (1+r)**-240)
    gap = past_growth/2 + math.log(payment(rate)/payment(previous)) - math.log1p(growth/100)
    x = [rate, rate-previous, growth, pulse, gap]
    return x, dict(month=month, rateDay=rate_day, quarter=quarter, loanDay=loan_day,
                   events=[day for day, _ in recent])


def probability(x, up, query):
    """Penalized logistic regression. Each mature origin contributes exactly once."""
    if len(up) < 8 or not 0 < up.sum() < len(up):
        raise ValueError('Need observations from both regimes')
    center = x.mean(axis=0)
    scale = np.maximum(x.std(axis=0), 1e-6)

    def standardized(a):
        return np.clip((a-center)/scale, -3, 3)

    design = np.column_stack((np.ones(len(x)), standardized(x)))
    penalty = np.diag([0.] + [len(x)/4] * x.shape[1])
    beta = np.zeros(design.shape[1])
    for _ in range(50):
        p = 1/(1+np.exp(-np.clip(design @ beta, -30, 30)))
        hessian = (design.T*(p*(1-p))) @ design + penalty
        step = np.linalg.solve(hessian, design.T @ (p-up) + penalty @ beta)
        beta -= step
        if np.max(np.abs(step)) < 1e-9:
            break
    else:
        raise ValueError('Logistic fit failed to converge')
    return float(1/(1+math.exp(-np.clip(np.r_[1., standardized(query)] @ beta, -30, 30))))


def inputs(data, t, with_credit, credit):
    """Construct forecasts from prior time blocks, separating training from evaluation."""
    meta = data['meta']
    start, end = meta[:, :2].T
    train = np.flatnonzero(end <= before(int(t), 30))
    test = np.flatnonzero(start == t)
    if len(test) == 0 or not len(train) or start[train].max() >= t:
        raise ValueError('Invalid temporal split')
    times = np.unique(start[train])
    y = data['y'][train]
    a = data['x']
    directions = []
    x = []
    extra = []
    for origin in [*times, t]:
        # No end-quarter information enters features, including any prices
        # from the origin quarter itself. These city covariates are common to all rows.
        ref = a[start == origin][:, [6, 7, 10, 11]]
        if not np.isfinite(ref).all() or not np.all(ref == ref[0]):
            raise ValueError('Inconsistent city-level features')
        features = list(ref[0])
        if with_credit:
            values, vintage = observed(credit, int(origin), float(features[2]))
            features.extend(values)
            extra.append(values)
        x.append(features)
        if origin != t:
            directions.append(int(np.median(y[start[train] == origin]) > 0))
    x = np.asarray(x, dtype=float)
    up = np.asarray(directions, dtype=int)
    p = probability(x[:-1], up, x[-1])
    location = np.searchsorted(times, start[train])
    train_x, query_x = a[train], a[test]
    if with_credit:
        z = np.asarray(extra, dtype=np.float32)
        train_x = np.column_stack((train_x, z[location]))
        query_x = np.column_stack((query_x, np.tile(z[-1], (len(test), 1))))
    return dict(train=train, test=test, probability=p, regime=up[location], train_x=train_x,
                query_x=query_x, quarters=len(times), up=int(up.sum()),
                vintage=vintage if with_credit else {}, gate=x[-1].tolist())
