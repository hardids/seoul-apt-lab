"""Validate the exact Pages bundle, not just the downloaded inputs."""
from pathlib import Path
import json
from collections import Counter
from build import read_gzip, ROOT, VERSION
from map_preview import compact
from district_selection import load_plan
from auto_selection import select_defaults
from forecast_log import evaluate
from unit_types import build_unit_types, publication_report
from households import build_households, coverage as household_coverage
from subway import build_subway, coverage as subway_coverage
from locations import fixes
from outlook import build_outlook, MONTHS, SCALE
from complex_outlook import build_complex
from horizon_selection import selections
from blend import WEIGHT,CHECKSUM,CONTEXT,MARKET_GROUPS,CONTEXT_WEIGHTS,RECENT_POOL
from training import FIT_DAYS,RECENT_DAYS,OLDER_WEIGHT,HISTORY_DAYS,HOLDOUT_OFFSET,before

out = ROOT / '_site'
data = read_gzip(out/'prices.bin')
assert read_gzip(out/'map-start.bin') == compact(data)
meta = json.loads((out/'status.json').read_text(encoding='utf8'))
a, live, est = data['apts'], data['live'], data['est']
assert meta == data['meta']
assert data['unitTypes'] == build_unit_types(a)
assert data['households']==build_households(a)
assert meta['households']==household_coverage(data)
assert meta['households']['complexes']==meta['complexes']
assert all(0<=int(i)<len(a) and type(r[0]) is int and r[0]>0 for i,r in data['households'].items())
print('Household coverage',meta['households'])
assert data['subway'] == build_subway(data['coords'])
reviewed = fixes()
assert all(data['coords'][i]==reviewed[tuple(apt)] for i,apt in enumerate(a) if tuple(apt) in reviewed)
assert meta['subway'] == subway_coverage(data)
assert meta['subway']['estimates']['mapped'] == meta['mapped']
assert meta['subway']['live']['total'] == meta['complexes']
print('Subway coverage', meta['subway'])
types = json.loads((out/'unit-coverage.json').read_text(encoding='utf8'))
assert types == publication_report(data)
assert {gu: r['total'] for gu, r in types['byDistrict'].items()} == meta['counts']
print('Housing type coverage', types['live'], 'before 2020', types['before2020'])
assert len(data['hist']) == 65383
assert len(a) == len(data['coords'])
assert len(live) == meta['total'] == sum(meta['counts'].values())
assert len(meta['counts']) == 25
assert Counter(a[r[0]][0] for r in live) == meta['counts']
assert max(r[1] for r in live) == meta['latest'] % 1000000
assert all(meta['first'] % 1000000 <= r[1] <= meta['last'] % 1000000 and r[4]>0 for r in live)
assert len(est) == meta['estimates'] and meta['mapped'] >= len(est)*.85
assert sum(not r[6] and r[3]>0 for r in live) == meta['eligibleRecent']
training=meta['training']
current,test,old=(training[k] for k in ('serving','validation','baseline'))
assert meta['model']==VERSION and 10000<=data['count']==meta['trained']==current['trained']
assert training['historyDays']==HISTORY_DAYS and training['recentDays']==RECENT_DAYS
assert training['olderWeight']==OLDER_WEIGHT and meta['historyFirst']==before(meta['last'],HISTORY_DAYS-1)
assert 0<current['recent']<=meta['eligibleRecent'] and 0<current['older']<=meta['older']
assert current['last']==meta['last'] and test['last']==old['last']==before(meta['validation'][0],1)
assert meta['validation']==[before(meta['last'],HOLDOUT_OFFSET),before(meta['last'],30),test['trained']]
assert old['trained']==old['recent']==test['recent'] and old['older']==0 and old['tabSamples']==CONTEXT
assert old['days']==RECENT_DAYS and old['first']==before(old['last'],RECENT_DAYS-1)
assert all(0<v<100 for v in old['componentMAPE'].values())
for fit in (current,test):
    assert fit['days']==FIT_DAYS and fit['first']==before(fit['last'],FIT_DAYS-1)
    assert fit['trained']==fit['recent']+fit['older'] and fit['older']>=CONTEXT
    assert fit['recent']>=RECENT_POOL+CONTEXT and fit['tabSamples']==CONTEXT*len(CONTEXT_WEIGHTS)
