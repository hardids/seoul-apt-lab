"""Archive actual published prices. Compare only to snapshots preceding a contract."""
import argparse
import datetime as dt
import gzip
import json
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path
from statistics import mean
import re

KST = dt.timezone(dt.timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / 'forecasts'
VERSION = 'TabPFN-v2-LightGBM-market-v4'
SUPPORTED = {'lgbm-365-band-v1','comparable-lgbm-v2','TabPFN-v2-LightGBM-v3',VERSION}


def ymd(t):
    return int(t.astimezone(KST).strftime('%Y%m%d'))


def floor_band(f):
    return int(f > 3) + int(f > 9) + int(f > 15)


def snapshot(data, published, attempt):
    if not published.tzinfo:
        raise ValueError('timezone required')
    published = published.astimezone(KST).replace(microsecond=0)
    meta = data['meta']
    if (published < dt.datetime.fromisoformat(meta['updated']) or
            ymd(published) < meta['last'] or meta['latest'] > meta['last']):
        raise ValueError('Invalid publication time or future data')
    if not re.fullmatch(r'[0-9]+', meta['run']) or attempt < 1:
        raise ValueError('A verified workflow run is required')
    rows = []
    for idx, units in data['est'].items():
        # Numeric apartment IDs can change between builds, so persist all key fields.
        key = data['apts'][int(idx)]
        prices = sorted([u[0],u[1],*u[5:]] for u in units)
        if (not prices or len({(a,b) for a,b,*_ in prices}) != len(prices)
                or any(a<=0 or b not in range(4) or min(values)<=0 for a,b,*values in prices)):
            raise ValueError('Invalid price table')
        if 'tabPFN' in meta:
            weight=meta['tabPFN']['weight']
            if any(len(u)!=5 or u[2]!=((100-weight)*u[3]+weight*u[4]+50)//100 for u in prices):
                raise ValueError('Blend differs from its published components')
        rows.append([key,prices])
    if len(rows) != meta['estimates'] or len({tuple(k) for k,p in rows}) != len(rows):
        raise ValueError('Unexpected number of apartment keys')
    if meta.get('model',VERSION)!=VERSION:
        raise ValueError('Unexpected model version')
    return dict(version=VERSION,market=meta.get('market'),tabPFN=meta.get('tabPFN'),run=meta['run'],attempt=attempt,
                published=published.isoformat(),collected=meta['updated'],
                end=meta['last'],count=sum(len(u) for _,u in rows),rows=sorted(rows))


def write_snapshot(item, store=STORE):
    t = dt.datetime.fromisoformat(item['published']).astimezone(KST)
    path = store/t.strftime('%Y/%m')/f"{t:%Y%m%d-%H%M%S}-{item['run']}-{item['attempt']}.json.gz"
    path.parent.mkdir(parents=True,exist_ok=True)
    payload = json.dumps(item,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
    with path.open('xb') as f:
        f.write(gzip.compress(payload, compresslevel=6, mtime=0))
    print('Archived',path.name,len(item['rows']),'complexes,',item['count'],'predictions')
    return path


def save_published(bundle, status, published, attempt, store=STORE):
    with gzip.open(bundle,'rt',encoding='utf8') as fh:
        data=json.load(fh)
    verified=json.loads(status.read_text(encoding='utf8'))
    if data['meta'] != verified or str(verified.get('attempt',1)) != str(attempt):
        raise ValueError('Published prices and deployment metadata differ')
    return write_snapshot(snapshot(data,published,attempt),store)


def daily_files(store):
    # All versions are retained. The last confirmed publication per Korean day wins.
    files={}
    for path in sorted(store.glob('*/*/*.json.gz')):
        if not re.fullmatch(r'\d{8}-\d{6}-\d+-\d+\.json\.gz',path.name):
            raise ValueError('Malformed snapshot filename')
        files[int(path.name[:8])]=path
    return files


def read_prices(path):
    with gzip.open(path,'rt',encoding='utf8') as f:
        item=json.load(f)
    pub=dt.datetime.fromisoformat(item['published']).astimezone(KST)
    expected=f"{pub:%Y%m%d-%H%M%S}-{item['run']}-{item['attempt']}.json.gz"
    if (path.name != expected or item['end']>ymd(pub) or item['version'] not in SUPPORTED
        or dt.datetime.fromisoformat(item['collected'])>pub):
        raise ValueError('Invalid snapshot metadata')
    # Previous publications have three fields. New rows also keep both inputs.
    lookup={(tuple(key),area,band):price for key,units in item['rows'] for area,band,price,*_ in units}
    if len(lookup)!=item['count']:
        raise ValueError('Incomplete forecast snapshot')
    return lookup, item['published']


def metrics(pairs):
    if not pairs:
        return {'n':0}
    errors=[abs(actual-pred) for actual,pred in pairs]
    rates=[error/actual for error,(actual,_) in zip(errors,pairs)]
    return dict(n=len(pairs),mae=round(mean(errors),2),mape=round(mean(rates)*100,3),
                within5=sum(r<=.05 for r in rates),within10=sum(r<=.10 for r in rates))


def evaluate(apts, live, store=STORE):
    """Rebuild from active sales, preserving repeat sales and removing cancellations.

    live is in build.py's full-date format. Match indices refer to the same live
    rows in prices.bin, so no mutable ID is ever joined between two dates.
    """
    files=daily_files(store)
    dates=sorted(files)
    batches=defaultdict(list)
    for index,(_,date,*_) in enumerate(live):
        pos=bisect_left(dates,date)-1
        if pos>=0:
            batches[dates[pos]].append(index)
    results=[]
    eligible=defaultdict(int)
    by_id=defaultdict(list)
    used={}
    missing=0
    for day,indices in batches.items():
        lookup,stamp=read_prices(files[day])
        used[day]=stamp
        for idx in indices:
            aid,date,area,floor,actual,direct=live[idx]
            eligible[aid]+=1
            price=lookup.get((tuple(apts[aid]),area,floor_band(floor))) if floor>=1 else None
            if price is None:
                missing+=1
                continue
            results.append([idx,day,price])
            by_id[aid].append((actual,price))
        del lookup
    results.sort()
    per_apt={str(i):dict(eligible=n,**metrics(by_id[i])) for i,n in eligible.items()}
    pairs=[(live[idx][4],p) for idx,_,p in results]
    summary=dict(first=dates[0] if dates else None,last=dates[-1] if dates else None,
                 days=len(dates),matchedComplexes=sum(bool(s['n']) for s in per_apt.values()),
                 eligible=sum(eligible.values()),unmatched=missing,
                 direct=sum(live[idx][5] for idx,_,_ in results),**metrics(pairs))
    return dict(summary=summary,apartments=per_apt,matches=results,publications=used)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('bundle',type=Path)
    parser.add_argument('status',type=Path)
    parser.add_argument('--attempt',type=int,required=True)
    parser.add_argument('--published',type=dt.datetime.fromisoformat)
    args=parser.parse_args()
    save_published(args.bundle,args.status,args.published or dt.datetime.now(KST),args.attempt)

