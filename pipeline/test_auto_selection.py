import datetime as dt
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from auto_selection import VERSION,earlier,select_defaults
from blend import district_prices,combine
from forecast_log import KST,evaluate,snapshot,write_snapshot,read_prices


DAY=20261219
GU='도봉구'
BASE='RW'


def sample(n=100,code='JRW',reverse=False,weeks=8,apts=10):
    common,candidate=(100000,101000) if reverse else (101000,100000)
    return [(GU,code,earlier(DAY,30+7*(i%weeks)),i%apts,100000,common,candidate)
            for i in range(n)]


def select(rows,prior=None,code='JRW',day=DAY):
    saved={'model':VERSION,'last':DAY,'market':{'plan':{GU:prior}}} if prior else {}
    research={GU:{'best':code,'active':BASE}}
    plan,summary=select_defaults(research,rows,day,saved)
    return plan[GU],summary


class AutomaticSelection(unittest.TestCase):
    def test_minima_and_allowed_dates(self):
        for rows in (sample(99),sample(100,weeks=7),sample(140,apts=9)):
            decision,_=select(rows)
            self.assertEqual(decision['decision']['reason'],'collecting')
            self.assertEqual(decision['active'],BASE)
        row=sample(1)[0]
        extra=[(GU,'JRW',earlier(DAY,age),*row[3:]) for age in (29,365,364)]
        rule,summary=select(sample(99)+extra+sample(10,code='RV'))
        self.assertEqual(summary['matched'],100)
        self.assertEqual(rule['decision']['weeks'],9)
        self.assertEqual(rule['active'],'JRW')

    def test_change_reversal_and_low_support_after_corrections(self):
        winner,summary=select(sample())
        self.assertEqual(summary['changed'],[GU])
        self.assertEqual(winner['decision']['lastChange'],DAY)
        self.assertEqual(winner['decision']['commonMAPE'],1.)
        self.assertEqual(winner['decision']['candidateMAPE'],0.)
        retained,summary=select(sample(),winner,day=20261220)
        self.assertEqual(summary['changed'],[])
        self.assertEqual(retained['decision']['lastChange'],DAY)
        for rows in [sample(reverse=True),sample(n=99)]:
            restored,summary=select(rows,winner,day=20261220)
            self.assertEqual(restored['active'],BASE)
            self.assertEqual(summary['changed'],[GU])
            self.assertEqual(restored['decision']['lastChange'],20261220)

    def test_weak_and_tied_evidence_keeps_incumbent(self):
        promoted,_=select(sample())
        # Strongly correlated results within a week should not force a change.
        weeks=sample(80)+sample(80,reverse=True)
        mix=sample(160)
        mix=[(g,c,d,i,y,b,a) if j%8<5 else (g,c,d,i,y,a,b)
             for j,(g,c,d,i,y,b,a) in enumerate(mix)]
        for rows in [mix, weeks, [(g,c,d,i,y,a,a) for g,c,d,i,y,a,b in mix]]:
            for incumbent,expected in [(None,BASE),(promoted,'JRW')]:
                result,_=select(rows,incumbent)
                self.assertEqual(result['decision']['reason'],'uncertain')
                self.assertEqual(result['active'],expected)

    def test_same_model_or_candidate_replacement(self):
        promoted,_=select(sample())
        rule,_=select(sample(),promoted,code='R')
        self.assertEqual((rule['active'],rule['decision']['n']),(BASE,0))
        self.assertEqual(select([],code=BASE)[0]['decision']['reason'],'identical')
        self.assertEqual(select(sample(code=''),code='')[0]['active'],'')
        with self.assertRaises(ValueError):
            select(sample(),promoted,day=20261218)

    def test_archive_to_map_then_back_to_archive(self):
        # Eight prior weekly publications, ten buildings, plus non-eligible rows.
        apts=[[GU,'동','단지'+str(i),str(i),2000] for i in range(10)]
        sales=[]
        with TemporaryDirectory() as tmp:
            store=Path(tmp)
            for w in range(8):
                date=dt.date(2026,11,19)-dt.timedelta(days=7*w)
                when=dt.datetime.combine(date-dt.timedelta(days=1),dt.time(15),tzinfo=KST)
                def bundle(run,price,light,rule):
                    return {'apts':apts,'meta':dict(updated=when.isoformat(),latest=20260101,
                            last=int(when.strftime('%Y%m%d')),estimates=10,run=str(run),
                            tabPFN={'weight':20},market={'plan':{GU:rule}}),
                            'est':{str(i):[[84.5,1,7,99000,260101,price,light,100000,101000,100000]] for i in range(10)}}
                earlier_bundle=bundle(w+1,101000,101250,dict(active=BASE,best='JRW'))
                write_snapshot(snapshot(earlier_bundle,when,1),store)
                for i in range(15):
                    sales.append([i%10,int(date.strftime('%Y%m%d')),84.5,5,100000,0])
            for area,floor,direct in [(84.5,5,1),(84.6,5,0),(84.5,11,0),(84.5,-1,0)]:
                sales.append([0,20261119,area,floor,100000,direct])
            evidence=[]
            evaluate(apts,sales,store,evidence=evidence)
            rule,summary=select(evidence)
            self.assertEqual(summary['matched'],120)
            self.assertEqual(rule['active'],'JRW')
            inp=(np.zeros((2,112)),None,None,np.array([0]),np.array([1]))
            with patch('blend.predict',side_effect=[np.array([101250]),np.array([100000])]):
                active,common,trial=district_prices(inp,np.ones((2,11)),[GU],{GU:rule},False)
            self.assertEqual([int(x[0]) for x in (active,common,trial)],[100000,101250,100000])
            when=dt.datetime(2026,12,19,15,tzinfo=KST)
            price=int(combine(active,np.array([100000]))[0])
            output=bundle(25,price,int(active[0]),rule)
            path=write_snapshot(snapshot(output,when,1),store)
            lookup,_=read_prices(path,paired=True)
            self.assertEqual(lookup[tuple(apts[0]),84.5,1],(100000,('JRW',101000,100000)))
