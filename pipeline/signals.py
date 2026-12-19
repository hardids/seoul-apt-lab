"""Build market inputs using information dated strictly before each prediction."""
from bisect import bisect_left
from collections import defaultdict
import datetime as dt
import math
from statistics import median

import numpy as np

from comparable import ordinal

# Compare fixed groups, keeping the original 112 columns for TabPFN.
GROUPS={'J':(0,), 'R':(1,2,3), 'V':(4,5,6), 'W':(7,8,9,10)}


def ymd(date):
    return int(date.strftime('%Y%m%d'))


def earlier(cutoff,days):
    return ymd(dt.date.fromordinal(ordinal(cutoff)-days))


def slice_before(dates,start,end):
    return slice(bisect_left(dates,start),bisect_left(dates,end))


def series(index):
    result={}
    for key,pairs in index.items():
        ordered=sorted(pairs)
        result[key]=([r[0] for r in ordered],[r[1] for r in ordered])
    return result


def typical(lookup,key,start,end):
    if key not in lookup:return None
    dates,prices=lookup[key]
    sample=prices[slice_before(dates,start,end)]
    return median(sample) if sample else None


def rent_key(a):
    # The Seoul rental workbook does not contain dong. Reject ambiguous keys.
    return (a[0],a[2],a[3],a[4])


class Signals:
    def __init__(self,apts,history,rents,macro):
        self.apts=apts
        self.rates=sorted(macro['rates'],key=lambda row:row[1])
        self.weekly=sorted(macro['weekly'],key=lambda row:row[1])
        self.volumes=defaultdict(list)
        sales=defaultdict(list)
        leases=defaultdict(list)
        matches=defaultdict(list)
        for gid,apt in enumerate(apts):
            matches[rent_key(apt)].append(gid)
        for gid,day,area,floor,amount,direct in history:
            if floor<=0 or direct:continue
            sales[(gid,int(area))].append((day,amount/area))
            self.volumes[apts[gid][0]].append(day)
            self.volumes['서울'].append(day)
        for dates in self.volumes.values():dates.sort()
        for gu,name,lot,year,area,day,deposit in rents:
            group=matches.get((gu,name,lot,year))
            if group and len(group)==1:
                leases[(group[0],int(area))].append((day,deposit/area))
        self.sales=series(sales)
        self.leases=series(leases)
        self._district={}
        self._unit={}

    def volume(self,gu,cutoff):
        # Contract dates with a 30-day reporting buffer. Count 30 days vs prior 90.
        days=self.volumes[gu]
        start,split,end=(earlier(cutoff,d) for d in (150,60,30))
        i,j,k=(bisect_left(days,d) for d in (start,split,end))
        return k-j,math.log((k-j+1)/((j-i)/3+1))

    def releases(self,cutoff):
        rates=[r for r in self.rates if r[1]<cutoff]
        weeks=[w for w in self.weekly if w[1]<cutoff]
        if len(rates)<4 or len(weeks)<13:
            raise ValueError('Insufficient release history')
        return rates,weeks

    def regional(self,gu,cutoff):
        key=(gu,cutoff)
        if key not in self._district:
            r,w=self.releases(cutoff)
            rate=r[-1][3]
            count,change=self.volume(gu,cutoff)
            _,city=self.volume('서울',cutoff)
            def growth(g,n):
                return w[-1][2][g]/w[-1-n][2][g]-1
            self._district[key]=(rate,rate-r[-2][3],rate-r[-4][3],count,change,city,
                                 growth(gu,1),growth(gu,4),growth(gu,12),growth('서울',4))
        return self._district[key]

    def ratio(self,gid,area,cutoff):
        key=(gid,int(area))
        idate=(key,cutoff)
        if idate not in self._unit:
            start,end=earlier(cutoff,330),earlier(cutoff,30)
            sale=typical(self.sales,key,start,end)
            rent=typical(self.leases,key,start,end)
            self._unit[idate]=rent/sale if sale and rent else math.nan
        return self._unit[idate]

    def matrix(self,rows):
        # Each row supplies a unique cutoff, never the label or its transaction price.
        return np.array([(self.ratio(i,a,d),*self.regional(self.apts[i][0],d))
                         for i,a,d in rows],dtype=np.float32)

    def summary(self,cutoff):
        rates,weeks=self.releases(cutoff)
        districts={}
        for gu in sorted(self.volumes):
            days=self.volumes[gu]
            if not days:continue
            count,change=self.volume(gu,cutoff)
            w=self.regional(gu,cutoff)
            districts[gu]=dict(volume=count,index=weeks[-1][2][gu],weekPct=round(100*w[6],4),
                               fourWeekPct=round(100*w[7],4))
        return dict(rateMonth=rates[-1][0],ratePublished=rates[-1][1],rate=rates[-1][3],
                    rateId=rates[-1][2],week=weeks[-1][0],weekPublished=weeks[-1][1],
                    volumeFirst=earlier(cutoff,60),volumeLast=earlier(cutoff,31),
                    jeonseFirst=earlier(cutoff,330),districts=districts)


def augment(data,external,groups):
    x,a,y,tr,te=data
    if not groups:return data
    cols=[i for name in groups for i in GROUPS[name]]
    if len(external)!=len(tr)+len(te):
        raise ValueError('Market feature alignment failure')
    add=np.full((len(x),len(cols)),np.nan,dtype=np.float32)
    add[np.r_[tr,te]]=external[:,cols]
    return np.column_stack([x,add]),a,y,tr,te
