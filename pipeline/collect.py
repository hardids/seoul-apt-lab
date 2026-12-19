"""Fetch a complete Seoul rolling window. Never append overlapping transactions."""
import argparse
import datetime as dt
import gzip
import json
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlencode

import xlrd

KST = dt.timezone(dt.timedelta(hours=9))
URL = 'https://land.seoul.go.kr/land/rtms/getRtmsTransactionList.do'
HEADERS = ['시군구','번지','건물명','계약일','거래금액(만원)','건물전용면적(㎡)','층','계약해제일','건축년도','거래유형']


def parse(blob, gu, first, last):
    if not blob.startswith(bytes.fromhex('d0cf11e0')):
        raise ValueError(f'{gu} invalid Excel signature ({len(blob)} bytes)')
    sheet = xlrd.open_workbook(file_contents=blob, on_demand=True).sheet_by_index(0)
    header = [str(x).strip() for x in sheet.row_values(0)]
    cols = [header.index(k) for k in HEADERS]
    if not 50 < sheet.nrows < 65535:
        raise ValueError(f'{gu} unexpected row count {sheet.nrows}')
    rows, cancelled = [], 0
    for row in sheet.get_rows():
        if row[cols[0]].value == '시군구':
            continue
        loc, lot, name, day, price, area, floor, cancel, year, method = [
            str(row[c].value).strip() for c in cols
        ]
        if cancel:
            cancelled += 1
            continue
        g, dong = loc.split(' ', 1)
        day = int(float(day))
        price, area, floor = int(float(price.replace(',', ''))), float(area), int(float(floor))
        year = int(float(year or 0))
        if (g != gu or not first <= day <= last or not 0 < area < 1500 or
                not 0 < price < 100000000 or not name or not dong or
                method not in ('중개거래','직거래')):
            raise ValueError(f'{gu} invalid transaction, check source format')
        rows.append([g,dong,name,lot,year,day,area,floor,price,int(method=='직거래')])
    if len(rows) < 50 or len({r[5]//100 for r in rows}) < 10:
        raise ValueError(f'{gu} incomplete rolling window')
    return rows, cancelled


def download(code, gu, first, last, folder):
    params = dict(sggCd=code,bjdong10Cd='',selectGubun='1',rnCd='',
                  startDate=first,endDate=last,bldgGbn='AP',rightGbnGrp='RTMS')
    path = folder / (code + '.xls')
    for attempt in range(3):
        try:
            subprocess.run(['curl','-fsSL','--connect-timeout','12','--max-time','70',
                            URL+'?'+urlencode(params), '-o', str(path)], check=True)
            return parse(path.read_bytes(),gu,first,last)
        except Exception as exc:
            if attempt == 2:
                raise
            print(f'{gu} retry {attempt+1}: {exc}', flush=True)
            time.sleep(4 * (attempt+1))


def collect(output):
    today = dt.datetime.now(KST).date()
    first = int((today - dt.timedelta(days=364)).strftime('%Y%m%d'))
    last = int(today.strftime('%Y%m%d'))
    with gzip.open('prices.bin', 'rt', encoding='utf8') as f:
        base = json.load(f)
    districts = {f['properties']['SIG_CD']: f['properties']['SIG_KOR_NM']
                 for f in base['districts']['features']}
    if len(districts) != 25:
        raise ValueError('Expected 25 Seoul districts')
    records, excluded, counts = [], 0, {}
    with tempfile.TemporaryDirectory() as folder:
        for code, gu in sorted(districts.items()):
            rows, cancelled = download(code, gu, first, last, Path(folder))
            counts[gu] = len(rows)
            records.extend(rows)
            excluded += cancelled
            print(f'{gu} {len(rows):,} (cancelled {cancelled:,})', flush=True)
            time.sleep(0.4)
    latest = max(r[5] for r in records)
    if latest < int((today - dt.timedelta(days=14)).strftime('%Y%m%d')) or len(records)<15000:
        raise ValueError(f'Stale or incomplete Seoul source: {latest} / {len(records)}')
    stamp = dt.datetime.now(KST).isoformat(timespec='seconds')
    meta = dict(first=first,last=last,latest=latest,updated=stamp,counts=counts,
                cancelled=excluded,total=len(records))
    output.write_bytes(gzip.compress(json.dumps([meta,records],ensure_ascii=False,
                                               separators=(',',':')).encode(),mtime=0))
    print(meta,flush=True)


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=Path('window.json.gz'))
    collect(parser.parse_args().output)

