"""Refit the two regime experts on matched apartment transactions with affordability inputs."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

from inputs import ROOT, COLUMNS, FIRST
from credit_regime import inputs as original, load_credit
from evaluate_direct import PANEL, balance, predict
from evaluate_regime import signature as previous_signature

PATH = Path(__file__).with_name('indicators.json')


def signature():
    return hashlib.sha256(previous_signature().encode()+PATH.read_text(encoding='utf8').encode()).hexdigest()


def extended(doc, sensitivity=False):
    if tuple(doc['columns']) != COLUMNS:
        raise ValueError('Unexpected financial variables')
    out = {}
    for row in doc['rows']:
        t = row['t']
        if sensitivity and t == doc['sensitivity']['t']:
            row = doc['sensitivity']
        if t in out or any((v is None) != (t < first) for first,v in zip(FIRST,row['x'],strict=True)):
            raise ValueError('Duplicate or incomplete indicators')
        out[t] = row['x']
    return out


def design(data, t, new):
    gate = original(data,t,True,load_credit())
    train = gate['train']
    extra = np.array([new[k] for k in data['meta'][train,0]],dtype=np.float32)
    query = np.array(new[t],dtype=np.float32)
    if not np.isfinite(query).all() or np.isinf(extra).any():
        raise ValueError('Missing evaluation features')
    # Native missing values for early training periods without comparable income data.
    a = np.column_stack((gate['train_x'],extra))
    b = np.column_stack((gate['query_x'],np.tile(query,(len(gate['test']),1))))
    return gate, a, b


def run(data, t, new):
    gate, x, query = design(data,t,new)
    train, test = gate['train'], gate['test']
    values = [test]
    for regime in (0,1):
        keep = gate['regime'] == regime
        ids = train[keep]
        weights, sample = balance(data['meta'],ids)
        context = np.searchsorted(ids,sample)
        if not np.array_equal(ids[context],sample):
            raise ValueError('Invalid TabPFN examples')
        light, tab = predict(x[keep], data['y'][ids], weights, context, query)
        values.extend([light,tab])
    return np.column_stack(values)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('family', choices=['published','alternate'])
    parser.add_argument('shard',type=int,choices=range(3))
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    with np.load(PANEL,allow_pickle=False) as f:
        data=dict(f)
    alt=args.family=='alternate'
    new=extended(json.loads(PATH.read_text(encoding='utf8')),alt)
    origins=np.unique(data['meta'][data['meta'][:,0]>=20180101,0])
    if len(origins)!=27:
        raise ValueError('Check the replay period')
    args.out.mkdir(exist_ok=True)
    manifest=dict(source=signature(),family=args.family,shard=args.shard,quarters={})
    for t in origins[args.shard::3]:
        # A single vintage changes. The correction cannot affect other queries
        # until its 24-month target quarter has ended and cleared the reporting lag.
        if alt and t!=20180401 and t<20201001:
            continue
        scores=run(data,int(t),new)
        filename=args.out/f'{t}.npy'
        np.save(filename,scores,allow_pickle=False)
        manifest['quarters'][str(t)]=hashlib.sha256(filename.read_bytes()).hexdigest()
        print('Forecasts',t,len(scores),flush=True)
    (args.out/'manifest.json').write_text(json.dumps(manifest),encoding='utf8')
