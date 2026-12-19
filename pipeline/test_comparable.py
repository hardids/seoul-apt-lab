import unittest
from unittest.mock import patch

import numpy as np

from comparable import design,forecast

APTS=[['A','West','I','1',2002],['B','East','II','2',2020]]
SALES=[[0,20240107,84.92,7,89000,0],[1,20240121,59.98,8,98000,0],
       [0,20240209,84.92,2,91000,0],[0,20240228,84.92,10,101000,0],
       [0,20240301,84.92,9,95000,0],[0,20240315,84.92,5,103000,0]]


class TestComparables(unittest.TestCase):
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
