"""One as-published issue per Friday in Korea. Standard library only."""
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import gzip
import json
from math import isclose, isfinite
from pathlib import Path
from statistics import mean
import sys

from forecast_log import metrics, KST
from reader_report import compare, date as parse_day, number
from search_pages import SEOUL
import weekly_notes

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / 'forecasts' / 'weekly'
DAYS = 56
LAG = 30
MIN_TRADES = 20
MIN_CHECKS = 10
DAY = timedelta(days=1)


def friday(day):
    return day - timedelta(days=(day.weekday()-4) % 7)


def change(new, old):
    if not (new > 0 and old > 0 and isfinite(new) and isfinite(old)):
        raise ValueError('Invalid REB price index')
    pct = (Decimal(str(new)) / Decimal(str(old)) - 1) * 100
    return float(pct.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)) or 0.0


def regional_index(meta, macro):
    market = meta['market']
    rows = [r for r in macro['weekly'] if r[1] <= meta['last']]
    if (len(rows) < 9 or market['report'] != macro['report']
            or list(rows[-1][:2]) != [market['week'], market['weekPublished']]
            or any(a[0] >= b[0] or a[1] >= b[1] for a, b in zip(rows[-9:], rows[-8:]))
            or any(r[1] < r[0] or set(r[2]) != set(SEOUL) | {'서울'} or
                   not all(isfinite(v) and v > 0 for v in r[2].values()) for r in rows[-9:])):
        raise ValueError('Weekly release does not match this publication')
    end = parse_day(rows[-1][0])
    earlier = next((v for d, _, v in rows[-9:] if parse_day(d) == end - 28*DAY), None)
    result = {}
    for gu in ['서울', *SEOUL]:
        price = rows[-1][2][gu]
        latest = market['districts'][gu]
        delta = price / rows[-2][2][gu] - 1
        if price != latest['index'] or not isclose(delta*100, latest['weekPct'], abs_tol=.000051):
            raise ValueError('District and index file differ')
        result[gu] = dict(now=change(price, rows[-2][2][gu]),
                          prior=change(rows[-2][2][gu], rows[-3][2][gu]),
                          four=change(price, earlier[gu]) if earlier else None)
    history = [dict(start=parse_day(a[0]).isoformat(), end=parse_day(b[0]).isoformat(),
                    pct=change(b[2]['서울'], a[2]['서울']))
               for a, b in zip(rows[-9:], rows[-8:])]
    return result, history


def periods(asof):
    stop = asof - LAG*DAY
    split = stop - (DAYS-1)*DAY
    return split - DAYS*DAY, split, stop


def breakdown(rows, bounds, apts, local):
    """Decompose mean ticket into mean area and aggregate won/sqm, symmetrically."""
    first, split, end = map(number, bounds)
    sample = [r for r in rows if first <= r[1] <= end and not r[6] and r[3] >= 1]
    parts = [[r for r in sample if (r[1] >= split) == later] for later in (False, True)]
    counts = [len(p) for p in parts]
    result = dict(n=counts)
    if min(counts) < MIN_TRADES:
        return result
    if any(r[2] <= 0 or r[4] <= 0 for r in sample):
        raise ValueError('Non-positive area or price')
    area = [mean(r[2] for r in p) for p in parts]
    price = [mean(r[4] for r in p) for p in parts]
    unit = [v/a for v, a in zip(price, area)]
    size_effect = (area[1]-area[0])*mean(unit)
    unit_effect = (unit[1]-unit[0])*mean(area)
    if not isclose(price[1]-price[0], size_effect+unit_effect, abs_tol=1e-6):
        raise ValueError('Failed price reconciliation')
    pairs = compare(sample, first, split, end)
    result.update(area=[round(a, 2) for a in area], price=list(map(round, price)),
                  perSqm=list(map(round, unit)), sizeEffect=round(size_effect),
                  unitEffect=round(unit_effect), delta=round(price[1]-price[0]),
                  pct=change(price[1], price[0]), paired=pairs['count'],
                  matched=None if pairs['matched'] is None else round(pairs['matched'], 2),
                  covered=pairs['covered'])
    if local:
        by_dong = [Counter(apts[r[0]][1] for r in part) for part in parts]
        # Largest absolute share shift, regardless of price. No case selection by price.
        shifts = [(b/counts[1]-a/counts[0], d, a, b)
                  for d, a in by_dong[0].items() if a >= 5 and (b := by_dong[1][d]) >= 5]
        if shifts:
            shift, name, a, b = min(shifts, key=lambda t: (-abs(t[0]), t[1]))
            if abs(shift) >= .01:
                result['share'] = dict(name=name, n=[a, b])
                # A separate two-group decomposition. The location and area
                # effects overlap, so never add them to one another.
                if min(counts[0]-a, counts[1]-b) >= 5:
                    gaps = []
                    for part in parts:
                        here = [r[4] for r in part if apts[r[0]][1] == name]
                        rest = [r[4] for r in part if apts[r[0]][1] != name]
                        gaps.append(mean(here)-mean(rest))
                    result['share'].update(gap=round(mean(gaps)), effect=round(shift*mean(gaps)))
    return result


