"""Offline regression tests for a weekly release, its evidence and navigation."""
from copy import deepcopy
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from forecast_log import metrics
from reader_report import MARKER, number
from search_pages import BASE, SEOUL, path_for
import weekly_data as w
import weekly_check
import weekly_graph
import weekly_notes
import weekly_pages
import weekly_text as t


FRIDAY = date(2027, 1, 1)


def ymd(d):
    return int(d.strftime('%Y%m%d'))


def release(day=FRIDAY):
    refs = []
    for i in range(9):
        start = w.friday(day) - timedelta(days=4 + 7*(8-i))
        refs.append([ymd(start), ymd(start+3*w.DAY), dict.fromkeys(['서울', *SEOUL], 100+i)])
    market = dict(report=99, week=refs[-1][0], weekPublished=refs[-1][1],
                  districts={g: dict(index=108, weekPct=.9346) for g in refs[-1][2]})
    macro = dict(weekly=refs, report=99)
    apts = [[g, '사례동', '사례단지', '1', 1999] for g in SEOUL]
    a, b, _ = w.periods(day)
    live = [[i, number(d), 65+k, 2, 80000 + 10*k, None, 0] for i in range(25)
            for d in (a, b) for k in range(20)]
    first = day-10*w.DAY
    forecasts = [[len(live)+i, ymd(first), 110000] for i in range(12)]
    live.extend([[0, number(day-2*w.DAY), 66, 2, 100000, None, int(i==0)] for i in range(13)])
    summary = dict(first=ymd(first), last=ymd(first), days=1, matchedComplexes=1, unmatched=1,
                   eligible=13, direct=1, **metrics([(100000,110000)]*12))
    audit = dict(summary=summary, matches=forecasts,
                 publications={ymd(first): first.isoformat()+'T07:30:00+09:00'})
    meta = dict(last=ymd(day), first=ymd(day-364*w.DAY), latest=ymd(day-2*w.DAY),
                run='91', attempt=1, total=len(live), counts=dict.fromkeys(SEOUL,40),
                market=market, complexes=25, forward=summary,
                validation=[ymd(day-59*w.DAY),ymd(day-30*w.DAY),1000], score=[700,1000,1500],
                componentMAPE=dict(lightGBM=4.5,tabPFN=5.5,blend=4.55))
    meta['counts']['강남구'] += 13
    geo = dict(features=[dict(properties=dict(SIG_KOR_NM=g),geometry=dict(type='Polygon',
               coordinates=[[(127,37.5),(127,37.6),(127.1,37.6),(127,37.5)]])) for g in SEOUL])
    return dict(meta=meta, live=live, apts=apts, audit=audit, districts=geo), macro


def no_notes(*args):
    return None


