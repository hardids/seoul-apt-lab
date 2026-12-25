import unittest
import json
import re
from xml.etree import ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory

from reader_report import compare, publish, price, MARKER


def sale(i, day, amount, area=84.95, floor=3, direct=0):
    return [i, day, area, floor, amount, None, direct]


class ReportTest(unittest.TestCase):
    def test_compare_matches_exact_area_floor_band_and_date_limits(self):
        rows = [sale(i, 260530, 100) for i in range(10)]
        rows += [sale(i, 260828, 110, floor=1) for i in range(10)]
        # Extra sales must not turn the sample into a volume-weighted rate.
        rows += [sale(1, 261125, 300)] * 30
        rows += [sale(i, 260827, 100) for i in range(10, 15)]
        rows += [sale(10, 260828, 200, area=84.96), sale(11, 260828, 300, floor=4),
                 sale(12, 260828, 200, direct=1), sale(13, 260828, 200, floor=0),
                 sale(14, 261126, 300), sale(1, 260529, 50)]
        data = compare(rows, 260530, 260828, 261125)
        self.assertEqual(data['count'], 10)
        self.assertEqual(data['volumes'], [15, 42])
        self.assertAlmostEqual(data['matched'], 10)
        self.assertAlmostEqual(data['unmatched'], 200)
        self.assertIsNone(compare(rows[1:], 260530, 260828, 261125)['matched'])
        self.assertIsNone(compare([], 260530, 260828, 261125)['unmatched'])

    def test_reader_matches_public_bundle_without_scripting(self):
        self.assertEqual(price(100000), '10억원')
        self.assertEqual(price(91500.5), '9억 1,500.5만원')
        from search_pages import SEOUL
        districts = list(SEOUL)
        rows = [sale(i, 260530, 91500) for i in range(25)]
        forward = dict(n=0, direct=0, unmatched=0)
        meta = dict(first=20251226, last=20261225, latest=20260530, total=25,
                    complexes=25, counts=dict.fromkeys(districts, 1), forward=forward)
        data = dict(meta=meta, live=rows, apts=[[g, '테스트동', 'A&B <단지>'] for g in districts])
        with TemporaryDirectory() as folder:
            out = Path(folder)
            index = out/'index.html'
            index.write_text(MARKER, encoding='utf8')
            publish(data, out)
            page = (out/'report.html').read_text(encoding='utf8')
            self.assertIn('9억 1,500만원', index.read_text(encoding='utf8'))
            self.assertIn('2026.05.30 – 2026.08.27', page)
            self.assertIn('2026.08.28 – 2026.11.25', page)
            self.assertNotIn('<script', page)
            self.assertNotIn('adsbygoogle', page)
            self.assertEqual(page.count('href="./?gu='), 25)
            self.assertEqual(page.count('표본 부족'), 25)
            self.assertIn('아직 계약일 전', page)
            from search_pages import BASE, path_for
            locs = {node.findtext('{*}loc'): node.findtext('{*}lastmod')
                    for node in ET.parse(out/'sitemap.xml').getroot()}
            self.assertEqual(len(locs), 29)
            self.assertEqual(locs[BASE], '2026-12-25')
            self.assertIsNone(locs[BASE+'methods.html'])
            self.assertFalse(any('?' in url or 'google' in url for url in locs))
            for gu in SEOUL:
                path = path_for(gu)
                self.assertIn(f'href="{path}"', page)
                self.assertEqual(locs[BASE+path], '2026-12-25')
                detail = (out/path).read_text(encoding='utf8')
                self.assertIn(f'<link rel="canonical" href="{BASE+path}">', detail)
                self.assertIn('A&amp;B &lt;단지&gt;', detail)
                self.assertNotIn('adsbygoogle', detail)
                schema = json.loads(re.search(r'application/ld\+json">(.+?)</script>',detail)[1])
                self.assertEqual(schema['itemListElement'][-1]['item'], BASE + path)
                self.assertIn('2026.11', detail)
                self.assertIn('2026.06', detail)
                self.assertNotIn('2026.05</th>', detail)
            rows.pop()
            with self.assertRaises(ValueError):
                publish(data, out)
