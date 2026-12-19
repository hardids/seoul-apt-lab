import datetime as dt
import json
from pathlib import Path
import unittest

import numpy as np

from forecast_log import snapshot, KST
from outlook import (date, shift, stamp, build_outlook, features, endpoints, predict, series,
                     MONTHS, BUFFER, SCALE)


class OutlookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parent.parent
        cls.macro = json.loads((root/'market-series.json').read_text(encoding='utf8'))
        cls.asof = cls.macro['weekly'][-1][1]
        cls.districts = set(cls.macro['weekly'][-1][2])-{'서울'}
        cls.outlook = build_outlook(cls.macro, cls.districts, cls.asof)

    def test_month_end_and_holidays(self):
        self.assertEqual(stamp(shift(date(20231130), 3)), 20240229)
        self.assertEqual(stamp(shift(date(20240229), 12)), 20250228)
        self.assertEqual(stamp(shift(date(20240229), 24)), 20260228)
        dates = list(map(date, [20250106, 20250331, 20250414]))
        self.assertEqual(list(endpoints(dates, 3)), [1, 3, 3])

    def test_published_history_and_dates(self):
        self.assertGreaterEqual(self.outlook['weeks'], 760)
        self.assertEqual(self.outlook['published'], self.asof)
        counts = []
        for m in MONTHS:
            p = self.outlook['periods'][str(m)]
            counts.append(p['trainedWeeks'])
            self.assertEqual(p['target'], stamp(shift(date(self.asof), m)))
            self.assertLessEqual(shift(date(p['last']), m), date(self.outlook['lastWeek']))
            self.assertEqual(set(p['districts']), self.districts)
            self.assertGreater(p['origins'], 60)
            for item in p['districts'].values():
                self.assertGreater(item['factor'], 0)
                self.assertTrue(0 <= item['error80'] < 100)
            self.assertAlmostEqual(p['mape'], np.mean([r['mape'] for r in p['districts'].values()]), delta=.0011)
        self.assertGreater(counts[0], counts[1])
        self.assertGreater(counts[1], counts[2])

    def test_cutoff_is_invariant_to_unobserved_data(self):
        dates, _, local, seoul = series(self.macro, self.districts, self.asof)
        i = 480
        # Replace every observation after this forecast origin. Predictions at i must not change.
        altered, other = local.copy(), seoul.copy()
        altered[i+1:] += 1
        other[i+1:] -= 1
        for m in MONTHS:
            a = predict(dates, local, features(dates,local,seoul), endpoints(dates,m), i, m)
            b = predict(dates, altered, features(dates,altered,other), endpoints(dates,m), i, m)
            np.testing.assert_array_equal(a[0], b[0])
            self.assertEqual(a[1:], b[1:])
            self.assertLessEqual(a[2], dates[i]-BUFFER)

    def test_constant_index_and_incomplete_future_returns(self):
        dates = [date(20120507)+dt.timedelta(weeks=k) for k in range(400)]
        local, seoul = np.ones((400,25)), np.ones(400)
        x = features(dates,local,seoul)
        for m in MONTHS:
            y,n,through = predict(dates,local,x,endpoints(dates,m),399,m)
            np.testing.assert_array_equal(y, np.zeros(25))
            self.assertLessEqual(through,dates[-1]-BUFFER)
            self.assertLess(n,400-52-m*4)

    def test_missing_or_future_index_data_is_rejected(self):
        with self.assertRaises(ValueError):
            series(self.macro, self.districts, stamp(date(self.asof)-dt.timedelta(days=1)))
        history = self.macro['indexHistory']
        rows = history['rows']
        for bad in (rows[:-1], rows[:19]+rows[22:], rows[:-1]+[[rows[-1][0]]+[99]*26]):
            with self.assertRaises(ValueError):
                series(dict(self.macro,indexHistory=dict(history,rows=bad)), self.districts, self.asof)

    def test_outlook_archived_separately_from_current_unit_prices(self):
        when = dt.datetime.combine(date(self.asof), dt.time(hour=16), tzinfo=KST)
        meta = dict(updated=when.isoformat(), last=self.asof, latest=self.asof, estimates=1,
                    run='123', counts=dict.fromkeys(self.districts, 1), outlook=self.outlook)
        sample = dict(apts=[['중구','입정동','예시','1',2023]], meta=meta,
                      est={'0':[[84.9,1,1,90000,261001,100000]]})
        record = snapshot(sample,when,1)
        self.assertEqual(record['outlook']['scale'], SCALE)
        self.assertEqual(record['outlook'], self.outlook)
        self.assertEqual(record['rows'][0][1][0], [84.9,1,100000])
        meta['outlook'] = dict(self.outlook,periods={})
        with self.assertRaises(ValueError):
            snapshot(sample,when,1)