class WeeklyNumbers(unittest.TestCase):
    def test_korean_week_boundaries(self):
        self.assertEqual(w.friday(FRIDAY-w.DAY), date(2026,12,25))
        for i in range(7):
            self.assertEqual(w.friday(FRIDAY+i*w.DAY), FRIDAY)
        self.assertEqual(w.friday(FRIDAY+7*w.DAY), date(2027,1,8))
        self.assertEqual(w.periods(FRIDAY), (date(2026,8,13),date(2026,10,8),date(2026,12,2)))

    def test_window_edges_price_identity_and_mix(self):
        a,b,c = w.periods(FRIDAY)
        apts = [['강남구', '가동'],['강남구','나동']]
        def sale(i,d,area,amount,level=5,direct=0):
            return [i,number(d),area,level,amount,None,direct]
        # Price within each dong is constant. Change the weights from 25% to 50%.
        rows = ([sale(0,a,100,200000)]*5 + [sale(1,b-w.DAY,50,50000)]*15 +
                [sale(0,b,100,200000)]*10 + [sale(1,c,50,50000)]*10 +
                [sale(1,a-w.DAY,50,1),sale(0,c+w.DAY,50,1),
                 sale(0,b,50,1,0),sale(0,b,50,1,2,1)])
        result = w.breakdown(rows,(a,b,c),apts,True)
        self.assertEqual(result['n'],[20,20])
        self.assertEqual(result['price'],[87500,125000])
        self.assertAlmostEqual(result['sizeEffect']+result['unitEffect'],result['delta'],delta=1)
        self.assertEqual(result['share'], dict(name='가동',n=[5,10],gap=150000,effect=37500))
        self.assertEqual(result['paired'],2)
        self.assertIsNone(result['matched'])
        self.assertEqual(w.breakdown(rows[1:],(a,b,c),apts,True),dict(n=[19,20]))

    def test_published_and_not_future_rates(self):
        data,macro = release()
        macro['weekly'].append([20270104,20270107,{}])
        x = w.issue(data,macro,notes=no_notes)
        self.assertEqual(x['indexDate'],'2026-12-28')
        self.assertEqual(x['values']['강남구']['four'],3.85)
        self.assertEqual(x['values']['서울']['sales']['paired'],500)
        self.assertEqual(x['values']['서울']['sales']['matched'],0)
        self.assertIn('최근 8주 모두',t.headline(x)[0])
        self.assertEqual(w.change(99.995,100),-.01)
        self.assertEqual(w.change(100.005,100),.01)
        macro['weekly'][-2][2]['노원구'] = 109
        with self.assertRaises(ValueError):
            w.issue(data,macro,notes=no_notes)

    def test_irregular_calendar_is_not_another_week(self):
        data,macro = release()
        del macro['weekly'][-2]
        macro['weekly'].insert(0,[20261019,20261022,dict.fromkeys(['서울', *SEOUL],98)])
        for district in data['meta']['market']['districts'].values():
            district['weekPct'] = round((108/106-1)*100,4)
        x = w.issue(data,macro,notes=no_notes)
        self.assertNotIn('연속',t.headline(x)[0])
        self.assertIn('14일',t.intro(x))

    def test_missing_district_or_future_contract_stops_publication(self):
        for prop in ['counts','latest']:
            data,macro=release()
            data['meta'][prop] = {} if prop=='counts' else 20270102
            with self.assertRaises(ValueError):
                w.issue(data,macro,notes=no_notes)

    def test_recompute_forward_results_and_lag(self):
        data,_=release()
        # JSON keys become strings in the public download.
        c = w.evaluate(json.loads(json.dumps(data)),FRIDAY)
        self.assertEqual(c['total']['mape'],10.0)
        self.assertEqual(c['total']['eligible'],13)
        self.assertEqual(c['total']['over'],12)
        self.assertEqual(c['recent']['n'],12)
        self.assertEqual(c['settled']['n'],0)
        self.assertEqual(c['brokers']['n'],11)
        self.assertEqual(c['byDistrict']['강남구']['within10'],12)
        self.assertEqual(c['byDistrict']['강남구']['direct'],1)
        self.assertEqual(c['byDistrict']['도봉구']['n'],0)

    def test_empty_prepublication_period_is_not_a_zero_error(self):
        data,macro=release()
        empty=dict(first=None, last=None, days=0,matchedComplexes=0,unmatched=0,eligible=0,direct=0,n=0)
        data['meta']['forward']=empty
        data['audit']=dict(summary=empty,publications={},matches=[])
        item=w.issue(data,macro,notes=no_notes)
        self.assertNotIn('mape',item['checks']['total'])
        self.assertIn('아직',weekly_pages.checks(item))

    def test_bad_audit_is_rejected(self):
        for case in ('same_day','stale','double','price','timestamp','count'):
            with self.subTest(case=case), self.assertRaises(ValueError):
                data,_=release()
                a=data['audit']
                if case=='same_day':
                    a['matches'][0][1]=20261230
                    a['publications'][20261230]='2026-12-30T09:00:00+09:00'
                elif case=='stale':
                    a['publications'][20261229]='2026-12-29T23:59:00+09:00'
                elif case=='double':
                    a['matches'].append(a['matches'][0])
                elif case=='timestamp':
                    a['publications'][20261222]='2026-12-22T15:00:00+00:00'
                elif case=='price':
                    a['matches'][0][2]=float('nan')
                else:
                    a['summary']['n']+=1
                w.evaluate(data,FRIDAY)


