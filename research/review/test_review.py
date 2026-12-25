"""Causality, aggregation, and downstream sign checks for the review."""
from copy import deepcopy
import json
import unittest

import numpy as np

import audit


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads(audit.DATA.read_text(encoding='utf8'))['rows']

    def test_calendar(self):
        self.assertEqual(len(self.rows),62)
        self.assertEqual([self.rows[0]['t'],self.rows[-1]['t']],[20090401,20240701])
        paths = audit.path(self.rows)
        self.assertEqual(len(paths),27)
        for t,forecasts in paths.items():
            for name in ('six','year','direct','stack'):
                self.assertLessEqual(forecasts[name]['last'],audit.before(t,30))
                self.assertGreaterEqual(forecasts[name]['n'],8)
            self.assertGreater(forecasts['six']['n'],forecasts['year']['n'])
            self.assertGreater(forecasts['year']['n'],forecasts['direct']['n'])

    def test_no_immature_labels_or_future_inputs(self):
        expected = audit.path(self.rows)
        for t in (20180101,20201001,20220401,20240701):
            subset = deepcopy([r for r in self.rows if r['t']<=t])
            for r in subset:
                for target in r['targets'].values():
                    if target['end']>audit.before(t,30):
                        target['y'] = np.nan
            self.assertEqual(audit.path(subset)[t],expected[t])

    def test_intermediate_predictions_are_out_of_time(self):
        for i in range(16,len(self.rows),5):
            t = self.rows[i]['t']
            for h in ['6','12']:
                clean = audit.predict(self.rows,self.rows[i],h)
                corrupt = deepcopy(self.rows)
                for r in corrupt:
                    if r['targets'][h]['end']>audit.before(t,30):
                        r['targets'][h]['y'] = 99.
                self.assertEqual(clean,audit.predict(corrupt,corrupt[i],h))

    def test_overlap_resampling(self):
        rows = [dict(n=i+1,errors=[1.]+[2.]*(len(audit.ARMS)-1)) for i in range(27)]
        v = audit.stability(rows)['stack']
        self.assertEqual(v['range95'],[1.,1.])
        self.assertEqual((v['better'],v['total']),(0,20))

    def test_decomposition(self):
        meta = np.array([[1,0,1],[1,0,1],[1,0,2],[2,0,2]])
        for gap,part in [([2,2,2,-2],'city'),([1,1,-2,0],'district'),([1,-1,0,0],'residual')]:
            v = audit.split_squared_error(np.array(gap,dtype=float),np.zeros(4),meta)
            self.assertAlmostEqual(v[part],1.)

    def test_zero_does_not_count_as_down(self):
        x = audit.directional([0,1,0], [False,True,True], [-1,1,1])
        self.assertEqual((x['down'],x['rebound'],x['all']),(0,1,1))

    def test_avoid_double_counting(self):
        v = dict(x=[.1,0,0,0,0,-.25],stress=dict(pressure=.1,absorbed=[.05,0]))
        a,b = audit.pressure_guards(np.array([.05,.10]),np.arange(2),v)
        np.testing.assert_allclose(a,[.05,.05])
        np.testing.assert_allclose(b,[0,0])
        v['x'][0] = -.1
        _,b = audit.pressure_guards(np.array([.05,.10]),np.arange(2),v)
        np.testing.assert_allclose(b,[.05,.10])


if __name__=='__main__':
    unittest.main()
