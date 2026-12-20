from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from complex_outlook import build_complex
from forecast_log import snapshot,write_snapshot
from horizon_selection import CODES, MIN_FORWARD, MIN_GAIN, evidence, forward
from regional_data import collect, movement, period
from regional_outlook import MODEL, apply_regional, approved, improves, inputs
from test_horizon_selection import fixture, ASOF
from train_regional import fit, supply_test
from training import before


class TestRegional(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model=json.loads(MODEL.read_text(encoding='utf8'))
        cls.data=json.loads((MODEL.parent.parent/'market-series.json').read_text(encoding='utf8'))['regional']

    def test_real_seeds_and_publication_lag(self):
        self.assertEqual(period(20270101),'202610')
        self.assertEqual(period(ASOF),'202609')
        city,local,raw=inputs(self.data,ASOF)
        self.assertEqual(raw['송파구'],dict(month=202609,ratio=42.72,unsold=0,net=1035))
        self.assertEqual(local.shape,(25,6))
        future=deepcopy(self.data)
        for kind in ('ratio','flow','stock'):
            future[kind]['202610']=[]
        after=inputs(future,ASOF)
        np.testing.assert_array_equal(city,after[0])
        np.testing.assert_array_equal(local,after[1])
        future['stock']['202609'][0]=-1
        with self.assertRaises(ValueError):
            inputs(future,ASOF)

    def test_late_feed_cannot_fill_missing_month(self):
        def fail(*args):
            raise ValueError('test unavailable')
        self.assertEqual(collect(None,fail,self.data,self.data['names'],ASOF),self.data)
        missing=deepcopy(self.data)
        del missing['flow']['202609']
        attempted=collect(None,fail,missing,missing['names'],ASOF)
        self.assertNotIn('202609',attempted['flow'])
        state=self.state()
        original=deepcopy(state)
        self.apply(state,attempted)
        self.assertEqual(state,original)

    def test_migration_agreement(self):
        def table(row):
            return {'result':[''.join('<tr><td>'+v+'</td></tr>' for v in
                ('2026. 09','순이동','총전입 총전출','합계 소계 2,000 1,999 1',row))]}
        # Mirror the production table's 25 regions and one city total.
        names=['구'+str(i) for i in range(25)]
        base=table('구0 2,000 1,999 1')
        base['result'][0]+=''.join('<tr><td>'+v+' 1 1 -</td></tr>' for v in names[1:])
        with self.assertRaises(ValueError):
            movement(base,names)
        base['result'][0]=base['result'][0].replace('소계 2,000 1,999','소계 2,024 2,023')
        self.assertEqual(movement(base,names)['202609'][0],[2000,1999])

    def test_training_lag_and_supply_boundary(self):
        item=(before(ASOF,30),np.ones(10),.1,np.ones((3,6)),np.zeros(3))
        pending=(before(ASOF,29),np.ones(10)*7,7,np.ones((3,6)),np.ones(3))
        self.assertIsNone(fit([item]*7+[pending],ASOF))
        self.assertEqual(fit([item]*8,ASOF),fit([item]*8+[pending],ASOF))
        notices=[(20220101,'202405','중구',500),(20230401,'202405','중구',1000),
                 (20221001,'202504','중구',200),(20230101,'202303','중구',150)]
        self.assertEqual(supply_test(notices,20230401),{'중구':500})

    def test_both_windows_and_two_incumbents(self):
        model=deepcopy(self.model)
        self.assertTrue(improves(model['validation']))
        self.assertEqual(model['replay']['n'],28426)
        self.assertEqual(model['replay']['previous'],20.0476)
        model['validation']['recent']['mape']['eligibleOnly']=100
        self.assertFalse(improves(model['validation']))
        eligible={g for g,r in model['districts'].items() if approved(r,MIN_GAIN)}
        self.assertEqual(eligible,{'강동구','광진구','마포구','성동구','송파구','용산구'})
        for window in ('all','recent'):
            for ref in ('incumbent','previous'):
                row=deepcopy(model['districts']['강동구'])
                row[window]['quarterly'][ref]=0
                self.assertFalse(approved(row,MIN_GAIN))

    def state(self):
        return dict(districts={g:dict(active=v['reference'],source='history',pivots=[1000000]*4,
                                       history=dict(mape={},quarterly={}),forward={})
                               for g,v in self.model['districts'].items()})

    def apply(self,state,data):
        apply_regional(state,data,ASOF,[.75,.65,118,2.6],.05,.02,CODES,MIN_GAIN,MIN_FORWARD)

    def test_real_prices_override_history_only_with_a_paired_win(self):
        for loss,expected in [(10,'cycle'),(8,'regional')]:
            state=self.state()
            paired=evidence([(25,[11,12,11,9,loss])]*4,(*CODES,'regional'))
            row=state['districts']['송파구']
            row.update(source='forward',forward=dict(paired=paired))
            self.apply(state,self.data)
            self.assertEqual(row['active'],expected)
            self.assertEqual(len(row['pivots']),5)

    def test_historical_and_new_archives_can_coexist(self):
        data,older,when=fixture()
        sel=data['meta']['complexOutlook']['selection']
        old=snapshot(data,when,1)
        with tempfile.TemporaryDirectory() as directory:
            store=Path(directory)
            write_snapshot(old,store)
            row=sel['periods']['24']['districts']['중구']
            row.update(codes=[*CODES,'regional'],active='regional',regional=dict(previous='macro'))
            row['pivots'].append(1090000)
            data['complexOutlook'],data['meta']['complexOutlook']=build_complex(data,older,sel)
            new=snapshot(data,when,2)
            write_snapshot(new,store)
            local=data['complexOutlook']['0']
            self.assertEqual(len(local['candidates']['12']),4)
            self.assertEqual(local['factors']['24'],local['candidates']['24'][4])
            target=20281220
            meta=dict(last=before(target,-75),historyFirst=before(target,1000))
            scores=forward([(tuple(data['apts'][0]),target,45.984,8,115000)],meta,store)
            self.assertEqual(scores['24']['중구']['paired']['n'],1)
            self.assertEqual(set(scores['24']['중구']['mape']),set(CODES))
            local['candidates']['24'][-1]+=1
            with self.assertRaises(ValueError):
                snapshot(data,when,2)
