import unittest
from unittest.mock import patch

import numpy as np

from comparable import design,forecast,inputs,training_weights
from training import before,HISTORY_DAYS,HOLDOUT_OFFSET

APTS=[['A','West','I','1',2002],['B','East','II','2',2020]]
SALES=[[0,20240107,84.92,7,89000,0],[1,20240121,59.98,8,98000,0],
       [0,20240209,84.92,2,91000,0],[0,20240228,84.92,10,101000,0],
       [0,20240301,84.92,9,95000,0],[0,20240315,84.92,5,103000,0]]


class TestComparables(unittest.TestCase):
    def test_expanded_window_and_label_cutoffs(self):
        cutoff=20260315
        def sale(age):
            return [0,before(cutoff,age),84.92,7,89000,0]
        sales=[sale(i) for i in (1126,1125,820,731,730,366,365,90,0,-1)]
        sales+=[sale(1)]*10000+[sale(10)[:5]+[1],sale(20)[:3]+[-1,90000,0]]
        dates=[]
        with patch('comparable.design',wraps=design) as called:
            data=inputs(APTS,sales,[(0,84.92,1)],cutoff,training_dates=dates)
        history=called.call_args.args[1]
        self.assertEqual(history[0],sale(1125))
        self.assertEqual(len(history),10007)
        self.assertEqual(dates,[sale(i)[1] for i in (730,366,365,90)]+[sale(1)[1]]*10000)
        np.testing.assert_allclose(training_weights(dates,cutoff)[:4],[.4,.4,1,1])
        self.assertTrue(max(data[3])<min(data[4]))
        baseline=[]
        inputs(APTS,sales,[(0,84.92,1)],cutoff,fit_days=365,training_dates=baseline)
        self.assertEqual(baseline,dates[2:])
        self.assertEqual(before(before(20260301,HOLDOUT_OFFSET),1125),before(20260301,HISTORY_DAYS-1))

    def test_month_cutoff_and_band_only(self):
        # A historical sample should have the same features as a live request
        # issued before the first sale of its month, even if its exact floor differs.
        x,anchor,_,_=design(APTS,SALES)
        q=[[0,20240301,84.92,6,0,0],[0,20240301,84.92,7,999999,0]]
        live,reference,_,_=design(APTS,SALES[:4],q,20240301)
        for i in (4,5):
            np.testing.assert_allclose(x[i],live[4],equal_nan=True)
            np.testing.assert_allclose(live[i],live[4],equal_nan=True)
            self.assertAlmostEqual(anchor[i],reference[4])
        self.assertEqual(x[5,15],3)

    def test_no_current_or_future_prices(self):
        x,anchor,y,_=design(APTS,SALES)
        changed=[r.copy() for r in SALES]
        changed[4][4]=250000
        alt,reference,labels,_=design(APTS,changed)
        np.testing.assert_allclose(x,alt,equal_nan=True)
        np.testing.assert_allclose(anchor,reference)
        self.assertNotEqual(y[4],labels[4])
        with self.assertRaises(ValueError):
            design(APTS,SALES,[SALES[-1]],20240301)
        with self.assertRaises(ValueError):
            design(APTS,list(reversed(SALES)))

    def test_serving_filters(self):
        bad=[[0,20240102,84.92,3,50000,1],[0,20240104,84.92,-1,50000,0],
             [0,20200101,84.92,3,20000,0]]
        with patch('comparable.design',wraps=design) as called:
            with self.assertRaisesRegex(ValueError,'Insufficient prior sales'):
                forecast(APTS,SALES+bad,[(0,84.92,1)],20240301)
        self.assertEqual(called.call_args.args[1],SALES[:4])

    def test_expired_comparables(self):
        _,_,_,known=design(APTS,SALES[:1],[[0,20250107,84.92,7,0,0]],20250107)
        self.assertFalse(known[-1])