tab=meta['tabPFN']
assert tab['pool']==current['trained'] and tab['recentPool']==RECENT_POOL and tab['samples']==current['tabSamples']
assert tab['contexts']==len(CONTEXT_WEIGHTS) and tab['contextWeights']==list(CONTEXT_WEIGHTS)
assert 0<meta['mape'] and meta['older']>0
assert meta['componentMAPE']['blend']==meta['mape']
assert all(0<v<100 for v in meta['componentMAPE'].values())
assert meta['tabPFN']['weight']==WEIGHT and meta['tabPFN']['sha256']==CHECKSUM
assert meta['tabPFN']['context']==CONTEXT and meta['tabPFN']['prices']==sum(map(len,est.values()))
assert all(len(u)==10 and min(u[6:])>0 and u[5]==((100-WEIGHT)*u[6]+WEIGHT*u[7]+50)//100
           for units in est.values() for u in units)
assert sum(u[2] for units in est.values() for u in units)==meta['eligibleRecent']
assert all(u[5]>0 and u[2]>0 and 0<=u[1]<=3 for units in est.values() for u in units)
assert all(0<=int(i)<len(a) for i in est)
assert meta['validation'][1] < meta['last']
assert all(v>0 for v in meta['score'])
m=meta['market']
# Replay the archive against this exact release, including corrected deals.
history=[[i,20000000+d,area,f,price,direct] for i,d,area,f,price,_,direct in live]
evidence=[]
assert json.loads(json.dumps(evaluate(a,history,evidence=evidence)))==data['audit']
prior=json.loads((ROOT/'last-published.json').read_text(encoding='utf8'))
plan,selection=select_defaults(load_plan(),evidence,meta['last'],prior)
assert m['plan']==plan and m['selection']==selection and set(plan)==set(meta['counts'])
assert meta['componentMAPE']['uniform']==meta['mape']
for i,units in est.items():
    rule=m['plan'][a[int(i)][0]]
    assert rule['active'] in (MARKET_GROUPS,rule['best'])
    assert all(u[5]==u[8 if rule['active']==MARKET_GROUPS else 9] for u in units)
    if rule['best']==MARKET_GROUPS:
        assert all(u[8]==u[9] for u in units)
assert len(m['districts'])==26 and m['active']==MARKET_GROUPS
assert m['ratePublished']<=meta['last'] and m['week']<=m['weekPublished']<=meta['last']
assert m['volumeLast']<meta['last'] and m['volumeFirst']<m['volumeLast']
assert m['districts']['서울']['volume']==sum(v['volume'] for g,v in m['districts'].items() if g!='서울')
assert len(data['jeonse'])==m['ratioComplexes'] and m['ratioComplexes']>=len(est)*.35
assert all(value>0 for a in data['jeonse'].values() for value in a.values())
macro=json.loads((out/'market-series.json').read_text(encoding='utf8'))
assert macro['report']==m['report'] and len(macro['weekly'])>=120 and len(macro['rates'])>=25
outlook=meta['outlook']
assert outlook==build_outlook(macro,meta['counts'],meta['last'])
assert outlook['lastWeek']==m['week'] and outlook['published']==m['weekPublished']
older=read_gzip(ROOT/'window.json.gz')[2]
selected=selections(data,older,macro)
complexes,detail=build_complex(data,older,selected)
assert data['complexOutlook']==complexes and detail==meta['complexOutlook']
assert set(complexes)==set(est) and 0<detail['matched']<=len(est)
print('Complex outlook, matched trends:', len(complexes),detail['matched'])
for months in MONTHS:
    period=outlook['periods'][str(months)]
    assert period['trainThrough'] < outlook['lastWeek'] <= meta['last'] < period['target']
    assert set(period['districts'])==set(meta['counts'])
    key=str(months)
    rules=selected['periods'][key]['districts']
    for gu,rule in rules.items():
        factors={v['factors'][key] for i,v in complexes.items() if a[int(i)][0]==gu}
        if rule['active']=='district':
            assert factors=={period['districts'][gu]['factor']}
        else:
            assert len(factors)>1
        if rule['active']=='regional':
            assert months==24 and rule['regional']['month']<meta['last']//100
            assert rule['codes']==[*selected['codes'],'regional']
            assert len(rule['pivots'])==5
    print('Horizon selection',months,{c:sum(r['active']==c for r in rules.values())
                                      for c in [*selected['codes'],'regional']})
    assert all(0 < (row[5]*complexes[i]['factors'][key]+SCALE//2)//SCALE < 100000000
               for i,units in est.items() for row in units)
    print('Outlook months, backtest origins, index MAPE, unchanged MAPE:',
          months, period['origins'], period['mape'], period['flat'])
audit=data['audit']
summary=audit['summary']
assert summary==meta['forward'] and summary['days']>0
assert len(audit['matches'])==summary['n']==sum(x['n'] for x in audit['apartments'].values())
assert summary['n']+summary['unmatched']==summary['eligible']
assert len({x[0] for x in audit['matches']})==summary['n']
assert all(when<20000000+live[idx][1] and price>0 and live[idx][3]>0
           for idx,when,price in audit['matches'])
print('Verified site bundle for',meta['last'])
