import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from map_preview import compact, publish


def bundle():
    polygon = [[[127, 37], [127, 38], [128, 37], [127, 37]]]
    return {
        'apts': [['구0', '동', '단지'+str(i)] for i in range(4)],
        'coords': [[37.1, 127], [37.2, 127], None, [37.3, 127]],
        'live': [[i, 261201, 84, 4, price, None, 0] for i, price in
                 [(1, 19999), (2, 5), (0, 40000), (1, 20000), (0, 10000)]],
        'meta': {'run': '12345', 'attempt': 2},
        'districts': {'features': [
            {'properties': {'SIG_KOR_NM': '구'+str(n)},
             'geometry': {'type': 'Polygon', 'coordinates': polygon}} for n in range(25)]}
    }


class PreviewTests(unittest.TestCase):
    def test_same_window_median_order_and_district_centers(self):
        layer = compact(bundle())
        self.assertEqual([r[:4] for r in layer['rows']], [
            [1, [37.2, 127], 19999.5, 2], [0, [37.1, 127], 25000, 2]])
        self.assertEqual(layer['centers']['구0'], [37.5, 127.5])
        self.assertEqual(layer['release'], '12345-2')

    def test_preload_and_data_match_release(self):
        data = bundle()
        with TemporaryDirectory() as folder:
            out = Path(folder)
            index = out/'index.html'
            index.write_text('<!-- map-start -->', encoding='utf8')
            publish(data, out)
            self.assertEqual(json.loads(gzip.decompress((out/'map-start.bin').read_bytes())), compact(data))
            self.assertIn('map-start.bin?v=12345-2', index.read_text(encoding='utf8'))
            with self.assertRaises(ValueError):
                publish(data, out)
            data['meta']['run'] = 'bad"key'
            with self.assertRaises(ValueError):
                publish(data, out)
