"""Check walk-forward boundaries, public baseline parity and the direct-model gate."""
import contextlib
from copy import deepcopy
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'pipeline'))

import evaluate_direct as direct
import score_direct as score
from training import before


class DirectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with np.load(direct.PANEL, allow_pickle=False) as handle:
            cls.data = dict(handle)
        cls.meta = cls.data['meta']
        cls.dates = np.unique(cls.meta[cls.meta[:, 0] >= 20180101, 0])

    def test_all_evaluation_origins_are_identical_and_lagged(self):
        self.assertEqual(len(self.dates), 27)
        for k in direct.FIRST:
            count = 0
            for t in self.dates:
                train, test = direct.split(self.meta, t, k)
                self.assertLessEqual(max(self.meta[train, 1]), before(int(t), 30))
                self.assertFalse(np.intersect1d(train, test).size)
                self.assertTrue(np.all(self.meta[test, 0] == t))
                count += len(test)
            self.assertEqual(count, 28426)

    def test_panel_excludes_references_and_early_missing_values(self):
        self.assertEqual(self.data['x'].shape, (85757, 24))
        self.assertTrue(np.isfinite(self.data['x'][self.meta[:, 0] >= 20150401]).all())
        self.assertTrue(np.isnan(self.data['x'][self.meta[:, 0] < 20150401, 12:]).all())
        self.assertTrue(np.isnan(self.data['plan'][self.meta[:, 0] < 20220101]).all())
        self.assertTrue(np.isnan(self.data['reference'][self.meta[:, 0] < 20180101]).all())
        self.assertEqual([t for t in self.dates if np.isfinite(self.data['plan'][
            direct.split(self.meta, t, 'long')[0]]).any()], [20240701])

    def test_sample_is_reproducible_and_uses_only_mature_rows(self):
        for k in direct.FIRST:
            train, _ = direct.split(self.meta, 20240701, k)
            w, sample = direct.balance(self.meta, train)
            self.assertTrue(np.isin(sample, train).all())
            self.assertEqual(len(np.unique(sample)), direct.MAX_CONTEXT)
            np.testing.assert_array_equal(sample, direct.balance(self.meta, train)[1])
            by_time = self.meta[train, 0]
            mass = [w[by_time == t].sum() for t in np.unique(by_time)]
            np.testing.assert_allclose(mass, [len(train)/len(mass)]*len(mass))
            self.assertLessEqual(np.ptp(np.unique(self.meta[sample, 0], return_counts=True)[1]), 1)

    def test_future_outcomes_and_comparators_cannot_change_direct_inputs(self):
        t = 20240701
        captures = []
        def capture(x, y, weights, context, query):
            captures.append((x, y, weights, context, query))
            return np.zeros(len(query)), np.zeros(len(query))
        other = dict(self.data, y=self.data['y'].copy(), reference=self.data['reference'].copy())
        other['y'][self.meta[:, 1] > before(t, 30)] += .5
        other['reference'][:] = .2
        with patch.object(direct, 'predict', capture), contextlib.redirect_stdout(io.StringIO()):
            original, _ = direct.fold(self.data, t, 'regional')
            changed, _ = direct.fold(other, t, 'regional')
        self.assertNotEqual(original['mape'], changed['mape'])
        for x, y in zip(*captures):
            np.testing.assert_array_equal(x, y)

    def test_gate_requires_both_references_windows_and_aggregation_methods(self):
        def period():
            return dict(n=200, quarters=8, mape=dict(rolling=15., fixed=14., light=13.8),
                        quarterly=dict(rolling=12., fixed=12., light=11.9))
        periods = dict(full=period(), recent=period())
        self.assertTrue(score.qualifies(periods, 'light'))
        for k in periods:
            for metric in ('mape', 'quarterly'):
                for ref in ('rolling', 'fixed'):
                    worse = deepcopy(periods)
                    worse[k][metric][ref] = worse[k][metric]['light']
                    self.assertFalse(score.qualifies(worse, 'light'))
        periods['recent']['mape']['light'] = 13.95
        self.assertFalse(score.qualifies(periods, 'light'))

    def test_published_incumbent(self):
        for start, n, expected in [(20180101, 28426, [20.02659, 19.045616]),
                                    (20221001, 8737, [12.817928, 11.76654])]:
            ix = self.meta[:, 0] >= start
            self.assertEqual(ix.sum(), n)
            losses = 100*np.abs(np.expm1(self.data['reference'][ix]-self.data['y'][ix, None]))
            np.testing.assert_allclose(losses.mean(axis=0), expected, atol=.000001, rtol=0)

    def test_released_scores_do_not_pass_city_or_gu_gates(self):
        root = Path(__file__).with_name('scores')
        results = score.evaluate(*score.read_scores(root))
        for b in results.values():
            self.assertFalse(b['city']['passed'])
            self.assertEqual(len(b['districts']), 25)
            self.assertFalse(any(r['passed'] for r in b['districts'].values()))
        self.assertAlmostEqual(results['regional']['city']['full']['mape']['light'], 22.01429253)
        self.assertAlmostEqual(results['long']['city']['recent']['mape']['tab'], 16.3316168)
