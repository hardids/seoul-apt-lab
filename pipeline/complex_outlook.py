"""Per-complex departures from the REB district path. Shared by replay and serving."""
from collections import defaultdict
import json
import math
from pathlib import Path
from statistics import median

from outlook import MONTHS, SCALE
from training import before

MODEL = Path(__file__).with_name('complex_model.json')
VERSION = 'repeat-sales-v1'
LAG = 30
FEATURES = ('station', 'households', 'age', 'over25', 'trend', 'unitPrice')
# Maximum log departure from the local peer mean. One cap per horizon.
LIMIT = {3: .025, 12: .06, 24: .10}


def identity(data, i):
    group = data['households'].get(str(i))
    near = data['subway']['nearest'][i]
    gu, _, _, _, built = data['apts'][i]
    count = group[0] if group and group[3:4] != ['통합'] else None
    return gu, near[1] if near else None, count, built


def cell(area, floor):
    # MOLIT publishes four decimals. Seoul's daily workbook truncates to three.
    return round(area * 10000)//10, sum(floor > n for n in (3, 9, 15))


def buckets(rows):
    result = defaultdict(lambda: defaultdict(list))
    for i, day, area, floor, price in rows:
        if floor > 0 and price > 0 and area > 0:
            result[i][cell(area, floor)].append(price)
    return {i: {k: (median(v),len(v)) for k,v in cells.items()} for i,cells in result.items()}


def paired(current, prior):
    """Median matched log change and support. Never pair different sizes or floor bands."""
    shared = current.keys() & prior.keys()
    if not shared:
        return None, 0
    return (median(math.log(current[k][0] / prior[k][0]) for k in shared),
            sum(min(current[k][1],prior[k][1]) for k in shared))


def trends(rows, asof):
    # No observation used for a trend can be less than 30 days old.
    last = before(asof,LAG)
    cuts = [before(last,365*j) for j in range(4)]
    parts = [[],[],[]]
    for row in rows:
        if cuts[3] < row[1] <= cuts[0]:
            parts[int(row[1] <= cuts[1])+int(row[1] <= cuts[2])].append(row)
    fresh, prior, early = map(buckets,parts)
    result = {}
    for i, now in fresh.items():
        volume = sum(v[1] for v in now.values())
        level = median(math.log(v[0]*1000/k[0]) for k,v in now.items())
        for years, past in enumerate((prior,early),1):
            delta, pairs = paired(now,past.get(i,{}))
            if pairs:
                result[i] = delta/years, pairs, years, volume, level
                break
        else:
            result[i] = None, 0, 0, volume, level
    return result


EMPTY = (None,0,0,0,None)