def scored(pairs, eligible):
    stats = metrics([(r[4], pred) for r, pred in pairs])
    stats.update(eligible=eligible, direct=sum(r[6] for r, _ in pairs),
                 complexes=len({r[0] for r, _ in pairs}))
    if stats['n'] > eligible:
        raise ValueError('Overlapping validation records')
    if pairs:
        stats['over'] = sum(p > r[4] for r, p in pairs)
        stats['under'] = sum(p < r[4] for r, p in pairs)
    return stats


def evaluate(data, asof):
    """Use only forecasts actually available strictly before the contract date."""
    live, audit = data['live'], data['audit']
    original = data['meta']['forward']
    if audit['summary'] != original:
        raise ValueError('Forward report mismatch')
    first = original['first']
    start = max(parse_day(first)+DAY, parse_day(data['meta']['first'])) if first else asof+DAY
    matched = {}
    times = {int(k): v for k, v in audit['publications'].items()}
    days = sorted(times)
    for idx, posted, price in audit['matches']:
        if idx in matched or not 0 <= idx < len(live) or price <= 0 or not isfinite(price):
            raise ValueError('Invalid match')
        row = live[idx]
        pos = bisect_left(days, row[1]+20000000)
        stamp = datetime.fromisoformat(times[posted])
        if (not pos or days[pos-1] != posted or not stamp.tzinfo or
                int(stamp.astimezone(KST).strftime('%Y%m%d')) != posted or
                row[3] < 1 or not first <= posted < row[1]+20000000 <= int(asof.strftime('%Y%m%d'))):
            raise ValueError('Forecast was not published before sale')
        matched[idx] = price
    def window(begin, end, brokerage=False):
        lo = number(max(start, begin))
        hi = number(end)
        records = [(i, r) for i, r in enumerate(live) if lo <= r[1] <= hi and (not brokerage or not r[6])]
        stats = scored([(r, matched[i]) for i, r in records if i in matched], len(records))
        return dict(start=begin.isoformat(), end=end.isoformat(), **stats)
    total = window(start, asof)
    if (any(total[k] != original[k] for k in ('n', 'eligible', 'direct', 'mae', 'mape', 'within10', 'within5')
            if k in total or k in original) or total['complexes'] != original['matchedComplexes']
            or total['n'] + original['unmatched'] != total['eligible']):
        raise ValueError('Pre-contract results do not reconcile')
    district = defaultdict(list)
    for idx, price in matched.items():
        row = live[idx]
        district[data['apts'][row[0]][0]].append((row, price))
    eligible = Counter(data['apts'][r[0]][0] for r in live if number(start) <= r[1] <= number(asof))
    return dict(total=total, recent=window(asof-7*DAY, asof-DAY),
                byDistrict={g: scored(district[g], eligible[g]) for g in SEOUL},
                settled=window(asof-(LAG+27)*DAY, asof-LAG*DAY),
                brokers=window(start, asof, True))


