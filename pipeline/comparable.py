"""Predict price relative to earlier sales. All history lookups use strict cutoffs."""
import datetime as dt
import warnings

import numpy as np

from training import COMPARABLE_DAYS, FIT_DAYS, MONTH_BUFFER, OLDER_WEIGHT, RECENT_DAYS, before


def ordinal(date):
    return dt.date(date//10000, date//100%100, date%100).toordinal()


def month_no(date):
    return date//10000*12 + date//100%100


def codes(values):
    lookup = {v:i for i,v in enumerate(sorted(set(values)))}
    return np.array([lookup[v] for v in values],dtype='int64')


def prior(group, days, cuts, n, limit):
    """Positions of up to n earlier sales in the group, most recent first."""
    keys = group*1000000 + days
    order = np.argsort(keys, kind='stable')
    pos = np.searchsorted(keys[order],group*1000000+cuts)
    positions = pos[:,None]-1-np.arange(n)
    idx = order[np.maximum(0,positions)]
    elapsed = cuts[:,None]-days[idx]
    ok = (positions>=0)&(elapsed>0)&(elapsed<=limit)&(group[:,None]==group[idx])
    return idx,ok


def prices_index(group, gu, days, month, value, limit):
    """Causal repeat-sale index by district. Shrink sparse estimates to city trend."""
    start = month.min()
    mi = month-start
    table = np.zeros((int(mi.max())+1,int(gu.max())+1))
    cuts = np.minimum.reduceat(days,np.r_[0,np.where(mi[1:]!=mi[:-1])[0]+1])
    # Use first day with an observation as exclusive boundary for each month.
    prev,ok = prior(group,days,cuts[np.searchsorted(np.unique(mi),mi)],1,limit)
    prev = prev[:,0]
    for m in range(1,len(table)):
        j = np.flatnonzero((mi==m)&ok[:,0])
        k = prev[j]
        raw = value[j]-value[k]+table[mi[k],gu[k]]
        diff = raw-table[m-1,gu[j]]
        step = np.median(diff) if len(diff)>10 else 0
        step = np.clip(step,-.07,.07)
        table[m] = table[m-1]+step
        for g in np.unique(gu[j]):
            local = np.clip(np.median(diff[gu[j]==g]),-.09,.09)
            count = (gu[j]==g).sum()
            table[m,g] += (local-step)*count/(count+32)
    return table,mi


def design(apts, history, query=(), cutoff=None, limit=COMPARABLE_DAYS):
    """Chronological brokered sales, followed by optional queries. Query prices unused.

    Each historical row is reconstructed at the beginning of its contract month.
    For serving, query rows share an explicit cutoff, excluding that date and later.
    """
    n = len(history)
    if not n or (query and (not cutoff or history[-1][1]>=cutoff)):
        raise ValueError('Inference must follow training')
    rows = history+list(query)
    gid=np.array([r[0] for r in rows],dtype='int64')
    when=np.array([r[1] for r in rows],dtype='int64')
    if not (when[:n-1]<=when[1:n]).all():
        raise ValueError('Training rows must be chronological')
    keys={int(d):ordinal(int(d)) for d in np.unique(when)}
    days=np.array([keys[d] for d in when])
    cuts=days-when%100+1
    if query:
        cuts[n:]=ordinal(cutoff)
        days[n:]=ordinal(cutoff)+50000  # Queries are never comparables, even to one another.
    area=np.array([r[2] for r in rows])
    fl=np.array([r[3] for r in rows])
    band=np.searchsorted([3,9,15],fl)
    year=np.array([a[4] for a in apts])[gid]
    gu=codes([a[0] for a in apts])[gid]
    dong=codes([tuple(a[:2]) for a in apts])[gid]
    sqm=area.astype('int64')
    exact=np.rint(area*10000).astype('int64')
    unit=gid*2000+sqm
    level=.78*np.log(area/84)+np.array([-.055,0,.017,.03])[band]
    amount=np.array([r[4] for r in history]+[1]*len(query))
    # Normalize earlier transactions using their observed floors. For the target
    # only the public four-level band is available. L1 learns the remaining shift.
    floor_adjustment=np.interp(fl,[1,2,3,4,6,10,15,25,50],
                               [-.092,-.05,-.032,-.019,0,.012,.021,.032,.047])
    value=np.log(amount)-.78*np.log(area/84)-floor_adjustment
    table,mi=prices_index(unit[:n],gu[:n],days[:n],month_no(when[:n]),value[:n],limit)
    # Never access a sale-month index when predicting that same month.
    past=np.maximum(0,mi-1)
    reg=np.zeros((len(table),int(gu.max())+1))
    reg[:,:table.shape[1]]=table
    at=np.r_[past,np.full(len(query),len(table)-1,dtype=int)]
    index=reg[at,gu]
    old_index=np.r_[reg[mi,gu[:n]],np.zeros(len(query))]
    features=[area,band,when//10000-year,gu,year,area%1]
    for lag in (1,3,6,12):
        features.append(index-reg[np.maximum(0,at-lag),gu])
    anchors=[]
    rules=[
        (unit,16), (gid*20000000+exact,6), (unit*4+band,6),
        (gid,20), (dong*100+(year//10)%100,18), (dong,24)
    ]
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',RuntimeWarning)
        for key,count in rules:
            # Chunk reductions to bound memory for several hundred thousand sales.
            ref,valid=prior(key,days,cuts,count,limit)
            arrays=[]
            for a in range(0,len(rows),20000):
                sl=slice(a,a+20000)
                j,mask=ref[sl],valid[sl]
                elapsed=cuts[sl,None]-days[j]
                delta=index[sl,None]-old_index[j]
                last=np.where(mask,value[j],np.nan)
                adj=last+delta
                mid=np.nanmedian(adj,axis=1)
                near=np.nanmedian(adj[:,:3],axis=1)
                vals=[near,mid,adj[:,0],np.nanmedian(last,axis=1),
                      np.where(mask[:,0],elapsed[:,0],np.nan),mask.sum(axis=1),
                      np.sum(mask&(elapsed<=90),axis=1),
                      np.nanmedian(np.abs(adj-mid[:,None]),axis=1),
                      np.where(mask[:,0],delta[:,0],np.nan),
                      np.where(mask[:,0],band[j[:,0]],np.nan),
                      np.nanmedian(np.where(mask,band[j],np.nan),axis=1),
                      np.nanmedian(np.where(mask,area[j],np.nan),axis=1)]
                arrays.append(np.column_stack(vals))
            block=np.concatenate(arrays)
            anchors.append(block[:,0])
            features.extend(block.T)
            del ref,valid,arrays
    # Fallback from same nominal m² to the complex, then neighborhood.
    anchor=np.where(np.isfinite(anchors[0]),anchors[0],anchors[3])
    has_complex=np.isfinite(anchor)
    anchor=np.where(has_complex,anchor,anchors[4])
    anchor=np.where(np.isfinite(anchor),anchor,anchors[5])
    anchor=np.where(np.isfinite(anchor),anchor,np.log(80000))
    for i in range(6):
        j=10+12*i
        features.extend([features[j]-anchor,features[j+1]-anchor,features[j+2]-anchor,
                         features[j+3]-anchor,features[j+11]-area])
    x=np.column_stack(features).astype(np.float32)
    return x,anchor+level,np.log(amount)-anchor-level,has_complex


def predict(x,anchor,y,training,targets,rounds=145,*,weights=None):
    import lightgbm as lgb
    # Absolute error in log price downweights unusual deals.
    ds=lgb.Dataset(x[training],label=y[training],weight=weights,categorical_feature=[3])
    model=lgb.train(dict(objective='regression_l1',learning_rate=.055,num_leaves=31,
                         min_data_in_leaf=45,feature_fraction=.85,num_threads=4,verbosity=-1,
                         seed=2,deterministic=True,force_col_wise=True),ds,num_boost_round=rounds)
    residual=model.predict(x[targets],num_threads=4)
    return np.rint(np.exp(anchor[targets]+np.clip(residual,-.7,.7))).astype(int)


def inputs(apts, sales, requested, cutoff, market_rows=None, *, fit_days=FIT_DAYS, training_dates=None):
    """Use earlier comparables for features only. Labels must precede the cutoff."""
    start=before(cutoff,fit_days+COMPARABLE_DAYS+MONTH_BUFFER)
    fit_from=before(cutoff,fit_days)
    history=sorted((r for r in sales if start<=r[1]<cutoff and r[3]>0 and not r[5]),
                   key=lambda r:(r[1],r[0],r[2],r[3],r[4]))
    # Construct a fresh query. Do not pass target amount, day or exact floor to the model.
    queries=[[i,cutoff,a,[2,6,12,18][b],0,0] for i,a,b in requested]
    x,anchor,y,known=design(apts,history,queries,cutoff)
    n=len(history)
    train=np.flatnonzero(known[:n] & np.array([r[1]>=fit_from for r in history]))
    if len(train)<10000 or not known[n:].all():
        raise ValueError('Insufficient prior sales for training or prediction')
    if training_dates is not None:
        training_dates.extend(history[i][1] for i in train)
    if market_rows is not None:
        # Historical comparable rows are evaluated on the first day of their month.
        market_rows.extend((history[i][0],history[i][2],history[i][1]//100*100+1) for i in train)
        market_rows.extend((gid,area,cutoff) for gid,area,_ in requested)
    return x,anchor,y,train,np.arange(n,len(x))


def training_weights(dates,cutoff):
    return np.where(np.asarray(dates)>=before(cutoff,RECENT_DAYS),1.,OLDER_WEIGHT)


def forecast(apts, sales, requested, cutoff):
    dates=[]
    data=inputs(apts,sales,requested,cutoff,training_dates=dates)
    return predict(*data,weights=training_weights(dates,cutoff)).tolist(),len(data[3])