def vector(facts, asof, change, peers):
    _, dist, count, built = facts
    trend,n,years,_,level = change
    gap = 0 if not n else trend-peers[years]
    # Small samples and one unusually expensive sale should have limited leverage.
    signal = min(.20,max(-.20,gap)) * n/(n+4)
    age = min(55,max(0,asof//10000-built)) if built else None
    return [math.log1p(min(dist,2500)/250) if dist is not None else None,
            math.log1p(min(count,10000)/100) if count else None,
            age/10 if age is not None else None,
            max(0,age-25)/10 if age is not None else None,
            signal if n else None, level]


def design(facts, changes, asof, ids):
    # Center within each district. An unavailable property contributes zero.
    groups = defaultdict(list)
    for i in sorted(ids):
        groups[facts[i][0]].append(i)
    result = {}
    for gu, group in groups.items():
        rates = {1:[],2:[]}
        for i in group:
            if i in changes and changes[i][1]:
                rate,_,years = changes[i][:3]
                rates[years].append(rate)
        peers = {k:median(v) if v else 0 for k,v in rates.items()}
        raw = [vector(facts[i],asof,changes.get(i,EMPTY),peers) for i in group]
        # Large complexes trade more often. Cap turnover so one site cannot
        # move the reference for an entire district.
        weights = [min(60,changes.get(i,EMPTY)[3]) for i in group]
        center = []
        for col in zip(*raw):
            usable = [(x,w) for x,w in zip(col,weights) if x is not None and w]
            center.append(sum(x*w for x,w in usable)/sum(w for x,w in usable) if usable else None)
        for i,row,w in zip(group,raw,weights):
            scale = (w+2)/(w+10)
            result[i] = [scale*(x-mu) if x is not None and mu is not None else 0
                         for x,mu in zip(row,center)]
    return result


def adjustment(x, coef, months):
    value = sum(v*w for v,w in zip(x,coef,strict=True))
    return min(LIMIT[months],max(-LIMIT[months],value))


def contribution(x, coef, months, district):
    # Distribute the exact difference in percentage points, using each term's
    # share of the log change. This is an accounting breakdown, not causality.
    terms = [v*w for v,w in zip(x,coef,strict=True)]
    raw = sum(terms)
    delta = adjustment(x,coef,months)
    factor = round(district*math.exp(delta))
    ratio = district * (math.expm1(delta)/raw if raw else 1)
    station, count, age, old, trend, level = terms
    effects = [round(part*ratio) for part in (trend,station,count,age+old,level)]
    largest = max(range(len(effects)),key=lambda j:abs(effects[j]))
    effects[largest] += factor-district-sum(effects)
    return factor, effects


def build_complex(data, older, selection=None):
    """Use the same eligible Seoul sales as the current model, keyed before joining."""
    meta = data['meta']
    asof = meta['last']
    outlook = meta['outlook']
    model = json.loads(MODEL.read_text(encoding='utf8'))
    if (model['version']!=VERSION or model['features']!=list(FEATURES)
            or model['last']>before(asof,LAG) or outlook['scale']!=SCALE or outlook['asof']!=asof
            or meta['historyFirst']>before(asof,3*365+LAG-1)):
        raise ValueError('Invalid complex forecast dates or inputs')
    ids = sorted(map(int,data['est']))
    lookup = {tuple(data['apts'][i]):i for i in ids}
    if len(lookup)!=len(ids):
        raise ValueError('Duplicate forecast key')
    known = set(ids)
    rows = [(i,20000000+d,a,f,price) for i,d,a,f,price,_,direct in data['live']
            if not direct and f>0 and i in known]
    for row in older:
        i = lookup.get(tuple(row[:5]))
        if i is not None and row[7]>0 and not row[9] and row[5]<meta['first']:
            rows.append((i,*row[5:9]))
    changes = trends(rows,asof)
    facts = {i:identity(data,i) for i in ids}
    inputs = design(facts,changes,asof,ids)
    output = {}
    for i,x in inputs.items():
        rate,n,years,volume,_ = changes.get(i,EMPTY)
        gu = facts[i][0]
        factors, effects = {}, {}
        candidates,market = {},{}
        for m in MONTHS:
            key = str(m)
            district = outlook['periods'][key]['districts'][gu]['factor']
            coef = model['periods'][key]['coef']
            if not selection:
                factors[key], effects[key] = contribution(x,coef,m,district)
                continue
            rule = selection['periods'][key]['districts'][gu]
            pivots = rule['pivots']
            choices = [(district,[0]*5)]+[contribution(x,coef,m,p) for p in pivots[1:]]
            pick = rule.get('codes',selection['codes']).index(rule['active'])
            factors[key], effects[key] = choices[pick]
            candidates[key] = [f for f,_ in choices]
            market[key] = pivots[pick]-district
        output[str(i)] = dict(pairs=n, years=years, sales=volume,
                              trend=round(100*math.expm1(rate),3) if n else None,
                              factors=factors, effects=effects)
        if selection:
            output[str(i)].update(candidates=candidates,market=market)
            risk = selection.get('risk24')
            if risk and risk['signal']:
                from downside import pair
                code = selection['periods']['24']['districts'][gu]['active']
                output[str(i)]['correction24'] = pair(factors['24'],code,risk)
    summary = dict(model, complexes=len(output), trendThrough=before(asof,LAG),
                   matched=sum(v['pairs']>0 for v in output.values()),
                   twoYear=sum(v['years']==2 for v in output.values()))
    if selection:
        summary['selection'] = selection
    return output,summary
