"""Long-horizon tests. Raw third-party source tables stay outside the repo."""
import copy
import json
import os
from pathlib import Path
import unittest

import numpy as np

import prepare
import replay


class LongMarketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(os.environ.get('SEOUL_HISTORY_DIR','_work/history'))
        with np.load(replay.PANEL, allow_pickle=False) as handle:
            cls.data = dict(handle)

    def test_cutoff_ignores_unknown_labels(self):
        records = [(19960101+i,19990101+i,p,int(i>3)) for i,p in
                   enumerate([.1,.2,.3,.4,.5,.6,.7,.8])]
        gate = dict(p=.55)
        clean = replay.adjust(gate,20210101,records)
        corrupted = replay.adjust(gate,20210101,records+[(20181001,20201231,.97,0)])
        self.assertEqual(clean,corrupted)
        self.assertEqual(clean['calibrationN'],8)

    def test_quarter_and_month_allowance(self):
        self.assertEqual(prepare.offset(199801,-3),199710)
        self.assertEqual(prepare.offset(199801,-9),199704)
        self.assertEqual(prepare.offset(200807,27),201010)

    def test_equal_weight_intercept(self):
        x = np.zeros((16,2))
        y = np.array([0]*4+[1]*12)
        self.assertAlmostEqual(replay.fit_balanced(x,y,x[0]),.5)
        self.assertAlmostEqual(replay.probability(x,y,x[0]),.75)

    def setUp(self):
        if self._testMethodName.startswith('test_archive'):
            if not (self.root/'panel.json').exists():
                self.skipTest('Supply the privately saved work directory for the full replay')
            self.panel = json.loads((self.root/'panel.json').read_text(encoding='utf8'))

    def test_archive_first_fold_contains_both_crises(self):
        older = [r for r in self.panel['rows'] if r['t'] < replay.START]
        self.assertEqual(len(older), 84)
        self.assertEqual(sum(r['indexReturn'] <= 0 for r in older), 21)
        self.assertTrue({19970101,20080701}.issubset(r['t'] for r in older if r['indexReturn']<0))
        long = replay.direction(self.panel,self.data,20180101,'long')
        short = replay.direction(self.panel,self.data,20180101,'short')
        self.assertEqual((short['quarters'],long['quarters']), (26,110))
        self.assertEqual(long['quarters']-long['upTrain'],32)

    def test_archive_future_data_and_unavailable_labels_are_inert(self):
        t = 20210401
        expected = replay.direction(self.panel,self.data,t,'balanced')
        bad = copy.deepcopy(self.panel)
        for row in bad['rows']:
            if row['t'] > t:
                row['x'] = [1.e7]*len(row['x'])
            if row['t'] >= replay.START:
                row['indexReturn'] = 1.e7
        other = dict(self.data,y=self.data['y'].copy())
        other['y'][self.data['meta'][:,1] > replay.before(t,30)] += 100
        self.assertEqual(expected,replay.direction(bad,other,t,'balanced'))

    def test_archive_invalid_date_or_spurious_gap_rejected(self):
        for kind in ('monthly','quarterly','missing'):
            bad = copy.deepcopy(self.panel)
            row = bad['rows'][70]
            if kind == 'missing':
                row['x'][7] = None
            else:
                row[kind] = row['t']//100
            with self.assertRaises(ValueError):
                replay.direction(bad,self.data,20210401,'balanced')

    def test_archive_current_month_does_not_affect_inputs(self):
        series = prepare.load(self.root/'raw')
        for t in [19970101,20080701,20210401]:
            expected = prepare.features(series,t)
            changed = copy.deepcopy(series)
            for k,history in changed.items():
                lag = 9 if k in ('national','credit') else 3
                for month in history:
                    if month > prepare.offset(t//100,-lag):
                        history[month] = 999999.
            self.assertEqual(prepare.features(changed,t),expected)

    def test_archive_full_replay_and_gate(self):
        saved = replay.experts(self.root)
        data = replay.replay(self.panel,self.data,saved)
        for name,arm in data.items():
            self.assertEqual(arm['city']['full']['n'],28426)
            self.assertEqual(arm['city']['recent']['n'],8737)
            self.assertEqual(arm['eligible'],{})
            self.assertFalse(arm['city']['passed'])
            self.assertEqual(len(arm['districts']),25)
        self.assertEqual(data['balanced']['direction']['full']['correctDown'],1)
        self.assertEqual(data['adaptive']['direction']['full']['correctDown'],3)
        self.assertAlmostEqual(data['previous']['city']['full']['mape']['soft'],24.0897225)
        self.assertAlmostEqual(data['balanced']['city']['full']['mape']['soft'],20.86265591)