class WeeklySource(unittest.TestCase):
    def test_only_matching_title_and_release(self):
        row=dict(bbsTit='2026년 12월 28일 기준 주간 아파트가격 동향', userDttm='2026-12-31',
                 bbsCd='PRES',seq='55')
        self.assertEqual(weekly_notes.select([row],'2026-12-28','2026-12-31'),55)
        self.assertIsNone(weekly_notes.select([row],'2026-12-28','2027-01-01'))
        with patch.object(weekly_notes,'get',side_effect=TimeoutError):
            self.assertIsNone(weekly_notes.collect('2026-12-28','2026-12-31',[],{}))

    def test_verified_sales_paragraphs_only(self):
        lines=['주간 아파트 매매가격 동향','[서울 0.05% → 0.03%]',
               '- (강북 14개구 : 0.01%) 노원구(0.11%)는 상계·월계동 역세권 위주로 상승',
               '- (강남 11개구 : -0.09%) 송파구(-0.40%)는 잠실동 위주로 하락',
               '주간 아파트 전세가격 동향','[서울 0.05% → 0.03%]',
               '- (강북 14개구 : 0.01%) 노원구(0.11%)는 중계동 위주로 상승']
        known={'노원구':{'상계동','월계동','중계동'},'송파구':{'잠실동'}}
        self.assertEqual(weekly_notes.parse(lines,known,{'노원구':.11,'송파구':-.44}),
                         {'노원구':dict(dongs=['상계동','월계동'],kind='역세권')})
        known['노원구'].remove('상계동')
        self.assertEqual(weekly_notes.parse(lines,known,{'노원구':.11}),{})

    def test_reject_unverified_content(self):
        data,macro=release()
        def unknown(ref, published, *_):
            return dict(seq=1,ref=ref,published=published,places={'강남구':dict(dongs=['<script>'],kind='')})
        with self.assertRaises(ValueError):
            w.issue(data,macro,notes=unknown)


