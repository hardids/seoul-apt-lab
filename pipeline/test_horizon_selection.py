import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from complex_outlook import build_complex
from forecast_log import KST, snapshot, write_snapshot
from horizon_selection import (CODES, MODEL, choose, conditions, evidence, fit, forward,
                               market_paths, observed, sales, selections)
from outlook import MONTHS, date, shift, stamp
from outlook_signals import collect_signals, extract
from test_complex_outlook import sample, ASOF
from training import before


def score(*rates, n=25, quarters=8):
    return evidence([(n,rates)]*quarters)


def fixture():
    data,older = sample()
    when = dt.datetime(2026,12,20,14,tzinfo=KST)
    for m in MONTHS:
        data['meta']['outlook']['periods'][str(m)]['target'] = stamp(shift(date(ASOF),m))
    sel = selections(data,older,{})
    sel['signals'] = {'test':True}
    for v in sel['periods'].values():
        rule = v['districts']['중구']
        rule.update(active='macro',pivots=[1010000,1010000,1040000,1020000])
    local,meta = build_complex(data,older,sel)
    data['meta']['complexOutlook'] = meta
    data['complexOutlook'] = local
    return data,older,when


class TestHorizonSelection(unittest.TestCase):
    def test_publication_cutoff_and_stale_data(self):
        feed = dict(policy=[[20240501,2],[20250901,2.5],[ASOF,5]],
                    survey=[[202611,20261124,1,110,2.6],[202612,ASOF,2,70,4]])
        row = observed(feed,ASOF)
        self.assertEqual((row['csi'],row['rate'],row['change']),(110,2.5,0))
        self.assertEqual(observed(feed,20261221)['csi'],70)
        with self.assertRaises(ValueError):
            observed(feed,20270301)
        self.assertIsNone(collect_signals(None,Mock(side_effect=ValueError('offline')),
                                          dict(feed,checked=ASOF),ASOF)['checked'])

    def test_survey_fields_and_ambiguity(self):
        x = '주택가격전망 CSI (118) 기대인플레이션율 (향후 1년) 2.1 2.5 2.6 2.5 2.4'
        self.assertEqual(extract(x),(118,2.4))
        for bad in ('소비자심리지수(105)', x+x[:-1]+'1'):
            with self.assertRaises(ValueError):
                extract(bad)

    def test_only_mature_pairs_and_turnover(self):
        day = lambda n: before(ASOF,n)
        rows = [(1,day(n),84,6,p) for n,p in [(30,110),(410,101),(830,100)]]
        item = conditions(rows,ASOF,minimum=1)
        self.assertEqual(item['volume'],1)
        self.assertEqual(item['prior'],1)
        self.assertAlmostEqual(item['growth'],.09531,5)
        self.assertEqual(conditions(rows+[(1,day(29),84,6,200)],ASOF,1),item)
        with self.assertRaises(ValueError):
            conditions([*rows[:-1],(1,day(830),84,3,150)],ASOF,1)

    def test_cutoff_and_turnover_deduction(self):
        hist = [(before(ASOF,30+i*90),[i,i/2,108,2.5],i/100) for i in range(9)]
        model = fit(hist,ASOF)
        self.assertEqual(model,fit(hist+[(before(ASOF,29),[0]*4,15)],ASOF))
        info = dict(change=.25,rate=3,inflation=3,csi=115,growth=.2,volume=100,prior=100)
        a,b = market_paths(model,info,24)
        self.assertEqual(a,b)
        self.assertLess(market_paths(model,dict(info,volume=50),24)[1],a)
        self.assertEqual(market_paths(model,dict(info,volume=50,growth=-.1),24)[1],a)

    def test_switch_and_reversion(self):
        old = score(11,11.1,10,10.1)
        empty = evidence([])
        self.assertEqual(choose(old,empty),('macro','history'))
        self.assertEqual(choose(old,empty,False)[0],'district')
        self.assertEqual(choose(score(11,10.99,11,11),empty)[0],'district')
        self.assertEqual(choose(score(11,10,9,9,n=24),empty)[1],'insufficient')
        self.assertEqual(choose(old,score(9,10,10,8,quarters=3))[0],'macro')
        self.assertEqual(choose(old,score(9,10,10,8,quarters=4)),('cycle','forward'))
        self.assertEqual(choose(old,score(9,10,10,11,quarters=4)),('district','forward'))
        skew = evidence([(400,[10,12,8,13])]+[(15,[10,12,14,13])]*7)
        self.assertEqual(choose(skew,empty)[0],'district')

    def test_archive_factors_and_inconsistent_choice(self):
        data,older,when = fixture()
        item = snapshot(data,when,1)
        for key,local in item['complexOutlook']['rows']:
            self.assertEqual(local['market']['12'],30000)
            self.assertEqual(local['factors']['12'],1040000+sum(local['effects']['12']))
        data['complexOutlook']['0']['candidates']['12'][2]+=5
        with self.assertRaises(ValueError):
            snapshot(data,when,1)

    def test_forward_uses_permanent_key_no_repeated_sales_or_pending_window(self):
        data,older,when = fixture()
        key = tuple(data['apts'][0])
        target = 20271220
        day = before(target,-75)
        meta = dict(last=day,historyFirst=before(day,1184))
        data['live'] = [[0,target%1000000,45.984,8,113500,None,0],
                        [0,target%1000000,45.984,2,10000,None,0],
                        [0,target%1000000,45.984,8,10000,None,1],
                        [0,target%1000000,45.985,8,10000,None,0]]
        rows = sales(data,older)+[(key,before(target,-46),45.984,8,10000)]
        with tempfile.TemporaryDirectory() as folder:
            store = Path(folder)
            for attempt in (1,2):
                write_snapshot(snapshot(data,when,attempt),store)
            scores = forward(rows,meta,store)
            self.assertEqual(scores['12']['중구']['n'],1)
            self.assertEqual(scores['24'],{})
            self.assertEqual(forward(rows,dict(meta,last=before(day,1)),store)['12'],{})
            self.assertEqual(forward(rows[1:],meta,store)['12'],{})

    def test_replay_matches_prior_sample_and_baseline(self):
        new = json.loads(MODEL.read_text(encoding='utf8'))
        old = json.loads(Path(__file__).with_name('complex_model.json').read_text(encoding='utf8'))
        for key,p in new['periods'].items():
            v = old['periods'][key]['validation']
            self.assertEqual(p['replay']['n'],v['n'])
            self.assertEqual(p['replay']['district'],v['baseline'])
            self.assertEqual(p['replay']['complex'],v['mape'])
            self.assertEqual(len(p['districts']),25)
            self.assertEqual(set(p['error80']),set(CODES))
            self.assertEqual(sum(s['n'] for s in p['districts'].values()),v['n'])
