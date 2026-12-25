"""Compare archived public forecasts from actual Korean publication day + 24 months."""
import calendar
from collections import defaultdict
import datetime as dt
import gzip
import json
from statistics import mean

from forecast_log import daily_files, KST


def date(day):
    return dt.datetime.strptime(str(day), '%Y%m%d').date()


def stamp(day):
    return int(day.strftime('%Y%m%d'))


def target(day):
    d = date(day)
    year = d.year+2
    return stamp(d.replace(year=year, day=min(d.day, calendar.monthrange(year,d.month)[1])))


def publication(item):
    published = dt.datetime.fromisoformat(item['published'])
    if published.tzinfo is None:
        raise ValueError('Ambiguous publication time')
    return published.astimezone(KST)


def latest(items):
    by_day = {}
    for item in items:
        key = stamp(publication(item))
        def rank(v):
            return publication(v), int(v['run']), int(v['attempt'])
        if key not in by_day or rank(item)>rank(by_day[key]):
            by_day[key] = item
    return [by_day[d] for d in sorted(by_day)]


def positive(value):
    if type(value) is not int or value<=0:
        raise ValueError('Expected a positive integer price or factor')
    return value


def prices(item):
    """Use the archived selected factor, with district fallback only on legacy releases."""
    scale = positive(item['outlook']['scale'])
    period = item['outlook']['periods']['24']
    local = item.get('complexOutlook')
    detail = {}
    if local is not None:
        detail = {tuple(k):v for k,v in local['rows']}
        if len(detail)!=len(local['rows']) or set(detail)!={tuple(k) for k,_ in item['rows']}:
            raise ValueError('Complex keys differ from the published price table')
    table = {}
    for raw,units in item['rows']:
        key = tuple(raw)
        if len(key)!=5:
            raise ValueError('Invalid permanent property key')
        if local is None:
            factor = positive(period['districts'][key[0]]['factor'])
            correction = None
        else:
            factor = positive(detail[key]['factors']['24'])
            correction = detail[key].get('correction24')
        factors = [factor]
        if correction is not None:
            base = positive(correction['baselineFactor'])
            candidate = positive(correction['candidateFactor'])
            applied = correction.get('applied')
            if factor not in (base,candidate) or (applied is not None and type(applied) is not bool):
                raise ValueError('Unreconciled correction')
            if applied is False and factor!=base:
                raise ValueError('Inactive correction changed published price')
            factors = [candidate if applied else factor,base,candidate]
        for area,band,unit,*_ in units:
            code = key,area,band
            if code in table or area<=0 or band not in range(4):
                raise ValueError('Duplicate or invalid unit')
            table[code] = tuple(positive((positive(unit)*f+scale//2)//scale) for f in factors)
    if len(table)!=item['count']:
        raise ValueError('Incomplete price table')
    return table


def report(groups):
    """Mean error within an issue and complex, then equal weight per complex-issue."""
    paired = [values for values in groups if len(values[0])==3]
    def mape(rows,i):
        return mean(mean(v[i] for v in x) for x in rows) if rows else None
    return dict(complexIssues=len(groups),contracts=sum(map(len,groups)),publishedMAPE=mape(groups,0),
                paired=dict(complexIssues=len(paired),contracts=sum(map(len,paired)),
                            baselineMAPE=mape(paired,1),candidateMAPE=mape(paired,2)))


def evaluate(items,sales,asof,days=1,*,stream=False):
    """Compare day 0 or days 0..29 after publication +24 months, plus a 30-day lag.

    Each input row is a distinct actual contract. Overlapping windows are assigned
    to the earliest fully matured matched issue once, in chronological order.
    """
    if days not in (1,30):
        raise ValueError('Use the exact day or the secondary 30-day window')
    today = date(asof)
    by_date = defaultdict(list)
    if sales is not None:
        for index,row in enumerate(sales):
            if len(row) not in (5,6):
                raise ValueError('Unexpected sale columns')
            apt,day,area,floor,actual = row[:5]
            if (len(row)==6 and row[5]) or floor<=0 or actual<=0 or area<=0:
                continue
            band = sum(floor>limit for limit in (3,9,15))
            by_date[date(day)].append((index,(tuple(apt),area,band),actual))
    issues = []
    used = set()
    all_groups = []
    groups_by_quarter = defaultdict(list)
    if not stream:
        items = list(items)
        chosen = latest(items)
        superseded = len(items)-len(chosen)
    else:
        chosen,superseded = items,0
    for item in chosen:
        pub = publication(item)
        day = stamp(pub)
        center = date(target(day))
        end = center+dt.timedelta(days=days-1)
        ready = end+dt.timedelta(days=30)
        issue = dict(published=pub.isoformat(),run=item['run'],attempt=item['attempt'],
                     target=stamp(center),through=stamp(end),matures=stamp(ready))
        issues.append(issue)
        period = (item.get('outlook') or {}).get('periods',{}).get('24')
        if day>asof or item['end']>day or not period or period['target']!=stamp(center):
            issue.update(status='skipped',reason='future' if day>asof or item['end']>day
                         else 'missing24' if not period else 'targetMismatch')
            continue
        lookup = prices(item)
        issue.update(source='complex' if item.get('complexOutlook') else 'district',
                     units=len(lookup),pairedUnits=sum(len(v)==3 for v in lookup.values()))
        if ready>today:
            issue.update(status='waiting')
            continue
        if sales is None:
            issue.update(status='skipped',reason='salesNotSupplied')
            continue
        groups = defaultdict(list)
        for i in range(days):
            for index,key,actual in by_date.get(center+dt.timedelta(days=i),()):
                if index in used or key not in lookup:
                    continue
                used.add(index)
                groups[key[0]].append([100*abs(p-actual)/actual for p in lookup[key]])
        values = list(groups.values())
        issue.update(status='eligible',**report(values))
        all_groups.extend(values)
        groups_by_quarter[(pub.year,(pub.month-1)//3+1)].extend(values)
    periods = sorted(k for k,v in groups_by_quarter.items() if v)
    recent = [v for k in periods[-8:] for v in groups_by_quarter[k]]
    paired_periods = [k for k in periods if any(len(group[0])==3 for group in groups_by_quarter[k])]
    covered = len(periods)>=8 and all(k in paired_periods for k in periods[-8:])
    return dict(asof=asof,days=days,daily=len(issues),superseded=superseded,
                eligible=sum(r['status']=='eligible' for r in issues),
                skipped=sum(r['status']=='skipped' for r in issues),
                waiting=sum(r['status']=='waiting' for r in issues),issues=issues,
                quarters=len(periods),pairedQuarters=len(paired_periods),pairedInAllRecent8=covered,
                full=report(all_groups),recent8=report(recent) if len(periods)>=8 else None)


def score_archive(rows,meta,store):
    # Read only settled snapshots, one at a time. The rolling transaction
    # feed has a lower bound, so never label an older missing day "zero error".
    asof = meta['last']
    files = daily_files(store)
    result = {}
    for label,days in (('exact',1),('next30',30)):
        def matured(day):
            return date(target(day))+dt.timedelta(days=days-1+30)<=date(asof)
        ready = [d for d in sorted(files) if target(d)>=meta['historyFirst'] and matured(d)]
        def items():
            for d in ready:
                with gzip.open(files[d],'rt',encoding='utf8') as f:
                    item = json.load(f)
                if stamp(publication(item))!=d:
                    raise ValueError('Mismatched archive date')
                yield item
        # Avoid indexing years of contracts before the first published price matures.
        first = target(ready[0]) if ready else asof
        sample = (r for r in rows if first<=r[1]<=asof) if ready else ()
        record = evaluate(items(),sample,asof,days,stream=True)
        record.pop('issues')
        record['waiting'] = sum(not matured(d) for d in files)
        record['historyFirst'] = meta['historyFirst']
        result[label] = record
    return result
