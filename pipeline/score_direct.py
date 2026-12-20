"""Audit all folds and apply the predeclared 24-month promotion checks."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

from evaluate_direct import ARMS, FIRST, PANEL, MAX_CONTEXT, split
from horizon_selection import MIN_GAIN, MIN_HISTORY
from regional_outlook import MODEL

NAMES = dict(rolling='기존 자동 선택', fixed='현재 구별 모형 고정',
             light='LightGBM', tab='TabPFN v2', equal='두 모델 평균', guarded='기존 75% + 두 모델 평균 25%')
WINDOWS = dict(regional='2015년 2분기부터', long='2009년 2분기부터')


def read_scores(folder):
    digest = hashlib.sha256(PANEL.read_bytes()).hexdigest()
    with np.load(PANEL, allow_pickle=False) as f:
        meta, ref, y, names = f['meta'], f['reference'], f['y'], f['names'].tolist()
    times = sorted(set(meta[meta[:, 0] >= 20180101, 0].tolist()))
    expected = {(k, t, False) for k in FIRST for t in times} | {(k, times[-1], True) for k in FIRST}
    data = {}
    for window in FIRST:
        for file in sorted(folder.rglob(window+'-*.json')):
            batch = json.loads(file.read_text(encoding='utf8'))
            if batch['panel'] != digest:
                raise ValueError(f'Wrong source panel {file}')
            for row in batch['results']:
                t = row['t']
                key = (row['window'], t, row['plan'])
                if key in data or key not in expected or window != key[0] or tuple(row['metrics']) != ARMS:
                    raise ValueError(f'Unexpected or repeated results {key}')
                train, test = split(meta, t, window)
                if (row['n'] != len(test) or row['train'] != len(train)
                        or row['quarters'] != len(np.unique(meta[train, 0]))
                        or row['context'] != min(MAX_CONTEXT, len(train))
                        or row['latest'] != max(meta[train, 1])):
                    raise ValueError(f'Unexpected history {key}')
                scores = np.array(row['scores'])
                if scores.shape != (25, len(ARMS)+1) or not np.isfinite(scores).all() or scores.min() < 0:
                    raise ValueError(f'Invalid scores {key}')
                gu = meta[test, 2]
                errors = 100*np.abs(np.expm1(ref[test]-y[test, None]))
                baseline = np.stack([errors[gu == g].mean(axis=0) for g in range(25)])
                np.testing.assert_array_equal(scores[:, 0], np.bincount(gu))
                np.testing.assert_allclose(scores[:, 1:3], baseline, rtol=0, atol=1e-8)
                np.testing.assert_allclose(np.average(scores[:, 1:], weights=scores[:, 0], axis=0),
                                           row['mape'], rtol=0, atol=1e-8)
                growth = 100*np.expm1(np.median(np.column_stack((y[test], ref[test])), axis=0))
                np.testing.assert_allclose(row['median_growth'][:3], growth, rtol=0, atol=1e-6)
                data[key] = row
    if set(data) != expected:
        raise ValueError(f'Missing results {expected-set(data)}')
    return data, names, times


def aggregate(rows, gu=None):
    array = np.array([r['scores'] for r in rows])
    if gu is not None:
        array = array[:, gu:gu+1, :]
    n = array[:, :, 0]
    means = np.sum(n[:, :, None]*array[:, :, 1:], axis=1)/n.sum(axis=1)[:, None]
    def table(values):
        return dict(zip(ARMS, values.round(8).tolist(), strict=True))
    return dict(n=int(n.sum()), quarters=len(rows), first=rows[0]['t'], last=rows[-1]['t'],
                mape=table(np.average(means, axis=0, weights=n.sum(axis=1))),
                quarterly=table(means.mean(axis=0)),
                wins=dict(zip(ARMS, (means < means[:, :1]).sum(axis=0).tolist(), strict=True)))


def qualifies(periods, name):
    return (periods['full']['n'] >= MIN_HISTORY[1]
            and periods['recent']['quarters'] >= MIN_HISTORY[0]
            and all(r['mape'][name] <= r['mape'][ref]-MIN_GAIN and
                    r['quarterly'][name] < r['quarterly'][ref]
                    for r in periods.values() for ref in ARMS[:2]))


def evaluate(data, names, times):
    result = {}
    benchmark = json.loads(MODEL.read_text(encoding='utf8'))['validation']
    for k in FIRST:
        rows = [data[k, t, False] for t in times]
        def audit(g=None):
            periods = dict(full=aggregate(rows, g), recent=aggregate(rows[-8:], g))
            return dict(**periods, passed=[m for m in ARMS[2:] if qualifies(periods, m)])
        city = audit()
        for window in ['full', 'recent']:
            for metric in ['mape', 'quarterly']:
                for src, dst in [('rolling', 'selected'), ('fixed', 'eligibleOnly')]:
                    if abs(city[window][metric][src]-benchmark[window][metric][dst]) > .000001:
                        raise ValueError('Published performance differs')
        districts = {name: audit(g) for g, name in enumerate(names)}
        eligible = {m: [g for g in names if m in districts[g]['passed']] for m in city['passed']}
        result[k] = dict(city=city, districts=districts, eligible=eligible,
                         supply=dict(without=rows[-1], withPlan=data[k, times[-1], True]),
                         origins=rows)
    return result


def save(result, output):
    output.mkdir(exist_ok=True, parents=True)
    with (output/'validation.json').open('w', encoding='utf8') as f:
        json.dump(result, f, ensure_ascii=False, allow_nan=False, indent=1)
    with (output/'districts.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['학습 시작', '지역', '검증 구간', '단지·분기 수', '분기 수', '모형',
                    'MAPE(%)', '분기 동일가중 MAPE(%)', '기존 자동 선택 대비 오차 차이(%p)',
                    '기존 자동 선택보다 우수한 분기 수', '서울·지역 조건 동시 통과'])
        for k, b in result.items():
            for g, audit in [('서울 전체', b['city']), *b['districts'].items()]:
                for label, period in [('전체', 'full'), ('최근 8개 분기', 'recent')]:
                    p = audit[period]
                    for m in ARMS:
                        active = m in audit['passed'] and m in b['city']['passed']
                        w.writerow([WINDOWS[k], g, label, p['n'], p['quarters'], NAMES[m],
                                    p['mape'][m], p['quarterly'][m],
                                    round(p['mape'][m]-p['mape']['rolling'], 8),
                                    p['wins'][m] if m != 'rolling' else '',
                                    ('통과' if active else '미통과') if m in ARMS[2:] else '기준'])
    with (output/'quarters.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['학습 시작', '입주공고 추가', '출발일', '학습 목표 종료일 상한(실제)', '학습 분기 수',
                    'LightGBM 학습 수', 'TabPFN 참조 수', '평가 단지 수', '실제 변동률 중앙값(%)',
                    *[NAMES[m]+' MAPE(%)' for m in ARMS], *[NAMES[m]+' 변동률 중앙값(%)' for m in ARMS]])
        for k, b in result.items():
            for r in [*b['origins'], b['supply']['withPlan']]:
                w.writerow([WINDOWS[k], '예' if r['plan'] else '아니요', r['t'], r['latest'],
                            r['quarters'], r['train'], r['context'], r['n'], r['median_growth'][0],
                            *r['mape'], *r['median_growth'][1:]])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, help='Directory with extracted JSON files from all shards')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    results = evaluate(*read_scores(args.folder))
    save(results, args.output)
    for k, b in results.items():
        print(k, b['city'], b['eligible'])
