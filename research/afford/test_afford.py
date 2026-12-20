"""Test the publication calendar, time splits and baseline protections offline."""
import copy
import json
import math
import unittest

import numpy as np

import fit
import inputs
import study


class AffordabilityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(fit.PATH.read_text(encoding='utf8'))
        cls.series = fit.extended(cls.doc)
        with np.load(fit.PANEL,allow_pickle=False) as z:
            cls.data = dict(z)

    def test_dates(self):
        self.assertEqual(len(self.series),146)
        self.assertEqual(tuple(self.series)[0],19880401)
        r = self.doc['rows'][-1]
        self.assertEqual((r['t'],r['month'],r['quarter'],r['wages'],r['mortgage']),
                         (20240701,202404,202312,202309,202402))
        study.validate_dates(self.doc,self.doc)
        shifted = copy.deepcopy(self.doc)
        shifted['rows'][92]['quarter'] += 3
        with self.assertRaises(ValueError):
            study.validate_dates(shifted,self.doc)

    def test_missing_is_only_allowed_early(self):
        for j,first in enumerate(inputs.FIRST):
            self.assertEqual(min(k for k,v in self.series.items() if v[j] is not None),first)
        bad = copy.deepcopy(self.doc)
        bad['rows'][-1]['x'][3] = None
        with self.assertRaises(ValueError):
            fit.extended(bad)

    def test_pir_sensitivity(self):
        alt = fit.extended(self.doc,True)
        self.assertEqual([t for t in alt if alt[t]!=self.series[t]],[20180401])
        self.assertAlmostEqual(math.exp(alt[20180401][0]),47000/5395,places=6)
        self.assertEqual(alt[20180401][1:],self.series[20180401][1:])

    def test_trailing_trend(self):
        # Exactly constant log trend, followed by a one-month 12% spike.
        prices = {inputs.offset(202404,k):100*math.exp(k*.01) for k in range(-120,1)}
        prices[202405] = -1
        prices[202404] *= 1.12
        self.assertAlmostEqual(inputs.overheating(prices,202404),math.log(1.12),places=10)
        with self.assertRaises(ValueError):
            inputs.overheating({inputs.offset(198601,j):100 for j in range(60)},199012)

    def test_feature_math(self):
        d = {k:{202312:110,202212:100} for k in ['income','median','pir','khai']}
        d.update(sale={inputs.offset(202404,k):110. for k in range(-120,1)},
                 rent={202404:120,202104:100},short={202404:3.5},
                 mortgage={202402:4.5},cpi={202404:3,202402:2.5},
                 wages={202309:12,202209:10})
        x = inputs.features(d,20240701)['x']
        np.testing.assert_allclose(x,[math.log(110),math.log(110),-math.log(1.2),.5,2,
                                      math.log(1.1),math.log(1.1),math.log(1.2),0],atol=1e-8)

    def test_immature_labels_are_not_seen(self):
        t = 20201001
        data = self.data
        original,x,q = fit.design(data,t,self.series)
        altered = dict(data,y=data['y'].copy())
        mask = data['meta'][:,1]>study.before(t,30)
        altered['y'][mask] = np.nan
        after,a,b = fit.design(altered,t,{k:v for k,v in self.series.items() if k<=t})
        for key in ('train','test','regime'):
            np.testing.assert_array_equal(original[key],after[key])
        self.assertFalse(mask[original['train']].any())
        np.testing.assert_array_equal(x,a)
        np.testing.assert_array_equal(q,b)
        self.assertEqual(x.shape[1],38)
        np.testing.assert_allclose(q[0,-9:],self.series[t],rtol=1e-6)

    def test_earliest_affected_training_sample(self):
        meta = self.data['meta']
        changed = meta[meta[:,0]==20180401,1]
        self.assertTrue(np.all(changed==20200630))
        self.assertTrue(study.before(20200701,30)<min(changed)<=study.before(20201001,30))

    def test_score_diagnostic(self):
        rng = np.random.default_rng(71)
        x = rng.normal(size=(100,20))
        y = (x[:,12]<0).astype(int)
        q = x[-1].copy()
        q[12] = 1.5
        score, changes = study.constrained_score(x,y,q,True)
        self.assertLess(score,changes['khai'])
        q[12] = x[:,12].mean()
        self.assertAlmostEqual(study.constrained_score(x,y,q),changes['khai'])
        q[-9:] = x[:,-9:].mean(axis=0)
        self.assertAlmostEqual(study.constrained_score(x,y,q),changes['all'])

    def test_classifier_withholds_future_information(self):
        rows = []
        data = self.data
        t = 20190101
        for k,x in self.series.items():
            end = data['meta'][data['meta'][:,0]==k,1]
            month = inputs.offset(k//100,-3)
            rows.append(dict(t=k,end=int(end[0]) if len(end) else inputs.offset(k//100,26)*100+28,
                             monthly=month,quarterly=inputs.offset(k//100,-9),indexReturn=(-1)**len(rows),
                             x=[math.cos(len(rows)+j) for j in range(11)]))
        panel = dict(columns=study.history.COLUMNS,rows=rows)
        before = study.gates(panel,data,t,(self.series,self.series))
        altered = dict(data,y=data['y'].copy())
        altered['y'][data['meta'][:,1]>study.before(t,30)] = np.nan
        truncated = {k:x for k,x in self.series.items() if k<=t}
        self.assertEqual(before,study.gates(panel,altered,t,(truncated,truncated)))

    def test_sign_restrictions(self):
        rng = np.random.default_rng(22)
        x = rng.normal(size=(100,20))
        y = (x[:,11:].sum(axis=1)>0).astype(int)
        neutral = x.mean(axis=0)
        base = study.constrained_score(x,y,neutral)
        for j,sign in enumerate(study.SIGNS,11):
            query = neutral.copy()
            query[j] += 1
            self.assertGreaterEqual(sign*(study.constrained_score(x,y,query)-base),-1e-8)

    def test_qualification_requires_both_benchmarks_and_both_windows(self):
        entry = dict(n=200,quarters=8,mape=dict(rolling=21,fixed=20,soft=19.85),
                     quarterly=dict(rolling=22,fixed=21,soft=20))
        periods = dict(full=entry,recent=copy.deepcopy(entry))
        self.assertTrue(study.qualifies(periods,'soft'))
        periods['recent']['mape']['soft'] = 19.95
        self.assertFalse(study.qualifies(periods,'soft'))
        periods['recent']['mape']['soft'] = 19.85
        periods['full']['quarterly']['soft'] = 21
        self.assertFalse(study.qualifies(periods,'soft'))


if __name__=='__main__':
    unittest.main()
