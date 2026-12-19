import math
import unittest
from unittest.mock import Mock, call, patch

import numpy as np
import requests

from market import SEOUL, fetch, release_calendar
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
