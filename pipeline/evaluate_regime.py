"""Out-of-time 24-month price forecasts from separate up and down experts."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from credit_regime import SOURCE, inputs, load_credit
from evaluate_direct import PANEL, balance, predict

ARMS = ('rolling', 'fixed', 'light', 'tab', 'soft', 'hard', 'guarded')


def signature():
    return hashlib.sha256(PANEL.read_bytes()+SOURCE.read_text(encoding='utf8').encode()).hexdigest()


def fold(data, t, family, credit):
    gate = inputs(data, t, family == 'credit', credit)
    train, test = gate['train'], gate['test']
    p = gate['probability']
    forecasts, support = [], []
    for state in (0, 1):
        mask = gate['regime'] == state
        rows = train[mask]
        weights, sample = balance(data['meta'], rows)
        context = np.searchsorted(rows, sample)
        if not np.array_equal(rows[context], sample):
            raise ValueError('Incorrect expert context')
        support.append([len(rows), len(sample)])
        forecasts.append(np.array(predict(gate['train_x'][mask], data['y'][rows], weights,
                                          context, gate['query_x'])))
    down, up = forecasts
    light, tab = (1-p)*down+p*up
    soft = (light+tab)/2
    hard = (up if p >= .5 else down).mean(axis=0)
    ref = data['reference'][test]
    guarded = .75*ref[:, 0]+.25*soft
    estimates = np.column_stack((ref, light, tab, soft, hard, guarded))
    # Open the held-out labels only for scoring, after all estimates are final.
    y = data['y'][test]
    losses = 100*np.abs(np.expm1(estimates-y[:, None]))
    if not np.isfinite(losses).all():
        raise ValueError('Invalid losses')
    scores = []
    for gu in range(25):
        mask = data['meta'][test, 2] == gu
        if not mask.any():
            raise ValueError('Missing district')
        scores.append([int(mask.sum()), *losses[mask].mean(axis=0).round(9).tolist()])
    growth = np.column_stack((y, estimates, down.mean(axis=0), up.mean(axis=0)))
    row = dict(t=int(t), window=family, n=len(test), train=len(train), quarters=gate['quarters'],
               upTrain=gate['up'], latest=int(data['meta'][train, 1].max()), support=support,
               p=p, actual=int(np.median(y) > 0), gate=gate['gate'], vintage=gate['vintage'],
               metrics=ARMS, scores=scores, median_growth=(100*np.expm1(np.median(growth, axis=0))).round(7).tolist(),
               mape=losses.mean(axis=0).round(9).tolist())
    print('FOLDREG', json.dumps(row, separators=(',', ':'), allow_nan=False), flush=True)
    return row, np.column_stack((test, y, estimates, down.T, up.T))


def run(family, output, shard, shards):
    digest = signature()
    print('PANELREG', digest, family, shard, shards, flush=True)
    with np.load(PANEL, allow_pickle=False) as f:
        data = dict(f)
    credit = load_credit()
    dates = np.unique(data['meta'][:, 0])
    origins = dates[dates >= 20180101]
    if len(origins) != 27 or len(data['y']) != 85757:
        raise ValueError('Unexpected panel')
    output.mkdir(exist_ok=True, parents=True)
    results = []
    for t in origins[shard::shards]:
        row, values = fold(data, t, family, credit)
        np.save(output / f'{family}-{t}.npy', values, allow_pickle=False)
        results.append(row)
    with (output / f'{family}-{shard}.json').open('w', encoding='utf8') as f:
        json.dump(dict(panel=digest, results=results), f, allow_nan=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('family', choices=('credit', 'control'))
    parser.add_argument('output', type=Path)
    parser.add_argument('--shard', type=int, default=0)
    parser.add_argument('--shards', type=int, default=1)
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards:
        parser.error('Invalid shard number')
    run(args.family, args.output, args.shard, args.shards)