def issue(data, macro, *, notes=weekly_notes.collect):
    meta, apts, live = data['meta'], data['apts'], data['live']
    day = parse_day(meta['last'])
    bounds = periods(day)
    groups = defaultdict(list)
    for row in live:
        if (not 0 <= row[0] < len(apts) or not meta['first'] <= row[1]+20000000 <= meta['last']
                or row[2] <= 0 or row[4] <= 0 or row[6] not in (0, 1)):
            raise ValueError('Invalid weekly transaction')
        groups[apts[row[0]][0]].append(row)
    if (len(live) != meta['total'] or set(groups) != set(SEOUL)
            or {g: len(rows) for g, rows in groups.items()} != meta['counts']
            or parse_day(meta['first']) > bounds[0] or parse_day(meta['latest']) > day
            or max(r[1] for r in live)+20000000 != meta['latest']):
        raise ValueError('Incomplete weekly sample')
    values, history = regional_index(meta, macro)
    for gu in values:
        values[gu]['sales'] = breakdown(live if gu == '서울' else groups[gu], bounds, apts, gu != '서울')
    if any(sum(values[g]['sales']['n'][i] for g in SEOUL) != values['서울']['sales']['n'][i]
           for i in (0, 1)):
        raise ValueError('Incomplete district breakdown')
    ref = history[-1]['end']
    published = parse_day(meta['market']['weekPublished']).isoformat()
    checks = evaluate(data, day)
    validation = meta['validation']
    rates = {k: meta['componentMAPE'][k] for k in ('lightGBM', 'tabPFN', 'blend')}
    if (not 0 < validation[0] <= validation[1] < meta['last'] or meta['score'][0] <= 0
            or not all(isfinite(v) and v >= 0 for v in rates.values())):
        raise ValueError('Invalid historical comparison')
    checks['holdout'] = dict(start=parse_day(validation[0]).isoformat(),
                             end=parse_day(validation[1]).isoformat(), n=meta['score'][0], **rates)
    details = notes(ref, published, apts, {g: values[g]['now'] for g in SEOUL})
    if details:
        places = weekly_notes.known_places(apts)
        if (type(details.get('seq')) is not int or not 0 < details['seq'] < 10**10 or
                details.get('ref') != ref or details.get('published') != published or
                any(g not in SEOUL or not 1 <= len(d['dongs']) <= 4 or
                    not set(d['dongs']).issubset(places[g]) or
                    d['kind'] not in ('', *weekly_notes.KINDS) for g, d in details['places'].items())):
            raise ValueError('Unverified bulletin places')
    return dict(schema=1, friday=friday(day).isoformat(), asof=day.isoformat(),
                run=meta['run'], attempt=meta['attempt'], indexDate=ref, published=published,
                history=history, values=values, periods=[d.isoformat() for d in bounds],
                notes=details, checks=checks)


def encode(item):
    return json.dumps(item, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2)+'\n'


def load(path):
    return json.loads(path.read_text(encoding='utf8'))


def recorded(directory, asof):
    items = []
    for file in sorted(directory.glob('*.json'), reverse=True):
        key = date.fromisoformat(file.stem)
        if key > asof:
            raise ValueError('Refusing to roll back the latest issue')
        item = load(file)
        if (item['schema'] != 1 or item['friday'] != file.stem or
                friday(date.fromisoformat(item['asof'])) != key or
                date.fromisoformat(item['asof']) > asof or
                set(item['values']) != set(SEOUL) | {'서울'}):
            raise ValueError('Inconsistent archived issue')
        items.append(item)
    return items


def editions(data, macro, directory=ARCHIVE, *, notes=weekly_notes.collect):
    day = parse_day(data['meta']['last'])
    items = recorded(directory, day)
    if not items or items[0]['friday'] != friday(day).isoformat():
        try:
            candidate = issue(data, macro, notes=notes)
        except (ValueError, KeyError, TypeError, IndexError, ArithmeticError) as exc:
            if not items:
                raise
            # Do not lose verified daily forecasts to a failed weekly check.
            # The record job will refuse to archive this as a new issue.
            print('::warning::Weekly analysis deferred. Keeping', items[0]['asof'], type(exc).__name__)
        else:
            items.insert(0, candidate)
    return items


def archive(item, data, macro, directory=ARCHIVE):
    """Write a new week once. Never replace a previous day's public numbers."""
    day = parse_day(data['meta']['last'])
    key = friday(day).isoformat()
    path = directory / (key+'.json')
    if path.exists():
        if load(path) != item:
            raise ValueError('Cannot overwrite a published issue')
        return path
    if item['friday'] != key or item['asof'] != day.isoformat():
        raise ValueError('This issue is stale or was deferred')
    if item != issue(data, macro, notes=lambda *_: item['notes']):
        raise ValueError('Published issue does not match release')
    directory.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf8', newline='\n') as file:
        file.write(encode(item))
    return path


if __name__ == '__main__':
    # Inputs are the publicly served issue, transactions and market series for one release.
    _, public, bundle, series = sys.argv
    with gzip.open(bundle, 'rt', encoding='utf8') as src:
        print('Verified weekly issue:', archive(load(Path(public)), json.load(src), load(Path(series))))
