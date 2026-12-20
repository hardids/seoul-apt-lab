"""Verify archived out-of-time regime predictions and produce paired district tables."""
import argparse
import csv
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'pipeline'))
from evaluate_regime import ARMS, PANEL, inputs, load_credit, signature
from regional_outlook import MODEL
from score_direct import qualifies

FAMILIES = {'credit':'대출 지표 포함', 'control':'대출 지표 제외'}
LABELS = dict(zip(ARMS, ('기존 자동 선택', '현재 구별 고정', '국면별 LightGBM', '국면별 TabPFN',
                         '확률 가중 평균', '단일 국면 선택', '기존 75%와 가중 평균 25%'), strict=True))


def read_scores(folder):
    source = signature()
    with np.load(PANEL, allow_pickle=False) as handle:
        d = dict(handle)
    credit = load_credit()
    meta, ref, y = d['meta'], d['reference'], d['y']
    times = sorted(set(meta[meta[:, 0] >= 20180101, 0].tolist()))
    expected = {(k, t) for k in FAMILIES for t in times}
    records = {}
    for family in FAMILIES:
        for file in sorted(folder.rglob(family+'-*.json')):
            doc = json.loads(file.read_text(encoding='utf8'))
            if doc['panel'] != source:
                raise ValueError('Different credit or transaction panel')
            for row in doc['results']:
                t = row['t']
                key = (row['window'], t)
                if (key in records or key not in expected or family != key[0]
                        or tuple(row['metrics']) != ARMS):
                    raise ValueError(f'Unexpected or duplicated fold {key}')
                gate = inputs(d, t, family == 'credit', credit)
                train, test = gate['train'], gate['test']
                if (row['n'] != len(test) or row['train'] != len(train)
                        or row['quarters'] != gate['quarters'] or row['upTrain'] != gate['up']
                        or row['latest'] != max(meta[train, 1]) or row['vintage'] != gate['vintage']
                        or row['actual'] != int(np.median(y[test]) > 0)
                        or not 0 < row['p'] < 1 or abs(row['p']-gate['probability']) > 1e-7):
                    raise ValueError(f'Fold history, actual direction or probability mismatch at {t}')
                np.testing.assert_allclose(gate['gate'], row['gate'], rtol=0, atol=1e-7)
                np.testing.assert_array_equal([[int(sum(gate['regime'] == state)), 1000]
                                               for state in (0, 1)], row['support'])
                scores = np.array(row['scores'])
                if scores.shape != (25, len(ARMS)+1) or not np.isfinite(scores).all() or scores.min() < 0:
                    raise ValueError('Invalid district scores')
                gu = meta[test, 2]
                reference = 100*np.abs(np.expm1(ref[test]-y[test, None]))
                baseline = np.stack([reference[gu == g].mean(axis=0) for g in range(25)])
                np.testing.assert_array_equal(scores[:, 0], np.bincount(gu))
                np.testing.assert_allclose(scores[:, 1:3], baseline, rtol=0, atol=1e-8)
                np.testing.assert_allclose(np.average(scores[:, 1:], weights=scores[:, 0], axis=0),
                                           row['mape'], rtol=0, atol=1e-8)
                growth = 100*np.expm1(np.median(np.column_stack((y[test], ref[test])), axis=0))
                np.testing.assert_allclose(row['median_growth'][:3], growth, rtol=0, atol=1e-6)
                records[key] = row
    if set(records) != expected:
        raise ValueError(f'Missing {expected-set(records)}')
    return records, d['names'].tolist(), times


def classification(rows):
    actual = np.array([r['actual'] for r in rows])
    p = np.array([r['p'] for r in rows])
    return dict(n=len(rows), correct=int(np.sum((p >= .5) == actual)),
                up=int(sum(actual)), down=int(sum(1-actual)),
                correctUp=int(np.sum((p >= .5) & (actual == 1))),
                correctDown=int(np.sum((p < .5) & (actual == 0))),
                brier=round(float(np.mean((p-actual)**2)), 8),
                priorBrier=round(float(np.mean([(r['upTrain']/r['quarters']-r['actual'])**2
                                                for r in rows])), 8))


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



