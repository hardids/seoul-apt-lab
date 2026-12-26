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
        self.assertEqual(data['directions'], (0, 0, 10))
        self.assertEqual(data['covered'], [10, 40])
        self.assertIsNone(data['example'])
        self.assertAlmostEqual(data['matched'], 10)
        self.assertAlmostEqual(data['unmatched'], 200)
        self.assertIsNone(compare(rows[1:], 260530, 260828, 261125)['matched'])
        self.assertIsNone(compare([], 260530, 260828, 261125)['unmatched'])

    def test_directions_and_example_use_pairs_not_trade_weights(self):
        rows = [sale(i, 260530, 100) for i in range(10)]
        rows += [sale(i, 260828, 95 + i) for i in range(10)]
        rows += [sale(1, 260601, 100), sale(1, 260827, 100)]
        rows += [sale(1, 261001, 95), sale(1, 261102, 95)]
        rows += [sale(8, 261125, 300)] * 50
        rows += [sale(41, 261125, 200), sale(2, 260601, 150, direct=1)]
        result = compare(rows, 260530, 260828, 261125)
        self.assertEqual(result['directions'], (5, 1, 4))
        self.assertEqual(result['covered'], [12, 62])
        self.assertEqual(result['volumes'], [12, 63])
        self.assertEqual(result['example'], ((1, 84.95, 0), (100, 95), (3, 3)))

    def test_complete_report_has_one_placement_below_static_analysis(self):
        from search_pages import SEOUL, path_for
        rows = [sale(i, day, 10000) for i in range(25)
                for day in (260530, 260601, 260827, 260828, 261001, 261125)]
        meta = dict(first=20251226, last=20261225, latest=20261125, total=len(rows),
                    complexes=25, counts=dict.fromkeys(SEOUL, 6), forward=dict(n=0, direct=0, unmatched=0))
        data = dict(meta=meta, live=rows, apts=[[g, '테스트동', 'A&B <단지>'] for g in SEOUL])
        with TemporaryDirectory() as folder:
            out = Path(folder)
            (out/'index.html').write_text(MARKER, encoding='utf8')
            publish(data, out)
            page = (out/'report.html').read_text(encoding='utf8')
            self.assertIn('보합 <b>25개</b>', page)
            self.assertIn('A&amp;B &lt;단지&gt;', page)
            self.assertEqual(page.count('data-ad-slot='), 1)
            self.assertLess(page.index('id="breadth"'), page.index('id="reportSponsor"'))
            self.assertLess(page.index('id="validation"'), page.index('id="reportSponsor"'))
            for item in ['index.html'] + [path_for(g) for g in SEOUL]:
                self.assertNotIn('adsbygoogle', (out/item).read_text(encoding='utf8'))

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
