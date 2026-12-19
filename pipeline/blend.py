"""TabPFN v2 and LightGBM price ensemble for the daily Seoul map."""
import hashlib
import os
from pathlib import Path
import time
import warnings

import numpy as np

from comparable import inputs,predict,training_weights
from training import FIT_DAYS,RECENT_DAYS,before
from signals import augment
from district_selection import BASE,CODES

# Verify the exact public Prior Labs v2 regression checkpoint before opening it.
# No remote inference, no transaction uploads. See tabpfn-LICENSE.txt.
NAME='tabpfn-v2-regressor.ckpt'
REVISION='02a44705ff7790b50cded404bc59adb94da456a1'
CHECKSUM='2ab5a07d5c41dfe6db9aa7ae106fc6de898326c2765be66505a07e2868c10736'
URL=f'https://huggingface.co/Prior-Labs/TabPFN-v2-reg/resolve/{REVISION}/{NAME}'
MARKET_GROUPS=BASE
WEIGHT=20
CONTEXT=800
RECENT_POOL=8000
CONTEXT_WEIGHTS=(.5,.3,.2)
BATCH=512
# Area, floor band, trend over 1 and 3 months, recent normalized price,
# age/count of comparisons and price differences relative to the anchor.
FEATURES=[0,1,6,7,10,14,15,83,92,97,98,101]


def checkpoint():
    return Path(os.environ.get('TABPFN_DIR','.weights'))/NAME


def verified(path):
    with path.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=CHECKSUM:
            raise ValueError('TabPFN checkpoint did not pass verification')
    return path.resolve()


def download():
    import requests
    path=checkpoint()
    if path.exists():
        return verified(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.part')
    for delay in (5,20,0):
        try:
            with requests.get(URL,stream=True,timeout=(15,90)) as response:
                response.raise_for_status()
                with tmp.open('wb') as out:
                    for part in response.iter_content(1024*1024):
                        out.write(part)
            verified(tmp)
            tmp.replace(path)
            return path.resolve()
        except (OSError,ValueError,requests.RequestException) as error:
            tmp.unlink(missing_ok=True)
            if not delay:
                raise RuntimeError('TabPFN weight download failed') from error
            time.sleep(delay)


def context(pool):
    if len(pool)<CONTEXT:
        raise ValueError('Insufficient TabPFN history')
    return pool[np.linspace(0,len(pool)-1,CONTEXT,dtype=int)]


def contexts(train,recent):
    """Disjoint time strata, newest first. The first reproduces v6 sampling."""
    if not RECENT_POOL+CONTEXT<=recent<=len(train)-CONTEXT or np.any(np.diff(train)<=0):
        raise ValueError('Invalid or incomplete training strata')
    return (context(train[-RECENT_POOL:]),context(train[-recent:-RECENT_POOL]),context(train[:-recent]))


def tab_prices(x,anchor,y,train,targets,*,recent=None):
    samples=(context(train[-RECENT_POOL:]),) if recent is None else contexts(train,recent)
    weights=(1.,) if recent is None else CONTEXT_WEIGHTS
    path=verified(checkpoint())
    import torch
    from tabpfn import TabPFNRegressor
    torch.set_num_threads(min(4,os.cpu_count() or 1))
    selected=x[:,FEATURES]
    adjustment=np.zeros(len(targets))
    for sample,weight in zip(samples,weights,strict=True):
        estimator=TabPFNRegressor(model_path=path,n_estimators=1,device='cpu',
                                  fit_mode='fit_with_cache',random_state=42)
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore',message='Running on CPU with more than 200 samples.*')
            estimator.fit(selected[sample],np.clip(y[sample],-.22,.22))
        for i in range(0,len(targets),BATCH):
            sub=targets[i:i+BATCH]
            values=estimator.predict(selected[sub],output_type='median')
            if values.shape!=(len(sub),) or not np.isfinite(values).all():
                raise ValueError('Invalid TabPFN output')
            adjustment[i:i+len(sub)]+=weight*values
        del estimator
    return np.rint(np.exp(anchor[targets]+np.clip(adjustment,-.28,.28))).astype(int)


def combine(light,tab):
    if light.shape!=tab.shape or not ((light>0)&(tab>0)).all():
        raise ValueError('Missing or invalid component forecast')
    return ((100-WEIGHT)*light+WEIGHT*tab+50)//100


def district_prices(data,external,districts,plan,compare,weights=None):
    """Fit on Seoul-wide rows as in the benchmark. Route only the requested outputs."""
    if len(districts)!=len(data[4]):
        raise ValueError('Mismatched districts and predictions')
    base=predict(*augment(data,external,BASE),weights=weights)
    active=base.copy()
    trial=base.copy()
    requested={plan[g]['active'] for g in set(districts)}
    if not compare:
        requested.update(plan[g]['best'] for g in set(districts))
    if not requested.issubset(CODES):
        raise ValueError('Unknown indicator group')
    for code in sorted(requested-{BASE}):
        candidate=predict(*augment(data,external,code),weights=weights)
        for dest,field in ((active,'active'),(trial,'best')):
            if compare and field=='best':continue
            mask=np.array([plan[g][field]==code for g in districts],dtype=bool)
            dest[mask]=candidate[mask]
    return active,base,trial


def ensemble(apts,history,requested,cutoff,signals,plan,compare=False,*,baseline=False):
    if baseline and not compare:
        raise ValueError('The one-year baseline is for validation only')
    start=time.perf_counter()
    rows,dates=[],[]
    days=RECENT_DAYS if baseline else FIT_DAYS
    data=inputs(apts,history,requested,cutoff,market_rows=rows,fit_days=days,training_dates=dates)
    recent=len(dates)-int(np.searchsorted(dates,before(cutoff,RECENT_DAYS)))
    weights=None if baseline else training_weights(dates,cutoff)
    districts=[apts[i][0] for i,_,_ in requested]
    external=signals.matrix(rows)
    prepared=time.perf_counter()
    light,uniform,trial=district_prices(data,external,districts,plan,compare,weights)
    extra_light=predict(*data,weights=weights) if compare else trial
    fitted=time.perf_counter()
    tab=tab_prices(*data,recent=None if baseline else recent)
    finished=time.perf_counter()
    prices=combine(light,tab)
    # Both paired forecasts use the same frozen TabPFN output as the displayed price.
    extra=combine(extra_light,tab)
    stats=dict(days=days,first=before(cutoff,days),last=before(cutoff,1),trained=len(dates),
               recent=recent,older=len(dates)-recent,tabSamples=CONTEXT*(1 if baseline else len(CONTEXT_WEIGHTS)),
               seconds=round(finished-start,2),lightSeconds=round(fitted-prepared,2),tabSeconds=round(finished-fitted,2))
    print(f'Cutoff {cutoff}: {len(light)} LightGBM + {len(tab)} TabPFN predictions, {stats}',flush=True)
    return (prices.tolist(),light.tolist(),tab.tolist(),stats,
            combine(uniform,tab).tolist(),extra.tolist())


if __name__=='__main__':
    print('Verified TabPFN v2 regression model',download())