def evaluate(records, names, times):
    published = json.loads(MODEL.read_text(encoding='utf8'))['validation']
    result = {}
    for family in FAMILIES:
        rows = [records[family, t] for t in times]

        def audit(g=None):
            windows = dict(full=aggregate(rows, g), recent=aggregate(rows[-8:], g))
            return dict(**windows, passed=[m for m in ARMS[2:] if qualifies(windows, m)])

        city = audit()
        for k in ('full', 'recent'):
            for metric in ('mape', 'quarterly'):
                for src, dst in [('rolling', 'selected'), ('fixed', 'eligibleOnly')]:
                    if abs(city[k][metric][src]-published[k][metric][dst]) > .000001:
                        raise ValueError('Published performance differs')
        districts = {name: audit(g) for g, name in enumerate(names)}
        eligible = {m:[g for g in names if m in districts[g]['passed']]
                    for m in city['passed']} if family == 'credit' else {}
        result[family] = dict(city=city, districts=districts, eligible=eligible, origins=rows,
                              direction=dict(full=classification(rows), recent=classification(rows[-8:])),
                              up=aggregate([r for r in rows if r['actual']]),
                              down=aggregate([r for r in rows if not r['actual']]))
    return result


def save(result, output):
    output.mkdir(exist_ok=True, parents=True)
    (output/'validation.json').write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=1),
                                          encoding='utf8')
    with (output/'districts.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['실험','지역','기간','단지·분기','분기 수','모형','오차율(%)','분기 동일가중 오차율(%)',
                    '기존 대비 오차 차이(%p)','기존보다 우수한 분기 수','서울 및 지역 동시 통과'])
        for k, b in result.items():
            for g, a in [('서울 전체', b['city']), *b['districts'].items()]:
                for period, label in [('full','전체'), ('recent','최근 8개 출발 분기')]:
                    r = a[period]
                    for m in ARMS:
                        passed = m in a['passed'] and m in b['city']['passed']
                        w.writerow([FAMILIES[k], g, label, r['n'], r['quarters'], LABELS[m],
                                    r['mape'][m], r['quarterly'][m], round(r['mape'][m]-r['mape']['rolling'], 8),
                                    r['wins'][m] if m != 'rolling' else '',
                                    '비교용' if k == 'control' or m in ARMS[:2] else ('통과' if passed else '미통과')])
    with (output/'quarters.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['실험','출발일','학습 결과 최종일','학습 분기','상승 학습 분기','하락 학습 단지·분기',
                    '상승 학습 단지·분기','평가 단지 수','주담대 금리 발표일','가계신용 발표일',
                    '주담대 연금리(%)','주담대 금리 전년차(%p)','가계대출 전년비(%)','12개월 규제 순강화 건수',
                    '예측 상승 확률(%)','실제 국면','국면 적중','실제 변동률 중앙값(%)',
                    *[LABELS[m]+' 오차율(%)' for m in ARMS],
                    *[LABELS[m]+' 변동률 중앙값(%)' for m in ARMS],
                    '하락 모형 변동률 중앙값(%)','상승 모형 변동률 중앙값(%)'])
        for k, b in result.items():
            for r in b['origins']:
                w.writerow([FAMILIES[k],r['t'],r['latest'],r['quarters'],r['upTrain'],
                            r['support'][0][0],r['support'][1][0],r['n'],r['vintage'].get('rateDay',''),
                            r['vintage'].get('loanDay',''),*(r['gate'][4:8] if k == 'credit' else ['']*4),
                            round(r['p']*100, 5), '상승' if r['actual'] else '하락',
                            '적중' if (r['p'] >= .5) == r['actual'] else '오판', r['median_growth'][0],
                            *r['mape'], *r['median_growth'][1:]])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    results = evaluate(*read_scores(args.folder))
    save(results, args.output)
    for family, b in results.items():
        print(family, b['direction'], b['city'], b['eligible'])
