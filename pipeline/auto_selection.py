"""Select each district's default from published, paired forecasts only."""
from collections import defaultdict
from datetime import date,timedelta
from statistics import fmean

from district_selection import BASE

POLICY=dict(days=365,lag=30,minTrades=100,minComplexes=10,minWeeks=8,
            draws=10000,confidence=95,seed=20261219)
VERSION='TabPFN-v2-LightGBM-auto-v6'


def as_date(n):
    return date(n//10000,n//100%100,n%100)


def earlier(n,days):
    return int((as_date(n)-timedelta(days=days)).strftime('%Y%m%d'))


def weekly_interval(weeks):
    """Resample whole contract weeks. Retain transaction weighting in every draw."""
    import numpy as np
    a=np.array([[sum(weeks[w]),len(weeks[w])] for w in sorted(weeks)],dtype=float)
    rng=np.random.default_rng(POLICY['seed'])
    ix=rng.integers(len(a),size=(POLICY['draws'],len(a)))
    totals=a[ix].sum(axis=1)
    tail=(100-POLICY['confidence'])/200
    lo,hi=np.quantile(totals[:,0]/totals[:,1],[tail,1-tail])
    return float(lo),float(hi)


def decide(code,items,prior,asof):
    same=code==BASE
    previous=prior.get('active',BASE) if prior.get('best')==code else BASE
    if previous not in (BASE,code):
        raise ValueError('Invalid last published model')
    a,b=[],[]
    weeks=defaultdict(list)
    complexes=set()
    for day,apt,amount,base,alt in items:
        if min(amount,base,alt)<=0:
            raise ValueError('Nonpositive price in trial')
        a.append(100*abs(amount-base)/amount)
        b.append(100*abs(amount-alt)/amount)
        weeks[as_date(day).isocalendar()[:2]].append(a[-1]-b[-1])
        complexes.add(apt)
    n=len(items)
    enough=(n>=POLICY['minTrades'] and len(complexes)>=POLICY['minComplexes']
            and len(weeks)>=POLICY['minWeeks'])
    active=BASE
    interval=None
    if same:
        reason='identical'
    elif not enough:
        reason='collecting'
    else:
        lo,hi=weekly_interval(weeks)
        interval=[round(lo,7),round(hi,7)]
        if interval[0]>0 and fmean(a)>fmean(b):
            active,reason=code,'candidate'
        elif interval[1]<0 and fmean(a)<fmean(b):
            reason='common'
        else:
            active,reason=previous,'uncertain'
    changed=active!=previous
    last=prior.get('decision',{}).get('lastChange') if prior.get('best')==code else None
    decision=dict(n=n,complexes=len(complexes),weeks=len(weeks),
                  commonMAPE=round(fmean(a),6) if n else None,
                  candidateMAPE=round(fmean(b),6) if n else None,
                  interval=interval,reason=reason,previous=previous,changed=changed,
                  lastChange=asof if changed else last)
    return active,decision


def select_defaults(research,evidence,asof,published):
    """Carry forward state only from a verified publication with the same candidate."""
    if published.get('last',0)>asof:
        raise ValueError('Cannot read selection state from a later publication')
    previous=published['market']['plan'] if published.get('model')==VERSION else {}
    start=earlier(asof,POLICY['days']-1)
    end=earlier(asof,POLICY['lag'])
    eligible=defaultdict(list)
    for gu,code,day,apt,actual,common,candidate in evidence:
        if (start<=day<=end and gu in research and code==research[gu]['best']):
            eligible[gu].append((day,apt,actual,common,candidate))
    plan={}
    for gu,study in research.items():
        active,decision=decide(study['best'],eligible[gu],previous.get(gu,{}),asof)
        plan[gu]=dict(study,active=active,decision=decision)
    summary=dict(POLICY,start=start,end=end,asof=asof,
                 matched=sum(v['decision']['n'] for v in plan.values()),
                 candidates=sorted(g for g,v in plan.items() if v['active']!=BASE),
                 changed=sorted(g for g,v in plan.items() if v['decision']['changed']))
    return plan,summary
