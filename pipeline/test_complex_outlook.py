import datetime as dt
import math
import unittest

from complex_outlook import (MONTHS, LIMIT, build_complex, cell, contribution,
                             design, identity, trends, vector)
from forecast_log import KST, snapshot
from train_complex import fit
from training import before


ASOF = 20261220
LAST = before(ASOF,30)


def sample():
    apts = [['중구','입정동','단지'+str(i),str(i),2000+i*8] for i in range(3)]
    periods = {str(m):dict(target=20271220,districts={'중구':dict(factor=1010000)}) for m in MONTHS}
    meta = dict(last=ASOF,latest=LAST,first=before(ASOF,364),historyFirst=before(ASOF,1184),
                estimates=3,run='32',counts={'중구':3},updated='2026-12-20T10:00:00+09:00',
                outlook=dict(scale=1000000,asof=ASOF,published=LAST,periods=periods))
    live = [[i,LAST%1000000,45.984,7,110000+i*5000,None,0] for i in range(3)]
    older = [[*apts[i],before(LAST,400),45.984,6,100000,0] for i in (1,0)]
    data = dict(meta=meta,apts=apts,live=live,est={str(i):[[45.984,1,1,90000,261120,110000]] for i in range(3)},
                subway={'nearest':[['001',180],['002',650],None]},
                households={'0':[600],'1':[1500],'2':[3000,'','','통합']})
    return data,older


class TestComplexOutlook(unittest.TestCase):
    def test_match_precision_floor_band_and_reporting_delay(self):
        self.assertEqual(cell(45.9844,6),cell(45.984,9))
        self.assertNotEqual(cell(45.985,6),cell(45.9844,6))
        self.assertNotEqual(cell(45.9844,3),cell(45.9844,4))
        rows = [(0,LAST,45.9844,4,11000),(0,before(LAST,400),45.984,9,10000),
                (0,before(LAST,390),45.984,3,1000),(0,before(LAST,400),45.985,9,90000)]
        self.assertAlmostEqual(trends(rows,ASOF)[0][0],math.log(1.1))
        for day in (before(ASOF,29),ASOF,before(ASOF,-120)):
            self.assertEqual(trends(rows+[(0,day,45.984,4,80000)],ASOF),trends(rows,ASOF))

    def test_two_year_fallback_and_sparse_data(self):
        rows = [(0,LAST,59,16,12100),(0,before(LAST,900),59,19,10000)]
        result = trends(rows,ASOF)[0]
        self.assertEqual(result[1:3],(1,2))
        self.assertAlmostEqual(math.exp(result[0]),1.1)
        self.assertEqual(trends(rows[:1],ASOF)[0][:3],(None,0,0))
        facts = ('중구',100,500,2015)
        signal = lambda n: vector(facts,ASOF,(.2,n,1,n,8.),{1:0})[4]
        self.assertLess(signal(1),signal(10))
        self.assertLess(signal(10),.2)

    def test_direct_basement_unrelated_and_missing_properties(self):
        data,older = sample()
        first = build_complex(data,older)
        data['live'].extend([[0,261015,45.984,5,900000,None,1],[0,261015,45.984,-1,800000,None,0]])
        wrong = older[1].copy()
        wrong[3] = '다른 지번'
        wrong[8] = 999999
        self.assertEqual(build_complex(data,older+[wrong]),first)
        self.assertEqual(identity(data,2)[1:3],(None,None))
        self.assertEqual(first[0]['0']['trend'],10)
        self.assertIsNone(first[0]['2']['trend'])
        self.assertEqual(first[1]['matched'],2)
        for m in MONTHS:
            self.assertEqual(first[0]['2']['effects'][str(m)][:3],[0,0,0])
            self.assertNotEqual(first[0]['0']['factors'][str(m)],first[0]['1']['factors'][str(m)])

    def test_caps_breakdown_and_district_isolation(self):
        facts = {0:('중구',100,700,2001),1:('중구',500,250,2020),2:('송파구',60,6000,2022)}
        changes = {i:(.03*i,8,1,10,7.+i) for i in facts}
        small = design(facts,changes,ASOF,[0,1])
        full = design(facts,changes,ASOF,[2,1,0])
        self.assertEqual(small[0],full[0])
        self.assertEqual(full[2],[0]*6)
        for m in MONTHS:
            factor,terms = contribution([1]*6,[1]*6,m,1000000)
            self.assertEqual(factor,round(1000000*math.exp(LIMIT[m])))
            self.assertEqual(factor,1000000+sum(terms))

    def test_never_fit_pending_labels(self):
        group = [(0,[.1]*6,.15),(1,[.2]*6,.16)]
        prior = [(20240101,LAST,'중구',0,group)]
        pending = [(20250101,before(ASOF,29),'중구',0,[(2,[.8]*6,10),(3,[.1]*6,2)])]
        self.assertEqual(fit(prior,ASOF),fit(prior+pending,ASOF))

    def test_archived_factors_follow_keys_and_reject_corruption(self):
        data,older = sample()
        when = dt.datetime(2026,12,20,14,tzinfo=KST)
        original = snapshot(data,when,1)
        local,meta = build_complex(data,older)
        data['meta']['complexOutlook'] = meta
        data['complexOutlook'] = local
        new = snapshot(data,when,1)
        self.assertEqual(new['rows'],original['rows'])
        self.assertEqual(new['complexOutlook']['rows'][1],[data['apts'][1],local['1']])
        local['1']['factors']['12']+=1
        with self.assertRaises(ValueError):
            snapshot(data,when,1)
        del local['1']
        with self.assertRaises(ValueError):
            snapshot(data,when,1)
