"""Regression tests for the dated sources, walk-forward split and regime expert inputs."""
from copy import deepcopy
import contextlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'pipeline'))
import evaluate_regime as reg
from credit_regime import observed, probability
from training import before
from score_regime import classification, evaluate, read_scores


class RegimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with np.load(reg.PANEL, allow_pickle=False) as f:
            cls.data = dict(f)
        cls.credit = reg.load_credit()
        cls.meta = cls.data['meta']
        cls.dates = np.unique(cls.meta[cls.meta[:, 0] >= 20180101, 0])

    def test_release_history(self):
        for kind, n in (('mortgage', 76), ('loans', 72), ('events', 23)):
            rows = self.credit[kind]
            self.assertEqual(len(rows), n)
            self.assertEqual(sorted(set(r[0] for r in rows)), [r[0] for r in rows])
        self.assertEqual([r[3] for r in self.credit['mortgage'] if r[0] == 202108], [2.88])
        self.assertEqual([r[4] for r in self.credit['loans'] if r[0] == 202301], [-1.0])
        self.assertEqual([r[3] for r in self.credit['loans'] if r[0] == 201004], [746.0])

    def test_quarter_rollovers_and_strict_publication_dates(self):
        for t, rate, quarter in [(20180101, 201711, 201703), (20180401, 201802, 201704),
                                 (20240701, 202405, 202401), (20241001, 202408, 202402)]:
            _, stamp = observed(self.credit, t, .1)
            self.assertEqual((stamp['month'], stamp['quarter']), (rate, quarter))
            self.assertTrue(all(d < t for d in [stamp['rateDay'], stamp['loanDay'], *stamp['events']]))
            for key, when in [('mortgage', rate), ('loans', quarter)]:
                changed = deepcopy(self.credit)
                next(r for r in changed[key] if r[0] == when)[1] = t
                with self.assertRaises(ValueError):
                    observed(changed, t, .1)

    def test_policy_pulse_excludes_same_day_and_future(self):
        t = 20240701
        original, stamp = observed(self.credit, t, .1)
        self.assertEqual(stamp['events'], [20231227])
        changed = deepcopy(self.credit)
        changed['events'].extend([[t, 1], [20250101, -1]])
        self.assertEqual(observed(changed, t, .1)[0], original)
        changed['events'].append([20240630, -1])
        self.assertEqual(observed(changed, t, .1)[0][3], original[3]-1)

    def test_probability_prior_with_constant_inputs(self):
        x = np.ones((12, 3))
        self.assertAlmostEqual(probability(x, np.array([1]*8+[0]*4), x[0]), 2/3)
        with self.assertRaises(ValueError):
            probability(x, np.ones(12), x[0])

    def test_splits_preserve_all_queries_and_both_experts(self):
        n = 0
        for t in self.dates:
            z = reg.inputs(self.data, int(t), True, self.credit)
            self.assertEqual(z['train_x'].shape[1], 29)
            self.assertLessEqual(max(self.meta[z['train'], 1]), before(int(t), 30))
            self.assertEqual(len(np.unique(self.meta[z['train'], 0])), z['quarters'])
            self.assertTrue(0 < z['up'] < z['quarters'])
            self.assertEqual(set(self.meta[z['test'], 2]), set(range(25)))
            self.assertEqual(set(z['regime']), {0, 1})
            self.assertFalse(len(np.intersect1d(z['train'], z['test'])))
            n += len(z['test'])
        self.assertEqual(n, 28426)

    def test_non_mature_prices_never_decide_direction_or_forecasts(self):
        t = 20210401
        other = dict(self.data, y=self.data['y'].copy(), reference=self.data['reference'].copy())
        other['y'][self.meta[:, 1] > before(t, 30)] += 1.
        other['reference'][:] = .1
        def fake(x, y, w, ctx, q):
            return np.full(len(q), y.mean()), np.full(len(q), np.median(y))
        with patch.object(reg, 'predict', fake), contextlib.redirect_stdout(io.StringIO()):
            a, first = reg.fold(self.data, t, 'credit', self.credit)
            b, second = reg.fold(other, t, 'credit', self.credit)
        self.assertNotEqual(a['actual'], b['actual'])
        self.assertEqual(a['p'], b['p'])
        self.assertEqual(a['support'], b['support'])
        np.testing.assert_array_equal(first[:, 4:8], second[:, 4:8])
        np.testing.assert_array_equal(first[:, 9:], second[:, 9:])

    def test_control_never_needs_credit_data(self):
        a = reg.inputs(self.data, 20240701, False, {})
        b = reg.inputs(self.data, 20240701, True, self.credit)
        self.assertEqual(a['train_x'].shape[1], 24)
        np.testing.assert_array_equal(a['train'], b['train'])
        np.testing.assert_array_equal(a['regime'], b['regime'])
        np.testing.assert_array_equal(a['train_x'], b['train_x'][:, :24])
        self.assertNotEqual(a['probability'], b['probability'])

    def test_classifier_misses_are_visible(self):
        rows = [dict(p=p, actual=actual, quarters=20, upTrain=10)
                for p, actual in [(.8, 1), (.6, 0), (.2, 0)]]
        r = classification(rows)
        self.assertEqual((r['correctUp'], r['correctDown'], r['correct']), (1, 1, 2))
        self.assertAlmostEqual(r['brier'], (.04+.36+.04)/3)

    def test_archived_decision_matches_deployed_reference(self):
        result = evaluate(*read_scores(Path(__file__).with_name('scores')))
        candidate = result['credit']
        self.assertEqual(candidate['city']['full']['n'], 28426)
        self.assertEqual(candidate['city']['recent']['n'], 8737)
        self.assertFalse(candidate['city']['passed'])
        self.assertFalse(any(g['passed'] for g in candidate['districts'].values()))
        self.assertEqual(candidate['direction']['full']['correctDown'], 0)
        self.assertEqual(candidate['direction']['full']['correctUp'], 15)
        self.assertAlmostEqual(candidate['city']['full']['mape']['soft'], 24.08972250)
        self.assertEqual(result['control']['eligible'], {})
