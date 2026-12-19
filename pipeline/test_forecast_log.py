import datetime as dt
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from forecast_log import KST,evaluate,snapshot,write_snapshot,read_prices

A=['송파구','잠실동','검증용 A','1',2010]
B=['송파구','잠실동','검증용 B','2',2010]


def sample(price=100000):
    return {'meta':{'run':'1234','latest':20261217,'last':20261218,
                    'updated':'2026-12-18T07:10:00+09:00','estimates':1},
            'apts':[A,B], 'est':{'0':[[84.95,1,5,99000,261217,price]]}}


class TestForward(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=Path(tmp.name)

    def publish(self,t,p=100000):
        item=snapshot(sample(p),dt.datetime.fromisoformat(t),1)
        return write_snapshot(item,self.store)

    def test_contract_before_last_and_late_report(self):
        self.publish('2026-12-18T10:00:00+09:00',96000)
        self.publish('2026-12-18T23:59:59+09:00',105000)
        self.publish('2026-12-19T00:00:00+09:00',112000)
        self.publish('2026-12-22T12:00:00+09:00',130000)
        # Evaluation performed after newer prices were published. ID order has changed.
        live=[[1,20261219,84.95,9,100000,0],[1,20261221,84.95,4,100000,1],
              [1,20261218,84.95,4,97000,0],[1,20261217,84.95,4,98000,0]]
        result=evaluate([B,A],live,self.store)
        self.assertEqual(result['matches'],[[0,20261218,105000],[1,20261219,112000]])
        self.assertEqual(result['summary']['direct'],1)
        self.assertEqual(result['apartments']['1'],dict(n=2,eligible=2,mae=8500,mape=8.5,within5=1,within10=1))

    def test_key_and_ground_floor(self):
        self.publish('2026-12-18T12:00:00+09:00')
        live=[[i,20261219,a,f,100000,0] for i,a,f in
              [(1,84.95,5),(0,84.96,5),(0,84.95,10),(0,84.95,-1),(0,84.95,5)]]
        r=evaluate([A,B],live,self.store)
        self.assertEqual(r['matches'],[[4,20261218,100000]])
        self.assertEqual(r['summary']['unmatched'],4)

    def test_upgrade_keeps_prior_publications(self):
        old=snapshot(sample(95000),dt.datetime(2026,12,18,23,tzinfo=KST),1)
        old['version']='lgbm-365-band-v1'
        write_snapshot(old,self.store)
        self.publish('2026-12-19T12:00:00+09:00',103000)
        sales=[[0,d,84.95,7,100000,0] for d in (20261219,20261220)]
        self.assertEqual(evaluate([A],sales,self.store)['matches'],
                         [[0,20261218,95000],[1,20261219,103000]])

    def test_v6_counts_for_public_error_only(self):
        old=snapshot(sample(),dt.datetime(2026,12,18,23,tzinfo=KST),1)
        old['version']='TabPFN-v2-LightGBM-auto-v6'
        old['rows'][0][1][0].extend([100000,100000,100000,99000])
        old['market']={'plan':{A[0]:dict(active='RW',best='J')}}
        write_snapshot(old,self.store)
        evidence=[]
        audit=evaluate([A],[[0,20261219,84.95,6,100000,0]],self.store,evidence)
        self.assertEqual(audit['summary']['n'],1)
        self.assertEqual(evidence,[])

    def test_corrected_cancelled_and_repeated(self):
        self.publish('2026-12-18T10:00:00+09:00')
        sale=[0,20261219,84.95,5,100000,0]
        a=evaluate([A],[sale,sale],self.store)
        self.assertEqual(a['summary']['n'],2)
        sale[4]=125000
        b=evaluate([A],[sale],self.store)
        self.assertEqual(b['summary']['n'],1)
        self.assertEqual(b['summary']['mape'],20)
        self.assertEqual(evaluate([A],[],self.store)['summary']['n'],0)

    def test_no_backfill_and_no_overwrite(self):
        self.assertEqual(evaluate([A],[[0,20261219,84.95,7,100000,0]],self.store)['matches'],[])
        with self.assertRaises(ValueError):
            snapshot(sample(),dt.datetime(2026,12,17,tzinfo=KST),1)
        path=self.publish('2026-12-18T15:00:00+00:00')
        self.assertTrue(path.name.startswith('20261219-000000-'))
        with self.assertRaises(FileExistsError):
            self.publish('2026-12-18T15:00:00+00:00',120000)
        self.assertEqual(read_prices(path)[0][(tuple(A),84.95,1)],100000)

