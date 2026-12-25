import copy
import json
from pathlib import Path
import tempfile
import unittest

import downside as risk
from complex_outlook import build_complex
from forecast_log import snapshot, write_snapshot
from forward24 import score_archive
from test_horizon_selection import fixture

ASOF = 20261223
DATA = Path(__file__).resolve().parents[1]


def model():
    return json.loads(risk.MODEL.read_text(encoding='utf8'))


class DownsideTest(unittest.TestCase):
    def test_selection_needs_both_periods_and_both_dates(self):
        v = risk.validation(model(),ASOF)
        self.assertTrue(risk.improved(v))
        self.assertEqual((v['full']['n'],v['recent']['n']),(1813,625))
        self.assertEqual(v['recent']['improved'],2)
        for k in ('full','recent'):
            for w in ('exact','next30'):
                copy_v = copy.deepcopy(v)
                entry = (copy_v if w=='exact' else copy_v[w])[k]
                entry['new'] = entry['old']
                self.assertFalse(risk.improved(copy_v))
        invalid = model()
        invalid['asof'] = 20261128
        with self.assertRaises(ValueError):
            risk.validation(invalid,ASOF)

    def test_no_double_charge_and_cap(self):
        s = dict(pressure=.1,stress=.04)
        base = 1100000
        self.assertEqual(risk.adjust(base,s,'cycle'),base)
        self.assertEqual(risk.adjust(base,s,'regional'),base)
        self.assertLess(risk.adjust(base,s,'district'),base)
        self.assertAlmostEqual(risk.correction(dict(s,stress=.3),'macro'),.08)
        for code in ('regional','cycle','complex','district','macro'):
            self.assertEqual(risk.adjust(base,dict(s,stress=0),code),base)

    def test_publication_day_ignored_and_all_three_inputs_required(self):
        import datetime as dt
        from outlook import stamp
        t = dt.date(2026,12,23)
        rows = [[stamp(t-dt.timedelta(days=i*7)),100] for i in range(57,-1,-1)]
        history = dict(rows=rows,columns=['서울'])
        rates = [[202604,20260529,0,4.31],[202610,20261125,0,4.98],[202611,ASOF,0,1]]
        def compute(**change):
            s = dict(growth=.18,inflation=2.6,volume=66,prior=100)
            return risk.inputs(ASOF,dict(s,**change),history,rates)
        signal = compute()
        self.assertEqual(signal['week'],20261209)
        self.assertAlmostEqual(signal['shock'],.67)
        self.assertGreater(signal['stress'],0)
        rows[-1][1] = 1
        self.assertEqual(signal,compute())
        self.assertEqual(compute(volume=101)['stress'],0)
        self.assertEqual(compute(growth=.02)['stress'],0)
        rates[1][3] = 4.0
        self.assertEqual(compute()['stress'],0)

    def test_only_24_months_paired_and_archived(self):
        data,older,when = fixture()
        sel = data['meta']['complexOutlook']['selection']
        sel['risk24'] = dict(signal=dict(pressure=.07,stress=.04,asof=20261220),enabled=True)
        local,meta = build_complex(data,older,sel)
        for i,item in local.items():
            self.assertEqual(item['factors'],data['complexOutlook'][i]['factors'])
            self.assertTrue(item['correction24']['applied'])
        data['meta']['complexOutlook'],data['complexOutlook'] = meta,local
        saved = snapshot(data,when,1)
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            write_snapshot(saved,store)
            sale = (tuple(data['apts'][0]),20281220,45.984,7,100000)
            state = score_archive([sale],dict(last=20290119,historyFirst=20280101),store)
            self.assertEqual(state['exact']['full']['paired']['contracts'],1)
            self.assertEqual(state['next30']['waiting'],1)
            self.assertTrue(risk.public_guard(state))
            state['exact'].update(pairedInAllRecent8=True,recent8={'paired':dict(
                candidateMAPE=2,baselineMAPE=1)})
            self.assertFalse(risk.public_guard(state))
        local['0']['correction24']['baselineFactor']+=1
        with self.assertRaises(ValueError):
            snapshot(data,when,1)

    def test_missing_release_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = risk.prepare(dict(last=ASOF,historyFirst=20240101),{},None,[],Path(tmp))
        self.assertFalse(state['enabled'])
