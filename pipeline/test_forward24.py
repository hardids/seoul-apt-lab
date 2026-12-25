"""Offline tests for exact-date and forward-only frozen price evaluations."""
import unittest

import forward24 as f

APT = ['중구','동','단지','01',1982]
SECOND = ['중구','동','단지','02',1982]


def issue(day=1,hour=9):
    item = dict(published=f'2024-01-{day:02}T{hour:02}:00:00+09:00',
                end=20240100+day,run=str(day*100+hour),attempt=1,count=2,
                rows=[[APT,[[84.91,1,100]]],[SECOND,[[84.91,1,200]]]],
                outlook=dict(scale=1000,periods={'24':dict(target=20260100+day,
                    districts={'중구':dict(factor=1150)})}))
    item['complexOutlook'] = dict(rows=[
        [SECOND,dict(factors={'24':1000})],
        [APT,dict(factors={'24':1200},correction24=dict(
            baselineFactor=1200,candidateFactor=900,applied=False))]])
    return item


def trade(day=20260101,price=100,apt=APT):
    return [apt,day,84.91,5,price,False]


class ForwardTest(unittest.TestCase):
    def test_calendar_and_kst(self):
        self.assertEqual(f.target(20240229),20260228)
        old = issue()
        old['published'] = '2023-12-31T20:00:00+00:00'
        self.assertEqual(f.latest([issue(hour=7),old]),[issue(hour=7)])
        self.assertEqual(f.evaluate([old],[trade()],20260131)['full']['contracts'],1)
        old['published'] = '2023-12-31T20:00:00'
        with self.assertRaises(ValueError):
            f.latest([old])

    def test_maturity_and_matching(self):
        rows = [trade(),trade(20251231),trade(20260102),
                [APT,20260101,84.90,6,8000,False],
                [APT,20260101,84.91,3,8000,False],
                [APT,20260101,84.91,9,8000,True],
                [APT,20260101,84.91,-1,8000,False],
                [APT[:-1]+[1983],20260101,84.91,9,8000,False]]
        self.assertEqual(f.evaluate([issue()],rows,20260130)['waiting'],1)
        r = f.evaluate([issue()],rows,20260131)
        self.assertEqual(r['eligible'],1)
        self.assertEqual(r['full']['contracts'],1)
        self.assertEqual(r['full']['publishedMAPE'],20)
        self.assertEqual(r['full']['paired']['candidateMAPE'],10)
        self.assertIsNone(r['recent8'])

    def test_windows_do_not_double_count_or_use_earlier_sales(self):
        rows = [trade(20251231),trade(20260101),trade(20260102),
                trade(20260130),trade(20260131),trade(20260201)]
        self.assertEqual(f.evaluate([issue()],rows,20260228,30)['waiting'],1)
        s = f.evaluate([issue(2),issue(),issue(hour=18)],rows,20260302,30)
        self.assertEqual(s['superseded'],1)
        self.assertEqual(s['issues'][0]['run'],'118')
        self.assertEqual([v['contracts'] for v in s['issues']],[3,1])
        self.assertEqual(s['full']['contracts'],4)
        self.assertEqual(s['full']['complexIssues'],2)
        self.assertEqual(f.evaluate([issue(),issue(2)],rows,20260302)['full']['contracts'],2)
        with self.assertRaises(ValueError):
            f.evaluate([issue()],rows,20260302,2)

    def test_equal_complex_weight_and_corrected_only_subset(self):
        rows = [trade(),trade(price=120),trade(price=100,apt=SECOND)]
        item = issue()
        r = f.evaluate([item],rows,20260131)['full']
        self.assertEqual((r['contracts'],r['complexIssues']),(3,2))
        self.assertAlmostEqual(r['publishedMAPE'],55)
        self.assertEqual(r['paired']['contracts'],2)
        self.assertEqual(r['paired']['complexIssues'],1)
        self.assertAlmostEqual(r['paired']['baselineMAPE'],10)
        self.assertAlmostEqual(r['paired']['candidateMAPE'],17.5)
        box = item['complexOutlook']['rows'][1][1]
        box['correction24']['applied'] = True
        self.assertAlmostEqual(f.evaluate([item],rows,20260131)['full']['publishedMAPE'],58.75)
        box['factors']['24'] = 900
        self.assertAlmostEqual(f.evaluate([item],rows,20260131)['full']['publishedMAPE'],58.75)

    def test_unavailable_target_and_missing_sales(self):
        a,b = issue(),issue(2)
        del a['outlook']
        b['outlook']['periods']['24']['target'] = 20260101
        result = f.evaluate([a,b,issue(3)],None,20260401)
        self.assertEqual([v['reason']for v in result['issues']],
                         ['missing24','targetMismatch','salesNotSupplied'])
        self.assertIsNone(result['full']['publishedMAPE'])
        self.assertEqual(result['skipped'],3)

    def test_legacy_and_integer_rounding(self):
        a = issue()
        del a['complexOutlook']
        a['rows'][0][1][0][2] = 110
        result = f.evaluate([a],[trade()],20260131)
        self.assertEqual(result['full']['publishedMAPE'],27)
        self.assertEqual(result['full']['paired']['contracts'],0)
        self.assertIsNone(result['full']['paired']['baselineMAPE'])
        self.assertEqual(result['issues'][0]['source'],'district')

    def test_reject_invalid_factors_and_incomplete_archive(self):
        for bad in (True,0,-1,1.2):
            sample = issue()
            sample['complexOutlook']['rows'][1][1]['correction24']['candidateFactor'] = bad
            with self.assertRaises(ValueError):
                f.prices(sample)
        sample = issue()
        sample['complexOutlook']['rows'][1][1]['correction24']['baselineFactor'] = 1234
        with self.assertRaises(ValueError):
            f.prices(sample)
        sample = issue()
        sample['complexOutlook']['rows'].pop()
        with self.assertRaises(ValueError):
            f.prices(sample)

    def test_eight_distinct_origin_quarters(self):
        def quarter(i):
            item = issue()
            month = 1+3*(i%4)
            year = 2024+i//4
            item['published'] = f'{year}-{month:02}-01T19:30:00+09:00'
            item['end'] = year*10000+month*100+1
            item['outlook']['periods']['24']['target'] = f.target(item['end'])
            return item
        issues = [quarter(i) for i in range(9)]
        sales = [trade(f.target(item['end']),120 if i else 100) for i,item in enumerate(issues)]
        result = f.evaluate(issues,sales,20290101)
        self.assertEqual(result['quarters'],9)
        self.assertEqual(result['recent8']['contracts'],8)
        self.assertEqual(result['recent8']['publishedMAPE'],0)
        self.assertGreater(result['full']['publishedMAPE'],0)
        self.assertTrue(result['pairedInAllRecent8'])
        del issues[-1]['complexOutlook']
        updated = f.evaluate(issues,sales,20290101)
        self.assertEqual(updated['pairedQuarters'],8)
        self.assertFalse(updated['pairedInAllRecent8'])
