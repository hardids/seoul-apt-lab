"""Create a de-identified, paired direct-return benchmark from the existing sales panel."""
import argparse
from bisect import bisect_left
import gzip
from itertools import groupby
import json
import math
from pathlib import Path

import numpy as np

import horizon_selection as old
import train_complex
import train_regional as regional
from complex_outlook import FEATURES, LAG
from outlook import date, shift, stamp
from regional_outlook import MODEL, NAMES, approved, inputs
from training import before

COLUMNS = [*FEATURES, 'rateChange', 'rate', 'csi', 'expectedInflation',
           'pastGrowth', 'logTurnoverRatio',
           *['city_'+n for n in NAMES], *['local_'+n for n in NAMES]]


def prepare(rows, blocks, macro, notices, output):
    published = json.loads(MODEL.read_text(encoding='utf8'))
    asof = published['asof']
    signals, data = macro['outlookSignals'], macro['regional']
    names = data['names']
    days = [r[1] for r in rows]
    info = {}
    for t in sorted({r[0] for r in blocks}):
        if t >= 20130401:
            obs = old.observed(signals, t)
        else:
            def rate(cut):
                return max(r for r in signals['policy'] if r[0] < cut)[1]
            current = rate(t)
            obs = dict(rate=current, change=current-rate(stamp(shift(date(t), -12))),
                       csi=np.nan, inflation=np.nan)
        history = rows[bisect_left(days, before(t, 1095+LAG)):bisect_left(days, t)]
        info[t] = dict(obs, **old.conditions(history, t))

    forecasts = {}
    def capture(t, g, predictions):
        rule = published['districts'][g]
        fixed = 5 if approved(rule, old.MIN_GAIN) else old.CODES.index(rule['reference'])
        # Column 6 re-selects as of t. The fixed variant is a retrospective benchmark only.
        forecasts[t, g] = predictions[[6, fixed]].T

    replay = regional.replay(blocks, info, data, asof, notices, observe=capture)
    for window in ('full', 'recent'):
        expected = published['validation'][window]
        actual = replay['validation'][window]
        for metric in ('mape', 'quarterly'):
            for key in ('selected', 'eligibleOnly'):
                if actual[metric][key] != expected[metric][key]:
                    raise ValueError(f'Incumbent mismatch {window} {metric} {key}')
    features, outcomes, references, metadata, plans = [], [], [], [], []
    for t, batch in groupby(blocks, key=lambda r: r[0]):
        now = info[t]
        common = [now['change'], now['rate'], now['csi'], now['inflation'],
                  now['growth'], math.log(now['volume']/now['prior'])]
        city, local = np.full(6, np.nan), np.full((25, 6), np.nan)
        if t >= 20150401:
            city, local, _ = inputs(data, t)
        units = regional.supply_test(notices, t)
        for _, end, g, _, group in batch:
            gu = names.index(g)
            n = len(group)
            # Do not export apartment IDs, prices, exact areas, floors or transaction dates.
            z = np.asarray([r[1] for r in group])
            features.append(np.column_stack((z, np.tile(np.r_[common, city, local[gu]], (n, 1)))))
            outcomes.extend(r[2] for r in group)
            references.append(forecasts[t, g] if t >= 20180101 else np.full((n, 2), np.nan))
            metadata.extend([(t, end, gu)] * n)
            plans.extend([math.log1p(units[g]) if t >= 20220101 and notices else np.nan] * n)
    with output.open('xb') as f:
        np.savez_compressed(f, x=np.vstack(features).astype('<f4'), y=np.array(outcomes),
                            reference=np.vstack(references), meta=np.asarray(metadata, dtype='<i4'),
                            plan=np.array(plans, dtype='<f4'), columns=COLUMNS, names=names)
    print(len(outcomes), len(forecasts), output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('macro', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--notices', type=Path)
    args = parser.parse_args()
    bundle = json.load(gzip.open(args.bundle))
    macro = json.loads(args.macro.read_text(encoding='utf8'))
    rows = train_complex.transactions(args.directory, bundle['apts'])
    blocks = train_complex.panel(rows, bundle, macro, bundle['meta']['last'])[24]
    prepare(rows, blocks, macro, regional.planned(args.notices, macro['regional']['names']), args.output)
