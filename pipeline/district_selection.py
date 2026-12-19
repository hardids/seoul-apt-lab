"""Compare fixed Seoul-wide models by district on dated, paired predictions."""
from collections import defaultdict
import csv
import json
from pathlib import Path

BASE='RW'
CODES=(BASE,'','J','R','V','W','JR','JV','JW','RV','VW','JRV','JRW','JVW','RVW','JRVW')
MONTHS=(202511,202512,202601,202602,202603,202604,202605,202606,202607,202608,202609,202610)
FILE=Path(__file__).with_name('district_errors.json')


def aggregate(annual,november):
    """Only publish absolute percentage error sums, not individual transactions."""
    ledger=defaultdict(dict)
    for path,month in [(annual,None),(november,202611)]:
        with Path(path).open(encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                date=int(row['day'])
                if month and (row['shown']!='1' or date>20261119):
                    continue
                m=month or int(row['month'])
                if m!=date//100 or (not month and m not in MONTHS):
                    raise ValueError('Unexpected contract month')
                actual=int(row['actual'])
                if actual<=0:raise ValueError('Invalid sale price')
                vals=ledger[row['gu']].setdefault(str(m),[0]+[0.]*len(CODES))
                vals[0]+=1
                for i,k in enumerate(CODES,1):
                    price=int(row[k or 'Blend'])
                    if price<=0:raise ValueError('Invalid prediction')
                    vals[i]+=100*abs(price-actual)/actual
    return dict(codes=list(CODES),districts=dict(sorted(ledger.items())))


def scores(values,months):
    rows=[values[str(m)] for m in months]
    n=sum(r[0] for r in rows)
    return n,{code:sum(r[i] for r in rows)/n for i,code in enumerate(CODES,1)}


def wins(values,months,code):
    i=CODES.index(code)+1
    return sum(values[str(m)][i]<values[str(m)][1] for m in months)


def assess(values):
    early,late=MONTHS[:8],MONTHS[8:]
    n1,a=scores(values,early)
    n2,b=scores(values,late)
    n3,c=scores(values,[202611])
    n,d=scores(values,MONTHS)
    # Ties go to the existing model. Never choose a new winner on the test set.
    pick=min(a,key=a.get)
    best=min(d,key=d.get)
    w1,w2=wins(values,early,pick),wins(values,late,pick)
    stable=(pick!=BASE and w1>=4 and w2>=3 and b[pick]<b[BASE])
    # November is an adoption screen. It cannot measure prospective performance.
    active=pick if stable and pick==best and c[pick]<c[BASE] else BASE
    def pair(count,x,k):return [count,round(x[BASE],6),round(x[k],6)]
    return dict(candidate=pick,best=best,active=active,shortlist=stable,
                wins=[w1,w2],early=pair(n1,a,pick),late=pair(n2,b,pick),
                full=pair(n,d,best),nov=pair(n3,c,pick),bestNov=pair(n3,c,best))


def load_plan(path=FILE):
    ledger=json.loads(path.read_text(encoding='utf-8-sig'))
    if ledger['codes']!=list(CODES) or len(ledger['districts'])!=25:
        raise ValueError('Wrong district or feature set')
    results={gu:assess(values) for gu,values in ledger['districts'].items()}
    if [sum(v[key][0] for v in results.values()) for key in ('early','late','nov')]!=[36027,12401,1784]:
        raise ValueError('Incomplete district benchmark')
    return results


if __name__=='__main__':
    import sys
    if len(sys.argv)==3:
        FILE.write_text(json.dumps(aggregate(*sys.argv[1:]),ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8')
    plan=load_plan()
    for gu,stats in plan.items():
        print(gu,stats['best'] or 'none',stats['active'],stats['full'],stats['nov'])
