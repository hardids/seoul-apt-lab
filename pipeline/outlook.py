"""Direct multi-horizon forecasts of REB district indices, separate from today's unit values."""
from bisect import bisect_right
from calendar import monthrange
import datetime as dt
import math

import numpy as np

MONTHS = (3, 12, 24)
VERSION = 'REB-direct-ridge-v1'
SCALE = 1_000_000
BUFFER = dt.timedelta(days=14)


def date(n):
    return dt.date(n // 10000, n // 100 % 100, n % 100)


def stamp(d):
    return d.year * 10000 + d.month * 100 + d.day


def shift(d, months):
    year, month0 = divmod(d.year * 12 + d.month - 1 + months, 12)
    month = month0 + 1
    return dt.date(year, month, min(d.day, monthrange(year, month)[1]))


def series(macro, districts, asof):
    """Require the long series and published weekly feed to be from the same workbook."""
    history = macro['indexHistory']
    names = history['columns']
    rows = history['rows']
    weekly = macro['weekly']
    if (len(districts) != 25 or names != sorted(set(districts) | {'서울'})
            or not rows or rows[-1][0] != weekly[-1][0] or rows[0][0] != 20120507):
        raise ValueError('Incomplete district index history')
    dates = [date(r[0]) for r in rows]
    if any((b-a).days not in (7, 14) for a,b in zip(dates, dates[1:])):
        raise ValueError('Missing or reordered week in district index history')
    by_week = {r[0]: r[1:] for r in rows}
    for day, published, values in weekly:
        if not day <= published <= asof or by_week.get(day) != [values[n] for n in names]:
            raise ValueError('Unpublished or inconsistent REB values')
    raw = np.array([r[1:] for r in rows], dtype=float)
    if raw.shape != (len(rows), 26) or not np.all((0 < raw) & (raw < 1000)):
        raise ValueError('Invalid index values')
    city = names.index('서울')
    log_index = np.log(raw)
    return dates, [n for n in names if n != '서울'], np.delete(log_index, city, axis=1), log_index[:,city]


def features(dates, local, seoul):
    # Use real calendar offsets. Holidays can leave a two-week gap between reports.
    changes = []
    for months in (1, 3, 12):
        past = [max(0, bisect_right(dates, shift(d, -months))-1) for d in dates]
        changes.extend((local-local[past], np.broadcast_to((seoul-seoul[past])[:,None], local.shape)))
    return np.stack(changes, axis=2)


def endpoints(dates, months):
    # A partial horizon must never be used as a realized training or evaluation target.
    return np.array([bisect_right(dates, end)-1 if end <= dates[-1] else len(dates)
                     for end in (shift(d, months) for d in dates)])


def predict(dates, local, x, ends, origin, months):
    """Pool districts and shrink the fit toward no change for overlapping horizons."""
    start = bisect_right(dates, shift(dates[0], 12)-dt.timedelta(days=1))
    # Training outcomes must have matured before this origin, with a reporting buffer.
    stop = bisect_right(dates, dates[origin]-BUFFER)
    ids = np.flatnonzero((np.arange(len(dates)) >= start) & (ends < stop))
    if len(ids) < 52:
        raise ValueError('Insufficient mature index windows')
    train = x[ids].reshape(-1, x.shape[-1])
    target = (local[ends[ids]]-local[ids]).ravel()
    mu = train.mean(axis=0)
    sd = np.maximum(1e-6, train.std(axis=0))
    z = (train-mu)/sd
    # Count all 25 districts at a date as one time observation. Regularization
    # adds the equivalent weight of two horizon lengths of zero-return history.
    penalty = 2 * (52 * months / 12) * local.shape[1]
    intercept = target.sum()/(len(target)+penalty)
    beta = np.linalg.solve(z.T@z + penalty*np.eye(z.shape[1]), z.T@(target-target.mean()))
    estimate = intercept + np.clip((x[origin]-mu)/sd, -3, 3) @ beta
    return estimate, len(ids), dates[ends[ids[-1]]]


def period(dates, names, local, x, months, asof):
    ends = endpoints(dates, months)
    # One origin per calendar month, refitting separately at every historical cutoff.
    origins = [i for i,d in enumerate(dates) if d.year >= 2018 and d.month != dates[i-1].month
               and ends[i] < len(dates)]
    if len(origins) < 36:
        raise ValueError('Too few completed backtest months')
    predicted = np.stack([predict(dates, local, x, ends, i, months)[0] for i in origins])
    actual = local[ends[origins]]-local[origins]
    mape = 100*np.abs(np.expm1(predicted-actual))
    flat = 100*np.abs(np.expm1(-actual))
    # Magnitude relative to the forecast for translating errors into price ranges.
    spread = 100*np.quantile(np.abs(np.expm1(actual-predicted)), .8, axis=0)
    now, n, trained_to = predict(dates, local, x, ends, len(dates)-1, months)
    factors = {}
    for j,gu in enumerate(names):
        factor = round(SCALE * math.exp(float(now[j])))
        if not 0 < factor or not 0 <= spread[j] < 100:
            raise ValueError(f'Invalid district outlook for {gu}')
        factors[gu] = dict(factor=factor, error80=round(float(spread[j]), 3),
                           mape=round(float(mape[:,j].mean()), 3), flat=round(float(flat[:,j].mean()), 3))
    return dict(target=stamp(shift(date(asof), months)), trainedWeeks=n, trainThrough=stamp(trained_to),
                first=stamp(dates[origins[0]]), last=stamp(dates[origins[-1]]), origins=len(origins),
                mape=round(float(mape.mean()), 3), flat=round(float(flat.mean()), 3), districts=factors)


def build_outlook(macro, districts, asof):
    dates, names, local, seoul = series(macro, districts, asof)
    x = features(dates, local, seoul)
    return dict(version=VERSION, scale=SCALE, asof=asof, weeks=len(dates),
                firstWeek=stamp(dates[0]), lastWeek=stamp(dates[-1]), published=macro['weekly'][-1][1],
                periods={str(m):period(dates,names,local,x,m,asof) for m in MONTHS})
