"""Pre-specified 24-month sensitivity to price excess, market depth and mortgage repricing."""
from bisect import bisect_right
from datetime import timedelta
import math

import json
from pathlib import Path

from forward24 import score_archive
from outlook import date, shift, stamp, SCALE

MODEL = Path(__file__).with_name('risk_validation.json')
VERSION = 'downside-24-v1'


def inputs(t, info, history, rates):
    # Historical weekly data lack consistent release-day timestamps. Use the incumbent's
    # 14-day delay in both replay and production.
    cutoff = stamp(date(t)-timedelta(days=14))
    j = 1+history['columns'].index('서울')
    series = [(d,r[j]) for r in history['rows'] if (d:=r[0])<=cutoff]
    days = [r[0] for r in series]
    week,level = series[-1]
    if days!=sorted(set(days)) or (date(cutoff)-date(week)).days>14:
        raise ValueError('Stale index')
    def back(n):
        return bisect_right(days,stamp(date(week)-timedelta(days=n)))-1
    if back(365)<0:
        raise ValueError('Insufficient index history')
    drawdown = math.log(max(x for _,x in series[back(365):])/level)
    four = math.log(level/series[back(28)][1])
    known = {ym:(released,rate) for ym,released,_,rate in rates if released<t}
    ym = max(known)
    past = stamp(shift(date(ym*100+1),-6))//100
    if past not in known or (date(t)-date(known[ym][0])).days>100:
        raise ValueError('Mortgage comparison missing or stale')
    if any(not math.isfinite(known[m][1]) or not 0<known[m][1]<30 for m in (ym,past)):
        raise ValueError('Invalid mortgage rates')
    shock = round(known[ym][1]-known[past][1],4)
    excess = max(0.,info['growth']-2*math.log1p(info['inflation']/100))
    thin = max(0.,1-info['volume']/info['prior'])
    # Credit stress increases smoothly. A 25 bp move gives half the maximum
    # weight. A 1% monthly loss confirms the full short-term stress response.
    credit = max(0.,shock)/(.25+max(0.,shock))
    cooling = .5+.5*min(1.,max(0.,-four)/.01)
    # A trailing annual median reflects old highs. Reduce the incremental
    # penalty continuously when a large correction has already occurred.
    remaining = math.exp(-drawdown/.05)
    pressure = excess*thin
    return dict(asof=t,week=week,rateMonth=ym,released=known[ym][0],mortgage=known[ym][1],
                sixMonthsEarlier=known[past][1],shock=shock,drawdown=drawdown,
                fourWeeks=four,excess=excess,thin=thin,pressure=pressure,credit=credit,
                cooling=cooling,remaining=remaining,stress=pressure*credit*cooling*remaining)


def correction(signal, code):
    # Both cycle and regional already deduct half the pressure on the log scale.
    if code not in ('district','complex','macro','cycle','regional'):
        raise ValueError('Unknown selected rule')
    embedded = .5*signal['pressure'] if code in ('cycle','regional') else 0.
    return min(.08,max(0.,signal['stress']-embedded))


def adjust(factor, signal, code):
    return round(factor*math.exp(-correction(signal,code)))


def validation(model,asof):
    if model['version']!=VERSION or model['asof']>asof:
        raise ValueError('Risk evaluation vintage mismatch')
    def check(rows):
        if len(rows)<8:
            raise ValueError('Insufficient validation period')
        dates = [date(r[0]) for r in rows]
        if (any(shift(a,3)!=b for a,b in zip(dates,dates[1:]))
                or shift(dates[-1],24)+timedelta(days=59)>date(model['asof'])):
            raise ValueError('Unsettled validation period')
        if not all(0<n<=trades and 0<=a<math.inf and 0<=b<math.inf for _,n,trades,a,b in rows):
            raise ValueError('Invalid paired sample')
        def summary(batch):
            n = sum(r[1] for r in batch)
            mean = lambda i: sum(r[1]*r[i] for r in batch)/n
            return dict(n=n,quarters=len(batch),old=mean(3),new=mean(4),
                        trades=sum(r[2] for r in batch),improved=sum(r[4]<r[3] for r in batch))
        return dict(full=summary(rows),recent=summary(rows[-8:]))
    if [r[0] for r in model['exact']]!=[r[0] for r in model['next30']]:
        raise ValueError('Price comparison dates differ')
    return dict(**check(model['exact']),next30=check(model['next30']))


def improved(report):
    return all(test[key]['new']<test[key]['old']
               for test in (report,report['next30']) for key in ('full','recent'))


def public_guard(actual):
    # Once there are paired public prices in each of eight evaluated quarters,
    # their paired errors must also improve in both periods. Keep logging on fallback.
    for report in actual.values():
        if not report['pairedInAllRecent8']:
            continue
        for key in ('full','recent8'):
            stats = report[key]['paired']
            if not stats['candidateMAPE']<stats['baselineMAPE']:
                return False
    return True


def prepare(meta,feed,info,rows,store):
    asof = meta['last']
    evidence = validation(json.loads(MODEL.read_text(encoding='utf8')),asof)
    actual = score_archive(rows,meta,store)
    try:
        if not info:
            raise ValueError('Unverified market data')
        signal = inputs(asof,info,feed['indexHistory'],feed['rates'])
    except (KeyError,ValueError,IndexError,TypeError,ZeroDivisionError) as exc:
        print('No 24-month risk adjustment:',exc)
        signal = None
    return dict(version=VERSION,signal=signal,validation=evidence,forward=actual,
                enabled=bool(signal and improved(evidence) and public_guard(actual)))


def pair(baseline,code,risk):
    candidate = adjust(baseline,risk['signal'],code)
    return dict(baselineFactor=baseline,candidateFactor=candidate,
                applied=risk['enabled'] and candidate!=baseline)