class WeeklyPublication(unittest.TestCase):
    def test_upload_checks_archives_and_refuses_a_broken_link_or_new_ad(self):
        old,series=release()
        data,macro=release(FRIDAY+7*w.DAY)
        items=[w.issue(data,macro,notes=no_notes),w.issue(old,series,notes=no_notes)]
        with TemporaryDirectory() as tmp, patch.object(w,'editions',return_value=items):
            out=Path(tmp)
            for name in ('index.html','methods.html','privacy.html','weekly.js','weekly.css'):
                (out/name).write_text((w.ROOT/name).read_text(encoding='utf8'),encoding='utf8')
            (out/'market-series.json').write_text(w.encode(macro),encoding='utf8')
            weekly_pages.publish(data,out)
            weekly_check.check(out)
            article=out/'weekly.html'
            original=article.read_text(encoding='utf8')
            for bad in ('<a href="weekly/missing.html">link</a>', '<ins class="adsbygoogle"></ins>'):
                article.write_text(original+bad,encoding='utf8')
                with self.assertRaises(ValueError):
                    weekly_check.check(out)

    def test_bad_week_is_deferred_without_changing_the_archive(self):
        with TemporaryDirectory() as tmp:
            store=Path(tmp)
            data,macro=release()
            first=w.issue(data,macro,notes=no_notes)
            w.archive(first,data,macro,store)
            data,macro=release(FRIDAY+7*w.DAY)
            macro['weekly'][-1][2]['구로구']=0
            with patch('builtins.print') as log:
                self.assertEqual(w.editions(data,macro,store,notes=no_notes),[first])
            self.assertIn('deferred',log.call_args.args[0])
            with self.assertRaises(ValueError):
                w.archive(first,data,macro,store)
            self.assertFalse((store/'2027-01-08.json').exists())

    def test_changed_breadth_flat_and_mixed(self):
        data,macro=release()
        item=w.issue(data,macro,notes=no_notes)
        for field in item['values'].values():
            field['now']=0.0
        for row in item['history']:
            row['pct']=0
        self.assertIn('모두 보합',t.breadth(item))
        self.assertIn('보합',t.headline(item)[1])
        item['values']['노원구']['now']=.1
        item['values']['강남구']['now']=-.25
        self.assertEqual(t.counts(item),[1,23,1])
        self.assertIn('0.25%',t.breadth(item))
        self.assertIn('0.10%',t.breadth(item))

    def test_skip_midweek_retry_saturday_and_keep_previous(self):
        with TemporaryDirectory() as tmp:
            store=Path(tmp)/'weekly'
            data,macro=release()
            first,=w.editions(data,macro,store,notes=no_notes)
            path=w.archive(first,data,macro,store)
            original=path.read_bytes()
            self.assertEqual(w.archive(first,data,macro,store),path)
            bad=deepcopy(first)
            bad['values']['강남구']['now']=99
            with self.assertRaises(ValueError):
                w.archive(bad,data,macro,store)
            with self.assertRaises(ValueError):
                w.archive(bad,data,macro,store/'other')
            mid,series=release(FRIDAY+6*w.DAY)
            self.assertEqual(w.editions(mid,series,store,notes=self.fail),[first])
            next_data,next_series=release(FRIDAY+8*w.DAY)
            items=w.editions(next_data,next_series,store,notes=no_notes)
            self.assertEqual(items[0]['asof'],'2027-01-09')
            self.assertEqual(items[0]['friday'],'2027-01-08')
            self.assertEqual(items[1],first)
            w.archive(items[0],next_data,next_series,store)
            self.assertEqual(original,path.read_bytes())
            with self.assertRaises(ValueError):
                w.editions(data,macro,store,notes=no_notes)
            paths=weekly_graph.boundaries(data['districts'])
            for i in (0,1):
                html=weekly_pages.render(items,i,paths)
                self.assertIn('id="past"',html)
                self.assertIn('weekly/2027-01-01.',html)
                self.assertNotIn('adsbygoogle',html)
            self.assertIn('href="../weekly.css?',html)
            self.assertIn('href="../weekly.html"',html)
            self.assertIn('발행 당시 집계',html)

    def test_html_sitemap_and_25_districts_are_complete_offline(self):
        data,macro=release()
        item=w.issue(data,macro,notes=no_notes)
        with TemporaryDirectory() as tmp, patch.object(w,'editions',return_value=[item]):
            out=Path(tmp)
            (out/'index.html').write_text(MARKER,encoding='utf8')
            (out/'market-series.json').write_text(w.encode(macro),encoding='utf8')
            weekly_pages.publish(data,out)
            page=(out/'weekly.html').read_text(encoding='utf8')
            self.assertEqual(page.count('<details '),25)
            self.assertEqual(page.count('data-place='),25)
            self.assertEqual(page.count('<h1>'),1)
            self.assertNotIn('id="past"',page)
            self.assertNotIn('adsbygoogle',page)
            self.assertNotIn('sponsor.js',page)
            self.assertIn('weekly.html',(out/'index.html').read_text(encoding='utf8'))
            self.assertEqual(w.load(out/'weekly.json'),item)
            self.assertEqual(w.load(out/'weekly'/'2027-01-01.json'),item)
            self.assertEqual(len(ET.parse(out/'sitemap.xml').getroot()),30)
            self.assertIn(BASE+'weekly.html',(out/'sitemap.xml').read_text(encoding='utf8'))
            for g,slug in SEOUL.items():
                html=(out/path_for(g)).read_text(encoding='utf8')
                self.assertIn('id="weekly"',html)
                self.assertIn('weekly.html#'+slug,html)
                self.assertIn(path_for(g)+'#weekly',page)
                self.assertNotIn('adsbygoogle',html)
