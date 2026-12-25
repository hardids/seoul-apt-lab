import math
import unittest
from unittest.mock import Mock, call, patch

import numpy as np
import requests

from market import SEOUL, fetch, parse_rents, release_calendar
from signals import Signals, augment, earlier


class TestRentDownload(unittest.TestCase):
    @patch('market.time.sleep')
    def test_transient_eof_retries_same_district(self,sleep):
        session=Mock()
        params={'sggCd':'11110'}
        session.get.side_effect=[requests.exceptions.SSLError('EOF')]*3+[Mock(content=b'workbook')]
        self.assertEqual(fetch(session,SEOUL,params),b'workbook')
        self.assertEqual(session.get.call_args_list,[call(SEOUL,params=params,timeout=(12,120))]*4)
        self.assertEqual(sleep.call_args_list,[call(12),call(35),call(75)])

    @patch('market.time.sleep')
    def test_persistent_outage_stops_collection(self,sleep):
        session=Mock()
        session.get.side_effect=requests.ConnectionError('offline')
        with self.assertRaises(requests.ConnectionError):
            fetch(session,SEOUL,{'sggCd':'11110'})
        self.assertEqual(session.get.call_count,5)
        self.assertEqual(sleep.call_count,4)


class TestRentWorkbook(unittest.TestCase):
    def parse(self,extra,count=200):
        rows=[['단지','지번','전용면적','계약일','계약기간','보증금']]
        rows.extend([['테스트[2000]','1','84.7',f'25.{m:02}.10 '*count,'','50,000 '*count]
                     for m in range(1,13)])
        rows.extend(extra)
        sheet=Mock(nrows=len(rows))
        sheet.row_values.side_effect=rows.__getitem__
        reader=Mock()
        reader.open_workbook.return_value.sheet_by_index.return_value=sheet
        with patch.dict('sys.modules',{'xlrd':reader}):
            return parse_rents(b'xls','중구',20250101,20261225)

    @patch('builtins.print')
    def test_only_oversized_contracts_and_their_continuations_are_removed(self,log):
        rows=self.parse([['오류[2009]','1','77218.725','26.11.20','','84,000'],
                         ['','','','26.11.21','','84,000'],
                         ['오류2[2005]','2','2033.2','26.01.10','','60,000'],
                         ['정상[2001]','3','59.8','26.11.22','','30,000']],count=250)
        self.assertEqual(len(rows),3001)
        self.assertEqual(rows[-1],['중구','정상','3',2001,59.8,20261122,30000])
        log.assert_called_once_with('중구',3,'jeonse contracts excluded for oversized area',flush=True)

    def test_other_errors_still_fail(self):
        for area,day,price in [('0','26.01.10','1'),('nan','26.01.10','1'),('inf','26.01.10','1'),
                               ('1500','24.01.10','1'),('2033.2','26.01.10','0'),
                               ('2033.2','26.01.10 26.02.10','1')]:
            with self.subTest(area=area,day=day,price=price),self.assertRaises(ValueError):
                self.parse([['오류[2000]','1',area,day,'',price]])

    @patch('builtins.print')
    def test_rejects_high_share_or_high_count(self,log):
        for count,n in [(200,3),(1000,11)]:
            with self.subTest(count=count),self.assertRaisesRegex(ValueError,'too many oversized'):
                self.parse([['오류[2000]','1','1500','26.01.10 '*n,'','50,000 '*n]],count)


class TestMarket(unittest.TestCase):
    def setUp(self):
        self.day=20260301
        self.apts=[['강남구','역삼동','아파트','123',2001]]
        self.history=[[0,earlier(self.day,d),80,4,80000,0] for d in (31,60,61,150,151)]
        for f,direct in ((0,0),(4,1)):
            self.history.append([0,earlier(self.day,32),80,f,120000,direct])
        self.history.append([0,earlier(self.day,30),80,9,400000,0])
        self.rents=[['강남구','아파트','123',2001,80.5,earlier(self.day,d),p]
                    for d,p in [(330,40250),(331,120000),(30,230000)]]
        self.macro={'rates':[[0,earlier(self.day,d*30),0,4+d] for d in range(5)],
                    'weekly':[[0,earlier(self.day,d*7),{'서울':100-d,'강남구':200-d}]
                              for d in range(14)]}
        self.s=Signals(self.apts,self.history,self.rents,self.macro)

    def test_publication_day_excluded(self):
        x=self.s.regional('강남구',self.day)
        self.assertEqual(x[:3],(5,-1,-3))
        self.assertAlmostEqual(x[6],199/198-1)
        self.assertAlmostEqual(x[-1],99/95-1)
        with self.assertRaises(ValueError):
            self.s.releases(earlier(self.day,7))

    def test_reporting_buffer_and_prior_volume(self):
        count,change=self.s.volume('강남구',self.day)
        self.assertEqual(count,2)
        self.assertAlmostEqual(change,math.log(3/(2/3+1)))

    def test_jeonse_same_area_band_ambiguous_or_missing(self):
        self.assertEqual(self.s.ratio(0,80,self.day),.5)
        self.assertTrue(math.isnan(self.s.ratio(0,81,self.day)))
        dup=Signals(self.apts*2,self.history,self.rents,self.macro)
        self.assertTrue(math.isnan(dup.ratio(0,80,self.day)))

    def test_alignment_and_base_unchanged(self):
        data=(np.ones((4,112)),None,None,np.array([2,1]),np.array([3]))
        external=np.arange(33).reshape(3,11)
        x=augment(data,external,'RW')[0]
        self.assertEqual(x.shape,(4,119))
        self.assertTrue(np.isnan(x[0,112:]).all())
        np.testing.assert_array_equal(x[2,112:],[1,2,3,7,8,9,10])
        self.assertEqual(x[3,-1],32)
        self.assertEqual(data[0].shape,(4,112))
        with self.assertRaises(ValueError):
            augment(data,external[:2],'RW')

    def test_reb_release_not_reference_date(self):
        data={'data':[{'bbsTit':'주간 2026년 2월 23일 기준','userDttm':'2026-02-26'},
                      {'bbsTit':'주간 2026년 3월 2일 기준','userDttm':'2026-02-26'}]}
        self.assertEqual(release_calendar(data),{20260223:20260226})
