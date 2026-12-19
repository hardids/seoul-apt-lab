import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from blend import district_prices
from district_selection import BASE, CODES, MONTHS, assess, load_plan
from forecast_log import KST, evaluate, snapshot, write_snapshot
from test_forecast_log import A,sample


class DistrictTest(unittest.TestCase):
    def test_frozen_study(self):
        plan=load_plan()
        self.assertEqual({g for g,s in plan.items() if s['shortlist']},{'강남구','도봉구','종로구'})
        self.assertEqual({s['active'] for s in plan.values()},{BASE})
        self.assertEqual(plan['도봉구']['best'],'JRW')
        self.assertEqual(plan['노원구']['best'],'')
        self.assertEqual(sum(s['bestNov'][2]<s['bestNov'][1] for s in plan.values()),6)

    def test_month_order_and_adoption(self):
        def month(v):
            row=[1]+[4.]*len(CODES)
            row[1+CODES.index('J')]=v
            return row
        table={str(m):month(3.) for m in (*MONTHS,202611)}
        self.assertEqual(assess(table)['active'],'J')
        table['202611']=month(5.)
        result=assess(table)
        self.assertEqual(result['active'],BASE)
        self.assertEqual(result['candidate'],'J')
        table['202611']=month(1.)
        table['202610']=month(4.)
        table['202609']=month(4.)
        self.assertFalse(assess(table)['shortlist'])
        self.assertEqual(assess(table)['active'],BASE)

    def test_district_prices_and_reuse(self):
        plan={'A':dict(active='JRW',best='JRW'),'B':dict(active=BASE,best='')}
        fake=(np.zeros((4,112)),None,None,np.arange(1),np.arange(1,4))
        def answer(x,*rest,weights=None):
            return np.arange(3)+x.shape[1]
        with patch('blend.predict',side_effect=answer) as mocked:
            active,base,trial=district_prices(fake,np.ones((4,11)),['B','A','A'],plan,False)
            np.testing.assert_array_equal(active,[119,121,122])
            np.testing.assert_array_equal(base,[119,120,121])
            np.testing.assert_array_equal(trial,[112,121,122])
            self.assertEqual(mocked.call_count,3)

    def test_paired_archive_prior_to_contract(self):
        bundle=sample()
        bundle['meta'].update(tabPFN={'weight':20},market={'plan':{A[0]:dict(active=BASE,best='J')}})
        unit=bundle['est']['0'][0]
        unit.extend([100000,100000,100000,99000])
        today=datetime(2026,12,19,13,tzinfo=KST)
        with TemporaryDirectory() as t:
            write_snapshot(snapshot(bundle,today,1),Path(t))
            sales=[[0,day,84.95,6,100000,d] for day,d in ((20261219,0),(20261220,0),(20261220,1))]
            audit=evaluate([A],sales,Path(t))
            self.assertEqual(audit['districtTests'],{A[0]:{'J':[1,0.,1.]}})
            self.assertEqual(audit['summary']['n'],2)
        unit[8]+=1
        with self.assertRaises(ValueError):
            snapshot(bundle,today,1)
