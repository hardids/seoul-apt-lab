"""Offline checks for as-of dates, outcomes, automatic weights and release decisions."""
import copy
import json
import unittest

import numpy as np

import compare as c
import near
import turns
from turns import fit


class TurningTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.price,cls.signals = turns.indicators()
        cls.doc = turns.sources()
        cls.credit = fit.load_credit()
        with np.load(fit.PANEL,allow_pickle=False) as f:
            cls.data = dict(f)

    def test_change_horizons_and_release(self):
        signal = self.signals[20240701]
        np.testing.assert_allclose(signal[:4],[
            self.price[20240701][i]-self.price[t][i]
            for i in (0,1) for t in (20240401,20230701)],atol=1e-7)
        np.testing.assert_allclose(signal[4:],[0,0,.57,5.7,3.4,1.5])
        self.assertAlmostEqual(self.signals[20200701][4],1.25)
        self.assertEqual(self.signals[20200701][5],0)

    def test_later_policy_is_hidden(self):
        doc = copy.deepcopy(self.doc)
        doc['policy'] = [r for r in doc['policy'] if r[0]<20240701]+[[20240701,20]]
        self.assertEqual(turns.pulse(20240701,self.price,doc,self.credit),self.signals[20240701])

    def test_missing_or_late_release_is_rejected(self):
        for key,date in [('m2',202404),('loans',202401),('mortgage',202405)]:
            doc,credit = copy.deepcopy((self.doc,self.credit))
            release, = [r for r in (doc if key=='m2' else credit)[key] if r[0]==date]
            release[1] = 20240701
            with self.assertRaises(ValueError):
                turns.pulse(20240701,self.price,doc,credit)

    def test_available_columns_and_splits(self):
        new = turns.combined()
        self.assertTrue(all(v is None for v in self.signals[19880401]))
        self.assertTrue(np.isfinite([r for k,r in new.items() if k>=20180101]).all())
        for t in (20180101,20240701):
            gate,x,q = fit.design(self.data,t,new)
            self.assertEqual((x.shape[1],q.shape[1]),(48,48))
            self.assertLessEqual(max(self.data['meta'][gate['train'],1]),c.before(t,30))
            np.testing.assert_allclose(q[0,-10:],self.signals[t],rtol=1e-6)

    def test_training_only_standardization(self):
        x = np.array([[1.,2.],[5.,np.nan],[3.,4.]])
        z = c.standardize(x,np.array([6.,30.]))
        self.assertEqual(z[1,1],0.)
        self.assertEqual(z[-1,1],3.)
        np.testing.assert_allclose(z[:-1],c.standardize(x,np.array([15.,-42.]))[:-1])

    def test_matured_and_forecast_state_only(self):
        trials = [dict(t=20180101,end=20200331,phase='rebound',loss=4*(1-c.GRID)),
                  dict(t=20180401,end=20200630,phase='expansion',loss=c.GRID*4)]
        a = c.choose(trials,20200701,'rebound',.7)
        b = c.choose(trials[:1],20200701,'rebound',.7)
        self.assertEqual(a,b)
        self.assertEqual((a['matched'],a['mature'],a['lastEnd']),(1,1,20200331))
        self.assertGreater(a['weight'],c.choose([],20200701,'rebound',.7)['weight'])
        self.assertEqual(c.choose(trials,20201001,'downturn',.3)['matched'],0)

    def test_state_changes_weight(self):
        rows = [dict(t=20180101,end=20200331,phase='expansion',loss=c.GRID*8),
                dict(t=20180401,end=20200630,phase='expansion',loss=c.GRID*8),
                dict(t=20180701,end=20200930,phase='expansion',loss=c.GRID*8),
                dict(t=20181001,end=20201231,phase='downturn',loss=8*(1-c.GRID)),
                dict(t=20190101,end=20210331,phase='downturn',loss=8*(1-c.GRID)),
                dict(t=20190401,end=20210630,phase='downturn',loss=8*(1-c.GRID))]
        self.assertEqual(c.choose(rows,20220101,'expansion',.7)['weight'],0)
        self.assertEqual(c.choose(rows,20220101,'downturn',.3)['weight'],1)

    def test_classification(self):
        rows = [dict(slope=x,actual=y,scores={'free':p}) for x,y,p in
                [(-.1,1,.5),(-.1,0,.6),(.1,0,.3),(.1,1,.7)]]
        r = c.hits(rows,'free')
        self.assertEqual((r['correctDown'],r['correctRebound'],r['falseRebound'],r['correct']),
                         (1,1,1,3))
        self.assertEqual(c.phase(True,False),'decline')
        self.assertEqual(c.phase(False,False),'downturn')

    def test_both_improvements_required(self):
        prior = dict(correctDown=5,correctRebound=0)
        for down,up,total,ok in [(6,1,18,True),(5,1,18,False),(6,0,21,False),(7,2,17,False)]:
            score = dict(correctDown=down,correctRebound=up,correct=total)
            self.assertEqual(c.qualified(score,prior),ok)

    def test_six_month_vintage(self):
        rng = np.random.default_rng(42)
        rows = [dict(t=turns.offset(200801,3*i)*100+1,end=turns.offset(200801,3*i+5),
                     growth=1 if i%2==0 else -1,x=rng.normal(size=21).tolist()) for i in range(48)]
        t = 20180101
        baseline = near.estimate(rows,t)
        for r in rows:
            if r['end']>201710:
                r['growth'] = np.nan
            if r['t']>t:
                r['x'] = [np.inf]*21
        self.assertEqual(near.estimate(rows,t),baseline)
        self.assertLessEqual(baseline['last'],201710)


if __name__=='__main__':
    unittest.main()
