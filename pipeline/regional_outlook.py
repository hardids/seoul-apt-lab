"""Two-year regional challenger. The four existing forecasts remain independently usable."""
import json
import math
from pathlib import Path

import numpy as np

from outlook import SCALE
from regional_data import period
from training import before

MODEL = Path(__file__).with_name('regional_model.json')
VERSION = 'regional-24-v1'
EXTRA = 'regional'
MIN_FIT = 8
NAMES = ('depositRatio','ratioChange','unsold','unsoldChange','netFlow','flowChange')


def inputs(data, asof):
    """Read only releases with two complete months of allowance after month-end."""
    names=data['names']
    month=period(asof)
    def column(key,lag):
        v=np.asarray(data[key][period(asof,lag)],dtype=float)
        if v.shape!=((len(names),2) if key=='flow' else (len(names),)) or not np.isfinite(v).all():
            raise ValueError('Incomplete district series')
        return v
    v,w=column('ratio',3),column('ratio',15)
    u,a=column('stock',3),column('stock',15)
    flows=np.stack([column('flow',j) for j in range(3,15)])
    if (min(u.min(),a.min())<0 or flows.min()<=0 or min(v.min(),w.min())<10
            or max(v.max(),w.max())>110):
        raise ValueError('Invalid regional series')
    full,half=flows.sum(axis=0),flows[:6].sum(axis=0)
    def net(b):
        return (b[...,0]-b[...,1])/b.sum(axis=-1)
    def vector(ratio,prior,stock,old,year,six):
        return np.stack([ratio,ratio-prior,np.log1p(stock),np.log1p(stock)-np.log1p(old),
                         net(year),net(six)-net(year)],axis=-1)
    local=vector(v,w,u,a,full,half)
    city=vector(v.mean(),w.mean(),u.sum(),a.sum(),full.sum(axis=0),half.sum(axis=0))
    details={g:dict(month=int(month),ratio=round(float(v[i]),2),unsold=int(u[i]),
                    net=int(full[i,0]-full[i,1])) for i,g in enumerate(names)}
    return city,local-local.mean(axis=0),details


def predict(model, x, city, local, drift, pressure):
    """Common log path and within-Seoul deviations using the same scaling as in replay."""
    trend=model['city']
    z=np.clip((np.r_[x,city]-trend['mean'])/trend['sd'],-2,2)
    metro=drift+trend['intercept']+float(z @ trend['coef'])-pressure
    cross=model['local']
    differences=np.clip(local/cross['sd'],-2,2) @ cross['coef']
    return metro,np.clip(differences-differences.mean(),-.035,.035)


def better(stats, challenger, refs, margin):
    return all(stats['mape'][challenger]<=stats['mape'][r]-margin and
               stats['quarterly'][challenger]<stats['quarterly'][r] for r in refs)


def approved(record, margin):
    if record['all']['n']<200 or record['recent']['quarters']<8:
        return False
    return all(better(record[k],EXTRA,('previous','incumbent'),margin) for k in ('all','recent'))


def improves(validation):
    return all(row['selected']<row['previous'] and row['eligibleOnly']<row['fixed']
               for key in ('full','recent') for row in (validation[key]['mape'],validation[key]['quarterly']))


def apply_regional(period24, data, asof, x, drift, pressure, codes, margin, minimum):
    """Attach the fifth multiplier only where historical evidence supports deployment."""
    model=json.loads(MODEL.read_text(encoding='utf8'))
    if (model['version']!=VERSION or model['asof']>asof or model['through']>before(asof,30)
            or model['names']!=sorted(period24['districts']) or model['variables']!=list(NAMES)):
        raise ValueError('Regional model dates or schema mismatch')
    if (not model['accepted'] or not improves(model['validation'])
            or data.get('names')!=model['names']):
        return
    try:
        city,local,details=inputs(data,asof)
    except (KeyError,ValueError,TypeError):
        return
    metro,delta=predict(model,x,city,local,drift,pressure)
    period24['replay']=model['replay']
    period24['regional']=dict(month=int(period(asof)),version=VERSION,active=0)
    for i,gu in enumerate(model['names']):
        score=model['districts'][gu]
        if not approved(score,margin):
            continue
        rule=period24['districts'][gu]
        code=rule['active']
        if rule['source']=='history' and code!=score['reference']:
            continue
        paired=rule['forward'].get('paired',{})
        if rule['source']=='forward':
            # Keep an established prospective winner unless it loses on matched prices.
            apply=(paired.get('quarters',0)>=minimum[0] and paired['n']>=minimum[1]
                   and better(paired,EXTRA,(code,'district'),margin))
        else:
            apply=rule['source']=='history'
        rule['codes']=[*codes,EXTRA]
        base=math.log(rule['pivots'][0]/SCALE)
        rule['pivots'].append(round(SCALE*math.exp((base+metro)/2+float(delta[i]))))
        rule['regional']=dict(**details[gu],previous=code,recent=score['recent'])
        for k in ('mape','quarterly'):
            rule['history'][k][EXTRA]=score['all'][k][EXTRA]
        if apply:
            rule['active']=EXTRA
            rule['error80']=model['error80']
            period24['regional']['active']+=1
