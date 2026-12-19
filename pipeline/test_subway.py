import math
import tempfile
import unittest
from pathlib import Path

from subway import RADIUS_M, build_subway, coverage, station_points
from locations import apply_locations, fixes


class SubwayTest(unittest.TestCase):
    def test_reviewed_and_supplemental_positions_follow_identity_not_order(self):
        address = ['은평구','진관동','구파발9단지래미안(916~928동)BL3-2','25',2010]
        self.assertEqual(fixes()[tuple(address)], [37.6431807,126.9205397])
        data = dict(apts=[['마포구','염리동','리마크빌마포','534',2026], address,
                          address[:4]+[2011], ['구','동','자료 없음','0',2025]],
                    coords=[None,[37.645564,126.953924],[37.5,127],None])
        apply_locations(data)
        self.assertEqual(data['coords'], [[37.5475007,126.9451539],[37.6431807,126.9205397],
                                          [37.5,127],None])
        self.assertEqual(build_subway(data['coords'])['nearest'][1], ['0310',730])

    def test_snapshot(self):
        points = station_points()
        self.assertEqual(len(points), 783)
        self.assertNotIn('9006', points)
        self.assertEqual(points['0219'][:2], ['삼성역', '2호선'])
        self.assertEqual(points['9005'][:2], ['서울역', 'GTX-A'])
        self.assertEqual(points['2730'][0], '자양역')
        self.assertEqual(points['1008'][1], '경의중앙선')
        self.assertEqual(points['1016'][1], '1호선')
        self.assertEqual(points['1268'][0], '한국항공대역')
        for key in ('0240', '1252', '0309'):
            self.assertEqual(build_subway([points[key][2:]], points)['nearest'], [[key, 0]])
        self.assertEqual(build_subway([[37.567929,126.993819]], points)['nearest'], [['0320',180]])

    def test_bad_inputs(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'stations.csv'
            valid = '0001,역명,노선,37.5,127\n'
            for rows in (valid*2,valid.replace('37.5','nan'),valid.replace('127','0'),''):
                path.write_text('station_id,name,route,lat,lon\n'+rows, encoding='utf8')
                with self.assertRaises(ValueError):
                    station_points(path)
        with self.assertRaises(ValueError):
            build_subway([[127,37.5]])

    def test_closest_point_not_first_line_and_deterministic_ties(self):
        points = {'0003':['동명역','A',37.5,127.1], '0002':['동명역','B',37.5,127],
                  '0001':['환승역','C',37.5,127]}
        s = build_subway([[37.5,127.001],[37.5,127.1],None], points)
        self.assertEqual(s['nearest'], [['0001',89],['0003',0],None])
        self.assertEqual(list(s['stations']), ['0001','0003'])

    def test_meter_thresholds_and_coverage(self):
        points = {'0001':['한역','1호선',37.5,127]}
        coords = [[37.5+math.degrees(d/RADIUS_M),127] for d in (499.99,500.01,999.99,1000.01)]+[None]
        subway = build_subway(coords,points)
        self.assertEqual([v[1] if v else None for v in subway['nearest']], [500,501,1000,1001,None])
        totals = coverage(dict(subway=subway, apts=coords, live=[[0],[0],[1],[4]], est={'2':[],3:[]}))
        self.assertEqual(totals['all'], dict(total=5,mapped=4,within500m=1,within1km=3))
        self.assertEqual(totals['live'], dict(total=3,mapped=2,within500m=1,within1km=2))
        self.assertEqual(totals['estimates'], dict(total=2,mapped=2,within500m=0,within1km=1))
