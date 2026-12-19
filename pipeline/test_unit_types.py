import csv
import gzip
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from preview_types import annotate
from unit_types import (REFERENCE_FIELDS, add_existing, add_profiles, add_references, area_status, build_unit_types,
                        coverage, export_missing, parse_unit, publication_report, read_csv, resolve)

SEUN = ['중구', '입정동', '힐스테이트세운센트럴2단지', '280', 2023]


class UnitTypes(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node is only needed for frontend tests')
    def test_ui(self):
        root = Path(__file__).resolve().parent.parent
        subprocess.run(['node', '--test', 'tests/unit-types.test.js'], cwd=root, check=True)

    def test_older_reference_proof_and_identity(self):
        key = ['노원구', '상계동', '상계주공6(고층)', '720', 1988]
        types = build_unit_types([key])
        self.assertEqual(area_status(types, 0, 32.39), 'single')
        self.assertEqual(area_status(types, 0, 32.391), 'unknown')
        self.assertEqual(types['byApt']['0']['32390'][0][0], '45')
        self.assertIn('세대수', types['sources']['ref-old-920'][4])
        other = key[:3] + ['728-3', 1988]
        self.assertFalse(build_unit_types([other])['byApt'])
        data = dict(apts=[key, SEUN], unitTypes=build_unit_types([key, SEUN]),
                    live=[[0,1,32.39],[0,1,49.941],[1,1,45.984]], est={}, hist=[],
                    meta=dict(run='123',attempt=2,last=20261219))
        report = publication_report(data)
        self.assertEqual(report['before2020']['total'],2)
        self.assertEqual(report['before2020']['unknown'],1)
        self.assertEqual(report['live']['multiple'],1)
        self.assertEqual(report['live']['notice'],1)
        self.assertEqual(report['live']['reference'],1)
        self.assertEqual(report['byDistrict']['중구']['withLetter'],1)

    def test_profile_keeps_thousandths_and_all_candidates(self):
        homes = [['강동구','고덕동','고덕그라시움','693',2019],
                 ['금천구','독산동','금천롯데캐슬골드파크3차','1155',2018],
                 ['서초구','우면동','서초네이처힐5단지','730',2011]]
        profiles = build_unit_types(homes)
        by = profiles['byApt']
        self.assertEqual(by['0']['84240'][0][0], '115D')
        self.assertEqual(by['0']['84244'][0][0], '114A')
        self.assertEqual(area_status(profiles, 0, 84.242), 'unknown')
        self.assertEqual([row[0] for row in by['1']['59968']], ['84B', '85A', '85A-1'])
        self.assertEqual(area_status(profiles, 1, 59.967), 'unknown')
        self.assertEqual(by['2']['114950'][0][0], '114A')
        self.assertEqual(by['2']['114980'][0][0], '114B')
        source = profiles['sources'][by['2']['114950'][0][2]]
        self.assertEqual(source[0], '평면도 참고')
        self.assertIn('평면도', source[5][0])
        self.assertFalse(build_unit_types([homes[0][:3]+['694',2019]])['byApt'])

    def test_profile_requires_independent_evidence_for_a_different_year(self):
        road = '서울 동대문구 사가정로 65'
        template = dict(apt=['동대문구','전농동','래미안크레시티','690',2014],
                        name='래미안크레시티', code='am16949em0', address='서울 동대문구 전농동 690',
                        moveIn='2013-04', roads=[road,road], households=[2397,2397],
                        units=[['59.9900','84C'],['84.9800','113B']])
        with TemporaryDirectory() as temp:
            path = Path(temp)/'profiles.json'
            path.write_text(json.dumps([template]), encoding='utf8')
            add_profiles({}, {}, path)
            for update in (dict(moveIn='2012-04'), dict(roads=[road, '']),
                           dict(households=[2397,2398]), dict(address='서울 동대문구 답십리동 690'),
                           dict(units=[['59.9900','84C'],['59.9904','85A']]),
                           dict(units=[['59.9900','84C'],['59.9900','84C']]),
                           dict(guide=['평면도','javascript:void(0)'])):
                path.write_text(json.dumps([{**template, **update}]), encoding='utf8')
                with self.assertRaises(ValueError):
                    add_profiles({}, {}, path)

    def test_combined_profile_requires_matching_households_and_observed_sizes(self):
        home = ['강북구', '미아동', '삼각산아이원', '1357', 2003]
        profiles = build_unit_types([home])
        self.assertEqual(profiles['byApt']['0']['84705'][0][0], '105')
        self.assertEqual(area_status(profiles, 0, 24.053), 'unknown')
        ref = profiles['byApt']['0']['84705'][0][2]
        self.assertIn('1,344세대', profiles['sources'][ref][4])
        template = dict(apt=home, name=home[2], code='am14176em0', group=1,
                        address='서울 강북구 미아동 1357-3', moveIn='2003-12', households=[1344,1344],
                        units=[['59.7580','79'],['84.7050','105']])
        with TemporaryDirectory() as temp:
            path = Path(temp)/'combined.json'
            for counts in ([['59.7580',214],['84.7050',805]],
                           [['59.7580',214],['114.8800',1130]]):
                path.write_text(json.dumps([dict(template, typeCounts=counts)]), encoding='utf8')
                with self.assertRaises(ValueError):
                    add_profiles({}, {}, path)

    def test_reject_weak_evidence(self):
        template = dict(apt=['중구','예시동','예시','123',1991], year=1991, id='ref-old-1',
                        code='1', name='예시', lot='456', check='count',
                        households=100, officialHouseholds=100, units=[['84.90','109A'],['84.99','109B']])
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'review.json'
            for change in (dict(year=1992), dict(check='lot'), dict(check='other'),
                           dict(officialHouseholds=99), dict(units=[['84.90','109A']]),
                           dict(units=[['84.90','109A'],['84.90','109B']])):
                path.write_text(json.dumps([{**template, **change}]), encoding='utf8')
                with self.assertRaises(ValueError):
                    add_existing({}, {}, path)

    def test_code_does_not_use_supply_area(self):
        self.assertEqual(parse_unit({'주택형': '049.9902I', '공급면적': '79.8'}, '아파트'),
                         ('49.9902', '49I'))
        self.assertEqual(parse_unit({'모델타입': '084.0000'}, '무순위·재공급'), ('84.0000', '84'))
        self.assertEqual(parse_unit({'전용면적(제곱미터)': '49.99', '타입': '49I'}, '도시형생활주택'),
                         ('49.9900', '49I'))
        with self.assertRaises(ValueError):
            parse_unit({'주택형': '084.13<script>'}, '아파트')

    def test_precise_areas_and_ambiguous_types(self):
        types = build_unit_types([SEUN])
        self.assertEqual(area_status(types, 0, 45.984), 'multiple')
        self.assertEqual(types['byApt']['0']['45984'],
                         [['45A', '45.9844', '2020950047'], ['45B', '45.9844', '2022000129']])
        for area, label in [('49762', '49H'), ('49984', '49E'), ('49990', '49I'), ('49999', '49D')]:
            self.assertEqual(types['byApt']['0'][area][0][0], label)
        for a in (49.98, 49.985, 50, 45.9844, 45.98):
            self.assertEqual(area_status(types, 0, a), 'unknown')
        self.assertNotIn('2023950005', types['sources'])

    def test_identity_and_reordering(self):
        different = [SEUN[:i]+[v]+SEUN[i+1:] for i, v in enumerate(
            ['종로구', '산림동', '비슷한단지', '280-1', 2024])]
        self.assertEqual(list(build_unit_types(different+[SEUN])['byApt']), ['5'])
        self.assertEqual(list(build_unit_types([SEUN]+different)['byApt']), ['0'])
        with self.assertRaises(ValueError):
            build_unit_types([SEUN, SEUN])

    def test_same_label_multiple_notices_and_invalid_link(self):
        refs = ['2020950047', '2022000129']
        catalog = {ref:dict(kind='아파트', title='검증용', district='중구',
                            units=[('45.9844', '45A')]) for ref in refs}
        types = resolve([SEUN], {tuple(SEUN):refs}, catalog)
        self.assertEqual(len(types['byApt']['0']['45984']), 2)
        self.assertEqual(area_status(types, 0, 45.984), 'single')
        catalog[refs[0]]['district'] = '송파구'
        with self.assertRaises(ValueError):
            resolve([SEUN], {tuple(SEUN):refs}, catalog)

    def test_private_and_supply_labels_are_kept_separate(self):
        home = ['성동구', '옥수동', '래미안옥수리버젠', '561', 2012]
        key = tuple(home)
        ref = 'ref-lookup'
        sample = dict(kind='공급형 참고',title='공급형 안내',district='성동구',
                      url='https://example.org/',units=[('59.2500','79B'),('59.3000','79C')])
        official = dict(kind='아파트',title='공고',district='성동구',units=[('59.2500','59A')])
        t = resolve([home], {key: [ref, '1234567890']}, {ref:sample,'1234567890':official})
        self.assertEqual(t['byApt']['0']['59250'], [['59A','59.2500','1234567890']])
        self.assertEqual(t['byApt']['0']['59300'], [['79C','59.3000',ref]])
        self.assertEqual(area_status(t, 0, 59.301), 'unknown')

    def test_review_csv_roundtrip_and_invalid_rows(self):
        data = dict(apts=[SEUN], live=[[0,1,49.984], [0,1,83.1], [0,2,83.1]],
                    unitTypes=build_unit_types([SEUN]))
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'review.csv'
            export_missing(data, dest)
            with self.assertRaises(FileExistsError):
                export_missing(data, dest)
            review = list(read_csv(dest))
            self.assertEqual(len(review),1)
            self.assertEqual(review[0]['전용면적'],'83.1')
            row = [*SEUN,'83.1','A','평면도 참고','ref-case','검증용','https://example.org/']
            for records in ([row], [row,row], [row[:-1]+['javascript:void(0)']],
                            [row[:5]+['83.1001']+row[6:]]):
                with dest.open('w',encoding='utf8',newline='') as f:
                    csv.writer(f).writerows([REFERENCE_FIELDS, *records])
                links, catalog = {}, {}
                if records == [row]:
                    add_references(links,catalog,dest)
                    t = resolve([SEUN],links,catalog)
                    self.assertEqual(area_status(t, 0, 83.1),'single')
                else:
                    with self.assertRaises(ValueError):
                        add_references(links,catalog,dest)

    def test_preview_uses_identical_price_and_history_fields(self):
        status = dict(run='test', counts=dict.fromkeys(map(str,range(25)),0))
        data = dict(apts=[SEUN], coords=[[37.567,126.994]], meta=status, live=[[0, 1, 45.984],[0, 2, 45.984],[0, 2, 45.98]],
                    est={'0': [[49.99, 1, 3]]}, hist=[[0, 1, 49.984]], audit={'rows': []})
        bundle = gzip.compress(json.dumps(data).encode())
        blob, result = annotate(bundle, status)
        annotated = json.loads(gzip.decompress(blob))
        self.assertEqual(result, coverage(annotated))
        self.assertEqual(result['live']['multiple'], 2)
        self.assertEqual(result['areas']['multiple'], 1)
        self.assertEqual(result['live']['unknown'], 1)
        self.assertEqual(result['estimates']['single'], 1)
        self.assertEqual(result['history']['single'], 1)
        del annotated['unitTypes']
        del annotated['households']
        self.assertEqual(len(annotated.pop('subway')['nearest']), 1)
        self.assertEqual(data, annotated)
        with self.assertRaises(ValueError):
            annotate(bundle, dict(status, run='another'))
