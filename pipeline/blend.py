"""TabPFN v2 and LightGBM price ensemble for the daily Seoul map."""
import hashlib
import os
from pathlib import Path
import time
import warnings

import numpy as np

from comparable import inputs,predict
from signals import augment

# Verify the exact public Prior Labs v2 regression checkpoint before opening it.
# No remote inference, no transaction uploads. See tabpfn-LICENSE.txt.
NAME='tabpfn-v2-regressor.ckpt'
REVISION='02a44705ff7790b50cded404bc59adb94da456a1'
CHECKSUM='2ab5a07d5c41dfe6db9aa7ae106fc6de898326c2765be66505a07e2868c10736'
URL=f'https://huggingface.co/Prior-Labs/TabPFN-v2-reg/resolve/{REVISION}/{NAME}'
MARKET_GROUPS='RW'
WEIGHT=20
CONTEXT=800
POOL=8000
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


def context(train):
    # train is strictly chronological, with all targets excluded.
    pool=train[-POOL:]
    if len(pool)<CONTEXT:
        raise ValueError('Insufficient TabPFN history')
    return pool[np.linspace(0,len(pool)-1,CONTEXT,dtype=int)]


def tab_prices(x,anchor,y,train,targets):
    path=verified(checkpoint())
    import torch
    from tabpfn import TabPFNRegressor
    torch.set_num_threads(min(4,os.cpu_count() or 1))
    estimator=TabPFNRegressor(model_path=path,n_estimators=1,device='cpu',
                              fit_mode='fit_with_cache',random_state=42)
    sample=context(train)
    selected=x[:,FEATURES]
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='Running on CPU with more than 200 samples.*')
        estimator.fit(selected[sample],np.clip(y[sample],-.22,.22))
    parts=[]
    for i in range(0,len(targets),BATCH):
        sub=targets[i:i+BATCH]
        parts.append(estimator.predict(selected[sub],output_type='median'))
    adjustment=np.concatenate(parts)
    if adjustment.shape!=(len(targets),) or not np.isfinite(adjustment).all():
        raise ValueError('Invalid TabPFN output')
    return np.rint(np.exp(anchor[targets]+np.clip(adjustment,-.28,.28))).astype(int)


def combine(light,tab):
    if light.shape!=tab.shape or not ((light>0)&(tab>0)).all():
        raise ValueError('Missing or invalid component forecast')
    return ((100-WEIGHT)*light+WEIGHT*tab+50)//100


def ensemble(apts,history,requested,cutoff,signals,compare=False):
    rows=[]
    data=inputs(apts,history,requested,cutoff,market_rows=rows)
    enriched=augment(data,signals.matrix(rows),MARKET_GROUPS)
    light=predict(*enriched)
    tab=tab_prices(*data)
    prices=combine(light,tab)
    reference=combine(predict(*data),tab).tolist() if compare else None
    print(f'Cutoff {cutoff}: {len(light)} LightGBM + {len(tab)} TabPFN predictions',flush=True)
    return prices.tolist(),light.tolist(),tab.tolist(),len(data[3]),reference


if __name__=='__main__':
    print('Verified TabPFN v2 regression model',download())
