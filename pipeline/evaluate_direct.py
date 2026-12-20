"""Walk-forward direct estimates of the same-complex 24-month log price ratio."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import warnings

import numpy as np

from training import before

PANEL = Path(__file__).with_name("direct24.npz")
ARMS = ('rolling', 'fixed', 'light', 'tab', 'equal', 'guarded')
MAX_CONTEXT = 1000
FIRST = {'regional': 20150401, 'long': 20090401}


def split(meta, t, window):
    start, end, gu = meta.T
    train = np.flatnonzero((start >= FIRST[window]) & (end <= before(int(t), 30)))
    test = np.flatnonzero(start == t)
    if (not len(test) or not len(train) or np.max(start[train]) >= t
            or not np.array_equal(np.unique(gu[test]), np.arange(25))):
        raise ValueError('Bad historical split')
    return train, test


def balance(meta, train):
    # One unit of mass per origin. For TabPFN, stratify by quarter and
    # sample without replacement, with a fixed random seed within each fold.
    times = meta[train, 0]
    counts = Counter(times)
    weights = np.array([len(times)/len(counts)/counts[t] for t in times])
    rng = np.random.default_rng(42)
    by_time = [rng.permutation(train[times == t]) for t in sorted(counts)]
    order = np.concatenate([np.arange(len(v)) for v in by_time])
    selected = np.concatenate(by_time)[np.argsort(order, kind='stable')[:MAX_CONTEXT]]
    return weights, rng.permutation(selected)


def predict(training_x, training_y, weights, sample, query):
    from lightgbm import LGBMRegressor
    from blend import checkpoint, verified
    import torch
    from tabpfn import TabPFNRegressor
    cores = min(4, os.cpu_count() or 1)
    torch.set_num_threads(cores)
    # Neither fit receives an old forecast, a residual or any held-out price.
    tree = LGBMRegressor(objective='regression_l1', learning_rate=.045, n_estimators=100,
                         num_leaves=12, min_child_samples=100, reg_lambda=10, max_depth=5,
                         n_jobs=cores, random_state=42, force_col_wise=True, deterministic=True,
                         verbosity=-1)
    tree.fit(training_x, training_y, sample_weight=weights)
    light = tree.booster_.predict(query, num_threads=cores)
    estimator = TabPFNRegressor(model_path=verified(checkpoint()), n_estimators=1,
                                device='cpu', fit_mode='fit_with_cache', random_state=42)
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore', message='Running on CPU with more than 200 samples.*')
        estimator.fit(training_x[sample], training_y[sample])
    tab = np.concatenate([estimator.predict(query[j:j+512], output_type='median')
                          for j in range(0, len(query), 512)])
    if light.shape != (len(query),) or light.shape != tab.shape or not np.isfinite([light, tab]).all():
        raise ValueError('Invalid direct estimate')
    return light, tab


def fold(data, t, window, include_plan=False):
    meta = data['meta']
    train, test = split(meta, t, window)
    x = data['x']
    if window == 'regional' and not np.isfinite(x[np.r_[train, test]]).all():
        raise ValueError('Incomplete regional history')
    if include_plan:
        if t != 20240701 or not np.isfinite(data['plan'][train]).any():
            raise ValueError('No matured forward supply information')
        x = np.column_stack((x, data['plan']))
    weights, sample = balance(meta, train)
    # Map absolute row numbers to the strictly smaller training set.
    context = np.searchsorted(train, sample)
    if not np.array_equal(train[context], sample):
        raise ValueError('Found query row in training context')
    light, tab = predict(x[train], data['y'][train], weights, context, x[test])
    equal = (light+tab)/2
    reference = data['reference'][test]
    predictions = np.column_stack((reference, light, tab, equal, .75*reference[:, 0]+.25*equal))
    y = data['y'][test]
    losses = 100*np.abs(np.expm1(predictions-y[:, None]))
    if not np.isfinite(losses).all():
        raise ValueError('Nonfinite loss')
    scores = []
    for gu in range(25):
        mask = meta[test, 2] == gu
        scores.append([int(mask.sum()), *losses[mask].mean(axis=0).round(9).tolist()])
    result = dict(window=window, plan=include_plan, t=int(t), n=len(test), train=len(train),
                  quarters=len(np.unique(meta[train, 0])), latest=int(max(meta[train, 1])),
                  context=len(sample), metrics=ARMS, scores=scores,
                  median_growth=(100*np.expm1(np.median(np.column_stack((y, predictions)),
                                                     axis=0))).round(6).tolist(),
                  mape=losses.mean(axis=0).round(9).tolist())
    print('FOLD24', json.dumps(result, separators=(',', ':')), flush=True)
    return result, np.column_stack((test, y, predictions))


def run(window, shard, shards, output):
    digest = hashlib.sha256(PANEL.read_bytes()).hexdigest()
    print('PANEL24', digest, window, shard, shards, flush=True)
    with np.load(PANEL, allow_pickle=False) as f:
        data = dict(f)
    dates = np.unique(data['meta'][:, 0])
    origins = dates[dates >= 20180101]
    if len(origins) != 27 or len(data['y']) != 85757:
        raise ValueError('Unexpected panel')
    output.mkdir(exist_ok=True, parents=True)
    results = []
    for t in origins[shard::shards]:
        for plan in ([False, True] if t == 20240701 else [False]):
            result, values = fold(data, t, window, plan)
            results.append(result)
            np.save(output / f'{window}-{t}-{int(plan)}.npy', values, allow_pickle=False)
    with (output / f'{window}-{shard}.json').open('w', encoding='utf8') as f:
        json.dump(dict(panel=digest, results=results), f, allow_nan=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('window', choices=FIRST)
    parser.add_argument('output', type=Path)
    parser.add_argument('--shard', type=int, default=0)
    parser.add_argument('--shards', type=int, default=1)
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards:
        parser.error('Invalid shard number')
    run(args.window, args.shard, args.shards, args.output)
