import csv
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import households as hh


class HouseholdTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = hh.catalog()

    def test_reordering_and_missing(self):
        apt = ['중구','입정동','힐스테이트세운센트럴2단지','280',2023]
        variants = [apt[:i]+[value]+apt[i+1:] for i,value in
                    enumerate(['종로구','을지로2가','다른단지','281',2025])]
        self.assertEqual(hh.build_households([apt]+variants,self.index),{'0':[608,'11140120443183']})
        self.assertEqual(hh.build_households(variants+[apt],self.index),{'5':[608,'11140120443183']})

    def test_shared_parcels_and_verified_totals(self):
        apts = [['강남구','개포동','개포주공6단지','185',1983],
                ['강남구','개포동','개포주공7단지','185',1983],
                ['마포구','공덕동','공덕SK리더스뷰','479',2021],
                ['마포구','대흥동','마포그랑자이','806',2020],
                ['마포구','대흥동','마포그랑자이(2단지)','807',2020],
                ['중구','신당동','남산타운','844',2002],
                ['강동구','천호동','강동밀레니얼중흥S-클래스','423-200',2024]]
        rows = hh.build_households(apts,self.index)
        self.assertEqual([rows[str(i)][0] for i in range(len(apts))],[1060,900,472,1050,198,5150,999])
        self.assertEqual(len(rows['2'][1].split()),2)
        self.assertIn('오피스텔',rows['6'][4])

    def test_group_scope_and_coverage(self):
        apts = [['성북구','장위동','장위자이레디언트(1단지)','62-1',2025],
                ['성북구','장위동','장위자이레디언트(4단지)','62-1',2025],
                ['송파구','가락동','헬리오시티','913',2018]]
        rows = hh.build_households(apts,self.index)
        self.assertTrue(all(rows[i][3]=='통합' and rows[i][0]==2840 for i in ('0','1')))
        self.assertEqual(rows['2'][0],9510)
        report = hh.coverage(dict(households=rows,live=[[0],[0],[2],[3]],est={'0':[],2:[]}))
        self.assertEqual(report,dict(complexes=3,matched=2,grouped=1,trades=3,estimated=2))

    def test_ambiguous_keys_and_invalid_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg,review = Path(tmp)/'raw.csv',Path(tmp)/'review.csv'
            key=['송파구','신천동','공용명','17',2008]
            c1,c2='11710120100792','11710120100793'
            with reg.open('w',encoding='utf8',newline='') as f:
                csv.writer(f).writerows([hh.REGISTER_FIELDS,key+[30,c1],key+[40,c2]])
            def check(extra):
                with review.open('w',encoding='utf8',newline='') as f:
                    csv.writer(f).writerows([hh.REVIEW_FIELDS]+extra)
                return hh.catalog(reg,review)
            self.assertNotIn(tuple(key),check([]))
            for row in [key+[0,c1,'','','',''],key+[60,c1+' '+c1,'','','',''],
                        key+[40,c1,'','','',''],key+[20,'','출처','javascript:x','',''],
                        key[:3]+['18',2008,30,c1,'','','','']]:
                with self.assertRaises(ValueError):
                    check([row])

    @unittest.skipUnless(shutil.which('node'), 'Node is only needed for frontend tests')
    def test_ui(self):
        subprocess.run(['node','--test','tests/households.test.js'],cwd=hh.ROOT.parent,check=True)
