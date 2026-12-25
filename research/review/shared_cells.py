"""Compare time windows within the same complexes and identical area/floor cells."""
import argparse
from bisect import bisect_left
import gzip
import json
from pathlib import Path
from statistics import median
import math

from anchor import periods, buckets, paired, date, shift, stamp, tc
from audit import DATA


def summary(pairs):
    if not pairs:
        return dict(n=0,atOrigin=None,prior=None)
    a,b = zip(*pairs)
    return dict(n=len(pairs),atOrigin=100*math.expm1(median(a)),prior=100*math.expm1(median(b)))


def overlap(sales,panel):
    days = [r[1] for r in sales]
    def window(lo,hi):
        return buckets(sales[bisect_left(days,lo):bisect_left(days,hi)])
    result = []
    for info in panel['rows'][-27:]:
        t = info['t']
        def border(m):
            return stamp(shift(date(t),m))
        start,stop,left,right = periods(t)
        a,b = window(t,border(3)),window(border(24),border(27))
        c,d = window(start,stop),window(left,right)
        same_apt,same_cell = [],[]
        for key in sorted(a.keys()&b.keys()&c.keys()&d.keys()):
            x,n = paired(b[key],a[key])
            y,m = paired(d[key],c[key])
            if not (n and m):
                continue
            same_apt.append((x,y))
            common = a[key].keys()&b[key].keys()&c[key].keys()&d[key].keys()
            if common:
                def growth(after,before):
                    return median(math.log(after[key][j][0]/before[key][j][0]) for j in common)
                same_cell.append((growth(b,a),growth(d,c)))
        result.append(dict(t=t,complexes=summary(same_apt),cells=summary(same_cell)))
    return result


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('sales','bundle','output'):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    raw = json.load(gzip.open(args.bundle))
    sales = tc.transactions(args.sales,raw['apts'])
    table = overlap(sales,json.loads(DATA.read_text(encoding='utf8')))
    with args.output.open('x',encoding='utf8') as f:
        json.dump(table,f,allow_nan=False,indent=1)
    print(table[-8])
